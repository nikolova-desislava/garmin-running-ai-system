"""Completion on calendar cards without generating/accepting an AI plan."""

from copy import deepcopy
from datetime import date
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from garmin_training.calendar_completion import complete_workout_request, request_completion_dates, undo_request_completion
from garmin_training.calendar_request_service import create_workout_request, delete_workout_request, get_workout_request, move_workout_request, update_workout_request
from garmin_training.db.models import CalendarWorkoutRequest, PlanVersion, SessionOutcome
from garmin_training.planning import generate_training_plan
from garmin_training.planning_inputs import load_input_snapshot, check_input_feasibility, ensure_snapshot_current
from garmin_training.planning_lifecycle import create_plan_draft, accept_plan_version
from garmin_training.training_feedback import format_recent_feedback_context, record_session_outcome
from garmin_training.weekly_targets import save_weekly_targets, WeeklyTargets
from garmin_training.weekly_validation_service import validate_saved_week
from test_calendar_planning import engine, requested_plan, MONDAY, SUNDAY
from test_planning_database_integration import FakeResponses, response_text
from test_planning_lifecycle import sample_plan

TODAY = date(2026, 9, 24)


@pytest.fixture(autouse=True)
def clock(engine, monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return TODAY
    for module in ("calendar_completion", "planning_inputs", "training_feedback"):
        monkeypatch.setattr(f"garmin_training.{module}.date", FixedDate)


@pytest.mark.parametrize("activity", ["run", "strength", "dance", "other"])
def test_direct_completion_is_idempotent_and_counts_without_plan_or_invented_metrics(engine, activity):
    with Session(engine) as session:
        details = {"activity_type": activity}
        if activity == "other":
            details["description"] = "Pilates"
        request = create_workout_request(session, {"week_start": MONDAY, "request_date": MONDAY, "workout": details})
        assert complete_workout_request(session, request.id) == MONDAY
        assert complete_workout_request(session, request.id) == MONDAY
        assert get_workout_request(session, request.id) == request
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 0
        assert session.scalar(select(func.count()).select_from(SessionOutcome)) == 0
        identity = request.id
        session.commit()
    with Session(engine) as session:
        assert request_completion_dates(session) == {identity: MONDAY}
        result = validate_saved_week(session, MONDAY, as_of=TODAY)
        assert result.feasible
        if activity != "other":
            assert result.progress[activity].performed_dates == (MONDAY,)
            assert result.progress[activity].requested_dates == ()
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY)
        assert snapshot["weeks"][0]["requests"] == []
        assert snapshot["weeks"][0]["completed_requests"] == [{"request_id": str(identity), "date": str(MONDAY), "activity_type": activity}]
        assert "Actual distance, duration and effort were not supplied" in format_recent_feedback_context(session, as_of=TODAY)


def test_direct_run_completion_stores_only_explicit_actual_details(engine):
    with Session(engine) as session:
        request = create_workout_request(session, {
            "week_start": MONDAY, "request_date": MONDAY,
            "workout": {"activity_type": "run", "distance_km": 6.0},
        })
        complete_workout_request(
            session, request.id, actual_distance_km=5.7, actual_duration_min=31,
            actual_difficulty="harder", actual_interval_details="3 x 800 m; walking recovery",
        )
        row = session.get(CalendarWorkoutRequest, request.id)
        assert row.actual_distance_km == 5.7
        assert row.actual_duration_min == 31
        assert row.actual_difficulty == "harder"
        assert row.actual_interval_details == "3 x 800 m; walking recovery"
        assert row.distance_km == 6.0  # prescribed amount remains separate
        undo_request_completion(session, request.id)
        assert row.actual_distance_km is row.actual_duration_min is row.actual_difficulty is None
        assert row.actual_interval_details is None


