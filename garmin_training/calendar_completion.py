"""User-confirmed request completion, independent of AI plan generation."""

from datetime import date
import math
from uuid import UUID

from sqlalchemy import func, select

from garmin_training.db.models import CalendarWorkoutRequest, PlannedSession, PlanVersion, SessionOutcome


def request_completion_dates(session, request_ids=None, *, as_of=None):
    """Include explicit request logs and recorded outcomes on linked prescriptions.

    Read-only; existing session outcomes take precedence over a direct request log.
    Never match unrelated workouts by date/type or infer actual quantities.
    """
    with session.no_autoflush:
        query = select(CalendarWorkoutRequest.id, CalendarWorkoutRequest.completed_on).where(
            CalendarWorkoutRequest.completed_on.is_not(None))
        if request_ids is not None:
            query = query.where(CalendarWorkoutRequest.id.in_(request_ids))
        result = dict(session.execute(query).all())
        outcomes = select(PlannedSession.calendar_request_id,
                          func.coalesce(SessionOutcome.actual_date, PlannedSession.scheduled_date)).join(
            SessionOutcome, SessionOutcome.planned_session_id == PlannedSession.id).where(
            PlannedSession.calendar_request_id.is_not(None), SessionOutcome.status.in_(["completed", "modified"]))
        if request_ids is not None:
            outcomes = outcomes.where(PlannedSession.calendar_request_id.in_(request_ids))
        result.update(session.execute(outcomes.order_by(SessionOutcome.created_at)).all())
        return {identity: day for identity, day in result.items() if as_of is None or day <= as_of}


def complete_workout_request(
    session, request_id: UUID, *, expected=None, as_of=None,
    actual_distance_km=None, actual_duration_min=None, actual_difficulty=None,
    actual_interval_details=None,
):
    """Record completion on the saved date. Caller commits; repeated clicks are safe."""
    from garmin_training.calendar_request_service import get_workout_request, WorkoutRequestNotFoundError
    from garmin_training.training_feedback import get_session_outcome, record_session_outcome

    row = session.scalar(select(CalendarWorkoutRequest).where(CalendarWorkoutRequest.id == request_id)
                         .with_for_update().execution_options(populate_existing=True))
    if row is None:
        raise WorkoutRequestNotFoundError("This workout request no longer exists")
    saved = get_workout_request(session, request_id)
    if expected is not None and saved.model_dump(mode="json") != expected:
        raise ValueError("This request changed elsewhere. Reopen its card before recording completion.")
    today = as_of or date.today()
    if row.request_date > today:
        raise ValueError("A future workout cannot be marked completed. Correct its date first.")
    if actual_distance_km is not None and (
        isinstance(actual_distance_km, bool) or not isinstance(actual_distance_km, (int, float))
        or not math.isfinite(actual_distance_km) or actual_distance_km <= 0
    ):
        raise ValueError("Actual distance must be positive")
    if actual_duration_min is not None and (
        isinstance(actual_duration_min, bool) or not isinstance(actual_duration_min, int)
        or actual_duration_min < 0
    ):
        raise ValueError("Actual duration must be a non-negative whole number of minutes")
    if actual_difficulty not in {None, "easier", "as_expected", "harder"}:
        raise ValueError("Unknown workout difficulty")
    if actual_interval_details is not None and not isinstance(actual_interval_details, str):
        raise ValueError("Interval details must be text")
    actual_interval_details = actual_interval_details.strip() if actual_interval_details is not None else None
    if actual_interval_details and len(actual_interval_details) > 2000:
        raise ValueError("Interval details must be at most 2000 characters")
    existing = request_completion_dates(session, [request_id])
    if request_id in existing:
        return existing[request_id]
    # A prescribed workout already has a feedback record location. Reuse it so
    # performed prescriptions remain protected and facts are not duplicated.
    # Other accepted weeks remain authoritative after the active-week pointer
    # moves. Reuse their feedback record instead of creating a direct completion.
    planned = session.scalars(select(PlannedSession).join(PlanVersion).where(
        PlannedSession.calendar_request_id == request_id, PlanVersion.status == "accepted")).all()
    if len(planned) > 1:
        raise ValueError("More than one accepted workout links to this request; record feedback on its card.")
    if planned:
        previous = get_session_outcome(session, planned[0])
        record_session_outcome(session, planned[0].id, status="completed", actual_date=row.request_date,
                               actual_distance_km=actual_distance_km,
                               actual_duration_min=actual_duration_min,
                               actual_interval_details=actual_interval_details or None,
                               difficulty=actual_difficulty,
                               notes=previous.notes if previous else None)
    else:
        row.completed_on = row.request_date
        row.actual_distance_km = actual_distance_km
        row.actual_duration_min = actual_duration_min
        row.actual_difficulty = actual_difficulty
        row.actual_interval_details = actual_interval_details or None
        session.flush()
    return row.request_date


def undo_request_completion(session, request_id: UUID):
    """Correct an accidental direct completion; linked outcomes use their feedback UI."""
    row = session.scalar(select(CalendarWorkoutRequest).where(CalendarWorkoutRequest.id == request_id)
                         .with_for_update().execution_options(populate_existing=True))
    if row is None:
        raise ValueError("This workout request no longer exists")
    linked = session.scalar(select(SessionOutcome.id).join(PlannedSession).where(
        PlannedSession.calendar_request_id == request_id, SessionOutcome.status.in_(["completed", "modified"])))
    if linked:
        raise ValueError("This completion has recorded workout feedback. Open the workout card to correct its feedback.")
    row.completed_on = None
    row.actual_distance_km = None
    row.actual_duration_min = None
    row.actual_difficulty = None
    row.actual_interval_details = None
    session.flush()
