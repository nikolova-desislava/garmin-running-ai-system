"""Typed foundation for intent-led workout composition.

This module is deliberately a planning architecture boundary, not a workout
generator. A session states the intended stimulus first; an archetype, blueprint,
and exact catalogue exercises can then be selected and checked against broad,
reviewable demand bands. The hybrid outlook consumes the resulting typed
composition, while prompt construction, load progression, and completed-dose
measurement remain separate.

The demand bands are an auditable scaffold.  They are useful for representing
the shape of a session and for testing deterministic validation, but they are
not a calibrated fatigue model or a prescription policy.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Annotated, Any, Literal, Mapping

from pydantic import Field, field_validator, model_validator

from garmin_training.planning_domain import (
    BodyFocus,
    DomainContract,
    NonEmptyText,
    SessionIntent,
    StimulusKey,
)


WORKOUT_ARCHITECTURE_POLICY_ID = "workout-demand-scaffold-v1"

DemandLevel = Literal["unknown", "none", "low", "medium", "high"]
DemandDimension = Literal[
    "lower_body_load",
    "upper_body_load",
    "aerobic_demand",
    "high_intensity_demand",
    "impact_demand",
    "technical_complexity",
    "recovery_demand",
]
ModifierKey = Literal[
    "plyometric",
    "unilateral",
    "heavy_strength",
    "technical",
    "compromised_running",
    "low_leg_fatigue",
]
FindingSeverity = Literal["blocking", "advisory"]

NonNegativeNumber = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
DemandDeltaValue = Annotated[int, Field(strict=True, ge=-2, le=2)]

_DEMAND_DIMENSIONS: tuple[DemandDimension, ...] = (
    "lower_body_load",
    "upper_body_load",
    "aerobic_demand",
    "high_intensity_demand",
    "impact_demand",
    "technical_complexity",
    "recovery_demand",
)
_DEMAND_ORDER = {"unknown": None, "none": 0, "low": 1, "medium": 2, "high": 3}
_DEMAND_FROM_ORDER = {0: "none", 1: "low", 2: "medium", 3: "high"}


class WorkoutArchitectureContract(DomainContract):
    """Strict, immutable contracts safe to serialize in future snapshots."""


class ExplicitDose(WorkoutArchitectureContract):
    """A quantity whose absence is different from an explicit zero.

    This is intentionally small.  It prevents a missing running distance from
    being treated as zero, while still allowing a known zero dose when a
    session contains no running.
    """

    status: Literal["unknown", "explicit"] = "unknown"
    value: NonNegativeNumber | None = None

    @model_validator(mode="after")
    def validate_value_status(self) -> "ExplicitDose":
        if self.status == "explicit" and self.value is None:
            raise ValueError("An explicit dose requires a value")
        if self.status == "unknown" and self.value is not None:
            raise ValueError("An unknown dose must not carry a value")
        return self


class DemandVector(WorkoutArchitectureContract):
    """Broad demand bands; ``unknown`` is not an implicit low or zero."""

    lower_body_load: DemandLevel = "unknown"
    upper_body_load: DemandLevel = "unknown"
    aerobic_demand: DemandLevel = "unknown"
    high_intensity_demand: DemandLevel = "unknown"
    impact_demand: DemandLevel = "unknown"
    technical_complexity: DemandLevel = "unknown"
    recovery_demand: DemandLevel = "unknown"

    def unknown_dimensions(self) -> tuple[DemandDimension, ...]:
        return tuple(
            dimension
            for dimension in _DEMAND_DIMENSIONS
            if getattr(self, dimension) == "unknown"
        )


class DemandAdjustment(WorkoutArchitectureContract):
    """Small ordinal changes applied by a purposeful session modifier."""

    lower_body_load: DemandDeltaValue = 0
    upper_body_load: DemandDeltaValue = 0
    aerobic_demand: DemandDeltaValue = 0
    high_intensity_demand: DemandDeltaValue = 0
    impact_demand: DemandDeltaValue = 0
    technical_complexity: DemandDeltaValue = 0
    recovery_demand: DemandDeltaValue = 0


class ExerciseDefinition(WorkoutArchitectureContract):
    """Typed view of one exact exercise catalogue entry.

    The source reference points back to the existing YAML catalogue.  No
    fuzzy exercise names are accepted by the candidate contract.
    """

    exercise_key: NonEmptyText
    label: NonEmptyText
    body_focus: BodyFocus
    movement_patterns: tuple[NonEmptyText, ...]
    exercise_roles: tuple[NonEmptyText, ...] = ()
    muscle_tags: tuple[NonEmptyText, ...] = ()
    primary_muscles: tuple[NonEmptyText, ...] = ()
    supporting_muscles: tuple[NonEmptyText, ...] = ()
    muscle_notes: str | None = None
    muscle_source_refs: tuple[NonEmptyText, ...] = ()
    movement_family: str | None = None
    goal_tags: tuple[NonEmptyText, ...] = ()
    best_used_in: tuple[NonEmptyText, ...] = ()
    avoid_when: tuple[NonEmptyText, ...] = ()
    combine_with: tuple[NonEmptyText, ...] = ()
    equipment: tuple[NonEmptyText, ...] = ()
    demand_floor: DemandVector = DemandVector()
    source_ref: NonEmptyText

    @field_validator("exercise_key", "label", "source_ref", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_patterns(self) -> "ExerciseDefinition":
        if not self.movement_patterns:
            raise ValueError("An exercise needs at least one movement pattern")
        if len(self.movement_patterns) != len(set(self.movement_patterns)):
            raise ValueError("Exercise movement patterns must be unique")
        return self


class ExerciseSlot(WorkoutArchitectureContract):
    """A composition role that can be filled by exact movement patterns."""

    slot_key: NonEmptyText
    allowed_patterns: tuple[NonEmptyText, ...] = ()
    allowed_roles: tuple[NonEmptyText, ...] = ()
    required: bool = False
    max_exercises: Annotated[int, Field(strict=True, ge=1)] = 1
    rotation_stable_count: Annotated[int, Field(strict=True, ge=0)] = 0

    @field_validator("slot_key", mode="before")
    @classmethod
    def trim_slot_key(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_rotation(self) -> "ExerciseSlot":
        if self.rotation_stable_count > self.max_exercises:
            raise ValueError("A slot cannot stabilize more exercises than its cap")
        return self


class WorkoutArchetypeDefinition(WorkoutArchitectureContract):
    """A session family chosen after intent, before exact exercise selection."""

    archetype_key: NonEmptyText
    label: NonEmptyText
    body_focus: BodyFocus
    allowed_stimuli: tuple[StimulusKey, ...]
    slots: tuple[ExerciseSlot, ...] = ()
    base_demand: DemandVector = DemandVector()
    policy_id: NonEmptyText = WORKOUT_ARCHITECTURE_POLICY_ID
    evidence_refs: tuple[NonEmptyText, ...] = ()

    @field_validator("archetype_key", "label", "policy_id", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_identity(self) -> "WorkoutArchetypeDefinition":
        slot_keys = [slot.slot_key for slot in self.slots]
        if len(slot_keys) != len(set(slot_keys)):
            raise ValueError("Archetype slots must be unique")
        if len(self.allowed_stimuli) != len(set(self.allowed_stimuli)):
            raise ValueError("Archetype stimuli must be unique")
        return self


class WorkoutBlueprintDefinition(WorkoutArchitectureContract):
    """A session-specific anchor structure filled from the exercise catalogue.

    Archetypes describe broad demand and body focus.  Blueprints describe the
    useful shape of one concrete strength or HYROX session without prescribing
    one fixed exercise list.
    """

    blueprint_key: NonEmptyText
    label: NonEmptyText
    archetype_keys: tuple[NonEmptyText, ...]
    slots: tuple[ExerciseSlot, ...]
    evidence_refs: tuple[NonEmptyText, ...] = ()

    @field_validator("blueprint_key", "label", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_blueprint(self) -> "WorkoutBlueprintDefinition":
        if not self.archetype_keys:
            raise ValueError("A workout blueprint needs at least one archetype")
        slot_keys = [slot.slot_key for slot in self.slots]
        if len(slot_keys) != len(set(slot_keys)):
            raise ValueError("Workout blueprint slots must be unique")
        return self


class WorkoutModifierDefinition(WorkoutArchitectureContract):
    """A purposeful modifier with explicit applicability and demand effects."""

    modifier_key: ModifierKey
    label: NonEmptyText
    permitted_archetypes: tuple[NonEmptyText, ...] = ()
    conflicts_with: tuple[ModifierKey, ...] = ()
    demand_adjustment: DemandAdjustment = DemandAdjustment()
    source_refs: tuple[NonEmptyText, ...] = ()

    @field_validator("label", mode="before")
    @classmethod
    def trim_label(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_conflicts(self) -> "WorkoutModifierDefinition":
        if self.modifier_key in self.conflicts_with:
            raise ValueError("A modifier cannot conflict with itself")
        if len(self.conflicts_with) != len(set(self.conflicts_with)):
            raise ValueError("Modifier conflicts must be unique")
        return self


class WorkoutCandidate(WorkoutArchitectureContract):
    """A composition candidate before concrete dose/set prescription."""

    intent: SessionIntent
    archetype_key: NonEmptyText
    blueprint_key: NonEmptyText | None = None
    rotation_index: Annotated[int, Field(strict=True, ge=0)] = 0
    rotation_slots: tuple[NonEmptyText, ...] = ()
    modifier_keys: tuple[ModifierKey, ...] = ()
    exercise_keys: tuple[NonEmptyText, ...] = ()
    running_distance: ExplicitDose = ExplicitDose()
    source_refs: tuple[NonEmptyText, ...] = ()

    @field_validator("archetype_key", mode="before")
    @classmethod
    def trim_archetype_key(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_unique_keys(self) -> "WorkoutCandidate":
        for field_name in ("modifier_keys", "exercise_keys", "source_refs", "rotation_slots"):
            values = getattr(self, field_name)
            if len(values) != len(set(values)):
                raise ValueError(f"{field_name} must not contain duplicates")
        return self


class SessionDemandProfile(WorkoutArchitectureContract):
    """Calculated broad demand plus provenance and explicit unknowns."""

    archetype_key: NonEmptyText
    demand: DemandVector
    running_distance: ExplicitDose
    modifier_keys: tuple[ModifierKey, ...] = ()
    exercise_keys: tuple[NonEmptyText, ...] = ()
    basis_refs: tuple[NonEmptyText, ...] = ()
    unknowns: tuple[NonEmptyText, ...] = ()

    @model_validator(mode="after")
    def validate_references(self) -> "SessionDemandProfile":
        for field_name in ("basis_refs", "unknowns"):
            values = getattr(self, field_name)
            if len(values) != len(set(values)):
                raise ValueError(f"{field_name} must not contain duplicates")
        return self


class ValidationFinding(WorkoutArchitectureContract):
    """A deterministic review result; it is not a model-generated judgment."""

    code: NonEmptyText
    severity: FindingSeverity
    message: NonEmptyText
    source_refs: tuple[NonEmptyText, ...] = ()


def _max_level(first: DemandLevel, second: DemandLevel) -> DemandLevel:
    """Combine broad bands without turning unknown into zero."""

    first_order = _DEMAND_ORDER[first]
    second_order = _DEMAND_ORDER[second]
    if first_order is None:
        return second
    if second_order is None:
        return first
    return _DEMAND_FROM_ORDER[max(first_order, second_order)]  # type: ignore[return-value]


def _combine_vectors(vectors: tuple[DemandVector, ...]) -> DemandVector:
    if not vectors:
        return DemandVector()
    return DemandVector(
        **{
            dimension: _combine_dimension(vectors, dimension)
            for dimension in _DEMAND_DIMENSIONS
        }
    )


def _combine_dimension(
    vectors: tuple[DemandVector, ...], dimension: DemandDimension
) -> DemandLevel:
    value: DemandLevel = "unknown"
    for vector in vectors:
        value = _max_level(value, getattr(vector, dimension))
    return value


def _apply_adjustment(vector: DemandVector, adjustment: DemandAdjustment) -> DemandVector:
    values: dict[str, DemandLevel] = {}
    for dimension in _DEMAND_DIMENSIONS:
        current = getattr(vector, dimension)
        delta = getattr(adjustment, dimension)
        order = _DEMAND_ORDER[current]
        if order is None:
            values[dimension] = "unknown"
            continue
        values[dimension] = _DEMAND_FROM_ORDER[max(0, min(3, order + delta))]  # type: ignore[assignment]
    return DemandVector(**values)


def build_exercise_catalog(raw_catalog: Mapping[str, Any]) -> Mapping[str, ExerciseDefinition]:
    """Translate the existing YAML exercise catalogue into typed definitions.

    This adapter uses only exact catalogue IDs and patterns.  Its broad demand
    mapping is intentionally conservative scaffolding until a reviewed policy
    pack replaces it.
    """

    pattern_muscles: Mapping[str, tuple[str, ...]] = {
        "bilateral_squat": ("quadriceps", "glute_max"),
        "knee_dominant": ("quadriceps", "glute_max"),
        "hinge": ("hamstrings", "glute_max", "back"),
        "hip_extension": ("glute_max", "hamstrings"),
        "unilateral_lower": ("quadriceps", "glute_max", "glute_medius"),
        "glute_isolation": ("glute_medius", "glute_max"),
        "upper_push": ("chest", "triceps"),
        "upper_pull": ("back", "biceps"),
        "shoulder": ("shoulders",),
        "carry": ("grip", "trunk"),
        "trunk_control": ("trunk",),
        "hyrox_lower_station": ("quadriceps", "glute_max", "trunk"),
        "hyrox_erg": ("back", "shoulders", "trunk"),
        "plyometric": ("calves", "quadriceps", "glute_max"),
        "lower_limb_prehab": ("calves", "ankle", "hip", "knee"),
    }
    definitions: dict[str, ExerciseDefinition] = {}
    for raw in raw_catalog.get("exercises", []):
        key = str(raw["id"])
        patterns = tuple(str(pattern) for pattern in raw.get("patterns", ()))
        roles = tuple(str(role) for role in raw.get("roles", ()))
        if not roles:
            if "hyrox_lower_station" in patterns or "hyrox_erg" in patterns:
                roles = ("station",)
            elif "plyometric" in patterns:
                roles = ("plyometric", "accessory")
            elif "lower_limb_prehab" in patterns:
                roles = ("prehab",)
            elif "trunk_control" in patterns:
                roles = ("core", "accessory")
            else:
                roles = ("anchor", "accessory")
        fatigue = str(raw.get("fatigue_cost", "low"))
        fatigue_level: DemandLevel = {
            "low": "low",
            "low_to_medium": "low",
            "medium": "medium",
            "medium_to_high": "high",
            "high": "high",
        }.get(fatigue, "unknown")  # type: ignore[assignment]
        lower_patterns = {
            "bilateral_squat", "hinge", "hip_extension", "unilateral_lower",
            "knee_dominant", "glute_isolation", "hyrox_lower_station", "plyometric", "lower_limb_prehab",
        }
        upper_patterns = {"upper_push", "upper_pull", "shoulder", "hyrox_erg"}
        has_lower = bool(set(patterns) & lower_patterns)
        has_upper = bool(set(patterns) & upper_patterns)
        has_full_body = bool(set(patterns) & {"carry", "trunk_control", "hyrox_lower_station", "hyrox_erg"})
        if has_full_body or (has_lower and has_upper):
            body_focus: BodyFocus = "full_body"
        elif has_lower:
            body_focus = "lower_body"
        elif has_upper:
            body_focus = "upper_body"
        else:
            body_focus = "unspecified"
        demand = DemandVector(
            lower_body_load=fatigue_level if has_lower else "low",
            upper_body_load=fatigue_level if has_upper else "low",
            aerobic_demand="medium" if "hyrox_erg" in patterns else "low",
            high_intensity_demand="high" if "hyrox_lower_station" in patterns or "plyometric" in patterns else "low",
            impact_demand="medium" if "plyometric" in patterns or "hyrox_lower_station" in patterns else "low",
            technical_complexity="medium" if "plyometric" in patterns or "hyrox" in " ".join(patterns) else "low",
            recovery_demand=fatigue_level,
        )
        definitions[key] = ExerciseDefinition(
            exercise_key=key,
            label=str(raw["name"]),
            body_focus=body_focus,
            movement_patterns=patterns,
            exercise_roles=roles,
            muscle_tags=tuple(
                dict.fromkeys(str(tag) for tag in (
                    *raw.get("muscles", ()), *raw.get("supporting_muscles", ())
                ))
            ) or tuple(dict.fromkeys(
                tag for pattern in patterns for tag in pattern_muscles.get(pattern, ())
            )),
            primary_muscles=tuple(raw.get("muscles", ())),
            supporting_muscles=tuple(raw.get("supporting_muscles", ())),
            muscle_notes=raw.get("muscle_notes"),
            muscle_source_refs=tuple(raw.get("muscle_sources", ())),
            movement_family=raw.get("movement_family"),
            goal_tags=tuple(str(tag) for tag in raw.get("goals", ())),
            best_used_in=tuple(str(tag) for tag in raw.get("best_used_in", ())),
            avoid_when=tuple(str(tag) for tag in raw.get("avoid_when", ())),
            combine_with=tuple(str(tag) for tag in raw.get("combine_with", ())),
            equipment=tuple(str(item) for item in raw.get("equipment", ())),
            demand_floor=demand,
            source_ref=f"exercise_catalog:{key}:v{raw_catalog.get('version', 'unknown')}",
        )
    return MappingProxyType(definitions)


def default_exercise_catalog() -> Mapping[str, ExerciseDefinition]:
    """Load the repository's current exact exercise catalogue on demand."""

    from garmin_training.workout_library import load_exercise_catalog

    return build_exercise_catalog(load_exercise_catalog())


