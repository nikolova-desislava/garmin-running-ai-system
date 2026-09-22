from datetime import date, datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from garmin_training.calendar_request_service import (
    WorkoutRequestNotFoundError,
    create_workout_request,
    delete_workout_request,
    get_workout_request,
    list_workout_requests,
    move_workout_request,
    update_workout_request,
)
from garmin_training.calendar_requests import CalendarWorkoutRequest, RunWorkoutInput, StoredCalendarWorkoutRequest
from garmin_training.db.models import CalendarWorkoutRequest as RequestRow
from test_calendar_request_storage import database, seed_existing_data, snapshot, storage  # noqa: F401


WEEK = date(2026, 9, 21)


def input_request(workout=None, **dates):
    return {"week_start": WEEK, "request_date": date(2026, 9, 24),
            "workout": workout or {"activity_type": "run"}, **dates}


@pytest.mark.parametrize("workout", [
    {"activity_type": "run"}, {"activity_type": "strength"}, {"activity_type": "dance"},
    {"activity_type": "run", "subtype": "long", "distance_km": 12.5, "intensity": "easy"},
    {"activity_type": "strength", "subtype": "hyrox", "duration_min": 45.5},
    {"activity_type": "dance", "duration_min": 60, "intensity": "moderate"},
    {"activity_type": "other", "description": "Mobility"},
])
def test_create_read_and_week_reload_return_detached_contracts(storage, workout):
    with Session(storage) as session:
        saved = create_workout_request(session, CalendarWorkoutRequest.model_validate(input_request(workout)))
        assert isinstance(saved, StoredCalendarWorkoutRequest)
        session.commit()
    storage.dispose()
    with Session(storage) as session:
        assert get_workout_request(session, str(saved.id)) == saved
        assert list_workout_requests(session, WEEK.isoformat()) == [saved]
    assert saved.workout.model_dump(exclude_none=True) == workout
    assert StoredCalendarWorkoutRequest.model_validate_json(saved.model_dump_json()) == saved


def test_empty_reads_are_read_only_and_weeks_are_sorted_and_isolated(storage):
    with Session(storage) as session:
        assert list_workout_requests(session, WEEK) == []
        assert get_workout_request(session, uuid4()) is None
        assert not session.new and not session.dirty
        assert session.scalars(select(RequestRow)).all() == []
        sunday = create_workout_request(session, input_request(request_date=date(2026, 9, 27)))
        monday = create_workout_request(session, input_request(request_date=WEEK))
        duplicate = create_workout_request(session, input_request(request_date=WEEK))
        other = create_workout_request(session, input_request(week_start=date(2026, 9, 28), request_date=date(2026, 9, 28)))
        session.commit()
    with Session(storage) as session:
        week = list_workout_requests(session, WEEK)
        assert week == sorted([sunday, monday, duplicate], key=lambda item: (item.request_date, item.id))
        assert monday.id != duplicate.id
        assert list_workout_requests(session, "2026-09-28") == [other]


def test_edit_clears_optional_fields_and_activity_changes_clear_old_fields(storage):
    with Session(storage) as session:
        initial = create_workout_request(session, input_request(
            {"activity_type": "run", "subtype": "long", "distance_km": 12, "intensity": "easy"}))
        edited = update_workout_request(session, initial.id, RunWorkoutInput(activity_type="run", distance_km=8))
        assert edited.workout.subtype is None and edited.workout.intensity is None
        assert edited.workout.distance_km == 8
        cleared = update_workout_request(session, initial.id, {"activity_type": "run", "distance_km": None})
        assert cleared.workout.distance_km is None
        for workout in [
            {"activity_type": "other", "description": "  Mobility  ", "duration_min": 15},
            {"activity_type": "strength", "subtype": "upper_body", "duration_min": 45},
            {"activity_type": "run", "distance_km": 6},
            {"activity_type": "dance"},
        ]:
            edited = update_workout_request(session, str(initial.id), workout)
            assert (edited.id, edited.request_date, edited.week_start) == (initial.id, initial.request_date, WEEK)
            assert edited.workout.activity_type == workout["activity_type"]
        session.commit()
    with Session(storage) as session:
        row = session.get(RequestRow, initial.id)
        assert row.subtype is None and row.distance_km is None and row.description is None
        assert row.duration_min is None and row.intensity is None
        assert get_workout_request(session, initial.id) == edited


