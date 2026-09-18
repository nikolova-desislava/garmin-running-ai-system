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

    response = openai_client().responses.create(
        model=os.getenv("OPENAI_MODEL", "gpt-6-astra"),
        instructions=PLANNER_INSTRUCTIONS,
        input=(
            f"Planning context:\n\n{planning_context}\n\n"
            f"Candidate workout menu:\n\n{workout_menu}\n\n"
            f"Required output schema:\n\n{PLAN_OUTPUT_SCHEMA}\n\n"
            "Create a day-by-day training plan for this week. "
            "Use the schema exactly. Include completed sessions, planned sessions, suggested sessions, "
            "intensity/load notes, fallback adjustments, evidence/rule basis, and a short rationale. "
            "Choose workout types/templates from the candidate workout menu."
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
            f"Required output schema:\n\n{PLAN_OUTPUT_SCHEMA}\n\n"
            f"Current plan from {latest_plan_path}:\n\n{latest_plan}\n\n"
            f"User feedback:\n\n{feedback}\n\n"
            "Create the revised day-by-day plan for the same week. Use the schema exactly."
        ),
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(response.output_text + "\n")
    return output
