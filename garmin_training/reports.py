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
from matplotlib.ticker import FuncFormatter


ARTIFACT_DIR = Path("artifacts/models/v1_running_performance")
FEATURE_TABLE = Path("data/processed/running_features_table.csv")
ACTIVITIES_TABLE = Path("data/processed/activities_clean.csv")
OUTPUT = Path("artifacts/reports/performance_report.md")
FIGURE_DIR = Path("artifacts/reports/figures")

ACTIVITY_DISPLAY_NAMES = {
    "running": "Running",
    "treadmill_running": "Running",
    "strength_training": "Strength",
    "dance": "Dance",
    "tennis_v2": "Tennis",
    "cycling": "Cycling",
    "walking": "Walking",
    "hiit": "HIIT",
    "jump_rope": "Jump Rope",
    "other": "Other",
}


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


def format_pace_short(value: float) -> str:
    return format_pace(value).replace("/km", "")


def format_duration_minutes(value: float) -> str:
    if pd.isna(value):
        return ""
    total_seconds = int(round(value * 60))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


def format_hours(value: float) -> str:
    if pd.isna(value):
        return ""
    return f"{value:.1f} h"


def format_report_date(value: object) -> str:
    timestamp = pd.to_datetime(value, errors="coerce")
    if pd.isna(timestamp):
        return ""
    return f"{timestamp.day} {timestamp.strftime('%B %Y')}"


def format_ranked_run_table(df: pd.DataFrame) -> str:
    table = pd.DataFrame(
        {
            "": range(1, len(df) + 1),
            "Distance": df["distance_km"].map(lambda value: "" if pd.isna(value) else f"{value:.2f}"),
            "Pace": df["pace_min_per_km"].map(format_pace),
            "Total time": df["elapsed_min"].map(format_duration_minutes),
            "Average Heart Rate": df["avgHr"].map(lambda value: "" if pd.isna(value) else f"{value:.0f}"),
            "Distance weighted efficiency": df["distance_weighted_efficiency"].map(
                lambda value: "" if pd.isna(value) else f"{value:.3f}"
            ),
            "Date": df["start_time_local"].map(format_report_date),
        }
    )
    return markdown_table(table)


def display_activity_type(activity_type: object) -> str:
    if pd.isna(activity_type):
        return "Other"
    activity_type = str(activity_type)
    return ACTIVITY_DISPLAY_NAMES.get(activity_type, activity_type.replace("_", " ").title())


def yearly_pr_summary(year_runs: pd.DataFrame) -> str:
    parts = []
    for label, distance_km in [("5K", 5), ("10K", 10)]:
        eligible = year_runs[year_runs["distance_km"] >= distance_km].copy()
        if eligible.empty:
            continue
        estimated_time = eligible["pace_min_per_km"] * distance_km
        best_index = estimated_time.idxmin()
        parts.append(f"{label}: {format_duration_minutes(estimated_time.loc[best_index])}")

    if not year_runs.empty:
        longest = year_runs.loc[year_runs["distance_km"].idxmax()]
        parts.append(f"Longest: {longest['distance_km']:.2f} km")

    return "; ".join(parts) if parts else ""


