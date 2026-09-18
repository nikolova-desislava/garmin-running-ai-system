from __future__ import annotations

import os
import re
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from garmin_training.workout_library import load_workout_libraries


CONTEXT_PATHS = [
    Path("knowledge/current_week/weekly_inputs.md"),
    Path("knowledge/personal_profile/goals.md"),
    Path("knowledge/personal_profile/preferences.md"),
    Path("knowledge/personal_profile/constraints.md"),
    Path("knowledge/personal_profile/exercise_preferences.yaml"),
    Path("knowledge/planning_rules/model_usage.md"),
    Path("knowledge/planning_rules/training_plan_rules.md"),
    Path("knowledge/planning_rules/evidence_based_training_rules.md"),
    Path("knowledge/evidence_sources/sources.md"),
    Path("knowledge/evidence_sources/extracted/README.md"),
    Path("knowledge/workout_library/running_workouts.md"),
    Path("knowledge/workout_library/running_workouts.yaml"),
    Path("knowledge/workout_library/strength_hyrox_workouts.md"),
    Path("knowledge/workout_library/strength_hyrox_workouts.yaml"),
    Path("knowledge/workout_library/exercise_catalog.yaml"),
    Path("knowledge/workout_library/exercise_composition_rules.yaml"),
    Path("artifacts/reports/performance_report.md"),
]

PLAN_REQUIRED_SECTIONS = [
    "# Weekly Training Plan",
    "## Summary",
    "## Weekly Schedule",
    "## Session Details",
    "## Load Check",
    "## Risk Flags",
    "## Adjustments",
    "## Rationale",
]

PLAN_OUTPUT_SCHEMA = """# Weekly Training Plan

## Summary
- Focus:
- Main risk:
- Weekly structure:

## Weekly Schedule

| Day | Session | Type | Intensity | Duration | Notes |
| --- | --- | --- | --- | --- | --- |

## Session Details

### Monday
- Session:
- Purpose:
- Main exercises / run format:
- Keep easy if:
- Evidence/rule basis:

Repeat the same subsection shape for every day in the week.

## Load Check
- Hard lower-body sessions:
- Runs:
- Strength/HYROX:
- Dance:
- Prehab/plyos:
- Recovery days:

## Risk Flags
- Too many hard days:
- Strength too close to intervals:
- Dance load:
- Weather/AQI:
- Recovery:

## Adjustments
- If tired:
- If legs are sore:
- If AQI/heat is bad:
- If short on time:

## Rationale
Short explanation of why the week is structured this way.
"""


PLANNER_INSTRUCTIONS = (
    "You are a conservative running, HYROX, strength, and dance training planner. "
    "Create a practical weekly plan using only the provided context. "
    "Respect completed workouts, fixed sessions, recovery notes, goals, preferences, evidence-based rules, and planning rules. "
    "Do not invent fixed calendar events. Do not prescribe medical treatment. "
    "If information is missing, make a reasonable conservative assumption and mention it briefly. "
    "Output must follow the provided markdown schema exactly, keeping all required section headings. "
    "For strength/HYROX sessions, provide concrete exercises with sets/reps or duration, but do not assign weights unless provided. "
    "Use the Evidence/rule basis lines to cite rule files or evidence-note topics, not raw unsupported advice."
)


def load_planning_context() -> str:
    context_parts = []
    for path in CONTEXT_PATHS:
        if not path.exists():
            continue
        text = path.read_text()
        context_parts.append(f"# {path}\n\n{text}")
    return "\n\n".join(context_parts)


