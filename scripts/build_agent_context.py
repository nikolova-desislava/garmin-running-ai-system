from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd


ARTIFACT_DIR = Path("artifacts/models/v1_running_performance")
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


def markdown_table(df: pd.DataFrame) -> str:
    table = df.copy()
    for column in table.columns:
        if pd.api.types.is_float_dtype(table[column]):
            table[column] = table[column].map(lambda value: "" if pd.isna(value) else f"{value:.3f}")
        else:
            table[column] = table[column].fillna("").astype(str)

    header = "| " + " | ".join(table.columns) + " |"
    separator = "| " + " | ".join(["---"] * len(table.columns)) + " |"
    rows = ["| " + " | ".join(row) + " |" for row in table.astype(str).values]
    return "\n".join([header, separator] + rows)


metrics = json.loads((ARTIFACT_DIR / "metrics.json").read_text())
feature_importance = pd.read_csv(ARTIFACT_DIR / "feature_importance.csv")
test_predictions = pd.read_csv(ARTIFACT_DIR / "test_predictions.csv")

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

if not new_predictions.empty:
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
