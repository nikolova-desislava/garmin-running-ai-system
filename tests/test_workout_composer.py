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
    assert "required slot unavailable: main_lower" in composition.unknowns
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