def calculate_session_demand(
    candidate: WorkoutCandidate,
    *,
    archetypes: Mapping[str, WorkoutArchetypeDefinition] | None = None,
    modifiers: Mapping[ModifierKey, WorkoutModifierDefinition] | None = None,
    exercises: Mapping[str, ExerciseDefinition] | None = None,
) -> SessionDemandProfile:
    """Calculate a transparent demand profile without inferring dose.

    Archetype and exercise demands are combined by dimension-wise maximum, then
    explicit modifiers adjust the ordinal band.  Running distance is copied
    only from ``candidate.running_distance``; completion status, exercise
    quantities, or names never create a distance.
    """

    archetype_registry = WORKOUT_ARCHETYPES if archetypes is None else archetypes
    modifier_registry = WORKOUT_MODIFIERS if modifiers is None else modifiers
    exercise_registry = default_exercise_catalog() if exercises is None else exercises
    try:
        archetype = archetype_registry[candidate.archetype_key]
    except KeyError as error:
        raise ValueError(f"Unknown workout archetype: {candidate.archetype_key}") from error

    selected_exercises: list[ExerciseDefinition] = []
    for key in candidate.exercise_keys:
        try:
            selected_exercises.append(exercise_registry[key])
        except KeyError as error:
            raise ValueError(f"Unknown exercise catalogue key: {key}") from error

    basis_refs = set(candidate.source_refs) | set(archetype.evidence_refs) | {f"archetype:{archetype.archetype_key}"}
    vectors = [archetype.base_demand]
    unknowns: set[str] = set()
    unknowns.update(
        f"archetype:{archetype.archetype_key}:{dimension}"
        for dimension in archetype.base_demand.unknown_dimensions()
    )
    for exercise in selected_exercises:
        vectors.append(exercise.demand_floor)
        basis_refs.add(exercise.source_ref)
        unknowns.update(f"exercise:{exercise.exercise_key}:{dimension}" for dimension in exercise.demand_floor.unknown_dimensions())

    demand = _combine_vectors(tuple(vectors))
    for modifier_key in candidate.modifier_keys:
        try:
            modifier = modifier_registry[modifier_key]
        except KeyError as error:
            raise ValueError(f"Unknown workout modifier: {modifier_key}") from error
        demand = _apply_adjustment(demand, modifier.demand_adjustment)
        basis_refs.update(modifier.source_refs)
        basis_refs.add(f"modifier:{modifier.modifier_key}")

    unknowns.update(f"demand:{dimension}" for dimension in demand.unknown_dimensions())
    if candidate.running_distance.status == "unknown":
        unknowns.add("running_distance")
    return SessionDemandProfile(
        archetype_key=archetype.archetype_key,
        demand=demand,
        running_distance=candidate.running_distance,
        modifier_keys=candidate.modifier_keys,
        exercise_keys=candidate.exercise_keys,
        basis_refs=tuple(sorted(basis_refs)),
        unknowns=tuple(sorted(unknowns)),
    )


