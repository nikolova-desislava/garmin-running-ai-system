"""Synthetic workflow checks: atomic acceptance, identity, and guarded replanning."""
from copy import deepcopy
import os
from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, select, func, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from garmin_training.db.base import Base
from garmin_training.db.models import PlanVersion, PlannedSession, WeeklyTrainingTargets
from garmin_training.calendar_request_service import (
    create_workout_request, get_workout_request, list_workout_requests,
)
from garmin_training.calendar_completion import complete_workout_request
from garmin_training.plan_workflow import (
    PlanConfiguration, WeeklyRhythm, WeekOverride, build_plan_preview,
    accept_plan_preview, remove_fixed_commitment, saved_plan_configuration,
)
from garmin_training.recurring_calendar import sync_recurring_week
from garmin_training.planning_lifecycle import plan_version_to_json
from garmin_training.training_profile import save_training_profile
from garmin_training.training_workspace import load_training_week
from garmin_training.weekly_targets import week_start_for

START = week_start_for(date.today()) + timedelta(days=7)


@pytest.fixture
def session():
    url = os.getenv("GARMIN_CALENDAR_TEST_DATABASE_URL", "sqlite://")
    parsed = make_url(url)
    if parsed.get_backend_name() == "postgresql":
        assert (parsed.database or "").startswith("calendar_requests_test_")
    engine = create_engine(url)
    assert not inspect(engine).get_table_names()
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        save_training_profile(session, {'legacy_preferences_reviewed': True}, expected_revision=0)
        session.commit()
        yield session
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_auto_preview_is_read_only_and_accepts_all_weeks_once(session):
    config = PlanConfiguration(start_date=START)
    preview = build_plan_preview(session, config)
    assert preview.configuration.rhythm.run_days is None
    assert all(t.run_days == t.strength_days == 2 for t in preview.resolved_targets)
    assert session.scalar(select(func.count()).select_from(PlanVersion)) == 0
    assert session.scalar(select(func.count()).select_from(WeeklyTrainingTargets)) == 0
    ids = accept_plan_preview(session, preview)
    session.commit()
    assert accept_plan_preview(session, preview) == ids
    assert session.scalar(select(func.count()).select_from(PlanVersion)) == 4
    for index in range(4):
        view = load_training_week(session, START + timedelta(days=index * 7), as_of=date.today())
        assert view.accepted.id == ids[index]
        assert len(view.accepted.sessions) == 4
        assert saved_plan_configuration(session, view.week_start) == config


def test_partial_start_date_preserves_calendar_weeks_and_blocks_earlier_generated_work(session):
    start_on = START + timedelta(days=2)
    preview = build_plan_preview(session, PlanConfiguration(start_date=START, start_on=start_on))
    assert preview.configuration.actionable_from == start_on
    assert preview.configuration.end_date == START + timedelta(days=27)
    first_dates = [date.fromisoformat(item["date"]) for item in preview.plans[0]["sessions"]]
    assert all(day >= start_on for day in first_dates)


def test_current_day_run_commitment_is_composed_without_a_backend_error(session):
    start = week_start_for(date.today())
    request = create_workout_request(session, {
        "week_start": start, "request_date": date.today(),
        "workout": {"activity_type": "run", "subtype": "easy", "distance_km": 6},
    })
    preview = build_plan_preview(session, PlanConfiguration(start_date=start, start_on=date.today()))
    linked = [item for item in preview.plans[0]["sessions"]
              if item.get("calendar_request_id") == str(request.id)]
    assert len(linked) == 1


def test_other_commitment_is_preserved_and_no_dance_is_invented(session):
    request = create_workout_request(session, dict(week_start=START, request_date=START,
        workout=dict(activity_type='other', description='Dance class', intensity='hard', duration_min=60)))
    session.commit()
    preview = build_plan_preview(session, PlanConfiguration(start_date=START))
    other = [p for plan in preview.plans for p in plan['sessions'] if p['type'] == 'mixed']
    assert len(other) == 1
    assert other[0]['calendar_request_id'] == str(request.id)
    assert other[0]['workout']['intensity'] == 'hard'
    assert all(p['type'] != 'dance' for plan in preview.plans for p in plan['sessions'])
    ids = accept_plan_preview(session, preview)
    session.commit()
    assert len(session.get(PlanVersion, ids[0]).sessions) == 5


def test_changed_inputs_reject_acceptance_without_partial_writes(session):
    preview = build_plan_preview(session, PlanConfiguration(start_date=START))
    create_workout_request(session, dict(week_start=START, request_date=START,
        workout=dict(activity_type='other', description='Class', intensity='easy')))
    session.commit()
    with pytest.raises(ValueError, match='changed'):
        accept_plan_preview(session, preview)
    assert session.scalar(select(func.count()).select_from(PlanVersion)) == 0
    assert session.scalar(select(func.count()).select_from(WeeklyTrainingTargets)) == 0


