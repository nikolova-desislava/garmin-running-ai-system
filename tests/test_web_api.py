from datetime import date, timedelta
import json
from pathlib import Path
import threading
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import pytest
from http.server import ThreadingHTTPServer
from garmin_training.demo import create_demo_workspace
from garmin_training.web_api import Application, handler_for


@pytest.fixture
def app(tmp_path):
    engine, factory, week = create_demo_workspace(tmp_path / 'demo.sqlite')
    yield Application(factory, demo=True, initial_week=week)
    engine.dispose()


def test_bootstrap_and_calendar_roundtrip(app):
    view = app.get('/api/bootstrap', {})
    assert view['demo'] and len(view['accepted']['sessions']) > 0
    json.dumps(view)
    day = str(date.today())
    request = app.post('/api/requests', {'request_date': day, 'workout': {'activity_type': 'run', 'distance_km': 4}})
    changed = app.post(f"/api/requests/{request['id']}/update", {'expected': request, 'workout': {'activity_type': 'run', 'distance_km': 5}})
    with pytest.raises(ValueError, match='changed elsewhere'):
        app.post(f"/api/requests/{request['id']}/delete", {'expected': request})
    app.post(f"/api/requests/{request['id']}/complete", {'expected': changed, 'actual_distance_km': 4.5})
    with pytest.raises(ValueError, match='completed'):
        app.post(f"/api/requests/{request['id']}/delete", {'expected': changed})
    app.post(f"/api/requests/{request['id']}/undo", {})
    app.post(f"/api/requests/{request['id']}/delete", {'expected': changed})


def test_profile_revision_and_plan_preview(app):
    view = app.get('/api/bootstrap', {})
    profile = view['profile']
    app.post('/api/profile', {**profile, 'week': view['week']})
    with pytest.raises(ValueError):
        app.post('/api/profile', {**profile, 'week': view['week']})
    preview = app.post('/api/plan/preview', {'configuration': view['configuration']})
    assert len(preview['plans']) == 4
    result = app.post('/api/plan/accept', {'preview_id': preview['id']})
    assert len(result['ids']) == 4
    with pytest.raises(ValueError, match='expired'):
        app.post('/api/plan/accept', {'preview_id': 'invented', 'plans': []})


def test_manual_edit_and_offline_assistant(app):
    view = app.get('/api/bootstrap', {})
    workout = next(x for x in view['accepted']['sessions'] if not x['is_fixed'])
    result = app.post(f"/api/workouts/{workout['id']}/update", {'changes': {'session': 'Edited workout'}})
    assert any(x['session'] == 'Edited workout' for x in result['sessions'])
    answer = app.post('/api/assistant', {'week': view['week'], 'question': 'Explain this week'})
    assert answer['thread_id'] and answer['messages']


def test_http_rejects_cross_origin_and_invalid_json(app):
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler_for(app))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f'http://127.0.0.1:{server.server_port}/api/requests'
    try:
        req = Request(url, data=b'{}', headers={'Content-Type': 'application/json', 'Origin': 'https://evil.example'})
        with pytest.raises(HTTPError) as error:
            urlopen(req)
        assert error.value.code == 403
        req = Request(url, data=b'[]', headers={'Content-Type': 'application/json'})
        with pytest.raises(HTTPError) as error:
            urlopen(req)
        assert error.value.code == 400
    finally:
        server.shutdown()
        server.server_close()


def test_http_static_routes_and_same_origin_write(app, tmp_path):
    assets = tmp_path / 'dist'
    assets.mkdir()
    (assets / 'index.html').write_text('<main>RunSage</main>')
    (assets / 'app.js').write_text('console.log("ready")')
    (tmp_path / 'private.txt').write_text('must not be served')
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler_for(app, assets=assets))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{server.server_port}'
    try:
        with urlopen(base + '/training') as response:
            assert response.read() == b'<main>RunSage</main>'
        with urlopen(base + '/app.js') as response:
            assert 'javascript' in response.headers['Content-Type']
            assert response.headers['X-Content-Type-Options'] == 'nosniff'
        with pytest.raises(HTTPError) as error:
            urlopen(base + '/../private.txt')
        assert error.value.code == 404
        request = Request(base + '/api/week/sync', data=b'{}', headers={
            'Content-Type': 'application/json', 'Origin': 'http://localhost:5173'})
        with urlopen(request) as response:
            assert 'notices' in json.load(response)
        request = Request(base + '/api/health', headers={'Host': 'attacker.example'})
        with pytest.raises(HTTPError) as error:
            urlopen(request)
        assert error.value.code == 403
    finally:
        server.shutdown()
        server.server_close()


def test_outlook_history_and_week_reset(app):
    view = app.get('/api/bootstrap', {})
    outlook = app.post('/api/outlook', {'week': view['week']})
    assert outlook['horizon']['start_date'] == view['week']
    assert app.get('/api/outlook', {}) == outlook
    history = app.get('/api/plan/history', {})
    assert history[0]['sessions']
    original = view['accepted']
    app.post('/api/plan/clear', {'id': original['id'], 'week': view['week']})
    updated = app.get('/api/bootstrap', {})['accepted']
    assert updated['id'] != original['id']
    assert all(item['is_fixed'] for item in updated['sessions'])
    # Explicit IDs remain aligned with the serialized prescriptions.
    with app.factory() as session:
        from garmin_training.db.models import PlannedSession
        from uuid import UUID
        for item in updated['sessions']:
            stored = session.get(PlannedSession, UUID(item['id']))
            assert stored.name == item['session']
            assert stored.scheduled_date.isoformat() == item['date']
