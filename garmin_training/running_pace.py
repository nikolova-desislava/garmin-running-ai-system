"""Versioned benchmark-to-pace guidance for the running outlook preview.

The policy is deliberately separate from production planning. It converts one
dated, currently self-reported capability observation into reviewable pace bands
while retaining effort guidance and the distinction between a performance model,
an imported activity and measured physiology.
"""

from __future__ import annotations

from datetime import date, timedelta
import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from garmin_training.athlete_state import AthleteStateSnapshot, CapabilityObservation, SourceReference
from garmin_training.calendar_requests import CalendarWorkoutRequest


PACE_POLICY_ID = "benchmark-pace-daniels-gilbert-v2"
ACTUAL_BENCHMARK_DAYS = 84
ESTIMATED_BENCHMARK_DAYS = 42
PACE_ROUNDING_SECONDS = 5

PositiveFloat = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
PaceBandKey = Literal["easy", "controlled_moderate", "threshold", "interval", "repetition"]

_DISTANCE_METRES = {
    "5k": 5_000.0,
    "10k": 10_000.0,
    "half_marathon": 21_097.5,
    "marathon": 42_195.0,
}


class PacePolicyContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RPEGuidance(PacePolicyContract):
    """Subjective 0-10 exertion guidance; 10/all-out is outside policy v1."""

    minimum: Annotated[int, Field(strict=True, ge=0, le=9)]
    maximum: Annotated[int, Field(strict=True, ge=0, le=9)]
    description: Annotated[str, Field(strict=True, min_length=1)]
    talk_test: Literal[
        "conversational",
        "short_sentences",
        "few_words",
        "not_useful_for_short_repetitions",
    ]

    @model_validator(mode="after")
    def ordered(self):
        if self.minimum > self.maximum:
            raise ValueError("RPE minimum must not exceed maximum")
        return self


class PaceRange(PacePolicyContract):
    """Practical pace range; fewer seconds per kilometre is faster."""

    fastest_seconds_per_km: Annotated[int, Field(strict=True, gt=0)]
    slowest_seconds_per_km: Annotated[int, Field(strict=True, gt=0)]
    rounding_seconds: Literal[5] = PACE_ROUNDING_SECONDS

    @model_validator(mode="after")
    def ordered(self):
        if self.fastest_seconds_per_km > self.slowest_seconds_per_km:
            raise ValueError("Fastest pace must not be slower than the slowest pace")
        return self


class TrainingPaceBand(PacePolicyContract):
    key: PaceBandKey
    model_intensity_min: Annotated[float, Field(strict=True, gt=0, le=1)] | None = None
    model_intensity_max: Annotated[float, Field(strict=True, gt=0, le=1)] | None = None
    calculation: Literal["modeled_oxygen_demand", "equivalent_mile_performance"]
    pace: PaceRange
    effort: RPEGuidance
    guidance: Annotated[str, Field(strict=True, min_length=1)]

    @model_validator(mode="after")
    def intensity_shape(self):
        values = (self.model_intensity_min, self.model_intensity_max)
        if self.calculation == "modeled_oxygen_demand":
            if None in values:
                raise ValueError("Modeled oxygen-demand bands require an intensity range")
            if self.model_intensity_min > self.model_intensity_max:
                raise ValueError("Model intensity minimum must not exceed maximum")
        elif any(value is not None for value in values):
            raise ValueError("Equivalent-mile pace does not use a modeled intensity percentage")
        return self


class BenchmarkPaceProfile(PacePolicyContract):
    """Frozen calculation from one capability observation at an explicit cutoff."""

    schema_version: Literal[1] = 1
    policy_id: Literal[
        "benchmark-pace-daniels-gilbert-v1",
        "benchmark-pace-daniels-gilbert-v2",
    ] = PACE_POLICY_ID
    cutoff_date: date
    benchmark_kind: Literal["actual_benchmark", "estimated_benchmark"]
    benchmark_distance: Literal["5k", "10k", "half_marathon", "marathon"]
    benchmark_elapsed_seconds: Annotated[int, Field(strict=True, gt=0)]
    benchmark_observed_on: date
    benchmark_source: SourceReference
    age_days: Annotated[int, Field(strict=True, ge=0)]
    valid_through: date
    freshness: Literal["current", "stale"]
    performance_index: PositiveFloat
    bands: tuple[TrainingPaceBand, ...] = ()
    limitations: tuple[str, ...]

    @model_validator(mode="after")
    def usable_only_when_current(self):
        if self.benchmark_observed_on > self.cutoff_date:
            raise ValueError("A benchmark pace profile cannot use a future observation")
        if self.freshness == "current" and not self.bands:
            raise ValueError("A current benchmark pace profile requires pace bands")
        if self.freshness == "stale" and self.bands:
            raise ValueError("A stale benchmark must not produce prescribed pace bands")
        keys = [band.key for band in self.bands]
        if len(keys) != len(set(keys)):
            raise ValueError("Pace band keys must be unique")
        return self


