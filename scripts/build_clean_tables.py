from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd


RAW = Path("data/DI_CONNECT")
OUT = Path("data/processed")

FITNESS = RAW / "DI-Connect-Fitness"
WELLNESS = RAW / "DI-Connect-Wellness"
AGGREGATOR = RAW / "DI-Connect-Aggregator"
METRICS = RAW / "DI-Connect-Metrics"


def load_wrapped_export(paths: list[Path], key: str) -> pd.DataFrame:
    rows = []
    for path in paths:
        data = json.loads(path.read_text())
        for item in data[0].get(key, []):
            row = dict(item)
            row["_source_file"] = path.name
            rows.append(row)
    return pd.DataFrame(rows)


def load_json_rows(paths: list[Path]) -> pd.DataFrame:
    rows = []
    for path in paths:
        data = json.loads(path.read_text())
        for item in data:
            if isinstance(item, dict) and item:
                row = dict(item)
                row["_source_file"] = path.name
                rows.append(row)
    return pd.DataFrame(rows)


def coerce_numeric(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    for column in columns:
        if column in df.columns:
            df[column] = pd.to_numeric(df[column], errors="coerce")
    return df


def format_pr_value(record_type: str, value: float) -> str | float:
    if pd.isna(value):
        return np.nan
    if "Run" in record_type and record_type.startswith("Best"):
        minutes = int(value // 60)
        seconds = value - minutes * 60
        return f"{minutes}:{seconds:05.2f}"
    if "Farthest" in record_type or "Elevation" in record_type:
        return f"{value / 1000:.2f} km" if value >= 1000 else f"{value:.0f} m"
    if "Steps" in record_type:
        return f"{value:,.0f} steps"
    return f"{value:g}"


OUT.mkdir(parents=True, exist_ok=True)

activity_files = sorted(FITNESS.glob("*_summarizedActivities.json"))
activities = load_wrapped_export(activity_files, "summarizedActivitiesExport")

activity_numeric_cols = [
    "activityId",
    "userProfileId",
    "timeZoneId",
    "beginTimestamp",
    "eventTypeId",
    "startTimeGmt",
    "startTimeLocal",
    "duration",
    "distance",
    "avgSpeed",
    "maxSpeed",
    "avgHr",
    "maxHr",
    "minHr",
    "steps",
    "calories",
    "bmrCalories",
    "aerobicTrainingEffect",
    "anaerobicTrainingEffect",
    "avgFractionalCadence",
    "maxFractionalCadence",
    "elapsedDuration",
    "movingDuration",
    "deviceId",
    "lapCount",
    "waterEstimated",
    "activeSets",
    "totalSets",
    "totalReps",
    "moderateIntensityMinutes",
    "vigorousIntensityMinutes",
    "differenceBodyBattery",
    "hrTimeInZone_0",
    "hrTimeInZone_1",
    "hrTimeInZone_2",
    "hrTimeInZone_3",
    "hrTimeInZone_4",
    "hrTimeInZone_5",
    "hrTimeInZone_6",
    "elevationGain",
    "elevationLoss",
    "avgRunCadence",
    "maxRunCadence",
    "startLongitude",
    "startLatitude",
    "avgStrideLength",
    "vO2MaxValue",
    "minElevation",
    "maxElevation",
    "avgDoubleCadence",
    "maxDoubleCadence",
    "maxVerticalSpeed",
    "endLongitude",
    "endLatitude",
    "maxLatitude",
    "maxLongitude",
    "minLatitude",
    "minLongitude",
    "workoutFeel",
]
activities = coerce_numeric(activities, activity_numeric_cols)

activities["start_time_gmt"] = pd.to_datetime(activities["startTimeGmt"], unit="ms", utc=True, errors="coerce")
activities["start_time_local"] = pd.to_datetime(activities["startTimeLocal"], unit="ms", errors="coerce")
activities["activity_date"] = activities["start_time_local"].dt.date.astype("string")
activities["year_month"] = activities["start_time_local"].dt.to_period("M").astype("string")
activities["weekday"] = activities["start_time_local"].dt.day_name()

activities["duration_min"] = activities["duration"] / 60000
activities["elapsed_min"] = activities["elapsedDuration"] / 60000
activities["moving_min"] = activities["movingDuration"] / 60000
activities["distance_km"] = activities["distance"] / 100000
activities["avg_speed_mps"] = activities["avgSpeed"] * 10
activities["max_speed_mps"] = activities["maxSpeed"] * 10
activities["avg_speed_kmh"] = activities["avg_speed_mps"] * 3.6
activities["max_speed_kmh"] = activities["max_speed_mps"] * 3.6
activities["pace_min_per_km"] = np.where(
    (activities["distance_km"] > 0) & (activities["elapsed_min"] > 0),
    activities["elapsed_min"] / activities["distance_km"],
    np.nan,
)

for raw_col, clean_col in [
    ("elevationGain", "elevation_gain_m"),
    ("elevationLoss", "elevation_loss_m"),
    ("minElevation", "min_elevation_m"),
    ("maxElevation", "max_elevation_m"),
]:
    activities[clean_col] = activities[raw_col] / 100

activities["elevation_gain_m_per_km"] = np.where(
    activities["distance_km"] > 0,
    activities["elevation_gain_m"] / activities["distance_km"],
    np.nan,
)
activities["is_running"] = activities["activityType"].isin(["running", "treadmill_running"]) | activities["sportType"].eq("RUNNING")
activities["is_treadmill"] = activities["activityType"].eq("treadmill_running")
activities["has_gps"] = activities[["startLatitude", "startLongitude"]].notna().all(axis=1)

zone_min_cols = []
for i in range(7):
    src = f"hrTimeInZone_{i}"
    dst = f"hr_zone_{i}_min"
    activities[dst] = activities[src] / 60000
    zone_min_cols.append(dst)

activities["hr_zone_total_min"] = activities[zone_min_cols].sum(axis=1)
for i in range(7):
    col = f"hr_zone_{i}_min"
    activities[f"hr_zone_{i}_pct"] = np.where(
        activities["hr_zone_total_min"] > 0,
        activities[col] / activities["hr_zone_total_min"],
        np.nan,
    )

activities["hr_zone_4_plus_pct"] = activities[["hr_zone_4_pct", "hr_zone_5_pct", "hr_zone_6_pct"]].sum(axis=1)
activities = activities.sort_values(["start_time_local", "activityId"]).reset_index(drop=True)

runs = activities[activities["is_running"] & (activities["distance_km"] > 0)].copy().reset_index(drop=True)
runs["run_index"] = np.arange(1, len(runs) + 1)
runs["days_since_previous_run"] = runs["start_time_local"].diff().dt.total_seconds() / 86400

run_series = runs.set_index("start_time_local")
for window in ["7D", "28D"]:
    prefix = window.lower()
    runs[f"rolling_{prefix}_run_distance_km_prior"] = run_series["distance_km"].rolling(window, closed="left").sum().reset_index(drop=True)
    runs[f"rolling_{prefix}_run_duration_min_prior"] = run_series["duration_min"].rolling(window, closed="left").sum().reset_index(drop=True)

runs["rolling_28d_avg_pace_prior"] = run_series["pace_min_per_km"].rolling("28D", closed="left").mean().reset_index(drop=True)
runs["rolling_28d_avg_hr_prior"] = run_series["avgHr"].rolling("28D", closed="left").mean().reset_index(drop=True)

personal_records = load_wrapped_export(sorted(FITNESS.glob("*_personalRecord.json")), "personalRecords")
personal_records = coerce_numeric(personal_records, ["personalRecordId", "activityId", "value"])
personal_records["pr_start_time_gmt"] = pd.to_datetime(personal_records["prStartTimeGMT"], errors="coerce", utc=True)
personal_records["created_time"] = pd.to_datetime(personal_records["createdDate"], errors="coerce", utc=True)
personal_records["value_unit_guess"] = np.select(
    [
        personal_records["personalRecordType"].str.startswith("Best") & personal_records["personalRecordType"].str.contains("Run"),
        personal_records["personalRecordType"].str.contains("Farthest"),
        personal_records["personalRecordType"].str.contains("Steps"),
    ],
    ["seconds", "meters", "steps"],
    default="record-specific",
)
personal_records["value_display"] = personal_records.apply(
    lambda row: format_pr_value(row["personalRecordType"], row["value"]),
    axis=1,
)

sleep = load_json_rows(sorted(WELLNESS.glob("*sleepData.json")))
sleep = sleep[sleep["calendarDate"].notna()].copy()
sleep_scores = pd.json_normalize(sleep["sleepScores"]).add_prefix("sleep_score_")
sleep = pd.concat([sleep.drop(columns=["sleepScores", "napList"], errors="ignore"), sleep_scores], axis=1)
sleep_numeric_cols = [
    c
    for c in sleep.columns
    if c.endswith("Seconds")
    or c.startswith("sleep_score_")
    or c in ["averageRespiration", "lowestRespiration", "highestRespiration", "awakeCount", "avgSleepStress", "restlessMomentCount"]
]
sleep = coerce_numeric(sleep, sleep_numeric_cols)
sleep["calendar_date"] = pd.to_datetime(sleep["calendarDate"], errors="coerce").dt.date.astype("string")
sleep["sleep_start_gmt"] = pd.to_datetime(sleep["sleepStartTimestampGMT"], errors="coerce", utc=True)
sleep["sleep_end_gmt"] = pd.to_datetime(sleep["sleepEndTimestampGMT"], errors="coerce", utc=True)
sleep["total_sleep_hours"] = sleep[["deepSleepSeconds", "lightSleepSeconds", "remSleepSeconds"]].sum(axis=1, min_count=1) / 3600
sleep["time_in_bed_hours"] = sleep[["deepSleepSeconds", "lightSleepSeconds", "remSleepSeconds", "awakeSleepSeconds"]].sum(axis=1, min_count=1) / 3600

health_raw = load_json_rows(sorted(WELLNESS.glob("*healthStatusData.json")))
health_rows = []
for _, row in health_raw.iterrows():
    out = {"calendar_date": row.get("calendarDate"), "outliersCount": row.get("outliersCount"), "_source_file": row.get("_source_file")}
    for metric in row.get("metrics") or []:
        mtype = str(metric.get("type", "")).lower()
        if mtype:
            out[f"health_{mtype}_value"] = metric.get("value")
            out[f"health_{mtype}_status"] = metric.get("status")
            out[f"health_{mtype}_percentage"] = metric.get("percentage")
            out[f"health_{mtype}_baseline_upper"] = metric.get("baselineUpperLimit")
            out[f"health_{mtype}_baseline_lower"] = metric.get("baselineLowerLimit")
    health_rows.append(out)
health = pd.DataFrame(health_rows)
health["calendar_date"] = pd.to_datetime(health["calendar_date"], errors="coerce").dt.date.astype("string")
health = coerce_numeric(health, [c for c in health.columns if c.startswith("health_") and not c.endswith("_status")] + ["outliersCount"])

uds = load_json_rows(sorted(AGGREGATOR.glob("UDSFile_*.json")))
uds["calendar_date"] = pd.to_datetime(uds["calendarDate"], errors="coerce").dt.date.astype("string")

for nested in ["allDayStress", "bodyBattery", "hydration", "respiration"]:
    flat_rows = []
    for value in uds.get(nested, pd.Series([None] * len(uds))):
        out = {}
        if isinstance(value, dict):
            if nested == "allDayStress":
                total = next((x for x in value.get("aggregatorList", []) if x.get("type") == "TOTAL"), {})
                for k, v in total.items():
                    if k != "type":
                        out[f"stress_{k}"] = v
            elif nested == "bodyBattery":
                for k in ["chargedValue", "drainedValue"]:
                    out[f"body_battery_{k}"] = value.get(k)
                for stat in value.get("bodyBatteryStatList", []):
                    typ = str(stat.get("bodyBatteryStatType", "")).lower()
                    if typ:
                        out[f"body_battery_{typ}"] = stat.get("statsValue")
            elif nested == "hydration":
                for k in ["valueInML", "activityIntakeInML", "goalInML", "sweatLossInML", "adjustedGoalInML"]:
                    out[f"hydration_{k}"] = value.get(k)
            elif nested == "respiration":
                for k in ["avgWakingRespirationValue", "highestRespirationValue", "lowestRespirationValue", "latestRespirationValue"]:
                    out[f"respiration_{k}"] = value.get(k)
        flat_rows.append(out)
    uds = pd.concat([uds, pd.DataFrame(flat_rows, index=uds.index)], axis=1)

uds = uds.drop(columns=["allDayStress", "bodyBattery", "hydration", "respiration", "bodyBatteryFeedback"], errors="ignore")
non_numeric_uds = [
    "calendarDate",
    "calendar_date",
    "uuid",
    "wellnessStartTimeGmt",
    "wellnessEndTimeGmt",
    "wellnessStartTimeLocal",
    "wellnessEndTimeLocal",
    "_source_file",
]
uds = coerce_numeric(uds, [c for c in uds.columns if c not in non_numeric_uds])

fitness_age = load_json_rows([WELLNESS / "134635249_fitnessAgeData.json"])
fitness_age["calendar_date"] = pd.to_datetime(fitness_age["asOfDateGmt"], errors="coerce").dt.date.astype("string")
fitness_age = coerce_numeric(fitness_age, ["rhr", "totalVigorousDays", "totalVigorousIMs", "biometricVo2Max", "vo2MaxForHealthyActive"])
fitness_age_keep = ["calendar_date", "rhr", "totalVigorousDays", "totalVigorousIMs", "vo2MaxForHealthyActive"]

metrics = load_json_rows(sorted(METRICS.glob("MetricsMaxMetData_*.json")))
metrics["calendar_date"] = pd.to_datetime(metrics["calendarDate"], errors="coerce").dt.date.astype("string")
metrics = coerce_numeric(metrics, ["vo2MaxValue", "maxMet"])
metrics_running = metrics[metrics["sport"].eq("RUNNING")].sort_values("updateTimestamp").drop_duplicates("calendar_date", keep="last")
metrics_running = metrics_running[["calendar_date", "vo2MaxValue", "maxMet"]].rename(
    columns={
        "vo2MaxValue": "metrics_running_vo2max",
        "maxMet": "metrics_running_max_met",
    }
)

daily_context = uds.merge(sleep.drop(columns=["calendarDate"], errors="ignore"), on="calendar_date", how="outer", suffixes=("", "_sleep"))
daily_context = daily_context.merge(health, on="calendar_date", how="outer", suffixes=("", "_health"))
daily_context = daily_context.merge(fitness_age[fitness_age_keep], on="calendar_date", how="outer")
daily_context = daily_context.merge(metrics_running, on="calendar_date", how="outer")
daily_context = daily_context.sort_values("calendar_date").reset_index(drop=True)

model_context_cols = [
    "calendar_date",
    "totalSteps",
    "activeSeconds",
    "highlyActiveSeconds",
    "moderateIntensityMinutes",
    "vigorousIntensityMinutes",
    "restingHeartRate",
    "currentDayRestingHeartRate",
    "body_battery_chargedValue",
    "body_battery_drainedValue",
    "body_battery_sleepend",
    "body_battery_duringsleep",
    "body_battery_endofday",
    "body_battery_highest",
    "body_battery_lowest",
    "stress_averageStressLevel",
    "stress_maxStressLevel",
    "stress_stressDuration",
    "stress_restDuration",
    "stress_highDuration",
    "total_sleep_hours",
    "time_in_bed_hours",
    "avgSleepStress",
    "sleep_score_overallScore",
    "sleep_score_recoveryScore",
    "sleep_score_restfulnessScore",
    "health_hrv_value",
    "health_hr_value",
    "health_respiration_value",
    "metrics_running_vo2max",
    "metrics_running_max_met",
]
model_context_cols = [c for c in model_context_cols if c in daily_context.columns]

running_model_table = runs.copy()
running_model_table["calendar_date"] = pd.to_datetime(running_model_table["activity_date"], errors="coerce").dt.date.astype("string")
running_model_table = running_model_table.merge(daily_context[model_context_cols], on="calendar_date", how="left", suffixes=("", "_daily"))

activities.to_csv(OUT / "activities_clean.csv", index=False)
runs.to_csv(OUT / "runs_clean.csv", index=False)
daily_context.to_csv(OUT / "daily_context_clean.csv", index=False)
running_model_table.to_csv(OUT / "running_model_table.csv", index=False)
personal_records.to_csv(OUT / "personal_records_clean.csv", index=False)

print(f"Wrote {OUT / 'activities_clean.csv'}: {activities.shape[0]} rows, {activities.shape[1]} columns")
print(f"Wrote {OUT / 'runs_clean.csv'}: {runs.shape[0]} rows, {runs.shape[1]} columns")
print(f"Wrote {OUT / 'daily_context_clean.csv'}: {daily_context.shape[0]} rows, {daily_context.shape[1]} columns")
print(f"Wrote {OUT / 'running_model_table.csv'}: {running_model_table.shape[0]} rows, {running_model_table.shape[1]} columns")
print(f"Wrote {OUT / 'personal_records_clean.csv'}: {personal_records.shape[0]} rows, {personal_records.shape[1]} columns")
