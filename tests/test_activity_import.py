"""Synthetic import checks: source units, identity, failures and read boundaries."""
from datetime import date, datetime, timezone
from io import BytesIO
import json
import struct
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
import threading
import zipfile

import fitdecode.utils
import pytest
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker

from garmin_training.activity_import import parse_upload, apply_import, history
from garmin_training.db.base import Base
from garmin_training.db.models import ImportedActivity, ActivityImport, PlanVersion
from garmin_training.web_api import Application, handler_for


def summary(identity=123, **changes):
    return dict(activityId=identity, name='Evening run', activityType='running',
                startTimeGmt=1793718000000, startTimeLocal=1793725200000,
                distance=500000, duration=1800000, elapsedDuration=1860000,
                movingDuration=1740000, avgHr=142, **changes)


def zip_bytes(entries):
    output = BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, value in entries.items():
            archive.writestr(name, value)
    return output.getvalue()


def export(*rows):
    return zip_bytes({'DI_CONNECT/DI-Connect-Fitness/athlete_summarizedActivities.json':
                      json.dumps([{'summarizedActivitiesExport': list(rows)}])})


def fit_bytes(start=1162310400):
    # A genuine minimal binary FIT session, including file CRC.
    fields = [(2, 4, 0x86), (7, 4, 0x86), (8, 4, 0x86), (9, 4, 0x86), (5, 1, 0), (16, 1, 2)]
    definition = bytes([0x40, 0, 0]) + struct.pack('<H', 18) + bytes([len(fields)]) + b''.join(bytes(f) for f in fields)
    record = bytes([0]) + struct.pack('<IIIIBB', start, 1860000, 1800000, 500000, 1, 142)
    body = definition + record
    data = struct.pack('<BBHI4s', 12, 0x20, 100, len(body), b'.FIT') + body
    return data + struct.pack('<H', fitdecode.utils.compute_crc(data))


@pytest.fixture
def factory(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "imports.sqlite"}', connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    yield sessionmaker(engine, expire_on_commit=False)
    engine.dispose()


def test_summary_units_dates_and_missing_metrics():
    preview = parse_upload(BytesIO(export(summary(), {'activityId': 2, 'startTimeLocal': 1793725200000})), 'export.zip')
    row, sparse = preview['activities']
    assert row['distance_m'] == 5000 and row['elapsed_s'] == 1860 and row['timer_s'] == 1800
    assert row['moving_s'] == 1740 and row['avg_hr'] == 142
    assert row['activity_date'] == datetime.fromtimestamp(1793725200, timezone.utc).date().isoformat()
    assert sparse['distance_m'] is None and sparse['elapsed_s'] is None


def test_real_fit_binary_crc_and_renamed_duplicate():
    data = fit_bytes()
    a = parse_upload(BytesIO(data), 'activity.fit')['activities'][0]
    b = parse_upload(BytesIO(data), 'renamed.fit')['activities'][0]
    assert a['identity'] == b['identity']
    assert a['distance_m'] == 5000 and a['elapsed_s'] == 1860 and a['timer_s'] == 1800
    assert a['avg_hr'] == 142 and a['sport'] == 'running'
    assert 'UTC' in a['date_basis']
    damaged = bytearray(data)
    damaged[-1] ^= 1
    with pytest.raises(ValueError):
        parse_upload(BytesIO(damaged), 'broken.fit')


def test_nested_export_uses_summaries_without_double_counting_originals():
    nested = zip_bytes({'123_ACTIVITY.fit': fit_bytes()})
    data = zip_bytes({'full-export.zip': export(summary()), 'UploadedFiles_0_Part1.zip': nested, '../outside.txt': b'ignore'})
    preview = parse_upload(BytesIO(data), 'request.zip')
    assert len(preview['activities']) == 1
    assert preview['activities'][0]['identity'] == 'garmin:123'
    fits = parse_upload(BytesIO(nested), 'activities.zip')
    assert fits['activities'][0]['identity'] == 'garmin:123'


def test_repeat_import_and_cross_format_identity_are_idempotent(factory):
    first = parse_upload(BytesIO(export(summary())), 'full.zip')
    with factory.begin() as session:
        assert apply_import(session, first)['added'] == 1
    with factory.begin() as session:
        assert apply_import(session, first)['existing'] == 1
        assert apply_import(session, parse_upload(BytesIO(fit_bytes()), '123_ACTIVITY.fit'))['existing'] == 1
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(ImportedActivity)) == 1
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 0
        view = history(session)
        assert view['running_km'] == 5 and view['count'] == 1
        assert history(session, start=date(2030, 1, 1))['count'] == 0