@pytest.mark.parametrize("destination,expected_week", [
    ("2026-09-24", "2026-09-21"), ("2026-09-27", "2026-09-21"),
    ("2026-09-28", "2026-09-28"), ("2026-09-20", "2026-09-14"),
    ("2026-10-04", "2026-09-28"), ("2027-01-03", "2026-12-28"),
    ("2027-01-04", "2027-01-04"),
])
def test_move_preserves_details_and_id_and_reassigns_week(storage, destination, expected_week):
    with Session(storage) as session:
        initial = create_workout_request(session, input_request(
            {"activity_type": "run", "subtype": "intervals", "distance_km": 8, "intensity": "hard"}))
        destination_peer = create_workout_request(session, input_request(
            {"activity_type": "dance"}, week_start=expected_week, request_date=destination))
        moved = move_workout_request(session, initial.id, destination)
        assert moved.id == initial.id and moved.workout == initial.workout
        assert moved.request_date == date.fromisoformat(destination)
        assert moved.week_start == date.fromisoformat(expected_week)
        session.commit()
    with Session(storage) as session:
        assert get_workout_request(session, initial.id) == moved
        assert {item.id for item in list_workout_requests(session, expected_week)} == {initial.id, destination_peer.id}
        if expected_week != WEEK.isoformat():
            assert list_workout_requests(session, WEEK) == []


def test_delete_targets_one_id_and_missing_ids_have_clear_behavior(storage):
    with Session(storage) as session:
        first = create_workout_request(session, input_request())
        second = create_workout_request(session, input_request())
        delete_workout_request(session, first.id)
        session.commit()
    with Session(storage) as session:
        assert get_workout_request(session, first.id) is None
        assert list_workout_requests(session, WEEK) == [second]
        for operation in (
            lambda: delete_workout_request(session, first.id),
            lambda: move_workout_request(session, first.id, "2026-09-25"),
            lambda: update_workout_request(session, first.id, {"activity_type": "dance"}),
        ):
            with pytest.raises(WorkoutRequestNotFoundError, match="not found"):
                operation()
        session.commit()
        assert get_workout_request(session, second.id) == second


def test_validation_failures_leave_existing_state_and_transaction_usable(storage):
    with Session(storage) as session:
        original = create_workout_request(session, input_request())
        session.commit()
        invalid = CalendarWorkoutRequest.model_validate(input_request()).model_copy(
            update={"request_date": date(2026, 9, 28)})
        for bad in (invalid, input_request(week_start="2026-09-22"), input_request({"activity_type": "run", "distance_km": -1})):
            with pytest.raises(ValidationError):
                create_workout_request(session, bad)
        invalid_workout = RunWorkoutInput(activity_type="run").model_copy(update={"distance_km": float("nan")})
        for bad in (invalid_workout, {"activity_type": "strength", "subtype": "tempo"},
                    {"activity_type": "other"}, {"activity_type": "dance", "request_date": "2026-09-25"}):
            with pytest.raises(ValidationError):
                update_workout_request(session, original.id, bad)
        for bad_date in (datetime(2026, 9, 25), datetime(2026, 9, 25, tzinfo=timezone.utc),
                         "2026-09-25T00:00:00Z", None, "bad-date"):
            with pytest.raises(ValueError, match="calendar date"):
                move_workout_request(session, original.id, bad_date)
        for bad_week in ("2026-09-22", "2026-09-21T00:00:00Z"):
            with pytest.raises(ValueError):
                list_workout_requests(session, bad_week)
        with pytest.raises(ValidationError):
            delete_workout_request(session, "invalid-id")
        session.commit()
    with Session(storage) as session:
        assert list_workout_requests(session, WEEK) == [original]


def test_caller_can_rollback_each_mutation(storage):
    with Session(storage) as session:
        uncommitted = create_workout_request(session, input_request())
        session.rollback()
        assert get_workout_request(session, uncommitted.id) is None
        original = create_workout_request(session, input_request())
        session.commit()
        for operation in (
            lambda: update_workout_request(session, original.id, {"activity_type": "dance", "duration_min": 60}),
            lambda: move_workout_request(session, original.id, "2027-01-03"),
            lambda: delete_workout_request(session, original.id),
        ):
            operation()
            session.rollback()
            assert get_workout_request(session, original.id) == original


def test_crud_and_moves_preserve_all_plan_feedback_and_target_state(storage):
    seed_existing_data(storage)
    before = snapshot(storage)
    with Session(storage) as session:
        saved = create_workout_request(session, input_request())
        session.commit()
        assert snapshot(storage) == before
        update_workout_request(session, saved.id, {"activity_type": "run", "distance_km": 6})
        session.commit()
        assert snapshot(storage) == before
        move_workout_request(session, saved.id, "2026-09-28")
        session.commit()
        assert snapshot(storage) == before
        delete_workout_request(session, saved.id)
        session.commit()
        assert snapshot(storage) == before
