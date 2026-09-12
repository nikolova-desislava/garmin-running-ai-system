from __future__ import annotations

from pathlib import Path

import pandas as pd


PROCESSED = Path("data/processed")
RUNNING_MODEL_TABLE = PROCESSED / "running_model_table.csv"
FIT_CLASSIFICATION_TABLE = PROCESSED / "runs_fit_classified_review.csv"
OUTPUT = PROCESSED / "running_modeling_table.csv"


BASE_COLUMNS = [
    # Identifiers and timing
    "activityId",
    "run_index",
    "name",
    "locationName",
    "start_time_local",
    "activity_date",
    "weekday",
    # Core completed-run metrics
    "distance_km",
    "duration_min",
    "elapsed_min",
    "moving_min",
    "pace_min_per_km",
    "avg_speed_kmh",
    "avgHr",
    "maxHr",
    "hr_zone_4_plus_pct",
    "aerobicTrainingEffect",
    "avgRunCadence",
    "avgStrideLength",
    "elevation_gain_m",
    "elevation_gain_m_per_km",
    "is_treadmill",
    "has_gps",
    # Prior-only training history features
    "days_since_previous_run",
    "rolling_7d_run_distance_km_prior",
    "rolling_7d_run_duration_min_prior",
    "rolling_28d_run_distance_km_prior",
    "rolling_28d_run_duration_min_prior",
    "rolling_28d_avg_pace_prior",
    "rolling_28d_avg_hr_prior",
    # Candidate recovery/context features
    "restingHeartRate",
    "body_battery_sleepend",
    "stress_averageStressLevel",
    "total_sleep_hours",
    "sleep_score_overallScore",
    "sleep_score_recoveryScore",
    "health_hrv_value",
    "metrics_running_vo2max",
    "metrics_running_max_met",
]

FIT_COLUMNS = [
    "activityId",
    "run_type_fit",
    "fit_classification_reason",
    "is_interval_like_fit",
    "fit_match_quality",
    "distance_km_fit",
    "timer_min_fit",
    "avg_hr_fit",
    "hr_range_fit",
    "structured_short_lap_count_fit",
    "fast_structured_short_lap_count_fit",
    "structured_short_lap_distances_m_fit",
    "structured_short_lap_paces_fit",
    "pr_5k",
    "pr_10k",
    "pr_longest_distance",
    "pr_types",
    "has_selected_pr",
    "threshold_effort_flag",
    "pr_or_threshold_flag",
]


def require_unique_activity_ids(df: pd.DataFrame, table_name: str) -> None:
    duplicate_count = df["activityId"].duplicated().sum()
    if duplicate_count:
        raise ValueError(f"{table_name} has {duplicate_count} duplicate activityId rows")


def select_existing(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    missing = [column for column in columns if column not in df.columns]
    if missing:
        raise KeyError(f"Missing required columns: {missing}")
    return df[columns].copy()


def build_modeling_table() -> pd.DataFrame:
    runs = pd.read_csv(RUNNING_MODEL_TABLE)
    fit = pd.read_csv(FIT_CLASSIFICATION_TABLE)

    require_unique_activity_ids(runs, RUNNING_MODEL_TABLE.name)
    require_unique_activity_ids(fit, FIT_CLASSIFICATION_TABLE.name)

    runs_selected = select_existing(runs, BASE_COLUMNS)
    fit_selected = select_existing(fit, FIT_COLUMNS)

    modeling = runs_selected.merge(
        fit_selected,
        on="activityId",
        how="left",
        validate="one_to_one",
    )

    missing_fit = modeling["run_type_fit"].isna().sum()
    if missing_fit:
        raise ValueError(f"{missing_fit} runs did not match a FIT classification row")

    modeling["start_time_local"] = pd.to_datetime(modeling["start_time_local"], errors="coerce")
    first_run_time = modeling["start_time_local"].min()
    modeling["days_since_first_run"] = (modeling["start_time_local"] - first_run_time).dt.total_seconds() / 86400
    modeling["run_sequence"] = modeling["start_time_local"].rank(method="first").astype(int)

    modeling["is_continuous_model_candidate"] = modeling["run_type_fit"].eq("continuous")
    modeling["is_clean_aerobic_candidate"] = (
        modeling["is_continuous_model_candidate"]
        & ~modeling["is_treadmill"].astype(bool)
        & ~modeling["pr_or_threshold_flag"].astype(bool)
    )

    preferred_order = [
        "activityId",
        "run_index",
        "run_sequence",
        "start_time_local",
        "activity_date",
        "days_since_first_run",
        "weekday",
        "name",
        "locationName",
        "run_type_fit",
        "is_continuous_model_candidate",
        "is_clean_aerobic_candidate",
        "is_interval_like_fit",
        "is_treadmill",
        "has_selected_pr",
        "threshold_effort_flag",
        "pr_or_threshold_flag",
    ]
    remaining = [column for column in modeling.columns if column not in preferred_order]
    modeling = modeling[preferred_order + remaining]
    return modeling.sort_values("start_time_local").reset_index(drop=True)


def main() -> None:
    modeling = build_modeling_table()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    modeling.to_csv(OUTPUT, index=False)

    print(f"Wrote {OUTPUT}: {modeling.shape[0]} rows, {modeling.shape[1]} columns")
    print("\nRun type counts:")
    print(modeling["run_type_fit"].value_counts().to_string())
    print("\nModel candidate counts:")
    print(
        modeling[
            [
                "is_continuous_model_candidate",
                "is_clean_aerobic_candidate",
                "has_selected_pr",
                "threshold_effort_flag",
                "pr_or_threshold_flag",
            ]
        ]
        .sum()
        .to_string()
    )


if __name__ == "__main__":
    main()
