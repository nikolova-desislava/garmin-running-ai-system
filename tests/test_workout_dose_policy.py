from __future__ import annotations

import pytest

from garmin_training.planning_domain import SessionIntent
from garmin_training.workout_composer import WorkoutCompositionRequest, compose_workout
from garmin_training.workout_dose_policy import (
    DOSE_TEMPLATES,
    apply_dose_template,
    available_dose_templates,
)


def lower_strength_composition():
    return compose_workout(
        WorkoutCompositionRequest(
            intent=SessionIntent(
                purpose="Support lower-body strength",
                primary_quality="strength",
                primary_stimulus="strength",
                body_focus="lower_body",
            ),
            preferred_archetype_key="lower_body",
            minimum_exercises=5,
        )
    )


def hyrox_composition():
    return compose_workout(
        WorkoutCompositionRequest(
            intent=SessionIntent(
                purpose="Practice a controlled HYROX session",
                primary_quality="hyrox_conditioning",
                primary_stimulus="hyrox_conditioning",
                body_focus="full_body",
            ),
            goal_focus="hyrox.performance",
            preferred_archetype_key="hyrox",
            preferred_exercise_keys=("row_erg", "farmer_carry"),
        )
    )


def test_templates_are_provenance_carrying_heuristics_not_unsupported_claims():
    assert set(DOSE_TEMPLATES) == {
        "strength_support",
        "upper_body_strength",
        "full_body_hybrid_strength",
        "hyrox_station_support",
        "hyrox_station_technique",
        "hyrox_conditioning",
    }
    for template in DOSE_TEMPLATES.values():
        assert template.evidence.support == "application_heuristic"
        assert template.evidence.evidence_refs
        assert template.evidence.limitations
        assert template.model_dump(mode="json")["evidence"]["evidence_refs"]


def test_strength_template_sets_explicit_examples_but_keeps_load_unknown():
    application = apply_dose_template(lower_strength_composition(), "strength_support")
    dose = application.dose

    assert dose.template_key == "strength_support"
    assert dose.blocks[0].duration is not None
    assert dose.blocks[0].duration.value == 10.0
    assert dose.summary.hard_working_sets.value == 3.0
    assert dose.summary.accessory_sets.value is not None
    assert "load remains unknown" in dose.unknowns
    assert not any(finding.code == "dose_quantity_unknown" for finding in application.findings)
    assert dose.running_distance.status == "explicit"
    assert dose.running_distance.value == 0.0


def test_station_and_conditioning_templates_keep_purposes_separate():
    composition = hyrox_composition()
    assert {template.template_key for template in available_dose_templates(composition)} == {
        "full_body_hybrid_strength",
        "hyrox_station_support",
        "hyrox_station_technique",
        "hyrox_conditioning",
    }

    station = apply_dose_template(composition, "hyrox_station_technique").dose
    assert station.summary.technical_attempts.value == 6.0
    assert station.summary.circuit_rounds.value == 0.0
    assert station.running_distance.value == 0.0

    conditioning = apply_dose_template(composition, "hyrox_conditioning").dose
    assert conditioning.summary.circuit_rounds.value == 3.0
    assert conditioning.running_distance.value == 1.5
    assert conditioning.blocks[1].running_distance is not None
    assert conditioning.blocks[1].running_distance.value == 1.5


def test_station_support_template_has_a_reviewed_sled_distance_without_load():
    composition = compose_workout(
        WorkoutCompositionRequest(
            intent=SessionIntent(
                purpose="Practice a HYROX station",
                primary_quality="hyrox_conditioning",
                primary_stimulus="hyrox_conditioning",
                body_focus="full_body",
            ),
            preferred_archetype_key="hyrox",
            preferred_exercise_keys=("sled_push_pull",),
            available_equipment=("sled",),
            include_optional_slots=False,
        )
    )
    application = apply_dose_template(composition, "hyrox_station_technique")

    item = application.dose.blocks[1].items[0]
    assert item.exercise_key == "sled_push_pull"
    assert item.classification == "technical_attempt"
    assert item.sets is not None and item.sets.value == 3
    assert item.distance is not None and item.distance.value == 20
    assert item.load is None
    assert not any(finding.code == "dose_template_rule_missing" for finding in application.findings)


def test_template_requires_explicit_compatible_choice():
    with pytest.raises(ValueError, match="incompatible"):
        apply_dose_template(lower_strength_composition(), "hyrox_conditioning")