def test_same_time_different_identity_requires_explicit_overlap_choice(factory):
    with factory.begin() as session:
        apply_import(session, parse_upload(BytesIO(export(summary())), 'first.zip'))
    candidate = parse_upload(BytesIO(export(summary(identity=456))), 'second.zip')
    with factory.begin() as session:
        assert apply_import(session, candidate)['overlaps'] == 1
    with factory.begin() as session:
        assert apply_import(session, candidate, keep_overlaps=True)['added'] == 1
        assert history(session)['count'] == 2


def test_invalid_input_and_partial_import():
    with pytest.raises(ValueError):
        parse_upload(BytesIO(b'bad'), 'bad.zip')
    with pytest.raises(ValueError):
        parse_upload(BytesIO(b'bad'), 'bad.fit')
    with pytest.raises(ValueError):
        parse_upload(BytesIO(b'bad'), 'bad.csv')
    preview = parse_upload(BytesIO(export(summary(), {'activityId': 2})), 'partial.zip')
    assert len(preview['activities']) == 1 and preview['failed'] == 1
    fits = zip_bytes({'valid.fit': fit_bytes(), 'broken.fit': b'broken'})
    preview = parse_upload(BytesIO(fits), 'partial.zip')
    assert len(preview['activities']) == 1 and preview['failed'] == 1


def test_http_upload_preview_accept_refresh_and_origin(factory):
    app = Application(factory)
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler_for(app))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{server.server_port}'
    try:
        raw = export(summary())
        def upload(origin=None):
            headers = {'Content-Type': 'application/octet-stream'}
            if origin:
                headers['Origin'] = origin
            return Request(url + '/api/imports/upload?filename=export.zip', data=raw, headers=headers)
        with pytest.raises(HTTPError) as caught:
            urlopen(upload('https://other.example'))
        assert caught.value.code == 403
        with urlopen(upload()) as response:
            preview = json.load(response)
        assert preview['new'] == 1
        with factory() as session:
            assert session.scalar(select(func.count()).select_from(ImportedActivity)) == 0
        accept = Request(url + '/api/imports/accept', data=json.dumps({'preview_id': preview['preview_id']}).encode(), headers={'Content-Type': 'application/json'})
        with urlopen(accept) as response:
            assert json.load(response)['added'] == 1
        with urlopen(url + '/api/reports') as response:
            assert json.load(response)['running_km'] == 5
        with pytest.raises(HTTPError) as caught:
            urlopen(accept)
        assert caught.value.code == 400
        with factory() as session:
            assert session.scalar(select(func.count()).select_from(ActivityImport)) == 1
    finally:
        server.shutdown()
        server.server_close()


def test_archive_expansion_limit_and_unknown_coverage(factory, monkeypatch):
    import garmin_training.activity_import as importer
    data = export({'activityId': 77, 'startTimeLocal': 1793725200000})
    with factory.begin() as session:
        apply_import(session, parse_upload(BytesIO(data), 'sparse.zip'))
        view = history(session)
        assert view['elapsed_hours'] is None and view['running_km'] is None
    monkeypatch.setattr(importer, 'MAX_EXPANDED', 10)
    with pytest.raises(ValueError, match='expanded'):
        parse_upload(BytesIO(data), 'large.zip')


def test_migration_matches_models_and_protects_saved_history(tmp_path):
    import importlib.util
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect
    path = Path(__file__).resolve().parents[1] / 'migrations/versions/ab619df02345_add_activity_imports.py'
    spec = importlib.util.spec_from_file_location('activity_migration', path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine(f'sqlite:///{tmp_path / "migration.sqlite"}')
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            inspector = inspect(connection)
            for model in (ActivityImport, ImportedActivity):
                assert {c['name'] for c in inspector.get_columns(model.__tablename__)} == set(model.__table__.columns.keys())
            connection.execute(ActivityImport.__table__.insert().values(filename='saved.zip', file_hash='a' * 64, result={}))
            with pytest.raises(ValueError, match='history exists'):
                migration.downgrade()
    engine.dispose()
