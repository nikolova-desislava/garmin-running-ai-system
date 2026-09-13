from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd


ARTIFACT_DIR = Path("artifacts/models/v1_running_performance")
FEATURE_TABLE = Path("data/processed/running_features_table.csv")
OUTPUT = Path("artifacts/agent_context/performance_report.md")


def fmt(value: float) -> str:
    return "" if pd.isna(value) else f"{value:.3f}"


def format_pace(value: float) -> str:
    if pd.isna(value):
        return ""
    minutes = int(value)
    seconds = int(round((value - minutes) * 60))
    if seconds == 60:
        minutes += 1
        seconds = 0
    return f"{minutes}:{seconds:02d}/km"


def markdown_table(df: pd.DataFrame) -> str:
    table = df.copy()
    for column in table.columns:
        if "pace_min_per_km" in column:
            table[column] = table[column].map(format_pace)
        elif pd.api.types.is_float_dtype(table[column]):
            table[column] = table[column].map(fmt)
        else:
            table[column] = table[column].fillna("").astype(str)
    header = "| " + " | ".join(table.columns) + " |"
    separator = "| " + " | ".join(["---"] * len(table.columns)) + " |"
    rows = ["| " + " | ".join(row) + " |" for row in table.astype(str).values]
    return "\n".join([header, separator] + rows)


def summarize_runs(df: pd.DataFrame) -> pd.Series:
    return pd.Series(
        {
            "runs": len(df),
            "avg_distance_km": df["distance_km"].mean(),
            "total_distance_km": df["distance_km"].sum(),
            "avg_pace_min_per_km": df["pace_min_per_km"].mean(),
            "avg_hr": df["avgHr"].mean(),
            "avg_score": df["distance_weighted_efficiency"].mean(),
            "max_score": df["distance_weighted_efficiency"].max(),
        }
    )


metrics = json.loads((ARTIFACT_DIR / "metrics.json").read_text())
feature_importance = pd.read_csv(ARTIFACT_DIR / "feature_importance.csv")
test_predictions = pd.read_csv(ARTIFACT_DIR / "test_predictions.csv")
test_predictions["start_time_local"] = pd.to_datetime(test_predictions["start_time_local"], errors="coerce")
test_predictions["abs_residual"] = test_predictions["residual"].abs()

runs = pd.read_csv(FEATURE_TABLE)
runs["start_time_local"] = pd.to_datetime(runs["start_time_local"], errors="coerce")
continuous = runs[runs["is_continuous_model_candidate"]].copy().sort_values("start_time_local")
continuous["month"] = continuous["start_time_local"].dt.to_period("M").astype(str)

new_predictions_path = ARTIFACT_DIR / "new_activity_predictions.csv"
new_predictions = pd.read_csv(new_predictions_path) if new_predictions_path.exists() else pd.DataFrame()
if not new_predictions.empty:
    new_predictions["start_time_local"] = pd.to_datetime(new_predictions["start_time_local"], errors="coerce")
    new_continuous = new_predictions[new_predictions["run_type_fit"].eq("continuous")].copy()
    if not new_continuous.empty:
        new_continuous["month"] = new_continuous["start_time_local"].dt.to_period("M").astype(str)
        trend_cols = [
            "activityId",
            "start_time_local",
            "distance_km",
            "duration_min",
            "pace_min_per_km",
            "avgHr",
            "distance_weighted_efficiency",
            "month",
        ] + metrics["features"]
        trend_cols = list(dict.fromkeys(trend_cols))
        continuous = pd.concat([continuous[trend_cols], new_continuous[trend_cols]], ignore_index=True)

continuous = continuous.sort_values("start_time_local").reset_index(drop=True)

monthly_summary = (
    continuous.groupby("month")
    .apply(summarize_runs, include_groups=False)
    .reset_index()
    .tail(12)
)

latest_date = continuous["start_time_local"].max()
recent_cutoff = latest_date - pd.DateOffset(months=6)
recent = continuous[continuous["start_time_local"] >= recent_cutoff].copy()
midpoint = recent_cutoff + (latest_date - recent_cutoff) / 2
recent_split = pd.DataFrame(
    [
        {"period": "first_half_last_6_months", **summarize_runs(recent[recent["start_time_local"] < midpoint]).to_dict()},
        {"period": "second_half_last_6_months", **summarize_runs(recent[recent["start_time_local"] >= midpoint]).to_dict()},
    ]
)

best_endurance = continuous.sort_values("distance_weighted_efficiency", ascending=False)[
    ["start_time_local", "distance_km", "pace_min_per_km", "avgHr", "distance_weighted_efficiency"]
].head(5)

pr_cols = [
    "start_time_local",
    "distance_km",
    "pace_min_per_km",
    "avgHr",
    "distance_weighted_efficiency",
    "pr_5k",
    "pr_10k",
    "pr_longest_distance",
    "threshold_effort_flag",
    "pr_types",
]
pr_cols = [col for col in pr_cols if col in runs.columns]
selected_prs = runs[runs["has_selected_pr"]].copy().sort_values("start_time_local", ascending=False)[pr_cols].head(12)
threshold_runs = runs[runs["threshold_effort_flag"] & ~runs["has_selected_pr"]].copy().sort_values("start_time_local", ascending=False)[pr_cols].head(8)

