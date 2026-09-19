from __future__ import annotations

"""Contracts for processed Garmin tables.

These tests avoid exact row counts because the Garmin export will grow.
They check stable invariants such as required columns, unique activity IDs,
valid dates, plausible run values, and boolean-like flag columns.
"""

import numpy as np
import pandas as pd

from conftest import PROCESSED


EXPECTED_PROCESSED_FILES = {
    "activities_clean.csv",
    "runs_clean.csv",
    "daily_context_clean.csv",
    "running_model_table.csv",
    "runs_fit_classified_review.csv",
    "running_modeling_table.csv",
    "running_features_table.csv",
}

REQUIRED_COLUMNS = {
    "activities_clean": {
        "activityId",
        "activityType",
        "start_time_local",
        "activity_date",
        "duration_min",
        "distance_km",
        "pace_min_per_km",
        "avgHr",
        "is_running",
        "is_treadmill",
        "has_gps",
    },
    "runs_clean": {
        "activityId",
        "run_index",
        "start_time_local",
        "activity_date",
        "duration_min",
        "distance_km",
        "pace_min_per_km",
        "avgHr",
        "rolling_7d_run_distance_km_prior",
        "rolling_28d_avg_pace_prior",
    },
    "daily_context_clean": {
        "calendar_date",
        "restingHeartRate",
        "body_battery_sleepend",
        "stress_averageStressLevel",
        "total_sleep_hours",
        "health_hrv_value",
    },
    "runs_fit_classified_review": {
        "activityId",
        "run_type_fit",
        "is_interval_like_fit",
        "fit_match_quality",
        "structured_short_lap_count_fit",
        "threshold_effort_flag",
    },
    "running_modeling_table": {
        "activityId",
        "run_sequence",
        "run_type_fit",
        "is_continuous_model_candidate",
        "is_clean_aerobic_candidate",
        "is_interval_like_fit",
        "distance_km",
        "duration_min",
        "pace_min_per_km",
        "avgHr",
    },
    "running_features_table": {
        "activityId",
        "start_time_local",
        "run_type_fit",
        "is_continuous_model_candidate",
        "distance_km",
        "duration_min",
        "pace_min_per_km",
        "avgHr",
        "speed_m_per_min",
        "efficiency_factor",
        "distance_weighted_efficiency",
        "banister_trimp",
        "rolling_7d_trimp_prior",
        "rolling_42d_trimp_prior",
        "acute_chronic_trimp_ratio",
    },
}

ONE_ROW_PER_ACTIVITY_TABLES = [
    "activities_clean",
    "runs_clean",
    "running_model_table",
    "runs_fit_classified_review",
    "running_modeling_table",
    "running_features_table",
]

BOOLEAN_LIKE_VALUES = {True, False, 1, 0, "True", "False", "true", "false"}


def assert_boolean_like(series: pd.Series) -> None:
    values = set(series.dropna().unique())
    assert values <= BOOLEAN_LIKE_VALUES


def test_expected_processed_files_exist_and_are_nonempty(processed: dict[str, pd.DataFrame]) -> None:
    existing_files = {path.name for path in PROCESSED.glob("*.csv")}
    assert EXPECTED_PROCESSED_FILES <= existing_files

    for filename in EXPECTED_PROCESSED_FILES:
        table_name = filename.removesuffix(".csv")
        assert table_name in processed
        assert not processed[table_name].empty


def test_required_columns_exist(processed: dict[str, pd.DataFrame]) -> None:
    for table_name, required_columns in REQUIRED_COLUMNS.items():
        missing = required_columns - set(processed[table_name].columns)
        assert not missing, f"{table_name} missing columns: {sorted(missing)}"


def test_one_row_per_activity_tables_have_unique_activity_ids(processed: dict[str, pd.DataFrame]) -> None:
    for table_name in ONE_ROW_PER_ACTIVITY_TABLES:
        df = processed[table_name]
        assert df["activityId"].notna().all(), table_name
        assert df["activityId"].is_unique, table_name


def test_run_tables_have_basic_numeric_sanity(processed: dict[str, pd.DataFrame]) -> None:
    for table_name in ["runs_clean", "running_modeling_table", "running_features_table"]:
        df = processed[table_name]
        parsed_times = pd.to_datetime(df["start_time_local"], errors="coerce")

        assert parsed_times.notna().all(), table_name
        assert (df["distance_km"] > 0).all(), table_name
        assert (df["duration_min"] > 0).all(), table_name
        assert (df["pace_min_per_km"].dropna() > 0).all(), table_name
        assert df["avgHr"].dropna().between(40, 230).all(), table_name
        assert np.isfinite(df["distance_km"]).all(), table_name
        assert np.isfinite(df["duration_min"]).all(), table_name


def test_run_pace_uses_elapsed_time(processed: dict[str, pd.DataFrame]) -> None:
    for table_name in ["runs_clean", "running_modeling_table", "running_features_table"]:
        df = processed[table_name]
        expected_pace = df["elapsed_min"] / df["distance_km"]

        assert np.allclose(df["pace_min_per_km"], expected_pace, equal_nan=True), table_name


def test_boolean_contract_columns_are_boolean_like(processed: dict[str, pd.DataFrame]) -> None:
    boolean_columns = {
        "runs_fit_classified_review": [
            "is_interval_like_fit",
            "is_treadmill",
            "pr_5k",
            "pr_10k",
            "pr_longest_distance",
            "has_selected_pr",
            "threshold_effort_flag",
            "pr_or_threshold_flag",
        ],
        "running_modeling_table": [
            "is_continuous_model_candidate",
            "is_clean_aerobic_candidate",
            "is_interval_like_fit",
            "is_treadmill",
            "has_selected_pr",
            "threshold_effort_flag",
            "pr_or_threshold_flag",
            "has_gps",
        ],
    }

    for table_name, columns in boolean_columns.items():
        for column in columns:
            assert_boolean_like(processed[table_name][column])
