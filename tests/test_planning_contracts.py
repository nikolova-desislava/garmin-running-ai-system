from __future__ import annotations

"""Contracts for the planning prompt and output schema."""

from garmin_training.planning import (
    CONTEXT_PATHS,
    PLAN_OUTPUT_SCHEMA,
    PLAN_REQUIRED_SECTIONS,
    PLANNER_INSTRUCTIONS,
    format_exercise_selection_guide,
    format_workout_menu,
    load_planning_context,
)


def test_planning_context_includes_evidence_based_rules() -> None:
    context_path_strings = {str(path) for path in CONTEXT_PATHS}

    assert "knowledge/planning_rules/evidence_based_training_rules.md" in context_path_strings
    assert "knowledge/evidence_sources/extracted/README.md" in context_path_strings
    assert "knowledge/workout_library/running_workouts.md" in context_path_strings
    assert "knowledge/workout_library/running_workouts.yaml" in context_path_strings
    assert "knowledge/workout_library/strength_hyrox_workouts.md" in context_path_strings
    assert "knowledge/workout_library/strength_hyrox_workouts.yaml" in context_path_strings
    assert "knowledge/workout_library/exercise_catalog.yaml" in context_path_strings
    assert "knowledge/workout_library/exercise_composition_rules.yaml" in context_path_strings
    assert "knowledge/personal_profile/exercise_preferences.yaml" in context_path_strings


def test_load_planning_context_contains_current_rules() -> None:
    context = load_planning_context()

    assert "Evidence-Based Training Rules" in context
    assert "Current User Priority Stack" in context
    assert "HYROX performance" in context
    assert "Running Workout Library V1" in context
    assert "library: running_workouts" in context
    assert "Workout Type: Intervals" in context
    assert "Strength And HYROX Workout Library V1" in context
    assert "library: strength_hyrox_workouts" in context
    assert "library: exercise_catalog" in context
    assert "profile: exercise_preferences" in context


def test_plan_output_schema_has_required_sections() -> None:
    for section in PLAN_REQUIRED_SECTIONS:
        assert section in PLAN_OUTPUT_SCHEMA

    assert "| Day | Session | Type | Intensity | Duration | Notes |" in PLAN_OUTPUT_SCHEMA
    assert "Evidence/rule basis:" in PLAN_OUTPUT_SCHEMA


def test_planner_instructions_require_schema_and_evidence_basis() -> None:
    assert "markdown schema" in PLANNER_INSTRUCTIONS
    assert "Evidence/rule basis" in PLANNER_INSTRUCTIONS
    assert "concrete exercises" in PLANNER_INSTRUCTIONS
    assert "Do not invent fixed calendar events" in PLANNER_INSTRUCTIONS


def test_workout_menu_contains_running_and_strength_hyrox_options() -> None:
    menu = format_workout_menu()

    assert "Running Workout Menu" in menu
    assert "`intervals`: Intervals" in menu
    assert "eight_hundred_m_repeats" in menu
    assert "Strength/HYROX Session Template Menu" in menu
    assert "`lower_strength_glute`: Lower Strength + Glutes" in menu
    assert "`hyrox_strength_endurance`: HYROX Strength-Endurance" in menu
    assert "Choose session categories from this menu" in menu


def test_exercise_selection_guide_contains_preferences_and_composition_rules() -> None:
    guide = format_exercise_selection_guide()

    assert "Exercise Selection Guide" in guide
    assert "Preferred Glute Hypertrophy Structure" in guide
    assert "one squatting or lunge-type compound" in guide
    assert "single_leg_romanian_deadlift" in guide
    assert "glute_biased_back_extension" in guide
    assert "abduction_machine" in guide
    assert "Composition Rule: `lower_strength_glute`" in guide
    assert "Strength/HYROX session details must list concrete exercises" in guide
    assert "Do not prescribe exact weights" in guide
