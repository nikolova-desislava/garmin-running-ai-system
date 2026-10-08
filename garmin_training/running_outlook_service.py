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
from garmin_training.hybrid_outlook import build_hybrid_outlook
from garmin_training.planning_domain import SessionIntent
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


OUTLOOK_BUILDER_VERSION = "running-outlook-builder-v6"
_IDENTITY_NAMESPACE = UUID("e2a9d67d-7144-4e4b-a49f-3799471803fb")
BUILD_INCREASE = 0.10
BUILD_UPPER_INCREASE = 0.12
RECOVERY_REDUCTION = 0.20
ADVERSE_RECOVERY_REDUCTION = 0.30
RECOVERY_QUALITY_SHARE = 0.20
LONG_RUN_REVIEW_RATIO = 1.10
QUALITY_SHARE_MINIMUM = 0.25
QUALITY_SHARE_MAXIMUM = 0.35
LONG_SHARE_TARGET = 0.40
LONG_SHARE_MINIMUM = 0.35
LONG_SHARE_MAXIMUM = 0.45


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


def _walking_recovery_intensity(
    profile: BenchmarkPaceProfile | None,
) -> PlannedRunIntensity:
    easy = _pace_intensity(profile, "easy")
    return PlannedRunIntensity(effort=easy.effort)