def validate_workout_candidate(
    candidate: WorkoutCandidate,
    *,
    archetypes: Mapping[str, WorkoutArchetypeDefinition] | None = None,
    blueprints: Mapping[str, WorkoutBlueprintDefinition] | None = None,
    modifiers: Mapping[ModifierKey, WorkoutModifierDefinition] | None = None,
    exercises: Mapping[str, ExerciseDefinition] | None = None,
) -> tuple[ValidationFinding, ...]:
    """Run local, deterministic compatibility checks for a candidate."""

    archetype_registry = WORKOUT_ARCHETYPES if archetypes is None else archetypes
    blueprint_registry = WORKOUT_BLUEPRINTS if blueprints is None else blueprints
    modifier_registry = WORKOUT_MODIFIERS if modifiers is None else modifiers
    exercise_registry = default_exercise_catalog() if exercises is None else exercises
    findings: list[ValidationFinding] = []

    archetype = archetype_registry.get(candidate.archetype_key)
    if archetype is None:
        return (
            ValidationFinding(
                code="unknown_archetype",
                severity="blocking",
                message=f"No registered archetype matches {candidate.archetype_key!r}.",
            ),
        )

    if candidate.intent.primary_stimulus is None:
        findings.append(
            ValidationFinding(
                code="primary_stimulus_unspecified",
                severity="advisory",
                message="The architecture candidate has no structured primary stimulus yet.",
            )
        )
    elif candidate.intent.primary_stimulus not in archetype.allowed_stimuli:
        findings.append(
            ValidationFinding(
                code="stimulus_archetype_mismatch",
                severity="blocking",
                message=(
                    f"Primary stimulus {candidate.intent.primary_stimulus!r} is not supported "
                    f"by archetype {archetype.archetype_key!r}."
                ),
                source_refs=(f"archetype:{archetype.archetype_key}",),
            )
        )

    if (
        candidate.intent.body_focus != "unspecified"
        and archetype.body_focus != "unspecified"
        and candidate.intent.body_focus != archetype.body_focus
    ):
        findings.append(
            ValidationFinding(
                code="body_focus_archetype_mismatch",
                severity="blocking",
                message=(
                    f"Intent body focus {candidate.intent.body_focus!r} does not match "
                    f"archetype focus {archetype.body_focus!r}."
                ),
                source_refs=(f"archetype:{archetype.archetype_key}",),
            )
        )

    selected = []
    for key in candidate.exercise_keys:
        exercise = exercise_registry.get(key)
        if exercise is None:
            findings.append(
                ValidationFinding(
                    code="unknown_exercise",
                    severity="blocking",
                    message=f"Exercise {key!r} is not an exact catalogue reference.",
                )
            )
        else:
            selected.append(exercise)

    for modifier_key in candidate.modifier_keys:
        modifier = modifier_registry.get(modifier_key)
        if modifier is None:
            findings.append(
                ValidationFinding(
                    code="unknown_modifier",
                    severity="blocking",
                    message=f"Modifier {modifier_key!r} is not registered.",
                )
            )
            continue
        if modifier.permitted_archetypes and candidate.archetype_key not in modifier.permitted_archetypes:
            findings.append(
                ValidationFinding(
                    code="modifier_archetype_mismatch",
                    severity="blocking",
                    message=(
                        f"Modifier {modifier_key!r} is not permitted for "
                        f"archetype {candidate.archetype_key!r}."
                    ),
                    source_refs=(f"modifier:{modifier_key}",),
                )
            )
        for other_key in candidate.modifier_keys:
            if other_key != modifier_key and other_key in modifier.conflicts_with:
                if str(modifier_key) < str(other_key):
                    findings.append(
                        ValidationFinding(
                            code="conflicting_modifiers",
                            severity="blocking",
                            message=f"Modifiers {modifier_key!r} and {other_key!r} conflict.",
                            source_refs=(f"modifier:{modifier_key}", f"modifier:{other_key}"),
                        )
                    )

    slots = archetype.slots
    if candidate.blueprint_key is not None:
        blueprint = blueprint_registry.get(candidate.blueprint_key)
        if blueprint is None:
            findings.append(
                ValidationFinding(
                    code="unknown_blueprint",
                    severity="blocking",
                    message=f"Blueprint {candidate.blueprint_key!r} is not registered.",
                )
            )
        elif candidate.archetype_key not in blueprint.archetype_keys:
            findings.append(
                ValidationFinding(
                    code="blueprint_archetype_mismatch",
                    severity="blocking",
                    message=(
                        f"Blueprint {candidate.blueprint_key!r} does not support "
                        f"archetype {candidate.archetype_key!r}."
                    ),
                    source_refs=blueprint.evidence_refs,
                )
            )
        else:
            slots = blueprint.slots

    for slot in slots:
        matches = sum(
            1
            for exercise in selected
            if set(exercise.movement_patterns) & set(slot.allowed_patterns)
            and (
                not slot.allowed_roles
                or set(exercise.exercise_roles) & set(slot.allowed_roles)
            )
        )
        if slot.required and matches == 0:
            findings.append(
                ValidationFinding(
                    code="required_slot_unfilled",
                    severity="blocking",
                    message=f"Required slot {slot.slot_key!r} has no matching exercise.",
                    source_refs=(
                        f"blueprint:{candidate.blueprint_key}"
                        if candidate.blueprint_key else f"archetype:{archetype.archetype_key}",
                    ),
                )
            )
        if matches > slot.max_exercises:
            findings.append(
                ValidationFinding(
                    code="slot_overfilled",
                    severity="advisory",
                    message=f"Slot {slot.slot_key!r} has {matches} matching exercises; review the cap of {slot.max_exercises}.",
                    source_refs=(
                        f"blueprint:{candidate.blueprint_key}"
                        if candidate.blueprint_key else f"archetype:{archetype.archetype_key}",
                    ),
                )
            )

    try:
        demand = calculate_session_demand(
            candidate,
            archetypes=archetype_registry,
            modifiers=modifier_registry,
            exercises=exercise_registry,
        )
    except ValueError:
        demand = None
    if demand is not None:
        if demand.running_distance.status == "unknown":
            findings.append(
                ValidationFinding(
                    code="running_exposure_unknown",
                    severity="advisory",
                    message="Running distance is unknown and was not inferred from status or exercise quantities.",
                )
            )
        for unknown in demand.unknowns:
            if unknown == "running_distance":
                continue
            findings.append(
                ValidationFinding(
                    code="demand_unknown",
                    severity="advisory",
                    message=f"Demand input remains unknown: {unknown}.",
                )
            )
    return tuple(findings)