@pytest.mark.parametrize("fields, message", [
    ({"actual_distance_km": 0}, "distance"),
    ({"actual_duration_min": -1}, "duration"),
    ({"actual_difficulty": "terrible"}, "difficulty"),
])
def test_direct_completion_rejects_invalid_actual_details(engine, fields, message):
    with Session(engine) as session:
        request = create_workout_request(session, {
            "week_start": MONDAY, "request_date": MONDAY, "workout": {"activity_type": "run"},
        })
        with pytest.raises(ValueError, match=message):
            complete_workout_request(session, request.id, **fields)
        assert session.get(CalendarWorkoutRequest, request.id).completed_on is None


@pytest.mark.parametrize("mutation", ["edit", "move", "delete"])
def test_completed_requests_are_protected_until_explicit_undo(engine, mutation):
    with Session(engine) as session:
        request, _ = requested_plan(session)
        complete_workout_request(session, request.id)
        actions = {"edit": lambda: update_workout_request(session, request.id, {"activity_type": "dance"}),
                   "move": lambda: move_workout_request(session, request.id, TODAY),
                   "delete": lambda: delete_workout_request(session, request.id)}
        with pytest.raises(ValueError, match="completed"):
            actions[mutation]()
        assert get_workout_request(session, request.id) == request
        undo_request_completion(session, request.id)
        assert request_completion_dates(session) == {}
        actions[mutation]()


def test_future_missing_and_stale_requests_are_not_recorded(engine):
    with Session(engine) as session:
        request = create_workout_request(session, {"week_start": MONDAY, "request_date": SUNDAY,
                                                   "workout": {"activity_type": "run"}})
        with pytest.raises(ValueError, match="future"):
            complete_workout_request(session, request.id)
        with pytest.raises(LookupError):
            complete_workout_request(session, uuid4())
        move_workout_request(session, request.id, MONDAY)
        with pytest.raises(ValueError, match="changed elsewhere"):
            complete_workout_request(session, request.id, expected=request.model_dump(mode="json"))
        assert request_completion_dates(session) == {}


def test_linked_workout_uses_existing_feedback_and_counts_once(engine):
    with Session(engine) as session:
        request, payload = requested_plan(session)
        version = create_plan_draft(session, payload, rendered_markdown="")
        accept_plan_version(session, version.id)
        complete_workout_request(session, request.id)
        complete_workout_request(session, request.id)
        assert session.get(CalendarWorkoutRequest, request.id).completed_on is None
        outcome = session.scalar(select(SessionOutcome))
        assert outcome.status == "completed" and outcome.actual_date == MONDAY
        assert outcome.actual_duration_min is outcome.perceived_exertion is None
        assert session.scalar(select(func.count()).select_from(SessionOutcome)) == 1
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 1
        assert validate_saved_week(session, MONDAY, as_of=TODAY).progress["run"].accounted_days == 1
        with pytest.raises(ValueError, match="feedback"):
            undo_request_completion(session, request.id)


def test_completion_links_to_previous_accepted_week_after_active_week_changes(engine):
    from garmin_training.athlete_state import build_athlete_state_snapshot
    from garmin_training.manual_planning import change_accepted_workout
    with Session(engine) as session:
        request, payload = requested_plan(session)
        original = create_plan_draft(session, payload, rendered_markdown='')
        accept_plan_version(session, original.id)
        next_week = sample_plan()
        next_week.update(week_start='2026-09-28', week_end='2026-10-04')
        next_week['sessions'][0].update(date='2026-09-28')
        latest = create_plan_draft(session, next_week, rendered_markdown='')
        accept_plan_version(session, latest.id)
        assert original.status == 'accepted'
        assert original.training_plan.status == 'superseded'
        complete_workout_request(session, request.id, actual_distance_km=5.2, actual_difficulty='harder')
        complete_workout_request(session, request.id)
        identity, workout_id = request.id, original.sessions[0].id
        session.commit()
    with Session(engine) as session:
        assert session.get(CalendarWorkoutRequest, identity).completed_on is None
        outcomes = session.scalars(select(SessionOutcome)).all()
        assert len(outcomes) == 1
        assert outcomes[0].planned_session_id == workout_id
        assert outcomes[0].actual_distance_km == 5.2
        assert outcomes[0].difficulty == 'harder'
        assert outcomes[0].actual_duration_min is None
        state = build_athlete_state_snapshot(session, cutoff=TODAY,
                                             commitment_start=MONDAY, commitment_end=SUNDAY)
        assert len(state.actual_exposures) == 1
        assert state.actual_exposures[0].actual.distance_km == 5.2
        assert validate_saved_week(session, MONDAY, as_of=TODAY).progress['run'].accounted_days == 1
        with pytest.raises(ValueError, match='protected'):
            change_accepted_workout(session, workout_id, delete=True, as_of=TODAY)


