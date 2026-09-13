from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd


ARTIFACT_DIR = Path("artifacts/models/v1_running_performance")
FEATURE_TABLE = Path("data/processed/running_features_table.csv")
OUTPUT = Path("artifacts/agent_context/agent_context.md")

KNOWLEDGE_FILES = [
    Path("knowledge/personal_profile/goals.md"),
    Path("knowledge/personal_profile/preferences.md"),
    Path("knowledge/personal_profile/constraints.md"),
    Path("knowledge/planning_rules/model_usage.md"),
    Path("knowledge/planning_rules/training_plan_rules.md"),
    Path("knowledge/evidence_sources/sources.md"),
]


def money(value: float) -> str:
    return f"{value:.3f}"


def format_pace(value: float) -> str:
    if pd.isna(value):
        return ""
    minutes = int(value)
    seconds = round((value - minutes) * 60)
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
            table[column] = table[column].map(lambda value: "" if pd.isna(value) else f"{value:.3f}")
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
            "median_score": df["distance_weighted_efficiency"].median(),
            "max_distance_km": df["distance_km"].max(),
            "max_score": df["distance_weighted_efficiency"].max(),
        }
    )


metrics = json.loads((ARTIFACT_DIR / "metrics.json").read_text())
feature_importance = pd.read_csv(ARTIFACT_DIR / "feature_importance.csv")
test_predictions = pd.read_csv(ARTIFACT_DIR / "test_predictions.csv")
test_predictions["abs_residual"] = test_predictions["residual"].abs()
run_features = pd.read_csv(FEATURE_TABLE)
run_features["start_time_local"] = pd.to_datetime(run_features["start_time_local"], errors="coerce")
continuous_runs = run_features[run_features["is_continuous_model_candidate"]].copy()
continuous_runs["month"] = continuous_runs["start_time_local"].dt.to_period("M").astype(str)

new_predictions_path = ARTIFACT_DIR / "new_activity_predictions.csv"
new_predictions = pd.read_csv(new_predictions_path) if new_predictions_path.exists() else pd.DataFrame()

lines = [
    "# Agent Context",
    "",
    f"Generated: {datetime.now().isoformat(timespec='seconds')}",
    "",
    "This file is generated. Rebuild it with:",
    "",
    "```bash",
    "python scripts/build_agent_context.py",
    "```",
    "",
    "## Purpose",
    "",
    "This context is for the v1 performance-explanation agent. It should help answer questions about running performance, model expectations, recent predictions, personal goals, constraints, and evidence sources.",
    "",
    "The v1 agent should explain performance first. Full training-plan generation is a later step.",
    "",
    "## V1 Model Summary",
    "",
    f"- Version: `{metrics['version']}`",
    f"- Dataset: {metrics['dataset']}",
    f"- Target: `{metrics['target']}`",
    f"- Model: `{metrics['model']}`",
    f"- Best params: `{metrics['best_params']}`",
    f"- Rows: `{metrics['rows']}`",
    "",
    "### Features",
    "",
]

lines.extend(f"- `{feature}`" for feature in metrics["features"])

test_metrics = metrics["test_metrics"]
lines.extend(
    [
        "",
        "### Held-Out Test Metrics",
        "",
        f"- MAE: `{money(test_metrics['mae'])}`",
        f"- RMSE: `{money(test_metrics['rmse'])}`",
        f"- Normalized MAE: `{money(test_metrics['normalized_mae'])}`",
        f"- Normalized RMSE: `{money(test_metrics['normalized_rmse'])}`",
        f"- MAPE: `{test_metrics['mape']:.2%}`",
        "",
        "### Baselines",
        "",
    ]
)

for name, values in metrics["baseline_metrics"].items():
    lines.extend(
        [
            f"#### {name}",
            "",
            f"- MAE: `{money(values['mae'])}`",
            f"- RMSE: `{money(values['rmse'])}`",
            f"- Normalized MAE: `{money(values['normalized_mae'])}`",
            f"- Normalized RMSE: `{money(values['normalized_rmse'])}`",
            f"- MAPE: `{values['mape']:.2%}`",
            "",
        ]
    )

lines.extend(
    [
        "## Feature Importance",
        "",
        "Permutation importance on the held-out test split. Higher means test MAE worsened more when the feature was shuffled.",
        "",
        markdown_table(feature_importance.head(12)),
        "",
        "## Held-Out Prediction Examples",
        "",
        "Recent held-out examples from the original processed dataset.",
        "",
        markdown_table(test_predictions.tail(10)),
        "",
    ]
)

best_over_expected = test_predictions.sort_values("residual", ascending=False).head(8)
most_under_expected = test_predictions.sort_values("residual", ascending=True).head(8)
largest_errors = test_predictions.sort_values("abs_residual", ascending=False).head(8)
residual_summary = pd.DataFrame(
    [
        {
            "mean_residual": test_predictions["residual"].mean(),
            "median_residual": test_predictions["residual"].median(),
            "mean_abs_residual": test_predictions["abs_residual"].mean(),
            "max_over_expected": test_predictions["residual"].max(),
            "max_under_expected": test_predictions["residual"].min(),
        }
    ]
)

