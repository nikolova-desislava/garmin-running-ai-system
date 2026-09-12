from __future__ import annotations

import zipfile
from pathlib import Path
from zoneinfo import ZoneInfo

import joblib
import numpy as np
import pandas as pd

from classify_runs_from_fit import classify_from_fit, summarize_fit


NEW_ACTIVITY_DIR = Path("data/new_activities")
FEATURE_TABLE = Path("data/processed/running_features_table.csv")
MODEL_PATH = Path("artifacts/models/v1_running_performance/model.joblib")
OUTPUT = Path("artifacts/models/v1_running_performance/new_activity_predictions.csv")
LOCAL_TZ = ZoneInfo("Europe/Berlin")

TARGET = "distance_weighted_efficiency"
FEATURES = [
    "days_since_first_run",
    "days_since_previous_run",
    "elevation_gain_m_per_km",
    "rolling_7d_run_distance_km_prior",
    "rolling_7d_run_duration_min_prior",
    "rolling_28d_run_distance_km_prior",
    "rolling_28d_run_duration_min_prior",
    "rolling_28d_avg_pace_prior",
    "rolling_28d_avg_hr_prior",
    "rolling_7d_trimp_prior",
    "rolling_42d_trimp_prior",
    "acute_chronic_trimp_ratio",
]


def load_new_fit_summaries() -> pd.DataFrame:
    rows = []
    for path in sorted(NEW_ACTIVITY_DIR.glob("*")):
        if path.suffix.lower() == ".fit":
            summary = summarize_fit(path.name, path.read_bytes())
            if summary:
                summary["activityId"] = path.stem
                rows.append(summary)
        elif path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as zipf:
                for info in zipf.infolist():
                    if not info.filename.lower().endswith(".fit"):
                        continue
                    summary = summarize_fit(info.filename, zipf.read(info))
                    if summary:
                        summary["activityId"] = path.stem
                        rows.append(summary)

    new_runs = pd.DataFrame(rows)
    new_runs["start_time_utc"] = pd.to_datetime(new_runs["start_time_utc"], utc=True)
    new_runs["start_time_local"] = new_runs["start_time_utc"].dt.tz_convert(LOCAL_TZ).dt.tz_localize(None)
    return new_runs.sort_values("start_time_local").reset_index(drop=True)


history = pd.read_csv(FEATURE_TABLE)
history["start_time_local"] = pd.to_datetime(history["start_time_local"], errors="coerce")
history = history.sort_values("start_time_local").reset_index(drop=True)

new_runs = load_new_fit_summaries()
classified = new_runs.assign(fit_match_quality="matched").apply(classify_from_fit, axis=1, result_type="expand")
new_runs["run_type_fit"] = classified[0]
new_runs["fit_classification_reason"] = classified[1]
new_runs["is_interval_like_fit"] = classified[2]

new_runs["distance_km"] = new_runs["distance_km_fit"]
new_runs["duration_min"] = new_runs["timer_min_fit"]
new_runs["avgHr"] = new_runs["avg_hr_fit"]
new_runs["maxHr"] = new_runs["max_hr_fit"]
new_runs["pace_min_per_km"] = new_runs["duration_min"] / new_runs["distance_km"]
new_runs["speed_m_per_min"] = new_runs["distance_km"] * 1000 / new_runs["duration_min"]
new_runs["elevation_gain_m"] = new_runs["elevation_gain_m_fit"].fillna(0)
new_runs["elevation_gain_m_per_km"] = new_runs["elevation_gain_m"] / new_runs["distance_km"]
new_runs["efficiency_factor"] = new_runs["speed_m_per_min"] / new_runs["avgHr"]
new_runs[TARGET] = new_runs["efficiency_factor"] * np.log1p(new_runs["distance_km"])

max_hr_estimate = max(float(history["maxHr"].max()), float(new_runs["maxHr"].max()), 190.0)
resting_hr = float(history["restingHeartRate"].dropna().iloc[-1])
new_runs["restingHeartRate"] = resting_hr
new_runs["avg_hr_reserve_ratio"] = ((new_runs["avgHr"] - resting_hr) / (max_hr_estimate - resting_hr)).clip(0, 1)
new_runs["banister_trimp"] = (
    new_runs["duration_min"]
    * new_runs["avg_hr_reserve_ratio"]
    * (0.64 * np.exp(1.92 * new_runs["avg_hr_reserve_ratio"]))
)

