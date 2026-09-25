from datetime import date
from uuid import uuid4

import pytest
from pydantic import ValidationError

from garmin_training.planning_domain import (
    BlockIntent,
    CompositionBudget,
    Constraint,
    Goal,
    GoalContribution,
    GoalSet,
    PlanningHorizon,
    Preference,
    QuantitativeTarget,
    SessionIntent,
    TrainingPhase,
)
from garmin_training.training_capabilities import (
    COMPONENT_CAPABILITIES,
    TEMPLATE_CAPABILITIES,
    capabilities_for_component,
    capabilities_for_template,
    get_training_domain,
    goal_capability_profile,
    require_training_domain,
    supported_goal_focus_keys,
    validate_capability_keys,
    validate_domain_keys,
)
from garmin_training.workout_library import load_workout_libraries


def goal(*, priority=1, focus_key="hyrox.performance", target=None, goal_id=None):
    return Goal(
        id=goal_id or uuid4(),
        title="Example goal",
        focus_key=focus_key,
        intent="prepare",
        priority=priority,
        target=target,
    )


def test_quantitative_target_is_optional_and_supports_generic_units():
    target = QuantitativeTarget(metric="10k_time", comparison="lt", value=3000, unit="seconds")
    assert goal(target=target).target == target
    assert goal().target is None


def test_goal_trims_text_and_allows_qualitative_unknown_focus():
    value = goal(focus_key="  future.sport_outcome  ")
    assert value.focus_key == "future.sport_outcome"
    assert goal_capability_profile(value.focus_key) is None


def test_goal_set_requires_explicit_active_priority_order():
    first = goal(priority=1)
    second = goal(priority=2, focus_key="running.performance")
    assert GoalSet(goals=(first, second)).goals == (first, second)

    with pytest.raises(ValidationError, match="ordered by ascending priority"):
        GoalSet(goals=(second, first))

    with pytest.raises(ValidationError, match="unique priorities"):
        GoalSet(goals=(first, goal(priority=1, focus_key="glute.hypertrophy")))

    with pytest.raises(ValidationError, match="contiguous priorities"):
        GoalSet(goals=(first, goal(priority=3, focus_key="glute.hypertrophy")))


def test_training_domains_preserve_existing_counting_semantics():
    hyrox = get_training_domain("hyrox")
    mobility = get_training_domain("mobility")
    assert hyrox is not None and hyrox.counting_activity_type == "strength"
    assert mobility is not None and mobility.counting_activity_type is None
    assert validate_domain_keys(("strength", "hyrox", "mobility")) == ("strength", "hyrox", "mobility")
    with pytest.raises(ValueError, match="Unsupported training domains"):
        validate_domain_keys(("cycling",))
    with pytest.raises(KeyError, match="Unsupported training domain"):
        require_training_domain("cycling")


def test_capability_registry_has_goal_profiles_and_existing_catalogue_ids():
    assert "hyrox.performance" in supported_goal_focus_keys()
    profile = goal_capability_profile("glute.hypertrophy")
    assert profile is not None
    assert "hypertrophy" in profile.required
    assert "hypertrophy" in capabilities_for_component("glute_hypertrophy")
    assert "hyrox_conditioning" in capabilities_for_template("full_body_hyrox_strength")
    assert validate_capability_keys(("hypertrophy", "glute_isolation")) == (
        "hypertrophy",
        "glute_isolation",
    )
    with pytest.raises(ValueError, match="Unsupported capability keys"):
        validate_capability_keys(("made_up_quality",))


def test_capability_mappings_reference_current_catalogue_ids():
    libraries = load_workout_libraries()
    component_ids = {item["id"] for item in libraries["strength_hyrox_workouts"]["components"]}
    template_ids = {
        item["id"] for item in libraries["strength_hyrox_workouts"]["session_templates"]
    } | {item["id"] for item in libraries["running_workouts"]["workouts"]}
    template_ids.add("rest")
    assert set(COMPONENT_CAPABILITIES) <= component_ids
    assert set(TEMPLATE_CAPABILITIES) <= template_ids


def test_session_intent_serializes_anchor_and_multi_domain_values():
    goal_id = uuid4()
    intent = SessionIntent(
        purpose="Develop HYROX station strength endurance",
        anchor_goal_id=goal_id,
        domains=("strength", "hyrox"),
        primary_quality="strength_endurance",
        secondary_qualities=("strength",),
        blocks=(
            BlockIntent(component_key="full_body_hyrox_strength", role="required"),
            BlockIntent(component_key="glute_hypertrophy", role="optional", slot="accessory"),
        ),
        composition_budget=CompositionBudget(
            duration_cap_min=60,
            lower_body_load_ceiling="medium_to_high",
            hard_working_sets_cap=20,
        ),
    )
    payload = intent.model_dump(mode="json")
    assert payload["anchor_goal_id"] == str(goal_id)
    assert payload["domains"] == ["strength", "hyrox"]
    assert "supporting_goal_id" not in payload["blocks"][1]


def test_session_intent_rejects_duplicate_domain_quality_or_block_keys():
    with pytest.raises(ValidationError, match="domains must not contain duplicates"):
        SessionIntent(
            purpose="Test",
            domains=("strength", "strength"),
            primary_quality="strength",
        )
    with pytest.raises(ValidationError, match="blocks must have unique"):
        SessionIntent(
            purpose="Test",
            primary_quality="strength",
            blocks=(BlockIntent(component_key="core_carries"), BlockIntent(component_key="core_carries")),
        )


def test_block_intent_has_no_goal_contribution_claim():
    block = BlockIntent(component_key="glute_hypertrophy", role="optional")
    assert set(block.model_dump()) == {"component_key", "role", "slot"}
    with pytest.raises(ValidationError):
        BlockIntent(component_key="glute_hypertrophy", supporting_goal_id=str(uuid4()))


def test_goal_contribution_uses_only_categorical_levels():
    contribution = GoalContribution(goal_id=uuid4(), level="secondary", basis_refs=("component:glute_hypertrophy",))
    assert contribution.level == "secondary"
    with pytest.raises(ValidationError):
        GoalContribution(goal_id=uuid4(), level="0.8")


def test_horizon_phase_constraint_and_preference_are_serializable():
    horizon = PlanningHorizon(
        start=date(2026, 9, 28), end=date(2026, 10, 4), as_of=date(2026, 9, 25),
        phase=TrainingPhase(kind="build"),
    )
    constraint = Constraint(
        kind="exact_target", source_ref="weekly-target:2026-09-28", scope="week",
        field="run_days", value=3,
    )
    preference = Preference(kind="exercise", subject="single_leg_romanian_deadlift", stance="prefer")
    assert horizon.phase.kind == "build"
    assert constraint.model_dump(mode="json")["value"] == 3
    assert preference.stance == "prefer"


def test_horizon_rejects_reversed_dates():
    with pytest.raises(ValidationError, match="must not follow"):
        PlanningHorizon(start=date(2026, 10, 4), end=date(2026, 9, 28), as_of=date(2026, 9, 25))
