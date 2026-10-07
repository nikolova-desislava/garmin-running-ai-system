"""Typed planned-dose contracts for composed sessions.

This module represents a workout prescription after exercise selection but before
the production planner.  It does not calculate training progression or invent
sets, repetitions, loads, pace, or distance.  Missing quantities remain
unknown, while explicit zero values remain serializable facts.
"""

from __future__ import annotations

from typing import Annotated, Literal, Mapping

from pydantic import Field, field_validator, model_validator

from garmin_training.planning_domain import DomainContract, NonEmptyText
from garmin_training.workout_architecture import ValidationFinding
from garmin_training.workout_composer import WorkoutComposition


WORKOUT_DOSE_VERSION = "workout-dose-v1"

DoseUnit = Literal[
    "sets",
    "repetitions",
    "rounds",
    "seconds",
    "meters",
    "kilometers",
    "minutes",
    "kilograms",
    "rpe",
    "rir",
]
DoseStatus = Literal["unknown", "explicit"]
DoseClassification = Literal[
    "hard_working_set",
    "accessory_set",
    "technical_attempt",
    "circuit_round",
    "unknown",
]
ExerciseRole = Literal["warm_up", "main", "accessory", "station", "technical", "prehab"]
SessionBlockKind = Literal[
    "warm_up",
    "main_strength",
    "accessory",
    "station_technique",
    "conditioning",
    "prehab",
    "running",
    "cool_down",
    "recovery",
]
RestMode = Literal["walking", "easy_jog", "passive", "none", "unknown"]
NonNegativeDose = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]


class WorkoutDoseContract(DomainContract):
    """Strict, immutable contracts for planned session dose."""


class DoseAmount(WorkoutDoseContract):
    """A unit-bearing quantity where unknown is distinct from zero."""

    unit: DoseUnit
    status: DoseStatus = "unknown"
    value: NonNegativeDose | None = None

    @model_validator(mode="after")
    def validate_status_value(self) -> "DoseAmount":
        if self.status == "explicit" and self.value is None:
            raise ValueError("An explicit dose amount requires a value")
        if self.status == "unknown" and self.value is not None:
            raise ValueError("An unknown dose amount must not carry a value")
        return self


class EffortTarget(WorkoutDoseContract):
    """Optional RPE/RIR guidance without converting one into the other."""

    rpe: DoseAmount | None = None
    rir: DoseAmount | None = None

    @model_validator(mode="after")
    def validate_effort_units(self) -> "EffortTarget":
        if self.rpe is not None:
            if self.rpe.unit != "rpe":
                raise ValueError("RPE must use the rpe unit")
            if self.rpe.status == "explicit" and (self.rpe.value is None or self.rpe.value > 10):
                raise ValueError("Explicit RPE must be between 0 and 10")
        if self.rir is not None:
            if self.rir.unit != "rir":
                raise ValueError("RIR must use the rir unit")
            if self.rir.status == "explicit" and (self.rir.value is None or self.rir.value > 10):
                raise ValueError("Explicit RIR must be between 0 and 10")
        return self


class RestTarget(WorkoutDoseContract):
    """Rest mode and duration; no recovery mode is inferred from omission."""

    mode: RestMode = "unknown"
    duration_seconds: DoseAmount = DoseAmount(unit="seconds")

    @model_validator(mode="after")
    def validate_rest_units(self) -> "RestTarget":
        if self.duration_seconds.unit != "seconds":
            raise ValueError("Rest duration must use seconds")
        return self