above_expected = test_predictions.sort_values("residual", ascending=False)[
    ["start_time_local", "distance_weighted_efficiency", "prediction", "residual"]
].head(8)
below_expected = test_predictions.sort_values("residual", ascending=True)[
    ["start_time_local", "distance_weighted_efficiency", "prediction", "residual"]
].head(8)

global_contributors = feature_importance.head(8).copy()

latest_source = "processed data"
latest_run = continuous.iloc[-1].copy()
latest_prediction = None
if not new_predictions.empty:
    predicted_new = new_predictions[new_predictions["prediction_status"].eq("predicted")].copy()
    if not predicted_new.empty:
        latest_prediction = predicted_new.sort_values("start_time_local").iloc[-1]
        latest_run = latest_prediction
        latest_source = "new activity prediction"

feature_cols = metrics["features"]
recent_reference = continuous.tail(12)
contributor_rows = []
for feature in feature_cols:
    if feature not in latest_run.index:
        continue
    value = latest_run[feature]
    reference_mean = recent_reference[feature].mean() if feature in recent_reference.columns else pd.NA
    if pd.isna(value) or pd.isna(reference_mean):
        continue
    contributor_rows.append(
        {
            "feature": feature,
            "latest_value": value,
            "recent_12_run_avg": reference_mean,
            "difference": value - reference_mean,
        }
    )
latest_feature_context = pd.DataFrame(contributor_rows)
if not latest_feature_context.empty:
    latest_feature_context["abs_difference"] = latest_feature_context["difference"].abs()
    latest_feature_context = latest_feature_context.sort_values("abs_difference", ascending=False).drop(columns=["abs_difference"]).head(8)

test_metrics = metrics["test_metrics"]
lines = [
    "# V1 Performance Report",
    "",
    f"Generated: {datetime.now().isoformat(timespec='seconds')}",
    "",
    "## Model Summary",
    "",
    f"- Target: `{metrics['target']}`",
    f"- Model: `{metrics['model']}`",
    f"- Dataset: {metrics['dataset']}",
    f"- Held-out normalized RMSE: `{test_metrics['normalized_rmse']:.3f}`",
    f"- Held-out MAPE: `{test_metrics['mape']:.2%}`",
    "- Scope: continuous runs only; intervals are tracked but excluded from the v1 prediction target.",
    "",
    "## Performance Trend",
    "",
    "Monthly summaries use continuous runs only. Score means `distance_weighted_efficiency`, which favors longer efficient runs relative to average heart rate.",
    "",
    markdown_table(monthly_summary),
    "",
    "### Recent 6-Month Split",
    "",
    markdown_table(recent_split),
    "",
    "## Best Runs",
    "",
    "### Best Endurance-Efficiency Runs",
    "",
    markdown_table(best_endurance),
    "",
    "### Notable PR Runs",
    "",
    markdown_table(selected_prs),
    "",
    "### Strong Threshold Runs Without Selected PR",
    "",
    markdown_table(threshold_runs),
    "",
    "## Model Expectation",
    "",
    "Positive residual means actual performance was higher than expected. Negative residual means lower than expected.",
    "",
    "### Most Above Expected",
    "",
    markdown_table(above_expected),
    "",
    "### Most Below Expected",
    "",
    markdown_table(below_expected),
    "",
]

if latest_prediction is not None:
    lines.extend(
        [
            "### Latest New Continuous Run",
            "",
            markdown_table(
                pd.DataFrame(
                    [
                        {
                            "start_time_local": latest_prediction["start_time_local"],
                            "actual_score": latest_prediction["distance_weighted_efficiency"],
                            "prediction": latest_prediction["prediction"],
                            "actual_minus_expected": latest_prediction["error_actual_minus_predicted"],
                        }
                    ]
                )
            ),
            "",
        ]
    )

lines.extend(
    [
        "## Biggest Contributors",
        "",
        "### Global Contributors",
        "",
        "Permutation importance shows which features mattered most overall on the held-out test split.",
        "",
        markdown_table(global_contributors),
        "",
        "### Latest Run Feature Context",
        "",
        f"Latest run source: {latest_source}. This compares the latest predicted/continuous run to the recent 12-run average. It is descriptive context, not SHAP.",
        "",
        markdown_table(latest_feature_context) if not latest_feature_context.empty else "No latest-run feature context available.",
        "",
        "## Caveats",
        "",
        "- The model uses a small personal dataset.",
        "- The score favors longer efficient continuous runs, so it does not replace PR interpretation.",
        "- Intervals are not predicted by the v1 model.",
        "- Feature importance and feature differences are associations, not proof of causation.",
        "- This report explains performance; it is not a full training plan.",
        "",
    ]
)

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
OUTPUT.write_text("\n".join(lines) + "\n")

print(f"Wrote {OUTPUT}")
