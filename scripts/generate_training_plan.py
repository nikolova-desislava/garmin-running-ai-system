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


load_dotenv()

api_key = os.getenv("OPENAI_API_KEY")

if not api_key:
    raise RuntimeError("OPENAI_API_KEY is missing. Add it to .env or export it in your shell.")

client = OpenAI(api_key=api_key)

weekly_inputs = Path("knowledge/current_week/weekly_inputs.md").read_text()
week_start = re.search(r"Week start:\s*(\d{4}-\d{2}-\d{2})", weekly_inputs).group(1)
OUTPUT = Path(f"artifacts/plans/training_plan_{week_start}.md")

context_parts = []

for path in CONTEXT_PATHS:
    text = path.read_text()
    context_parts.append(f"# {path}\n\n{text}")

planning_context = "\n\n".join(context_parts)

response = client.responses.create(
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

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
OUTPUT.write_text(response.output_text + "\n")

print(f"Wrote {OUTPUT}")