def _slot(
    key: str,
    *patterns: str,
    required: bool = False,
    max_exercises: int = 1,
    roles: tuple[str, ...] = (),
    rotation_stable_count: int = 0,
) -> ExerciseSlot:
    return ExerciseSlot(
        slot_key=key,
        allowed_patterns=patterns,
        allowed_roles=roles,
        required=required,
        max_exercises=max_exercises,
        rotation_stable_count=rotation_stable_count,
    )


def _demand(**values: DemandLevel) -> DemandVector:
    return DemandVector(**values)


WORKOUT_ARCHETYPES: Mapping[str, WorkoutArchetypeDefinition] = MappingProxyType(
    {
        "lower_body": WorkoutArchetypeDefinition(
            archetype_key="lower_body",
            label="Lower body",
            body_focus="lower_body",
            allowed_stimuli=("strength", "hypertrophy", "power", "strength_endurance"),
            slots=(
                _slot("main_lower", "bilateral_squat", "hinge", "unilateral_lower", required=True),
                _slot("secondary_lower", "hinge", "hip_extension", "unilateral_lower", "glute_isolation", max_exercises=2),
                _slot("prehab", "lower_limb_prehab", "glute_isolation", max_exercises=2),
            ),
            base_demand=_demand(
                lower_body_load="medium", upper_body_load="low", aerobic_demand="low",
                high_intensity_demand="low", impact_demand="low", technical_complexity="low",
                recovery_demand="medium",
            ),
            evidence_refs=("docs/workout_planning_architecture.md#demand-scaffold",),
        ),
        "upper_body": WorkoutArchetypeDefinition(
            archetype_key="upper_body",
            label="Upper body",
            body_focus="upper_body",
            allowed_stimuli=("strength", "hypertrophy", "strength_endurance", "technique"),
            slots=(_slot("upper_push_pull", "upper_push", "upper_pull", required=True, max_exercises=2), _slot("trunk", "trunk_control", "carry", max_exercises=3)),
            base_demand=_demand(
                lower_body_load="low", upper_body_load="medium", aerobic_demand="low",
                high_intensity_demand="low", impact_demand="none", technical_complexity="low",
                recovery_demand="low",
            ),
            evidence_refs=("docs/workout_planning_architecture.md#demand-scaffold",),
        ),
        "full_body": WorkoutArchetypeDefinition(
            archetype_key="full_body",
            label="Full body",
            body_focus="full_body",
            allowed_stimuli=("strength", "hypertrophy", "power", "strength_endurance", "technique"),
            slots=(
                _slot("lower", "bilateral_squat", "hinge", "unilateral_lower", required=True),
                _slot("upper", "upper_push", "upper_pull", required=True, max_exercises=2),
                _slot("trunk_or_carry", "trunk_control", "carry", max_exercises=2),
            ),
            base_demand=_demand(
                lower_body_load="medium", upper_body_load="medium", aerobic_demand="low",
                high_intensity_demand="medium", impact_demand="low", technical_complexity="low",
                recovery_demand="medium",
            ),
            evidence_refs=("docs/workout_planning_architecture.md#demand-scaffold",),
        ),
        "hyrox": WorkoutArchetypeDefinition(
            archetype_key="hyrox",
            label="HYROX",
            body_focus="full_body",
            allowed_stimuli=("hyrox_conditioning", "strength_endurance", "strength", "power", "technique"),
            slots=(
                _slot("station", "hyrox_lower_station", "hyrox_erg", required=True, max_exercises=2),
                _slot(
                    "strength_or_carry",
                    "bilateral_squat", "hinge", "unilateral_lower", "upper_push",
                    "upper_pull", "trunk_control", "carry", max_exercises=3,
                ),
            ),
            base_demand=_demand(
                lower_body_load="high", upper_body_load="medium", aerobic_demand="high",
                high_intensity_demand="high", impact_demand="medium", technical_complexity="medium",
                recovery_demand="high",
            ),
            evidence_refs=("docs/workout_planning_architecture.md#demand-scaffold",),
        ),
        "running_quality": WorkoutArchetypeDefinition(
            archetype_key="running_quality",
            label="Running quality",
            body_focus="unspecified",
            allowed_stimuli=("threshold", "speed", "aerobic_endurance"),
            base_demand=_demand(
                lower_body_load="medium", upper_body_load="none", aerobic_demand="high",
                high_intensity_demand="high", impact_demand="medium", technical_complexity="low",
                recovery_demand="high",
            ),
            evidence_refs=("docs/training_outlook_plan.md#running-capability-intensity-and-exposure",),
        ),
        "running_endurance": WorkoutArchetypeDefinition(
            archetype_key="running_endurance",
            label="Running endurance",
            body_focus="unspecified",
            allowed_stimuli=("aerobic_endurance", "recovery"),
            base_demand=_demand(
                lower_body_load="low", upper_body_load="none", aerobic_demand="medium",
                high_intensity_demand="low", impact_demand="low", technical_complexity="low",
                recovery_demand="medium",
            ),
            evidence_refs=("docs/training_outlook_plan.md#running-capability-intensity-and-exposure",),
        ),
        "mobility_recovery": WorkoutArchetypeDefinition(
            archetype_key="mobility_recovery",
            label="Mobility / recovery",
            body_focus="unspecified",
            allowed_stimuli=("mobility", "recovery", "technique"),
            base_demand=_demand(
                lower_body_load="low", upper_body_load="low", aerobic_demand="none",
                high_intensity_demand="none", impact_demand="none", technical_complexity="low",
                recovery_demand="low",
            ),
            evidence_refs=("docs/workout_planning_architecture.md#demand-scaffold",),
        ),
    }
)


