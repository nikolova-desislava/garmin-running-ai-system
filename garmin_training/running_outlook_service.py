"""Build and persist the approved four-week running outlook.

The deterministic policy uses practical workout templates and a persistent staged
volume trajectory. Prescriptions, completion status and explicit actual exposure
remain separate throughout the calculation.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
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
from garmin_training.hybrid_outlook import build_hybrid_outlook, plans_conditioning
from garmin_training.joint_schedule import coordinate_outlook_schedule
from garmin_training.planning_domain import SessionIntent
from garmin_training.running_policy import (
    POLICY_REFS, allocate_distance, roles as policy_roles,
    stage as policy_stage, week_distance as policy_week_distance,
)
from garmin_training.running_pace import (
    BenchmarkPaceProfile,
    PaceBandKey,
    PaceRange,
    RPEGuidance,
    pace_profile_from_state,
)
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


OUTLOOK_BUILDER_VERSION = "running-outlook-builder-v11"
_IDENTITY_NAMESPACE = UUID("e2a9d67d-7144-4e4b-a49f-3799471803fb")
LONG_RUN_REVIEW_RATIO = 1.10


@dataclass(frozen=True)
class _QualityTemplate:
    template_id: str
    family: str
    emphasis: str
    work_distances_km: tuple[float, ...]
    work_band: PaceBandKey
    standard_total_km: float
    purpose: str


def _recovery_seconds(distance_km: float) -> int:
    """Return a practical walking recovery for a work repetition.

    Recovery is deliberately time based.  The mapping keeps short repetitions
    moving without pretending that walking distance is part of the run dose.
    """
    if distance_km <= 0.2:
        return 45
    if distance_km <= 0.4:
        return 60
    if distance_km <= 0.8:
        return 90
    return 120


_QUALITY_SEQUENCE = (
    _QualityTemplate(
        "tempo_3x1km", "controlled_stamina", "tempo", (1.0, 1.0, 1.0),
        "threshold", 7.0,
        "Build controlled stamina with three below-threshold kilometre repetitions.",
    ),
    _QualityTemplate(
        "intervals_8x400m", "faster_aerobic", "intervals", (0.4,) * 8,
        "interval", 6.0,
        "Progress faster aerobic capacity with controlled above-threshold 400 metre repetitions.",
    ),
    _QualityTemplate(
        "tempo_2x2km", "controlled_stamina", "tempo", (2.0, 2.0),
        "threshold", 8.0,
        "Progress controlled stamina with longer below-threshold repetitions.",
    ),
    _QualityTemplate(
        "intervals_5x800m", "faster_aerobic", "intervals", (0.8,) * 5,
        "interval", 7.0,
        "Progress faster aerobic work with controlled above-threshold 800 metre repetitions.",
    ),
    _QualityTemplate(
        "continuous_tempo", "controlled_stamina", "tempo", (3.5,),
        "threshold", 6.0,
        "Sustain one controlled below-threshold tempo segment without racing it.",
    ),
    _QualityTemplate(
        "interval_ladder_200_400_800_400_200", "mixed_intervals", "intervals",
        (0.2, 0.4, 0.8, 0.4, 0.2), "interval", 5.0,
        "Vary repetition length purposefully while keeping the work controlled and above threshold.",
    ),
)


class OutlookBuildInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    state: AthleteStateSnapshot
    horizon: RollingPlanningHorizon
    weeks: tuple[WeekValidationInput, ...]
    manual_removed: tuple[tuple[date, str], ...] = ()
    actionable_from: date | None = None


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
    values.extend(TrajectoryBasisReference(
        kind="explicit_actual_exposure", reference_id=item.performance_id,
        note="Only explicitly recorded actual metrics; no prescribed quantities inferred.",
    ) for item in state.actual_exposures if item.performed_activity_type == "run")
    values.extend(TrajectoryBasisReference(
        kind="future_commitment", reference_id=item.commitment_id,
        note="Planned scheduling demand, not observed recovery.",
    ) for item in state.future_commitments)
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


def _walking_recovery_intensity(
    profile: BenchmarkPaceProfile | None,
) -> PlannedRunIntensity:
    easy = _pace_intensity(profile, "easy")
    return PlannedRunIntensity(effort=easy.effort)


def _quality_family_index_for_ordinal(ordinal: int, emphasis: str) -> int:
    if emphasis == "tempo":
        return max(0, ordinal // 2)
    return max(0, (ordinal - 1) // 2)


def _quality_intensity(
    profile: BenchmarkPaceProfile | None,
    key: PaceBandKey,
    *,
    distance_km: float,
    family_index: int,
) -> PlannedRunIntensity:
    base = _pace_intensity(profile, key)
    if profile is None or profile.freshness != "current" or base.pace is None:
        return base
    band = next(item for item in profile.bands if item.key == key)
    if key == "threshold":
        # Longer continuous work stays near the modeled threshold band, while
        # broken repetitions can use its faster side. Tempo remains distinct
        # from true interval pace.
        faster_shift = min(family_index * 2, 4)
        distance_delta = 0 if distance_km >= 3.0 else 5 if distance_km >= 1.5 else 10
        fastest = band.pace.fastest_seconds_per_km - distance_delta - faster_shift
        slowest = fastest + 10
    elif key == "interval":
        # Intervals should be clearly faster than tempo while remaining controlled.
        # Shorter repetitions receive the largest session-specific improvement;
        # longer repetitions stay slower so the workout remains executable.
        faster_delta = 15 if distance_km <= 0.4 else 10 if distance_km <= 0.8 else 5
        faster_shift = min(family_index * 2, 4)
        fastest = band.pace.fastest_seconds_per_km - faster_delta - faster_shift
        slowest = fastest + 8
    else:
        return base
    fastest = max(1, int(fastest))
    slowest = max(fastest, int(slowest))
    return PlannedRunIntensity(
        effort=band.effort,
        pace_band=band.key,
        pace=PaceRange(
            fastest_seconds_per_km=fastest,
            slowest_seconds_per_km=slowest,
        ),
        pace_policy_id=profile.policy_id,
        pace_source="benchmark_session_specific",
    )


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
    mode: str | None = None,
) -> RunSegment:
    values = {
        "segment_id": identity,
        "sequence": sequence,
        "kind": kind,
        "repetitions": repetitions,
        "intensity": intensity,
        "recovery_between": recovery,
        "mode": mode,
    }
    if unit == "km":
        values["distance_metres"] = float(round(amount * 1000, 3))
    else:
        values["duration_seconds"] = int(round(amount * 60))
    return RunSegment(**values)


def _round_half(value: float) -> float:
    return int(value * 2 + 0.5) / 2


def _floor_half(value: float) -> float:
    return int(value * 2) / 2


def _stage(offset: int) -> str:
    return policy_stage(offset)


def _quality_template_for_ordinal(
    ordinal: int,
    forced_subtype: str | None = None,
) -> _QualityTemplate:
    """Select from the visible quality sequence without consuming skipped weeks."""

    candidates = _QUALITY_SEQUENCE
    if forced_subtype in {"tempo", "intervals"}:
        candidates = tuple(item for item in candidates if item.emphasis == forced_subtype)
    return candidates[ordinal % len(candidates)]


def _single_structure(
    template_id: str,
    family: str,
    role: str,
    purpose: str,
    amount: float,
    unit: str,
    profile: BenchmarkPaceProfile | None,
    *,
    variation: str,
) -> RunWorkoutStructure:
    return RunWorkoutStructure(
        template_id=template_id,
        family=family,
        primary_role=role,
        purpose=purpose,
        segments=(_segment("continuous", 1, "easy", amount, unit,
                           _pace_intensity(profile, "easy")),),
        variation_reasons=(variation,),
    )


def _long_structure(
    amount: float,
    unit: str,
    profile: BenchmarkPaceProfile | None,
    *,
    variant: str,
) -> RunWorkoutStructure:
    if variant == "comfortable":
        return _single_structure(
            "comfortable_long", "long_run", "long",
            "Develop endurance through a predominantly easy longer exposure.", amount, unit,
            profile, variation="preserve_stimulus",
        )

    moderate = (
        max(1.0, _floor_half(amount * 0.25)) if unit == "km"
        else max(5.0, float(int(round(amount * 0.25 / 5) * 5)))
    )
    moderate = min(moderate, amount - (1.0 if unit == "km" else 10.0))
    if moderate <= 0:
        return _single_structure(
            "comfortable_long", "long_run", "long",
            "Develop endurance through a predominantly easy longer exposure.", amount, unit,
            profile, variation="preserve_stimulus",
        )
    easy_total = amount - moderate
    moderate_intensity = _pace_intensity(profile, "controlled_moderate")
    easy_intensity = _pace_intensity(profile, "easy")
    segments: list[RunSegment] = []
    if variant == "progressive":
        segments.extend([
            _segment("easy", 1, "easy", easy_total, unit, easy_intensity),
            _segment("controlled-finish", 2, "work", moderate, unit, moderate_intensity),
        ])
        purpose = "Develop endurance with an easy run that finishes at a controlled moderate pace."
    else:
        before = (
            _floor_half(easy_total / 2) if unit == "km"
            else float(int(easy_total // 10 * 5))
        )
        if unit == "km":
            before = max(0.5, before)
        else:
            before = max(5.0, before)
        after = easy_total - before
        if after <= 0:
            before = easy_total / 2
            after = easy_total - before
        segments.extend([
            _segment("easy-before", 1, "easy", before, unit, easy_intensity),
            _segment("controlled-middle", 2, "work", moderate, unit, moderate_intensity),
            _segment("easy-after", 3, "easy", after, unit, easy_intensity),
        ])
        purpose = "Develop endurance with easy running around one controlled moderate middle section."
    return RunWorkoutStructure(
        template_id=f"{variant}_long",
        family="long_run",
        primary_role="long",
        purpose=purpose,
        segments=tuple(segments),
        variation_reasons=("progress_one_dimension",),
    )


def _time_quality_structure(
    spec: _QualityTemplate,
    amount: float,
    profile: BenchmarkPaceProfile | None,
    *,
    family_index: int,
) -> RunWorkoutStructure:
    total = max(30, int(round(amount)))
    longest_work = max(spec.work_distances_km, default=0.4)
    warm_up = 10 if longest_work <= 0.4 else 15 if longest_work <= 1.0 else 20
    cool_down = 10
    segments = [_segment("warm-up", 1, "warm_up", warm_up, "minutes",
                         _pace_intensity(profile, "easy"))]
    if spec.emphasis == "tempo":
        segments.append(_segment("work", 2, "work", total - warm_up - cool_down,
                                 "minutes", _quality_intensity(
                                     profile, "threshold", distance_km=1.0,
                                     family_index=family_index,
                                 )))
    else:
        repetitions = 4
        recovery_seconds = _recovery_seconds(spec.work_distances_km[0])
        recovery_minutes = recovery_seconds * (repetitions - 1) / 60
        work_minutes = max(1, int((total - warm_up - cool_down - recovery_minutes) / repetitions))
        used = warm_up + cool_down + recovery_minutes + work_minutes * repetitions
        cool_down += int(total - used)
        recovery = SegmentRecovery(
            duration_seconds=recovery_seconds,
            effort=_pace_intensity(profile, "easy").effort,
            mode="walk",
        )
        segments.append(_segment("work", 2, "work", work_minutes, "minutes",
                                 _quality_intensity(
                                     profile, "interval", distance_km=0.4,
                                     family_index=family_index,
                                 ),
                                 repetitions=repetitions, recovery=recovery))
    segments.append(_segment("cool-down", 3, "cool_down", cool_down, "minutes",
                             _pace_intensity(profile, "easy")))
    return RunWorkoutStructure(
        template_id=spec.template_id,
        family=spec.family,
        primary_role="quality",
        purpose=spec.purpose,
        segments=tuple(segments),
        variation_reasons=("progress_one_dimension",),
    )


def _fit_interval_work(
    spec: _QualityTemplate,
    amount: float,
) -> tuple[tuple[float, ...], float] | None:
    """Fit interval repetitions while keeping warm-up and cooldown clean."""
    work = spec.work_distances_km
    if not work:
        return None
    if len(set(work)) == 1:
        unit = work[0]
        candidates = [
            (repetitions, round(amount - 1.0 - repetitions * unit, 6))
            for repetitions in range(1, 33)
            if 1.0 <= round(amount - 1.0 - repetitions * unit, 6) <= 2.0
        ]
        if not candidates:
            return None
        repetitions, warm_up = max(candidates)
        return (unit,) * repetitions, warm_up
    cycle_total = sum(work)
    candidates = [
        (cycles, round(amount - 1.0 - cycles * cycle_total, 6))
        for cycles in range(1, 7)
        if 1.0 <= round(amount - 1.0 - cycles * cycle_total, 6) <= 2.0
    ]
    if not candidates:
        return None
    cycles, warm_up = max(candidates)
    return work * cycles, warm_up


def _distance_quality_structure(
    spec: _QualityTemplate,
    amount: float,
    profile: BenchmarkPaceProfile | None,
    *,
    family_index: int,
) -> RunWorkoutStructure:
    amount = round(amount, 6)
    work = spec.work_distances_km
    work_total = sum(work)
    longest_work = max(work, default=0.4)
    warm_up_target = 1.0 if longest_work <= 0.4 else 1.5 if longest_work <= 1.0 else 2.0
    minimum_total = work_total + warm_up_target + 1.0
    adapted = amount + 1e-9 < minimum_total
    interval_fit = _fit_interval_work(spec, amount) if spec.emphasis == "intervals" else None
    if interval_fit is not None:
        work, warm_up_target = interval_fit
        work_total = sum(work)
        adapted = False
    elif adapted:
        # Short quality runs still use practical 100 m work units and at least
        # 1 km at each edge; scheduled recovery can enter this adaptation too.
        unit_km = 1.0 if spec.emphasis == "tempo" else 0.4
        repetitions = max(1, int((amount - warm_up_target - 1.0) / unit_km))
        work = (unit_km,) * repetitions
        work_total = sum(work)
        longest_work = max(work, default=unit_km)
        warm_up_target = 1.0 if longest_work <= 0.4 else 1.5 if longest_work <= 1.0 else 2.0
        minimum_total = work_total + warm_up_target + 1.0
        if amount + 1e-9 < minimum_total:
            work_distance = max(0.1, round((amount - 2.0) * 10) / 10)
            work = (work_distance,)
            work_total = work_distance
            warm_up_target = 1.0
    if spec.emphasis == "tempo":
        repetitions = max(1, min(len(work), int(amount - 2.0)))
        work_unit = max(0.1, int((amount - warm_up_target - 1.0) / repetitions * 10 + 1e-8) / 10)
        work = (work_unit,) * repetitions
        work_total = sum(work)
        warm_up_target = round(amount - work_total - 1.0, 1)
        # Rounding equal tempo repetitions to 100 m can leave more than the
        # reviewed 2 km warm-up. Move that remainder into the work reps while
        # retaining whole 100 m units and the fixed 1 km cooldown.
        while warm_up_target > 2.0 + 1e-9:
            work_unit = round(work_unit + 0.1, 1)
            work = (work_unit,) * repetitions
            work_total = sum(work)
            warm_up_target = round(amount - work_total - 1.0, 1)
    elif interval_fit is None:
        # A whole ladder may not fit the budget. Reduce its dose explicitly;
        # the final volume decision reports the composed total, never phantom km.
        warm_up_target = min(2.0, max(1.0, amount - work_total - 1.0))
    cool_down = 1.0
    warm_up = warm_up_target
    segments = [_segment("warm-up", 1, "warm_up", warm_up, "km",
                         _pace_intensity(profile, "easy"))]
    sequence = 2
    if len(set(work)) == 1:
        recovery = None
        if len(work) > 1:
            recovery = SegmentRecovery(
                duration_seconds=_recovery_seconds(work[0]),
                effort=_pace_intensity(profile, "easy").effort,
                mode="walk",
            )
        segments.append(_segment(
            "work", sequence, "work", work[0], "km", _quality_intensity(
                profile, spec.work_band, distance_km=work[0], family_index=family_index,
            ),
            repetitions=len(work), recovery=recovery,
        ))
    else:
        for index, distance_km in enumerate(work):
            band: PaceBandKey = "repetition" if distance_km <= 0.2 else spec.work_band
            segments.append(_segment(
                f"work-{index + 1}", sequence, "work", distance_km, "km",
                _quality_intensity(
                    profile, band, distance_km=distance_km, family_index=family_index,
                ),
            ))
            sequence += 1
            if index < len(work) - 1:
                segments.append(_segment(
                    f"recovery-{index + 1}", sequence, "recovery",
                    _recovery_seconds(distance_km) / 60, "minutes",
                    _walking_recovery_intensity(profile), mode="walk",
                ))
                sequence += 1
    segments.append(_segment("cool-down", len(segments) + 1, "cool_down", cool_down, "km",
                             _pace_intensity(profile, "easy")))
    template_id = spec.template_id
    if spec.emphasis == "tempo" and work != spec.work_distances_km:
        template_id = f"tempo_{len(work)}x{int(round(work[0] * 1000))}m"
    if spec.emphasis == "intervals" and len(set(work)) == 1:
        template_id = f"intervals_{len(work)}x{int(round(work[0] * 1000))}m"
    return RunWorkoutStructure(
        template_id=(
            "broken_tempo" if adapted and spec.emphasis == "tempo" else
            "faster_aerobic_intervals" if adapted else
            template_id
        ),
        family=spec.family,
        primary_role="quality",
        purpose=(
            "Fit controlled quality work to the explicit committed distance."
            if adapted else "Develop controlled stamina with a dose fitted to this week." if spec.emphasis == "tempo" else spec.purpose
        ),
        segments=tuple(segments),
        variation_reasons=("progress_one_dimension",),
    )


def _structure(
    role: str,
    amount: float,
    unit: str,
    profile: BenchmarkPaceProfile | None,
    *,
    quality_template: _QualityTemplate,
    quality_family_index: int,
    conservative: bool,
    long_variant: str = "comfortable",
    forced_subtype: str | None = None,
) -> RunWorkoutStructure:
    if forced_subtype == "long":
        role = "long"
    elif forced_subtype in {"tempo", "intervals"}:
        role = "quality"
    elif forced_subtype == "easy":
        role = "easy"
    if role == "easy" or conservative and role == "quality":
        return _single_structure(
            "comfortable_easy", "easy_endurance", "easy",
            "Accumulate relaxed conversational aerobic running.", amount, unit, profile,
            variation="manage_fatigue" if conservative and role == "quality" else "preserve_stimulus",
        )
    if role == "long":
        return _long_structure(
            amount, unit, profile, variant=long_variant,
        )
    if unit == "km":
        return _distance_quality_structure(
            quality_template, amount, profile, family_index=quality_family_index,
        )
    return _time_quality_structure(
        quality_template, amount, profile, family_index=quality_family_index,
    )


def _roles(count: int, *, quality: bool = True) -> list[str]:
    return policy_roles(count, quality=quality)


def _role_for_commitment(item: FutureCommitment) -> str:
    if item.prescribed.subtype == "easy":
        return "easy"
    if item.prescribed.subtype == "long":
        return "long"
    if item.prescribed.subtype in {"tempo", "intervals"} or item.prescribed.intensity == "hard":
        return "quality"
    return "easy"


def _demanding(item: FutureCommitment) -> bool:
    # A HYROX label alone does not distinguish technique from conditioning.
    return (item.activity_type in {"hyrox", "strength", "dance", "other", "mixed"}
            and item.prescribed.intensity == "hard")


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
        if day < cutoff or day in recovery or day in unavailable or day in removed:
            continue
        if day in run_dates or day in selected:
            continue
        multiple = week_input.day_policy.allow_multiple_sessions or day in week_input.day_policy.multiple_session_dates
        if counts[day] >= (2 if multiple else 1):
            continue
        score = preferences.index(day.weekday())
        if preferred_weekdays is not None and day.weekday() not in preferred_weekdays:
            score += 3
        # Session-type preferences must not compress all runs into adjacent
        # preferred days when other usable dates exist.
        if any(abs((day - other).days) == 1 for other in selected):
            score += 8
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


def _week_distance(baseline_km: float | None, *, offset: int, conservative: bool) -> float | None:
    return policy_week_distance(baseline_km, offset, hold=conservative)


def _amounts(
    roles: list[str], commitments: list[FutureCommitment | None], weekly_km: float | None,
    preferred_minutes: int | None, session_cap: float | None, *,
    quality_template: _QualityTemplate, stage: str, offset: int,
    notes: list[str], reference_total: float | None = None,
) -> tuple[tuple[float, str], ...]:
    fixed = [item.prescribed.distance_km if item is not None else None for item in commitments]
    if weekly_km is None or weekly_km <= 0:
        base = float(preferred_minutes or (20 if weekly_km == 0 else 30))
        return tuple((float(amount), "km") if amount is not None else
                     (round(base * (1.25 if role == "long" else 1.0)), "minutes")
                     for role, amount in zip(roles, fixed))
    allocated = allocate_distance(
        roles, fixed, weekly_km, session_cap=session_cap,
        quality_total=quality_template.standard_total_km + 0.5 * min(2, max(0, offset)),
        recovery=stage == "recovery", reference_total=reference_total,
    )
    notes.extend(allocated.notes)
    result = []
    for i, amount in enumerate(allocated.distances):
        if fixed[i] is None and amount < 1.0:
            roles[i] = "easy"
            notes.append("The distance budget cannot fit every requested run; a short time-based run is shown without inventing kilometres.")
            result.append((15.0, "minutes"))
        else:
            if roles[i] == "quality" and amount < 3.0:
                if fixed[i] is not None and commitments[i].prescribed.subtype in {"tempo", "intervals"}:
                    raise ValueError("A fixed quality run needs at least 3 km for the selected warm-up, work and cooldown; edit its distance or subtype.")
                roles[i] = "easy"
                notes.append("Use easy running because this distance cannot fit the quality template.")
            result.append((amount, "km"))
    return tuple(result)


def _long_variant(
    offset: int,
    *,
    stage: str,
    adverse_recovery: bool,
    allow_second: bool,
) -> str:
    """Offer one or two moderate long-run variants in each reviewed cycle."""

    if stage == "recovery" or adverse_recovery:
        return "comfortable"
    cycle_position = offset % 4
    if cycle_position not in {0, 2} or (cycle_position == 2 and not allow_second):
        return "comfortable"
    progressive_first = (offset // 4) % 2 == 0
    if cycle_position == 0:
        return "progressive" if progressive_first else "hotspot"
    return "hotspot" if progressive_first else "progressive"


def _completed_roles(state, completed_days, full_roles):
    """Reserve one role per performed date; never infer an actual distance."""
    remaining = list(full_roles)
    reserved = []
    for day in sorted(completed_days):
        exposures = [item for item in state.actual_exposures
                     if item.performed_on == day and item.performed_activity_type == "run"]
        known = [item.prescribed_context.subtype for item in exposures
                 if item.prescribed_context is not None and item.completion_kind != "modified"]
        role = ("quality" if any(x in {"tempo", "intervals"} for x in known) else
                "long" if "long" in known else "easy")
        if role not in remaining:
            role = remaining[0] if remaining else "easy"
        if role in remaining:
            remaining.remove(role)
        reserved.append(role)
    return reserved, remaining


def _recent_longest(state, longest):
    values = [item.actual.distance_km for item in state.actual_exposures
              if item.performed_activity_type == "run" and item.actual.distance_km is not None
              and state.cutoff_date - timedelta(days=28) <= item.performed_on <= state.cutoff_date]
    if longest is not None and longest.observed_on is not None and (
        state.cutoff_date - timedelta(days=28) <= longest.observed_on <= state.cutoff_date
    ):
        values.append(float(longest.value))
    return max(values) if values else None


def build_running_trajectory(
    value: OutlookBuildInput,
    *,
    progression_anchor: date | None = None,
) -> RunningProgressionTrajectory:
    state, horizon = value.state, value.horizon
    progression_anchor = progression_anchor or horizon.start_date
    progression_anchor = CalendarWorkoutRequest.require_monday(
        CalendarWorkoutRequest.require_calendar_date(progression_anchor)
    )
    actionable_from = max(state.cutoff_date, value.actionable_from or state.cutoff_date)
    if progression_anchor == horizon.start_date and horizon.start_date < actionable_from <= horizon.start_date + timedelta(days=6):
        progression_anchor += timedelta(days=7)
    if progression_anchor > horizon.start_date + timedelta(days=7):
        raise ValueError("The progression anchor cannot follow the first full outlook week")
    pace_profile = pace_profile_from_state(state)
    baseline = _declared(state, "average_run_distance_per_week")
    frequency = _declared(state, "recent_runs_per_week")
    longest = _declared(state, "longest_recent_run")
    counts = _resolved_counts(value)
    baseline_km = float(baseline.value) if baseline else None
    recent_longest = _recent_longest(state, longest)
    baseline_end = baseline.period.end_date if baseline and baseline.period else None
    confirmed_cycle = max(0, ((baseline_end - progression_anchor).days + 7) // 28) * 4 if baseline_end else 0
    recovery_dates = [item.checked_in_at.date() for item in state.recovery_observations[-1:]
                      if item.feeling == "low" and item.checked_in_at.date() >= state.cutoff_date - timedelta(days=7)]
    recovery_dates.extend(item.performed_on for item in state.actual_exposures
                          if item.performed_activity_type == "run" and item.actual.feeling == "weak"
                          and item.performed_on >= state.cutoff_date - timedelta(days=7))
    active_limitation = bool(state.profile and state.profile.active_limitations)
    new_runner = bool(state.profile and state.profile.familiarity.running == "new") or (
        frequency is not None and frequency.value == 0
    ) or baseline_km == 0
    assumptions = [
        "Build targets use approximately 6% then 10%, with practical half-kilometre rounding capped at 15%; these are coaching heuristics, not measured fitness gains or proven injury limits.",
        "Scheduled recovery reduces the latest supported peak by 10%; a demanding commitment alone does not reduce the running baseline.",
        "Quality sessions use 1-2 km warm-ups, exactly 1 km cooldowns and timed walking recoveries excluded from running distance.",
        "One or two non-recovery long runs per reviewed cycle may contain a controlled progressive finish or middle section; their total distance and the separate quality prescription remain unchanged.",
        "Run-frequency shares are preferences; individual-session limits and explicit fixed quantities take priority.",
        "Future growth is conditional on preceding training; planned sessions never become actual exposure.",
        "After one build cycle, update recent mileage and longest run in Profile before further volume increases. Completion alone does not confirm distance.",
    ]
    unknowns = []
    if baseline is None:
        unknowns.append("Average recent running distance is unknown; sessions use explicit time rather than invented distance.")
    elif baseline_km == 0:
        unknowns.append("The reported running baseline is zero; start with short easy time-based sessions, not percentage growth from zero.")
    if recent_longest is None:
        unknowns.append("Recent longest run is unknown or older than four weeks; individual-session growth cannot be verified.")
    if pace_profile is None or pace_profile.freshness == "stale":
        unknowns.append("Current benchmark pace guidance is unavailable; segment prescriptions use RPE and talk test.")
    if state.coverage and any(item.source == "imported_activity_history" and item.status == "unavailable"
                              for item in state.coverage):
        unknowns.append("Imported activity history is unavailable; the saved profile remains the primary baseline.")

    basis = _basis(state)
    last_by_role: dict[str, UUID] = {}
    weeks = []
    quality_ordinal: int | None = None
    removed = {day for day, category in value.manual_removed if category == "run"}
    for week_index, (week, week_input, target_days) in enumerate(
        zip(horizon.weeks, value.weeks, counts), start=1
    ):
        offset = (week.start_date - progression_anchor).days // 7
        if quality_ordinal is None:
            quality_ordinal = max(0, offset - ((offset + 1) // 4))
        progression_stage = _stage(offset)
        completed_days = {
            item.performed_date for item in week_input.performed if item.category == "run"
        }
        target_days = max(target_days, len(completed_days))
        planned_days = target_days - len(completed_days)
        commitments = tuple(item for item in state.future_commitments
                            if week.start_date <= item.scheduled_date <= week.end_date)
        run_commitments = [item for item in commitments if item.activity_type == "run"]
        commitment_dates = sorted({item.scheduled_date for item in run_commitments})
        if len(commitment_dates) > planned_days:
            raise ValueError(
                f"The week of {week.start_date} has more future run commitments than the remaining run-day target."
            )
        adverse_recovery = active_limitation or any(
            day <= week.end_date and week.start_date <= day + timedelta(days=7)
            for day in recovery_dates
        )
        demanding = any(_demanding(item) for item in commitments) or plans_conditioning(state, week_input, week_index, progression_anchor=progression_anchor)
        conservative = adverse_recovery
        if adverse_recovery:
            progression_stage = "recovery"
        quality_allowed = (not adverse_recovery and not new_runner and baseline_km is not None
                           and baseline_km >= max(6.0, 2.0 * target_days))
        full_roles = _roles(target_days, quality=quality_allowed)
        if target_days == 1:
            # One weekly run cannot carry both the endurance and quality roles of
            # a multi-run week. Keep it familiar and aerobic; recommend a second
            # run rather than compressing a full quality rotation into one day.
            full_roles = ["easy" if progression_stage == "recovery" else "long"]
        completed_roles, roles = _completed_roles(state, completed_days, full_roles)
        quality_template = _quality_template_for_ordinal(quality_ordinal)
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
        partial_opening = week.start_date == horizon.start_date and actionable_from > week.start_date
        if partial_opening and not completed_days:
            unassigned_roles = ["easy" if role in {"quality", "long"} else role
                                for role in unassigned_roles]
        selected = set(commitment_dates) | completed_days
        preferred = state.profile.available_weekdays if state.profile else None
        for role in unassigned_roles:
            if adverse_recovery and role == "quality":
                role = "easy"
            scheduled = _select_date(
                role, week.start_date, actionable_from, commitments, selected,
                week_input, removed, preferred,
            )
            selected.add(scheduled)
            assignments.append((scheduled, role, None))
        assignments.sort(key=lambda item: (item[0], item[1], item[2].commitment_id if item[2] else ""))
        assignment_roles = [item[1] for item in assignments]
        assignment_commitments = [item[2] for item in assignments]
        cycle_offset = offset - confirmed_cycle
        weekly_basis = baseline_km if target_days else 0.0
        weekly_km = _week_distance(weekly_basis, offset=cycle_offset, conservative=conservative)
        week_notes = []
        if progression_stage == "recovery" and not conservative:
            cycle_start = week.start_date - timedelta(weeks=offset % 4)
            composed_totals = []
            for previous in weeks:
                if previous.start_date < max(cycle_start, actionable_from) or previous.completed_run_days:
                    continue
                distances = [item.structure.prescribed_running_distance_km() for item in previous.sessions]
                if all(distance is not None for distance in distances):
                    composed_totals.append(sum(distances))
            if composed_totals and weekly_km is not None:
                composed_peak = max(composed_totals)
                weekly_km = min(weekly_km, _round_half(composed_peak * 0.9))
                week_notes.append(f"Recovery uses the composed peak available in this outlook ({composed_peak:g} km), not an unachievable requested target.")
        if cycle_offset >= 4 and progression_stage == "build":
            week_notes.append("Hold the previous build peak: update recent mileage and longest run in Profile before starting another build cycle.")
        cap = None
        if recent_longest is not None:
            # Future steps are a disclosed conditional projection, not an update
            # to the snapshot's actual longest run. Limit this to one reviewed cycle.
            steps = min(2, max(0, cycle_offset))
            cap = _floor_half(recent_longest * LONG_RUN_REVIEW_RATIO ** (1 + steps))
        if target_days == 1:
            usual = (baseline_km / float(frequency.value)
                     if baseline_km and frequency is not None and frequency.value > 1 else None)
            if cap is None and usual is None:
                weekly_km = None
                week_notes.append("A one-run week needs recent single-run experience; use time rather than squeezing an unknown weekly total into one run.")
            elif cap is None and usual is not None:
                cap = _round_half(usual)
            week_notes.append(
                "One run per week cannot preserve the usual endurance and quality structure; "
                "use at least two runs when possible. This session is bounded from recent single-run experience."
            )
        if cap is not None:
            week_notes.append(
                f"Generated single-session review limit: {cap:g} km; fixed quantities remain explicit."
                + (" Future growth is conditional, not an observed increase." if cycle_offset > 0 else "")
            )
        if actionable_from > week.start_date and not completed_days:
            days_left = max(0, (week.end_date - actionable_from).days + 1)
            if weekly_km is not None:
                weekly_km = _round_half(weekly_km * days_left / 7)
            week_notes.append(
                "Partial opening week: generated running is an easy bridge across the remaining days; "
                "do not catch up the full weekly baseline or introduce a new quality/long-run role."
            )
        allocation_roles = [*completed_roles, *assignment_roles]
        week_notes.append(f"Full-week allocation roles: {', '.join(allocation_roles) or 'none'}; generated distance uses practical 0.5 km totals and 100 m work units.")
        amounts_all = _amounts(
            allocation_roles, [*([None] * len(completed_roles)), *assignment_commitments], weekly_km,
            state.profile.preferred_session_minutes if state.profile else None, cap,
            quality_template=quality_template, stage=progression_stage,
            offset=cycle_offset, notes=week_notes,
        )
        amounts = amounts_all[len(completed_roles):]
        assignment_roles = allocation_roles[len(completed_roles):]
        exposures = [item for item in state.actual_exposures
                     if item.performed_activity_type == "run" and item.performed_on in completed_days]
        actual_known = (bool(completed_days) and {x.performed_on for x in exposures} == completed_days
                        and all(x.actual.distance_km is not None for x in exposures))
        if completed_days:
            week_notes.append("Completed session roles reserve their place in the full week; their prescriptions are not actual quantities.")
            if actual_known and weekly_km is not None and all(unit == "km" for _, unit in amounts):
                actual_km = sum(x.actual.distance_km for x in exposures)
                budget = min(sum(amount for amount, _ in amounts), max(0.0, weekly_km - actual_km))
                if budget <= 0 and any(item is None for item in assignment_commitments):
                    raise ValueError("Recorded running already meets this week's distance target. Review the remaining run-day target before generating additional runs; completed history is preserved.")
                if budget < sum(amount for amount, _ in amounts):
                    amounts = _amounts(
                        assignment_roles, assignment_commitments, budget,
                        state.profile.preferred_session_minutes if state.profile else None, cap,
                        quality_template=quality_template, stage=progression_stage, offset=cycle_offset,
                        notes=week_notes, reference_total=weekly_km,
                    )
                week_notes.append(f"Recorded completed running: {actual_km:g} km; reconcile once, without adding catch-up distance.")
            else:
                unknowns.append(f"The week of {week.start_date} contains completed running without explicit actual distance; the actual weekly total remains unknown, while remaining prescriptions retain their own distances.")
        elif demanding:
            week_notes.append("Demanding commitments influence spacing without erasing the weekly running stimulus, changing the mileage target or proving poor recovery.")
        if conservative:
            week_notes.append("Hold volume and use easy running for the dated recovery concern; later weeks remain conditional, not evidence of recovery.")
        week_notes = list(dict.fromkeys(week_notes))
        extra_commitment_days = {
            item.scheduled_date for item in commitments
            if item.activity_type in {"dance", "other", "mixed"}
        }
        hard_non_run_days = {
            item.scheduled_date for item in commitments
            if item.activity_type != "run" and _demanding(item)
        }
        active_goal = next((goal.focus_key for goal in state.goals if goal.status == "active"), None)
        strength_days = week_input.targets.strength_days
        if strength_days is None:
            strength_days = {
                "running.performance": 1,
                "hyrox.performance": 2,
                "strength.general": 3,
            }.get(active_goal, 2)
        planned_week_load = (
            target_days
            + strength_days
            + len(extra_commitment_days)
        )
        allow_second_variant = planned_week_load <= 5 and len(hard_non_run_days) <= 1
        week_variant = _long_variant(
            offset,
            stage=progression_stage,
            adverse_recovery=adverse_recovery,
            allow_second=allow_second_variant,
        )
        if target_days == 1 and "long" in assignment_roles and progression_stage != "recovery":
            week_variant = "progressive" if (offset // 2) % 2 == 0 else "hotspot"
        long_amounts = [amount for i, (role, (amount, unit)) in enumerate(zip(assignment_roles, amounts))
                        if role == "long" and unit == "km" and assignment_commitments[i] is None]
        if recent_longest is None or not long_amounts:
            week_variant = "comfortable"
        if week_variant != "comfortable":
            week_notes.append(
                "Keep weekly and long-run distance unchanged while placing one controlled faster section inside the long run; shared scheduling separates it from other demanding lower-body work where possible."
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
            policy_refs=(RUNNING_TRAJECTORY_POLICY_ID, OUTLOOK_BUILDER_VERSION, *POLICY_REFS),
        )
        if not amounts:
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
            action=(
                "needs_clarification" if planned_distance is None else
                "reduce" if progression_stage == "recovery" else
                "progress" if progression_stage == "build" else
                "maintain"
            ),
            comparison_basis=basis,
            target=volume_target,
            reasons=tuple(dict.fromkeys([
                f"Saved self-reported baseline: {baseline_km:g} km/week." if baseline_km is not None else "Saved weekly distance is unknown.",
                f"Stage {progression_stage}; requested distance target: {weekly_km:g} km." if weekly_km is not None else "Use a disclosed time-based dose.",
                *week_notes,
            ])),
            conditions=("Future fixed run quantities remain authoritative; completed distance is actual only when explicitly recorded.",),
            unknowns=(() if planned_distance is not None else ("No complete future running-distance prescription is available.",)),
            policy_refs=(RUNNING_TRAJECTORY_POLICY_ID, OUTLOOK_BUILDER_VERSION, *POLICY_REFS),
        )
        structure_decision = TrajectoryDecision(
            decision_id=_identity("decision", week.start_date, "workout_structure"),
            dimension="workout_structure",
            action=("reduce" if progression_stage == "recovery" else
                    "introduce" if offset == 0 else "progress"),
            comparison_basis=basis,
            reasons=((
                "Keep planned intensity conservative around recovery, recent weak run "
                "feedback or active limitations; commitments are handled as scheduling demands.",
            )
                     if conservative else
                     ("Alternate tempo and interval families for complementary, purposeful quality exposure.",)),
            conditions=("Effort overrides pace in adverse conditions or unusual fatigue.",),
            policy_refs=(RUNNING_TRAJECTORY_POLICY_ID, OUTLOOK_BUILDER_VERSION, *POLICY_REFS),
        )
        sessions = []
        role_ordinals = Counter()
        for (scheduled, _, commitment), role, (amount, unit) in zip(assignments, assignment_roles, amounts):
            role_ordinals[role] += 1
            forced_subtype = commitment.prescribed.subtype if commitment else None
            selected_quality_template = (
                _quality_template_for_ordinal(quality_ordinal, forced_subtype)
                if forced_subtype in {"tempo", "intervals"}
                else quality_template
            )
            structure = _structure(
                role, amount, unit, pace_profile,
                quality_template=selected_quality_template,
                quality_family_index=_quality_family_index_for_ordinal(
                    quality_ordinal, selected_quality_template.emphasis,
                ),
                conservative=conservative and commitment is None,
                long_variant="comfortable" if commitment is not None else week_variant,
                forced_subtype=forced_subtype,
            )
            if commitment is not None and commitment.prescribed.distance_km is not None:
                distance = structure.prescribed_running_distance_km()
                difference = commitment.prescribed.distance_km - distance if distance is not None else 0.0
                if abs(difference) > 1e-6:
                    warm_up = structure.segments[0]
                    revised_metres = round((warm_up.distance_metres or 0) + difference * 1000, 3)
                    if warm_up.kind != "warm_up" or not 1000 <= revised_metres <= 2000:
                        raise ValueError("The fixed quality distance cannot fit this template with a 1–2 km warm-up and 1 km cooldown. Review its distance or subtype; the saved commitment is unchanged.")
                    # Explicit user quantities may be fractional; generated doses use 100 m units.
                    structure = structure.model_copy(update={"segments": (
                        warm_up.model_copy(update={"distance_metres": revised_metres}), *structure.segments[1:],
                    )})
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
                    primary_quality=("speed" if structure.family in {
                        "faster_aerobic", "mixed_intervals", "fartlek", "benchmark"
                    } else {
                        "easy": "aerobic_endurance", "endurance": "aerobic_endurance",
                        "long": "aerobic_endurance", "quality": "threshold",
                        "benchmark": "speed",
                    }[actual_role]),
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
        distances = [item.structure.prescribed_running_distance_km() for item in sessions]
        final_distance = (round(sum(distances), 3)
                          if all(x is not None for x in distances) else None)
        if final_distance is not None:
            volume_decision = volume_decision.model_copy(update={
                "target": TrajectoryTarget(minimum=float(final_distance), maximum=float(final_distance), unit="km"),
                "reasons": (*volume_decision.reasons, f"Composed future running: {final_distance:g} km; excludes completed distance and walking recoveries."),
                "unknowns": (),
                "action": ("reduce" if weekly_km is not None and final_distance < weekly_km else
                           "maintain" if volume_decision.action == "needs_clarification" else volume_decision.action),
            })
        else:
            volume_decision = volume_decision.model_copy(update={"target": None})
        quality_sessions = [
            item for item in sessions if item.structure.primary_role == "quality"
        ]
        actual_quality_emphasis = None
        if progression_stage == "recovery" and quality_sessions:
            actual_quality_emphasis = "reduced"
        elif quality_sessions:
            actual_quality_emphasis = (
                "tempo" if quality_sessions[0].structure.family == "controlled_stamina"
                else "intervals"
            )
        elif target_days >= 3 or progression_stage == "recovery":
            actual_quality_emphasis = "reduced"
        if (quality_sessions or "quality" in completed_roles) and progression_stage != "recovery":
            quality_ordinal += 1
        long_sessions = [item for item in sessions if item.structure.primary_role == "long"]
        actual_long_variant = (
            long_sessions[0].structure.template_id.removesuffix("_long")
            if long_sessions and long_sessions[0].structure.template_id in {
                "comfortable_long", "progressive_long", "hotspot_long"
            } else None
        )
        weeks.append(RunningWeekTrajectory(
            index=week_index,
            start_date=week.start_date,
            end_date=week.end_date,
            planning_status="actionable" if week_index == 1 else "provisional",
            progression_stage=progression_stage,
            quality_emphasis=actual_quality_emphasis,
            long_run_variant=actual_long_variant,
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
        progression_anchor_date=progression_anchor,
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
    progression_anchor = value.horizon.start_date
    horizons_touch = current is not None and (
        current.end_date + timedelta(days=7) >= value.horizon.start_date
        and value.horizon.end_date + timedelta(days=7) >= current.start_date
    )
    if current is not None and horizons_touch:
        prior = TrainingOutlookRevision.model_validate(current.content).running_trajectory
        if prior is not None:
            prior_anchor = prior.progression_anchor_date or prior.start_date
            if prior_anchor <= value.horizon.start_date:
                progression_anchor = prior_anchor
    trajectory = build_running_trajectory(value, progression_anchor=progression_anchor)
    hybrid_outlook = build_hybrid_outlook(
        value.state,
        value.horizon,
        value.weeks,
        trajectory,
        manual_removed=value.manual_removed,
    )
    trajectory, hybrid_outlook, _, _, _, _ = coordinate_outlook_schedule(
        value.state, value.weeks, trajectory, hybrid_outlook,
        manual_removed=value.manual_removed,
    )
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
        hybrid_outlook=hybrid_outlook,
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
        if (segment.kind == "recovery" and segment.mode is not None
                and segment.duration_seconds is not None):
            amount = f"{segment.duration_seconds} sec {segment.mode.replace('_', ' ')}"
        else:
            amount = (f"{segment.distance_metres / 1000:g} km" if segment.distance_metres is not None
                      else f"{segment.duration_seconds / 60:g} min")
        intensity = segment.intensity
        guidance = "pace unavailable"
        if intensity.pace is not None:
            guidance = (f"{_format_pace(intensity.pace.fastest_seconds_per_km)}-"
                        f"{_format_pace(intensity.pace.slowest_seconds_per_km)}")
        guidance += f", RPE {intensity.effort.minimum}-{intensity.effort.maximum}"
        text = f"{segment.repetitions} x {amount}" if segment.repetitions > 1 else amount
        text += f" {segment.kind.replace('_', ' ')} ({guidance})"
        if segment.recovery_between is not None:
            recovery = segment.recovery_between
            if recovery.distance_metres is not None:
                dose = f"{recovery.distance_metres / 1000:g} km"
            else:
                dose = f"{recovery.duration_seconds} sec"
            text += f" with {dose} {recovery.mode.replace('_', ' ')} recovery"
        values.append(text)
    return " → ".join(values)


def _explicit_quantity(amount):
    if amount is None or amount.status != "explicit" or amount.value is None:
        return None
    value = amount.value
    return int(value) if float(value).is_integer() else value


def _dose_text(amount, unit_label: str) -> str | None:
    value = _explicit_quantity(amount)
    return None if value is None else f"{value:g} {unit_label}" if isinstance(value, float) else f"{value} {unit_label}"


def _hybrid_exercises(intention) -> list[dict]:
    labels = {
        item.exercise_key: item.label
        for item in intention.composition.exercise_definitions
    }
    exercises = []
    for block in intention.dose.blocks:
        for item in block.items:
            effort = item.effort
            effort_text = None
            if effort is not None:
                if effort.rir is not None:
                    value = _explicit_quantity(effort.rir)
                    if value is not None:
                        effort_text = f"RIR {value}"
                elif effort.rpe is not None:
                    value = _explicit_quantity(effort.rpe)
                    if value is not None:
                        effort_text = f"RPE {value}"
            rest_text = None
            if item.rest is not None:
                rest_text = _dose_text(item.rest.duration_seconds, "sec")
                if rest_text is not None:
                    rest_text = f"{rest_text} {item.rest.mode.replace('_', ' ')}"
            notes = "; ".join(value for value in (effort_text,) if value)
            exercises.append({
                "name": labels.get(item.exercise_key, item.exercise_key),
                "sets": _explicit_quantity(item.sets),
                "reps": _explicit_quantity(item.repetitions),
                "duration": (
                    _dose_text(item.duration, item.duration.unit)
                    if item.duration is not None else None
                ),
                "distance": (
                    _dose_text(item.distance, "m")
                    if item.distance is not None else None
                ),
                "rest": rest_text,
                "notes": notes or None,
            })
    return exercises


def actionable_hybrid_plan_sessions(revision: TrainingOutlookRevision, *, week_index: int = 0) -> list[dict]:
    hybrid = revision.hybrid_outlook
    if hybrid is None:
        return []
    commitments = {item.commitment_id: item for item in revision.source_state.future_commitments}
    template_by_family = {
        "lower_body_strength": ("lower_body", "lower_strength_glute", "hard", "high"),
        "upper_body_strength": ("upper_body", "upper_core_prehab", "moderate", "low_to_medium"),
        "full_body_hybrid_strength": ("full_body", "full_body_hyrox_strength", "hard", "medium_to_high"),
        "hyrox_station_support": ("hyrox", "hyrox_strength_endurance", "moderate", "high"),
        "hyrox_strength_endurance": ("hyrox", "hyrox_strength_endurance", "hard", "high"),
        "hyrox_conditioning": ("hyrox", "hyrox_strength_endurance", "hard", "high"),
    }
    result = []
    for intention in hybrid.weeks[week_index].sessions:
        commitment = next(
            (commitments.get(identity) for identity in intention.source_commitment_ids
             if commitments.get(identity) is not None),
            None,
        )
        if commitment is not None and commitment.status == "accepted":
            continue
        subtype, template_id, intensity, lower_body_load = template_by_family[intention.family]
        duration = commitment.prescribed.duration_min if commitment else None
        if commitment:
            intensity = commitment.prescribed.intensity or intensity
        calendar_id = None
        if commitment is not None and commitment.commitment_id.startswith("calendar_request:"):
            calendar_id = commitment.commitment_id.split(":", 1)[1]
        workout = {
            "activity_type": "strength",
            "subtype": subtype,
            "intensity": intensity,
            "duration_min": duration,
        }
        result.append({
            "day": intention.scheduled_date.strftime("%A"),
            "date": intention.scheduled_date.isoformat(),
            "scheduled_time": None,
            "session": intention.family.replace("_", " ").title(),
            "template_id": template_id,
            "type": "hyrox" if subtype == "hyrox" else "strength",
            "intensity": intensity,
            "duration_min": duration,
            "lower_body_load": lower_body_load,
            "exercises": _hybrid_exercises(intention),
            "run_format": None,
            "purpose": intention.intent.purpose,
            "fallback": "If fatigued, reduce the final accessory work while keeping the main movement controlled.",
            "is_fixed": bool(commitment and commitment.is_fixed),
            "outlook_intention_id": str(intention.intention_id),
            **({"calendar_request_id": calendar_id} if calendar_id else {}),
            "workout": workout,
        })
    return result


def actionable_plan_sessions(revision: TrainingOutlookRevision, *, week_index: int = 0) -> list[dict]:
    trajectory = revision.running_trajectory
    if trajectory is None:
        return []
    commitments = {item.commitment_id: item for item in revision.source_state.future_commitments}
    result = []
    for intention in trajectory.weeks[week_index].sessions:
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
        # Timed walking recoveries make the summary partial, but they do not make
        # the running kilometres unknown. Only distance-free/time-only structures
        # should omit the explicit running distance from the planner handoff.
        distance = dose.explicit_distance_km if dose.distance_coverage != "none" else None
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
        "actionable_sessions": [
            *actionable_plan_sessions(revision),
            *actionable_hybrid_plan_sessions(revision),
        ],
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
    "actionable_hybrid_plan_sessions",
    "actionable_plan_sessions",
    "actionable_outlook_snapshot",
    "build_running_trajectory",
    "create_training_outlook",
    "get_current_training_outlook",
    "load_outlook_build_input",
    "outlook_snapshot",
]
