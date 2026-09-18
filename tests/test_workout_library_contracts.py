from __future__ import annotations

"""Contracts for structured workout libraries."""

from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
RUNNING_LIBRARY = ROOT / "knowledge" / "workout_library" / "running_workouts.yaml"
STRENGTH_HYROX_LIBRARY = ROOT / "knowledge" / "workout_library" / "strength_hyrox_workouts.yaml"

REQUIRED_WORKOUT_FIELDS = {
    "id",
    "name",
    "category",
    "purpose",
    "default_structure",
    "intensity_target",
    "duration_range_min",
    "lower_body_load",
    "variants",
    "use_when",
    "avoid_when",
    "progression_options",
    "evidence_basis",
}

EXPECTED_WORKOUT_IDS = {
    "easy_run",
    "long_run",
    "tempo_run",
    "intervals",
    "hyrox_compromised_run",
    "optional_run_addons",
}

EXPECTED_COMPONENT_IDS = {
    "plyo_primer",
    "prehab_resilience",
    "lower_strength",
    "glute_hypertrophy",
    "upper_body_strength",
    "core_carries",
    "hyrox_station_block",
    "hyrox_compromised_running",
}

EXPECTED_TEMPLATE_IDS = {
    "lower_strength_glute",
    "full_body_hyrox_strength",
    "upper_core_prehab",
    "hyrox_station_technique",
    "hyrox_strength_endurance",
}


def load_running_library() -> dict:
    return yaml.safe_load(RUNNING_LIBRARY.read_text())


def load_strength_hyrox_library() -> dict:
    return yaml.safe_load(STRENGTH_HYROX_LIBRARY.read_text())


def test_running_workout_library_has_expected_top_level_shape() -> None:
    library = load_running_library()

    assert library["version"] == 1
    assert library["library"] == "running_workouts"
    assert isinstance(library["intensity_guide"], dict)
    assert isinstance(library["workouts"], list)
    assert isinstance(library["selection_rules"], dict)


def test_running_workouts_have_required_fields_and_unique_ids() -> None:
    library = load_running_library()
    workouts = library["workouts"]
    workout_ids = [workout["id"] for workout in workouts]

    assert set(workout_ids) == EXPECTED_WORKOUT_IDS
    assert len(workout_ids) == len(set(workout_ids))

    for workout in workouts:
        missing = REQUIRED_WORKOUT_FIELDS - set(workout)
        assert not missing, f"{workout['id']} missing fields: {sorted(missing)}"
        assert workout["variants"], workout["id"]
        assert workout["duration_range_min"][0] <= workout["duration_range_min"][1]


def test_running_workout_variants_have_unique_ids_within_workout() -> None:
    library = load_running_library()

    for workout in library["workouts"]:
        variant_ids = [variant["id"] for variant in workout["variants"]]
        assert len(variant_ids) == len(set(variant_ids)), workout["id"]

        for variant in workout["variants"]:
            assert {"id", "name", "use_when", "structure"} <= set(variant), variant


def test_running_workout_selection_rules_reference_existing_workouts() -> None:
    library = load_running_library()
    workout_ids = {workout["id"] for workout in library["workouts"]}
    selection_rules_text = str(library["selection_rules"])

    for expected_id in ["intervals", "tempo_run", "hyrox_compromised_run"]:
        assert expected_id in workout_ids
        assert expected_id in selection_rules_text


def test_strength_hyrox_library_has_expected_top_level_shape() -> None:
    library = load_strength_hyrox_library()

    assert library["version"] == 1
    assert library["library"] == "strength_hyrox_workouts"
    assert isinstance(library["concepts"], dict)
    assert isinstance(library["session_slots"], list)
    assert isinstance(library["session_constraints"], dict)
    assert isinstance(library["components"], list)
    assert isinstance(library["session_templates"], list)
    assert isinstance(library["template_selection_rules"], dict)


def test_strength_hyrox_components_have_required_fields_and_unique_ids() -> None:
    library = load_strength_hyrox_library()
    components = library["components"]
    component_ids = [component["id"] for component in components]
    valid_slots = {slot["id"] for slot in library["session_slots"]}

    assert set(component_ids) == EXPECTED_COMPONENT_IDS
    assert len(component_ids) == len(set(component_ids))

    for component in components:
        assert component["concept"] in library["concepts"]
        assert set(component["allowed_slots"]) <= valid_slots
        assert component["variants"], component["id"]
        assert component["duration_range_min"][0] <= component["duration_range_min"][1]


def test_strength_hyrox_templates_reference_existing_components_and_slots() -> None:
    library = load_strength_hyrox_library()
    component_ids = {component["id"] for component in library["components"]}
    valid_slots = {slot["id"] for slot in library["session_slots"]}
    template_ids = [template["id"] for template in library["session_templates"]]

    assert set(template_ids) == EXPECTED_TEMPLATE_IDS
    assert len(template_ids) == len(set(template_ids))

    for template in library["session_templates"]:
        assert set(template["slots"]) == valid_slots
        assert template["set_guidance"]["upper_cap"] <= library["session_constraints"]["hard_working_sets"]["upper_cap"]

        for slot_components in template["slots"].values():
            for component_ref in slot_components:
                component_id = component_ref.split(":", maxsplit=1)[-1]
                if component_id in {"single_leg_strength"}:
                    continue
                assert component_id in component_ids, f"{template['id']} references {component_ref}"


def test_strength_hyrox_selection_rules_reference_existing_templates() -> None:
    library = load_strength_hyrox_library()
    template_ids = {template["id"] for template in library["session_templates"]}
    selection_rules_text = str(library["template_selection_rules"])

    for template_id in template_ids:
        assert template_id in selection_rules_text
