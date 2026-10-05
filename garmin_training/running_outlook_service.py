"""Build, persist and adapt the approved four-week running outlook.

The first production policy is intentionally conservative. It holds the declared
running baseline steady, varies workout structure for a recorded purpose, and never
uses a planned or status-only completion quantity as actual exposure.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from hashlib import sha256
import json
from uuid import UUID, uuid5

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from garmin_training.athlete_state import (
    AthleteStateSnapshot,
    FutureCommitment,
    build_athlete_state_snapshot,
)
from garmin_training.calendar_requests import CalendarWorkoutRequest
from garmin_training.db.models import TrainingOutlookRevisionRecord
from garmin_training.planning_domain import SessionIntent
from garmin_training.running_pace import BenchmarkPaceProfile, PaceBandKey, RPEGuidance, pace_profile_from_state
from garmin_training.running_trajectory import (
    PlannedRunIntensity,
    RUNNING_TRAJECTORY_POLICY_ID,
    RunSegment,
    RunWorkoutStructure,
    RunningProgressionTrajectory,
    RunningSessionIntention,
    RunningWeekTrajectory,
    SegmentRecovery,
    TrajectoryBasisReference,
    TrajectoryDecision,
    TrajectoryTarget,
)
from garmin_training.training_outlook import (
    OutlookRevisionReference,
    RollingPlanningHorizon,
    TrainingOutlookRevision,
)
from garmin_training.weekly_validation import WeekValidationInput, describe_conflict, validate_week
from garmin_training.weekly_validation_service import load_week_validation_input


OUTLOOK_BUILDER_VERSION = "running-outlook-builder-v1"
_IDENTITY_NAMESPACE = UUID("e2a9d67d-7144-4e4b-a49f-3799471803fb")
_STRUCTURE_CYCLE_START = date(2026, 1, 5)


class OutlookBuildInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    state: AthleteStateSnapshot
    horizon: RollingPlanningHorizon
    weeks: tuple[WeekValidationInput, ...]
    manual_removed: tuple[tuple[date, str], ...] = ()


def _identity(kind: str, *parts: object) -> UUID:
    return uuid5(_IDENTITY_NAMESPACE, ":".join([kind, *(str(part) for part in parts)]))


def _declared(state: AthleteStateSnapshot, metric: str):
    return next((item for item in state.declared_baseline if item.metric == metric), None)


def _basis(state: AthleteStateSnapshot) -> tuple[TrajectoryBasisReference, ...]:
    values = []
    for item in state.declared_baseline:
        values.append(TrajectoryBasisReference(
            kind="declared_baseline",
            reference_id=f"{item.source.source_id}:{item.metric}",
            note="Self-reported baseline; completed actual dose may remain unknown.",
        ))
    if state.capability_observations:
        observation = state.capability_observations[-1]
        values.append(TrajectoryBasisReference(
            kind="capability_observation",
            reference_id=(
                f"{observation.source.source_id}:{observation.kind}:"
                f"{observation.observed_on.isoformat()}"
            ),
            note="Dated self-reported benchmark used only for pace guidance.",
        ))
    for item in state.recovery_observations[-1:]:
        values.append(TrajectoryBasisReference(
            kind="recovery_observation",
            reference_id=item.source.source_id,
            note="Latest explicit recovery check-in.",
        ))
    if not values:
        values.append(TrajectoryBasisReference(
            kind="missing_data",
            reference_id="profile:running-baseline-missing",
            note="No saved running baseline; only explicit weekly counts can be used.",
        ))
    return tuple(values)


def _current_row(
    session: Session,
    *,
    for_update: bool = False,
) -> TrainingOutlookRevisionRecord | None:
    with session.no_autoflush:
        statement = select(TrainingOutlookRevisionRecord).where(
            TrainingOutlookRevisionRecord.status == "current"
        ).order_by(TrainingOutlookRevisionRecord.revision_number.desc())
        if for_update:
            statement = statement.with_for_update()
        return session.scalar(statement)


def get_current_training_outlook(
    session: Session,
    *,
    actionable_start: date | None = None,
) -> TrainingOutlookRevision | None:
    row = _current_row(session)
    if row is None or (actionable_start is not None and row.start_date != actionable_start):
        return None
    return TrainingOutlookRevision.model_validate(row.content)


def _manual_removed(
    session: Session,
    start: date,
    end: date,
) -> tuple[tuple[date, str], ...]:
    from garmin_training.db.models import PlanVersion, TrainingPlan

    rows = session.scalars(select(PlanVersion).join(TrainingPlan).where(
        TrainingPlan.start_date <= end,
        TrainingPlan.end_date >= start,
        PlanVersion.status == "accepted",
    ).order_by(PlanVersion.created_at, PlanVersion.version_number)).all()
    return tuple(sorted({
        (CalendarWorkoutRequest.require_calendar_date(item["date"]), item["category"])
        for row in rows
        for item in row.planner_metadata.get("manual_removed", [])
        if start <= CalendarWorkoutRequest.require_calendar_date(item["date"]) <= end
    }))


def load_outlook_build_input(session: Session, start: date, *, cutoff: date) -> OutlookBuildInput:
    start = CalendarWorkoutRequest.require_monday(
        CalendarWorkoutRequest.require_calendar_date(start)
    )
    cutoff = CalendarWorkoutRequest.require_calendar_date(cutoff)
    horizon = RollingPlanningHorizon.four_weeks(start, factual_cutoff=cutoff)
    state = build_athlete_state_snapshot(
        session,
        cutoff=cutoff,
        commitment_start=horizon.start_date,
        commitment_end=horizon.end_date,
    )
    weeks = tuple(
        load_week_validation_input(session, week.start_date, as_of=cutoff)
        for week in horizon.weeks
    )
    for week in weeks:
        result = validate_week(week)
        if result.conflicts:
            raise ValueError(
                "Resolve calendar inputs before creating an outlook: "
                + " ".join(dict.fromkeys(describe_conflict(item) for item in result.conflicts))
            )
    return OutlookBuildInput(
        state=state,
        horizon=horizon,
        weeks=weeks,
        manual_removed=_manual_removed(session, horizon.start_date, horizon.end_date),
    )


def _fingerprint(value: OutlookBuildInput) -> str:
    payload = {
        "builder": OUTLOOK_BUILDER_VERSION,
        "input": value.model_dump(mode="json"),
    }
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _pace_intensity(
    profile: BenchmarkPaceProfile | None,
    key: PaceBandKey,
) -> PlannedRunIntensity:
    if profile is not None and profile.freshness == "current":
        band = next(item for item in profile.bands if item.key == key)
        return PlannedRunIntensity(
            effort=band.effort,
            pace_band=band.key,
            pace=band.pace,
            pace_policy_id=profile.policy_id,
        )
    fallbacks = {
        "easy": RPEGuidance(
            minimum=2, maximum=4, description="Easy, relaxed and conversational.",
            talk_test="conversational",
        ),
        "controlled_moderate": RPEGuidance(
            minimum=4, maximum=5, description="Moderate and controlled.",
            talk_test="short_sentences",
        ),
        "threshold": RPEGuidance(
            minimum=6, maximum=7, description="Challenging but sustainably controlled.",
            talk_test="few_words",
        ),
        "interval": RPEGuidance(
            minimum=8, maximum=8, description="Hard and controlled; not all-out.",
            talk_test="few_words",
        ),
        "repetition": RPEGuidance(
            minimum=8, maximum=9, description="Very hard short work with full recovery.",
            talk_test="not_useful_for_short_repetitions",
        ),
    }
    return PlannedRunIntensity(effort=fallbacks[key])


def _segment(
    identity: str,
    sequence: int,
    kind: str,
    amount: float,
    unit: str,
    intensity: PlannedRunIntensity,
    *,
    repetitions: int = 1,
    recovery: SegmentRecovery | None = None,
) -> RunSegment:
    values = {
        "segment_id": identity,
        "sequence": sequence,
        "kind": kind,
        "repetitions": repetitions,
        "intensity": intensity,
        "recovery_between": recovery,
    }
    if unit == "km":
        values["distance_metres"] = float(round(amount * 1000, 3))
    else:
        values["duration_seconds"] = int(round(amount * 60))
    return RunSegment(**values)


def _continuous_structure(
    template_id: str,
    family: str,
    role: str,
    purpose: str,
    amount: float,
    unit: str,
    profile: BenchmarkPaceProfile | None,
    *,
    pattern: tuple[tuple[str, float, PaceBandKey], ...],
    variation: str,
) -> RunWorkoutStructure:
    segments = []
    allocated = 0.0
    for index, (kind, fraction, band) in enumerate(pattern, start=1):
        dose = amount - allocated if index == len(pattern) else round(amount * fraction, 3)
        allocated += dose
        segments.append(_segment(
            f"{template_id}-{index}", index, kind, dose, unit,
            _pace_intensity(profile, band),
        ))
    return RunWorkoutStructure(
        template_id=template_id,
        family=family,
        primary_role=role,
        purpose=purpose,
        segments=tuple(segments),
        variation_reasons=(variation,),
    )


def _repeated_structure(
    template_id: str,
    family: str,
    purpose: str,
    amount: float,
    unit: str,
    profile: BenchmarkPaceProfile | None,
    *,
    repetitions: int,
    band: PaceBandKey,
    recovery_seconds: int,
    variation: str,
) -> RunWorkoutStructure:
    recovery_total_min = recovery_seconds * (repetitions - 1) / 60
    recovery_total_km = 0.2 * (repetitions - 1)
    recovery_total = recovery_total_km if unit == "km" else recovery_total_min
    edge = round(amount * 0.2, 3)
    work_total = amount - edge * 2 - recovery_total
    if work_total <= 0:
        return _continuous_structure(
            "comfortable_easy", "easy_endurance", "easy",
            "Keep the dose easy because the available session is too short for controlled repetitions.",
            amount, unit, profile,
            pattern=(("easy", 1.0, "easy"),), variation="manage_fatigue",
        )
    recovery = SegmentRecovery(
        **({"distance_metres": 200.0} if unit == "km" else {"duration_seconds": recovery_seconds}),
        effort=_pace_intensity(profile, "easy").effort,
    )
    return RunWorkoutStructure(
        template_id=template_id,
        family=family,
        primary_role="quality",
        purpose=purpose,
        segments=(
            _segment("warm-up", 1, "warm_up", edge, unit, _pace_intensity(profile, "easy")),
            _segment(
                "work", 2, "work", work_total / repetitions, unit,
                _pace_intensity(profile, band), repetitions=repetitions, recovery=recovery,
            ),
            _segment("cool-down", 3, "cool_down", edge, unit, _pace_intensity(profile, "easy")),
        ),
        variation_reasons=(variation,),
    )


def _structure(
    role: str,
    structure_phase: int,
    amount: float,
    unit: str,
    profile: BenchmarkPaceProfile | None,
    *,
    conservative: bool,
    forced_subtype: str | None = None,
) -> RunWorkoutStructure:
    if forced_subtype == "long":
        role = "long"
    elif forced_subtype in {"tempo", "intervals"}:
        role = "quality"
    elif forced_subtype == "easy":
        role = "easy"
    if role == "easy" or conservative and role == "quality":
        return _continuous_structure(
            "comfortable_easy", "easy_endurance", "easy",
            "Accumulate relaxed conversational aerobic running.", amount, unit, profile,
            pattern=(("easy", 1.0, "easy"),),
            variation="manage_fatigue" if conservative and role == "quality" else "preserve_stimulus",
        )
    if role == "long":
        choice = "comfortable_long" if conservative else (
            "progressive_long" if structure_phase == 2 else
            "hotspot_long" if structure_phase == 4 else "comfortable_long"
        )
        if choice == "progressive_long":
            return _continuous_structure(
                choice, "long_run", "long",
                "Preserve the long-run role while adding a controlled progressive finish.",
                amount, unit, profile,
                pattern=(("easy", 0.7, "easy"), ("work", 0.3, "controlled_moderate")),
                variation="progress_one_dimension",
            )
        if choice == "hotspot_long":
            return _continuous_structure(
                choice, "long_run", "long",
                "Preserve the long-run role with one controlled middle section.",
                amount, unit, profile,
                pattern=(("easy", 0.4, "easy"), ("work", 0.3, "controlled_moderate"),
                         ("easy", 0.3, "easy")),
                variation="complement_current_emphasis",
            )
        return _continuous_structure(
            choice, "long_run", "long",
            "Develop endurance through a predominantly easy longer exposure.",
            amount, unit, profile,
            pattern=(("easy", 1.0, "easy"),), variation="preserve_stimulus",
        )
    if forced_subtype == "intervals":
        return _repeated_structure(
            "faster_aerobic_intervals", "faster_aerobic",
            "Complete the requested interval session as controlled faster-aerobic work.",
            amount, unit, profile, repetitions=5, band="interval", recovery_seconds=120,
            variation="preserve_stimulus",
        )
    if forced_subtype == "tempo" or structure_phase == 1:
        return _continuous_structure(
            "continuous_tempo", "controlled_stamina", "quality",
            "Establish controlled stamina without racing the workout.", amount, unit, profile,
            pattern=(("warm_up", 0.2, "easy"), ("work", 0.6, "threshold"),
                     ("cool_down", 0.2, "easy")),
            variation="preserve_stimulus",
        )
    if structure_phase == 2:
        return _repeated_structure(
            "cruise_intervals", "controlled_stamina",
            "Keep the same controlled-stamina purpose in repeatable work segments.",
            amount, unit, profile, repetitions=3, band="threshold", recovery_seconds=90,
            variation="progress_one_dimension",
        )
    if structure_phase == 3:
        return _repeated_structure(
            "faster_aerobic_intervals", "faster_aerobic",
            "Add a complementary controlled faster-aerobic stimulus.",
            amount, unit, profile, repetitions=5, band="interval", recovery_seconds=120,
            variation="complement_current_emphasis",
        )
    return _repeated_structure(
        "mixed_length_intervals", "mixed_intervals",
        "Vary repetition duration while preserving a controlled quality purpose.",
        amount, unit, profile, repetitions=5, band="interval", recovery_seconds=120,
        variation="complement_current_emphasis",
    )


def _roles(count: int) -> list[str]:
    if count <= 0:
        return []
    if count == 1:
        return ["easy"]
    if count == 2:
        return ["easy", "long"]
    values = ["easy", "quality", "long"]
    return [*values, *(["easy"] * (count - len(values)))]


def _role_for_commitment(item: FutureCommitment) -> str:
    if item.prescribed.subtype == "long":
        return "long"
    if item.prescribed.subtype in {"tempo", "intervals"} or item.prescribed.intensity == "hard":
        return "quality"
    return "easy"


def _demanding(item: FutureCommitment) -> bool:
    return item.activity_type in {"hyrox"} or item.prescribed.subtype == "hyrox" or (
        item.activity_type in {"strength", "dance"} and item.prescribed.intensity == "hard"
    )


def _select_date(
    role: str,
    week_start: date,
    cutoff: date,
    commitments: tuple[FutureCommitment, ...],
    selected: set[date],
    week_input: WeekValidationInput,
    removed: set[date],
    preferred_weekdays: tuple[int, ...] | None,
) -> date:
    recovery = {
        item.scheduled_date for item in commitments if item.activity_type in {"recovery", "rest"}
    } | set(week_input.day_policy.recovery_dates)
    unavailable = set(week_input.day_policy.unavailable_dates)
    run_dates = {item.scheduled_date for item in commitments if item.activity_type == "run"}
    counts = Counter(item.scheduled_date for item in commitments if item.activity_type != "recovery")
    hard_dates = {item.scheduled_date for item in commitments if _demanding(item)}
    preferences = {
        "quality": (1, 2, 3, 0, 4, 5, 6),
        "long": (6, 5, 4, 0, 3, 2, 1),
        "easy": (3, 0, 4, 2, 5, 6, 1),
    }[role]
    candidates = []
    for offset in range(7):
        day = week_start + timedelta(days=offset)
        if day <= cutoff or day in recovery or day in unavailable or day in removed:
            continue
        if day in run_dates or day in selected:
            continue
        multiple = week_input.day_policy.allow_multiple_sessions or day in week_input.day_policy.multiple_session_dates
        if counts[day] >= (2 if multiple else 1):
            continue
        score = preferences.index(day.weekday())
        if preferred_weekdays is not None and day.weekday() not in preferred_weekdays:
            score += 3
        if any(abs((day - other).days) == 1 for other in selected):
            score += 2
        if role in {"quality", "long"} and any(abs((day - other).days) <= 1 for other in hard_dates):
            score += 5
        if counts[day]:
            score += 1
        candidates.append((score, day))
    if not candidates:
        raise ValueError(
            f"Cannot schedule the remaining {role} run in the week of {week_start}. "
            "Review run count, unavailable/rest dates, commitments or manual removals."
        )
    return min(candidates)[1]


def _resolved_counts(value: OutlookBuildInput) -> tuple[int, ...]:
    frequency = _declared(value.state, "recent_runs_per_week")
    first = value.weeks[0].targets.run_days
    if first is None:
        if frequency is not None:
            first = int(frequency.value)
        else:
            committed = len({item.scheduled_date for item in value.state.future_commitments
                             if item.activity_type == "run" and
                             value.horizon.start_date <= item.scheduled_date <= value.horizon.weeks[0].end_date})
            if not committed:
                raise ValueError(
                    "Set the selected week's Run days target or save recent runs per week before creating an outlook."
                )
            first = committed
    return tuple(
        week.targets.run_days if week.targets.run_days is not None else first
        for week in value.weeks
    )


def _week_distance(
    baseline_km: float | None,
    baseline_frequency: int | None,
    run_days: int,
) -> float | None:
    if baseline_km is None or run_days == 0:
        return 0.0 if run_days == 0 else None
    if baseline_frequency and run_days < baseline_frequency:
        return round(baseline_km * run_days / baseline_frequency, 1)
    return round(baseline_km, 1)


def _amounts(
    roles: list[str],
    commitments: list[FutureCommitment | None],
    weekly_km: float | None,
    preferred_minutes: int | None,
    longest_km: float | None,
) -> tuple[tuple[float, str], ...]:
    if weekly_km is None or weekly_km < max(1.5 * len(roles), 1.5):
        base = float(preferred_minutes or 30)
        return tuple((round(base * (1.25 if role == "long" else 1.1 if role == "quality" else 1.0), 1),
                      "minutes") for role in roles)
    fixed = sum(item.prescribed.distance_km or 0.0 for item in commitments if item is not None)
    free_indices = [index for index, item in enumerate(commitments)
                    if item is None or item.prescribed.distance_km is None]
    result: list[tuple[float, str] | None] = [None] * len(roles)
    for index, item in enumerate(commitments):
        if item is not None and item.prescribed.distance_km is not None:
            result[index] = (float(item.prescribed.distance_km), "km")
    remaining = max(0.0, weekly_km - fixed)
    weights = {"easy": 1.0, "quality": 1.2, "long": 1.7}
    denominator = sum(weights[roles[index]] for index in free_indices)
    allocated: dict[int, float] = {}
    for index in free_indices:
        if remaining <= 0 or denominator == 0:
            minutes = float(preferred_minutes or 30)
            result[index] = (minutes, "minutes")
            continue
        distance = remaining * weights[roles[index]] / denominator
        if roles[index] == "long" and longest_km is not None:
            distance = min(distance, longest_km)
        allocated[index] = distance
    if allocated:
        deficit = remaining - sum(allocated.values())
        recipients = [index for index in allocated if roles[index] != "long"] or list(allocated)
        recipient_weight = sum(weights[roles[index]] for index in recipients)
        for index in recipients:
            allocated[index] += deficit * weights[roles[index]] / recipient_weight
        rounded = {index: round(max(1.0, distance), 1) for index, distance in allocated.items()}
        correction = round(remaining - sum(rounded.values()), 1)
        if correction and recipients:
            rounded[recipients[-1]] = round(max(1.0, rounded[recipients[-1]] + correction), 1)
        for index, distance in rounded.items():
            result[index] = (distance, "km")
    return tuple(result)


def build_running_trajectory(value: OutlookBuildInput) -> RunningProgressionTrajectory:
    state, horizon = value.state, value.horizon
    pace_profile = pace_profile_from_state(state)
    baseline = _declared(state, "average_run_distance_per_week")
    frequency = _declared(state, "recent_runs_per_week")
    longest = _declared(state, "longest_recent_run")
    counts = _resolved_counts(value)
    low_recovery = bool(state.recovery_observations and state.recovery_observations[-1].feeling == "low")
    active_limitation = bool(state.profile and state.profile.active_limitations)
    assumptions = [
        "The four-week volume is held from the saved self-reported baseline; no weekly fitness gain is assumed.",
        "Completion without explicit actual quantities supports continuity but does not prove the prescribed dose.",
    ]
    unknowns = []
    if baseline is None:
        unknowns.append("Average recent running distance is unknown; sessions use explicit time rather than invented distance.")
    if pace_profile is None or pace_profile.freshness == "stale":
        unknowns.append("Current benchmark pace guidance is unavailable; segment prescriptions use RPE and talk test.")
    if state.coverage and any(item.source == "imported_activity_history" and item.status == "unavailable"
                              for item in state.coverage):
        unknowns.append("Imported activity history is unavailable; the saved profile remains the primary baseline.")

    basis = _basis(state)
    last_by_role: dict[str, UUID] = {}
    weeks = []
    removed = {day for day, category in value.manual_removed if category == "run"}
    for week_index, (week, week_input, target_days) in enumerate(
        zip(horizon.weeks, value.weeks, counts), start=1
    ):
        completed_days = {
            item.performed_date for item in week_input.performed if item.category == "run"
        }
        if len(completed_days) > target_days:
            raise ValueError(
                f"The week of {week.start_date} already has more completed run days than its target. "
                "Update the target before creating an outlook."
            )
        planned_days = target_days - len(completed_days)
        commitments = tuple(item for item in state.future_commitments
                            if week.start_date <= item.scheduled_date <= week.end_date)
        run_commitments = [item for item in commitments if item.activity_type == "run"]
        commitment_dates = sorted({item.scheduled_date for item in run_commitments})
        if len(commitment_dates) > planned_days:
            raise ValueError(
                f"The week of {week.start_date} has more future run commitments than the remaining run-day target."
            )
        conservative = low_recovery or active_limitation or any(_demanding(item) for item in commitments)
        roles = _roles(planned_days)
        by_date = {day: [item for item in run_commitments if item.scheduled_date == day]
                   for day in commitment_dates}
        assignments: list[tuple[date, str, FutureCommitment | None]] = []
        unassigned_roles = list(roles)
        for day in commitment_dates:
            first = by_date[day][0]
            role = _role_for_commitment(first)
            if role in unassigned_roles:
                unassigned_roles.remove(role)
            elif unassigned_roles:
                unassigned_roles.pop(0)
            assignments.append((day, role, first))
            for extra in by_date[day][1:]:
                assignments.append((day, _role_for_commitment(extra), extra))
        selected = set(commitment_dates)
        preferred = state.profile.available_weekdays if state.profile else None
        for role in unassigned_roles:
            if conservative and role == "quality":
                role = "easy"
            scheduled = _select_date(
                role, week.start_date, state.cutoff_date, commitments, selected,
                week_input, removed, preferred,
            )
            selected.add(scheduled)
            assignments.append((scheduled, role, None))
        assignments.sort(key=lambda item: (item[0], item[1], item[2].commitment_id if item[2] else ""))
        assignment_roles = [item[1] for item in assignments]
        assignment_commitments = [item[2] for item in assignments]
        weekly_km = _week_distance(
            float(baseline.value) if baseline else None,
            int(frequency.value) if frequency else None,
            target_days,
        )
        if completed_days:
            # Current outcome/direct-completion storage does not contain actual
            # running distance. Do not treat the completed dose as zero and assign
            # the full weekly kilometre baseline to the remaining sessions.
            weekly_km = None
            message = (
                f"The week of {week.start_date} contains completed running without "
                "explicit actual distance; remaining runs use time rather than a "
                "fabricated weekly-distance remainder."
            )
            if message not in unknowns:
                unknowns.append(message)
        amounts = _amounts(
            assignment_roles, assignment_commitments, weekly_km,
            state.profile.preferred_session_minutes if state.profile else None,
            float(longest.value) if longest else None,
        )
        frequency_decision = TrajectoryDecision(
            decision_id=_identity("decision", week.start_date, "frequency"),
            dimension="frequency",
            action="maintain",
            comparison_basis=basis,
            target=TrajectoryTarget(
                minimum=float(target_days), maximum=float(target_days), unit="runs_per_week"
            ),
            reasons=("Use the exact weekly target, or the explicitly disclosed Auto fallback.",),
            conditions=("Completed run days count by date without inventing their distance.",),
            policy_refs=(RUNNING_TRAJECTORY_POLICY_ID, OUTLOOK_BUILDER_VERSION),
        )
        if not amounts and target_days == 0:
            planned_distance = 0.0
        else:
            planned_distance = (round(sum(amount for amount, unit in amounts), 1)
                                if amounts and all(unit == "km" for _, unit in amounts) else None)
        volume_target = (TrajectoryTarget(
            minimum=float(planned_distance), maximum=float(planned_distance), unit="km"
        ) if planned_distance is not None else None)
        volume_decision = TrajectoryDecision(
            decision_id=_identity("decision", week.start_date, "weekly_volume"),
            dimension="weekly_volume",
            action="maintain" if planned_distance is not None else "needs_clarification",
            comparison_basis=basis,
            target=volume_target,
            reasons=(("Plan no future running because the explicit run-day target is zero.",)
                     if target_days == 0 else
                     ("Hold the self-reported weekly baseline rather than assuming automatic progression.",)
                     if planned_distance is not None else
                     ("Use explicit time because recent completed distance is unknown.",)),
            conditions=("Future fixed run quantities remain authoritative even when they exceed the baseline.",),
            unknowns=(() if planned_distance is not None else ("Recent weekly running distance is unknown.",)),
            policy_refs=(RUNNING_TRAJECTORY_POLICY_ID, OUTLOOK_BUILDER_VERSION),
        )
        structure_decision = TrajectoryDecision(
            decision_id=_identity("decision", week.start_date, "workout_structure"),
            dimension="workout_structure",
            action="reduce" if conservative else "introduce" if week_index == 1 else "maintain",
            comparison_basis=basis,
            reasons=(("Keep planned intensity conservative around recovery, limitations or demanding commitments.",)
                     if conservative else
                     ("Use purposeful structure variation while holding the overall volume basis stable.",)),
            conditions=("Effort overrides pace in adverse conditions or unusual fatigue.",),
            policy_refs=(RUNNING_TRAJECTORY_POLICY_ID, OUTLOOK_BUILDER_VERSION),
        )
        sessions = []
        role_ordinals = Counter()
        structure_phase = ((week.start_date - _STRUCTURE_CYCLE_START).days // 7) % 4 + 1
        for (scheduled, role, commitment), (amount, unit) in zip(assignments, amounts):
            role_ordinals[role] += 1
            forced_subtype = commitment.prescribed.subtype if commitment else None
            structure = _structure(
                role, structure_phase, amount, unit, pace_profile,
                conservative=conservative, forced_subtype=forced_subtype,
            )
            actual_role = structure.primary_role
            intention_id = _identity(
                "intention", scheduled, actual_role, role_ordinals[role],
                commitment.commitment_id if commitment else "generated",
            )
            prior = (last_by_role[actual_role],) if actual_role in last_by_role else ()
            session = RunningSessionIntention(
                intention_id=intention_id,
                scheduled_date=scheduled,
                action="maintain" if prior else "introduce",
                intent=SessionIntent(
                    purpose=structure.purpose,
                    domains=("running",),
                    primary_quality={
                        "easy": "aerobic_endurance", "endurance": "aerobic_endurance",
                        "long": "aerobic_endurance", "quality": "threshold",
                        "benchmark": "speed",
                    }[actual_role],
                ),
                structure=structure,
                decision_refs=(frequency_decision.decision_id, volume_decision.decision_id,
                               structure_decision.decision_id),
                prior_intention_refs=prior,
                source_commitment_ids=((commitment.commitment_id,) if commitment else ()),
                change_reasons=(
                    "Preserve the fixed commitment and complete only its unresolved prescription."
                    if commitment else
                    "Place this role around known commitments and preserve the approved weekly structure."
                ,),
            )
            sessions.append(session)
            last_by_role[actual_role] = intention_id
        weeks.append(RunningWeekTrajectory(
            index=week_index,
            start_date=week.start_date,
            end_date=week.end_date,
            planning_status="actionable" if week_index == 1 else "provisional",
            requested_run_days=target_days,
            completed_run_days=len(completed_days),
            decisions=(frequency_decision, volume_decision, structure_decision),
            sessions=tuple(sessions),
        ))
    return RunningProgressionTrajectory(
        trajectory_id=_identity("trajectory", horizon.start_date, state.cutoff_date),
        factual_cutoff=state.cutoff_date,
        start_date=horizon.start_date,
        end_date=horizon.end_date,
        pace_profile=pace_profile,
        weeks=tuple(weeks),
        assumptions=tuple(assumptions),
        unknowns=tuple(unknowns),
    )


def create_training_outlook(
    session: Session,
    start: date,
    *,
    cutoff: date | None = None,
) -> TrainingOutlookRevision:
    cutoff = cutoff or date.today()
    value = load_outlook_build_input(session, start, cutoff=cutoff)
    fingerprint = _fingerprint(value)
    current = _current_row(session, for_update=True)
    if current is not None and current.start_date == value.horizon.start_date \
            and current.input_fingerprint == fingerprint:
        return TrainingOutlookRevision.model_validate(current.content)
    trajectory = build_running_trajectory(value)
    if current is None:
        reference = OutlookRevisionReference()
    else:
        reference = OutlookRevisionReference(
            outlook_id=current.outlook_id,
            revision_number=current.revision_number + 1,
            parent_revision_id=current.id,
        )
    revision = TrainingOutlookRevision(
        reference=reference,
        horizon=value.horizon,
        source_state=value.state,
        running_trajectory=trajectory,
    )
    if current is not None:
        current.status = "superseded"
        # Release the partial unique index before inserting its replacement.
        session.flush()
    session.add(TrainingOutlookRevisionRecord(
        id=reference.revision_id,
        outlook_id=reference.outlook_id,
        revision_number=reference.revision_number,
        parent_revision_id=reference.parent_revision_id,
        status="current",
        start_date=value.horizon.start_date,
        end_date=value.horizon.end_date,
        factual_cutoff=value.horizon.factual_cutoff,
        input_fingerprint=fingerprint,
        content=revision.model_dump(mode="json"),
    ))
    session.flush()
    return revision


def _format_pace(seconds: int) -> str:
    minutes, remainder = divmod(seconds, 60)
    return f"{minutes}:{remainder:02d}/km"


def _format_structure(structure: RunWorkoutStructure) -> str:
    values = []
    for segment in structure.segments:
        amount = (f"{segment.distance_metres / 1000:g} km" if segment.distance_metres is not None
                  else f"{segment.duration_seconds / 60:g} min")
        intensity = segment.intensity
        guidance = f"RPE {intensity.effort.minimum}-{intensity.effort.maximum}"
        if intensity.pace is not None:
            guidance += (f", {_format_pace(intensity.pace.fastest_seconds_per_km)}-"
                         f"{_format_pace(intensity.pace.slowest_seconds_per_km)}")
        text = f"{segment.repetitions} x {amount}" if segment.repetitions > 1 else amount
        text += f" {segment.kind.replace('_', ' ')} ({guidance})"
        if segment.recovery_between is not None:
            recovery = segment.recovery_between
            dose = (f"{recovery.distance_metres / 1000:g} km" if recovery.distance_metres is not None
                    else f"{recovery.duration_seconds / 60:g} min")
            text += f" with {dose} easy recovery"
        values.append(text)
    return " → ".join(values)


def actionable_plan_sessions(revision: TrainingOutlookRevision) -> list[dict]:
    trajectory = revision.running_trajectory
    if trajectory is None:
        return []
    commitments = {item.commitment_id: item for item in revision.source_state.future_commitments}
    result = []
    for intention in trajectory.weeks[0].sessions:
        structure = intention.structure
        dose = structure.dose_summary()
        commitment = next((commitments.get(identity) for identity in intention.source_commitment_ids
                           if commitments.get(identity) is not None), None)
        # Accepted sessions keep their existing concrete prescription and lineage.
        # The outlook still shows their intention, but does not replace them inside
        # the actionable weekly proposal.
        if commitment is not None and commitment.status == "accepted":
            continue
        subtype = {
            "easy_endurance": "easy",
            "long_run": "long",
            "controlled_stamina": "tempo",
            "faster_aerobic": "intervals",
            "mixed_intervals": "intervals",
            "fartlek": "intervals",
            "benchmark": "intervals",
        }[structure.family]
        template_id = {
            "easy": "easy_run", "long": "long_run", "tempo": "tempo_run",
            "intervals": "intervals",
        }[subtype]
        max_rpe = max(segment.intensity.effort.maximum for segment in structure.segments)
        intensity = "easy" if max_rpe <= 4 else "moderate" if max_rpe <= 7 else "hard"
        if commitment is not None:
            subtype = commitment.prescribed.subtype or subtype
            intensity = commitment.prescribed.intensity or intensity
            template_id = {"easy": "easy_run", "long": "long_run", "tempo": "tempo_run",
                           "intervals": "intervals"}[subtype]
        distance = dose.explicit_distance_km if dose.distance_coverage == "complete" else None
        duration = dose.explicit_duration_min if dose.duration_coverage == "complete" else None
        workout = {
            "activity_type": "run",
            "subtype": subtype,
            "distance_km": distance,
            "intensity": intensity,
        }
        calendar_id = None
        if commitment is not None:
            if commitment.prescribed.distance_km is not None:
                workout["distance_km"] = commitment.prescribed.distance_km
            if commitment.commitment_id.startswith("calendar_request:"):
                calendar_id = commitment.commitment_id.split(":", 1)[1]
        result.append({
            "day": intention.scheduled_date.strftime("%A"),
            "date": intention.scheduled_date.isoformat(),
            "scheduled_time": None,
            "session": structure.template_id.replace("_", " ").title(),
            "template_id": template_id,
            "type": "run",
            "intensity": intensity,
            "duration_min": duration,
            "lower_body_load": ("low_to_medium" if structure.primary_role in {"easy", "endurance"}
                                else "medium_to_high" if structure.primary_role == "long" else "high"),
            "exercises": [],
            "run_format": _format_structure(structure),
            "purpose": structure.purpose,
            "fallback": "Use the easier end of the effort range or shorten the final work segment.",
            "is_fixed": calendar_id is not None,
            "outlook_intention_id": str(intention.intention_id),
            **({"calendar_request_id": calendar_id} if calendar_id else {}),
            "workout": workout,
        })
    return result


def outlook_snapshot(revision: TrainingOutlookRevision) -> dict:
    trajectory = revision.running_trajectory
    return {
        "outlook_id": str(revision.reference.outlook_id),
        "revision_id": str(revision.reference.revision_id),
        "revision_number": revision.reference.revision_number,
        "factual_cutoff": revision.horizon.factual_cutoff.isoformat(),
        "policy_id": trajectory.policy_id if trajectory else None,
        "builder_version": OUTLOOK_BUILDER_VERSION,
        "actionable_sessions": actionable_plan_sessions(revision),
    }


def actionable_outlook_snapshot(
    session: Session,
    start: date,
    *,
    as_of: date,
) -> dict | None:
    row = _current_row(session)
    if row is None or row.start_date != start:
        return None
    current_input = load_outlook_build_input(session, start, cutoff=as_of)
    if _fingerprint(current_input) != row.input_fingerprint:
        raise ValueError(
            "The four-week running outlook is stale because its profile, targets, feedback, "
            "commitments or completed facts changed. Refresh the outlook before generating this week."
        )
    return outlook_snapshot(TrainingOutlookRevision.model_validate(row.content))


__all__ = [
    "OUTLOOK_BUILDER_VERSION",
    "OutlookBuildInput",
    "actionable_plan_sessions",
    "actionable_outlook_snapshot",
    "build_running_trajectory",
    "create_training_outlook",
    "get_current_training_outlook",
    "load_outlook_build_input",
    "outlook_snapshot",
]
