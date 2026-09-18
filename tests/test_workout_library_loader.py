from __future__ import annotations

"""Tests for loading and querying structured workout libraries."""

import pytest

from garmin_training.workout_library import (
    get_component,
    get_exercise,
    get_library_item,
    get_variant,
    list_exercises_by_goal,
    list_exercises_by_pattern,
    list_components_for_slot,
    list_items_by_category,
    list_items_by_lower_body_load,
    list_library_items,
    load_strength_hyrox_workouts,
    load_workout_libraries,
)


def test_load_workout_libraries_returns_known_libraries() -> None:
    libraries = load_workout_libraries()

    assert set(libraries) == {
        "running_workouts",
        "strength_hyrox_workouts",
        "exercise_catalog",
        "exercise_composition_rules",
        "exercise_preferences",
    }
    assert libraries["running_workouts"]["library"] == "running_workouts"
    assert libraries["strength_hyrox_workouts"]["library"] == "strength_hyrox_workouts"
    assert libraries["exercise_catalog"]["library"] == "exercise_catalog"


def test_can_query_running_workout_by_id_category_and_variant() -> None:
    running = load_workout_libraries()["running_workouts"]

    intervals = get_library_item(running, "intervals")
    interval_workouts = list_items_by_category(running, "interval")
    eight_hundred = get_variant(intervals, "eight_hundred_m_repeats")

    assert intervals["name"] == "Intervals"
    assert [workout["id"] for workout in interval_workouts] == ["intervals"]
    assert eight_hundred["name"] == "800 m repeats"


def test_can_query_strength_hyrox_template_and_components() -> None:
    strength_hyrox = load_strength_hyrox_workouts()

    high_load_templates = list_items_by_lower_body_load(strength_hyrox, "high")
    prep_components = list_components_for_slot(strength_hyrox, "prep")
    plyo = get_component(strength_hyrox, "plyo_primer")

    assert {template["id"] for template in high_load_templates} >= {
        "lower_strength_glute",
        "hyrox_strength_endurance",
    }
    assert {component["id"] for component in prep_components} >= {
        "plyo_primer",
        "prehab_resilience",
    }
    assert plyo["concept"] == "plyo_primer"


def test_list_library_items_works_for_workouts_and_session_templates() -> None:
    libraries = load_workout_libraries()

    running_items = list_library_items(libraries["running_workouts"])
    strength_items = list_library_items(libraries["strength_hyrox_workouts"])

    assert any(item["id"] == "easy_run" for item in running_items)
    assert any(item["id"] == "full_body_hyrox_strength" for item in strength_items)


def test_missing_queries_raise_key_error() -> None:
    libraries = load_workout_libraries()

    with pytest.raises(KeyError):
        get_library_item(libraries["running_workouts"], "missing")

    with pytest.raises(KeyError):
        get_component(libraries["strength_hyrox_workouts"], "missing")


def test_can_query_exercise_catalog_by_id_pattern_and_goal() -> None:
    catalog = load_workout_libraries()["exercise_catalog"]

    single_leg_rdl = get_exercise(catalog, "single_leg_romanian_deadlift")
    hinge_exercises = list_exercises_by_pattern(catalog, "hinge")
    glute_exercises = list_exercises_by_goal(catalog, "glute_hypertrophy")

    assert single_leg_rdl["name"] == "Single-leg Romanian deadlift"
    assert "single_leg_romanian_deadlift" in {exercise["id"] for exercise in hinge_exercises}
    assert {"hip_thrust", "glute_bridge"} <= {exercise["id"] for exercise in glute_exercises}
