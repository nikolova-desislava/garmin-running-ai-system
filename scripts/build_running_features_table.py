from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


PROCESSED = Path("data/processed")
MODELING_TABLE = PROCESSED / "running_modeling_table.csv"
OUTPUT = PROCESSED / "running_features_table.csv"


def add_prior_rolling_sum(
    df: pd.DataFrame,
    value_col: str,
    output_col: str,
    window_days: int,
) -> pd.Series:
    values = []
    for row in df.itertuples():
        start = row.start_time_local - pd.Timedelta(days=window_days)
        mask = (df["start_time_local"] < row.start_time_local) & (df["start_time_local"] >= start)
        values.append(df.loc[mask, value_col].sum(skipna=True))
    return pd.Series(values, index=df.index, name=output_col)


def build_features_table() -> pd.DataFrame:
    features = pd.read_csv(MODELING_TABLE)
    features["start_time_local"] = pd.to_datetime(features["start_time_local"], errors="coerce")
    features = features.sort_values("start_time_local").reset_index(drop=True)

    features["speed_m_per_min"] = features["distance_km"] * 1000 / features["duration_min"]
    features["efficiency_factor"] = features["speed_m_per_min"] / features["avgHr"]
    features["distance_weighted_efficiency"] = features["efficiency_factor"] * np.log1p(features["distance_km"])

    max_hr_estimate = max(float(features["maxHr"].max()), 190.0)
    features["max_hr_estimate_used"] = max_hr_estimate
    hr_reserve_denominator = max_hr_estimate - features["restingHeartRate"]
    features["avg_hr_reserve_ratio"] = ((features["avgHr"] - features["restingHeartRate"]) / hr_reserve_denominator).clip(0, 1)

    # Banister-style TRIMP using the common exponential HR-reserve weighting.
    features["banister_trimp"] = (
        features["duration_min"]
        * features["avg_hr_reserve_ratio"]
        * (0.64 * np.exp(1.92 * features["avg_hr_reserve_ratio"]))
    )

    features["rolling_7d_trimp_prior"] = add_prior_rolling_sum(features, "banister_trimp", "rolling_7d_trimp_prior", 7)
    features["rolling_42d_trimp_prior"] = add_prior_rolling_sum(features, "banister_trimp", "rolling_42d_trimp_prior", 42)
    features["acute_chronic_trimp_ratio"] = features["rolling_7d_trimp_prior"] / features["rolling_42d_trimp_prior"].replace(0, np.nan)
    return features


def main() -> None:
    features = build_features_table()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    features.to_csv(OUTPUT, index=False)

    print(f"Wrote {OUTPUT}: {features.shape[0]} rows, {features.shape[1]} columns")
    print("\nNew feature missingness:")
    new_cols = [
        "efficiency_factor",
        "distance_weighted_efficiency",
        "banister_trimp",
        "rolling_7d_trimp_prior",
        "rolling_42d_trimp_prior",
        "acute_chronic_trimp_ratio",
    ]
    print(features[new_cols].isna().sum().to_string())


if __name__ == "__main__":
    main()