def test_existing_feedback_is_not_overwritten_by_completion_click(engine):
    with Session(engine) as session:
        request, payload = requested_plan(session)
        version = create_plan_draft(session, payload, rendered_markdown="")
        accept_plan_version(session, version.id)
        outcome = record_session_outcome(session, version.sessions[0].id, status="modified", actual_date=date(2026, 9, 22),
                                         actual_duration_min=25, feeling="strong", notes="Confirmed actual")
        assert complete_workout_request(session, request.id) == date(2026, 9, 22)
        assert outcome.status == "modified" and outcome.actual_duration_min == 25 and outcome.feeling == "strong"
        assert outcome.notes == "Confirmed actual"


def test_completion_and_undo_invalidate_old_proposals_and_caller_can_rollback(engine):
    with Session(engine) as session:
        request, _ = requested_plan(session)
        session.commit()
        before = load_input_snapshot(session, MONDAY, SUNDAY)
        complete_workout_request(session, request.id)
        with pytest.raises(ValueError, match="fresh proposal"):
            ensure_snapshot_current(session, before)
        after = load_input_snapshot(session, MONDAY, SUNDAY)
        undo_request_completion(session, request.id)
        with pytest.raises(ValueError, match="fresh proposal"):
            ensure_snapshot_current(session, after)
        complete_workout_request(session, request.id)
        session.rollback()
        assert request_completion_dates(session) == {}


def test_confirmed_past_workouts_unblock_generation_of_remaining_week(engine, monkeypatch):
    with Session(engine) as session:
        run, _ = requested_plan(session)
        strength = create_workout_request(session, {"week_start": MONDAY, "request_date": date(2026, 9, 22),
                                                    "workout": {"activity_type": "strength"}})
        upcoming = create_workout_request(session, {"week_start": MONDAY, "request_date": TODAY,
                                                    "workout": {"activity_type": "run", "distance_km": 6}})
        save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=2, strength_days=1))
        with pytest.raises(ValueError, match="past"):
            check_input_feasibility(session, load_input_snapshot(session, MONDAY, SUNDAY))
        complete_workout_request(session, run.id)
        complete_workout_request(session, strength.id)
        check_input_feasibility(session, load_input_snapshot(session, MONDAY, SUNDAY))
        session.commit()
    payload = sample_plan()
    payload["sessions"][0].update(date=str(TODAY), day="Thursday", calendar_request_id=str(upcoming.id),
                                  workout=upcoming.workout.model_dump())
    responses = FakeResponses([response_text(payload)])
    monkeypatch.setattr("garmin_training.planning.openai_client", lambda: SimpleNamespace(responses=responses))
    result = generate_training_plan(week_start=MONDAY)
    with Session(engine) as session:
        version = session.get(PlanVersion, result.version_id)
        assert len(version.sessions) == 1 and version.sessions[0].scheduled_date == TODAY
        assert len(version.planner_metadata["input_snapshot"]["weeks"][0]["completed_requests"]) == 2
        accept_plan_version(session, version.id)


def test_completion_does_not_appear_as_future_performance(engine):
    with Session(engine) as session:
        request, _ = requested_plan(session)
        complete_workout_request(session, request.id)
        assert request_completion_dates(session, as_of=date(2026, 9, 20)) == {}
