from __future__ import annotations

"""Contracts for model-facing running features.

These tests check documented feature formulas, plausible feature values,
prior-only rolling-window behavior, and a denylist for obvious leaky or
target-derived v1 model features.
"""

import numpy as np
import pandas as pd


KNOWN_LEAKY_OR_TARGET_DERIVED_FEATURES = {
    "avgHr",
    "maxHr",
    "distance_km",
    "duration_min",
    "elapsed_min",
    "moving_min",
    "pace_min_per_km",
    "avg_speed_kmh",
    "speed_m_per_min",
    "efficiency_factor",
    "distance_weighted_efficiency",
    "banister_trimp",
    "hr_zone_4_plus_pct",
    "aerobicTrainingEffect",
    "anaerobicTrainingEffect",
    "body_battery_endofday",
    "body_battery_mostrecent",
    "totalSteps",
    "activeSeconds",
    "highlyActiveSeconds",
    "stress_stressDuration",
    "stress_highDuration",
}


def prior_window_sum(
    df: pd.DataFrame,
    value_col: str,
    window_days: int,
    empty_value: float,
) -> pd.Series:
    values = []
    for row in df.itertuples():
        start = row.start_time_local - pd.Timedelta(days=window_days)
        mask = (df["start_time_local"] < row.start_time_local) & (df["start_time_local"] >= start)
        prior_values = df.loc[mask, value_col]
        if prior_values.dropna().empty:
            values.append(empty_value)
        else:
            values.append(prior_values.sum(skipna=True))
    return pd.Series(values, index=df.index)


def prior_window_mean(df: pd.DataFrame, value_col: str, window_days: int) -> pd.Series:
    values = []
    for row in df.itertuples():
        start = row.start_time_local - pd.Timedelta(days=window_days)
        mask = (df["start_time_local"] < row.start_time_local) & (df["start_time_local"] >= start)
        values.append(df.loc[mask, value_col].mean())
    return pd.Series(values, index=df.index)


def assert_numeric_close(actual: pd.Series, expected: pd.Series, name: str) -> None:
    actual_values = actual.astype(float).to_numpy()
    expected_values = expected.astype(float).to_numpy()
    assert np.allclose(actual_values, expected_values, equal_nan=True), name


def test_efficiency_features_match_documented_formulas(processed: dict[str, pd.DataFrame]) -> None:
    features = processed["running_features_table"].copy()

    expected_speed_m_per_min = features["distance_km"] * 1000 / features["duration_min"]
    expected_efficiency = expected_speed_m_per_min / features["avgHr"]
    expected_distance_weighted = expected_efficiency * np.log1p(features["distance_km"])

    assert_numeric_close(features["speed_m_per_min"], expected_speed_m_per_min, "speed_m_per_min")
    assert_numeric_close(features["efficiency_factor"], expected_efficiency, "efficiency_factor")
    assert_numeric_close(
        features["distance_weighted_efficiency"],
        expected_distance_weighted,
        "distance_weighted_efficiency",
    )


def test_feature_values_are_finite_and_plausible(processed: dict[str, pd.DataFrame]) -> None:
    features = processed["running_features_table"]

    positive_columns = [
        "speed_m_per_min",
        "efficiency_factor",
        "distance_weighted_efficiency",
        "banister_trimp",
    ]
    nonnegative_columns = [
        "rolling_7d_trimp_prior",
        "rolling_42d_trimp_prior",
        "acute_chronic_trimp_ratio",
    ]

    for column in positive_columns:
        values = features[column].dropna()
        assert np.isfinite(values).all(), column
        assert (values > 0).all(), column

    for column in nonnegative_columns:
        values = features[column].dropna()
        assert np.isfinite(values).all(), column
        assert (values >= 0).all(), column


def test_prior_rolling_features_use_only_earlier_runs(processed: dict[str, pd.DataFrame]) -> None:
    """Recompute selected rolling features with explicit left-closed windows."""
    features = processed["running_features_table"].copy()
    features["start_time_local"] = pd.to_datetime(features["start_time_local"], errors="coerce")
    features = features.sort_values("start_time_local").reset_index(drop=True)

    checks = {
        "rolling_7d_run_distance_km_prior": prior_window_sum(features, "distance_km", 7, np.nan),
        "rolling_7d_run_duration_min_prior": prior_window_sum(features, "duration_min", 7, np.nan),
        "rolling_28d_run_distance_km_prior": prior_window_sum(features, "distance_km", 28, np.nan),
        "rolling_28d_run_duration_min_prior": prior_window_sum(features, "duration_min", 28, np.nan),
        "rolling_28d_avg_pace_prior": prior_window_mean(features, "pace_min_per_km", 28),
        "rolling_28d_avg_hr_prior": prior_window_mean(features, "avgHr", 28),
        "rolling_7d_trimp_prior": prior_window_sum(features, "banister_trimp", 7, 0.0),
        "rolling_42d_trimp_prior": prior_window_sum(features, "banister_trimp", 42, 0.0),
    }

    for column, expected in checks.items():
        assert_numeric_close(features[column], expected, column)


def test_v1_model_features_exclude_known_leaky_or_target_derived_fields(model_metrics: dict) -> None:
    model_features = set(model_metrics["features"])
    forbidden = model_features & KNOWN_LEAKY_OR_TARGET_DERIVED_FEATURES

    assert not forbidden, f"Model feature list includes leaky/current-run fields: {sorted(forbidden)}"
