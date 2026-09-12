from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.metrics import mean_absolute_error, mean_absolute_percentage_error, mean_squared_error
from sklearn.pipeline import Pipeline


DATA_PATH = Path("data/processed/running_features_table.csv")
ARTIFACT_DIR = Path("artifacts/models/v1_running_performance")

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

PARAM_GRID = [
    {"n_estimators": 300, "min_samples_leaf": 3, "max_depth": None, "max_features": 0.8},
    {"n_estimators": 400, "min_samples_leaf": 4, "max_depth": None, "max_features": 0.8},
    {"n_estimators": 400, "min_samples_leaf": 4, "max_depth": 4, "max_features": 0.8},
    {"n_estimators": 500, "min_samples_leaf": 5, "max_depth": None, "max_features": 0.7},
]


def metrics(y_true, y_pred, train_std):
    mae = mean_absolute_error(y_true, y_pred)
    rmse = np.sqrt(mean_squared_error(y_true, y_pred))
    return {
        "mae": mae,
        "rmse": rmse,
        "normalized_mae": mae / train_std,
        "normalized_rmse": rmse / train_std,
        "mape": mean_absolute_percentage_error(y_true, y_pred),
    }


df = pd.read_csv(DATA_PATH)
df["start_time_local"] = pd.to_datetime(df["start_time_local"], errors="coerce")
df = df[df["is_continuous_model_candidate"]].copy()
df = df.dropna(subset=[TARGET]).sort_values("start_time_local").reset_index(drop=True)

train_end = int(len(df) * 0.70)
train_val = df.iloc[:train_end].copy()
test = df.iloc[train_end:].copy()

val_start = int(len(train_val) * 0.75)
train = train_val.iloc[:val_start].copy()
val = train_val.iloc[val_start:].copy()

X_train = train[FEATURES]
y_train = train[TARGET]
X_val = val[FEATURES]
y_val = val[TARGET]
X_train_val = train_val[FEATURES]
y_train_val = train_val[TARGET]
X_test = test[FEATURES]
y_test = test[TARGET]

train_std = y_train_val.std(ddof=0)

tuning_rows = []
best_params = None
best_val_rmse = np.inf

for params in PARAM_GRID:
    model = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            ("model", RandomForestRegressor(random_state=42, **params)),
        ]
    )
    model.fit(X_train, y_train)
    pred = model.predict(X_val)
    row = {"params": params}
    row.update(metrics(y_val, pred, y_train.std(ddof=0)))
    tuning_rows.append(row)

    if row["rmse"] < best_val_rmse:
        best_val_rmse = row["rmse"]
        best_params = params

model = Pipeline(
    [
        ("imputer", SimpleImputer(strategy="median")),
        ("model", RandomForestRegressor(random_state=42, **best_params)),
    ]
)
model.fit(X_train_val, y_train_val)

test_predictions = model.predict(X_test)
test_metrics = metrics(y_test, test_predictions, train_std)

baselines = {
    "train_mean": np.repeat(y_train_val.mean(), len(test)),
    "recent_8_train_mean": np.repeat(y_train_val.tail(8).mean(), len(test)),
}
baseline_metrics = {
    name: metrics(y_test, pred, train_std)
    for name, pred in baselines.items()
}

importance = permutation_importance(
    model,
    X_test,
    y_test,
    scoring="neg_mean_absolute_error",
    n_repeats=30,
    random_state=42,
)
feature_importance = (
    pd.DataFrame(
        {
            "feature": FEATURES,
            "mae_increase_when_shuffled": importance.importances_mean,
            "std": importance.importances_std,
        }
    )
    .sort_values("mae_increase_when_shuffled", ascending=False)
    .reset_index(drop=True)
)

prediction_table = test[["activityId", "start_time_local", TARGET]].copy()
prediction_table["prediction"] = test_predictions
prediction_table["residual"] = prediction_table[TARGET] - prediction_table["prediction"]

ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
joblib.dump(model, ARTIFACT_DIR / "model.joblib")
prediction_table.to_csv(ARTIFACT_DIR / "test_predictions.csv", index=False)
feature_importance.to_csv(ARTIFACT_DIR / "feature_importance.csv", index=False)

metrics_payload = {
    "version": "v1_running_performance",
    "dataset": "continuous runs",
    "target": TARGET,
    "model": "RandomForestRegressor",
    "features": FEATURES,
    "best_params": best_params,
    "rows": {
        "continuous": len(df),
        "train_for_tuning": len(train),
        "validation_for_tuning": len(val),
        "final_train": len(train_val),
        "test": len(test),
    },
    "test_metrics": test_metrics,
    "baseline_metrics": baseline_metrics,
    "tuning_results": tuning_rows,
}

with (ARTIFACT_DIR / "metrics.json").open("w") as f:
    json.dump(metrics_payload, f, indent=2)

print("Saved model artifacts to", ARTIFACT_DIR)
print("Best params:", best_params)
print("Test metrics:")
print(json.dumps(test_metrics, indent=2))
print("\nBaselines:")
print(json.dumps(baseline_metrics, indent=2))
print("\nTop feature importances:")
print(feature_importance.head(8).to_string(index=False))
