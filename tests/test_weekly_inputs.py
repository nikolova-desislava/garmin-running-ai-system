from __future__ import annotations

"""Contracts for reading and writing planner weekly input markdown."""

from datetime import date

from garmin_training.weekly_inputs import WeeklyInputs, format_weekly_inputs, load_weekly_inputs, save_weekly_inputs


def test_weekly_inputs_round_trip_preserves_sections(tmp_path) -> None:
    path = tmp_path / "weekly_inputs.md"
    inputs = WeeklyInputs(
        start=date(2026, 9, 19),
        end=date(2026, 9, 25),
        status="draft inputs for planning",
        sections={
            "Current Goal Focus": "- Main goal: HYROX.",
            "Completed This Week": "- 2026-09-19: easy run.",
            "Fixed Or Planned Sessions": "- 2026-09-20 18:00: dance.",
            "Current Recovery Notes": "- Legs feel normal.",
            "Flexible Preferences For This Week": "- Prefer one interval run.",
            "Open Items To Update": "- Add availability.",
        },
    )

    save_weekly_inputs(inputs, path)
    loaded = load_weekly_inputs(path)

    assert loaded.start == date(2026, 9, 19)
    assert loaded.end == date(2026, 9, 25)
    assert loaded.status == "draft inputs for planning"
    assert loaded.sections["Fixed Or Planned Sessions"] == "- 2026-09-20 18:00: dance."
    assert "## Current Recovery Notes" in format_weekly_inputs(loaded)