def _blueprint(
    key: str,
    label: str,
    archetypes: tuple[str, ...],
    slots: tuple[ExerciseSlot, ...],
    *evidence_refs: str,
) -> WorkoutBlueprintDefinition:
    return WorkoutBlueprintDefinition(
        blueprint_key=key,
        label=label,
        archetype_keys=archetypes,
        slots=slots,
        evidence_refs=evidence_refs,
    )


_BLUEPRINT_EVIDENCE = (
    "knowledge/workout_library/exercise_catalog.yaml",
    "knowledge/workout_library/exercise_composition_rules.yaml",
    "docs/workout_composition_audit.md#c2--hyrox-gym-workouts-that-make-sense",
)


WORKOUT_BLUEPRINTS: Mapping[str, WorkoutBlueprintDefinition] = MappingProxyType(
    {
        "lower_strength": _blueprint(
            "lower_strength",
            "Lower-body strength",
            ("lower_body",),
            (
                _slot("lower_hinge", "hinge", required=True, roles=("anchor",)),
                _slot("lower_knee_dominant", "knee_dominant", required=True, roles=("anchor", "accessory")),
                _slot("lower_hip_extension", "hip_extension", required=True, roles=("anchor", "accessory")),
                _slot(
                    "lower_support",
                    "plyometric", "glute_isolation", "lower_limb_prehab", "trunk_control",
                    max_exercises=2,
                    roles=("plyometric", "accessory", "prehab", "core"),
                ),
            ),
            *_BLUEPRINT_EVIDENCE,
        ),
        "upper_strength": _blueprint(
            "upper_strength",
            "Upper-body strength",
            ("upper_body",),
            (
                _slot("upper_pull", "upper_pull", required=True, roles=("anchor", "accessory")),
                _slot("upper_push", "upper_push", required=True, roles=("anchor", "accessory")),
                _slot("upper_shoulder", "shoulder", required=True, roles=("anchor", "accessory")),
                _slot("upper_core", "trunk_control", required=True, roles=("core", "accessory")),
                _slot(
                    "upper_support",
                    "upper_push", "upper_pull", "carry", "trunk_control", "lower_limb_prehab",
                    max_exercises=2,
                    roles=("accessory", "core", "prehab"),
                ),
            ),
            *_BLUEPRINT_EVIDENCE,
        ),
        "full_body_strength": _blueprint(
            "full_body_strength",
            "Full-body strength",
            ("full_body", "hyrox"),
            (
                _slot("full_hinge", "hinge", required=True, roles=("anchor",)),
                _slot("full_knee_dominant", "knee_dominant", required=True, roles=("anchor", "accessory")),
                _slot("full_push", "upper_push", required=True, roles=("anchor", "accessory")),
                _slot("full_pull", "upper_pull", required=True, roles=("anchor", "accessory")),
                _slot("full_core", "trunk_control", required=True, roles=("core", "accessory")),
                _slot(
                    "full_support",
                    "hip_extension", "shoulder", "carry", "glute_isolation", "lower_limb_prehab",
                    max_exercises=2,
                    roles=("accessory", "core", "prehab"),
                ),
            ),
            *_BLUEPRINT_EVIDENCE,
        ),
        "hyrox_strength_station": _blueprint(
            "hyrox_strength_station",
            "HYROX strength with station support",
            ("hyrox", "full_body"),
            (
                _slot(
                    "hyrox_station",
                    "hyrox_lower_station", "hyrox_erg",
                    required=True,
                    max_exercises=2,
                    roles=("station",),
                    rotation_stable_count=1,
                ),
                _slot(
                    "hyrox_strength_anchor",
                    "hinge", "knee_dominant", "hip_extension",
                    max_exercises=1,
                    roles=("anchor", "accessory"),
                ),
                _slot(
                    "hyrox_upper_support",
                    "upper_push", "upper_pull",
                    max_exercises=1,
                    roles=("anchor", "accessory"),
                ),
                _slot(
                    "hyrox_trunk_support",
                    "trunk_control", "carry",
                    max_exercises=1,
                    roles=("core", "accessory"),
                ),
            ),
            *_BLUEPRINT_EVIDENCE,
        ),
        "hyrox_station_technique": _blueprint(
            "hyrox_station_technique",
            "HYROX station technique",
            ("hyrox",),
            (
                _slot(
                    "hyrox_technique_station",
                    "hyrox_lower_station", "hyrox_erg",
                    required=True,
                    max_exercises=3,
                    roles=("station",),
                    rotation_stable_count=1,
                ),
                _slot(
                    "hyrox_technique_support",
                    "carry", "trunk_control", "lower_limb_prehab",
                    max_exercises=1,
                    roles=("accessory", "core", "prehab"),
                ),
            ),
            *_BLUEPRINT_EVIDENCE,
        ),
        "hyrox_conditioning": _blueprint(
            "hyrox_conditioning",
            "HYROX conditioning",
            ("hyrox",),
            (
                _slot(
                    "hyrox_conditioning_station",
                    "hyrox_lower_station", "hyrox_erg",
                    required=True,
                    max_exercises=3,
                    roles=("station",),
                    rotation_stable_count=1,
                ),
                _slot(
                    "hyrox_conditioning_support",
                    "hinge", "knee_dominant", "upper_push", "upper_pull", "trunk_control",
                    max_exercises=2,
                    roles=("anchor", "accessory", "core"),
                ),
            ),
            *_BLUEPRINT_EVIDENCE,
        ),
    }
)


