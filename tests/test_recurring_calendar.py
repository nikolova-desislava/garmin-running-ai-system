"""Recurring commitments use normal calendar/lifecycle rules; synthetic data only."""
from copy import deepcopy
from datetime import date, timedelta
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import select
from sqlalchemy.orm import Session

from garmin_training.calendar_request_service import (
    create_workout_request, list_workout_requests, delete_workout_request,
    move_workout_request, update_workout_request,
)
from garmin_training.calendar_completion import complete_workout_request
from garmin_training.db.base import Base
from garmin_training.db.models import RecurringCalendarOccurrence as Occurrence
from garmin_training.recurring_calendar import sync_recurring_week, save_profile_and_sync_calendar
from garmin_training.training_profile import get_training_profile, save_training_profile
from garmin_training.training_workspace import load_training_week
from garmin_training.planning_inputs import load_input_snapshot, ensure_snapshot_current, check_input_feasibility
from garmin_training.planning_lifecycle import create_plan_draft, accept_plan_version
from garmin_training.weekly_targets import WeeklyTargets, save_weekly_targets
from test_calendar_request_storage import database, storage  # noqa: F401
from test_calendar_planning import engine  # noqa: F401

MON = date(2026, 9, 21)
FRI = MON + timedelta(days=4)


def profile(**changes):
    item = {'id': str(uuid4()), 'name': 'Friday class', 'weekday': 4,
            'starts_on': MON.isoformat(), 'workout': {'activity_type': 'dance', 'duration_min': 60}}
    item.update(changes)
    return {'commitments': [item]}


def seed(session, **changes):
    data = profile(**changes)
    save_profile_and_sync_calendar(session, data, expected_revision=0, week_start=MON, as_of=MON)
    return data, list_workout_requests(session, MON)[0]


def test_save_reload_week_count_and_snapshot(storage):
    with Session(storage) as s:
        data, request = seed(s)
        save_weekly_targets(s, WeeklyTargets(week_start=MON, dance_days=1))
        s.commit()
    for _ in range(2):
        with Session(storage) as s:
            sync_recurring_week(s, MON, as_of=MON)
            s.commit()
            view = load_training_week(s, MON, as_of=MON)
            assert len(view.requests) == 1 and view.requests[0].id == request.id
            assert view.recurring_names == {request.id: 'Friday class'}
            assert view.validation.progress['dance'].remaining_days == 0
            snap = load_input_snapshot(s, MON, MON + timedelta(days=6), as_of=MON)
            assert snap['weeks'][0]['requests'][0]['recurring_name'] == 'Friday class'
            check_input_feasibility(s, snap)
    with Session(storage) as s:
        sync_recurring_week(s, MON + timedelta(days=7), as_of=MON)
        assert len(list_workout_requests(s, MON + timedelta(days=7))) == 1
        assert list_workout_requests(s, MON + timedelta(days=7))[0].id != request.id


@pytest.mark.parametrize('action', ['delete', 'move', 'edit'])
def test_one_off_changes_survive_reload_and_series_edits(storage, action):
    with Session(storage) as s:
        data, request = seed(s)
        if action == 'delete':
            delete_workout_request(s, request.id)
        elif action == 'move':
            move_workout_request(s, request.id, MON + timedelta(days=7))
        else:
            update_workout_request(s, request.id, {'activity_type': 'dance', 'duration_min': 20})
        s.commit()
    with Session(storage) as s:
        data['commitments'][0]['workout']['duration_min'] = 90
        save_profile_and_sync_calendar(s, data, expected_revision=1, week_start=MON, as_of=MON)
        rows = list_workout_requests(s, MON)
        if action in {'delete', 'move'}:
            assert not rows
        else:
            assert rows[0].workout.duration_min == 20
        sync_recurring_week(s, MON + timedelta(days=7), as_of=MON)
        assert len(list_workout_requests(s, MON + timedelta(days=7))) == (2 if action == 'move' else 1)


def test_series_change_and_removal_update_future_untouched_only(storage):
    with Session(storage) as s:
        data, request = seed(s)
        sync_recurring_week(s, MON + timedelta(days=7), as_of=MON)
        manual = create_workout_request(s, {'week_start': MON, 'request_date': FRI,
                                           'workout': {'activity_type': 'dance'}})
        data['commitments'][0].update(weekday=5, name='Saturday class')
        data['commitments'][0]['workout']['duration_min'] = 75
        save_profile_and_sync_calendar(s, data, expected_revision=1, week_start=MON, as_of=MON)
        for monday in (MON, MON + timedelta(days=7)):
            rows = list_workout_requests(s, monday)
            generated = next(r for r in rows if r.id != manual.id)
            assert generated.request_date == monday + timedelta(days=5)
            assert generated.workout.duration_min == 75
        save_profile_and_sync_calendar(s, {}, expected_revision=2, week_start=MON, as_of=MON)
        assert [r.id for r in list_workout_requests(s, MON)] == [manual.id]
        assert not list_workout_requests(s, MON + timedelta(days=7))
        s.commit()


def test_no_past_week_backfill_and_current_past_is_not_attendance(storage):
    with Session(storage) as s:
        save_training_profile(s, profile(starts_on='2026-09-01'), expected_revision=0, as_of=FRI + timedelta(days=1))
        sync_recurring_week(s, MON - timedelta(days=7), as_of=FRI + timedelta(days=1))
        assert not list_workout_requests(s, MON - timedelta(days=7))
        sync_recurring_week(s, MON, as_of=FRI + timedelta(days=1))
        view = load_training_week(s, MON, as_of=FRI + timedelta(days=1))
        assert len(view.requests) == 1 and not view.completions
        assert not view.validation.feasible  # needs explicit completion or deletion


