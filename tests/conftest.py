from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import pytest


ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
MODEL_ARTIFACTS = ROOT / "artifacts" / "models" / "v1_running_performance"
REPORTS = ROOT / "artifacts" / "reports"


@pytest.fixture(autouse=True)
def isolate_legacy_planning_profile(monkeypatch):
    """Planner snapshots must never copy private legacy profile files into tests."""
    monkeypatch.setattr("garmin_training.planning_profile.LEGACY_PROFILE_PATHS", ())


def read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path)


@pytest.fixture(scope="session")
def processed() -> dict[str, pd.DataFrame]:
    return {
        path.stem: read_csv(path)
        for path in PROCESSED.glob("*.csv")
    }


@pytest.fixture(scope="session")
def model_metrics() -> dict:
    return json.loads((MODEL_ARTIFACTS / "metrics.json").read_text())


@pytest.fixture
def feedback_clock(monkeypatch):
    """Keep feedback tests at a known instant, independently of the host clock."""
    class FixedDate(date):
        @classmethod
        def today(cls):
            return date(2026, 9, 21)

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            instant = datetime(2026, 9, 21, 12, tzinfo=timezone.utc)
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    monkeypatch.setattr("garmin_training.training_feedback.date", FixedDate)
    monkeypatch.setattr("garmin_training.training_feedback.datetime", FixedDateTime)
    monkeypatch.setattr("garmin_training.planning_inputs.date", FixedDate)
    monkeypatch.setattr("garmin_training.planning.date", FixedDate)
    monkeypatch.setattr("garmin_training.manual_planning.date", FixedDate)
    monkeypatch.setattr("garmin_training.ui.accepted_editor.date", FixedDate)
    monkeypatch.setattr("garmin_training.calendar_completion.date", FixedDate)
    monkeypatch.setattr("garmin_training.ui.calendar_editor.date", FixedDate)
    # Keep UI eligibility on the same clock as feedback/snapshots. Otherwise
    # this synthetic week's Generate button expires as the real date advances.
    monkeypatch.setattr("garmin_training.ui.plan_review.date", FixedDate)
    monkeypatch.setattr("garmin_training.ui.training.date", FixedDate)
    monkeypatch.setattr("garmin_training.ui.feedback.date", FixedDate)
