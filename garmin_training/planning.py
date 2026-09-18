from __future__ import annotations

import os
import re
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI


CONTEXT_PATHS = [
    Path("knowledge/current_week/weekly_inputs.md"),
    Path("knowledge/personal_profile/goals.md"),
    Path("knowledge/personal_profile/preferences.md"),
    Path("knowledge/personal_profile/constraints.md"),
    Path("knowledge/planning_rules/model_usage.md"),
    Path("knowledge/planning_rules/training_plan_rules.md"),
    Path("knowledge/planning_rules/evidence_based_training_rules.md"),
    Path("knowledge/evidence_sources/sources.md"),
    Path("knowledge/evidence_sources/extracted/README.md"),
    Path("knowledge/workout_library/running_workouts.md"),
    Path("knowledge/workout_library/running_workouts.yaml"),
    Path("knowledge/workout_library/strength_hyrox_workouts.md"),
    Path("knowledge/workout_library/strength_hyrox_workouts.yaml"),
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

    response = openai_client().responses.create(
        model=os.getenv("OPENAI_MODEL", "gpt-6-astra"),
        instructions=PLANNER_INSTRUCTIONS,
        input=(
            f"Planning context:\n\n{planning_context}\n\n"
            f"Required output schema:\n\n{PLAN_OUTPUT_SCHEMA}\n\n"
            "Create a day-by-day training plan for this week. "
            "Use the schema exactly. Include completed sessions, planned sessions, suggested sessions, "
            "intensity/load notes, fallback adjustments, evidence/rule basis, and a short rationale."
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

    response = openai_client().responses.create(
        model=os.getenv("OPENAI_MODEL", "gpt-6-astra"),
        instructions=(
            PLANNER_INSTRUCTIONS
            + " Revise the current weekly plan using only the provided context and user feedback. "
            + "Preserve what still works. Change only what needs changing."
        ),
        input=(
            f"Planning context:\n\n{planning_context}\n\n"
            f"Required output schema:\n\n{PLAN_OUTPUT_SCHEMA}\n\n"
            f"Current plan from {latest_plan_path}:\n\n{latest_plan}\n\n"
            f"User feedback:\n\n{feedback}\n\n"
            "Create the revised day-by-day plan for the same week. Use the schema exactly."
        ),
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(response.output_text + "\n")
    return output
