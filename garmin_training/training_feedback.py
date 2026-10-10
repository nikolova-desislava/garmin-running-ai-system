from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import math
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
WORKOUT_FEELINGS = {"strong": "Felt strong", "neutral": "Neutral", "weak": "Felt weak"}
WORKOUT_DIFFICULTIES = {"easier": "Easier than expected", "as_expected": "As expected", "harder": "Harder than expected"}
RECOVERY_FEELINGS = {"great": "Great", "neutral": "Neutral", "low": "Low"}
RECOVERY_REASONS = {"poor_sleep": "Poor sleep", "low_energy": "Low energy", "soreness": "Soreness",
                    "injury": "Pain / injury concern", "other": "Other"}
WEAK_REASONS = {
    "sore_muscles": "Sore muscles",
    "pace_too_hard": "Pace felt too hard",
    "low_energy": "Low energy",
    "other": "Other",
}


def get_session_outcome(session: Session, planned: PlannedSession) -> SessionOutcome | None:
    """Resolve the original outcome through this session's version lineage."""
    seen = set()
    while planned is not None:
        if planned.id in seen:
            raise ValueError("Session lineage contains a cycle")
        seen.add(planned.id)
        if planned.outcome is not None:
            return planned.outcome
        # A new attempt after an explicit reschedule has its own outcome. Never
        # turn the original skipped/moved attempt into a later completion.
        if str(planned.supersedes_session_id) in planned.plan_version.planner_metadata.get('rescheduled_session_ids', []):
            return None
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
    moved_to_date: date | None = None,
    actual_duration_min: int | None = None,
    actual_distance_km: float | None = None,
    actual_interval_details: str | None = None,
    difficulty: str | None = None,
    perceived_intensity: str | None = None,
    perceived_exertion: float | None = None,
    feeling: str | None = None,
    weak_reasons: list[str] | None = None,
    change_reason: str | None = None,
    replacement_description: str | None = None,
    notes: str | None = None,
) -> SessionOutcome:
    """Create or update the user's outcome for an accepted planned session."""

    if status not in OUTCOME_STATUSES:
        raise ValueError(f"Unknown outcome status: {status}")
    if perceived_intensity is not None and perceived_intensity not in PERCEIVED_INTENSITIES:
        raise ValueError(f"Unknown perceived intensity: {perceived_intensity}")
    if actual_duration_min is not None and (
        isinstance(actual_duration_min, bool) or not isinstance(actual_duration_min, int)
        or actual_duration_min < 0
    ):
        raise ValueError("Actual duration must be a non-negative whole number of minutes")
    if perceived_exertion is not None and not 1 <= perceived_exertion <= 10:
        raise ValueError("Perceived exertion must be between 1 and 10")
    if actual_distance_km is not None and (
        isinstance(actual_distance_km, bool) or not isinstance(actual_distance_km, (int, float))
        or not math.isfinite(actual_distance_km) or actual_distance_km <= 0
    ):
        raise ValueError("Actual distance must be positive")
    if difficulty is not None and difficulty not in WORKOUT_DIFFICULTIES:
        raise ValueError("Unknown workout difficulty")
    if actual_interval_details is not None:
        if not isinstance(actual_interval_details, str):
            raise ValueError("Interval details must be text")
        actual_interval_details = actual_interval_details.strip() or None
        if actual_interval_details and len(actual_interval_details) > 2000:
            raise ValueError("Interval details must be at most 2000 characters")
    if feeling is not None and feeling not in WORKOUT_FEELINGS:
        raise ValueError(f"Unknown workout feeling: {feeling}")
    if weak_reasons is not None and (
        not isinstance(weak_reasons, list)
        or any(not isinstance(reason, str) or reason not in WEAK_REASONS for reason in weak_reasons)
    ):
        raise ValueError("Unknown reason for feeling weak")
    weak_reasons = list(dict.fromkeys(weak_reasons or []))
    if status in {"completed", "modified"} and weak_reasons and feeling != "weak":
        raise ValueError("Reasons for feeling weak require a weak feeling")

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
    if planned_session.plan_version.status != "accepted":
        raise ValueError("This plan version has been replaced. Select the current accepted workout for this week before recording feedback.")

    outcome = get_session_outcome(session, planned_session)
    if status == "moved":
        if moved_to_date is None:
            raise ValueError("Moving a session requires a destination date")
        if outcome is not None and outcome.status in {"completed", "modified"}:
            raise ValueError("A performed session cannot be moved")
        from garmin_training.manual_planning import change_accepted_workout
        change_accepted_workout(session, planned_session.id, changes={"date": moved_to_date},
                                as_of=date.today(), move_reason=change_reason, move_note=notes)
        return get_session_outcome(session, planned_session)
    if status == "skipped":
        actual_date = actual_duration_min = actual_distance_km = perceived_intensity = perceived_exertion = None
        actual_interval_details = difficulty = None
        feeling, weak_reasons = None, []
    else:
        actual_date = actual_date or planned_session.scheduled_date
    if outcome is None:
        outcome = SessionOutcome(planned_session=planned_session, status=status)
    outcome.status = status
    outcome.actual_date = actual_date
    outcome.actual_duration_min = actual_duration_min
    outcome.actual_distance_km = actual_distance_km
    outcome.actual_interval_details = actual_interval_details
    outcome.difficulty = difficulty
    outcome.perceived_intensity = perceived_intensity
    outcome.perceived_exertion = perceived_exertion
    outcome.feeling = feeling
    outcome.weak_reasons = weak_reasons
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
    energy: int | None = None,
    leg_freshness: int | None = None,
    sleep_quality: int | None = None,
    motivation: int | None = None,
    feeling: str | None = None,
    reasons: list[str] | None = None,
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
    if feeling is not None and feeling not in RECOVERY_FEELINGS:
        raise ValueError("Unknown recovery feeling")
    if reasons is not None and (not isinstance(reasons, list) or any(
            not isinstance(reason, str) or reason not in RECOVERY_REASONS for reason in reasons)):
        raise ValueError("Unknown recovery reason")
    reasons = list(dict.fromkeys(reasons or []))
    if feeling is None and reasons:
        raise ValueError("Recovery reasons require a feeling")
    if feeling is None and not any(value is not None for value in ratings.values()):
        raise ValueError("Choose a recovery feeling")
    if feeling != 'low' and any(reason != 'injury' for reason in reasons):
        raise ValueError("These reasons require a low recovery feeling")
    for name, value in ratings.items():
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 5):
            raise ValueError(f"{name} must be between 1 and 5")
    if available_time_min is not None and available_time_min < 0:
        raise ValueError("Available time cannot be negative")

    checkin = RecoveryCheckIn(
        checked_in_at=checked_in_at or datetime.now(timezone.utc),
        energy=energy,
        leg_freshness=leg_freshness,
        sleep_quality=sleep_quality,
        motivation=motivation,
        feeling=feeling,
        reasons=reasons if feeling is not None else None,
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

    if days < 1:
        raise ValueError("Feedback window must contain at least one day")
    end_date = as_of or datetime.now(timezone.utc).date()
    start_date = end_date - timedelta(days=days - 1)
    return list(
        session.scalars(
            select(SessionOutcome)
            .join(PlannedSession)
            .where(func.coalesce(SessionOutcome.actual_date, PlannedSession.scheduled_date).between(start_date, end_date))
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
    """Use UTC day boundaries; default cutoff is now, explicit as_of is day-end."""

    if days < 1:
        raise ValueError("Feedback window must contain at least one day")
    end = datetime.combine(as_of, time.max, tzinfo=timezone.utc) if as_of else datetime.now(timezone.utc)
    start = datetime.combine(end.date() - timedelta(days=days - 1), time.min, tzinfo=timezone.utc)
    return list(
        session.scalars(
            select(RecoveryCheckIn)
            .where(RecoveryCheckIn.checked_in_at.between(start, end))
            .order_by(RecoveryCheckIn.checked_in_at.desc())
        ).all()
    )


def latest_recovery_checkin(
    session: Session, *, days: int = 14, as_of: date | None = None,
) -> RecoveryCheckIn | None:
    checkins = get_recent_checkins(session, days=days, as_of=as_of)
    return checkins[0] if checkins else None


def format_recent_feedback_context(session: Session, *, days: int = 14, as_of: date | None = None) -> str:
    """Format factual feedback for the planner without adding interpretation."""

    outcomes = get_recent_outcomes(session, days=days, as_of=as_of)
    checkins = get_recent_checkins(session, days=days, as_of=as_of)
    lines = ["# Recent Training Feedback"]

    lines.append("\n## Session Outcomes")
    lines.append(
        "Workout feelings and reasons are subjective user reports, not RPE or measured performance. "
        "Do not infer pace targets or a need to reduce training from a feeling alone."
    )
    if not outcomes:
        lines.append("- No recorded outcomes in this period.")
    for outcome in outcomes:
        planned = outcome.planned_session
        actual_day = outcome.actual_date or planned.scheduled_date
        details = [outcome.status]
        if outcome.actual_duration_min is not None:
            details.append(f"{outcome.actual_duration_min} min")
        if outcome.actual_distance_km is not None:
            details.append(f"{outcome.actual_distance_km:g} km actual")
        if outcome.difficulty is not None:
            details.append(f"difficulty {WORKOUT_DIFFICULTIES[outcome.difficulty]}")
        if outcome.perceived_exertion is not None:
            details.append(f"RPE {outcome.perceived_exertion:g}/10")
        if outcome.feeling is not None:
            details.append(WORKOUT_FEELINGS[outcome.feeling])
        lines.append(f"- {actual_day.isoformat()}: {planned.name} — {', '.join(details)}")
        if outcome.weak_reasons:
            lines.append("  - user-reported reasons: " + ", ".join(WEAK_REASONS[reason] for reason in outcome.weak_reasons))
        if outcome.change_reason:
            lines.append(f"  - change reason: {outcome.change_reason}")
        if outcome.replacement_description:
            lines.append(f"  - replacement: {outcome.replacement_description}")
        if outcome.actual_interval_details:
            lines.append(f"  - actual interval details: {outcome.actual_interval_details}")
        if outcome.notes:
            lines.append(f"  - notes: {outcome.notes}")

    from garmin_training.db.models import CalendarWorkoutRequest
    end = as_of or date.today()
    linked = {o.planned_session.calendar_request_id for o in outcomes
              if o.status in {"completed", "modified"}}
    direct = session.scalars(select(CalendarWorkoutRequest).where(
        CalendarWorkoutRequest.completed_on.between(end - timedelta(days=days - 1), end)
    ).order_by(CalendarWorkoutRequest.completed_on, CalendarWorkoutRequest.id))
    for item in direct:
        if item.id not in linked:
            actuals = []
            if item.actual_duration_min is not None:
                actuals.append(f"{item.actual_duration_min} min")
            if item.actual_distance_km is not None:
                actuals.append(f"{item.actual_distance_km:g} km actual")
            if item.actual_difficulty is not None:
                actuals.append(f"difficulty {WORKOUT_DIFFICULTIES[item.actual_difficulty]}")
            suffix = ", ".join(actuals) if actuals else "Actual distance, duration and effort were not supplied."
            lines.append(
                f"- {item.completed_on.isoformat()}: {item.activity_type} — user-confirmed completed. {suffix}"
            )
            if item.actual_interval_details:
                lines.append(f"  - actual interval details: {item.actual_interval_details}")

    lines.append("\n## Recovery Check-ins")
    if not checkins:
        lines.append("- No recorded check-ins in this period.")
    for checkin in checkins:
        if checkin.feeling:
            lines.append(f"- {checkin.checked_in_at.date().isoformat()}: self-reported recovery {RECOVERY_FEELINGS[checkin.feeling]}")
            if checkin.reasons:
                lines.append("  - user-reported reasons: " + ", ".join(RECOVERY_REASONS[r] for r in checkin.reasons))
        if any(getattr(checkin, key) is not None for key in ('energy', 'leg_freshness', 'sleep_quality', 'motivation')):
            ratings = ', '.join(f'{label} {getattr(checkin, key)}/5' for key, label in (
                ('energy', 'energy'), ('leg_freshness', 'legs'), ('sleep_quality', 'sleep'), ('motivation', 'motivation'))
                if getattr(checkin, key) is not None)
            lines.append(f"- {checkin.checked_in_at.date().isoformat()}: {ratings}")
        if checkin.pain_warning:
            lines.append(f"  - user-reported warning: {checkin.pain_warning}")
        if checkin.available_time_min is not None:
            lines.append(f"  - available time: {checkin.available_time_min} min")
        if checkin.notes:
            lines.append(f"  - notes: {checkin.notes}")

    return "\n".join(lines) + "\n"
