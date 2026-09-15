from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")

import matplotlib
import pandas as pd
import seaborn as sns


matplotlib.use("Agg")
import matplotlib.pyplot as plt


ARTIFACT_DIR = Path("artifacts/models/v1_running_performance")
FEATURE_TABLE = Path("data/processed/running_features_table.csv")
ACTIVITIES_TABLE = Path("data/processed/activities_clean.csv")
OUTPUT = Path("artifacts/reports/performance_report.md")
FIGURE_DIR = Path("artifacts/reports/figures")


def fmt(value: float) -> str:
    return "" if pd.isna(value) else f"{value:.3f}"


def fmt_int(value: float) -> str:
    return "" if pd.isna(value) else str(int(round(value)))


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
        if column in {"runs", "activities", "continuous", "interval_like"}:
            table[column] = table[column].map(fmt_int)
        elif "pace_min_per_km" in column:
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


def generate_performance_report() -> Path:
    metrics = json.loads((ARTIFACT_DIR / "metrics.json").read_text())
    feature_importance = pd.read_csv(ARTIFACT_DIR / "feature_importance.csv")
    test_predictions = pd.read_csv(ARTIFACT_DIR / "test_predictions.csv")
    test_predictions["start_time_local"] = pd.to_datetime(test_predictions["start_time_local"], errors="coerce")
    test_predictions["abs_residual"] = test_predictions["residual"].abs()

    runs = pd.read_csv(FEATURE_TABLE)
    runs["start_time_local"] = pd.to_datetime(runs["start_time_local"], errors="coerce")
    continuous = runs[runs["is_continuous_model_candidate"]].copy().sort_values("start_time_local")
    continuous["month"] = continuous["start_time_local"].dt.to_period("M").astype(str)

    activities = pd.read_csv(ACTIVITIES_TABLE)
    activities = activities.copy()
    activities["start_time_local"] = pd.to_datetime(activities["start_time_local"], errors="coerce")
    activities["month"] = activities["start_time_local"].dt.to_period("M").astype(str)
    activities["duration_h"] = activities["duration_min"] / 60

    new_predictions_path = ARTIFACT_DIR / "new_activity_predictions.csv"
    new_predictions = pd.read_csv(new_predictions_path) if new_predictions_path.exists() else pd.DataFrame()
    if not new_predictions.empty:
        new_predictions["start_time_local"] = pd.to_datetime(new_predictions["start_time_local"], errors="coerce")
        new_predictions["month"] = new_predictions["start_time_local"].dt.to_period("M").astype(str)
        new_continuous = new_predictions[new_predictions["run_type_fit"].eq("continuous")].copy()
        if not new_continuous.empty:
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

    run_type_summary = (
        runs.assign(month=pd.to_datetime(runs["start_time_local"], errors="coerce").dt.to_period("M").astype(str))
        [["activityId", "month", "run_type_fit"]]
    )
    if not new_predictions.empty:
        new_run_types = new_predictions[["activityId", "month", "run_type_fit"]].copy()
        run_type_summary = pd.concat([run_type_summary, new_run_types], ignore_index=True)

    run_type_summary = (
        run_type_summary.groupby(["month", "run_type_fit"])
        .size()
        .unstack(fill_value=0)
        .reset_index()
        .tail(12)
    )

    activity_summary = (
        activities.groupby("activityType", dropna=False)
        .agg(
            activities=("activityId", "count"),
            total_duration_h=("duration_h", "sum"),
            total_distance_km=("distance_km", "sum"),
            avg_hr=("avgHr", "mean"),
        )
        .reset_index()
        .sort_values(["total_duration_h", "activities"], ascending=False)
    )

    monthly_activity_mix = (
        activities.groupby(["month", "activityType"], dropna=False)
        .agg(activities=("activityId", "count"), total_duration_h=("duration_h", "sum"))
        .reset_index()
    )

    monthly_activity_table = (
        monthly_activity_mix.pivot_table(
            index="month",
            columns="activityType",
            values="total_duration_h",
            aggfunc="sum",
            fill_value=0,
        )
        .reset_index()
        .tail(12)
    )

    other_activity_mix = monthly_activity_mix[
        ~monthly_activity_mix["activityType"].isin(["running", "treadmill_running", "walking"])
    ].copy()

    monthly_other_activity_duration = (
        other_activity_mix.pivot_table(
            index="month",
            columns="activityType",
            values="total_duration_h",
            aggfunc="sum",
            fill_value=0,
        )
        .reset_index()
        .tail(12)
    )

    monthly_other_activity_counts = (
        other_activity_mix.pivot_table(
            index="month",
            columns="activityType",
            values="activities",
            aggfunc="sum",
            fill_value=0,
        )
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

    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid")

    monthly_plot = monthly_summary.copy()
    monthly_plot["month_date"] = pd.to_datetime(monthly_plot["month"] + "-01")

    plt.figure(figsize=(9, 4.5))
    sns.lineplot(data=monthly_plot, x="month_date", y="avg_score", marker="o")
    plt.title("Monthly Running Efficiency Score")
    plt.xlabel("")
    plt.ylabel("Average score")
    plt.xticks(rotation=30, ha="right")
    plt.tight_layout()
    plt.savefig(FIGURE_DIR / "monthly_running_score.png", dpi=160)
    plt.close()

    fig, ax1 = plt.subplots(figsize=(9, 4.5))
    ax2 = ax1.twinx()
    ax1.bar(monthly_plot["month_date"], monthly_plot["total_distance_km"], width=20, color="#4c78a8", alpha=0.75)
    ax2.plot(monthly_plot["month_date"], monthly_plot["runs"], color="#f58518", marker="o")
    ax1.set_title("Monthly Running Volume")
    ax1.set_xlabel("")
    ax1.set_ylabel("Total distance (km)")
    ax2.set_ylabel("Run count")
    ax1.tick_params(axis="x", rotation=30)
    fig.tight_layout()
    fig.savefig(FIGURE_DIR / "monthly_running_volume.png", dpi=160)
    plt.close(fig)

    run_type_plot = run_type_summary.set_index("month")
    ax = run_type_plot.plot(kind="bar", stacked=False, figsize=(9, 4.5), color=["#4c78a8", "#e45756"])
    ax.set_title("Monthly Run Count By Type")
    ax.set_xlabel("")
    ax.set_ylabel("Runs")
    ax.set_xticklabels(run_type_plot.index.tolist(), rotation=30, ha="right")
    plt.tight_layout()
    plt.savefig(FIGURE_DIR / "monthly_run_type_counts.png", dpi=160)
    plt.close()

    trend = continuous.copy()
    trend["pace_display"] = trend["pace_min_per_km"]
    fig, axes = plt.subplots(2, 1, figsize=(9, 6), sharex=True)
    sns.lineplot(data=trend, x="start_time_local", y="pace_min_per_km", marker="o", ax=axes[0])
    axes[0].invert_yaxis()
    axes[0].set_title("Continuous Run Pace Over Time")
    axes[0].set_xlabel("")
    axes[0].set_ylabel("Pace (min/km)")
    sns.lineplot(data=trend, x="start_time_local", y="avgHr", marker="o", ax=axes[1], color="#e45756")
    axes[1].set_title("Continuous Run Average Heart Rate Over Time")
    axes[1].set_xlabel("")
    axes[1].set_ylabel("Average HR")
    plt.xticks(rotation=30, ha="right")
    fig.tight_layout()
    fig.savefig(FIGURE_DIR / "pace_hr_over_time.png", dpi=160)
    plt.close(fig)

    activity_plot = monthly_activity_mix.copy()
    top_activity_types = activity_summary.head(6)["activityType"].tolist()
    activity_plot["activity_group"] = activity_plot["activityType"].where(
        activity_plot["activityType"].isin(top_activity_types), "other"
    )
    activity_pivot = activity_plot.pivot_table(
        index="month",
        columns="activity_group",
        values="total_duration_h",
        aggfunc="sum",
        fill_value=0,
    ).tail(12)
    ax = activity_pivot.plot(kind="bar", stacked=True, figsize=(10, 5), colormap="tab20")
    ax.set_title("Monthly Activity Mix By Duration")
    ax.set_xlabel("")
    ax.set_ylabel("Duration (hours)")
    ax.set_xticklabels(activity_pivot.index.tolist(), rotation=30, ha="right")
    plt.legend(title="Activity type", bbox_to_anchor=(1.02, 1), loc="upper left")
    plt.tight_layout()
    plt.savefig(FIGURE_DIR / "monthly_activity_mix.png", dpi=160)
    plt.close()

    other_activity_plot = monthly_other_activity_duration.set_index("month")
    ax = other_activity_plot.plot(kind="bar", stacked=True, figsize=(10, 5), colormap="tab20")
    ax.set_title("Monthly Other Sport Activity Duration")
    ax.set_xlabel("")
    ax.set_ylabel("Duration (hours)")
    ax.set_xticklabels(other_activity_plot.index.tolist(), rotation=30, ha="right")
    plt.legend(title="Activity type", bbox_to_anchor=(1.02, 1), loc="upper left")
    plt.tight_layout()
    plt.savefig(FIGURE_DIR / "monthly_other_activity_duration.png", dpi=160)
    plt.close()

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
        "![Monthly running efficiency score](figures/monthly_running_score.png)",
        "",
        markdown_table(monthly_summary),
        "",
        "### Recent 6-Month Split",
        "",
        markdown_table(recent_split),
        "",
        "### Running Volume",
        "",
        "![Monthly running volume](figures/monthly_running_volume.png)",
        "",
        "![Monthly run count by type](figures/monthly_run_type_counts.png)",
        "",
        markdown_table(run_type_summary),
        "",
        "### Pace And Heart Rate Trend",
        "",
        "![Continuous run pace and heart rate over time](figures/pace_hr_over_time.png)",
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
        "## Other Activities",
        "",
        "These summaries use the Garmin activity export, so manually added new FIT files may not appear here until they are part of a fuller export.",
        "",
        "### Monthly Other Sport Activity Duration",
        "",
        "This excludes running, treadmill running, and walking so strength, dance, tennis, cycling, HIIT, and similar activities are easier to inspect.",
        "",
        "![Monthly other sport activity duration](figures/monthly_other_activity_duration.png)",
        "",
        markdown_table(monthly_other_activity_duration),
        "",
        "### Monthly Other Sport Activity Counts",
        "",
        markdown_table(monthly_other_activity_counts),
        "",
        "### Overall Activity Mix By Duration",
        "",
        "![Monthly activity mix by duration](figures/monthly_activity_mix.png)",
        "",
        markdown_table(activity_summary.head(12)),
        "",
        "### Monthly All-Activity Duration",
        "",
        markdown_table(monthly_activity_table),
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

    return OUTPUT
