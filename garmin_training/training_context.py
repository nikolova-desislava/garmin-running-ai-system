"""Read-only setup preview using the same personal context as planning."""

from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy.orm import Session

from garmin_training.athlete_state import AthleteStateSnapshot, build_athlete_state_snapshot
from garmin_training.goals import list_goals
from garmin_training.planning_domain import Goal
from garmin_training.training_feedback import format_recent_feedback_context
from garmin_training.training_profile import SavedTrainingProfile, get_training_profile
from garmin_training.planning_profile import load_planning_profile
from garmin_training.running_pace import pace_profile_from_state
from garmin_training.running_trajectory import RunningPolicyPreview
from garmin_training.training_outlook import RollingPlanningHorizon
from garmin_training.training_workspace import TrainingWeek, load_training_week


@dataclass(frozen=True)
class TrainingContext:
    as_of: date
    factual_cutoff: date
    profile: SavedTrainingProfile | None
    goals: tuple[Goal, ...]
    week: TrainingWeek
    feedback: str
    missing: tuple[str, ...]
    planning_profile: dict
    athlete_state: AthleteStateSnapshot
    outlook_horizon: RollingPlanningHorizon
    running_policy_preview: RunningPolicyPreview
    history_status: str = "unavailable"


def build_training_context(session: Session, week_start: date, *, as_of: date,
                           accepted_plan_id: UUID | None = None) -> TrainingContext:
    """Collect the current planner preview and the separate stage-one state preview."""
    # Selecting a future week changes the commitment horizon, never the factual
    # cutoff. The projection records current profile/goal revisions and includes
    # only dated observations through this explicit cutoff.
    factual_cutoff = as_of
    outlook_horizon = RollingPlanningHorizon.four_weeks(
        week_start, factual_cutoff=factual_cutoff)
    with session.no_autoflush:
        profile = get_training_profile(session)
        goals = list_goals(session, include_archived=False)
        week = load_training_week(session, week_start, as_of=as_of, accepted_plan_id=accepted_plan_id)
        # A future selected week must not move the factual feedback cutoff forward.
        cutoff = min(as_of, week_start + timedelta(days=6))
        feedback = format_recent_feedback_context(session, as_of=cutoff)
        planning_profile = load_planning_profile(session, as_of=as_of)
        athlete_state = build_athlete_state_snapshot(
            session, cutoff=factual_cutoff,
            commitment_start=outlook_horizon.start_date,
            commitment_end=outlook_horizon.end_date,
        )
        pace_profile = pace_profile_from_state(athlete_state)
    missing = ["Imported activity history is not connected to this preview yet."]
    if profile is None:
        missing.append("Training profile has not been saved.")
    else:
        if profile.profile.mileage is None:
            missing.append("Average weekly running distance is not known.")
        elif profile.profile.mileage.period_end < as_of - timedelta(days=28):
            missing.append("Self-reported running distance is more than four weeks old; review before using it.")
        if profile.profile.gym_access is None:
            missing.append("Equipment access is not known.")
    if not any(goal.status == "active" for goal in goals):
        missing.append("No active goals are configured.")
    policy_unknowns = []
    if pace_profile is None:
        policy_unknowns.append(
            "No dated current benchmark is available, so pace ranges remain unknown; use RPE."
        )
    elif pace_profile.freshness == "stale":
        policy_unknowns.append(
            "The available benchmark is stale, so pace ranges remain unavailable until it is refreshed."
        )
    running_policy_preview = RunningPolicyPreview(
        pace_profile=pace_profile,
        unknowns=tuple(policy_unknowns),
    )
    return TrainingContext(
        as_of=as_of, factual_cutoff=factual_cutoff, profile=profile, goals=goals,
        week=week, feedback=feedback, missing=tuple(missing),
        planning_profile=planning_profile, athlete_state=athlete_state,
        outlook_horizon=outlook_horizon, running_policy_preview=running_policy_preview,
    )
