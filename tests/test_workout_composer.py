from __future__ import annotations

import pytest

from garmin_training.planning_domain import SessionIntent
from garmin_training.workout_architecture import default_exercise_catalog
from garmin_training.workout_composer import (
    WorkoutCompositionRequest,
    compose_workout,
)


def intent(**updates) -> SessionIntent:
    values = {
        "purpose": "Build lower-body strength",
        "primary_quality": "strength",
        "primary_stimulus": "strength",
        "body_focus": "lower_body",
    }
    values.update(updates)
    return SessionIntent(**values)


def test_composer_selects_goal_compatible_archetype_exact_exercises_and_policy_review():
    composition = compose_workout(
        WorkoutCompositionRequest(
            intent=intent(),
            goal_focus="glute.hypertrophy",
            requested_modifier_keys=("unilateral",),
            preferred_exercise_keys=("romanian_deadlift",),
        )
    )

    assert composition.candidate.archetype_key == "lower_body"
    assert composition.candidate.modifier_keys == ("unilateral",)
    assert composition.candidate.exercise_keys[0] == "romanian_deadlift"
    assert tuple(exercise.exercise_key for exercise in composition.exercise_definitions) == composition.candidate.exercise_keys
    assert composition.policy_review.goal_mapping is not None
    assert "session dose" in " ".join(composition.unknowns)
    assert not any(finding.severity == "blocking" for finding in composition.policy_review.findings)
    assert composition.model_dump(mode="json")["policy_review"]["archetype_policy"]["evidence"]["evidence_refs"]


def test_composer_uses_hyrox_goal_and_can_omit_optional_strength_slots():
    composition = compose_workout(
        WorkoutCompositionRequest(
            intent=SessionIntent(
                purpose="Practice a HYROX station",
                primary_quality="hyrox_conditioning",
                primary_stimulus="hyrox_conditioning",
                body_focus="full_body",
            ),
            goal_focus="hyrox.performance",
            preferred_exercise_keys=("sled_push_pull",),
            include_optional_slots=False,
            available_equipment=("sled",),
        )
    )

    assert composition.candidate.archetype_key == "hyrox"
    assert composition.candidate.exercise_keys == ("sled_push_pull",)
    assert any("optional slot omitted" in reason for reason in composition.selection_reasons)
    assert not any(finding.severity == "blocking" for finding in composition.policy_review.findings)


def test_composer_does_not_infer_modifiers_from_stimulus():
    composition = compose_workout(
        WorkoutCompositionRequest(
            intent=intent(primary_stimulus="power", primary_quality="power"),
            preferred_archetype_key="lower_body",
            include_optional_slots=False,
        )
    )

    assert composition.candidate.modifier_keys == ()
    assert any("no modifier was inferred" in reason for reason in composition.selection_reasons)


def test_composer_reports_required_slot_when_equipment_makes_it_unavailable():
    catalog = default_exercise_catalog()
    restricted_catalog = {"calf_raise": catalog["calf_raise"]}
    composition = compose_workout(
        WorkoutCompositionRequest(
            intent=intent(),
            include_optional_slots=False,
            available_equipment=("bodyweight",),
        ),
        exercise_catalog=restricted_catalog,
    )

    assert composition.candidate.exercise_keys == ()
    assert "required slot unavailable: lower_hinge" in composition.unknowns
    assert any(
        finding.code == "required_slot_unfilled" and finding.severity == "blocking"
        for finding in composition.policy_review.findings
    )


def test_composer_rejects_an_explicitly_incompatible_archetype():
    with pytest.raises(ValueError, match="incompatible"):
        compose_workout(
            WorkoutCompositionRequest(
                intent=intent(),
                preferred_archetype_key="upper_body",
            )
        )


