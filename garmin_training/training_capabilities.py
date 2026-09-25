"""Small explicit capability registry for the existing workout libraries.

The registry is intentionally separate from user goals and calendar counting.
It connects reusable training qualities and movement capabilities to current
catalogue IDs without turning the catalogue into a new ontology or rules
engine.
"""

from __future__ import annotations

from types import MappingProxyType

from garmin_training.planning_domain import (
    Capability,
    GoalCapabilityProfile,
    MOVEMENT_CAPABILITIES,
    TRAINING_QUALITIES,
    TrainingDomain,
)


CAPABILITIES = tuple(
    Capability(key=key, label=key.replace("_", " ").title(), kind="training_quality")
    for key in sorted(TRAINING_QUALITIES)
) + tuple(
    Capability(key=key, label=key.replace("_", " ").title(), kind="movement_pattern")
    for key in sorted(MOVEMENT_CAPABILITIES)
)
_CAPABILITY_KEYS = frozenset(capability.key for capability in CAPABILITIES)


TRAINING_DOMAINS = MappingProxyType(
    {
        "running": TrainingDomain(
            key="running", label="Running", composer_key="running", counting_activity_type="run"
        ),
        "strength": TrainingDomain(
            key="strength", label="Strength", composer_key="functional_strength", counting_activity_type="strength"
        ),
        "hyrox": TrainingDomain(
            key="hyrox", label="HYROX", composer_key="functional_strength", counting_activity_type="strength"
        ),
        "dance": TrainingDomain(
            key="dance", label="Dance", composer_key="dance", counting_activity_type="dance"
        ),
        "mobility": TrainingDomain(
            key="mobility", label="Mobility", composer_key=None, counting_activity_type=None
        ),
        "prehab": TrainingDomain(
            key="prehab", label="Prehab", composer_key="functional_strength", counting_activity_type=None
        ),
        "recovery": TrainingDomain(
            key="recovery", label="Recovery", composer_key=None, counting_activity_type="recovery"
        ),
    }
)


GOAL_CAPABILITY_PROFILES = MappingProxyType(
    {
        "hyrox.performance": GoalCapabilityProfile(
            focus_key="hyrox.performance",
            required=("hyrox_conditioning", "strength_endurance"),
            useful=("aerobic_endurance", "strength", "power", "carry", "hyrox_lower_station", "hyrox_erg", "trunk_control"),
        ),
        "running.performance": GoalCapabilityProfile(
            focus_key="running.performance",
            required=("aerobic_endurance",),
            useful=("threshold", "speed", "strength", "power", "hinge", "unilateral_lower", "lower_limb_prehab"),
        ),
        "running.10k_performance": GoalCapabilityProfile(
            focus_key="running.10k_performance",
            required=("aerobic_endurance", "threshold"),
            useful=("speed", "strength", "power", "hinge", "unilateral_lower", "lower_limb_prehab"),
        ),
        "glute.hypertrophy": GoalCapabilityProfile(
            focus_key="glute.hypertrophy",
            required=("hypertrophy",),
            useful=("strength", "hip_extension", "hinge", "unilateral_lower", "glute_isolation"),
        ),
        "hip.mobility": GoalCapabilityProfile(
            focus_key="hip.mobility",
            required=("mobility",),
            useful=("lower_limb_prehab", "trunk_control"),
        ),
        "dance.participation": GoalCapabilityProfile(
            focus_key="dance.participation",
            required=(),
            useful=("recovery", "mobility", "power"),
        ),
    }
)


# These IDs already exist in the current strength/HYROX catalogue.  The
# registry exposes their capabilities without modifying the saved catalogue
# or changing the planner's current template validation.
COMPONENT_CAPABILITIES = MappingProxyType(
    {
        "plyo_primer": frozenset({"power", "plyometric"}),
        "prehab_resilience": frozenset({"mobility", "technique", "lower_limb_prehab"}),
        "lower_strength": frozenset({"strength", "bilateral_squat", "hinge", "unilateral_lower"}),
        "glute_hypertrophy": frozenset({"hypertrophy", "strength", "hip_extension", "glute_isolation", "unilateral_lower"}),
        "upper_body_strength": frozenset({"strength", "upper_push", "upper_pull"}),
        "core_carries": frozenset({"strength_endurance", "carry", "trunk_control"}),
        "hyrox_station_block": frozenset({"hyrox_conditioning", "strength_endurance", "hyrox_lower_station", "hyrox_erg", "carry"}),
        "hyrox_compromised_running": frozenset({"hyrox_conditioning", "strength_endurance", "aerobic_endurance", "threshold"}),
    }
)


