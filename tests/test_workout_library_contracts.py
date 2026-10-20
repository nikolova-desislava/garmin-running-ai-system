from __future__ import annotations

"""Contracts for structured workout libraries."""

from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
RUNNING_LIBRARY = ROOT / "knowledge" / "workout_library" / "running_workouts.yaml"
STRENGTH_HYROX_LIBRARY = ROOT / "knowledge" / "workout_library" / "strength_hyrox_workouts.yaml"
EXERCISE_CATALOG = ROOT / "knowledge" / "workout_library" / "exercise_catalog.yaml"
EXERCISE_COMPOSITION_RULES = ROOT / "knowledge" / "workout_library" / "exercise_composition_rules.yaml"
EXERCISE_PREFERENCES = ROOT / "knowledge" / "personal_profile" / "exercise_preferences.yaml"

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

REQUIRED_EXERCISE_FIELDS = {
    "id",
    "name",
    "patterns",
    "goals",
    "equipment",
    "fatigue_cost",
    "best_used_in",
    "avoid_when",
    "combine_with",
}


def load_running_library() -> dict:
    return yaml.safe_load(RUNNING_LIBRARY.read_text())


def load_strength_hyrox_library() -> dict:
    return yaml.safe_load(STRENGTH_HYROX_LIBRARY.read_text())


def load_exercise_catalog() -> dict:
    return yaml.safe_load(EXERCISE_CATALOG.read_text())


def load_exercise_composition_rules() -> dict:
    return yaml.safe_load(EXERCISE_COMPOSITION_RULES.read_text())


def load_exercise_preferences() -> dict:
    return yaml.safe_load(EXERCISE_PREFERENCES.read_text())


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


def test_exercise_catalog_has_valid_patterns_and_required_fields() -> None:
    catalog = load_exercise_catalog()
    valid_patterns = set(catalog["movement_patterns"])
    exercises = catalog["exercises"]
    exercise_ids = [exercise["id"] for exercise in exercises]

    assert catalog["version"] == 2
    assert catalog["library"] == "exercise_catalog"
    assert len(exercise_ids) == len(set(exercise_ids))

    for exercise in exercises:
        missing = REQUIRED_EXERCISE_FIELDS - set(exercise)
        assert not missing, f"{exercise['id']} missing fields: {sorted(missing)}"
        assert set(exercise["patterns"]) <= valid_patterns, exercise["id"]
        assert exercise["goals"], exercise["id"]


def test_exercise_composition_rules_reference_known_session_templates() -> None:
    rules = load_exercise_composition_rules()
    strength_hyrox = load_strength_hyrox_library()
    template_ids = {template["id"] for template in strength_hyrox["session_templates"]}

    assert rules["version"] == 1
    assert rules["library"] == "exercise_composition_rules"
    assert set(rules["session_rules"]) <= template_ids
    assert "glute_hypertrophy" in rules["pattern_combination_rules"]
    assert rules["global_rules"]


def test_exercise_preferences_are_separate_from_catalog() -> None:
    preferences = load_exercise_preferences()

    assert preferences["version"] == 1
    assert preferences["profile"] == "exercise_preferences"
    assert preferences["liked"]
    assert preferences["disliked_or_low_preference"]
    assert preferences["neutral_or_try"]
    assert "Do not restrict the exercise catalog" in " ".join(preferences["selection_policy"])
