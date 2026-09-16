from __future__ import annotations

"""Smoke tests for generated performance report artifacts.

These tests check that the report and expected PNG figures exist.
They do not approve chart design or freeze exact report values.
"""

from conftest import REPORTS


EXPECTED_FIGURES = {
    "monthly_activity_mix.png",
    "monthly_other_activity_duration.png",
    "monthly_run_type_counts.png",
    "monthly_running_score.png",
    "monthly_running_volume.png",
    "pace_hr_over_time.png",
}

EXPECTED_REPORT_HEADINGS = [
    "# V1 Performance Report",
    "## Model Summary",
    "## Performance Trend",
    "## Best Runs",
    "## Other Activities",
    "## Model Expectation",
    "## Biggest Contributors",
    "## Caveats",
]


def test_performance_report_exists_and_has_expected_sections() -> None:
    report_path = REPORTS / "performance_report.md"

    assert report_path.exists()
    assert report_path.stat().st_size > 0

    report_text = report_path.read_text()
    for heading in EXPECTED_REPORT_HEADINGS:
        assert heading in report_text


def test_report_figures_exist_and_are_pngs() -> None:
    figure_dir = REPORTS / "figures"

    for filename in EXPECTED_FIGURES:
        path = figure_dir / filename
        assert path.exists(), filename
        assert path.stat().st_size > 0, filename
        assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"), filename
