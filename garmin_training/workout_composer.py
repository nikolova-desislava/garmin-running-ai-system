"""Deterministic, read-only composition from intent to exercise candidates.

The composer is intentionally one step before the production planner. It
selects a compatible archetype and session blueprint, fills movement-pattern
and exercise-role slots with exact catalogue IDs, applies only explicitly
requested modifiers, and returns the policy review. It does not prescribe
sets, repetitions, loads, running doses, dates, or calendar sessions.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Mapping

from pydantic import Field, field_validator, model_validator

from garmin_training.planning_domain import BodyFocus, DomainContract, NonEmptyText, SessionIntent
from garmin_training.workout_architecture import (
    ExplicitDose,
    ExerciseDefinition,
    ModifierKey,
    ValidationFinding,
    WORKOUT_ARCHETYPES,
    WORKOUT_BLUEPRINTS,
    WorkoutArchetypeDefinition,
    WorkoutBlueprintDefinition,
    WorkoutCandidate,
    default_exercise_catalog,
)
from garmin_training.workout_policy import (
    GOAL_STIMULUS_MAPPINGS,
    WorkoutPolicyReview,
    goal_stimulus_mapping,
    review_workout_candidate,
)


WORKOUT_COMPOSER_VERSION = "workout-composer-v2"


class WorkoutComposerContract(DomainContract):
    """Strict, immutable contracts for a composition preview."""


class WorkoutCompositionRequest(WorkoutComposerContract):
    """Inputs to the composer; all exercise references are exact IDs."""

    intent: SessionIntent
    goal_focus: NonEmptyText | None = None
    preferred_archetype_key: NonEmptyText | None = None
    blueprint_key: NonEmptyText | None = None
    rotation_index: int = Field(default=0, strict=True, ge=0)
    rotation_slots: tuple[NonEmptyText, ...] = ()
    requested_modifier_keys: tuple[ModifierKey, ...] = ()
    preferred_exercise_keys: tuple[NonEmptyText, ...] = ()
    excluded_exercise_keys: tuple[NonEmptyText, ...] = ()
    available_equipment: tuple[NonEmptyText, ...] = ()
    include_optional_slots: bool = True
    minimum_exercises: int = Field(default=0, strict=True, ge=0, le=20)
    running_distance: ExplicitDose = ExplicitDose()

    @field_validator("goal_focus", "preferred_archetype_key", "blueprint_key", mode="before")
    @classmethod
    def trim_optional_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_request(self) -> "WorkoutCompositionRequest":
        for field_name in (
            "requested_modifier_keys",
            "preferred_exercise_keys",
            "excluded_exercise_keys",
            "available_equipment",
            "rotation_slots",
        ):
            values = getattr(self, field_name)
            if len(values) != len(set(values)):
                raise ValueError(f"{field_name} must not contain duplicates")
        if set(self.preferred_exercise_keys) & set(self.excluded_exercise_keys):
            raise ValueError("An exercise cannot be both preferred and excluded")
        return self


class WorkoutComposition(WorkoutComposerContract):
    """A reviewable candidate composition, before concrete workout dose."""

    composer_version: NonEmptyText = WORKOUT_COMPOSER_VERSION
    candidate: WorkoutCandidate
    exercise_definitions: tuple[ExerciseDefinition, ...] = ()
    policy_review: WorkoutPolicyReview
    selection_reasons: tuple[NonEmptyText, ...] = ()
    slot_assignments: dict[str, tuple[str, ...]] = Field(default_factory=dict)
    selection_findings: tuple[ValidationFinding, ...] = ()
    unknowns: tuple[NonEmptyText, ...] = ()

    @model_validator(mode="after")
    def validate_exercise_lineage(self) -> "WorkoutComposition":
        if tuple(exercise.exercise_key for exercise in self.exercise_definitions) != self.candidate.exercise_keys:
            raise ValueError("Exercise definitions must match candidate exercise keys in order")
        assigned = [key for keys in self.slot_assignments.values() for key in keys]
        if assigned and (len(assigned) != len(set(assigned)) or set(assigned) != set(self.candidate.exercise_keys)):
            raise ValueError("Saved slot assignments must cover the selected exercises exactly once")
        return self


_DEFAULT_ARCHETYPE_ORDER = (
    "full_body",
    "lower_body",
    "upper_body",
    "hyrox",
    "running_quality",
    "running_endurance",
    "mobility_recovery",
)
_ARCHETYPE_ORDER = MappingProxyType({key: index for index, key in enumerate(_DEFAULT_ARCHETYPE_ORDER)})


def _body_compatible(intent_focus: BodyFocus, archetype_focus: BodyFocus) -> bool:
    return (
        intent_focus == "unspecified"
        or archetype_focus == "unspecified"
        or intent_focus == archetype_focus
    )


def _archetype_candidates(
    request: WorkoutCompositionRequest,
    *,
    archetypes: Mapping[str, WorkoutArchetypeDefinition],
) -> list[WorkoutArchetypeDefinition]:
    intent = request.intent
    mapping = goal_stimulus_mapping(request.goal_focus) if request.goal_focus else None
    candidates = []
    for archetype in archetypes.values():
        if intent.primary_stimulus and intent.primary_stimulus not in archetype.allowed_stimuli:
            continue
        if not _body_compatible(intent.body_focus, archetype.body_focus):
            continue
        candidates.append(archetype)
    if request.preferred_archetype_key:
        preferred = archetypes.get(request.preferred_archetype_key)
        if preferred is None:
            raise ValueError(f"Unknown preferred archetype: {request.preferred_archetype_key}")
        if preferred not in candidates:
            raise ValueError(
                f"Preferred archetype {request.preferred_archetype_key!r} is incompatible with the intent"
            )
        return [preferred]

    def ranking(archetype: WorkoutArchetypeDefinition) -> tuple[int, int, int, int]:
        explicit_body_match = int(
            intent.body_focus != "unspecified" and archetype.body_focus == intent.body_focus
        )
        goal_match = (
            len(mapping.preferred_archetypes) - mapping.preferred_archetypes.index(archetype.archetype_key)
            if mapping and archetype.archetype_key in mapping.preferred_archetypes
            else 0
        )
        stimulus_match = int(
            intent.primary_stimulus is not None
            and intent.primary_stimulus in archetype.allowed_stimuli
        )
        return (goal_match, explicit_body_match, stimulus_match, -_ARCHETYPE_ORDER.get(archetype.archetype_key, 999))

    return sorted(candidates, key=ranking, reverse=True)


def _exercise_matches_slot(
    exercise: ExerciseDefinition,
    slot_patterns: tuple[str, ...],
    *,
    allowed_roles: tuple[str, ...] = (),
    intent_focus: BodyFocus,
    available_equipment: tuple[str, ...],
) -> bool:
    if not set(exercise.movement_patterns) & set(slot_patterns):
        return False
    if allowed_roles and not set(exercise.exercise_roles) & set(allowed_roles):
        return False
    compatible_focuses = (intent_focus, "full_body", "unspecified")
    if intent_focus == "full_body":
        compatible_focuses = ("lower_body", "upper_body", "full_body", "unspecified")
    if intent_focus != "unspecified" and exercise.body_focus not in compatible_focuses:
        return False
    if available_equipment and not set(exercise.equipment) & set(available_equipment):
        return False
    return True


def _select_exercises(
    request: WorkoutCompositionRequest,
    blueprint: WorkoutBlueprintDefinition,
    archetype_key: str,
    catalog: Mapping[str, ExerciseDefinition],
) -> tuple[tuple[str, ...], tuple[ExerciseDefinition, ...], tuple[str, ...], tuple[str, ...], dict[str, tuple[str, ...]]]:
    selected_keys: list[str] = []
    selected_definitions: list[ExerciseDefinition] = []
    reasons: list[str] = []
    unknowns: list[str] = []
    assignments: dict[str, tuple[str, ...]] = {}
    excluded = set(request.excluded_exercise_keys)
    preferred = {key: index for index, key in enumerate(request.preferred_exercise_keys)}
    archetype_priority = {
        "lower_body": (
            "romanian_deadlift", "hip_thrust", "goblet_squat", "single_leg_romanian_deadlift",
            "bulgarian_split_squat", "reverse_lunge", "step_up", "glute_biased_back_extension",
            "controlled_step_down", "calf_raise", "tibialis_raise", "banded_lateral_walk",
            "cable_abduction", "cable_kickback",
        ),
        "full_body": (
            "goblet_squat", "romanian_deadlift", "hip_thrust", "bulgarian_split_squat",
            "reverse_lunge", "push_up", "chest_press", "row", "lat_pulldown", "pull_up",
            "overhead_press", "lateral_raise",
            "dead_bug", "side_plank", "farmer_carry",
        ),
        "upper_body": (
            "row", "lat_pulldown", "pull_up", "push_up", "chest_press",
            "overhead_press", "lateral_raise", "dead_bug", "side_plank", "farmer_carry",
        ),
        "hyrox": (
            "sled_push_pull", "wall_balls", "walking_lunge", "burpee_broad_jump", "reverse_lunge",
            "romanian_deadlift", "goblet_squat", "push_up", "row", "dead_bug",
            "side_plank", "farmer_carry", "ski_erg", "row_erg",
        ),
        }.get(archetype_key, ())
    priority = {key: index for index, key in enumerate(archetype_priority)}

    def conflict(exercise: ExerciseDefinition) -> str | None:
        # Narrow composition rules, not a general muscle-overlap prohibition.
        # Distinct exercises may intentionally share muscles (e.g. squat/thrust).
        if exercise.movement_family in {"lunge", "vertical_pull", "hinge"} and any(
            item.movement_family == exercise.movement_family for item in selected_definitions
        ):
            return f"movement family {exercise.movement_family} already filled"
        if (
            blueprint.blueprint_key in {"lower_strength", "full_body_strength"}
            and "plyometric" in exercise.movement_patterns
            and any("plyometric" in item.movement_patterns for item in selected_definitions)
        ):
            return "one supported plyometric primer already selected"
        return None

    for preferred_key in request.preferred_exercise_keys:
        if preferred_key not in catalog:
            unknowns.append(f"preferred exercise unavailable: {preferred_key}")

    for slot in blueprint.slots:
        need_more = len(selected_keys) < request.minimum_exercises
        # Optional slots are fillers for an explicit minimum.  This keeps a
        # station-technique composition from silently acquiring strength work,
        # while strength families can still request five or more exercises.
        if not slot.required and (not request.include_optional_slots or not need_more):
            reasons.append(f"slot {slot.slot_key}: optional slot omitted by request")
            continue
        choices = [
            exercise
            for exercise in catalog.values()
            if exercise.exercise_key not in excluded
            and exercise.exercise_key not in selected_keys
            and _exercise_matches_slot(
                exercise,
                slot.allowed_patterns,
                allowed_roles=slot.allowed_roles,
                intent_focus=request.intent.body_focus,
                available_equipment=request.available_equipment,
            )
        ]
        eligible = []
        for exercise in choices:
            reason = conflict(exercise)
            if reason:
                reasons.append(f"slot {slot.slot_key}: skipped {exercise.exercise_key}: {reason}")
            else:
                eligible.append(exercise)
        choices = eligible
        choices.sort(
            key=lambda exercise: (
                preferred.get(exercise.exercise_key, len(preferred) + 1),
                priority.get(exercise.exercise_key, len(priority) + 1),
                exercise.exercise_key,
            )
        )
        if slot.slot_key in request.rotation_slots and request.rotation_index and len(choices) > 1:
            stable_count = min(slot.rotation_stable_count, len(choices))
            stable = choices[:stable_count]
            rotating = choices[stable_count:]
            if rotating:
                offset = request.rotation_index % len(rotating)
                choices = [*stable, *rotating[offset:], *rotating[:offset]]
                reasons.append(
                    f"slot {slot.slot_key}: rotation index {request.rotation_index} applied "
                    f"with {stable_count} stable exercise(s)"
                )
        if not choices:
            if slot.required:
                unknowns.append(f"required slot unavailable: {slot.slot_key}")
            else:
                reasons.append(f"slot {slot.slot_key}: no compatible optional exercise")
            continue
        desired = (
            slot.max_exercises if slot.required
            else min(slot.max_exercises, request.minimum_exercises - len(selected_keys))
        )
        chosen_keys = []
        for chosen in choices:
            # Recheck within a multi-exercise slot as well as between slots.
            reason = conflict(chosen)
            if reason:
                reasons.append(f"slot {slot.slot_key}: skipped {chosen.exercise_key}: {reason}")
                continue
            chosen_keys.append(chosen.exercise_key)
            selected_keys.append(chosen.exercise_key)
            selected_definitions.append(chosen)
            reasons.append(f"slot {slot.slot_key}: selected exact exercise {chosen.exercise_key}")
            reasons.append(
                f"slot {slot.slot_key}: {chosen.exercise_key} passed pattern/role, equipment, exclusion and conflict checks; "
                "selection used preference rank, blueprint priority and exact-key order, with the recorded rotation if applicable."
            )
            if len(chosen_keys) == desired:
                break
        assignments[slot.slot_key] = tuple(chosen_keys)

    if len(selected_keys) < request.minimum_exercises:
        unknowns.append(
            f"minimum exercise count unavailable: requested {request.minimum_exercises}, "
            f"selected {len(selected_keys)}"
        )

    return tuple(selected_keys), tuple(selected_definitions), tuple(reasons), tuple(unknowns), assignments


def compose_workout(
    request: WorkoutCompositionRequest,
    *,
    exercise_catalog: Mapping[str, ExerciseDefinition] | None = None,
    archetypes: Mapping[str, WorkoutArchetypeDefinition] | None = None,
) -> WorkoutComposition:
    """Compose an exact, policy-reviewed candidate without prescribing dose."""

    catalog = default_exercise_catalog() if exercise_catalog is None else exercise_catalog
    archetype_registry = WORKOUT_ARCHETYPES if archetypes is None else archetypes
    candidates = _archetype_candidates(request, archetypes=archetype_registry)
    if not candidates:
        raise ValueError("No archetype is compatible with the structured session intent")
    archetype = candidates[0]
    blueprint_key = request.blueprint_key
    if blueprint_key is None:
        blueprint_key = {
            "lower_body": "lower_strength",
            "upper_body": "upper_strength",
            "full_body": "full_body_strength",
            "hyrox": "hyrox_strength_station",
        }.get(archetype.archetype_key)
    blueprint = WORKOUT_BLUEPRINTS.get(blueprint_key) if blueprint_key else None
    if blueprint is None:
        raise ValueError(f"Unknown workout blueprint: {blueprint_key!r}")
    if archetype.archetype_key not in blueprint.archetype_keys:
        raise ValueError(
            f"Blueprint {blueprint.blueprint_key!r} is incompatible with archetype "
            f"{archetype.archetype_key!r}"
        )
    blueprint_slot_keys = {slot.slot_key for slot in blueprint.slots}
    unknown_rotation_slots = set(request.rotation_slots) - blueprint_slot_keys
    if unknown_rotation_slots:
        raise ValueError(
            "Unknown rotation slot(s) for blueprint "
            f"{blueprint.blueprint_key!r}: {', '.join(sorted(unknown_rotation_slots))}"
        )
    selected_keys, selected_definitions, selection_reasons, selection_unknowns, assignments = _select_exercises(
        request, blueprint, archetype.archetype_key, catalog
    )
    source_refs = [f"composer:{WORKOUT_COMPOSER_VERSION}"]
    if request.goal_focus:
        source_refs.append(f"goal:{request.goal_focus}")
    if request.rotation_slots:
        source_refs.append("rotation:deterministic-weekly-v1")
    if request.preferred_archetype_key:
        selection_reasons = (
            f"archetype {archetype.archetype_key}: explicitly preferred",
            *selection_reasons,
        )
    elif request.goal_focus and request.goal_focus in GOAL_STIMULUS_MAPPINGS and archetype.archetype_key in GOAL_STIMULUS_MAPPINGS[request.goal_focus].preferred_archetypes:
        selection_reasons = (
            f"archetype {archetype.archetype_key}: preferred by goal mapping {request.goal_focus}",
            *selection_reasons,
        )
    elif request.intent.body_focus != "unspecified":
        selection_reasons = (
            f"archetype {archetype.archetype_key}: matches body focus {request.intent.body_focus}",
            *selection_reasons,
        )
    else:
        selection_reasons = (
            f"archetype {archetype.archetype_key}: selected by deterministic default order",
            *selection_reasons,
        )
    if request.requested_modifier_keys:
        selection_reasons = (
            "modifiers were applied only because they were explicitly requested",
            *selection_reasons,
        )
    else:
        selection_reasons = (
            "no modifier was inferred automatically",
            *selection_reasons,
        )

    candidate = WorkoutCandidate(
        intent=request.intent,
        archetype_key=archetype.archetype_key,
        blueprint_key=blueprint.blueprint_key,
        rotation_index=request.rotation_index,
        rotation_slots=request.rotation_slots,
        modifier_keys=request.requested_modifier_keys,
        exercise_keys=selected_keys,
        running_distance=request.running_distance,
        source_refs=tuple(source_refs),
    )
    review = review_workout_candidate(
        candidate,
        goal_focus=request.goal_focus,
        exercises=catalog,
    )
    unknowns = set(selection_unknowns) | set(review.unknowns)
    unknowns.add("session dose (sets, repetitions, load, and running distance) not composed")
    if request.intent.primary_stimulus is None:
        unknowns.add("structured primary stimulus")
    return WorkoutComposition(
        candidate=candidate,
        exercise_definitions=selected_definitions,
        policy_review=review,
        selection_reasons=selection_reasons,
        slot_assignments=assignments,
        selection_findings=tuple(
            finding for finding in review.findings if finding.code in {
                "required_slot_unfilled", "unknown_exercise", "modifier_archetype_mismatch",
            }
        ),
        unknowns=tuple(sorted(unknowns)),
    )


__all__ = [
    "WORKOUT_COMPOSER_VERSION",
    "WorkoutComposition",
    "WorkoutComposerContract",
    "WorkoutCompositionRequest",
    "compose_workout",
]
