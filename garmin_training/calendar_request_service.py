"""CRUD and explicit date moves for user-entered calendar requests.

Callers own the SQLAlchemy session and transaction: writes flush but never commit.
Returned Pydantic records can outlive the session. These functions do not create
plans, enforce weekly targets, schedule workouts, or invoke an LLM.
"""

from datetime import date, timedelta
from typing import Any
from uuid import UUID

from pydantic import BaseModel, TypeAdapter
from sqlalchemy import select
from sqlalchemy.orm import Session

from garmin_training.calendar_requests import (
    CalendarWorkoutRequest,
    StoredCalendarWorkoutRequest,
    WorkoutInput,
)
from garmin_training.db.models import CalendarWorkoutRequest as RequestRow


_WORKOUT_ADAPTER = TypeAdapter(WorkoutInput)
_ID_ADAPTER = TypeAdapter(UUID)
_WORKOUT_FIELDS = ("activity_type", "subtype", "distance_km", "duration_min", "intensity", "description")


class WorkoutRequestNotFoundError(LookupError):
    """The requested calendar entry no longer exists."""


def _record(row: RequestRow) -> StoredCalendarWorkoutRequest:
    return StoredCalendarWorkoutRequest(
        id=row.id,
        week_start=row.week_start,
        request_date=row.request_date,
        workout={field: getattr(row, field) for field in _WORKOUT_FIELDS
                 if getattr(row, field) is not None},
    )


def _write_row(session: Session, request_id: UUID | str) -> RequestRow:
    request_id = _ID_ADAPTER.validate_python(request_id)
    row = session.scalar(
        select(RequestRow)
        .where(RequestRow.id == request_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise WorkoutRequestNotFoundError(f"Calendar workout request not found: {request_id}")
    from garmin_training.calendar_completion import request_completion_dates
    if request_id in request_completion_dates(session, [request_id]):
        raise ValueError("This workout is completed. Undo its completion before editing, moving or deleting the request.")
    return row


def create_workout_request(
    session: Session, request: CalendarWorkoutRequest | dict[str, Any],
) -> StoredCalendarWorkoutRequest:
    """Validate and insert one dated request; duplicates on the same date are allowed."""
    # Revalidate model instances too: model_copy/model_construct can bypass validation.
    values = request.model_dump() if isinstance(request, BaseModel) else request
    validated = CalendarWorkoutRequest.model_validate(values)
    row = RequestRow(
        week_start=validated.week_start,
        request_date=validated.request_date,
        **validated.workout.model_dump(),
    )
    session.add(row)
    session.flush()
    return _record(row)


def get_workout_request(session: Session, request_id: UUID | str) -> StoredCalendarWorkoutRequest | None:
    """Load one request, returning None if absent; never create a row on a read."""
    row = session.get(RequestRow, _ID_ADAPTER.validate_python(request_id), populate_existing=True)
    return _record(row) if row is not None else None


def list_workout_requests(session: Session, week_start: date | str) -> list[StoredCalendarWorkoutRequest]:
    """Load a selected Monday–Sunday week, ordered by date then stable ID."""
    start = CalendarWorkoutRequest.require_calendar_date(week_start)
    start = CalendarWorkoutRequest.require_monday(start)
    rows = session.scalars(
        select(RequestRow)
        .where(RequestRow.week_start == start)
        .order_by(RequestRow.request_date, RequestRow.id)
        .execution_options(populate_existing=True)
    )
    return [_record(row) for row in rows]


def update_workout_request(
    session: Session, request_id: UUID | str, workout: WorkoutInput | dict[str, Any],
) -> StoredCalendarWorkoutRequest:
    """Replace workout details, keeping ID/date/week unchanged.

    Submit all desired details (not a partial patch). Omitted or null optional
    fields become unspecified. Changing activity clears fields from the old type.
    Use move_workout_request separately to change the date.
    """
    values = workout.model_dump() if isinstance(workout, BaseModel) else workout
    validated = _WORKOUT_ADAPTER.validate_python(values)
    row = _write_row(session, request_id)
    from garmin_training.recurring_calendar import mark_occurrence_exception
    mark_occurrence_exception(session, row.id)
    details = validated.model_dump()
    for field in _WORKOUT_FIELDS:
        setattr(row, field, details.get(field))
    session.flush()
    return _record(row)


def move_workout_request(
    session: Session, request_id: UUID | str, new_date: date | str,
) -> StoredCalendarWorkoutRequest:
    """Move only the date, deriving its Monday week even across month/year boundaries.

    Can back a calendar drag or date picker. Same-date moves are valid and multiple
    entries may occupy the destination. No target or recovery-spacing checks yet.
    """
    destination = CalendarWorkoutRequest.require_calendar_date(new_date)
    start = destination - timedelta(days=destination.weekday())
    row = _write_row(session, request_id)
    from garmin_training.recurring_calendar import mark_occurrence_exception
    mark_occurrence_exception(session, row.id)
    row.request_date = destination
    row.week_start = start
    session.flush()
    return _record(row)


def delete_workout_request(session: Session, request_id: UUID | str) -> None:
    """Delete one request by its ID; raise a clear error if it is already absent."""
    row = _write_row(session, request_id)
    from garmin_training.recurring_calendar import mark_occurrence_exception
    mark_occurrence_exception(session, row.id, deleted=True)
    session.delete(row)
    session.flush()
