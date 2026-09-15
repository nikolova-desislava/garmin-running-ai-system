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
    Path("knowledge/evidence_sources/sources.md"),
    Path("artifacts/reports/performance_report.md"),
]


def load_planning_context() -> str:
    context_parts = []
    for path in CONTEXT_PATHS:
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
        instructions=(
            "You are a conservative running, HYROX, strength, and dance training planner. "
            "Create a practical weekly plan using only the provided context. "
            "Respect completed workouts, fixed sessions, recovery notes, goals, preferences, and planning rules. "
            "Do not invent fixed calendar events. Do not prescribe medical treatment. "
            "If information is missing, make a reasonable conservative assumption and mention it briefly."
        ),
        input=(
            f"Planning context:\n\n{planning_context}\n\n"
            "Create a day-by-day training plan for this week. "
            "Include completed sessions, planned sessions, suggested sessions, intensity/load notes, "
            "and a short rationale."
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
            "You are a conservative running, HYROX, strength, and dance training planner. "
            "Revise the current weekly plan using only the provided context and user feedback. "
            "Preserve what still works. Change only what needs changing. "
            "Respect completed workouts, fixed sessions, recovery notes, goals, preferences, and planning rules. "
            "Do not invent fixed calendar events. Do not prescribe medical treatment. "
            "If information is missing, make a reasonable conservative assumption and mention it briefly."
        ),
        input=(
            f"Planning context:\n\n{planning_context}\n\n"
            f"Current plan from {latest_plan_path}:\n\n{latest_plan}\n\n"
            f"User feedback:\n\n{feedback}\n\n"
            "Create the revised day-by-day plan for the same week."
        ),
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(response.output_text + "\n")
    return output
