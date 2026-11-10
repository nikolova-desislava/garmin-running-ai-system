"""Loopback-only JSON API and production React asset server.

The existing domain services own validation and transactions. Plan previews stay
server-side so accepting a preview cannot submit a forged prescription.
"""
from datetime import date, datetime, time, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from uuid import UUID, uuid4
import time as clock
import argparse
import dataclasses
import json
import mimetypes
import tempfile
import threading

from pydantic import BaseModel
from sqlalchemy import inspect, select
from garmin_training import db
from garmin_training.calendar_request_service import (create_workout_request, get_workout_request,
    update_workout_request, move_workout_request, delete_workout_request)
from garmin_training.calendar_completion import complete_workout_request, undo_request_completion
from garmin_training.training_workspace import load_training_week
from garmin_training.training_profile import get_training_profile, TrainingProfile
from garmin_training.recurring_calendar import save_profile_and_sync_calendar, sync_recurring_week
from garmin_training.weekly_targets import week_start_for, save_weekly_targets, WeeklyTargets
from garmin_training.plan_workflow import (GOALS, PlanConfiguration, build_plan_preview,
    accept_plan_preview, saved_plan_configuration)
from garmin_training.planning_lifecycle import (plan_version_to_json, get_plan_version,
    accept_plan_version, discard_plan_version, clear_accepted_plan)
from garmin_training.assistant_context import load_week_context, preview_context
from garmin_training.manual_planning import change_accepted_workout
from garmin_training.training_feedback import record_session_outcome, create_recovery_checkin


