"""Evidence-qualified planned-dose templates for composed sessions.

The templates in this module are deliberately small, explicit examples drawn
from the existing composition audit.  They are not a complete coaching system,
an individualized load prescription, or a completed-training measurement.  A
caller must choose a template explicitly; applying one creates a reviewable
``SessionDose`` with provenance and unknowns for any exercise the evidence pack
does not cover.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Literal, Mapping

from pydantic import Field, field_validator, model_validator

from garmin_training.planning_domain import (
    DomainContract,
    NonEmptyText,
    StimulusKey,
)
from garmin_training.workout_architecture import ValidationFinding
from garmin_training.workout_composer import WorkoutComposition
from garmin_training.workout_dose import (
    DoseAmount,
    DoseClassification,
    EffortTarget,
    ExercisePrescription,
    ExerciseRole,
    RestTarget,
    SessionBlock,
    SessionBlockKind,
    SessionDose,
    summarize_session_dose,
    validate_session_dose,
)


WORKOUT_DOSE_POLICY_VERSION = "workout-dose-policy-v2"
DosePolicySupport = Literal["evidence_principle", "application_heuristic", "not_established"]


class WorkoutDosePolicyContract(DomainContract):
    """Strict, immutable contracts for planned-dose policy metadata."""


class DoseTemplateEvidence(WorkoutDosePolicyContract):
    """Evidence boundary for an example dose template."""

    support: DosePolicySupport
    rationale: NonEmptyText
    evidence_refs: tuple[NonEmptyText, ...]
    limitations: tuple[NonEmptyText, ...]

    @model_validator(mode="after")
    def validate_unique_refs(self) -> "DoseTemplateEvidence":
        for field_name in ("evidence_refs", "limitations"):
            values = getattr(self, field_name)
            if len(values) != len(set(values)):
                raise ValueError(f"{field_name} must not contain duplicates")
        return self


class DoseTemplateRule(WorkoutDosePolicyContract):
    """One exact movement-pattern rule used to populate selected exercises."""

    rule_key: NonEmptyText
    movement_patterns: tuple[NonEmptyText, ...]
    exercise_keys: tuple[NonEmptyText, ...] = ()
    role: ExerciseRole
    classification: DoseClassification
    sets: DoseAmount | None = None
    repetitions: DoseAmount | None = None
    duration: DoseAmount | None = None
    distance: DoseAmount | None = None
    effort: EffortTarget | None = None
    rest: RestTarget | None = None
    max_matches: int | None = Field(default=None, strict=True, ge=1)
    source_refs: tuple[NonEmptyText, ...] = ()

    @field_validator("rule_key", mode="before")
    @classmethod
    def trim_rule_key(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_rule(self) -> "DoseTemplateRule":
        if not self.movement_patterns:
            raise ValueError("A dose rule needs at least one movement pattern")
        if len(self.movement_patterns) != len(set(self.movement_patterns)):
            raise ValueError("Dose rule movement patterns must be unique")
        if len(self.exercise_keys) != len(set(self.exercise_keys)):
            raise ValueError("Dose rule exercise keys must be unique")
        if len(self.source_refs) != len(set(self.source_refs)):
            raise ValueError("Dose rule source references must be unique")
        if all(value is None for value in (self.sets, self.repetitions, self.duration, self.distance)):
            raise ValueError("A dose rule must provide at least one planned quantity")
        return self


class DoseTemplate(WorkoutDosePolicyContract):
    """A bounded planned-dose example compatible with selected compositions."""

    template_key: NonEmptyText
    label: NonEmptyText
    archetype_keys: tuple[NonEmptyText, ...]
    primary_stimuli: tuple[StimulusKey, ...]
    secondary_stimuli: tuple[StimulusKey, ...] = ()
    block_key: NonEmptyText
    block_kind: SessionBlockKind
    warm_up_minutes: float | None = Field(default=None, strict=True, ge=0, allow_inf_nan=False)
    cool_down_minutes: float | None = Field(default=None, strict=True, ge=0, allow_inf_nan=False)
    block_rounds: DoseAmount | None = None
    running_distance: DoseAmount
    rules: tuple[DoseTemplateRule, ...]
    evidence: DoseTemplateEvidence
    minimum_exercises: int = Field(default=0, strict=True, ge=0, le=20)
    minimum_total_sets: int = Field(default=0, strict=True, ge=0, le=100)
    target_total_sets: int = Field(default=0, strict=True, ge=0, le=100)
    source_refs: tuple[NonEmptyText, ...] = ()

    @field_validator("template_key", "label", "block_key", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_template(self) -> "DoseTemplate":
        if not self.archetype_keys:
            raise ValueError("A dose template needs at least one compatible archetype")
        if not self.primary_stimuli:
            raise ValueError("A dose template needs at least one compatible stimulus")
        if self.minimum_total_sets > self.target_total_sets:
            raise ValueError("A dose template minimum cannot exceed its target set count")
        rule_keys = [rule.rule_key for rule in self.rules]
        if len(rule_keys) != len(set(rule_keys)):
            raise ValueError("Dose template rule keys must be unique")
        if self.block_rounds is not None and self.block_rounds.unit != "rounds":
            raise ValueError("Template block rounds must use the rounds unit")
        if self.running_distance.unit not in {"meters", "kilometers"}:
            raise ValueError("Template running distance must use meters or kilometers")
        if len(self.source_refs) != len(set(self.source_refs)):
            raise ValueError("Template source references must be unique")
        return self


class DoseTemplateApplication(WorkoutDosePolicyContract):
    """Result of applying one explicit template to one composition."""

    template: DoseTemplate
    dose: SessionDose
    findings: tuple[ValidationFinding, ...] = ()


_AUDIT_REF = "docs/workout_composition_audit.md"
_GENERAL_LIMITATIONS = (
    "The exact example is an application heuristic, not a trial-proven optimal dose.",
    "Loads, exercise familiarity, individual tolerance, and combined-week demand remain unresolved.",
    "The template describes planned exposure; it does not measure completed exposure.",
)


def _explicit(unit: str, value: float) -> DoseAmount:
    return DoseAmount(unit=unit, status="explicit", value=float(value))


def _rpe(value: float) -> EffortTarget:
    return EffortTarget(rpe=_explicit("rpe", value))


def _rir(value: float) -> EffortTarget:
    return EffortTarget(rir=_explicit("rir", value))


def _rest(seconds: float, mode: Literal["walking", "easy_jog", "passive", "none"] = "passive") -> RestTarget:
    return RestTarget(mode=mode, duration_seconds=_explicit("seconds", seconds))


def _evidence(*, rationale: str, refs: tuple[str, ...]) -> DoseTemplateEvidence:
    return DoseTemplateEvidence(
        support="application_heuristic",
        rationale=rationale,
        evidence_refs=tuple(dict.fromkeys(refs)),
        limitations=_GENERAL_LIMITATIONS,
    )


def _rule(
    key: str,
    patterns: tuple[str, ...],
    *,
    exercise_keys: tuple[str, ...] = (),
    role: ExerciseRole,
    classification: DoseClassification,
    sets: float | None = None,
    repetitions: float | None = None,
    duration: tuple[str, float] | None = None,
    distance: tuple[str, float] | None = None,
    effort: EffortTarget | None = None,
    rest: RestTarget | None = None,
    max_matches: int | None = None,
    source_refs: tuple[str, ...] = (),
) -> DoseTemplateRule:
    return DoseTemplateRule(
        rule_key=key,
        movement_patterns=patterns,
        exercise_keys=exercise_keys,
        role=role,
        classification=classification,
        sets=_explicit("sets", sets) if sets is not None else None,
        repetitions=_explicit("repetitions", repetitions) if repetitions is not None else None,
        duration=_explicit(*duration) if duration is not None else None,
        distance=_explicit(*distance) if distance is not None else None,
        effort=effort,
        rest=rest,
        max_matches=max_matches,
        source_refs=source_refs,
    )


_STRENGTH_RULE_REFS = (
    _AUDIT_REF + "#c2--hyrox-gym-workouts-that-make-sense",
    "docs/workout_composition_evidence.md#w03--general-resistance-training",
    "docs/training_policy_evidence.md#e10--strength-and-plyometrics-supporting-running",
)
_STRENGTH_RULES = (
    _rule(
        "plyometric_primer",
        ("plyometric",),
        role="technical",
        classification="technical_attempt",
        sets=3,
        repetitions=5,
        effort=_rpe(6),
        rest=_rest(90),
        max_matches=1,
        source_refs=_STRENGTH_RULE_REFS,
    ),
    _rule(
        "main_lower_strength",
        ("bilateral_squat", "hinge", "unilateral_lower"),
        role="main",
        classification="hard_working_set",
        sets=3,
        repetitions=6,
        effort=_rir(2),
        rest=_rest(150),
        max_matches=1,
        source_refs=_STRENGTH_RULE_REFS,
    ),
    _rule(
        "upper_support",
        ("upper_push", "upper_pull", "shoulder"),
        role="accessory",
        classification="accessory_set",
        sets=3,
        repetitions=8,
        effort=_rir(3),
        rest=_rest(90),
        source_refs=_STRENGTH_RULE_REFS,
    ),
    _rule(
        "lower_support",
        ("hinge", "hip_extension", "unilateral_lower", "bilateral_squat"),
        role="accessory",
        classification="accessory_set",
        sets=3,
        repetitions=8,
        effort=_rir(3),
        rest=_rest(90),
        source_refs=_STRENGTH_RULE_REFS,
    ),
    _rule(
        "carry_support",
        ("carry",),
        role="accessory",
        classification="accessory_set",
        sets=3,
        distance=("meters", 30),
        rest=_rest(90),
        source_refs=_STRENGTH_RULE_REFS,
    ),
    _rule(
        "trunk_or_prehab_support",
        ("trunk_control", "lower_limb_prehab", "glute_isolation"),
        role="prehab",
        classification="accessory_set",
        sets=3,
        repetitions=10,
        effort=_rir(3),
        rest=_rest(60),
        source_refs=_STRENGTH_RULE_REFS,
    ),
)

_STATION_RULE_REFS = (
    _AUDIT_REF + "#c2--hyrox-gym-workouts-that-make-sense",
    "docs/workout_composition_evidence.md#w04--hyrox-rules-are-not-training-doses",
    "docs/workout_composition_evidence.md#w05--hyrox-race-demands-newer-observational-evidence",
)
_STATION_RULES = (
    _rule(
        "sled_station",
        ("hyrox_lower_station",),
        exercise_keys=("sled_push_pull",),
        role="station",
        classification="technical_attempt",
        sets=3,
        distance=("meters", 20),
        effort=_rpe(6),
        rest=_rest(90),
        max_matches=1,
        source_refs=_STATION_RULE_REFS,
    ),
    _rule(
        "walking_lunge_station",
        ("hyrox_lower_station",),
        exercise_keys=("walking_lunge",),
        role="station",
        classification="technical_attempt",
        sets=3,
        repetitions=10,
        effort=_rpe(6),
        rest=_rest(90),
        max_matches=1,
        source_refs=_STATION_RULE_REFS,
    ),
    _rule(
        "burpee_broad_jump_station",
        ("hyrox_lower_station",),
        exercise_keys=("burpee_broad_jump",),
        role="station",
        classification="technical_attempt",
        sets=3,
        repetitions=6,
        effort=_rpe(5),
        rest=_rest(90),
        max_matches=1,
        source_refs=_STATION_RULE_REFS,
    ),
    _rule(
        "row_technique",
        ("hyrox_erg",),
        role="technical",
        classification="technical_attempt",
        sets=3,
        distance=("meters", 250),
        effort=_rpe(5),
        rest=_rest(75),
        max_matches=1,
        source_refs=_STATION_RULE_REFS,
    ),
    _rule(
        "carry_technique",
        ("carry",),
        role="technical",
        classification="technical_attempt",
        sets=3,
        distance=("meters", 25),
        effort=_rpe(5),
        rest=_rest(60),
        max_matches=1,
        source_refs=_STATION_RULE_REFS,
    ),
    _rule(
        "wall_ball_technique",
        ("hyrox_lower_station",),
        exercise_keys=("wall_balls",),
        role="technical",
        classification="technical_attempt",
        sets=3,
        repetitions=8,
        effort=_rpe(5),
        rest=_rest(75),
        max_matches=1,
        source_refs=_STATION_RULE_REFS,
    ),
)

_CONDITIONING_RULE_REFS = (
    _AUDIT_REF + "#c2--hyrox-gym-workouts-that-make-sense",
    "docs/workout_composition_evidence.md#w04--hyrox-rules-are-not-training-doses",
    "docs/workout_composition_evidence.md#w05--hyrox-race-demands-newer-observational-evidence",
)
_CONDITIONING_RULES = (
    _rule(
        "sled_conditioning",
        ("hyrox_lower_station",),
        exercise_keys=("sled_push_pull",),
        role="station",
        classification="circuit_round",
        sets=3,
        distance=("meters", 20),
        effort=_rpe(6),
        rest=_rest(120),
        max_matches=1,
        source_refs=_CONDITIONING_RULE_REFS,
    ),
    _rule(
        "wall_ball_conditioning",
        ("hyrox_lower_station",),
        exercise_keys=("wall_balls",),
        role="station",
        classification="circuit_round",
        sets=3,
        repetitions=8,
        effort=_rpe(6),
        rest=_rest(120),
        max_matches=1,
        source_refs=_CONDITIONING_RULE_REFS,
    ),
    _rule(
        "walking_lunge_conditioning",
        ("hyrox_lower_station",),
        exercise_keys=("walking_lunge",),
        role="station",
        classification="circuit_round",
        sets=3,
        repetitions=10,
        effort=_rpe(6),
        rest=_rest(120),
        max_matches=1,
        source_refs=_CONDITIONING_RULE_REFS,
    ),
    _rule(
        "burpee_broad_jump_conditioning",
        ("hyrox_lower_station",),
        exercise_keys=("burpee_broad_jump",),
        role="station",
        classification="circuit_round",
        sets=3,
        repetitions=6,
        effort=_rpe(6),
        rest=_rest(120),
        max_matches=1,
        source_refs=_CONDITIONING_RULE_REFS,
    ),
    _rule(
        "row_conditioning",
        ("hyrox_erg",),
        role="station",
        classification="circuit_round",
        sets=3,
        distance=("meters", 250),
        effort=_rpe(6),
        rest=_rest(120),
        max_matches=1,
        source_refs=_CONDITIONING_RULE_REFS,
    ),
    _rule(
        "carry_conditioning",
        ("carry",),
        role="station",
        classification="circuit_round",
        sets=3,
        distance=("meters", 40),
        effort=_rpe(6),
        rest=_rest(120),
        max_matches=1,
        source_refs=_CONDITIONING_RULE_REFS,
    ),
) + tuple(
    # Reuse the existing concrete strength quantities for support exercises.
    # The former catch-all supplied sets/effort/rest but no work per set.
    rule.model_copy(update={
        "rule_key": f"conditioning_{rule.rule_key}",
        "role": "station", "classification": "circuit_round",
        "effort": _rpe(6), "rest": _rest(120),
    })
    for rule in _STRENGTH_RULES if rule.rule_key != "plyometric_primer"
)


DOSE_TEMPLATES: Mapping[str, DoseTemplate] = MappingProxyType(
    {
        "strength_support": DoseTemplate(
            template_key="strength_support",
            label="Strength support",
            archetype_keys=("lower_body", "full_body", "hyrox"),
            primary_stimuli=("strength", "hypertrophy", "strength_endurance"),
            secondary_stimuli=("power", "mobility", "technique"),
            block_key="strength_support",
            block_kind="main_strength",
            warm_up_minutes=10.0,
            running_distance=_explicit("kilometers", 0),
            rules=_STRENGTH_RULES,
            evidence=_evidence(
                rationale="A familiar main squat or hinge plus restrained supporting work is a reviewable strength-support example.",
                refs=_STRENGTH_RULE_REFS,
            ),
            minimum_exercises=5,
            minimum_total_sets=12,
            target_total_sets=15,
            source_refs=(WORKOUT_DOSE_POLICY_VERSION, *_STRENGTH_RULE_REFS),
        ),
        "upper_body_strength": DoseTemplate(
            template_key="upper_body_strength",
            label="Upper-body strength support",
            archetype_keys=("upper_body", "full_body"),
            primary_stimuli=("strength", "hypertrophy", "strength_endurance"),
            secondary_stimuli=("hyrox_conditioning", "technique"),
            block_key="upper_body_strength",
            block_kind="main_strength",
            warm_up_minutes=8.0,
            running_distance=_explicit("kilometers", 0),
            rules=(
                _rule(
                    "upper_strength",
                    ("upper_push", "upper_pull", "shoulder"),
                    role="main",
                    classification="hard_working_set",
                    sets=3,
                    repetitions=8,
                    effort=_rir(2),
                    rest=_rest(120),
                    source_refs=_STRENGTH_RULE_REFS,
                ),
                _rule(
                    "upper_trunk_support",
                    ("trunk_control", "carry"),
                    role="accessory",
                    classification="accessory_set",
                    sets=3,
                    repetitions=10,
                    effort=_rir(3),
                    rest=_rest(75),
                    source_refs=_STRENGTH_RULE_REFS,
                ),
            ),
            evidence=_evidence(
                rationale="Upper-body push, pull, and trunk work support general strength and relevant HYROX positions without requiring a station in every session.",
                refs=_STRENGTH_RULE_REFS,
            ),
            minimum_exercises=5,
            minimum_total_sets=12,
            target_total_sets=15,
            source_refs=(WORKOUT_DOSE_POLICY_VERSION, *_STRENGTH_RULE_REFS),
        ),
        "full_body_hybrid_strength": DoseTemplate(
            template_key="full_body_hybrid_strength",
            label="Full-body hybrid strength",
            archetype_keys=("full_body", "hyrox"),
            primary_stimuli=("strength", "strength_endurance", "hyrox_conditioning"),
            secondary_stimuli=("power", "technique"),
            block_key="full_body_hybrid_strength",
            block_kind="main_strength",
            warm_up_minutes=10.0,
            running_distance=_explicit("kilometers", 0),
            rules=_STRENGTH_RULES,
            evidence=_evidence(
                rationale="A full-body session combines a primary lower-body strength movement with upper-body and trunk support while keeping station-specific work optional.",
                refs=_STRENGTH_RULE_REFS,
            ),
            minimum_exercises=5,
            minimum_total_sets=12,
            target_total_sets=15,
            source_refs=(WORKOUT_DOSE_POLICY_VERSION, *_STRENGTH_RULE_REFS),
        ),
        "hyrox_station_support": DoseTemplate(
            template_key="hyrox_station_support",
            label="HYROX station support",
            archetype_keys=("hyrox", "full_body"),
            primary_stimuli=("hyrox_conditioning", "strength_endurance", "strength", "technique"),
            secondary_stimuli=("strength", "power", "aerobic_endurance"),
            block_key="hyrox_station_support",
            block_kind="station_technique",
            warm_up_minutes=10.0,
            running_distance=_explicit("kilometers", 0),
            rules=(
                _rule(
                    "sled_station_support",
                    ("hyrox_lower_station",),
                    exercise_keys=("sled_push_pull",),
                    role="station",
                    classification="technical_attempt",
                    sets=3,
                    distance=("meters", 20),
                    effort=_rpe(6),
                    rest=_rest(90),
                    max_matches=1,
                    source_refs=_STATION_RULE_REFS,
                ),
                _rule(
                    "wall_ball_station_support",
                    ("hyrox_lower_station",),
                    exercise_keys=("wall_balls",),
                    role="station",
                    classification="technical_attempt",
                    sets=3,
                    repetitions=8,
                    effort=_rpe(6),
                    rest=_rest(90),
                    max_matches=1,
                    source_refs=_STATION_RULE_REFS,
                ),
                _rule(
                    "walking_lunge_station_support",
                    ("hyrox_lower_station",),
                    exercise_keys=("walking_lunge",),
                    role="station",
                    classification="technical_attempt",
                    sets=3,
                    repetitions=10,
                    effort=_rpe(6),
                    rest=_rest(90),
                    max_matches=1,
                    source_refs=_STATION_RULE_REFS,
                ),
                _rule(
                    "burpee_broad_jump_station_support",
                    ("hyrox_lower_station",),
                    exercise_keys=("burpee_broad_jump",),
                    role="station",
                    classification="technical_attempt",
                    sets=3,
                    repetitions=6,
                    effort=_rpe(6),
                    rest=_rest(90),
                    max_matches=1,
                    source_refs=_STATION_RULE_REFS,
                ),
                _rule(
                    "priority_station",
                    ("hyrox_lower_station",),
                    role="station",
                    classification="technical_attempt",
                    sets=3,
                    effort=_rpe(6),
                    rest=_rest(90),
                    source_refs=_STATION_RULE_REFS,
                ),
                _rule(
                    "erg_station",
                    ("hyrox_erg",),
                    role="station",
                    classification="technical_attempt",
                    sets=3,
                    distance=("meters", 250),
                    effort=_rpe(5),
                    rest=_rest(75),
                    source_refs=_STATION_RULE_REFS,
                ),
                _rule(
                    "supporting_lower_strength",
                    ("bilateral_squat", "hinge", "unilateral_lower"),
                    role="main",
                    classification="hard_working_set",
                    sets=3,
                    repetitions=6,
                    effort=_rir(2),
                    rest=_rest(150),
                    source_refs=_STRENGTH_RULE_REFS,
                ),
                _rule(
                    "supporting_upper_strength",
                    ("upper_push", "upper_pull", "shoulder", "trunk_control", "carry"),
                    role="accessory",
                    classification="accessory_set",
                    sets=3,
                    repetitions=8,
                    effort=_rir(3),
                    rest=_rest(90),
                    source_refs=_STRENGTH_RULE_REFS,
                ),
            ),
            evidence=_evidence(
                rationale="Station support prioritizes the more demanding lower-station families while retaining general strength that transfers to running and HYROX positions.",
                refs=_STATION_RULE_REFS + _STRENGTH_RULE_REFS,
            ),
            minimum_exercises=5,
            minimum_total_sets=12,
            target_total_sets=15,
            source_refs=tuple(dict.fromkeys((WORKOUT_DOSE_POLICY_VERSION, *_STATION_RULE_REFS, *_STRENGTH_RULE_REFS))),
        ),
        "hyrox_station_technique": DoseTemplate(
            template_key="hyrox_station_technique",
            label="HYROX station technique",
            archetype_keys=("hyrox",),
            primary_stimuli=("technique", "hyrox_conditioning"),
            secondary_stimuli=("strength_endurance", "strength"),
            block_key="station_technique",
            block_kind="station_technique",
            warm_up_minutes=8.0,
            running_distance=_explicit("kilometers", 0),
            rules=_STATION_RULES,
            evidence=_evidence(
                rationale="Separate, controlled station practice keeps technique distinct from hard strength sets and continuous conditioning.",
                refs=_STATION_RULE_REFS,
            ),
            minimum_exercises=0,
            minimum_total_sets=0,
            target_total_sets=0,
            source_refs=(WORKOUT_DOSE_POLICY_VERSION, *_STATION_RULE_REFS),
        ),
        "hyrox_conditioning": DoseTemplate(
            template_key="hyrox_conditioning",
            label="Controlled run/station conditioning",
            archetype_keys=("hyrox",),
            primary_stimuli=("hyrox_conditioning", "strength_endurance"),
            secondary_stimuli=("aerobic_endurance", "power"),
            block_key="controlled_conditioning",
            block_kind="conditioning",
            warm_up_minutes=10.0,
            cool_down_minutes=5.0,
            block_rounds=_explicit("rounds", 3),
            running_distance=_explicit("kilometers", 1.5),
            rules=_CONDITIONING_RULES,
            evidence=_evidence(
                rationale="Three controlled rounds of a short run, row, and carry are an introductory transition-practice example, not a race simulation requirement.",
                refs=_CONDITIONING_RULE_REFS,
            ),
            minimum_exercises=5,
            minimum_total_sets=12,
            target_total_sets=15,
            source_refs=(WORKOUT_DOSE_POLICY_VERSION, *_CONDITIONING_RULE_REFS),
        ),
    }
)


def available_dose_templates(composition: WorkoutComposition) -> tuple[DoseTemplate, ...]:
    """List templates compatible with the composition's archetype and stimulus."""

    archetype = composition.candidate.archetype_key
    stimulus = composition.candidate.intent.primary_stimulus
    return tuple(
        template
        for template in DOSE_TEMPLATES.values()
        if archetype in template.archetype_keys
        and (stimulus is None or stimulus in template.primary_stimuli)
    )


