"""Recovery and rescheduling regressions, using only disposable databases."""
from datetime import date, datetime, timezone

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import MetaData, select, text
from sqlalchemy.orm import Session

from garmin_training.db.base import Base
from garmin_training.db.models import PlannedSession, RecoveryCheckIn, SessionOutcome
from garmin_training.manual_planning import change_accepted_workout
from garmin_training.planning_inputs import load_input_snapshot, ensure_snapshot_current
from garmin_training.planning_lifecycle import create_plan_draft, accept_plan_version, plan_version_to_json
from garmin_training.scheduling_policy import planning_demand
from garmin_training.training_feedback import create_recovery_checkin, format_recent_feedback_context, get_session_outcome, record_session_outcome
from garmin_training.weekly_targets import WeeklyTargets, save_weekly_targets
from test_calendar_planning import engine, MONDAY, SUNDAY, requested_plan
from test_calendar_request_storage import database, seed_existing_data
from test_planning_lifecycle import sample_plan


@pytest.mark.parametrize('prior_status', [None, 'skipped'])
@pytest.mark.parametrize('linked', [False, True])
def test_missed_workout_reschedules_without_overwriting_history(engine, prior_status, linked):
    with Session(engine) as session:
        payload = requested_plan(session)[1] if linked else sample_plan()
        old = create_plan_draft(session, payload, rendered_markdown='Original Monday')
        accept_plan_version(session, old.id)
        original_id = old.sessions[0].id
        if prior_status:
            record_session_outcome(session, original_id, status=prior_status, notes='Original reason')
        save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=1))
        pending = create_plan_draft(session, payload, rendered_markdown='Pending AI draft')
        new = change_accepted_workout(session, original_id, changes={'date': '2026-09-25'}, as_of=date(2026, 9, 23))
        assert pending.status == 'superseded'
        assert old.sessions[0].scheduled_date == MONDAY
        old_outcome = get_session_outcome(session, old.sessions[0])
        assert old_outcome.status == (prior_status or 'moved')
        successor = new.sessions[0]
        assert successor.supersedes_session_id == original_id
        assert get_session_outcome(session, successor) is None
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY, as_of=date(2026, 9, 23))
        assert planning_demand(snapshot)[0]['remaining_days']['run'] == 0
        assert snapshot['accepted_sessions'][0]['outcome'] is None
        # Even after another ordinary revision, the move boundary is retained.
        copy = create_plan_draft(session, plan_version_to_json(new), rendered_markdown='Copy')
        accept_plan_version(session, copy.id)
        assert get_session_outcome(session, copy.sessions[0]) is None
        completion = record_session_outcome(session, copy.sessions[0].id, status='completed', actual_date=date(2026, 9, 25))
        assert completion.id != old_outcome.id and old_outcome.status == (prior_status or 'moved')
        assert old_outcome.notes == ('Original reason' if prior_status else None)
        session.commit()
    with Session(engine) as session:
        assert len(session.scalars(select(SessionOutcome)).all()) == 2
        assert session.get(PlannedSession, original_id).scheduled_date == MONDAY


@pytest.mark.parametrize('changes,expected', [
    ({'date': '2026-09-22'}, 'future date'),
    ({'date': '2026-09-28'}, 'separate weeks'),
    ({'date': '2026-09-25', 'duration_min': 15}, 'not rewritten'),
])
def test_invalid_past_edits_and_destinations_do_not_create_outcomes(engine, changes, expected):
    with Session(engine) as session:
        old = create_plan_draft(session, sample_plan(), rendered_markdown='Original')
        accept_plan_version(session, old.id)
        with pytest.raises(ValueError, match=expected):
            change_accepted_workout(session, old.sessions[0].id, changes=changes, as_of=date(2026, 9, 23))
        assert session.scalars(select(SessionOutcome)).all() == []
        assert old.status == 'accepted' and old.sessions[0].scheduled_date == MONDAY