def serial(value):
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, BaseModel):
        return value.model_dump(mode='json')
    if isinstance(value, (date, datetime, time, UUID)):
        return value.isoformat() if not isinstance(value, UUID) else str(value)
    if dataclasses.is_dataclass(value):
        return serial(dataclasses.asdict(value))
    if isinstance(value, dict):
        return {str(k): serial(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [serial(v) for v in value]
    if hasattr(value, '__table__'):
        return {c.key: serial(getattr(value, c.key)) for c in inspect(value).mapper.column_attrs}
    return value


def packed_plan(version, outcomes=None):
    if version is None:
        return None
    payload = plan_version_to_json(version)
    ordered = sorted(version.sessions, key=lambda item: (item.scheduled_date, item.scheduled_time or time.min))
    for item, source in zip(payload['sessions'], ordered):
        item.update(id=str(source.id), outcome=serial((outcomes or {}).get(source.id)))
    return {**payload, 'id': str(version.id), 'training_plan_id': str(version.training_plan_id),
            'version_number': version.version_number, 'status': version.status,
            'rendered_markdown': version.rendered_markdown}


class Application:
    def __init__(self, factory, *, demo=False, initial_week=None):
        self.factory = factory
        self.demo = demo
        self.initial_week = initial_week or week_start_for(date.today())
        self.previews = {}
        self.import_previews = {}
        self.lock = threading.RLock()

    def upload(self, file, filename):
        from garmin_training.activity_import import parse_upload, classify_import
        preview = parse_upload(file, filename)
        with self.lock:
            now = clock.monotonic()
            self.import_previews = {k: v for k, v in self.import_previews.items() if now - v[0] < 3600}
            if len(self.import_previews) >= 20:
                raise ValueError('Import or cancel pending uploads before adding more files')
            with self.factory() as session:
                result = classify_import(session, preview)
            identity = str(uuid4())
            self.import_previews[identity] = (now, preview)
            return {**result, 'preview_id': identity}

    def get(self, path, query):
        week = week_start_for(date.fromisoformat(query.get('week', [str(self.initial_week)])[0]))
        if path == '/api/health':
            return {'ok': True, 'demo': self.demo}
        with self.factory() as session:
            if path == '/api/reports/overview':
                from garmin_training.training_overview import overview
                from garmin_training.garmin_sync import sync_status
                result = overview(session,
                    start=date.fromisoformat(query['start'][0]) if query.get('start') else None,
                    end=date.fromisoformat(query['end'][0]) if query.get('end') else None,
                    sport=query.get('sport', [''])[0])
                result['sync'] = sync_status(session, result['start'], result['end'], enabled=not self.demo)
                return serial(result)
            if path == '/api/reports':
                from garmin_training.activity_import import history
                return serial(history(session,
                    start=date.fromisoformat(query['start'][0]) if query.get('start') else None,
                    end=date.fromisoformat(query['end'][0]) if query.get('end') else None,
                    sport=query.get('sport', [None])[0], page=max(0, int(query.get('page', ['0'])[0]))))
            if path == '/api/bootstrap':
                view = load_training_week(session, week, as_of=date.today())
                saved = get_training_profile(session)
                context, _ = load_week_context(session, week, as_of=date.today())
                return serial({'week': week, 'demo': self.demo,
                    'profile': {'profile': saved.profile if saved else TrainingProfile(), 'revision': saved.revision if saved else 0},
                    'targets': view.targets, 'requests': view.requests, 'completions': view.completions,
                    'recurring_names': view.recurring_names, 'accepted': packed_plan(view.accepted, view.outcomes),
                    'draft': packed_plan(view.draft), 'configuration': saved_plan_configuration(session, week),
                    'goals': GOALS, 'validation': view.validation, 'context': context})
            if path == '/api/outlook':
                from garmin_training.running_outlook_service import get_current_training_outlook
                return serial(get_current_training_outlook(session))
            if path == '/api/plan/history':
                from garmin_training.db.models import PlanVersion, TrainingPlan
                ids = session.scalars(select(PlanVersion.id).join(TrainingPlan).where(TrainingPlan.start_date <= week + timedelta(days=6), TrainingPlan.end_date >= week).order_by(PlanVersion.created_at.desc())).all()
                return [packed_plan(get_plan_version(session, identity)) for identity in ids]
            if path == '/api/plan/weeks':
                config = saved_plan_configuration(session, week)
                starts = [config.start_date + timedelta(days=7*i) for i in range(4)] if config else [week]
                views = [load_training_week(session, start, as_of=date.today()) for start in starts]
                return serial({'configuration': config, 'plans': [packed_plan(v.accepted, v.outcomes) for v in views]})
        raise LookupError('Unknown API route')

    def post(self, path, data):
        # Serialize write requests, including preview acceptance and stale checks.
        with self.lock:
            return serial(self._post(path, data))

    def _post(self, path, data):
        if path == '/api/reports/run':
            from garmin_training.run_details import detail
            if not isinstance(data.get('force', False), bool):
                raise ValueError('Invalid refresh option')
            return detail(self.factory, data['activity_id'], force=data.get('force', False), demo=self.demo)
        if path == '/api/reports/sync':
            if self.demo:
                raise ValueError('Garmin sync is disabled in demo mode. Start the regular app to use your account.')
            if not isinstance(data.get('force', False), bool):
                raise ValueError('Invalid sync option')
            from garmin_training.garmin_sync import sync
            return sync(self.factory, date.fromisoformat(data['start']), date.fromisoformat(data['end']),
                        force=data.get('force', False))
        if path in {'/api/imports/accept', '/api/imports/cancel'}:
            identity = data['preview_id']
            item = self.import_previews.get(identity)
            if path.endswith('/cancel'):
                self.import_previews.pop(identity, None)
                return {'ok': True}
            if item is None or clock.monotonic() - item[0] > 3600:
                self.import_previews.pop(identity, None)
                raise ValueError('Upload preview expired. Choose the file again.')
            if not isinstance(data.get('keep_overlaps', False), bool):
                raise ValueError('Overlap choice must be true or false')
            from garmin_training.activity_import import apply_import
            with self.factory.begin() as session:
                result = apply_import(session, item[1], keep_overlaps=data.get('keep_overlaps', False))
            self.import_previews.pop(identity)
            return result
        if path == '/api/assistant':
            from garmin_training.planning_assistant import create_assistant_thread, get_assistant_thread, run_assistant_turn
            from garmin_training.assistant_presentation import display_message
            week = week_start_for(date.fromisoformat(data['week']))
            selected = UUID(data['selected_session_id']) if data.get('selected_session_id') else None
            preview = self.previews.get(data.get('preview_id'))
            if data.get('preview_id') and preview is None:
                raise ValueError('Preview expired. Generate a fresh preview before asking about it.')
            if preview and not 0 <= int(data.get('week_index', 0)) < 4:
                raise ValueError('Choose one of the four preview weeks.')
            with self.factory.begin() as session:
                context = preview_context(preview, int(data.get('week_index', 0))) if preview else load_week_context(session, week, as_of=date.today())[0]
                thread_id = UUID(data['thread_id']) if data.get('thread_id') else create_assistant_thread(session, selected_week=context.week_start, selected_session_id=selected).id
                thread = get_assistant_thread(session, thread_id)
                if thread.selected_week != context.week_start or thread.selected_session_id != selected:
                    raise ValueError('Start a new conversation after changing the selected workout or week.')
            model = None
            if self.demo:
                from garmin_training.demo import OfflineDemoModel
                model = OfflineDemoModel()
            run_assistant_turn(self.factory, thread_id=thread_id, question=data['question'], model=model,
                synthetic=self.demo, context_override=context if preview else None,
                expected_fingerprint=context.source_fingerprint)
            with self.factory() as session:
                return {'thread_id': thread_id, 'messages': [display_message(m) for m in get_assistant_thread(session, thread_id).messages]}
        if path == '/api/plan/preview':
            config = PlanConfiguration.model_validate(data['configuration'])
            with self.factory.begin() as session:
                for i in range(4):
                    sync_recurring_week(session, config.start_date + timedelta(days=7*i), as_of=date.today())
            selector = None
            if not self.demo:
                from garmin_training.joint_schedule import OpenAIScheduleSelector
                try:
                    selector = OpenAIScheduleSelector()
                except RuntimeError:
                    pass
            with self.factory() as session:
                preview = build_plan_preview(session, config, changed_week=date.fromisoformat(data['changed_week']) if data.get('changed_week') else None, schedule_selector=selector)
            if len(self.previews) >= 32:
                self.previews.pop(next(iter(self.previews)))
            self.previews[str(preview.id)] = preview
            return preview
        if path.startswith('/api/legacy/'):
            if self.demo:
                raise ValueError('AI proposal generation is unavailable in the offline demo. Use the four-week planner.')
            from garmin_training import planning
            action = path.rsplit('/', 1)[-1]
            if action == 'generate':
                return planning.generate_training_plan(week_start=date.fromisoformat(data['week']))
            if action == 'revise':
                return planning.revise_draft_plan(UUID(data['id']), data['feedback'])
            if action == 'revise-workout':
                return planning.revise_accepted_session(UUID(data['id']), data['feedback'])
            raise LookupError('Unknown proposal action')
        with self.factory.begin() as session:
            if path == '/api/week/sync':
                week = week_start_for(date.fromisoformat(data['week'])) if data.get('week') else self.initial_week
                return {'notices': sync_recurring_week(session, week, as_of=date.today())}
            if path == '/api/outlook':
                from garmin_training.running_outlook_service import create_training_outlook
                return create_training_outlook(session, date.fromisoformat(data['week']), cutoff=date.today())
            if path == '/api/profile':
                saved, notices = save_profile_and_sync_calendar(session, data['profile'], expected_revision=data['revision'],
                    week_start=week_start_for(date.fromisoformat(data['week'])), as_of=date.today())
                return {'profile': saved.profile, 'revision': saved.revision, 'notices': notices}
            if path == '/api/targets':
                return save_weekly_targets(session, WeeklyTargets.model_validate(data))
            if path == '/api/requests':
                day = date.fromisoformat(data['request_date'])
                return create_workout_request(session, {**data, 'week_start': week_start_for(day)})
            if path.startswith('/api/requests/'):
                _, _, _, identity, action = path.split('/')
                identity = UUID(identity)
                saved = get_workout_request(session, identity)
                if saved is None:
                    raise LookupError('This workout no longer exists')
                if data.get('expected') is not None and saved.model_dump(mode='json') != data['expected']:
                    raise ValueError('This workout changed elsewhere. Reload before saving.')
                if action == 'update':
                    updated = update_workout_request(session, identity, data['workout'])
                    if data.get('date') and data['date'] != saved.request_date.isoformat():
                        return move_workout_request(session, identity, data['date'])
                    return updated
                if action == 'move':
                    return move_workout_request(session, identity, data['date'])
                if action == 'delete':
                    delete_workout_request(session, identity)
                elif action == 'complete':
                    return {'completed_on': complete_workout_request(session, identity, **data)}
                elif action == 'undo':
                    undo_request_completion(session, identity)
                else:
                    raise LookupError('Unknown workout action')
                return {'ok': True}
            if path.startswith('/api/workouts/'):
                _, _, _, identity, action = path.split('/')
                if action in {'update', 'delete'}:
                    return packed_plan(change_accepted_workout(session, UUID(identity), delete=action == 'delete', changes=data.get('changes')))
                if action == 'outcome':
                    for field in ('actual_date', 'moved_to_date'):
                        if data.get(field):
                            data[field] = date.fromisoformat(data[field])
                    return record_session_outcome(session, UUID(identity), **data)
            if path == '/api/recovery':
                if data.get('checked_in_at'):
                    data['checked_in_at'] = datetime.fromisoformat(data['checked_in_at'])
                return create_recovery_checkin(session, **data)
            if path == '/api/plan/accept':
                preview = self.previews.get(data['preview_id'])
                if preview is None:
                    raise ValueError('Preview expired. Generate a fresh preview before accepting.')
                ids = accept_plan_preview(session, preview)
                return {'ids': ids}
            if path in {'/api/plan/accept-draft', '/api/plan/discard', '/api/plan/clear'}:
                identity = UUID(data['id'])
                if path.endswith('accept-draft'):
                    accept_plan_version(session, identity)
                elif path.endswith('discard'):
                    discard_plan_version(session, identity)
                else:
                    clear_accepted_plan(session, identity, week_start=date.fromisoformat(data['week']))
                return {'ok': True}
        raise LookupError('Unknown API route')


def handler_for(application, *, port=8000, assets=None):
    assets = (assets or Path(__file__).resolve().parents[1] / 'frontend' / 'dist').resolve()
    allowed_origins = {f'http://{host}:{p}' for host in ('localhost', '127.0.0.1') for p in (port, 5173)}

    class Handler(BaseHTTPRequestHandler):
        def send_json(self, status, value):
            body = json.dumps(serial(value), allow_nan=False).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def dispatch(self):
            parsed = urlparse(self.path)
            host = self.headers.get('Host', '').split(':')[0]
            if host not in {'localhost', '127.0.0.1'}:
                self.send_json(403, {'error': 'Only localhost requests are allowed'})
                return
            try:
                if self.command == 'POST':
                    origin = self.headers.get('Origin')
                    if origin and origin not in allowed_origins:
                        self.send_json(403, {'error': 'Origin is not allowed'})
                        return
                    if parsed.path == '/api/imports/upload':
                        from garmin_training.activity_import import MAX_UPLOAD
                        if self.headers.get('Content-Type', '').split(';')[0] != 'application/octet-stream':
                            self.send_json(415, {'error': 'Send a ZIP or FIT file'})
                            return
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= MAX_UPLOAD:
                            self.send_json(413, {'error': 'Choose a file up to 2 GB'})
                            return
                        with tempfile.TemporaryFile() as upload:
                            remaining = length
                            while remaining:
                                chunk = self.rfile.read(min(1024 * 1024, remaining))
                                if not chunk:
                                    raise ValueError('Upload was interrupted. Choose the file again.')
                                upload.write(chunk)
                                remaining -= len(chunk)
                            self.send_json(200, application.upload(upload, parse_qs(parsed.query).get('filename', ['upload'])[0]))
                        return
                    if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                        self.send_json(415, {'error': 'Send application/json'})
                        return
                    length = int(self.headers.get('Content-Length', '0'))
                    if not 0 < length <= 2_000_000:
                        self.send_json(413, {'error': 'Invalid request size'})
                        return
                    data = json.loads(self.rfile.read(length))
                    if not isinstance(data, dict):
                        raise ValueError('Request must be a JSON object')
                    self.send_json(200, application.post(parsed.path, data))
                elif parsed.path.startswith('/api/'):
                    self.send_json(200, application.get(parsed.path, parse_qs(parsed.query)))
                else:
                    target = (assets / parsed.path.lstrip('/')).resolve()
                    if not target.is_relative_to(assets):
                        self.send_json(404, {'error': 'Not found'})
                        return
                    if not target.is_file():
                        target = assets / 'index.html'
                    if not target.is_file():
                        self.send_json(404, {'error': 'Build frontend assets or use the Vite development server'})
                        return
                    body = target.read_bytes()
                    self.send_response(200)
                    self.send_header('Content-Type', mimetypes.guess_type(target.name)[0] or 'application/octet-stream')
                    self.send_header('Content-Length', str(len(body)))
                    self.send_header('X-Content-Type-Options', 'nosniff')
                    self.end_headers()
                    self.wfile.write(body)
            except (ValueError, TypeError, KeyError) as error:
                self.send_json(400, {'error': str(error)})
            except LookupError as error:
                self.send_json(404, {'error': str(error)})
            except Exception:
                import logging
                logging.exception('Web API request failed')
                self.send_json(500, {'error': 'The operation failed. Check the server log and database configuration.'})

        do_GET = dispatch
        do_POST = dispatch
    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--demo', action='store_true')
    args = parser.parse_args()
    workspace = None
    if args.demo:
        from garmin_training.demo import create_demo_workspace
        workspace = tempfile.TemporaryDirectory(prefix='runsage-react-')
        engine, factory, week = create_demo_workspace(Path(workspace.name) / 'demo.sqlite')
    else:
        engine = db.create_db_engine()
        factory = db.create_session_factory(engine)
        week = week_start_for(date.today())
    application = Application(factory, demo=args.demo, initial_week=week)
    server = ThreadingHTTPServer(('127.0.0.1', args.port), handler_for(application, port=args.port))
    print(f'RunSage available at http://127.0.0.1:{args.port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        engine.dispose()
        if workspace:
            workspace.cleanup()


if __name__ == '__main__':
    main()
