from __future__ import annotations

import pytest
from pydantic import ValidationError

from garmin_training.planning_domain import SessionIntent
from garmin_training.workout_architecture import (
    DemandVector,
    ExplicitDose,
    WORKOUT_ARCHETYPES,
    WorkoutCandidate,
    calculate_session_demand,
    default_exercise_catalog,
    validate_workout_candidate,
)


def make_intent(**updates) -> SessionIntent:
    values = {
        "purpose": "Build a lower-body strength session",
        "primary_quality": "strength",
        "primary_stimulus": "strength",
        "body_focus": "lower_body",
    }
    values.update(updates)
    return SessionIntent(**values)


def test_session_intent_supports_one_structured_primary_and_secondary_stimulus():
    intent = make_intent(secondary_stimulus="power")

    payload = intent.model_dump(mode="json")

    assert payload["primary_stimulus"] == "strength"
    assert payload["secondary_stimulus"] == "power"
    assert payload["body_focus"] == "lower_body"
    with pytest.raises(ValidationError, match="primary and secondary stimuli must differ"):
        make_intent(secondary_stimulus="strength")


def test_explicit_dose_preserves_unknown_zero_distinction():
    assert ExplicitDose().model_dump() == {"status": "unknown", "value": None}
    assert ExplicitDose(status="explicit", value=0.0).value == 0.0
    with pytest.raises(ValidationError, match="unknown dose must not carry"):
        ExplicitDose(status="unknown", value=0.0)


def test_demand_calculation_uses_exact_catalogue_keys_and_modifier_effects():
    candidate = WorkoutCandidate(
        intent=make_intent(),
        archetype_key="lower_body",
        modifier_keys=("unilateral",),
        exercise_keys=("romanian_deadlift",),
        running_distance=ExplicitDose(status="explicit", value=0.0),
        source_refs=("test:scenario:lower-strength",),
    )

    profile = calculate_session_demand(candidate)
    payload = profile.model_dump(mode="json")

    assert profile.demand.lower_body_load == "high"
    assert profile.demand.technical_complexity == "medium"
    assert profile.running_distance.value == 0.0
    assert "exercise_catalog:romanian_deadlift:v1" in profile.basis_refs
    assert "test:scenario:lower-strength" in payload["basis_refs"]
    assert all("distance" not in reference for reference in profile.unknowns)


def test_unknown_running_distance_is_reported_without_inference():
    candidate = WorkoutCandidate(
        intent=SessionIntent(
            purpose="A controlled quality run",
            primary_quality="threshold",
            primary_stimulus="threshold",
        ),
        archetype_key="running_quality",
    )

    profile = calculate_session_demand(candidate)
    findings = validate_workout_candidate(candidate)

    assert profile.running_distance.status == "unknown"
    assert "running_distance" in profile.unknowns
    assert any(finding.code == "running_exposure_unknown" for finding in findings)
    assert not any(finding.severity == "blocking" for finding in findings)


def test_unknown_archetype_demand_is_preserved_as_unknown():
    unknown_archetype = WORKOUT_ARCHETYPES["running_endurance"].model_copy(
        update={"archetype_key": "custom_unknown", "base_demand": DemandVector()}
    )
    candidate = WorkoutCandidate(
        intent=SessionIntent(
            purpose="Unspecified endurance session",
            primary_quality="aerobic_endurance",
            primary_stimulus="aerobic_endurance",
        ),
        archetype_key="custom_unknown",
    )

    profile = calculate_session_demand(candidate, archetypes={"custom_unknown": unknown_archetype})

    assert profile.demand.aerobic_demand == "unknown"
    assert "archetype:custom_unknown:aerobic_demand" in profile.unknowns


def test_validation_catches_conflicting_modifiers_and_unfilled_slots():
    conflicting = WorkoutCandidate(
        intent=make_intent(),
        archetype_key="lower_body",
        modifier_keys=("heavy_strength", "plyometric"),
        exercise_keys=("romanian_deadlift",),
    )
    findings = validate_workout_candidate(conflicting)
    assert any(finding.code == "conflicting_modifiers" for finding in findings)
    assert any(finding.severity == "blocking" for finding in findings)

    missing_slot = WorkoutCandidate(
        intent=make_intent(),
        archetype_key="lower_body",
        exercise_keys=("cable_abduction",),
    )
    missing_findings = validate_workout_candidate(missing_slot)
    assert any(finding.code == "required_slot_unfilled" for finding in missing_findings)


def test_validation_keeps_body_focus_and_stimulus_checks_separate():
    candidate = WorkoutCandidate(
        intent=make_intent(primary_stimulus="threshold", body_focus="upper_body"),
        archetype_key="lower_body",
        exercise_keys=("romanian_deadlift",),
    )

    findings = validate_workout_candidate(candidate)
    codes = {finding.code for finding in findings}

    assert "stimulus_archetype_mismatch" in codes
    assert "body_focus_archetype_mismatch" in codes


def test_default_adapter_exposes_existing_exercise_catalogue_without_fuzzy_names():
    catalog = default_exercise_catalog()

    assert "romanian_deadlift" in catalog
    assert catalog["romanian_deadlift"].source_ref == "exercise_catalog:romanian_deadlift:v1"
    assert "Romanian deadlift" not in catalog
