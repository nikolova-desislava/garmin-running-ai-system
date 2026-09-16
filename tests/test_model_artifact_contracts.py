from __future__ import annotations

"""Contracts for saved v1 model artifacts.

These tests verify artifact structure, feature-list consistency,
chronological holdout predictions, and row-count bookkeeping without
freezing exact model metrics.
"""

import math

import numpy as np
import pandas as pd

from conftest import MODEL_ARTIFACTS


EXPECTED_MODEL_FILES = {
    "model.joblib",
    "metrics.json",
    "test_predictions.csv",
    "feature_importance.csv",
}


def test_expected_model_artifacts_exist_and_are_nonempty() -> None:
    for filename in EXPECTED_MODEL_FILES:
        path = MODEL_ARTIFACTS / filename
        assert path.exists(), filename
        assert path.stat().st_size > 0, filename


def test_metrics_json_has_expected_shape(model_metrics: dict, processed: dict[str, pd.DataFrame]) -> None:
    required_top_level = {
        "version",
        "dataset",
        "target",
        "model",
        "features",
        "best_params",
        "rows",
        "test_metrics",
        "baseline_metrics",
        "tuning_results",
    }
    required_test_metrics = {"mae", "rmse", "normalized_mae", "normalized_rmse", "mape"}

    assert required_top_level <= set(model_metrics)
    assert required_test_metrics <= set(model_metrics["test_metrics"])
    assert model_metrics["target"] == "distance_weighted_efficiency"
    assert model_metrics["features"]
    assert set(model_metrics["features"]) <= set(processed["running_features_table"].columns)

    for metric_name in required_test_metrics:
        value = model_metrics["test_metrics"][metric_name]
        assert math.isfinite(value), metric_name
        assert value >= 0, metric_name


def test_feature_importance_matches_model_feature_list(model_metrics: dict) -> None:
    importance = pd.read_csv(MODEL_ARTIFACTS / "feature_importance.csv")

    assert set(importance["feature"]) == set(model_metrics["features"])
    assert importance["feature"].is_unique
    assert importance["mae_increase_when_shuffled"].notna().all()


def test_test_predictions_match_chronological_holdout(
    model_metrics: dict,
    processed: dict[str, pd.DataFrame],
) -> None:
    features = processed["running_features_table"].copy()
    features["start_time_local"] = pd.to_datetime(features["start_time_local"], errors="coerce")
    features = features[features["is_continuous_model_candidate"]].copy()
    features = features.dropna(subset=[model_metrics["target"]]).sort_values("start_time_local").reset_index(drop=True)

    train_end = int(len(features) * 0.70)
    expected_test = features.iloc[train_end:][["activityId", "start_time_local", model_metrics["target"]]].reset_index(drop=True)

    predictions = pd.read_csv(MODEL_ARTIFACTS / "test_predictions.csv")
    predictions["start_time_local"] = pd.to_datetime(predictions["start_time_local"], errors="coerce")

    assert len(predictions) == len(expected_test)
    assert predictions["activityId"].tolist() == expected_test["activityId"].tolist()
    assert predictions["start_time_local"].is_monotonic_increasing

    for column in [model_metrics["target"], "prediction", "residual"]:
        assert column in predictions.columns
        assert np.isfinite(predictions[column]).all(), column

    expected_residual = predictions[model_metrics["target"]] - predictions["prediction"]
    assert np.allclose(predictions["residual"], expected_residual)


def test_metrics_row_counts_match_processed_data(model_metrics: dict, processed: dict[str, pd.DataFrame]) -> None:
    features = processed["running_features_table"].copy()
    continuous = features[features["is_continuous_model_candidate"]].dropna(subset=[model_metrics["target"]])
    rows = model_metrics["rows"]

    assert rows["continuous"] == len(continuous)
    assert rows["final_train"] + rows["test"] == rows["continuous"]
    assert rows["train_for_tuning"] + rows["validation_for_tuning"] == rows["final_train"]