def test_stale_and_completed_moves_are_protected(engine):
    with Session(engine) as session:
        old = create_plan_draft(session, sample_plan(), rendered_markdown='Original')
        accept_plan_version(session, old.id)
        with pytest.raises(ValueError, match='changed elsewhere'):
            change_accepted_workout(session, old.sessions[0].id, changes={'date': '2026-09-25'},
                                    expected_date=date(2026, 9, 22))
        record_session_outcome(session, old.sessions[0].id, status='completed')
        with pytest.raises(ValueError, match='protected'):
            change_accepted_workout(session, old.sessions[0].id, changes={'date': '2026-09-25'})
        assert old.status == 'accepted'


def test_reschedule_rolls_back_history_and_linked_input_on_failure(engine, monkeypatch):
    from garmin_training import manual_planning
    from garmin_training.calendar_request_service import get_workout_request
    with Session(engine) as session:
        request, payload = requested_plan(session)
        old = create_plan_draft(session, payload, rendered_markdown='Original')
        accept_plan_version(session, old.id)
        identity, request_id = old.sessions[0].id, request.id
        session.commit()
    def fail(*args, **kwargs):
        raise ValueError('Synthetic failure after history flush')
    monkeypatch.setattr(manual_planning, 'move_workout_request', fail)
    with pytest.raises(ValueError, match='Synthetic failure'):
        with Session(engine) as session, session.begin():
            change_accepted_workout(session, identity, changes={'date': '2026-09-25'})
    with Session(engine) as session:
        assert session.scalars(select(SessionOutcome)).all() == []
        assert get_workout_request(session, request_id).request_date == MONDAY
        assert session.get(PlannedSession, identity).plan_version.status == 'accepted'


@pytest.mark.parametrize('feeling,reasons', [('great', []), ('neutral', ['injury']), ('low', ['poor_sleep', 'soreness', 'other'])])
def test_simple_recovery_round_trip_and_actual_planner_snapshot(engine, feeling, reasons):
    with Session(engine) as session:
        before = load_input_snapshot(session, MONDAY, SUNDAY)
        checkin = create_recovery_checkin(session, feeling=feeling, reasons=reasons, notes='Self-reported note')
        identity = checkin.id
        session.commit()
    with Session(engine) as session:
        saved = session.get(RecoveryCheckIn, identity)
        assert saved.feeling == feeling and saved.reasons == reasons
        assert all(getattr(saved, field) is None for field in ('energy', 'leg_freshness', 'sleep_quality', 'motivation', 'available_time_min'))
        context = load_input_snapshot(session, MONDAY, SUNDAY)['feedback_context']
        assert f'self-reported recovery {feeling.title()}' in context
        assert 'Self-reported note' in context and 'None/5' not in context
        with pytest.raises(ValueError, match='fresh proposal'):
            ensure_snapshot_current(session, before)


@pytest.mark.parametrize('values', [{}, {'feeling': 'amazing'}, {'feeling': 'great', 'reasons': ['soreness']},
                                  {'feeling': 'low', 'reasons': ['invented']}, {'reasons': ['injury']},
                                  {'feeling': 'low', 'reasons': 'poor_sleep'}])
def test_invalid_recovery_never_writes(engine, values):
    with Session(engine) as session:
        with pytest.raises(ValueError):
            create_recovery_checkin(session, **values)
        assert session.scalars(select(RecoveryCheckIn)).all() == []


def test_recovery_migration_preserves_old_values_and_refuses_loss(database):
    engine, config = database
    command.upgrade(config, '2d8e6f10a943')
    seed_existing_data(engine)
    previous = MetaData()
    previous.reflect(engine)
    with engine.connect() as connection:
        before = {t.name: connection.execute(select(t)).all() for t in previous.sorted_tables if t.name != 'alembic_version'}
    command.upgrade(config, 'head')
    with engine.connect() as connection:
        assert {t.name: connection.execute(select(t)).all() for t in previous.sorted_tables if t.name != 'alembic_version'} == before
        assert connection.execute(text('SELECT feeling, reasons FROM recovery_checkins')).one() == (None, None)
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    command.downgrade(config, '2d8e6f10a943')
    command.upgrade(config, 'head')
    with Session(engine) as session:
        create_recovery_checkin(session, feeling='low', reasons=['poor_sleep'])
        session.commit()
    with pytest.raises(ValueError, match='would be lost'):
        command.downgrade(config, '2d8e6f10a943')