lines.extend(
    [
        "## Model Expectation Analysis",
        "",
        "Positive residual means actual score was higher than the model expected. Negative residual means actual score was lower than expected.",
        "",
        "### Residual Summary",
        "",
        markdown_table(residual_summary),
        "",
        "### Most Above Expected Held-Out Runs",
        "",
        markdown_table(best_over_expected[["activityId", "start_time_local", "distance_weighted_efficiency", "prediction", "residual"]]),
        "",
        "### Most Below Expected Held-Out Runs",
        "",
        markdown_table(most_under_expected[["activityId", "start_time_local", "distance_weighted_efficiency", "prediction", "residual"]]),
        "",
        "### Largest Held-Out Prediction Errors",
        "",
        markdown_table(largest_errors[["activityId", "start_time_local", "distance_weighted_efficiency", "prediction", "residual", "abs_residual"]]),
        "",
    ]
)

if not new_predictions.empty:
    new_predictions["start_time_local"] = pd.to_datetime(new_predictions["start_time_local"], errors="coerce")
    new_continuous = new_predictions[new_predictions["run_type_fit"].eq("continuous")].copy()
    if not new_continuous.empty:
        new_continuous = new_continuous.assign(
            is_continuous_model_candidate=True,
            month=new_continuous["start_time_local"].dt.to_period("M").astype(str),
        )
        trend_cols = [
            "activityId",
            "start_time_local",
            "distance_km",
            "duration_min",
            "pace_min_per_km",
            "avgHr",
            "distance_weighted_efficiency",
            "is_continuous_model_candidate",
            "month",
        ]
        continuous_runs = pd.concat([continuous_runs[trend_cols], new_continuous[trend_cols]], ignore_index=True)

    display_cols = [
        "activityId",
        "start_time_local",
        "run_type_fit",
        "prediction_status",
        "distance_km",
        "pace_min_per_km",
        "avgHr",
        "distance_weighted_efficiency",
        "prediction",
        "error_actual_minus_predicted",
    ]
    display_cols = [col for col in display_cols if col in new_predictions.columns]
    lines.extend(
        [
            "## New Activity Predictions",
            "",
            "Manually exported recent activities. The v1 model predicts only continuous runs; interval-like runs are excluded from the v1 target.",
            "",
            markdown_table(new_predictions[display_cols]),
            "",
        ]
    )

continuous_runs = continuous_runs.sort_values("start_time_local").reset_index(drop=True)
notable_cols = [
    "activityId",
    "start_time_local",
    "run_type_fit",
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
notable_cols = [col for col in notable_cols if col in run_features.columns]
notable_runs = run_features[
    run_features[["has_selected_pr", "threshold_effort_flag", "pr_or_threshold_flag"]].any(axis=1)
].copy()
notable_runs = notable_runs[notable_cols].sort_values("start_time_local", ascending=False).head(20)

selected_pr_runs = run_features[run_features["has_selected_pr"]].copy()
selected_pr_runs = selected_pr_runs[notable_cols].sort_values("start_time_local", ascending=False).head(20)

threshold_runs = run_features[
    run_features["threshold_effort_flag"] & ~run_features["has_selected_pr"]
].copy()
threshold_runs = threshold_runs[notable_cols].sort_values("start_time_local", ascending=False).head(12)

monthly_summary = (
    continuous_runs.groupby("month")
    .apply(summarize_runs, include_groups=False)
    .reset_index()
    .tail(12)
)

latest_date = continuous_runs["start_time_local"].max()
recent_cutoff = latest_date - pd.DateOffset(months=6)
recent = continuous_runs[continuous_runs["start_time_local"] >= recent_cutoff].copy()
midpoint = recent_cutoff + (latest_date - recent_cutoff) / 2
recent_comparison = pd.DataFrame(
    [
        {"period": "first_half_last_6_months", **summarize_runs(recent[recent["start_time_local"] < midpoint]).to_dict()},
        {"period": "second_half_last_6_months", **summarize_runs(recent[recent["start_time_local"] >= midpoint]).to_dict()},
    ]
)

best_recent = recent.sort_values("distance_weighted_efficiency", ascending=False)[
    ["start_time_local", "distance_km", "pace_min_per_km", "avgHr", "distance_weighted_efficiency"]
].head(10)

lines.extend(
    [
        "## Continuous-Run Performance Trends",
        "",
        "These summaries use continuous runs only. The score is `distance_weighted_efficiency`, so it rewards covering more distance efficiently relative to average heart rate.",
        "",
        "### Monthly Summary",
        "",
        markdown_table(monthly_summary),
        "",
        "### Last 6 Months Split In Half",
        "",
        markdown_table(recent_comparison),
        "",
        "### Best Continuous Runs In Recent 6-Month Window",
        "",
        markdown_table(best_recent),
        "",
        "## Notable Runs",
        "",
        "These are not the same as the top endurance-efficiency score. PRs and threshold/strong-effort runs may represent important performance moments even when the v1 score ranks longer aerobic runs higher.",
        "",
        "### Selected PR Runs",
        "",
        markdown_table(selected_pr_runs),
        "",
        "### Recent PR Or Threshold Runs",
        "",
        markdown_table(notable_runs),
        "",
        "### Recent Threshold Runs Without Selected PR",
        "",
        markdown_table(threshold_runs),
        "",
    ]
)

lines.extend(["## Knowledge Context", ""])

for path in KNOWLEDGE_FILES:
    lines.extend(
        [
            f"### {path}",
            "",
            path.read_text().strip(),
            "",
        ]
    )

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
OUTPUT.write_text("\n".join(lines) + "\n")

print(f"Wrote {OUTPUT}")
