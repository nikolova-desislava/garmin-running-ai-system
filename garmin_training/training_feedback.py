from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from garmin_training.db.models import (
    PlanVersion,
    PlannedSession,
    RecoveryCheckIn,
    SessionOutcome,
    TrainingPlan,
)


OUTCOME_STATUSES = {"completed", "modified", "skipped", "moved"}
PERCEIVED_INTENSITIES = {"very_easy", "easy", "moderate", "hard", "variable"}


def get_session_outcome(session: Session, planned: PlannedSession) -> SessionOutcome | None:
    """Resolve the original outcome through this session's version lineage."""
    seen = set()
    while planned is not None:
        if planned.id in seen:
            raise ValueError("Session lineage contains a cycle")
        seen.add(planned.id)
        if planned.outcome is not None:
            return planned.outcome
        planned = session.get(PlannedSession, planned.supersedes_session_id) if planned.supersedes_session_id else None
    return None


def get_today_sessions(session: Session, *, on_date: date | None = None) -> list[PlannedSession]:
    """Return sessions from the accepted version of the active plan for one date."""

    target_date = on_date or date.today()
    return list(
        session.scalars(
            select(PlannedSession)
            .join(PlanVersion)
            .join(TrainingPlan)
            .where(
                TrainingPlan.status == "active",
                PlanVersion.status == "accepted",
                PlannedSession.scheduled_date == target_date,
            )
            .options(selectinload(PlannedSession.outcome))
            .order_by(PlannedSession.scheduled_time, PlannedSession.created_at)
        ).all()
    )


def record_session_outcome(
    session: Session,
    planned_session_id: UUID,
    *,
    status: str,
    actual_date: date | None = None,
    actual_duration_min: int | None = None,
    perceived_intensity: str | None = None,
    perceived_exertion: float | None = None,
    change_reason: str | None = None,
    replacement_description: str | None = None,
    notes: str | None = None,
) -> SessionOutcome:
    """Create or update the user's outcome for an accepted planned session."""

    if status not in OUTCOME_STATUSES:
        raise ValueError(f"Unknown outcome status: {status}")
    if perceived_intensity is not None and perceived_intensity not in PERCEIVED_INTENSITIES:
        raise ValueError(f"Unknown perceived intensity: {perceived_intensity}")
    if actual_duration_min is not None and actual_duration_min < 0:
        raise ValueError("Actual duration cannot be negative")
    if perceived_exertion is not None and not 1 <= perceived_exertion <= 10:
        raise ValueError("Perceived exertion must be between 1 and 10")

    planned_session = session.scalar(
        select(PlannedSession)
        .where(PlannedSession.id == planned_session_id)
        .options(
            joinedload(PlannedSession.plan_version).joinedload(PlanVersion.training_plan),
            selectinload(PlannedSession.outcome),
        )
    )
    if planned_session is None:
        raise ValueError(f"Planned session not found: {planned_session_id}")
    if planned_session.plan_version.status != "accepted" or planned_session.plan_version.training_plan.status != "active":
        raise ValueError("Outcomes can only be recorded against the active accepted plan")

    outcome = get_session_outcome(session, planned_session)
    if outcome is None:
        outcome = SessionOutcome(planned_session=planned_session, status=status)
    outcome.status = status
    outcome.actual_date = actual_date
    outcome.actual_duration_min = actual_duration_min
    outcome.perceived_intensity = perceived_intensity
    outcome.perceived_exertion = perceived_exertion
    outcome.change_reason = change_reason.strip() if change_reason and change_reason.strip() else None
    outcome.replacement_description = (
        replacement_description.strip()
        if replacement_description and replacement_description.strip()
        else None
    )
    outcome.notes = notes.strip() if notes and notes.strip() else None
    session.add(outcome)
    session.flush()
    return outcome