def test_failure_in_later_week_rolls_back_every_week(session, monkeypatch):
    preview = build_plan_preview(session, PlanConfiguration(start_date=START))
    from garmin_training import plan_workflow
    original = plan_workflow.accept_plan_version
    calls = []
    def fail_later(*args, **kwargs):
        calls.append(1)
        if len(calls) == 3:
            raise ValueError('synthetic later-week failure')
        return original(*args, **kwargs)
    monkeypatch.setattr(plan_workflow, 'accept_plan_version', fail_later)
    with pytest.raises(ValueError, match='later-week'):
        accept_plan_preview(session, preview)
    session.commit()
    assert session.scalar(select(func.count()).select_from(PlanVersion)) == 0
    assert session.scalar(select(func.count()).select_from(WeeklyTrainingTargets)) == 0


def test_one_week_override_preserves_other_weeks_and_fixed_sessions(session):
    config = PlanConfiguration(start_date=START)
    original = build_plan_preview(session, config)
    ids = accept_plan_preview(session, original)
    session.commit()
    week = START + timedelta(days=7)
    updated = config.model_copy(update={'overrides': (WeekOverride(week_start=week, run_days=1, strength_days=2),)})
    preview = build_plan_preview(session, updated, changed_week=week)
    assert sum(p['type'] == 'run' for p in preview.plans[1]['sessions']) == 1
    for i in (0, 2, 3):
        expected = plan_version_to_json(session.get(PlanVersion, ids[i]))['sessions']
        actual = [{k:v for k,v in p.items() if k != 'source_session_id'} for p in preview.plans[i]['sessions']]
        assert actual == expected
    accept_plan_preview(session, preview)
    session.commit()
    assert load_training_week(session, week, as_of=date.today()).targets.run_days == 1


def test_exact_zero_does_not_become_auto(session):
    preview = build_plan_preview(session, PlanConfiguration(start_date=START,
        rhythm=WeeklyRhythm(run_days=0, strength_days=0)))
    assert all(not plan['sessions'] for plan in preview.plans)


def test_tampered_preview_cannot_be_accepted(session):
    preview = build_plan_preview(session, PlanConfiguration(start_date=START))
    plans = deepcopy(preview.plans)
    plans[0]['sessions'][0]['session'] = 'Unexpected replacement'
    with pytest.raises(ValueError, match='contents changed'):
        accept_plan_preview(session, preview.model_copy(update={'plans':plans}))
    assert session.scalar(select(func.count()).select_from(PlanVersion)) == 0


def test_auto_reduces_for_a_short_current_week_without_changing_exact_counts(session):
    start = week_start_for(date.today())
    cutoff = start + timedelta(days=5)
    preview = build_plan_preview(session, PlanConfiguration(start_date=start), cutoff=cutoff)
    first = preview.resolved_targets[0]
    assert first.run_days + first.strength_days <= 2
    assert preview.configuration.rhythm.run_days is None
    assert preview.resolved_targets[1].run_days == 2
    with pytest.raises(ValueError):
        build_plan_preview(session, PlanConfiguration(start_date=start,
            rhythm=WeeklyRhythm(run_days=2, strength_days=2)), cutoff=cutoff)


def test_manual_edits_keep_configuration_and_are_protected_on_replan(session):
    from garmin_training.manual_planning import change_accepted_workout
    config = PlanConfiguration(start_date=START)
    ids = accept_plan_preview(session, build_plan_preview(session, config))
    session.commit()
    workout = next(p for p in session.get(PlanVersion, ids[0]).sessions if p.session_type == 'run')
    changed = change_accepted_workout(session, workout.id, changes={'session':'My edited run'})
    session.commit()
    assert saved_plan_configuration(session, START) == config
    updated = config.model_copy(update={'overrides': (WeekOverride(week_start=START, run_days=1, strength_days=2),)})
    preview = build_plan_preview(session, updated, changed_week=START)
    assert any(p['session'] == 'My edited run' for p in preview.plans[0]['sessions'])
    assert sum(p['type'] == 'run' for p in preview.plans[0]['sessions']) == 1
    before_other_weeks = tuple(ids[1:])
    accepted = accept_plan_preview(session, preview)
    session.commit()
    assert len(accepted) == 1
    assert all(session.get(PlanVersion, identity).status == 'accepted' for identity in before_other_weeks)


def test_other_completion_keeps_explicit_category_and_unknown_actual_dose(session, monkeypatch):
    from garmin_training.training_feedback import record_session_outcome
    from garmin_training.weekly_validation_service import load_week_validation_input
    request = create_workout_request(session, dict(week_start=START, request_date=START,
        workout=dict(activity_type='other', description='Dance', intensity='hard', duration_min=60)))
    session.commit()
    ids = accept_plan_preview(session, build_plan_preview(session, PlanConfiguration(start_date=START)))
    session.commit()
    class FutureDate(date):
        @classmethod
        def today(cls):
            return START
    monkeypatch.setattr('garmin_training.training_feedback.date', FutureDate)
    workout = next(p for p in session.get(PlanVersion, ids[0]).sessions if p.calendar_request_id == request.id)
    outcome = record_session_outcome(session, workout.id, status='completed', actual_date=START)
    session.commit()
    actual = load_week_validation_input(session, START, as_of=START)
    assert next(p for p in actual.performed if p.outcome_id == outcome.id).category == 'other'
    assert outcome.actual_duration_min is None


