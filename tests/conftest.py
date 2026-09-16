from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest


ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
MODEL_ARTIFACTS = ROOT / "artifacts" / "models" / "v1_running_performance"
REPORTS = ROOT / "artifacts" / "reports"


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