def create_recovery_checkin(
    session: Session,
    *,
    energy: int,
    leg_freshness: int,
    sleep_quality: int,
    motivation: int,
    checked_in_at: datetime | None = None,
    pain_warning: str | None = None,
    available_time_min: int | None = None,
    notes: str | None = None,
) -> RecoveryCheckIn:
    """Store subjective recovery context independently of wearable data."""

    ratings = {
        "energy": energy,
        "leg_freshness": leg_freshness,
        "sleep_quality": sleep_quality,
        "motivation": motivation,
    }
    for name, value in ratings.items():
        if not 1 <= value <= 5:
            raise ValueError(f"{name} must be between 1 and 5")
    if available_time_min is not None and available_time_min < 0:
        raise ValueError("Available time cannot be negative")

    checkin = RecoveryCheckIn(
        checked_in_at=checked_in_at or datetime.now(timezone.utc),
        energy=energy,
        leg_freshness=leg_freshness,
        sleep_quality=sleep_quality,
        motivation=motivation,
        pain_warning=pain_warning.strip() if pain_warning and pain_warning.strip() else None,
        available_time_min=available_time_min,
        notes=notes.strip() if notes and notes.strip() else None,
    )
    session.add(checkin)
    session.flush()
    return checkin


def get_recent_outcomes(
    session: Session,
    *,
    days: int = 14,
    as_of: date | None = None,
) -> list[SessionOutcome]:
    """Return recent outcomes ordered from newest to oldest."""

    start_date = (as_of or date.today()) - timedelta(days=days - 1)
    return list(
        session.scalars(
            select(SessionOutcome)
            .join(PlannedSession)
            .where(func.coalesce(SessionOutcome.actual_date, PlannedSession.scheduled_date) >= start_date)
            .options(joinedload(SessionOutcome.planned_session))
            .order_by(
                func.coalesce(SessionOutcome.actual_date, PlannedSession.scheduled_date).desc(),
                SessionOutcome.created_at.desc(),
            )
        ).all()
    )


def get_recent_checkins(
    session: Session,
    *,
    days: int = 14,
    as_of: date | None = None,
) -> list[RecoveryCheckIn]:
    """Return recent subjective check-ins ordered from newest to oldest."""

    start = datetime.combine((as_of or date.today()) - timedelta(days=days - 1), time.min, tzinfo=timezone.utc)
    return list(
        session.scalars(
            select(RecoveryCheckIn)
            .where(RecoveryCheckIn.checked_in_at >= start)
            .order_by(RecoveryCheckIn.checked_in_at.desc())
        ).all()
    )


def latest_recovery_checkin(session: Session) -> RecoveryCheckIn | None:
    return session.scalar(
        select(RecoveryCheckIn).order_by(RecoveryCheckIn.checked_in_at.desc()).limit(1)
    )


def format_recent_feedback_context(session: Session, *, days: int = 14) -> str:
    """Format factual feedback for the planner without adding interpretation."""

    outcomes = get_recent_outcomes(session, days=days)
    checkins = get_recent_checkins(session, days=days)
    lines = ["# Recent Training Feedback"]

    lines.append("\n## Session Outcomes")
    if not outcomes:
        lines.append("- No recorded outcomes in this period.")
    for outcome in outcomes:
        planned = outcome.planned_session
        actual_day = outcome.actual_date or planned.scheduled_date
        details = [outcome.status]
        if outcome.actual_duration_min is not None:
            details.append(f"{outcome.actual_duration_min} min")
        if outcome.perceived_exertion is not None:
            details.append(f"RPE {outcome.perceived_exertion:g}/10")
        lines.append(f"- {actual_day.isoformat()}: {planned.name} — {', '.join(details)}")
        if outcome.change_reason:
            lines.append(f"  - change reason: {outcome.change_reason}")
        if outcome.replacement_description:
            lines.append(f"  - replacement: {outcome.replacement_description}")
        if outcome.notes:
            lines.append(f"  - notes: {outcome.notes}")

    lines.append("\n## Recovery Check-ins")
    if not checkins:
        lines.append("- No recorded check-ins in this period.")
    for checkin in checkins:
        lines.append(
            f"- {checkin.checked_in_at.date().isoformat()}: energy {checkin.energy}/5, "
            f"legs {checkin.leg_freshness}/5, sleep {checkin.sleep_quality}/5, "
            f"motivation {checkin.motivation}/5"
        )
        if checkin.pain_warning:
            lines.append(f"  - user-reported warning: {checkin.pain_warning}")
        if checkin.available_time_min is not None:
            lines.append(f"  - available time: {checkin.available_time_min} min")
        if checkin.notes:
            lines.append(f"  - notes: {checkin.notes}")

    return "\n".join(lines) + "\n"