class ExercisePrescription(WorkoutDoseContract):
    """One exact exercise with optional planned dose fields."""

    exercise_key: NonEmptyText
    role: ExerciseRole
    classification: DoseClassification = "unknown"
    sets: DoseAmount | None = None
    repetitions: DoseAmount | None = None
    duration: DoseAmount | None = None
    distance: DoseAmount | None = None
    load: DoseAmount | None = None
    effort: EffortTarget | None = None
    rest: RestTarget | None = None
    source_refs: tuple[NonEmptyText, ...] = ()

    @field_validator("exercise_key", mode="before")
    @classmethod
    def trim_key(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_dose_units(self) -> "ExercisePrescription":
        expected_units = {
            "sets": "sets",
            "repetitions": "repetitions",
            "duration": {"seconds", "minutes"},
            "distance": {"meters", "kilometers"},
            "load": "kilograms",
        }
        for field_name, expected in expected_units.items():
            amount = getattr(self, field_name)
            if amount is None:
                continue
            allowed = expected if isinstance(expected, set) else {expected}
            if amount.unit not in allowed:
                raise ValueError(f"{field_name} must use one of {sorted(allowed)}")
        if len(self.source_refs) != len(set(self.source_refs)):
            raise ValueError("Exercise prescription source references must be unique")
        return self

    def unknown_fields(self) -> tuple[str, ...]:
        fields: list[str] = []
        if self.classification == "unknown":
            fields.append("classification")
        if all(value is None for value in (self.sets, self.repetitions, self.duration, self.distance, self.load)):
            fields.append("dose")
        return tuple(fields)


class SessionBlock(WorkoutDoseContract):
    """A typed block that keeps station, technique, circuit, and running roles distinct."""

    block_key: NonEmptyText
    kind: SessionBlockKind
    items: tuple[ExercisePrescription, ...] = ()
    duration: DoseAmount | None = None
    rounds: DoseAmount | None = None
    running_distance: DoseAmount | None = None
    between_round_rest: RestTarget | None = None
    source_refs: tuple[NonEmptyText, ...] = ()

    @field_validator("block_key", mode="before")
    @classmethod
    def trim_block_key(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_block(self) -> "SessionBlock":
        item_keys = [item.exercise_key for item in self.items]
        if len(item_keys) != len(set(item_keys)):
            raise ValueError("Exercise keys must be unique within a dose block")
        if self.rounds is not None and self.rounds.unit != "rounds":
            raise ValueError("Block rounds must use the rounds unit")
        if self.duration is not None and self.duration.unit not in {"seconds", "minutes"}:
            raise ValueError("Block duration must use seconds or minutes")
        if self.running_distance is not None and self.running_distance.unit not in {"meters", "kilometers"}:
            raise ValueError("Block running distance must use meters or kilometers")
        if len(self.source_refs) != len(set(self.source_refs)):
            raise ValueError("Block source references must be unique")
        return self


class SessionDoseSummary(WorkoutDoseContract):
    """Separate summaries so unlike forms of work are never silently added."""

    hard_working_sets: DoseAmount
    accessory_sets: DoseAmount
    technical_attempts: DoseAmount
    circuit_rounds: DoseAmount
    running_distance: DoseAmount

    @model_validator(mode="after")
    def validate_summary_units(self) -> "SessionDoseSummary":
        expected = {
            "hard_working_sets": "sets",
            "accessory_sets": "sets",
            "technical_attempts": "sets",
            "circuit_rounds": "rounds",
            "running_distance": {"meters", "kilometers"},
        }
        for field_name, allowed_value in expected.items():
            amount = getattr(self, field_name)
            allowed = allowed_value if isinstance(allowed_value, set) else {allowed_value}
            if amount.unit not in allowed:
                raise ValueError(f"{field_name} must use one of {sorted(allowed)}")
        return self


class SessionDose(WorkoutDoseContract):
    """Planned dose attached to a composed candidate, never actual exposure."""

    dose_version: NonEmptyText = WORKOUT_DOSE_VERSION
    template_key: NonEmptyText | None = None
    archetype_key: NonEmptyText
    exercise_keys: tuple[NonEmptyText, ...] = ()
    blocks: tuple[SessionBlock, ...]
    running_distance: DoseAmount
    summary: SessionDoseSummary
    source_refs: tuple[NonEmptyText, ...] = ()
    unknowns: tuple[NonEmptyText, ...] = ()

    @model_validator(mode="after")
    def validate_lineage(self) -> "SessionDose":
        block_keys = [block.block_key for block in self.blocks]
        if len(block_keys) != len(set(block_keys)):
            raise ValueError("Session dose block keys must be unique")
        item_keys = [item.exercise_key for block in self.blocks for item in block.items]
        if len(item_keys) != len(set(item_keys)):
            raise ValueError("An exercise may appear only once in a session dose")
        if len(self.exercise_keys) != len(set(self.exercise_keys)):
            raise ValueError("Session dose exercise keys must be unique")
        if not set(item_keys) <= set(self.exercise_keys):
            raise ValueError("Session dose block items must be part of its exercise keys")
        if len(self.source_refs) != len(set(self.source_refs)):
            raise ValueError("Session dose source references must be unique")
        if len(self.unknowns) != len(set(self.unknowns)):
            raise ValueError("Session dose unknowns must be unique")
        if self.summary.running_distance != self.running_distance:
            raise ValueError("Session summary running distance must match session running distance")
        return self


def _unknown(unit: DoseUnit) -> DoseAmount:
    return DoseAmount(unit=unit, status="unknown")


def _zero(unit: DoseUnit) -> DoseAmount:
    return DoseAmount(unit=unit, status="explicit", value=0.0)


def _sum_classified(
    items: tuple[ExercisePrescription, ...],
    classifications: set[DoseClassification],
    *,
    unit: Literal["sets", "rounds"],
) -> DoseAmount:
    if any(item.classification == "unknown" for item in items):
        return _unknown(unit)
    relevant = [item for item in items if item.classification in classifications]
    if not relevant:
        return _zero(unit)
    values: list[float] = []
    for item in relevant:
        amount = item.sets
        if amount is None or amount.status == "unknown" or amount.unit != unit or amount.value is None:
            return _unknown(unit)
        values.append(amount.value)
    return DoseAmount(unit=unit, status="explicit", value=sum(values))


def summarize_session_dose(
    blocks: tuple[SessionBlock, ...],
    *,
    running_distance: DoseAmount,
) -> SessionDoseSummary:
    """Calculate separate planned summaries without merging incompatible units."""

    items = tuple(item for block in blocks for item in block.items)
    conditioning_blocks = tuple(block for block in blocks if block.kind == "conditioning")
    if not conditioning_blocks:
        circuit_rounds = _zero("rounds")
    elif any(block.rounds is None or block.rounds.status == "unknown" for block in conditioning_blocks):
        circuit_rounds = _unknown("rounds")
    else:
        values = [block.rounds.value for block in conditioning_blocks if block.rounds and block.rounds.value is not None]
        circuit_rounds = DoseAmount(unit="rounds", status="explicit", value=sum(values))
    return SessionDoseSummary(
        hard_working_sets=_sum_classified(items, {"hard_working_set"}, unit="sets"),
        accessory_sets=_sum_classified(items, {"accessory_set"}, unit="sets"),
        technical_attempts=_sum_classified(items, {"technical_attempt"}, unit="sets"),
        circuit_rounds=circuit_rounds,
        running_distance=running_distance,
    )


_DEFAULT_BLOCK_KIND: Mapping[str, SessionBlockKind] = {
    "lower_body": "main_strength",
    "upper_body": "main_strength",
    "full_body": "main_strength",
    "hyrox": "station_technique",
    "running_quality": "running",
    "running_endurance": "running",
    "mobility_recovery": "recovery",
}


def _composition_running_distance(composition: WorkoutComposition) -> DoseAmount:
    dose = composition.candidate.running_distance
    if dose.status == "explicit" and dose.value is not None:
        return DoseAmount(unit="kilometers", status="explicit", value=dose.value)
    return _unknown("kilometers")


def build_dose_preview(
    composition: WorkoutComposition,
    *,
    blocks: tuple[SessionBlock, ...] | None = None,
    running_distance: DoseAmount | None = None,
) -> SessionDose:
    """Create a dose-shaped preview without inventing numerical quantities."""

    unknowns: set[str] = set()
    if blocks is None:
        items = tuple(
            ExercisePrescription(
                exercise_key=key,
                role="main" if index == 0 else "accessory",
                classification="unknown",
            )
            for index, key in enumerate(composition.candidate.exercise_keys)
        )
        block_kind = _DEFAULT_BLOCK_KIND[composition.candidate.archetype_key]
        blocks = (SessionBlock(block_key="selected", kind=block_kind, items=items),)
    all_item_keys = tuple(item.exercise_key for block in blocks for item in block.items)
    selected_keys = composition.candidate.exercise_keys
    missing_keys = [key for key in selected_keys if key not in all_item_keys]
    for key in missing_keys:
        if key not in all_item_keys:
            unknowns.add(f"missing dose item: {key}")
    if missing_keys:
        blocks = (
            *blocks,
            SessionBlock(
                block_key="unassigned",
                kind="accessory",
                items=tuple(
                    ExercisePrescription(
                        exercise_key=key,
                        role="accessory",
                        classification="unknown",
                    )
                    for key in missing_keys
                ),
            ),
        )
    for item in (item for block in blocks for item in block.items):
        for field_name in item.unknown_fields():
            unknowns.add(f"{item.exercise_key}:{field_name}")
    planned_running_distance = running_distance or _composition_running_distance(composition)
    if planned_running_distance.status == "unknown":
        unknowns.add("running distance")
    summary = summarize_session_dose(blocks, running_distance=planned_running_distance)
    unknowns.update(composition.unknowns)
    return SessionDose(
        archetype_key=composition.candidate.archetype_key,
        exercise_keys=selected_keys,
        blocks=blocks,
        running_distance=planned_running_distance,
        summary=summary,
        source_refs=(f"dose-builder:{WORKOUT_DOSE_VERSION}", *composition.policy_review.policy_refs),
        unknowns=tuple(sorted(unknowns)),
    )


def _same_amount(first: DoseAmount, second: DoseAmount) -> bool:
    return first.unit == second.unit and first.status == second.status and first.value == second.value


def validate_session_dose(
    dose: SessionDose,
    *,
    composition: WorkoutComposition | None = None,
) -> tuple[ValidationFinding, ...]:
    """Validate dose arithmetic and exact composition lineage."""

    findings: list[ValidationFinding] = []
    if composition is not None:
        expected = set(composition.candidate.exercise_keys)
        actual = set(dose.exercise_keys)
        if expected != actual:
            findings.append(
                ValidationFinding(
                    code="dose_exercise_lineage_mismatch",
                    severity="blocking",
                    message="Dose exercise keys do not match the composed candidate.",
                )
            )
    expected_summary = summarize_session_dose(dose.blocks, running_distance=dose.running_distance)
    for field_name in (
        "hard_working_sets",
        "accessory_sets",
        "technical_attempts",
        "circuit_rounds",
        "running_distance",
    ):
        if not _same_amount(getattr(dose.summary, field_name), getattr(expected_summary, field_name)):
            findings.append(
                ValidationFinding(
                    code="dose_summary_mismatch",
                    severity="blocking",
                    message=f"Session dose summary does not match block arithmetic for {field_name}.",
                )
            )
    for block in dose.blocks:
        for item in block.items:
            if item.classification == "unknown":
                findings.append(
                    ValidationFinding(
                        code="dose_classification_unknown",
                        severity="advisory",
                        message=f"Dose classification remains unknown for {item.exercise_key}.",
                    )
                )
            if item.unknown_fields():
                findings.append(
                    ValidationFinding(
                        code="dose_quantity_unknown",
                        severity="advisory",
                        message=f"Planned quantity remains unknown for {item.exercise_key}.",
                    )
                )
    if dose.running_distance.status == "unknown":
        findings.append(
            ValidationFinding(
                code="dose_running_distance_unknown",
                severity="advisory",
                message="Running distance remains unknown and was not inferred from the composition.",
            )
        )
    return tuple(findings)


__all__ = [
    "DoseAmount",
    "DoseClassification",
    "DoseUnit",
    "EffortTarget",
    "ExercisePrescription",
    "RestMode",
    "RestTarget",
    "SessionBlock",
    "SessionBlockKind",
    "SessionDose",
    "SessionDoseSummary",
    "WorkoutDoseContract",
    "WORKOUT_DOSE_VERSION",
    "build_dose_preview",
    "summarize_session_dose",
    "validate_session_dose",
]
