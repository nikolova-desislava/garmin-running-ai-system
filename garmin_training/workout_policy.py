"""Evidence-qualified policy metadata for the workout architecture.

The contracts in :mod:`workout_architecture` describe what a session can be.
This module records why the initial broad demand assumptions and goal mappings
exist, what they do *not* establish, and how to review a candidate against them.
It remains a pure, read-only policy layer: it does not generate workouts,
change calendar targets, or call the production planner.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Literal, Mapping

from garmin_training.planning_domain import (
    DomainContract,
    NonEmptyText,
    StimulusKey,
)
from garmin_training.workout_architecture import (
    DemandAdjustment,
    DemandVector,
    ExerciseDefinition,
    ModifierKey,
    SessionDemandProfile,
    ValidationFinding,
    WORKOUT_ARCHETYPES,
    WORKOUT_MODIFIERS,
    WorkoutArchetypeDefinition,
    WorkoutCandidate,
    WorkoutModifierDefinition,
    calculate_session_demand,
    validate_workout_candidate,
)


WORKOUT_POLICY_ID = "workout-composition-policy-v1"
PolicySupport = Literal["evidence_principle", "application_heuristic", "not_established"]


class WorkoutPolicyContract(DomainContract):
    """Strict, serializable contracts for reviewable policy decisions."""


class PolicyEvidence(WorkoutPolicyContract):
    """Evidence boundary attached to a policy rather than a generic claim."""

    support: PolicySupport
    rationale: NonEmptyText
    evidence_refs: tuple[NonEmptyText, ...]
    limitations: tuple[NonEmptyText, ...]

    @staticmethod
    def _unique(values: tuple[str, ...], field_name: str) -> None:
        if len(values) != len(set(values)):
            raise ValueError(f"{field_name} must not contain duplicates")

    def model_post_init(self, __context: object) -> None:
        self._unique(self.evidence_refs, "evidence_refs")
        self._unique(self.limitations, "limitations")


class ArchetypeDemandPolicy(WorkoutPolicyContract):
    """One broad demand profile with its evidence and uncertainty boundary."""

    policy_id: NonEmptyText = WORKOUT_POLICY_ID
    archetype_key: NonEmptyText
    demand: DemandVector
    evidence: PolicyEvidence
    unknowns: tuple[NonEmptyText, ...] = ()


class ModifierDemandPolicy(WorkoutPolicyContract):
    """A purposeful modifier adjustment, never an independent prescription."""

    policy_id: NonEmptyText = WORKOUT_POLICY_ID
    modifier_key: ModifierKey
    adjustment: DemandAdjustment
    evidence: PolicyEvidence
    unknowns: tuple[NonEmptyText, ...] = ()


class GoalStimulusMapping(WorkoutPolicyContract):
    """Reviewable goal-to-stimulus guidance for future intent selection."""

    goal_focus: NonEmptyText
    primary_stimuli: tuple[StimulusKey, ...]
    secondary_stimuli: tuple[StimulusKey, ...] = ()
    preferred_archetypes: tuple[NonEmptyText, ...] = ()
    evidence: PolicyEvidence
    unknowns: tuple[NonEmptyText, ...] = ()

    @staticmethod
    def _check_unique(values: tuple[str, ...], field_name: str) -> None:
        if len(values) != len(set(values)):
            raise ValueError(f"{field_name} must not contain duplicates")

    def model_post_init(self, __context: object) -> None:
        self._check_unique(self.primary_stimuli, "primary_stimuli")
        self._check_unique(self.secondary_stimuli, "secondary_stimuli")
        self._check_unique(self.preferred_archetypes, "preferred_archetypes")
        if set(self.primary_stimuli) & set(self.secondary_stimuli):
            raise ValueError("A goal stimulus cannot be both primary and secondary")


class WorkoutPolicyReview(WorkoutPolicyContract):
    """Pure review output joining architecture findings to policy provenance."""

    candidate: WorkoutCandidate
    demand_profile: SessionDemandProfile
    archetype_policy: ArchetypeDemandPolicy
    modifier_policies: tuple[ModifierDemandPolicy, ...] = ()
    goal_mapping: GoalStimulusMapping | None = None
    findings: tuple[ValidationFinding, ...] = ()
    policy_refs: tuple[NonEmptyText, ...] = ()
    unknowns: tuple[NonEmptyText, ...] = ()


def _evidence(
    *,
    support: PolicySupport,
    rationale: str,
    refs: tuple[str, ...],
    limitations: tuple[str, ...],
) -> PolicyEvidence:
    return PolicyEvidence(
        support=support,
        rationale=rationale,
        evidence_refs=refs,
        limitations=limitations,
    )


_GENERAL_LIMITATIONS = (
    "Broad demand bands describe session shape; they are not a calibrated fatigue score.",
    "The evidence does not establish an optimal personal weekly dose or safe maximum.",
)
_STRENGTH_EVIDENCE = _evidence(
    support="evidence_principle",
    rationale="Resistance-training methods support distinct strength, hypertrophy, and power purposes; exercise choice and dose remain contextual.",
    refs=(
        "docs/workout_composition_evidence.md#w03--general-resistance-training",
        "docs/training_policy_evidence.md#e10--strength-and-plyometrics-supporting-running",
    ),
    limitations=_GENERAL_LIMITATIONS + (
        "General resistance evidence does not validate a fixed hybrid workout or minimum set quota.",
    ),
)
_HYROX_EVIDENCE = _evidence(
    support="evidence_principle",
    rationale="HYROX race structure and observational work justify distinguishing station technique, strength support, and conditioning while treating their doses as reviewable heuristics.",
    refs=(
        "docs/workout_composition_evidence.md#w04--hyrox-rules-are-not-training-doses",
        "docs/workout_composition_evidence.md#w05--hyrox-race-demands-newer-observational-evidence",
        "docs/workout_composition_evidence.md#w06--hyrox-health-monitoring",
        "docs/training_policy_evidence.md#e09--hyrox-demands-not-an-optimal-training-programme",
    ),
    limitations=_GENERAL_LIMITATIONS + (
        "HYROX research does not establish the best gym exercise combination, frequency, or individual race prescription.",
    ),
)
_RUNNING_EVIDENCE = _evidence(
    support="evidence_principle",
    rationale="Interval and endurance families are useful training purposes, but research does not establish one universal rotation for a hybrid athlete.",
    refs=(
        "docs/workout_composition_evidence.md#w01--running-interval-training",
        "docs/workout_composition_evidence.md#w02--hiit-frequency-not-a-hybrid-training-quota",
        "docs/training_policy_evidence.md#e01--running-intensity-distribution",
    ),
    limitations=_GENERAL_LIMITATIONS + (
        "The reviewed studies do not validate a mandatory hard-running frequency alongside strength, HYROX, and dance.",
    ),
)
_DANCE_EVIDENCE = _evidence(
    support="evidence_principle",
    rationale="Dance conditioning should account for the actual class demands rather than assume that every class is recovery or that one generic routine transfers across styles.",
    refs=(
        "docs/workout_composition_evidence.md#w08--dance-conditioning",
        "docs/training_policy_evidence.md#e11--dance-conditioning",
    ),
    limitations=_GENERAL_LIMITATIONS + (
        "Style-specific exercise selection, dose, and injury-prevention transfer remain unresolved.",
    ),
)
_HEURISTIC_LIMITATIONS = _GENERAL_LIMITATIONS + (
    "This mapping is an application heuristic, not a tested goal-to-exercise effect size.",
)


def _archetype_policy(
    key: str,
    evidence: PolicyEvidence,
    *,
    unknowns: tuple[str, ...] = (),
) -> ArchetypeDemandPolicy:
    archetype = WORKOUT_ARCHETYPES[key]
    return ArchetypeDemandPolicy(
        archetype_key=key,
        demand=archetype.base_demand,
        evidence=evidence,
        unknowns=unknowns,
    )


ARCHETYPE_DEMAND_POLICIES: Mapping[str, ArchetypeDemandPolicy] = MappingProxyType(
    {
        "lower_body": _archetype_policy("lower_body", _STRENGTH_EVIDENCE),
        "upper_body": _archetype_policy("upper_body", _STRENGTH_EVIDENCE),
        "full_body": _archetype_policy(
            "full_body",
            _STRENGTH_EVIDENCE,
            unknowns=("combined full-body dose depends on exercise selection and surrounding training",),
        ),
        "hyrox": _archetype_policy("hyrox", _HYROX_EVIDENCE),
        "running_quality": _archetype_policy("running_quality", _RUNNING_EVIDENCE),
        "running_endurance": _archetype_policy("running_endurance", _RUNNING_EVIDENCE),
        "mobility_recovery": _archetype_policy(
            "mobility_recovery",
            _DANCE_EVIDENCE,
            unknowns=("mobility/recovery response and actual class demand remain individual",),
        ),
    }
)


def _modifier_policy(
    key: ModifierKey,
    evidence: PolicyEvidence,
    *,
    unknowns: tuple[str, ...] = (),
) -> ModifierDemandPolicy:
    return ModifierDemandPolicy(
        modifier_key=key,
        adjustment=WORKOUT_MODIFIERS[key].demand_adjustment,
        evidence=evidence,
        unknowns=unknowns,
    )


_PLYOMETRIC_EVIDENCE = _evidence(
    support="evidence_principle",
    rationale="Strength and plyometric methods can support running economy in studied programmes; placement and dose require familiarity and response review.",
    refs=(
        "docs/training_policy_evidence.md#e10--strength-and-plyometrics-supporting-running",
        "docs/workout_composition_audit.md#c3--gym-support-for-running-without-accessory-overload",
    ),
    limitations=_HEURISTIC_LIMITATIONS + (
        "The evidence does not validate an isolated jump dose or require plyometrics for every athlete.",
    ),
)
_HYBRID_OVERLAP_EVIDENCE = _evidence(
    support="evidence_principle",
    rationale="Concurrent-training findings support reviewing overlap and session spacing instead of assuming that all combined work is incompatible or free of fatigue.",
    refs=(
        "docs/training_policy_evidence.md#e08--concurrent-strength-and-endurance-training",
        "docs/workout_composition_audit.md#c5--connect-this-to-multiweek-planning-next",
    ),
    limitations=_HEURISTIC_LIMITATIONS,
)


MODIFIER_DEMAND_POLICIES: Mapping[ModifierKey, ModifierDemandPolicy] = MappingProxyType(
    {
        "plyometric": _modifier_policy("plyometric", _PLYOMETRIC_EVIDENCE),
        "unilateral": _modifier_policy(
            "unilateral",
            _evidence(
                support="application_heuristic",
                rationale="Unilateral movement is a deliberate movement-pattern choice for lower-body and control work, not a proven universal requirement.",
                refs=("docs/workout_composition_audit.md#c3--gym-support-for-running-without-accessory-overload",),
                limitations=_HEURISTIC_LIMITATIONS,
            ),
        ),
        "heavy_strength": _modifier_policy("heavy_strength", _STRENGTH_EVIDENCE),
        "technical": _modifier_policy("technical", _HYROX_EVIDENCE),
        "compromised_running": _modifier_policy("compromised_running", _HYROX_EVIDENCE),
        "low_leg_fatigue": _modifier_policy("low_leg_fatigue", _HYBRID_OVERLAP_EVIDENCE),
    }
)


def _goal_mapping(
    goal_focus: str,
    primary: tuple[StimulusKey, ...],
    secondary: tuple[StimulusKey, ...],
    archetypes: tuple[str, ...],
    evidence: PolicyEvidence,
    *,
    unknowns: tuple[str, ...] = (),
) -> GoalStimulusMapping:
    return GoalStimulusMapping(
        goal_focus=goal_focus,
        primary_stimuli=primary,
        secondary_stimuli=secondary,
        preferred_archetypes=archetypes,
        evidence=evidence,
        unknowns=unknowns,
    )


GOAL_STIMULUS_MAPPINGS: Mapping[str, GoalStimulusMapping] = MappingProxyType(
    {
        "running.performance": _goal_mapping(
            "running.performance",
            ("aerobic_endurance",),
            ("threshold", "speed"),
            ("running_endurance", "running_quality"),
            _RUNNING_EVIDENCE,
        ),
        "running.10k_performance": _goal_mapping(
            "running.10k_performance",
            ("aerobic_endurance",),
            ("threshold", "speed"),
            ("running_endurance", "running_quality"),
            _RUNNING_EVIDENCE,
        ),
        "hyrox.performance": _goal_mapping(
            "hyrox.performance",
            ("hyrox_conditioning",),
            ("strength_endurance", "aerobic_endurance", "power"),
            ("hyrox", "full_body", "running_quality"),
            _HYROX_EVIDENCE,
            unknowns=("event division, equipment, and actual station exposure must be confirmed",),
        ),
        "glute.hypertrophy": _goal_mapping(
            "glute.hypertrophy",
            ("hypertrophy",),
            ("strength",),
            ("lower_body", "full_body"),
            _STRENGTH_EVIDENCE,
        ),
        "hip.mobility": _goal_mapping(
            "hip.mobility",
            ("mobility",),
            ("technique",),
            ("mobility_recovery",),
            _evidence(
                support="application_heuristic",
                rationale="Mobility is kept as an explicit intent rather than inferred from ordinary strength or dance work.",
                refs=("docs/workout_composition_audit.md#c4--dance-is-training-not-automatically-recovery",),
                limitations=_HEURISTIC_LIMITATIONS,
            ),
        ),
        "dance.participation": _goal_mapping(
            "dance.participation",
            ("technique",),
            ("power", "mobility"),
            ("mobility_recovery", "full_body", "lower_body"),
            _DANCE_EVIDENCE,
            unknowns=("dance style and class demands must come from the saved profile or commitment",),
        ),
    }
)


def goal_stimulus_mapping(goal_focus: str) -> GoalStimulusMapping | None:
    """Return explicit guidance; unknown goal focuses remain unresolved."""

    return GOAL_STIMULUS_MAPPINGS.get(goal_focus)


def _policy_archetypes() -> Mapping[str, WorkoutArchetypeDefinition]:
    """Overlay reviewed policy metadata without mutating the architecture catalog."""

    return MappingProxyType(
        {
            key: archetype.model_copy(
                update={
                    "base_demand": policy.demand,
                    "policy_id": policy.policy_id,
                    "evidence_refs": policy.evidence.evidence_refs,
                }
            )
            for key, archetype in WORKOUT_ARCHETYPES.items()
            for policy in (ARCHETYPE_DEMAND_POLICIES[key],)
        }
    )


def _policy_modifiers() -> Mapping[ModifierKey, WorkoutModifierDefinition]:
    return MappingProxyType(
        {
            key: modifier.model_copy(
                update={
                    "demand_adjustment": policy.adjustment,
                    "source_refs": policy.evidence.evidence_refs,
                }
            )
            for key, modifier in WORKOUT_MODIFIERS.items()
            for policy in (MODIFIER_DEMAND_POLICIES[key],)
        }
    )


def review_workout_candidate(
    candidate: WorkoutCandidate,
    *,
    goal_focus: str | None = None,
    exercises: Mapping[str, ExerciseDefinition] | None = None,
) -> WorkoutPolicyReview:
    """Evaluate one candidate with evidence and uncertainty attached."""

    archetype_policy = ARCHETYPE_DEMAND_POLICIES.get(candidate.archetype_key)
    if archetype_policy is None:
        raise ValueError(f"No demand policy exists for archetype: {candidate.archetype_key}")

    modifier_policies = tuple(MODIFIER_DEMAND_POLICIES[key] for key in candidate.modifier_keys)
    archetypes = _policy_archetypes()
    modifiers = _policy_modifiers()
    demand_profile = calculate_session_demand(
        candidate,
        archetypes=archetypes,
        modifiers=modifiers,
        exercises=exercises,
    )
    findings = list(
        validate_workout_candidate(
            candidate,
            archetypes=archetypes,
            modifiers=modifiers,
            exercises=exercises,
        )
    )
    mapping = goal_stimulus_mapping(goal_focus) if goal_focus else None
    if goal_focus and mapping is None:
        findings.append(
            ValidationFinding(
                code="goal_mapping_unavailable",
                severity="advisory",
                message=f"No reviewed stimulus mapping exists for goal {goal_focus!r}.",
            )
        )
    if mapping and candidate.archetype_key not in mapping.preferred_archetypes:
        findings.append(
            ValidationFinding(
                code="goal_archetype_review",
                severity="advisory",
                message=(
                    f"Archetype {candidate.archetype_key!r} is not one of the reviewed "
                    f"archetypes for goal {mapping.goal_focus!r}."
                ),
                source_refs=mapping.evidence.evidence_refs,
            )
        )
    if mapping and candidate.intent.primary_stimulus:
        if candidate.intent.primary_stimulus not in mapping.primary_stimuli + mapping.secondary_stimuli:
            findings.append(
                ValidationFinding(
                    code="goal_stimulus_review",
                    severity="advisory",
                    message=(
                        f"Primary stimulus {candidate.intent.primary_stimulus!r} is outside the "
                        f"reviewed mapping for goal {mapping.goal_focus!r}."
                    ),
                    source_refs=mapping.evidence.evidence_refs,
                )
            )
    policy_refs = {archetype_policy.policy_id, *archetype_policy.evidence.evidence_refs}
    unknowns = set(archetype_policy.unknowns) | set(demand_profile.unknowns)
    for policy in modifier_policies:
        policy_refs.add(policy.policy_id)
        policy_refs.update(policy.evidence.evidence_refs)
        unknowns.update(policy.unknowns)
    if mapping:
        policy_refs.update(mapping.evidence.evidence_refs)
        unknowns.update(mapping.unknowns)
    return WorkoutPolicyReview(
        candidate=candidate,
        demand_profile=demand_profile,
        archetype_policy=archetype_policy,
        modifier_policies=modifier_policies,
        goal_mapping=mapping,
        findings=tuple(findings),
        policy_refs=tuple(sorted(policy_refs)),
        unknowns=tuple(sorted(unknowns)),
    )


__all__ = [
    "ARCHETYPE_DEMAND_POLICIES",
    "GOAL_STIMULUS_MAPPINGS",
    "MODIFIER_DEMAND_POLICIES",
    "PolicyEvidence",
    "PolicySupport",
    "ArchetypeDemandPolicy",
    "GoalStimulusMapping",
    "ModifierDemandPolicy",
    "WORKOUT_POLICY_ID",
    "WorkoutPolicyContract",
    "WorkoutPolicyReview",
    "goal_stimulus_mapping",
    "review_workout_candidate",
]
