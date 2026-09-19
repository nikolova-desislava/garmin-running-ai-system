from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path


WEEKLY_INPUTS_PATH = Path("knowledge/current_week/weekly_inputs.md")

SECTION_HEADINGS = [
    "Current Goal Focus",
    "Completed This Week",
    "Fixed Or Planned Sessions",
    "Current Recovery Notes",
    "Flexible Preferences For This Week",
    "Open Items To Update",
]


@dataclass
class WeeklyInputs:
    start: date
    end: date
    status: str
    sections: dict[str, str]


def _section_text(markdown: str, heading: str) -> str:
    marker = f"## {heading}"
    start = markdown.find(marker)
    if start == -1:
        return ""

    content_start = start + len(marker)
    next_heading = markdown.find("\n## ", content_start)
    content_end = next_heading if next_heading != -1 else len(markdown)
    return markdown[content_start:content_end].strip()


def _week_value(markdown: str, label: str) -> str:
    prefix = f"- {label}:"
    for line in markdown.splitlines():
        if line.startswith(prefix):
            return line.removeprefix(prefix).strip()
    return ""


def load_weekly_inputs(path: Path = WEEKLY_INPUTS_PATH) -> WeeklyInputs:
    markdown = path.read_text() if path.exists() else ""
    start_text = _week_value(markdown, "Week start")
    end_text = _week_value(markdown, "Week end")

    return WeeklyInputs(
        start=date.fromisoformat(start_text) if start_text else date.today(),
        end=date.fromisoformat(end_text) if end_text else date.today(),
        status=_week_value(markdown, "Status") or "draft inputs for planning",
        sections={heading: _section_text(markdown, heading) for heading in SECTION_HEADINGS},
    )


def format_weekly_inputs(inputs: WeeklyInputs) -> str:
    lines = [
        "# Weekly Inputs",
        "",
        "## Week",
        "",
        f"- Week start: {inputs.start.isoformat()}",
        f"- Week end: {inputs.end.isoformat()}",
        f"- Status: {inputs.status.strip()}",
    ]

    for heading in SECTION_HEADINGS:
        body = inputs.sections.get(heading, "").strip()
        lines.extend(["", f"## {heading}", "", body or "-"])

    return "\n".join(lines).rstrip() + "\n"


def save_weekly_inputs(inputs: WeeklyInputs, path: Path = WEEKLY_INPUTS_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(format_weekly_inputs(inputs))
    return path
