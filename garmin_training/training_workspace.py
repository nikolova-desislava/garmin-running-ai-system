"""Read-only projection used by the Training workspace and future API clients."""

from dataclasses import dataclass, field
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from garmin_training.calendar_request_service import list_workout_requests
from garmin_training.calendar_completion import request_completion_dates
from garmin_training.calendar_requests import CalendarWorkoutRequest, StoredCalendarWorkoutRequest
from garmin_training.db.models import PlanVersion, SessionOutcome, TrainingPlan
from garmin_training.planning_lifecycle import accepted_version, get_active_plan, get_plan_version
from garmin_training.training_feedback import get_session_outcome
from garmin_training.weekly_targets import WeeklyTargets, get_weekly_targets
from garmin_training.weekly_validation import WeekValidationResult
from garmin_training.weekly_validation_service import validate_saved_week


@dataclass(frozen=True)
class TrainingWeek:
    week_start: date
    targets: WeeklyTargets
    requests: list[StoredCalendarWorkoutRequest]
    validation: WeekValidationResult
    accepted: PlanVersion | None
    draft: PlanVersion | None
    outcomes: dict[UUID, SessionOutcome | None]
    completions: dict[UUID, date] = field(default_factory=dict)
    accepted_choices: list[PlanVersion] = field(default_factory=list)
    recurring_names: dict[UUID, str] = field(default_factory=dict)


def load_training_week(session: Session, week_start: date, *, as_of: date,
                       accepted_plan_id: UUID | None = None) -> TrainingWeek:
    """Load one week without changing records or relabeling original plan windows.

    The active plan is retained even outside the visible week so its original
    range can be explained. Only overlapping drafts are offered for review.
    Existing lifecycle loaders eagerly load relationships used after session close.
    """
    start = CalendarWorkoutRequest.require_monday(CalendarWorkoutRequest.require_calendar_date(week_start))
    with session.no_autoflush:
        plan = get_active_plan(session)
        current = accepted_version(plan) if plan else None
        # A selected week's accepted history remains accessible after another
        # week becomes globally active, including scoped reset/review actions.
        end = start + timedelta(days=6)
        selected_ids = session.scalars(select(PlanVersion.id).join(TrainingPlan).where(
            PlanVersion.status == 'accepted', TrainingPlan.start_date <= end,
            TrainingPlan.end_date >= start).order_by(
                ((TrainingPlan.start_date == start) & (TrainingPlan.end_date == end)).desc(),
                (TrainingPlan.status == 'active').desc(), PlanVersion.created_at.desc(), PlanVersion.id)).all()
        choices = [get_plan_version(session, identity) for identity in selected_ids]
        if choices:
            current = next((v for v in choices if v.training_plan_id == accepted_plan_id), choices[0])
        requests = list_workout_requests(session, start)
        from garmin_training.recurring_calendar import recurring_names
        outcomes = {item.id: get_session_outcome(session, item) for item in current.sessions} if current else {}
        draft_id = session.scalar(
            select(PlanVersion.id).join(TrainingPlan)
            .where(PlanVersion.status == "draft", TrainingPlan.start_date <= start + timedelta(days=6),
                   TrainingPlan.end_date >= start)
            .order_by(PlanVersion.created_at.desc(), PlanVersion.version_number.desc(), PlanVersion.id)
            .limit(1)
        )
        return TrainingWeek(
            week_start=start, targets=get_weekly_targets(session, start),
            requests=requests,
            validation=validate_saved_week(session, start, as_of=as_of),
            accepted=current, draft=get_plan_version(session, draft_id) if draft_id else None,
            outcomes=outcomes,
            completions=request_completion_dates(session, [r.id for r in requests], as_of=as_of),
            accepted_choices=choices,
            recurring_names=recurring_names(session, [r.id for r in requests]),
        )