TEMPLATE_CAPABILITIES = MappingProxyType(
    {
        "easy_run": frozenset({"aerobic_endurance"}),
        "long_run": frozenset({"aerobic_endurance"}),
        "tempo_run": frozenset({"aerobic_endurance", "threshold"}),
        "intervals": frozenset({"speed", "threshold"}),
        "hyrox_compromised_run": frozenset({"hyrox_conditioning", "strength_endurance", "aerobic_endurance"}),
        "lower_strength_glute": frozenset({"strength", "hypertrophy", "hinge", "unilateral_lower", "hip_extension", "glute_isolation"}),
        "full_body_hyrox_strength": frozenset({"strength", "hyrox_conditioning", "strength_endurance", "carry", "trunk_control"}),
        "upper_core_prehab": frozenset({"strength", "mobility", "lower_limb_prehab", "trunk_control"}),
        "hyrox_station_technique": frozenset({"hyrox_conditioning", "strength_endurance", "technique"}),
        "hyrox_strength_endurance": frozenset({"hyrox_conditioning", "strength_endurance", "aerobic_endurance"}),
        "rest": frozenset({"recovery", "mobility"}),
    }
)


def capability_keys() -> frozenset[str]:
    """Return all registered quality and movement capability keys."""

    return _CAPABILITY_KEYS


def get_training_domain(key: str) -> TrainingDomain | None:
    """Return a registered domain or ``None`` for an unsupported domain."""

    return TRAINING_DOMAINS.get(key)


def require_training_domain(key: str) -> TrainingDomain:
    domain = get_training_domain(key)
    if domain is None:
        raise KeyError(f"Unsupported training domain: {key}")
    return domain


def supported_goal_focus_keys() -> frozenset[str]:
    return frozenset(GOAL_CAPABILITY_PROFILES)


def goal_capability_profile(focus_key: str) -> GoalCapabilityProfile | None:
    """Return capability guidance; unknown goal focuses remain valid goals."""

    return GOAL_CAPABILITY_PROFILES.get(focus_key)


def capabilities_for_component(component_key: str) -> frozenset[str]:
    try:
        return COMPONENT_CAPABILITIES[component_key]
    except KeyError as error:
        raise KeyError(f"Unknown workout component: {component_key}") from error


def capabilities_for_template(template_id: str) -> frozenset[str]:
    try:
        return TEMPLATE_CAPABILITIES[template_id]
    except KeyError as error:
        raise KeyError(f"Unknown workout template capability mapping: {template_id}") from error


def validate_domain_keys(keys: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    """Validate domain references without changing existing activity types."""

    normalized = tuple(keys)
    unknown = sorted(set(normalized) - set(TRAINING_DOMAINS))
    if unknown:
        raise ValueError(f"Unsupported training domains: {unknown}")
    if len(normalized) != len(set(normalized)):
        raise ValueError("Training domains must not contain duplicates")
    return normalized


def validate_capability_keys(keys: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    normalized = tuple(keys)
    unknown = sorted(set(normalized) - _CAPABILITY_KEYS)
    if unknown:
        raise ValueError(f"Unsupported capability keys: {unknown}")
    if len(normalized) != len(set(normalized)):
        raise ValueError("Capability keys must not contain duplicates")
    return normalized


__all__ = [
    "CAPABILITIES",
    "COMPONENT_CAPABILITIES",
    "GOAL_CAPABILITY_PROFILES",
    "TEMPLATE_CAPABILITIES",
    "TRAINING_DOMAINS",
    "capabilities_for_component",
    "capabilities_for_template",
    "capability_keys",
    "get_training_domain",
    "goal_capability_profile",
    "require_training_domain",
    "supported_goal_focus_keys",
    "validate_capability_keys",
    "validate_domain_keys",
]