def format_workout_menu() -> str:
    libraries = load_workout_libraries()
    sections = []

    running = libraries["running_workouts"]
    sections.append("## Running Workout Menu")
    for workout in running["workouts"]:
        variants = ", ".join(variant["id"] for variant in workout.get("variants", []))
        sections.append(
            "\n".join(
                [
                    f"- `{workout['id']}`: {workout['name']}",
                    f"  - category: `{workout['category']}`",
                    f"  - lower_body_load: `{workout['lower_body_load']}`",
                    f"  - duration_range_min: `{workout['duration_range_min'][0]}-{workout['duration_range_min'][1]}`",
                    f"  - variants: {variants}",
                ]
            )
        )

    strength_hyrox = libraries["strength_hyrox_workouts"]
    sections.append("\n## Strength/HYROX Session Template Menu")
    for template in strength_hyrox["session_templates"]:
        slot_summary = []
        for slot_id, component_refs in template.get("slots", {}).items():
            if component_refs:
                slot_summary.append(f"{slot_id}={','.join(component_refs)}")
        sections.append(
            "\n".join(
                [
                    f"- `{template['id']}`: {template['name']}",
                    f"  - goal: {template['goal']}",
                    f"  - lower_body_load: `{template['lower_body_load']}`",
                    f"  - typical_duration_min: `{template['typical_duration_min'][0]}-{template['typical_duration_min'][1]}`",
                    f"  - hard_sets_target: `{template['set_guidance']['target_hard_sets'][0]}-{template['set_guidance']['target_hard_sets'][1]}`",
                    f"  - upper_set_cap: `{template['set_guidance']['upper_cap']}`",
                    f"  - slots: {'; '.join(slot_summary)}",
                ]
            )
        )

    sections.append(
        "\n## Menu Rules\n"
        "- Choose session categories from this menu rather than inventing new workout types.\n"
        "- You may adapt exact exercises, duration, and volume conservatively within each template.\n"
        "- If recovery is poor, prefer lower-load templates or reduce variants/sets.\n"
        "- If adding hard HYROX conditioning, reduce strength/accessory volume.\n"
        "- Keep most strength/HYROX sessions under the documented set caps."
    )
    return "\n\n".join(sections)


def _exercise_line(exercise: dict) -> str:
    patterns = ", ".join(exercise.get("patterns", []))
    goals = ", ".join(exercise.get("goals", []))
    return f"- `{exercise['id']}`: {exercise['name']} | patterns: {patterns} | goals: {goals} | fatigue: `{exercise['fatigue_cost']}`"


def format_exercise_selection_guide() -> str:
    libraries = load_workout_libraries()
    catalog = libraries["exercise_catalog"]
    composition_rules = libraries["exercise_composition_rules"]
    preferences = libraries["exercise_preferences"]

    sections = ["## Exercise Selection Guide"]

    sections.append(
        "\n".join(
            [
                "### User Preference Policy",
                "- Use evidence-based movement patterns first.",
                "- Prefer liked exercises when they satisfy the needed pattern.",
                "- Do not restrict the plan only to current favorites.",
                "- Keep main lifts stable across a 4-6 week block when possible.",
            ]
        )
    )

    liked = ", ".join(item["id"] for item in preferences.get("liked", []))
    disliked = ", ".join(item["id"] for item in preferences.get("disliked_or_low_preference", []))
    neutral = ", ".join(item["id"] for item in preferences.get("neutral_or_try", []))
    sections.append(
        "\n".join(
            [
                "### Personal Exercise Bias",
                f"- liked/preferred: {liked}",
                f"- disliked/low preference: {disliked}",
                f"- neutral/try when useful: {neutral}",
            ]
        )
    )

    glute_structure = preferences.get("glute_hypertrophy_preferred_structure", [])
    if glute_structure:
        sections.append(
            "### Preferred Glute Hypertrophy Structure\n"
            + "\n".join(f"- {rule}" for rule in glute_structure)
        )

    session_rules = composition_rules.get("session_rules", {})
    for template_id in [
        "lower_strength_glute",
        "full_body_hyrox_strength",
        "upper_core_prehab",
        "hyrox_station_technique",
        "hyrox_strength_endurance",
    ]:
        rule = session_rules.get(template_id)
        if not rule:
            continue
        sections.append(
            "\n".join(
                [
                    f"### Composition Rule: `{template_id}`",
                    "required_patterns:",
                    *[f"- {item}" for item in rule.get("required_patterns", [])],
                    "recommended_mix:",
                    *[f"- {item}" for item in rule.get("recommended_mix", [])],
                    "avoid:",
                    *[f"- {item}" for item in rule.get("avoid", [])],
                ]
            )
        )

    pattern_groups = {
        "bilateral_squat": "Squat Patterns",
        "hinge": "Hinge Patterns",
        "hip_extension": "Hip Thrust / Bridge Patterns",
        "unilateral_lower": "Unilateral Lower Patterns",
        "glute_isolation": "Glute Isolation",
        "upper_push": "Upper Push",
        "upper_pull": "Upper Pull",
        "carry": "Carries",
        "trunk_control": "Core / Trunk Control",
        "hyrox_lower_station": "HYROX Lower Stations",
        "hyrox_erg": "HYROX Ergs",
        "plyometric": "Plyo Primer Options",
        "lower_limb_prehab": "Prehab / Resilience",
    }
    exercises = catalog.get("exercises", [])
    for pattern, title in pattern_groups.items():
        matching = [
            exercise
            for exercise in exercises
            if pattern in exercise.get("patterns", [])
        ]
        if not matching:
            continue
        sections.append(
            f"### {title}\n"
            + "\n".join(_exercise_line(exercise) for exercise in matching)
        )

    sections.append(
        "\n".join(
            [
                "### Concrete Prescription Rules",
                "- Strength/HYROX session details must list concrete exercises.",
                "- Include sets/reps, distance, or duration for each exercise/block.",
                "- Do not prescribe exact weights unless the user has provided known working weights.",
                "- Include what to cut first if tired.",
                "- If using a hard HYROX block, reduce strength/accessory volume.",
            ]
        )
    )
    return "\n\n".join(sections)