WORKOUT_MODIFIERS: Mapping[ModifierKey, WorkoutModifierDefinition] = MappingProxyType(
    {
        "plyometric": WorkoutModifierDefinition(
            modifier_key="plyometric", label="Plyometric", permitted_archetypes=("lower_body", "full_body", "hyrox"),
            conflicts_with=("heavy_strength",),
            demand_adjustment=DemandAdjustment(impact_demand=1, high_intensity_demand=1, recovery_demand=1),
            source_refs=("exercise_catalog:movement_pattern:plyometric",),
        ),
        "unilateral": WorkoutModifierDefinition(
            modifier_key="unilateral", label="Unilateral", permitted_archetypes=("lower_body", "full_body", "hyrox"),
            demand_adjustment=DemandAdjustment(lower_body_load=1, technical_complexity=1),
            source_refs=("exercise_catalog:movement_pattern:unilateral_lower",),
        ),
        "heavy_strength": WorkoutModifierDefinition(
            modifier_key="heavy_strength", label="Heavy strength", permitted_archetypes=("lower_body", "upper_body", "full_body", "hyrox"),
            conflicts_with=("plyometric",),
            demand_adjustment=DemandAdjustment(lower_body_load=1, upper_body_load=1, recovery_demand=1),
            source_refs=("docs/workout_planning_architecture.md#demand-scaffold",),
        ),
        "technical": WorkoutModifierDefinition(
            modifier_key="technical", label="Technical emphasis", permitted_archetypes=("hyrox", "mobility_recovery", "full_body"),
            demand_adjustment=DemandAdjustment(technical_complexity=1),
            source_refs=("docs/workout_planning_architecture.md#demand-scaffold",),
        ),
        "compromised_running": WorkoutModifierDefinition(
            modifier_key="compromised_running", label="Compromised running", permitted_archetypes=("hyrox",),
            demand_adjustment=DemandAdjustment(aerobic_demand=1, high_intensity_demand=1, recovery_demand=1),
            source_refs=("docs/training_outlook_plan.md#strength-hyrox-and-dance",),
        ),
        "low_leg_fatigue": WorkoutModifierDefinition(
            modifier_key="low_leg_fatigue", label="Low-leg-fatigue variant", permitted_archetypes=("upper_body", "mobility_recovery"),
            demand_adjustment=DemandAdjustment(lower_body_load=-1, recovery_demand=-1),
            source_refs=("docs/workout_planning_architecture.md#demand-scaffold",),
        ),
    }
)


__all__ = [
    "DemandAdjustment",
    "DemandDimension",
    "DemandLevel",
    "DemandVector",
    "ExplicitDose",
    "ExerciseDefinition",
    "ExerciseSlot",
    "FindingSeverity",
    "ModifierKey",
    "SessionDemandProfile",
    "ValidationFinding",
    "WORKOUT_ARCHITECTURE_POLICY_ID",
    "WORKOUT_ARCHETYPES",
    "WORKOUT_BLUEPRINTS",
    "WORKOUT_MODIFIERS",
    "WorkoutArchitectureContract",
    "WorkoutArchetypeDefinition",
    "WorkoutBlueprintDefinition",
    "WorkoutCandidate",
    "WorkoutModifierDefinition",
    "build_exercise_catalog",
    "calculate_session_demand",
    "default_exercise_catalog",
    "validate_workout_candidate",
]