def _quality_family_index(offset: int, emphasis: str) -> int:
    ordinal = offset - ((offset + 1) // 4)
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
        # Narrow the broad model band and move toward its faster end as the
        # tempo family progresses. This remains slower than the interval band.
        faster_shift = min(family_index * 2, 4)
        fastest = band.pace.fastest_seconds_per_km - 5 - faster_shift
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


def _ceil_half(value: float) -> float:
    return int(value * 2 + 0.999999) / 2


def _stage(offset: int) -> str:
    if offset == 0:
        return "establish"
    position = offset % 4
    if position == 3:
        return "recovery"
    if position == 0:
        return "return"
    return "build"


def _quality_template(offset: int, forced_subtype: str | None = None) -> _QualityTemplate:
    # Recovery weeks do not consume a family position, so tempo and intervals each
    # progress when that family next appears rather than from one calendar week to the next.
    ordinal = offset - ((offset + 1) // 4)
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
        max(1.0, _round_half(amount * 0.25)) if unit == "km"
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
            (repetitions, round(amount - 1.0 - repetitions * unit, 1))
            for repetitions in range(1, 33)
            if 1.0 <= round(amount - 1.0 - repetitions * unit, 1) <= 2.0
        ]
        if not candidates:
            return None
        repetitions, warm_up = max(candidates)
        return (unit,) * repetitions, warm_up
    cycle_total = sum(work)
    candidates = [
        (cycles, round(amount - 1.0 - cycles * cycle_total, 1))
        for cycles in range(1, 7)
        if 1.0 <= round(amount - 1.0 - cycles * cycle_total, 1) <= 2.0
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
    amount = round(amount, 1)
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
    edge_total = round(amount - work_total, 1)
    cool_down = 1.0
    warm_up = min(warm_up_target, max(1.0, round(edge_total - cool_down, 1)))
    easy_extension = (
        0.0 if spec.emphasis == "intervals"
        else round(edge_total - cool_down - warm_up, 1)
    )
    if easy_extension < 0:
        warm_up = max(1.0, round(edge_total - cool_down, 1))
        easy_extension = 0.0

    segments = [_segment("warm-up", 1, "warm_up", warm_up, "km",
                         _pace_intensity(profile, "easy"))]
    sequence = 2
    if easy_extension > 0:
        segments.append(_segment(
            "easy-extension", sequence, "easy", easy_extension, "km",
            _pace_intensity(profile, "easy"),
        ))
        sequence += 1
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
    if spec.emphasis == "intervals" and len(set(work)) == 1:
        template_id = f"intervals_{len(work)}x{int(round(work[0] * 1000))}m"
    return RunWorkoutStructure(
        template_id=(
            "cruise_intervals" if adapted and spec.emphasis == "tempo" else
            "faster_aerobic_intervals" if adapted else
            template_id
        ),
        family=spec.family,
        primary_role="quality",
        purpose=(
            "Fit controlled quality work to the explicit committed distance."
            if adapted else spec.purpose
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
        item.activity_type in {"strength", "dance", "other", "mixed"} and item.prescribed.intensity == "hard"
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


def _baseline_distance(
    baseline_km: float | None,
    baseline_frequency: int | None,
    run_days: int,
) -> float | None:
    if baseline_km is None or run_days == 0:
        return 0.0 if run_days == 0 else None
    if baseline_frequency and run_days < baseline_frequency:
        return _round_half(baseline_km * run_days / baseline_frequency)
    return _round_half(baseline_km)


def _week_distance(
    baseline_km: float | None,
    *,
    offset: int,
    conservative: bool,
) -> float | None:
    if baseline_km is None or baseline_km == 0:
        return baseline_km
    if conservative:
        return _round_half(baseline_km * (1 - ADVERSE_RECOVERY_REDUCTION))
    peak = baseline_km
    ceiling = int(baseline_km * 1.20 * 2) / 2
    target = baseline_km
    for position in range(1, offset + 1):
        stage = _stage(position)
        if stage == "build":
            increase = BUILD_INCREASE if position == 1 else BUILD_UPPER_INCREASE
            peak = min(ceiling, _round_half(peak * (1 + increase)))
            target = peak
        elif stage == "recovery":
            target = _round_half(peak * (1 - RECOVERY_REDUCTION))
        else:  # return
            target = peak
    return target


def _amounts(
    roles: list[str],
    commitments: list[FutureCommitment | None],
    weekly_km: float | None,
    preferred_minutes: int | None,
    longest_km: float | None,
    *,
    quality_template: _QualityTemplate,
    stage: str,
    offset: int,
) -> tuple[tuple[float, str], ...]:
    minimum_practical_km = max(
        1.5 * len(roles),
        4.0 * len(roles) if "quality" in roles else 1.5,
    )
    if weekly_km is None or weekly_km < minimum_practical_km:
        base = float(preferred_minutes or 30)
        return tuple(
            (float(commitment.prescribed.distance_km), "km")
            if commitment is not None and commitment.prescribed.distance_km is not None
            else (
                round(base * (1.25 if role == "long" else 1.1 if role == "quality" else 1.0)),
                "minutes",
            )
            for role, commitment in zip(roles, commitments)
        )
    fixed = sum(item.prescribed.distance_km or 0.0 for item in commitments if item is not None)
    free_indices = [index for index, item in enumerate(commitments)
                    if item is None or item.prescribed.distance_km is None]
    result: list[tuple[float, str] | None] = [None] * len(roles)
    for index, item in enumerate(commitments):
        if item is not None and item.prescribed.distance_km is not None:
            result[index] = (float(item.prescribed.distance_km), "km")
    remaining = max(0.0, weekly_km - fixed)
    allocated: dict[int, float] = {}
    quality_indices = [index for index in free_indices if roles[index] == "quality"]
    long_indices = [index for index in free_indices if roles[index] == "long"]
    easy_indices = [index for index in free_indices if roles[index] == "easy"]

    quality_maximum = _floor_half(weekly_km * QUALITY_SHARE_MAXIMUM)
    for index in quality_indices:
        commitment = commitments[index]
        subtype = commitment.prescribed.subtype if commitment is not None else None
        spec = (
            _quality_template(offset, subtype)
            if subtype in {"tempo", "intervals"}
            else quality_template
        )
        if stage == "recovery":
            dose = min(
                max(3.0, _round_half(weekly_km * RECOVERY_QUALITY_SHARE)),
                quality_maximum,
                remaining,
            )
        else:
            quality_minimum = _ceil_half(weekly_km * QUALITY_SHARE_MINIMUM)
            dose = min(max(spec.standard_total_km, quality_minimum), quality_maximum, remaining)
        allocated[index] = _round_half(max(3.0, dose))
        remaining = max(0.0, remaining - allocated[index])
    for index in long_indices:
        long_minimum = _ceil_half(weekly_km * LONG_SHARE_MINIMUM)
        long_maximum = _floor_half(weekly_km * LONG_SHARE_MAXIMUM)
        long_target = _round_half(weekly_km * LONG_SHARE_TARGET)
        if longest_km is None:
            dose = long_target
        elif stage == "recovery":
            dose = _round_half(longest_km * 0.9)
        else:
            long_steps = min(2, sum(
                _stage(position) == "build" for position in range(1, offset + 1)
            ))
            dose = max(long_target, longest_km + 0.5 * long_steps)
            review_cap = int(longest_km * LONG_RUN_REVIEW_RATIO * 2) / 2
            dose = min(dose, review_cap)
        dose = min(long_maximum, max(long_minimum, dose))
        allocated[index] = _round_half(max(1.0, min(dose, remaining)))
        remaining = max(0.0, remaining - allocated[index])

    recipients = [index for index in free_indices if index not in allocated]
    for position, index in enumerate(recipients):
        slots = len(recipients) - position
        dose = _round_half(remaining / slots) if slots else 0.0
        allocated[index] = max(1.0, dose)
        remaining = max(0.0, remaining - allocated[index])
    if remaining >= 0.25:
        top_up = easy_indices or quality_indices or long_indices
        if top_up:
            allocated[top_up[-1]] = _round_half(allocated[top_up[-1]] + remaining)

    # Extremely small weekly targets cannot support the requested roles in distance.
    # Keep those sessions explicit in time instead of fabricating a viable kilometre dose.
    for index in free_indices:
        if index not in allocated or allocated[index] < 1.0:
            result[index] = (float(preferred_minutes or 30), "minutes")
        else:
            result[index] = (allocated[index], "km")
    return tuple(result)


def _long_variant(offset: int, *, stage: str, adverse_recovery: bool) -> str:
    if stage == "recovery" or adverse_recovery:
        return "comfortable"
    return ("comfortable", "progressive", "hotspot")[offset % 3]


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
    if progression_anchor > horizon.start_date:
        raise ValueError("The progression anchor cannot follow the outlook start")
    pace_profile = pace_profile_from_state(state)
    baseline = _declared(state, "average_run_distance_per_week")
    frequency = _declared(state, "recent_runs_per_week")
    longest = _declared(state, "longest_recent_run")
    counts = _resolved_counts(value)
    low_recovery = bool(state.recovery_observations and state.recovery_observations[-1].feeling == "low")
    active_limitation = bool(state.profile and state.profile.active_limitations)
    weak_run_feedback = any(
        item.performed_activity_type == "run"
        and item.actual.feeling == "weak"
        and item.performed_on >= state.cutoff_date - timedelta(days=7)
        for item in state.actual_exposures
    )
    assumptions = [
        "Build weeks increase the plan-to-plan distance target by 10%, with later stable builds allowed up to 12%, rounded to 0.5 km; this is a coaching heuristic, not an inferred fitness gain.",
        "Scheduled recovery weeks reduce the latest build peak by 20% while retaining a smaller purposeful quality exposure; adverse recovery context can reduce the baseline by up to 30% and replace quality with easy running.",
        "Quality sessions use a 1 km cooldown, a 1-2 km warm-up, and timed walking recoveries so recovery walking is not counted as running distance.",
        "Long runs rotate between comfortable, progressive-finish and controlled-middle hotspot variants; faster sections remain part of the long-run role and count toward intensity exposure.",
        "Without explicit actual running distance, progression remains capped at 20% above the saved self-reported baseline until the baseline is updated.",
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
        offset = (week.start_date - progression_anchor).days // 7
        progression_stage = _stage(offset)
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
        adverse_recovery = (
            low_recovery or active_limitation or weak_run_feedback
            or any(_demanding(item) for item in commitments)
        )
        conservative = adverse_recovery
        if adverse_recovery:
            progression_stage = "recovery"
        roles = _roles(planned_days)
        if adverse_recovery:
            roles = ["easy" if role == "quality" else role for role in roles]
        quality_template = _quality_template(offset)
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
            if adverse_recovery and role == "quality":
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
        weekly_basis = _baseline_distance(
            float(baseline.value) if baseline else None,
            int(frequency.value) if frequency else None,
            target_days,
        )
        weekly_km = _week_distance(
            weekly_basis,
            offset=offset,
            conservative=conservative,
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
            quality_template=quality_template,
            stage=progression_stage,
            offset=offset,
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
            action=(
                "needs_clarification" if planned_distance is None else
                "reduce" if progression_stage == "recovery" else
                "progress" if progression_stage == "build" else
                "maintain"
            ),
            comparison_basis=basis,
            target=volume_target,
            reasons=(("Plan no future running because the explicit run-day target is zero.",)
                     if target_days == 0 else
                     (f"Apply the {progression_stage} stage to the saved self-reported baseline with practical 0.5 km rounding.",)
                     if planned_distance is not None else
                     ("Use explicit time because recent completed distance is unknown.",)),
            conditions=("Future fixed run quantities remain authoritative even when they exceed the baseline.",),
            unknowns=(() if planned_distance is not None else ("Recent weekly running distance is unknown.",)),
            policy_refs=(RUNNING_TRAJECTORY_POLICY_ID, OUTLOOK_BUILDER_VERSION),
        )
        structure_decision = TrajectoryDecision(
            decision_id=_identity("decision", week.start_date, "workout_structure"),
            dimension="workout_structure",
            action=("reduce" if progression_stage == "recovery" else
                    "introduce" if offset == 0 else "progress"),
            comparison_basis=basis,
            reasons=((
                "Keep planned intensity conservative around recovery, recent weak run "
                "feedback, limitations or demanding commitments.",
            )
                     if conservative else
                     ("Alternate tempo and interval families for complementary, purposeful quality exposure.",)),
            conditions=("Effort overrides pace in adverse conditions or unusual fatigue.",),
            policy_refs=(RUNNING_TRAJECTORY_POLICY_ID, OUTLOOK_BUILDER_VERSION),
        )
        sessions = []
        role_ordinals = Counter()
        for (scheduled, role, commitment), (amount, unit) in zip(assignments, amounts):
            role_ordinals[role] += 1
            forced_subtype = commitment.prescribed.subtype if commitment else None
            selected_quality_template = (
                _quality_template(offset, forced_subtype)
                if forced_subtype in {"tempo", "intervals"}
                else quality_template
            )
            structure = _structure(
                role, amount, unit, pace_profile,
                quality_template=selected_quality_template,
                quality_family_index=_quality_family_index(
                    offset, selected_quality_template.emphasis,
                ),
                conservative=conservative and commitment is None,
                long_variant=(
                    "comfortable" if commitment is not None
                    else _long_variant(offset, stage=progression_stage,
                                      adverse_recovery=adverse_recovery)
                ),
                forced_subtype=forced_subtype,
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