def current_week_start() -> str:
    weekly_inputs = Path("knowledge/current_week/weekly_inputs.md").read_text()
    return re.search(r"Week start:\s*(\d{4}-\d{2}-\d{2})", weekly_inputs).group(1)


def openai_client() -> OpenAI:
    load_dotenv()
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is missing. Add it to .env or export it in your shell.")
    return OpenAI(api_key=api_key)


def generate_training_plan() -> Path:
    week_start = current_week_start()
    output = Path(f"artifacts/plans/training_plan_{week_start}.md")
    planning_context = load_planning_context()
    workout_menu = format_workout_menu()
    exercise_selection_guide = format_exercise_selection_guide()

    response = openai_client().responses.create(
        model=os.getenv("OPENAI_MODEL", "gpt-6-astra"),
        instructions=PLANNER_INSTRUCTIONS,
        input=(
            f"Planning context:\n\n{planning_context}\n\n"
            f"Candidate workout menu:\n\n{workout_menu}\n\n"
            f"Exercise selection guide:\n\n{exercise_selection_guide}\n\n"
            f"Required output schema:\n\n{PLAN_OUTPUT_SCHEMA}\n\n"
            "Create a day-by-day training plan for this week. "
            "Use the schema exactly. Include completed sessions, planned sessions, suggested sessions, "
            "intensity/load notes, fallback adjustments, evidence/rule basis, and a short rationale. "
            "Choose workout types/templates from the candidate workout menu. "
            "For every strength/HYROX session, include concrete exercises and sets/reps or duration."
        ),
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(response.output_text + "\n")
    return output


def revise_training_plan(feedback: str) -> Path:
    week_start = current_week_start()
    plan_paths = sorted(Path("artifacts/plans").glob(f"training_plan_{week_start}*.md"))
    latest_plan_path = plan_paths[-1]
    latest_plan = latest_plan_path.read_text()
    output = Path(f"artifacts/plans/training_plan_{week_start}_revised.md")
    planning_context = load_planning_context()
    workout_menu = format_workout_menu()
    exercise_selection_guide = format_exercise_selection_guide()

    response = openai_client().responses.create(
        model=os.getenv("OPENAI_MODEL", "gpt-6-astra"),
        instructions=(
            PLANNER_INSTRUCTIONS
            + " Revise the current weekly plan using only the provided context and user feedback. "
            + "Preserve what still works. Change only what needs changing."
        ),
        input=(
            f"Planning context:\n\n{planning_context}\n\n"
            f"Candidate workout menu:\n\n{workout_menu}\n\n"
            f"Exercise selection guide:\n\n{exercise_selection_guide}\n\n"
            f"Required output schema:\n\n{PLAN_OUTPUT_SCHEMA}\n\n"
            f"Current plan from {latest_plan_path}:\n\n{latest_plan}\n\n"
            f"User feedback:\n\n{feedback}\n\n"
            "Create the revised day-by-day plan for the same week. Use the schema exactly."
        ),
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(response.output_text + "\n")
    return output
