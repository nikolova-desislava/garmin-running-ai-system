from __future__ import annotations

"""Contracts for the planning prompt and output schema."""

from datetime import date

from garmin_training.planning import (
    CONTEXT_PATHS,
    PLAN_JSON_SCHEMA,
    PLAN_OUTPUT_SCHEMA,
    PLAN_REQUIRED_SECTIONS,
    PLANNER_INSTRUCTIONS,
    extract_plan_json,
    format_exercise_selection_guide,
    format_plan_review,
    format_workout_menu,
    load_planning_context,
    plan_output_path,
    planning_window_dates,
    review_plan_json,
    strip_plan_json_block,
    validate_plan_json,
    validate_plan_json_content,
    valid_template_ids,
    write_plan_outputs,
)


def test_planning_context_includes_evidence_based_rules() -> None:
    context_path_strings = {str(path) for path in CONTEXT_PATHS}

    assert "knowledge/personal_profile/goals.md" not in context_path_strings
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
    assert "Active goal priorities and quantitative targets are supplied" in context
    assert "Main current goal" not in context
    assert "HYROX Women Doubles Pro" not in context
    assert "5k goal: `25:00`" not in context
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
    assert '"sessions"' in PLAN_JSON_SCHEMA
    assert '"template_id"' in PLAN_JSON_SCHEMA


def test_planner_instructions_require_schema_and_evidence_basis() -> None:
    assert "one JSON object" in PLANNER_INSTRUCTIONS
    assert "evidence/rule citations" in PLANNER_INSTRUCTIONS
    assert "concrete exercises" in PLANNER_INSTRUCTIONS
    assert "without markdown or code fences" in PLANNER_INSTRUCTIONS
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


def test_planning_window_dates_support_daily_and_weekly_planning() -> None:
    saturday = date(2026, 9, 19)

    assert planning_window_dates("next_7_days", today=saturday) == (
        date(2026, 9, 19),
        date(2026, 9, 25),
    )
    assert planning_window_dates("next_calendar_week", today=saturday) == (
        date(2026, 9, 21),
        date(2026, 9, 27),
    )
    assert planning_window_dates("current_week", today=saturday) == (
        date(2026, 9, 14),
        date(2026, 9, 20),
    )
    assert (
        plan_output_path(date(2026, 9, 19), date(2026, 9, 25)).name
        == "training_plan_2026-09-19_to_2026-09-25.md"
    )


def sample_plan_json() -> dict:
    return {
        "week_start": "2026-09-14",
        "week_end": "2026-09-20",
        "focus": "HYROX recovery week",
        "main_risk": "tired legs",
        "sessions": [
            {
                "day": "Monday",
                "date": "2026-09-14",
                "session": "Easy run",
                "template_id": "easy_run",
                "type": "run",
                "intensity": "easy",
                "duration_min": 30,
                "lower_body_load": "low_to_medium",
                "exercises": [],
                "run_format": "30 min conversational",
                "purpose": "aerobic base",
                "fallback": "walk if tired",
            }
        ],
        "load_check": {
            "hard_lower_body_sessions": "0",
            "runs": "1",
            "strength_hyrox": "0",
            "dance": "0",
            "prehab_plyos": "0",
            "recovery_days": "1",
        },
        "risk_flags": {
            "too_many_hard_days": "no",
            "strength_too_close_to_intervals": "no",
            "dance_load": "none",
            "weather_aqi": "check",
            "recovery": "monitor",
        },
        "adjustments": {
            "if_tired": "shorten",
            "if_legs_sore": "walk",
            "if_aqi_heat_bad": "indoors",
            "if_short_on_time": "20 min",
        },
        "rationale": "Keep the week easy.",
    }


def test_extract_strip_validate_and_write_plan_json(tmp_path) -> None:
    import json

    plan_json = sample_plan_json()
    response_text = (
        "# Weekly Training Plan\n\n"
        "## Summary\n"
        "- Focus: HYROX recovery week\n\n"
        "```plan_json\n"
        f"{json.dumps(plan_json)}\n"
        "```\n"
    )

    extracted = extract_plan_json(response_text)
    validate_plan_json(extracted)
    validate_plan_json_content(extracted)
    stripped = strip_plan_json_block(response_text)

    assert extracted["sessions"][0]["template_id"] == "easy_run"
    assert "plan_json" not in stripped

    md_path, json_path = write_plan_outputs(tmp_path / "training_plan_2026-09-14.md", response_text)
    assert md_path.exists()
    assert json_path.exists()
    assert json.loads(json_path.read_text())["week_start"] == "2026-09-14"


def test_valid_template_ids_include_workout_libraries_and_external_types() -> None:
    ids = valid_template_ids()

    assert "easy_run" in ids
    assert "full_body_hyrox_strength" in ids
    assert "rest" in ids
    assert "dance" in ids


def test_plan_json_content_validation_rejects_unknown_template() -> None:
    plan_json = sample_plan_json()
    plan_json["sessions"][0]["template_id"] = "made_up_template"

    import pytest

    with pytest.raises(ValueError, match="unknown template_id"):
        validate_plan_json_content(plan_json)


def test_plan_json_content_validation_requires_exercises_for_strength() -> None:
    plan_json = sample_plan_json()
    session = plan_json["sessions"][0]
    session["template_id"] = "full_body_hyrox_strength"
    session["type"] = "strength"
    session["exercises"] = []

    import pytest

    with pytest.raises(ValueError, match="must include exercises"):
        validate_plan_json_content(plan_json)


def test_review_plan_json_summarizes_counts_and_warnings() -> None:
    plan_json = sample_plan_json()
    plan_json["sessions"].extend(
        [
            {
                "day": "Tuesday",
                "date": "2026-09-15",
                "session": "Full-body HYROX strength",
                "template_id": "full_body_hyrox_strength",
                "type": "mixed",
                "intensity": "moderate",
                "duration_min": 50,
                "lower_body_load": "medium_to_high",
                "exercises": [{"name": "Farmer carry", "sets": 2, "distance": "30 m"}],
                "run_format": None,
                "purpose": "HYROX support",
                "fallback": "reduce carries",
            },
            {
                "day": "Wednesday",
                "date": "2026-09-16",
                "session": "Lower strength",
                "template_id": "lower_strength_glute",
                "type": "strength",
                "intensity": "hard",
                "duration_min": 60,
                "lower_body_load": "high",
                "exercises": [{"name": "Romanian deadlift", "sets": 3, "reps": "6-8"}],
                "run_format": None,
                "purpose": "strength",
                "fallback": "reduce sets",
            },
        ]
    )

    review = review_plan_json(plan_json)
    formatted = format_plan_review(review)

    assert review["type_counts"]["run"] == 1
    assert review["template_counts"]["lower_strength_glute"] == 1
    assert len(review["high_lower_body_sessions"]) == 2
    assert "Training Plan Review" in formatted
    assert "full_body_hyrox_strength" in formatted