def _oxygen_cost(velocity_metres_per_minute: float) -> float:
    return -4.60 + 0.182258 * velocity_metres_per_minute + 0.000104 * velocity_metres_per_minute ** 2


def _sustainable_fraction(duration_minutes: float) -> float:
    return (
        0.8
        + 0.1894393 * math.exp(-0.012778 * duration_minutes)
        + 0.2989558 * math.exp(-0.1932605 * duration_minutes)
    )


def calculate_performance_index(*, distance_metres: float, elapsed_seconds: int) -> float:
    """Apply the published Daniels-Gilbert equations without claiming lab VO2max."""

    if not math.isfinite(distance_metres) or distance_metres <= 0:
        raise ValueError("Benchmark distance must be positive and finite")
    if isinstance(elapsed_seconds, bool) or not isinstance(elapsed_seconds, int) or elapsed_seconds <= 0:
        raise ValueError("Benchmark elapsed seconds must be a positive integer")
    duration_minutes = elapsed_seconds / 60.0
    velocity = distance_metres / duration_minutes
    value = _oxygen_cost(velocity) / _sustainable_fraction(duration_minutes)
    if not math.isfinite(value) or value <= 0:
        raise ValueError("Benchmark is outside the supported Daniels-Gilbert calculation domain")
    return value


def _velocity_for_fraction(performance_index: float, fraction: float) -> float:
    # Solve 0.000104v^2 + 0.182258v - 4.60 = fraction * index.
    a = 0.000104
    b = 0.182258
    c = -4.60 - fraction * performance_index
    discriminant = b * b - 4 * a * c
    return (-b + math.sqrt(discriminant)) / (2 * a)


def _equivalent_time_seconds(performance_index: float, distance_metres: float) -> float:
    """Invert the performance equations for a race distance using bisection."""

    low_seconds, high_seconds = 60.0, 24 * 60.0 * 60.0

    def score(seconds: float) -> float:
        minutes = seconds / 60.0
        return _oxygen_cost(distance_metres / minutes) / _sustainable_fraction(minutes)

    if score(low_seconds) < performance_index or score(high_seconds) > performance_index:
        raise ValueError("Performance index is outside the supported equivalent-time domain")
    for _ in range(100):
        midpoint = (low_seconds + high_seconds) / 2
        if score(midpoint) > performance_index:
            low_seconds = midpoint
        else:
            high_seconds = midpoint
    return (low_seconds + high_seconds) / 2


def _rounded_seconds_per_km(velocity_metres_per_minute: float) -> int:
    seconds = 60_000.0 / velocity_metres_per_minute
    return int(math.floor(seconds / PACE_ROUNDING_SECONDS + 0.5) * PACE_ROUNDING_SECONDS)


def _fraction_band(
    key: PaceBandKey,
    performance_index: float,
    minimum: float,
    maximum: float,
    effort: RPEGuidance,
    guidance: str,
) -> TrainingPaceBand:
    slowest = _rounded_seconds_per_km(_velocity_for_fraction(performance_index, minimum))
    fastest = _rounded_seconds_per_km(_velocity_for_fraction(performance_index, maximum))
    return TrainingPaceBand(
        key=key,
        model_intensity_min=minimum,
        model_intensity_max=maximum,
        calculation="modeled_oxygen_demand",
        pace=PaceRange(fastest_seconds_per_km=fastest, slowest_seconds_per_km=slowest),
        effort=effort,
        guidance=guidance,
    )