def yearly_snapshot_table(activities: pd.DataFrame, runs: pd.DataFrame, years: list[int]) -> str:
    rows = []
    for year in years:
        year_activities = activities[activities["year"].eq(year)]
        year_runs = runs[runs["year"].eq(year)]
        rows.append(
            {
                "Year": year,
                "Total activities": len(year_activities),
                "Total duration": format_hours(year_activities["duration_h"].sum()),
                "Runs": len(year_runs),
                "Run km": f"{year_runs['distance_km'].sum():.1f}",
                "PRs": yearly_pr_summary(year_runs),
            }
        )
    return markdown_table(pd.DataFrame(rows))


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
    runs["month"] = runs["start_time_local"].dt.to_period("M").astype(str)
    runs["year"] = runs["start_time_local"].dt.year
    continuous = runs[runs["is_continuous_model_candidate"]].copy().sort_values("start_time_local")

    activities = pd.read_csv(ACTIVITIES_TABLE)
    activities = activities.copy()
    activities["start_time_local"] = pd.to_datetime(activities["start_time_local"], errors="coerce")
    activities["month"] = activities["start_time_local"].dt.to_period("M").astype(str)
    activities["year"] = activities["start_time_local"].dt.year
    activities["duration_h"] = activities["duration_min"] / 60

    new_predictions_path = ARTIFACT_DIR / "new_activity_predictions.csv"
    new_predictions = pd.read_csv(new_predictions_path) if new_predictions_path.exists() else pd.DataFrame()
    if not new_predictions.empty:
        new_predictions["start_time_local"] = pd.to_datetime(new_predictions["start_time_local"], errors="coerce")
        new_predictions["month"] = new_predictions["start_time_local"].dt.to_period("M").astype(str)
        new_predictions["year"] = new_predictions["start_time_local"].dt.year
        new_continuous = new_predictions[new_predictions["run_type_fit"].eq("continuous")].copy()
        if not new_continuous.empty:
            if "elapsed_min" not in new_continuous.columns and "duration_min" in new_continuous.columns:
                new_continuous["elapsed_min"] = new_continuous["duration_min"]
            trend_cols = [
                "activityId",
                "start_time_local",
                "distance_km",
                "duration_min",
                "elapsed_min",
                "pace_min_per_km",
                "avgHr",
                "distance_weighted_efficiency",
                "month",
            ] + metrics["features"]
            trend_cols = [col for col in trend_cols if col in continuous.columns and col in new_continuous.columns]
            trend_cols = list(dict.fromkeys(trend_cols))
            continuous = pd.concat([continuous[trend_cols], new_continuous[trend_cols]], ignore_index=True)

    continuous = continuous.sort_values("start_time_local").reset_index(drop=True)

    monthly_continuous_summary = (
        continuous.groupby("month")
        .apply(summarize_runs, include_groups=False)
        .reset_index()
        .tail(12)
    )

    all_runs_summary = runs[["activityId", "month", "year", "run_type_fit", "distance_km"]].copy()
    if not new_predictions.empty:
        new_run_types = new_predictions[["activityId", "month", "year", "run_type_fit", "distance_km"]].copy()
        all_runs_summary = pd.concat([all_runs_summary, new_run_types], ignore_index=True)

    monthly_all_run_summary = (
        all_runs_summary.groupby("month")
        .agg(runs=("activityId", "count"), total_distance_km=("distance_km", "sum"))
        .reset_index()
        .tail(12)
    )

    monthly_summary = monthly_continuous_summary.drop(columns=["runs", "total_distance_km"]).merge(
        monthly_all_run_summary,
        on="month",
        how="outer",
    ).sort_values("month").tail(12)

    running_volume_summary = all_runs_summary.copy()
    running_volume_summary["volume_type"] = "Intervals"
    continuous_mask = running_volume_summary["run_type_fit"].eq("continuous")
    running_volume_summary.loc[continuous_mask & running_volume_summary["distance_km"].lt(7), "volume_type"] = "Easy (<7 km)"
    running_volume_summary.loc[continuous_mask & running_volume_summary["distance_km"].ge(7), "volume_type"] = "Long (>=7 km)"

    run_type_summary = (
        running_volume_summary.groupby(["month", "volume_type"])
        .size()
        .unstack(fill_value=0)
        .reset_index()
        .tail(12)
    )

    latest_activity_date = activities["start_time_local"].max()
    activity_year_start = latest_activity_date - pd.DateOffset(years=1)
    recent_activities = activities[activities["start_time_local"] >= activity_year_start].copy()
    recent_activities["activity_display"] = recent_activities["activityType"].map(display_activity_type)
    top_activity_types = (
        recent_activities["activity_display"]
        .value_counts()
        .head(3)
        .index.tolist()
    )
    recent_activities["activity_group"] = recent_activities["activity_display"].where(
        recent_activities["activity_display"].isin(top_activity_types),
        "Other",
    )

    monthly_activity_mix = (
        recent_activities.groupby(["month", "activity_group"], dropna=False)
        .agg(activities=("activityId", "count"))
        .reset_index()
    )
    monthly_activity_pivot = (
        monthly_activity_mix.pivot_table(
            index="month",
            columns="activity_group",
            values="activities",
            aggfunc="sum",
            fill_value=0,
        )
        .reset_index()
        .tail(12)
    )

    yearly_activity_breakdown = (
        recent_activities.groupby("activity_display", dropna=False)
        .agg(activities=("activityId", "count"))
        .reset_index()
        .sort_values("activities", ascending=False)
    )

    best_endurance = continuous.sort_values("distance_weighted_efficiency", ascending=False)[
        ["start_time_local", "distance_km", "elapsed_min", "pace_min_per_km", "avgHr", "distance_weighted_efficiency"]
    ].head(5)

    pr_flag_labels = {
        "pr_5k": "5K PRs",
        "pr_10k": "10K PRs",
        "pr_longest_distance": "Longest Distance PRs",
    }
    pr_flag_columns = [
        column
        for column, _label in pr_flag_labels.items()
        if column in runs.columns and runs[column].fillna(False).astype(bool).any()
    ]
    pr_tables = {
        column: runs[runs[column].fillna(False).astype(bool)]
        .copy()
        .sort_values("start_time_local", ascending=False)
        [
            [
                "start_time_local",
                "distance_km",
                "elapsed_min",
                "pace_min_per_km",
                "avgHr",
                "distance_weighted_efficiency",
            ]
        ]
        .head(3)
        for column in pr_flag_columns
    }

    pr_cols = [
        "start_time_local",
        "distance_km",
        "elapsed_min",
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
    threshold_runs = runs[runs["threshold_effort_flag"] & ~runs["has_selected_pr"]].copy().sort_values("start_time_local", ascending=False)[
        [
            "start_time_local",
            "distance_km",
            "elapsed_min",
            "pace_min_per_km",
            "avgHr",
            "distance_weighted_efficiency",
        ]
    ].head(5)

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
    for stale_figure in FIGURE_DIR.glob("*.png"):
        stale_figure.unlink()
    sns.set_theme(style="whitegrid")

    monthly_plot = monthly_summary.copy()
    monthly_plot["month_date"] = pd.to_datetime(monthly_plot["month"] + "-01")

    monthly_palette = {
        "runs": "#2F6F6D",
        "distance": "#5B6C9D",
        "pace": "#C77D44",
        "score": "#6B8E23",
    }
    fig, axes = plt.subplots(2, 2, figsize=(13, 8), sharex=False)
    monthly_charts = [
        ("runs", "Total Runs", "Runs", monthly_palette["runs"], axes[0, 0], lambda value: f"{value:.0f}"),
        ("total_distance_km", "Total Distance", "Kilometers", monthly_palette["distance"], axes[0, 1], lambda value: f"{value:.0f}"),
        ("avg_pace_min_per_km", "Average Pace", "Min/km", monthly_palette["pace"], axes[1, 0], format_pace_short),
        ("avg_score", "Average Score", "Score", monthly_palette["score"], axes[1, 1], lambda value: f"{value:.2f}"),
    ]
    month_dates = monthly_plot["month_date"].tolist()
    month_labels = monthly_plot["month"].tolist()
    for column, title, ylabel, color, ax, label_formatter in monthly_charts:
        sns.lineplot(data=monthly_plot, x="month_date", y=column, marker="o", linewidth=2.2, color=color, ax=ax)
        ax.set_title(title)
        ax.set_xlabel("")
        ax.set_ylabel(ylabel)
        ax.grid(True, alpha=0.25)
        ax.margins(y=0.18)
        ax.set_xticks(month_dates)
        ax.set_xticklabels(month_labels, rotation=35, ha="right")
        ax.tick_params(axis="x", labelbottom=True)

        for point in monthly_plot.itertuples():
            value = getattr(point, column)
            if pd.isna(value):
                continue
            ax.annotate(
                label_formatter(value),
                (point.month_date, value),
                textcoords="offset points",
                xytext=(0, 7),
                ha="center",
                fontsize=8,
                color=color,
                bbox={"boxstyle": "round,pad=0.2", "facecolor": "white", "edgecolor": "none", "alpha": 0.85},
                clip_on=False,
                zorder=5,
            )

    axes[1, 0].invert_yaxis()
    axes[1, 0].yaxis.set_major_formatter(FuncFormatter(lambda value, _: format_pace_short(value)))
    fig.suptitle("Monthly Running Performance Trends", y=1.02, fontsize=15)
    fig.tight_layout(h_pad=3.0)
    fig.savefig(FIGURE_DIR / "monthly_performance_trends.png", dpi=160, bbox_inches="tight")
    plt.close(fig)

    run_type_plot = run_type_summary.set_index("month")
    volume_columns = ["Easy (<7 km)", "Long (>=7 km)", "Intervals"]
    run_type_plot = run_type_plot.reindex(columns=volume_columns, fill_value=0)
    volume_palette = [monthly_palette["runs"], monthly_palette["distance"], monthly_palette["pace"]]
    ax = run_type_plot.plot(kind="bar", stacked=False, figsize=(9, 4.5), color=volume_palette)
    ax.set_title("Monthly Run Count By Type")
    ax.set_xlabel("")
    ax.set_ylabel("Runs")
    ax.set_xticklabels(run_type_plot.index.tolist(), rotation=30, ha="right")
    ax.legend(title="")
    plt.tight_layout()
    plt.savefig(FIGURE_DIR / "monthly_run_type_counts.png", dpi=160)
    plt.close()

    activity_plot = monthly_activity_pivot.set_index("month")
    activity_columns = top_activity_types + (["Other"] if "Other" in activity_plot.columns else [])
    activity_plot = activity_plot.reindex(columns=activity_columns, fill_value=0)
    activity_colors = ["#2F6F6D", "#5B6C9D", "#C77D44", "#8A8F98"][: len(activity_plot.columns)]
    ax = activity_plot.plot(kind="bar", stacked=True, figsize=(10, 5), color=activity_colors)
    ax.set_title("Monthly Training Mix By Activity Count")
    ax.set_xlabel("")
    ax.set_ylabel("Activities")
    ax.set_xticklabels(activity_plot.index.tolist(), rotation=30, ha="right")
    plt.legend(title="", bbox_to_anchor=(1.02, 1), loc="upper left")
    plt.tight_layout()
    plt.savefig(FIGURE_DIR / "monthly_training_mix_counts.png", dpi=160)
    plt.close()

    yearly_activity_plot = yearly_activity_breakdown.set_index("activity_display")
    colors = ["#2F6F6D", "#5B6C9D", "#C77D44", "#6B8E23", "#8A8F98", "#A86F3D", "#7B6EA8", "#6096A8"]
    ax = yearly_activity_plot.plot(kind="bar", y="activities", figsize=(10, 4.5), legend=False, color=colors)
    ax.set_title("Last-Year Activity Count Breakdown")
    ax.set_xlabel("")
    ax.set_ylabel("Activities")
    ax.set_xticklabels(yearly_activity_plot.index.tolist(), rotation=30, ha="right")
    plt.tight_layout()
    plt.savefig(FIGURE_DIR / "yearly_activity_count_breakdown.png", dpi=160)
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
        "## Yearly Snapshot",
        "",
        yearly_snapshot_table(activities, runs, [2026, 2025]),
        "",
        "## Performance Trend",
        "",
        "![Monthly running performance trends](figures/monthly_performance_trends.png)",
        "",
        "Run count and total distance include continuous and interval-like runs. Average pace and score use continuous runs only. Score means `distance_weighted_efficiency`, which favors longer efficient runs relative to average heart rate.",
        "",
        "### Running Volume",
        "",
        "![Monthly run count by type](figures/monthly_run_type_counts.png)",
        "",
        "## Best Runs",
        "",
        "### Best Endurance-Efficiency Runs",
        "",
        "These are the continuous runs with the highest distance-weighted efficiency score, so they combine stronger pace, lower relative heart-rate cost, and longer distance better than the rest.",
        "",
        format_ranked_run_table(best_endurance),
        "",
    ]

    if pr_flag_columns:
        lines.extend(["### Notable PR Runs", ""])
        for pr_column in pr_flag_columns:
            lines.extend(
                [
                    f"#### {pr_flag_labels[pr_column]}",
                    "",
                    format_ranked_run_table(pr_tables[pr_column]),
                    "",
        ]
    )

    lines.extend(
        [
        "### Strong Threshold Runs Without Selected PR",
        "",
        "These are recent hard continuous runs that met the threshold-effort flag but were not already counted as selected PRs. They are useful because they show strong non-PR efforts where pace and heart rate still suggest a demanding performance.",
        "",
        format_ranked_run_table(threshold_runs),
        "",
        "## Other Activities",
        "",
        "These charts use the Garmin activity export and count sessions from the last year. The monthly mix uses the top three activity types from that period and groups everything else as `Other`.",
        "",
        "### Monthly Training Mix",
        "",
        "![Monthly training mix by activity count](figures/monthly_training_mix_counts.png)",
        "",
        "### Last-Year Activity Breakdown",
        "",
        "![Last-year activity count breakdown](figures/yearly_activity_count_breakdown.png)",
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
    )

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