def _template_for(composition: WorkoutComposition, template_key: str) -> DoseTemplate:
    template = DOSE_TEMPLATES.get(template_key)
    if template is None:
        raise ValueError(f"Unknown dose template: {template_key}")
    if composition.candidate.archetype_key not in template.archetype_keys:
        raise ValueError(
            f"Dose template {template_key!r} is incompatible with archetype "
            f"{composition.candidate.archetype_key!r}"
        )
    stimulus = composition.candidate.intent.primary_stimulus
    if stimulus is not None and stimulus not in template.primary_stimuli:
        raise ValueError(
            f"Dose template {template_key!r} is incompatible with primary stimulus {stimulus!r}"
        )
    return template


def _prescription_from_rule(exercise_key: str, rule: DoseTemplateRule, template: DoseTemplate) -> ExercisePrescription:
    return ExercisePrescription(
        exercise_key=exercise_key,
        role=rule.role,
        classification=rule.classification,
        sets=rule.sets,
        repetitions=rule.repetitions,
        duration=rule.duration,
        distance=rule.distance,
        effort=rule.effort,
        rest=rule.rest,
        source_refs=tuple(sorted(set((*template.source_refs, *rule.source_refs)))),
    )


def apply_dose_template(
    composition: WorkoutComposition,
    template_key: str,
) -> DoseTemplateApplication:
    """Apply one explicit evidence-qualified example to selected exercises.

    Matching is exact on the exercise definition's movement patterns.  A
    selected exercise without a reviewed rule receives an unknown prescription
    and an advisory finding; it is never assigned a quantity by name or by
    completion status.
    """

    template = _template_for(composition, template_key)
    matched_counts: dict[str, int] = {}
    items: list[ExercisePrescription] = []
    # The explicit template resolves the generic "session dose" and running
    # distance gaps from the composition preview.  Other composition unknowns
    # (for example an unresolved goal or HYROX division) remain attached.
    unknowns: set[str] = {
        unknown
        for unknown in composition.unknowns
        if unknown not in {"running_distance"}
        and not unknown.startswith("session dose (")
    }
    unknowns.add("load remains unknown")
    findings: list[ValidationFinding] = []
    for exercise in composition.exercise_definitions:
        patterns = set(exercise.movement_patterns)
        selected_rule: DoseTemplateRule | None = None
        for rule in template.rules:
            if rule.exercise_keys and exercise.exercise_key not in rule.exercise_keys:
                continue
            if not patterns & set(rule.movement_patterns):
                continue
            used = matched_counts.get(rule.rule_key, 0)
            if rule.max_matches is not None and used >= rule.max_matches:
                continue
            selected_rule = rule
            matched_counts[rule.rule_key] = used + 1
            break
        if selected_rule is None or all(
            getattr(selected_rule, field) is None
            for field in ("repetitions", "duration", "distance")
        ):
            items.append(
                ExercisePrescription(
                    exercise_key=exercise.exercise_key,
                    role="accessory",
                    classification="unknown",
                    source_refs=template.source_refs,
                )
            )
            unknowns.add(f"dose template has no complete reviewed rule: {exercise.exercise_key}")
            findings.append(
                ValidationFinding(
                    code="dose_template_rule_missing",
                    severity="blocking",
                    message=(
                        f"Template {template.template_key!r} has no complete reviewed dose rule for "
                        f"{exercise.exercise_key!r}; quantity remains unknown."
                    ),
                    source_refs=template.evidence.evidence_refs,
                )
            )
            continue
        items.append(_prescription_from_rule(exercise.exercise_key, selected_rule, template))

    blocks: list[SessionBlock] = []
    if template.warm_up_minutes is not None:
        blocks.append(
            SessionBlock(
                block_key="warm_up",
                kind="warm_up",
                duration=_explicit("minutes", template.warm_up_minutes),
                source_refs=template.source_refs,
            )
        )
    # Preserve selection/slot provenance while presenting a prescribed power
    # primer immediately after warm-up, before strength work.
    primer_keys = {
        exercise.exercise_key for exercise in composition.exercise_definitions
        if "plyometric" in exercise.movement_patterns
    }
    primers = tuple(
        item for item in items
        if template.block_kind == "main_strength"
        and item.exercise_key in primer_keys
        and item.classification == "technical_attempt"
    )
    if primers:
        blocks.append(SessionBlock(
            block_key="power_primer",
            kind="warm_up",
            items=primers,
            source_refs=template.source_refs,
        ))
    blocks.append(
        SessionBlock(
            block_key=template.block_key,
            kind=template.block_kind,
            items=tuple(item for item in items if item not in primers),
            rounds=template.block_rounds,
            running_distance=template.running_distance if template.block_kind == "conditioning" else None,
            source_refs=template.source_refs,
        )
    )
    if template.cool_down_minutes is not None:
        blocks.append(
            SessionBlock(
                block_key="cool_down",
                kind="cool_down",
                duration=_explicit("minutes", template.cool_down_minutes),
                source_refs=template.source_refs,
            )
        )
    if template.minimum_total_sets and any(
        item.sets is None or item.sets.status == "unknown" for item in items
    ):
        unknowns.add("template set total remains unknown")
    summary = summarize_session_dose(tuple(blocks), running_distance=template.running_distance)
    dose = SessionDose(
        template_key=template.template_key,
        archetype_key=composition.candidate.archetype_key,
        exercise_keys=composition.candidate.exercise_keys,
        blocks=tuple(blocks),
        running_distance=template.running_distance,
        summary=summary,
        source_refs=tuple(sorted(set((*template.source_refs, *template.evidence.evidence_refs)))),
        unknowns=tuple(sorted(unknowns)),
    )
    if len(composition.exercise_definitions) < template.minimum_exercises:
        findings.append(
            ValidationFinding(
                code="dose_template_exercise_floor_unmet",
                severity="blocking",
                message=(
                    f"Template {template.template_key!r} expects at least "
                    f"{template.minimum_exercises} exercises, but the composition has "
                    f"{len(composition.exercise_definitions)}."
                ),
                source_refs=template.evidence.evidence_refs,
            )
        )
    set_amounts = [
        item.sets for item in items
        if item.sets is not None and item.sets.status == "explicit" and item.sets.value is not None
    ]
    if len(set_amounts) == len(items):
        total_sets = sum(amount.value for amount in set_amounts if amount.value is not None)
        if total_sets < template.minimum_total_sets:
            findings.append(
                ValidationFinding(
                    code="dose_template_set_floor_unmet",
                    severity="blocking",
                    message=(
                        f"Template {template.template_key!r} expects at least "
                        f"{template.minimum_total_sets} planned sets, but the dose contains "
                        f"{total_sets:g}."
                    ),
                    source_refs=template.evidence.evidence_refs,
                )
            )
    findings.extend(validate_session_dose(dose, composition=composition))
    return DoseTemplateApplication(template=template, dose=dose, findings=tuple(findings))


__all__ = [
    "DOSE_TEMPLATES",
    "DosePolicySupport",
    "DoseTemplate",
    "DoseTemplateApplication",
    "DoseTemplateEvidence",
    "DoseTemplateRule",
    "WORKOUT_DOSE_POLICY_VERSION",
    "WorkoutDosePolicyContract",
    "apply_dose_template",
    "available_dose_templates",
]