def _pace_bands(performance_index: float) -> tuple[TrainingPaceBand, ...]:
    bands = [
        _fraction_band(
            "easy", performance_index, 0.59, 0.74,
            RPEGuidance(minimum=2, maximum=4, description="Easy, relaxed and conversational.",
                        talk_test="conversational"),
            "Use as a broad range or ceiling; never force the faster end.",
        ),
        _fraction_band(
            "controlled_moderate", performance_index, 0.80, 0.86,
            RPEGuidance(minimum=4, maximum=5, description="Moderate and controlled.",
                        talk_test="short_sentences"),
            "For purposeful progressive finishes or hotspot segments below threshold.",
        ),
        _fraction_band(
            "threshold", performance_index, 0.83, 0.88,
            RPEGuidance(minimum=6, maximum=7, description="Challenging but sustainably controlled.",
                        talk_test="few_words"),
            "Use the easier end first for continuous tempo or longer cruise intervals.",
        ),
        _fraction_band(
            "interval", performance_index, 0.97, 1.0,
            RPEGuidance(minimum=8, maximum=8, description="Hard, focused and controlled; not all-out.",
                        talk_test="few_words"),
            "For approximately one-to-five-minute work bouts with explicit recovery; use conservatively.",
        ),
    ]
    mile_seconds = _equivalent_time_seconds(performance_index, 1_609.344)
    repetition_pace = int(math.floor((mile_seconds / 1.609344) / PACE_ROUNDING_SECONDS + 0.5)
                          * PACE_ROUNDING_SECONDS)
    bands.append(TrainingPaceBand(
        key="repetition", calculation="equivalent_mile_performance",
        pace=PaceRange(fastest_seconds_per_km=repetition_pace,
                       slowest_seconds_per_km=repetition_pace),
        effort=RPEGuidance(
            minimum=8, maximum=9, description="Very hard short work with full recovery and relaxed form.",
            talk_test="not_useful_for_short_repetitions",
        ),
        guidance="Optional short controlled repetitions; maximal sprinting is outside policy v1.",
    ))
    return tuple(bands)


def build_benchmark_pace_profile(
    observation: CapabilityObservation,
    *,
    cutoff: date,
) -> BenchmarkPaceProfile:
    cutoff = CalendarWorkoutRequest.require_calendar_date(cutoff)
    if observation.observed_on > cutoff:
        raise ValueError("A future benchmark cannot calibrate current training pace")
    distance_metres = _DISTANCE_METRES[observation.distance]
    performance_index = calculate_performance_index(
        distance_metres=distance_metres, elapsed_seconds=observation.elapsed_seconds)
    max_age = (ACTUAL_BENCHMARK_DAYS if observation.kind == "actual_benchmark"
               else ESTIMATED_BENCHMARK_DAYS)
    valid_through = observation.observed_on + timedelta(days=max_age)
    current = cutoff <= valid_through
    limitations = [
        "This performance-derived coaching model is not a laboratory VO2max or threshold measurement.",
        "Pace guidance must remain paired with RPE and yield to conditions and unusual fatigue.",
    ]
    if observation.kind == "estimated_benchmark":
        limitations.append("The benchmark is estimated; prefer the easier end of each pace range.")
    if not current:
        limitations.append("The benchmark is stale; calculated pace bands are unavailable.")
    return BenchmarkPaceProfile(
        cutoff_date=cutoff,
        benchmark_kind=observation.kind,
        benchmark_distance=observation.distance,
        benchmark_elapsed_seconds=observation.elapsed_seconds,
        benchmark_observed_on=observation.observed_on,
        benchmark_source=observation.source,
        age_days=(cutoff - observation.observed_on).days,
        valid_through=valid_through,
        freshness="current" if current else "stale",
        performance_index=performance_index,
        bands=_pace_bands(performance_index) if current else (),
        limitations=tuple(limitations),
    )


def pace_profile_from_state(state: AthleteStateSnapshot) -> BenchmarkPaceProfile | None:
    """Choose a current actual benchmark first, then a current estimate, without mutation."""

    profiles = [build_benchmark_pace_profile(item, cutoff=state.cutoff_date)
                for item in state.capability_observations]
    if not profiles:
        return None
    profiles.sort(key=lambda item: (
        item.freshness == "current",
        item.benchmark_kind == "actual_benchmark",
        item.benchmark_observed_on,
    ), reverse=True)
    return profiles[0]


__all__ = [
    "ACTUAL_BENCHMARK_DAYS", "BenchmarkPaceProfile", "ESTIMATED_BENCHMARK_DAYS",
    "PACE_POLICY_ID", "PaceBandKey", "PaceRange", "RPEGuidance", "TrainingPaceBand",
    "build_benchmark_pace_profile", "calculate_performance_index", "pace_profile_from_state",
]
