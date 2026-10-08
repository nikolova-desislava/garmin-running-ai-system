"""Read-only adapter from saved calendar inputs and factual outcomes to validation."""

from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from garmin_training.calendar_request_service import list_workout_requests
from garmin_training.calendar_requests import CalendarWorkoutRequest
from garmin_training.calendar_completion import request_completion_dates
from garmin_training.db.models import CalendarWorkoutRequest as RequestRow
from garmin_training.training_feedback import get_recent_outcomes
from garmin_training.weekly_targets import get_weekly_targets
from garmin_training.weekly_validation import (
    Category, PerformedWorkout, WeekDayPolicy, WeekValidationInput, WeekValidationResult, validate_week,
)


def load_week_validation_input(
    session: Session,
    week_start: date | str,
    *,
    as_of: date,
    day_policy: WeekDayPolicy | None = None,
    outcome_categories: dict[UUID, Category] | None = None,
) -> WeekValidationInput:
    """No flush/commit, planning mutations or LLM calls, even with pending writes.

    Query actual outcome rows once, including those attached to older versions:
    lineage copies are prescriptions, not additional performances. Actual dates
    determine membership; absent legacy actual dates fall back to scheduled dates.
    Modified outcomes lack a structured actual activity type, so require explicit
    classification rather than interpreting notes or assuming the planned sport.
    Overrides and day policies are transient; this function never persists them.
    Use a fresh session for a persisted-state view: no_autoflush prevents writes,
    but SQLAlchemy can still return already-loaded objects with pending edits.
    """
    start = CalendarWorkoutRequest.require_monday(CalendarWorkoutRequest.require_calendar_date(week_start))
    as_of = CalendarWorkoutRequest.require_calendar_date(as_of)
    end = min(start + timedelta(days=6), as_of)
    with session.no_autoflush:
        targets = get_weekly_targets(session, start)
        saved_requests = list_workout_requests(session, start)
        completed = request_completion_dates(session, [r.id for r in saved_requests], as_of=as_of)
        requests = [r for r in saved_requests if r.id not in completed]
        outcomes = get_recent_outcomes(session, days=(end - start).days + 1, as_of=end) if end >= start else []
        performed = []
        classifications = {"run": "run", "strength": "strength", "hyrox": "strength",
                           "dance": "dance", "rest": "recovery", "recovery": "recovery"}
        for outcome in outcomes:
            if outcome.status not in {"completed", "modified"}:
                continue
            planned = outcome.planned_session
            category = (outcome_categories or {}).get(outcome.id)
            if category is None:
                category = classifications.get(planned.session_type, "unknown") if outcome.status == "completed" else "unknown"
                if outcome.status == "completed" and (planned.workout or {}).get("activity_type") == "other":
                    category = "other"
            performed.append(PerformedWorkout(outcome_id=outcome.id,
                                              performed_date=outcome.actual_date or planned.scheduled_date,
                                              category=category))
        linked_ids = {o.planned_session.calendar_request_id for o in outcomes
                      if o.status in {"completed", "modified"}}
        direct_logs = session.scalars(select(RequestRow).where(RequestRow.completed_on.between(start, end))).all() if end >= start else []
        for row in direct_logs:
            if row.id not in linked_ids:
                performed.append(PerformedWorkout(outcome_id=row.id, performed_date=row.completed_on,
                                                  category=row.activity_type))
        return WeekValidationInput(targets=targets, as_of=as_of, requests=requests,
                                   performed=performed, day_policy=day_policy or WeekDayPolicy())


def validate_saved_week(session: Session, week_start: date | str, *, as_of: date,
                        day_policy: WeekDayPolicy | None = None,
                        outcome_categories: dict[UUID, Category] | None = None) -> WeekValidationResult:
    return validate_week(load_week_validation_input(session, week_start, as_of=as_of,
                         day_policy=day_policy, outcome_categories=outcome_categories))
