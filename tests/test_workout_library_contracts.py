from __future__ import annotations

"""Contracts for structured workout libraries."""

from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
RUNNING_LIBRARY = ROOT / "knowledge" / "workout_library" / "running_workouts.yaml"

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


def load_running_library() -> dict:
    return yaml.safe_load(RUNNING_LIBRARY.read_text())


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