def test_one_week_change_after_time_passes_leaves_earlier_uncompleted_history(session, monkeypatch):
    config = PlanConfiguration(start_date=START)
    ids = accept_plan_preview(session, build_plan_preview(session, config))
    session.commit()
    later = START + timedelta(days=8)
    class FutureDate(date):
        @classmethod
        def today(cls):
            return later
    monkeypatch.setattr('garmin_training.planning_inputs.date', FutureDate)
    changed_week = START + timedelta(days=14)
    updated = config.model_copy(update={'overrides': (WeekOverride(week_start=changed_week, run_days=1, strength_days=2),)})
    preview = build_plan_preview(session, updated, cutoff=later, changed_week=changed_week)
    accept_plan_preview(session, preview, as_of=later)
    session.commit()
    assert session.get(PlanVersion, ids[0]).status == 'accepted'
    assert all(s.outcome is None for s in session.get(PlanVersion, ids[0]).sessions)


def test_weekly_review_uses_plan_goal_without_rewriting_saved_goals(session):
    from garmin_training.goals import create_goal, list_goals
    from garmin_training.planning_domain import Goal
    from garmin_training.planning_inputs import load_input_snapshot
    create_goal(session, Goal(title='Long-term HYROX', focus_key='hyrox.performance', intent='prepare', priority=1))
    session.commit()
    config = PlanConfiguration(start_date=START, primary_goal='running.performance')
    accept_plan_preview(session, build_plan_preview(session, config))
    session.commit()
    snapshot = load_input_snapshot(session, START, START + timedelta(days=6))
    assert [goal['focus_key'] for goal in snapshot['goals']] == ['running.performance']
    assert [goal['focus_key'] for goal in snapshot['saved_goals']] == ['hyrox.performance']
    assert list_goals(session)[0].focus_key == 'hyrox.performance'


def test_fixed_strength_quantities_survive_every_week_handoff(session):
    request = create_workout_request(session, dict(week_start=START + timedelta(days=14),
        request_date=START + timedelta(days=14), workout=dict(activity_type='strength', subtype='upper_body',
                                                            duration_min=45, intensity='easy')))
    session.commit()
    preview = build_plan_preview(session, PlanConfiguration(start_date=START))
    item = next(p for p in preview.plans[2]['sessions'] if p.get('calendar_request_id') == str(request.id))
    assert item['duration_min'] == 45
    assert item['intensity'] == 'easy'
    assert item['workout']['subtype'] == 'upper_body'
    accept_plan_preview(session, preview)


def test_remove_unaccepted_commitment_removes_it_from_next_preview(session):
    request = create_workout_request(session, dict(
        week_start=START, request_date=START,
        workout=dict(activity_type="other", description="Climbing", intensity="moderate"),
    ))
    session.commit()
    remove_fixed_commitment(session, request.id)
    session.commit()
    assert get_workout_request(session, request.id) is None
    preview = build_plan_preview(session, PlanConfiguration(start_date=START))
    assert all(
        item.get("calendar_request_id") != str(request.id)
        for plan in preview.plans for item in plan["sessions"]
    )


def test_remove_accepted_commitment_creates_version_and_keeps_history(session):
    request = create_workout_request(session, dict(
        week_start=START, request_date=START,
        workout=dict(activity_type="other", description="Dance class", intensity="hard"),
    ))
    session.commit()
    accepted = accept_plan_preview(session, build_plan_preview(session, PlanConfiguration(start_date=START)))
    session.commit()
    original = session.get(PlanVersion, accepted[0])
    linked = next(item for item in original.sessions if item.calendar_request_id == request.id)
    replacement = remove_fixed_commitment(session, request.id)
    session.commit()
    assert replacement.status == "accepted"
    assert original.status == "superseded"
    assert any(item.id == linked.id for item in original.sessions)
    assert all(item.calendar_request_id != request.id for item in replacement.sessions)
    assert get_workout_request(session, request.id) is None


def test_skipped_recurring_occurrence_is_not_recreated(session):
    save_training_profile(session, {
        "legacy_preferences_reviewed": True,
        "commitments": [{
            "name": "Friday class", "weekday": 4, "starts_on": START,
            "workout": {"activity_type": "other", "description": "Friday class", "intensity": "moderate"},
        }],
    }, expected_revision=1)
    sync_recurring_week(session, START, as_of=date.today())
    request = list_workout_requests(session, START)[0]
    remove_fixed_commitment(session, request.id)
    sync_recurring_week(session, START, as_of=date.today())
    session.commit()
    assert list_workout_requests(session, START) == []