combined = pd.concat(
    [
        history[["activityId", "start_time_local", "distance_km", "duration_min", "pace_min_per_km", "avgHr", "banister_trimp"]].assign(source="history"),
        new_runs[["activityId", "start_time_local", "distance_km", "duration_min", "pace_min_per_km", "avgHr", "banister_trimp"]].assign(source="new"),
    ],
    ignore_index=True,
).sort_values("start_time_local").reset_index(drop=True)

first_run_time = history["start_time_local"].min()
feature_rows = []
for row in new_runs.itertuples():
    prior = combined[combined["start_time_local"] < row.start_time_local].copy()
    previous_run_time = prior["start_time_local"].max()
    prior_7d = prior[prior["start_time_local"] >= row.start_time_local - pd.Timedelta(days=7)]
    prior_28d = prior[prior["start_time_local"] >= row.start_time_local - pd.Timedelta(days=28)]
    prior_42d = prior[prior["start_time_local"] >= row.start_time_local - pd.Timedelta(days=42)]

    rolling_7d_trimp_prior = prior_7d["banister_trimp"].sum()
    rolling_42d_trimp_prior = prior_42d["banister_trimp"].sum()

    feature_rows.append(
        {
            "activityId": row.activityId,
            "days_since_first_run": (row.start_time_local - first_run_time).total_seconds() / 86400,
            "days_since_previous_run": (row.start_time_local - previous_run_time).total_seconds() / 86400,
            "rolling_7d_run_distance_km_prior": prior_7d["distance_km"].sum(),
            "rolling_7d_run_duration_min_prior": prior_7d["duration_min"].sum(),
            "rolling_28d_run_distance_km_prior": prior_28d["distance_km"].sum(),
            "rolling_28d_run_duration_min_prior": prior_28d["duration_min"].sum(),
            "rolling_28d_avg_pace_prior": prior_28d["pace_min_per_km"].mean(),
            "rolling_28d_avg_hr_prior": prior_28d["avgHr"].mean(),
            "rolling_7d_trimp_prior": rolling_7d_trimp_prior,
            "rolling_42d_trimp_prior": rolling_42d_trimp_prior,
            "acute_chronic_trimp_ratio": rolling_7d_trimp_prior / rolling_42d_trimp_prior if rolling_42d_trimp_prior else np.nan,
        }
    )

new_features = new_runs.merge(pd.DataFrame(feature_rows), on="activityId", how="left")
model = joblib.load(MODEL_PATH)

predict_mask = new_features["run_type_fit"].eq("continuous")
new_features["prediction_status"] = np.where(predict_mask, "predicted", "excluded_interval")
new_features["prediction"] = np.nan
new_features.loc[predict_mask, "prediction"] = model.predict(new_features.loc[predict_mask, FEATURES])
new_features["error_actual_minus_predicted"] = new_features[TARGET] - new_features["prediction"]

output_cols = [
    "activityId",
    "start_time_local",
    "sport",
    "sub_sport",
    "run_type_fit",
    "prediction_status",
    "distance_km",
    "duration_min",
    "pace_min_per_km",
    "avgHr",
    TARGET,
    "prediction",
    "error_actual_minus_predicted",
    "fit_classification_reason",
] + FEATURES

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
new_features[output_cols].to_csv(OUTPUT, index=False)

print(f"New activities parsed: {len(new_features)}")
print(new_features[["activityId", "start_time_local", "run_type_fit", "distance_km", "pace_min_per_km", "avgHr", "prediction_status"]].to_string(index=False))

predicted = new_features[predict_mask].copy()
if predicted.empty:
    print("\nNo continuous runs to predict with the v1 model.")
else:
    print("\nContinuous run predictions:")
    print(predicted[["activityId", "start_time_local", TARGET, "prediction", "error_actual_minus_predicted"]].to_string(index=False))

print(f"\nWrote {OUTPUT}")