def test_lower_blueprint_covers_hinge_knee_dominant_and_hip_extension():
    composition = compose_workout(
        WorkoutCompositionRequest(
            intent=intent(),
            preferred_archetype_key="lower_body",
            minimum_exercises=5,
        )
    )

    catalog = {item.exercise_key: item for item in composition.exercise_definitions}
    assert composition.candidate.blueprint_key == "lower_strength"
    assert any("hinge" in item.movement_patterns for item in catalog.values())
    assert any("knee_dominant" in item.movement_patterns for item in catalog.values())
    assert any("hip_extension" in item.movement_patterns for item in catalog.values())
    assert "single_leg_romanian_deadlift" not in catalog


def test_upper_blueprint_has_pull_push_shoulder_and_core_anchors():
    composition = compose_workout(
        WorkoutCompositionRequest(
            intent=SessionIntent(
                purpose="Build upper-body strength",
                primary_quality="strength",
                primary_stimulus="strength",
                body_focus="upper_body",
            ),
            preferred_archetype_key="upper_body",
            minimum_exercises=4,
        )
    )

    patterns = {
        pattern
        for item in composition.exercise_definitions
        for pattern in item.movement_patterns
    }
    assert composition.candidate.blueprint_key == "upper_strength"
    assert {"upper_pull", "upper_push", "shoulder", "trunk_control"} <= patterns


def test_catalog_exposes_roles_and_muscle_tags_for_composition():
    catalog = default_exercise_catalog()

    assert "prehab" in catalog["controlled_step_down"].exercise_roles
    assert "quadriceps" in catalog["controlled_step_down"].primary_muscles
    assert "knee" not in catalog["controlled_step_down"].muscle_tags
    assert "shoulder" in catalog["overhead_press"].movement_patterns
    assert "shoulders" in catalog["overhead_press"].muscle_tags


def test_rotation_changes_one_lower_slot_while_preserving_blueprint_anchors():
    baseline = compose_workout(
        WorkoutCompositionRequest(
            intent=intent(),
            preferred_archetype_key="lower_body",
            minimum_exercises=5,
        )
    )
    rotated = compose_workout(
        WorkoutCompositionRequest(
            intent=intent(),
            preferred_archetype_key="lower_body",
            minimum_exercises=5,
            rotation_index=1,
            rotation_slots=("lower_knee_dominant",),
        )
    )

    assert baseline.candidate.exercise_keys[:3] == (
        "romanian_deadlift", "goblet_squat", "hip_thrust",
    )
    assert rotated.candidate.exercise_keys[:3] == (
        "romanian_deadlift", "bulgarian_split_squat", "hip_thrust",
    )
    assert rotated.candidate.rotation_index == 1
    assert rotated.candidate.rotation_slots == ("lower_knee_dominant",)
    assert any("rotation index 1" in reason for reason in rotated.selection_reasons)


def test_hyrox_rotation_keeps_primary_station_and_changes_secondary_station():
    baseline = compose_workout(
        WorkoutCompositionRequest(
            intent=SessionIntent(
                purpose="Practice HYROX stations",
                primary_quality="hyrox_conditioning",
                primary_stimulus="hyrox_conditioning",
                body_focus="full_body",
            ),
            preferred_archetype_key="hyrox",
            blueprint_key="hyrox_strength_station",
            minimum_exercises=5,
        )
    )
    rotated = compose_workout(
        WorkoutCompositionRequest(
            intent=SessionIntent(
                purpose="Practice HYROX stations",
                primary_quality="hyrox_conditioning",
                primary_stimulus="hyrox_conditioning",
                body_focus="full_body",
            ),
            preferred_archetype_key="hyrox",
            blueprint_key="hyrox_strength_station",
            minimum_exercises=5,
            rotation_index=1,
            rotation_slots=("hyrox_station",),
        )
    )

    assert baseline.candidate.exercise_keys[:2] == ("sled_push_pull", "wall_balls")
    assert rotated.candidate.exercise_keys[:2] == ("sled_push_pull", "walking_lunge")
    assert rotated.candidate.exercise_keys[0] == baseline.candidate.exercise_keys[0]