def test_completed_occurrence_survives_series_removal(storage):
    with Session(storage) as s:
        data, request = seed(s)
        complete_workout_request(s, request.id, as_of=FRI)
        _, notices = save_profile_and_sync_calendar(s, {}, expected_revision=1, week_start=MON, as_of=FRI)
        assert notices
        assert list_workout_requests(s, MON)[0].id == request.id
        with pytest.raises(ValueError, match='completed'):
            delete_workout_request(s, request.id)


def test_series_removal_versions_out_future_accepted_occurrence(engine):
    from garmin_training.plan_workflow import PlanConfiguration, accept_plan_preview, build_plan_preview
    from garmin_training.db.models import PlanVersion

    with Session(engine) as session:
        data, request = seed(session)
        for offset in range(1, 4):
            sync_recurring_week(session, MON + timedelta(days=7 * offset), as_of=MON)
        accepted_ids = accept_plan_preview(
            session, build_plan_preview(session, PlanConfiguration(start_date=MON), cutoff=MON),
            as_of=MON,
        )
        session.commit()

        original = session.get(PlanVersion, accepted_ids[0])
        linked = next(item for item in original.sessions if item.calendar_request_id == request.id)
        _, notices = save_profile_and_sync_calendar(
            session, {}, expected_revision=1, week_start=MON, as_of=MON,
        )
        session.commit()

        session.refresh(original)
        assert original.status == "superseded"
        replacement = session.scalar(select(PlanVersion).where(
            PlanVersion.training_plan_id == original.training_plan_id,
            PlanVersion.status == "accepted",
        ))
        assert replacement is not None
        assert all(item.calendar_request_id != request.id for item in replacement.sessions)
        assert any(item.id == linked.id for item in original.sessions)
        assert not list_workout_requests(session, MON)
        occurrence = session.scalar(select(Occurrence).where(Occurrence.template_id == UUID(data["commitments"][0]["id"])))
        assert occurrence.overridden and occurrence.request_id is None
        assert any("accepted plan and calendar" in notice for notice in notices)


def test_date_boundaries_and_same_day_series_are_distinct(storage):
    start = date(2026, 12, 28)
    first = profile(starts_on='2027-01-01', ends_on='2027-01-01')['commitments'][0]
    second = {**deepcopy(first), 'id': str(uuid4()), 'name': 'Second class'}
    with Session(storage) as s:
        save_training_profile(s, {'commitments': [first, second]}, expected_revision=0, as_of=start)
        for monday in (start - timedelta(days=7), start, start + timedelta(days=7)):
            sync_recurring_week(s, monday, as_of=start - timedelta(days=7))
            assert len(list_workout_requests(s, monday)) == (2 if monday == start else 0)


def test_save_is_atomic_and_stale_edit_cannot_change_calendar(storage):
    with Session(storage) as s:
        seed(s)
        s.rollback()
        assert get_training_profile(s) is None
        assert not list_workout_requests(s, MON)
        data, request = seed(s)
        s.commit()
    with Session(storage) as s:
        with pytest.raises(ValueError, match='changed elsewhere'):
            save_profile_and_sync_calendar(s, {}, expected_revision=0, week_start=MON, as_of=MON)
        s.rollback()
        assert list_workout_requests(s, MON)[0].id == request.id


def test_calendar_exception_invalidates_saved_snapshot(storage, feedback_clock):
    with Session(storage) as s:
        _, request = seed(s)
        snap = load_input_snapshot(s, MON, MON + timedelta(days=6), as_of=MON)
        delete_workout_request(s, request.id)
        with pytest.raises(ValueError, match='changed'):
            ensure_snapshot_current(s, snap)


def test_migration_matches_models_and_refuses_loss(database):
    engine, config = database
    command.upgrade(config, 'head')
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    with Session(engine) as s:
        seed(s)
        s.commit()
    with pytest.raises(ValueError, match='history exists'):
        command.downgrade(config, '3e9f721ac604')


def test_generate_materializes_and_accept_delete_keeps_exception(engine, monkeypatch):
    from garmin_training import planning
    from garmin_training.manual_planning import change_accepted_workout
    from test_planner_output import fake_api
    from planner_fakes import response_plan
    from test_planning_lifecycle import sample_plan
    with Session(engine) as s:
        save_training_profile(s, profile(), expected_revision=0, as_of=MON)
        save_weekly_targets(s, WeeklyTargets(week_start=MON, dance_days=1))
        s.commit()
    def response(snapshot):
        request = snapshot['weeks'][0]['requests'][0]
        payload = sample_plan()
        dance = deepcopy(payload['sessions'][0])
        dance.update(date=FRI.isoformat(), day='Friday', type='dance', template_id='dance',
                     session='Wrong model name', duration_min=60, calendar_request_id=request['id'],
                     workout=request['workout'])
        payload['sessions'].append(dance)
        return response_plan(payload, snapshot)
    api = fake_api(monkeypatch, [response])
    result = planning.generate_training_plan(week_start=MON)
    with Session(engine) as s:
        version = accept_plan_version(s, result.version_id)
        s.commit()
        dance = next(item for item in version.sessions if item.session_type == 'dance')
        assert dance.name == 'Friday class'
        data = get_training_profile(s).profile.model_dump(mode='json')
        data['commitments'][0]['workout']['duration_min'] = 90
        _, notices = save_profile_and_sync_calendar(s, data, expected_revision=1, week_start=MON, as_of=MON)
        assert notices and list_workout_requests(s, MON)[0].workout.duration_min == 60
        change_accepted_workout(s, dance.id, delete=True, as_of=MON)
        sync_recurring_week(s, MON, as_of=MON)
        assert not list_workout_requests(s, MON)
        assert len(api.calls) == 1
