"""Typed Stage 2 running-trajectory and purposeful-template contracts.

These contracts describe proposed future training. The deterministic builder and
persistence integration live in ``running_outlook_service``.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from garmin_training.calendar_requests import CalendarWorkoutRequest
from garmin_training.planning_domain import SessionIntent
from garmin_training.running_pace import (
    BenchmarkPaceProfile,
    PACE_POLICY_ID,
    PaceBandKey,
    PaceRange,
    RPEGuidance,
)


RUNNING_TRAJECTORY_POLICY_ID = "general-running-outlook-v1"
RUNNING_TEMPLATE_CATALOG_VERSION = "running-templates-v2"

NonEmptyText = Annotated[str, Field(strict=True, min_length=1)]
PositiveFloat = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
ProgressionAction = Literal[
    "introduce", "repeat", "maintain", "progress", "reduce", "replace", "drop",
    "needs_clarification",
]
ProgressionStage = Literal["establish", "build", "recovery", "return"]
QualityEmphasis = Literal["tempo", "intervals", "reduced"]
LongRunVariant = Literal["comfortable", "progressive", "hotspot"]
RecoveryMode = Literal["walk", "easy_jog", "passive"]
TrajectoryDimension = Literal[
    "weekly_volume",
    "frequency",
    "long_run_exposure",
    "quality_exposure",
    "intensity_distribution",
    "workout_structure",
    "pace_effort",
]
RunRole = Literal["easy", "endurance", "long", "quality", "benchmark"]
RunFamily = Literal[
    "easy_endurance",
    "long_run",
    "controlled_stamina",
    "faster_aerobic",
    "mixed_intervals",
    "fartlek",
    "benchmark",
]
SegmentKind = Literal["warm_up", "easy", "work", "recovery", "cool_down"]
DoseUnit = Literal[
    "km", "minutes", "runs_per_week", "repetitions", "seconds_per_km", "percent",
]
BasisKind = Literal[
    "declared_baseline",
    "capability_observation",
    "explicit_actual_exposure",
    "completion_feedback",
    "prior_prescription",
    "recovery_observation",
    "future_commitment",
    "missing_data",
]
VariationReason = Literal[
    "preserve_stimulus",
    "progress_one_dimension",
    "complement_current_emphasis",
    "manage_fatigue",
    "respond_to_new_fact",
    "benchmark_capability",
]


class RunningTrajectoryContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TrajectoryBasisReference(RunningTrajectoryContract):
    kind: BasisKind
    reference_id: NonEmptyText
    note: NonEmptyText | None = None


class TrajectoryTarget(RunningTrajectoryContract):
    minimum: Annotated[float, Field(strict=True, allow_inf_nan=False)]
    maximum: Annotated[float, Field(strict=True, allow_inf_nan=False)]
    unit: DoseUnit

    @model_validator(mode="after")
    def ordered(self):
        if self.minimum > self.maximum:
            raise ValueError("Trajectory target minimum must not exceed maximum")
        if self.unit != "percent" and self.minimum < 0:
            raise ValueError("Trajectory dose values cannot be negative")
        return self


class TrajectoryDecision(RunningTrajectoryContract):
    """One explicit change on one progression dimension."""

    decision_id: UUID = Field(default_factory=uuid4)
    dimension: TrajectoryDimension
    action: ProgressionAction
    comparison_basis: tuple[TrajectoryBasisReference, ...]
    target: TrajectoryTarget | None = None
    reasons: tuple[NonEmptyText, ...]
    conditions: tuple[NonEmptyText, ...] = ()
    unknowns: tuple[NonEmptyText, ...] = ()
    policy_refs: tuple[NonEmptyText, ...]

    @model_validator(mode="after")
    def has_traceable_reason(self):
        if not self.comparison_basis:
            raise ValueError("Trajectory decisions require a comparison basis")
        if not self.reasons:
            raise ValueError("Trajectory decisions require at least one reason")
        if not self.policy_refs:
            raise ValueError("Trajectory decisions require at least one policy reference")
        if self.action == "needs_clarification" and not self.unknowns:
            raise ValueError("A clarification decision must identify an unknown")
        for values, label in (
            (self.reasons, "reasons"),
            (self.conditions, "conditions"),
            (self.unknowns, "unknowns"),
            (self.policy_refs, "policy_refs"),
        ):
            if len(values) != len(set(values)):
                raise ValueError(f"Trajectory decision {label} must be unique")
        refs = [(item.kind, item.reference_id) for item in self.comparison_basis]
        if len(refs) != len(set(refs)):
            raise ValueError("Trajectory comparison references must be unique")
        return self


class SegmentRecovery(RunningTrajectoryContract):
    duration_seconds: Annotated[int, Field(strict=True, gt=0)] | None = None
    distance_metres: PositiveFloat | None = None
    effort: RPEGuidance
    mode: RecoveryMode = "easy_jog"

    @model_validator(mode="after")
    def one_dose(self):
        if (self.duration_seconds is None) == (self.distance_metres is None):
            raise ValueError("Segment recovery requires exactly one time or distance dose")
        if self.mode == "walk" and self.distance_metres is not None:
            raise ValueError("Walking recovery must use a timed dose, not distance")
        return self


class PlannedRunIntensity(RunningTrajectoryContract):
    """A prescription only; it never represents observed pace or exposure."""

    effort: RPEGuidance
    pace_band: PaceBandKey | None = None
    pace: PaceRange | None = None
    pace_policy_id: Literal[
        "benchmark-pace-daniels-gilbert-v1",
        "benchmark-pace-daniels-gilbert-v2",
    ] | None = None
    pace_source: Literal["benchmark_band", "benchmark_session_specific"] = "benchmark_band"

    @model_validator(mode="after")
    def pace_provenance(self):
        values = (self.pace_band, self.pace, self.pace_policy_id)
        if any(value is not None for value in values) and not all(value is not None for value in values):
            raise ValueError("A planned pace requires its band and pace-policy provenance")
        if self.pace_source == "benchmark_session_specific" and self.pace is None:
            raise ValueError("A session-specific pace requires benchmark pace provenance")
        return self


class RunSegment(RunningTrajectoryContract):
    segment_id: NonEmptyText
    sequence: Annotated[int, Field(strict=True, ge=1)]
    kind: SegmentKind
    repetitions: Annotated[int, Field(strict=True, ge=1)] = 1
    distance_metres: PositiveFloat | None = None
    duration_seconds: Annotated[int, Field(strict=True, gt=0)] | None = None
    intensity: PlannedRunIntensity
    recovery_between: SegmentRecovery | None = None
    mode: RecoveryMode | None = None

    @model_validator(mode="after")
    def valid_dose_and_recovery(self):
        if (self.distance_metres is None) == (self.duration_seconds is None):
            raise ValueError("A run segment requires exactly one time or distance dose")
        if self.repetitions == 1 and self.recovery_between is not None:
            raise ValueError("Recovery between repetitions requires at least two repetitions")
        if self.kind != "work" and self.repetitions != 1:
            raise ValueError("Only work segments may repeat")
        return self


class RunDoseSummary(RunningTrajectoryContract):
    """Only direct segment arithmetic; pace never creates an inferred duration."""

    explicit_distance_km: Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
    explicit_duration_min: Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
    distance_coverage: Literal["complete", "partial", "none"]
    duration_coverage: Literal["complete", "partial", "none"]


class RunWorkoutStructure(RunningTrajectoryContract):
    template_id: NonEmptyText
    family: RunFamily
    primary_role: RunRole
    purpose: NonEmptyText
    segments: tuple[RunSegment, ...]
    variation_reasons: tuple[VariationReason, ...]

    @model_validator(mode="after")
    def ordered_segments(self):
        if not self.segments:
            raise ValueError("A run workout structure requires ordered segments")
        sequences = [item.sequence for item in self.segments]
        if sequences != list(range(1, len(self.segments) + 1)):
            raise ValueError("Run segment sequence must be contiguous from one")
        ids = [item.segment_id for item in self.segments]
        if len(ids) != len(set(ids)):
            raise ValueError("Run segment IDs must be unique within a workout")
        if not self.variation_reasons:
            raise ValueError("A workout structure requires a purposeful selection reason")
        if len(self.variation_reasons) != len(set(self.variation_reasons)):
            raise ValueError("Workout variation reasons must be unique")
        return self

    def prescribed_running_distance_km(self) -> float | None:
        """Known running distance, excluding explicitly timed walking recovery.

        The general dose summary describes both running and recovery; mixed units
        there do not necessarily mean any running distance is missing.
        """
        for segment in self.segments:
            if segment.mode != "walk" and segment.distance_metres is None:
                return None
            recovery = segment.recovery_between
            if (recovery is not None and segment.repetitions > 1
                    and recovery.mode != "walk" and recovery.distance_metres is None):
                return None
        return self.dose_summary().explicit_distance_km

    def dose_summary(self) -> RunDoseSummary:
        distance = 0.0
        duration = 0.0
        distance_segments = 0
        duration_segments = 0
        for segment in self.segments:
            if segment.distance_metres is not None:
                distance += segment.distance_metres * segment.repetitions
                distance_segments += 1
            else:
                duration += segment.duration_seconds * segment.repetitions
                duration_segments += 1
            recovery = segment.recovery_between
            if recovery is not None:
                recovery_count = segment.repetitions - 1
                if recovery.distance_metres is not None:
                    distance += recovery.distance_metres * recovery_count
                    distance_segments += 1
                else:
                    duration += recovery.duration_seconds * recovery_count
                    duration_segments += 1
        counted = distance_segments + duration_segments
        distance_coverage = ("none" if distance_segments == 0 else
                             "complete" if duration_segments == 0 else "partial")
        duration_coverage = ("none" if duration_segments == 0 else
                             "complete" if distance_segments == 0 else "partial")
        assert counted > 0  # guaranteed by segment validation
        return RunDoseSummary(
            explicit_distance_km=round(distance / 1000.0, 6),
            explicit_duration_min=round(duration / 60.0, 6),
            distance_coverage=distance_coverage,
            duration_coverage=duration_coverage,
        )


class RunningSessionIntention(RunningTrajectoryContract):
    intention_id: UUID = Field(default_factory=uuid4)
    scheduled_date: date
    action: ProgressionAction
    intent: SessionIntent
    structure: RunWorkoutStructure
    decision_refs: tuple[UUID, ...]
    prior_intention_refs: tuple[UUID, ...] = ()
    source_commitment_ids: tuple[NonEmptyText, ...] = ()
    change_reasons: tuple[NonEmptyText, ...]

    @field_validator("scheduled_date", mode="before")
    @classmethod
    def date_only(cls, value):
        return CalendarWorkoutRequest.require_calendar_date(value)

    @model_validator(mode="after")
    def traced(self):
        if "running" not in self.intent.domains:
            raise ValueError("A running session intention must include the running domain")
        if not self.decision_refs:
            raise ValueError("A running session intention must reference a trajectory decision")
        if not self.change_reasons:
            raise ValueError("A running session intention requires a reason")
        for values, label in (
            (self.decision_refs, "decision references"),
            (self.prior_intention_refs, "prior intention references"),
            (self.source_commitment_ids, "source commitment references"),
            (self.change_reasons, "change reasons"),
        ):
            if len(values) != len(set(values)):
                raise ValueError(f"Running session {label} must be unique")
        return self


class RunningWeekTrajectory(RunningTrajectoryContract):
    index: Annotated[int, Field(strict=True, ge=1, le=4)]
    start_date: date
    end_date: date
    planning_status: Literal["actionable", "provisional"]
    content_detail: Literal["detailed"] = "detailed"
    progression_stage: ProgressionStage | None = None
    quality_emphasis: QualityEmphasis | None = None
    long_run_variant: LongRunVariant | None = None
    requested_run_days: Annotated[int, Field(strict=True, ge=0, le=7)] | None = None
    completed_run_days: Annotated[int, Field(strict=True, ge=0, le=7)] = 0
    decisions: tuple[TrajectoryDecision, ...]
    sessions: tuple[RunningSessionIntention, ...]

    @field_validator("start_date", "end_date", mode="before")
    @classmethod
    def date_only(cls, value):
        return CalendarWorkoutRequest.require_calendar_date(value)

    @model_validator(mode="after")
    def valid_week(self):
        if self.start_date.weekday() != 0 or self.end_date != self.start_date + timedelta(days=6):
            raise ValueError("Running trajectory weeks must be Monday-Sunday")
        decision_ids = {item.decision_id for item in self.decisions}
        if len(decision_ids) != len(self.decisions):
            raise ValueError("Trajectory decision IDs must be unique within a week")
        for session in self.sessions:
            if not self.start_date <= session.scheduled_date <= self.end_date:
                raise ValueError("Running session intentions must fall within their week")
            if not set(session.decision_refs) <= decision_ids:
                raise ValueError("Running session decision references must resolve within the week")
        intention_ids = [item.intention_id for item in self.sessions]
        if len(intention_ids) != len(set(intention_ids)):
            raise ValueError("Running intention IDs must be unique within a week")
        if self.requested_run_days is not None:
            session_days = {item.scheduled_date for item in self.sessions}
            if self.completed_run_days > self.requested_run_days:
                raise ValueError("Completed run days cannot exceed the requested run-day count")
            if len(session_days) + self.completed_run_days != self.requested_run_days:
                raise ValueError(
                    "Completed and planned run days must match the exact requested run-day count"
                )
        return self


class RunningProgressionTrajectory(RunningTrajectoryContract):
    schema_version: Literal[1] = 1
    trajectory_id: UUID = Field(default_factory=uuid4)
    policy_id: Literal["general-running-outlook-v1"] = RUNNING_TRAJECTORY_POLICY_ID
    template_catalog_version: Literal["running-templates-v2"] = RUNNING_TEMPLATE_CATALOG_VERSION
    goal: Literal["general_running_improvement"] = "general_running_improvement"
    factual_cutoff: date
    start_date: date
    end_date: date
    progression_anchor_date: date | None = None
    pace_profile: BenchmarkPaceProfile | None = None
    weeks: tuple[RunningWeekTrajectory, ...]
    assumptions: tuple[NonEmptyText, ...] = ()
    unknowns: tuple[NonEmptyText, ...] = ()

    @field_validator(
        "factual_cutoff", "start_date", "end_date", "progression_anchor_date", mode="before"
    )
    @classmethod
    def date_only(cls, value):
        return None if value is None else CalendarWorkoutRequest.require_calendar_date(value)

    @model_validator(mode="after")
    def contiguous_horizon(self):
        if len(self.weeks) != 4:
            raise ValueError("A running trajectory contains exactly four weeks")
        if self.start_date.weekday() != 0 or self.end_date != self.start_date + timedelta(days=27):
            raise ValueError("A running trajectory spans four Monday-Sunday weeks")
        if self.progression_anchor_date is not None:
            if self.progression_anchor_date.weekday() != 0:
                raise ValueError("The progression anchor must be a Monday")
            if self.progression_anchor_date > self.start_date + timedelta(days=7):
                raise ValueError("The progression anchor cannot follow the first full outlook week")
        intention_ids: set[UUID] = set()
        decision_ids: set[UUID] = set()
        for index, week in enumerate(self.weeks, start=1):
            expected_start = self.start_date + timedelta(days=(index - 1) * 7)
            expected_status = "actionable" if index == 1 else "provisional"
            if (week.index != index or week.start_date != expected_start
                    or week.planning_status != expected_status):
                raise ValueError("Running trajectory weeks must be contiguous and correctly staged")
            for decision in week.decisions:
                if decision.decision_id in decision_ids:
                    raise ValueError("Trajectory decision IDs must be unique across the horizon")
                decision_ids.add(decision.decision_id)
            for session in week.sessions:
                if set(session.prior_intention_refs) - intention_ids:
                    raise ValueError("Prior intention references must point to an earlier trajectory week")
                if session.intention_id in intention_ids:
                    raise ValueError("Running intention IDs must be unique across the horizon")
                intention_ids.add(session.intention_id)
        if self.pace_profile is not None:
            if self.pace_profile.cutoff_date != self.factual_cutoff:
                raise ValueError("Pace profile and running trajectory must share a factual cutoff")
        pace_prescriptions = [
            segment.intensity
            for week in self.weeks
            for session in week.sessions
            for segment in session.structure.segments
            if segment.intensity.pace is not None
        ]
        if pace_prescriptions and (self.pace_profile is None or self.pace_profile.freshness != "current"):
            raise ValueError("Planned pace ranges require a current frozen benchmark pace profile")
        if self.pace_profile is not None:
            available_bands = {band.key: band.pace for band in self.pace_profile.bands}
            for prescription in pace_prescriptions:
                expected = available_bands.get(prescription.pace_band)
                if prescription.pace_source == "benchmark_band":
                    if expected != prescription.pace:
                        raise ValueError(
                            "Planned pace ranges must match their frozen benchmark pace profile"
                        )
                elif expected is None:
                    raise ValueError("Session-specific pace requires a known frozen pace band")
                elif (
                    prescription.pace.fastest_seconds_per_km < expected.fastest_seconds_per_km - 20
                    or prescription.pace.slowest_seconds_per_km > expected.slowest_seconds_per_km + 20
                ):
                    raise ValueError(
                        "Session-specific pace ranges must stay close to their frozen benchmark band"
                    )
        if len(self.assumptions) != len(set(self.assumptions)):
            raise ValueError("Trajectory assumptions must be unique")
        if len(self.unknowns) != len(set(self.unknowns)):
            raise ValueError("Trajectory unknowns must be unique")
        return self


class RunningTemplateDefinition(RunningTrajectoryContract):
    template_id: NonEmptyText
    family: RunFamily
    primary_role: RunRole
    purpose: NonEmptyText
    supported_pace_bands: tuple[PaceBandKey, ...]
    coaching_basis: Literal["established_method", "coaching_template"]
    evidence_refs: tuple[NonEmptyText, ...]
    permitted_variation_reasons: tuple[VariationReason, ...]

    @model_validator(mode="after")
    def unique_values(self):
        for values, label in (
            (self.supported_pace_bands, "pace bands"),
            (self.evidence_refs, "evidence references"),
            (self.permitted_variation_reasons, "variation reasons"),
        ):
            if not values:
                raise ValueError(f"Running template {label} must not be empty")
            if len(values) != len(set(values)):
                raise ValueError(f"Running template {label} must be unique")
        return self


_COMMON_REASONS: tuple[VariationReason, ...] = (
    "preserve_stimulus", "progress_one_dimension", "manage_fatigue", "respond_to_new_fact",
)
_EVIDENCE = "docs/running_outlook_policy_approval.md"

RUNNING_TEMPLATE_CATALOG = (
    RunningTemplateDefinition(
        template_id="comfortable_easy", family="easy_endurance", primary_role="easy",
        purpose="Accumulate relaxed conversational aerobic running.",
        supported_pace_bands=("easy",), coaching_basis="established_method",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=_COMMON_REASONS,
    ),
    RunningTemplateDefinition(
        template_id="short_easy_recovery", family="easy_endurance", primary_role="easy",
        purpose="Retain an easy running exposure at a shorter, lower-demand dose.",
        supported_pace_bands=("easy",), coaching_basis="coaching_template",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=_COMMON_REASONS,
    ),
    RunningTemplateDefinition(
        template_id="steady_aerobic", family="easy_endurance", primary_role="endurance",
        purpose="Add controlled aerobic work below threshold.",
        supported_pace_bands=("easy", "controlled_moderate"), coaching_basis="coaching_template",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=_COMMON_REASONS,
    ),
    RunningTemplateDefinition(
        template_id="comfortable_long", family="long_run", primary_role="long",
        purpose="Develop endurance through a predominantly easy longer exposure.",
        supported_pace_bands=("easy",), coaching_basis="established_method",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=_COMMON_REASONS,
    ),
    RunningTemplateDefinition(
        template_id="progressive_long", family="long_run", primary_role="long",
        purpose="Keep the long-run role while adding a controlled progressively faster finish.",
        supported_pace_bands=("easy", "controlled_moderate"), coaching_basis="coaching_template",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=_COMMON_REASONS,
    ),
    RunningTemplateDefinition(
        template_id="hotspot_long", family="long_run", primary_role="long",
        purpose="Keep the long-run role with one controlled faster section between easy running.",
        supported_pace_bands=("easy", "controlled_moderate"), coaching_basis="coaching_template",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=_COMMON_REASONS,
    ),
    RunningTemplateDefinition(
        template_id="continuous_tempo", family="controlled_stamina", primary_role="quality",
        purpose="Sustain controlled threshold-like work continuously.",
        supported_pace_bands=("easy", "threshold"), coaching_basis="established_method",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=_COMMON_REASONS,
    ),
    RunningTemplateDefinition(
        template_id="cruise_intervals", family="controlled_stamina", primary_role="quality",
        purpose="Accumulate controlled stamina work in longer repetitions with short recovery.",
        supported_pace_bands=("easy", "threshold"), coaching_basis="established_method",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=_COMMON_REASONS,
    ),
    RunningTemplateDefinition(
        template_id="broken_tempo", family="controlled_stamina", primary_role="quality",
        purpose="Accumulate controlled tempo work in repetitions with walking recovery.",
        supported_pace_bands=("easy", "threshold"), coaching_basis="established_method",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=_COMMON_REASONS,
    ),
    RunningTemplateDefinition(
        template_id="tempo_3x1km", family="controlled_stamina", primary_role="quality",
        purpose="Accumulate below-threshold work in three controlled kilometre repetitions.",
        supported_pace_bands=("easy", "threshold"), coaching_basis="coaching_template",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=_COMMON_REASONS,
    ),
    RunningTemplateDefinition(
        template_id="tempo_2x2km", family="controlled_stamina", primary_role="quality",
        purpose="Progress below-threshold stamina through two longer controlled repetitions.",
        supported_pace_bands=("easy", "threshold"), coaching_basis="coaching_template",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=_COMMON_REASONS,
    ),
    RunningTemplateDefinition(
        template_id="faster_aerobic_intervals", family="faster_aerobic", primary_role="quality",
        purpose="Accumulate controlled hard aerobic work in one-to-five-minute repetitions.",
        supported_pace_bands=("easy", "interval"), coaching_basis="established_method",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=_COMMON_REASONS,
    ),
    RunningTemplateDefinition(
        template_id="intervals_6x400m", family="faster_aerobic", primary_role="quality",
        purpose="Accumulate controlled above-threshold work in six 400 metre repetitions.",
        supported_pace_bands=("easy", "interval"), coaching_basis="coaching_template",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=_COMMON_REASONS,
    ),
    RunningTemplateDefinition(
        template_id="intervals_8x400m", family="faster_aerobic", primary_role="quality",
        purpose="Progress controlled above-threshold work through eight 400 metre repetitions.",
        supported_pace_bands=("easy", "interval"), coaching_basis="coaching_template",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=_COMMON_REASONS,
    ),
    RunningTemplateDefinition(
        template_id="intervals_10x400m", family="faster_aerobic", primary_role="quality",
        purpose="Extend controlled above-threshold work through ten 400 metre repetitions.",
        supported_pace_bands=("easy", "interval"), coaching_basis="coaching_template",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=("progress_one_dimension",),
    ),
    RunningTemplateDefinition(
        template_id="intervals_12x400m", family="faster_aerobic", primary_role="quality",
        purpose="Extend controlled above-threshold work through twelve 400 metre repetitions.",
        supported_pace_bands=("easy", "interval"), coaching_basis="coaching_template",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=("progress_one_dimension",),
    ),
    RunningTemplateDefinition(
        template_id="intervals_5x800m", family="faster_aerobic", primary_role="quality",
        purpose="Progress controlled above-threshold work through five 800 metre repetitions.",
        supported_pace_bands=("easy", "interval"), coaching_basis="coaching_template",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=_COMMON_REASONS,
    ),
    RunningTemplateDefinition(
        template_id="intervals_6x800m", family="faster_aerobic", primary_role="quality",
        purpose="Extend controlled above-threshold work through six 800 metre repetitions.",
        supported_pace_bands=("easy", "interval"), coaching_basis="coaching_template",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=("progress_one_dimension",),
    ),
    RunningTemplateDefinition(
        template_id="intervals_4x800m", family="faster_aerobic", primary_role="quality",
        purpose="Progress controlled above-threshold work through longer 800 metre repetitions.",
        supported_pace_bands=("easy", "interval"), coaching_basis="coaching_template",
        evidence_refs=(_EVIDENCE,), permitted_variation_reasons=_COMMON_REASONS,
    ),
    RunningTemplateDefinition(
        template_id="interval_ladder_200_400_800_400_200", family="mixed_intervals",
        primary_role="quality",
        purpose="Vary repetition length while keeping each work segment above threshold and controlled.",
        supported_pace_bands=("easy", "interval", "repetition"),
        coaching_basis="coaching_template", evidence_refs=(_EVIDENCE,),
        permitted_variation_reasons=(*_COMMON_REASONS, "complement_current_emphasis"),
    ),
    RunningTemplateDefinition(
        template_id="mixed_length_intervals", family="mixed_intervals", primary_role="quality",
        purpose="Vary repetition length and pace while preserving a stated quality purpose and total dose.",
        supported_pace_bands=("easy", "threshold", "interval", "repetition"),
        coaching_basis="coaching_template", evidence_refs=(_EVIDENCE,),
        permitted_variation_reasons=(*_COMMON_REASONS, "complement_current_emphasis"),
    ),
    RunningTemplateDefinition(
        template_id="controlled_fartlek", family="fartlek", primary_role="quality",
        purpose="Alternate purposeful time-based faster and easier segments.",
        supported_pace_bands=("easy", "controlled_moderate", "threshold", "interval"),
        coaching_basis="established_method", evidence_refs=(_EVIDENCE,),
        permitted_variation_reasons=(*_COMMON_REASONS, "complement_current_emphasis"),
    ),
    RunningTemplateDefinition(
        template_id="controlled_benchmark", family="benchmark", primary_role="benchmark",
        purpose="Refresh capability evidence while replacing, rather than adding, weekly quality demand.",
        supported_pace_bands=("easy", "interval"), coaching_basis="coaching_template",
        evidence_refs=(_EVIDENCE,),
        permitted_variation_reasons=("benchmark_capability", "respond_to_new_fact"),
    ),
)


class RunningPolicyPreview(RunningTrajectoryContract):
    schema_version: Literal[1] = 1
    trajectory_policy_id: Literal["general-running-outlook-v1"] = RUNNING_TRAJECTORY_POLICY_ID
    pace_policy_id: Literal[
        "benchmark-pace-daniels-gilbert-v1",
        "benchmark-pace-daniels-gilbert-v2",
    ] = PACE_POLICY_ID
    goal: Literal["general_running_improvement"] = "general_running_improvement"
    status: Literal["contracts_only_not_production_input"] = "contracts_only_not_production_input"
    pace_profile: BenchmarkPaceProfile | None = None
    templates: tuple[RunningTemplateDefinition, ...] = RUNNING_TEMPLATE_CATALOG
    unknowns: tuple[NonEmptyText, ...] = ()


__all__ = [
    "BasisKind", "DoseUnit", "PlannedRunIntensity", "ProgressionAction",
    "LongRunVariant", "RecoveryMode",
    "RUNNING_TEMPLATE_CATALOG", "RUNNING_TEMPLATE_CATALOG_VERSION",
    "RUNNING_TRAJECTORY_POLICY_ID", "RunDoseSummary", "RunFamily", "RunRole",
    "RunSegment", "RunWorkoutStructure", "RunningPolicyPreview",
    "RunningProgressionTrajectory", "RunningSessionIntention", "RunningTemplateDefinition",
    "RunningWeekTrajectory", "SegmentRecovery", "TrajectoryBasisReference",
    "TrajectoryDecision", "TrajectoryDimension", "TrajectoryTarget", "VariationReason",
]
