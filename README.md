# Garmin Running Analysis

Personal Garmin running analysis for understanding training progress, interval structure, and early modeling signals.

Raw Garmin exports live under `data/` and are ignored by Git. Processed outputs are also ignored and can be regenerated.

## Current Pipeline

Run from the repository root.

1. `02_cleaning_and_analysis.ipynb`
   - Exploratory cleaning notebook.
   - Builds the first processed tables from Garmin JSON exports.
   - Main output used downstream: `data/processed/running_model_table.csv`.

2. `scripts/classify_runs_from_fit.py`
   - Parses Garmin FIT files from the uploaded-files ZIP.
   - Matches FIT files to cleaned runs.
   - Classifies `continuous` vs `interval_like` using structured short-lap patterns.
   - Adds PR and threshold-effort flags.
   - Output: `data/processed/runs_fit_classified_review.csv`.

3. `scripts/build_running_modeling_table.py`
   - Joins `running_model_table.csv` with FIT-derived labels on `activityId`.
   - Keeps focused modeling/audit columns.
   - Output: `data/processed/running_modeling_table.csv`.

4. `scripts/build_running_features_table.py`
   - Adds retained sports-science features:
     - `efficiency_factor`
     - `distance_weighted_efficiency`
     - `banister_trimp`
     - `rolling_7d_trimp_prior`
     - `rolling_42d_trimp_prior`
     - `acute_chronic_trimp_ratio`
   - Output: `data/processed/running_features_table.csv`.

## Notebook Reading Order

- `01_exploration.ipynb`
  - Earliest Garmin activity exploration.

- `02_cleaning_and_analysis.ipynb`
  - Main cleaning and preliminary analysis notebook.
  - Eventually this should be extracted into scripts.

- `03_run_classification.ipynb`
  - Review notebook for FIT-based interval classification.

- `04_continuous_run_improvement_model.ipynb`
  - First raw pace model.
  - Useful as a baseline, but pace alone was not a good target.

- `05_distance_weighted_efficiency_model.ipynb`
  - Tests the custom score:
    `distance_weighted_efficiency = (speed_m_per_min / avgHr) * log1p(distance_km)`.

- `06_sports_science_feature_analysis.ipynb`
  - Reviews retained sports-science features.
  - Includes correlation checks and feature importance.

- `07_model_comparison.ipynb`
  - Compares the same feature set across ridge, elastic net, random forest, XGBoost, and a small neural network.
  - Uses chronological train/test splits, baseline comparisons, and permutation feature importances for the best models.

- `08_sleep_wellness_feature_check.ipynb`
  - Tests whether sleep/wellness feature groups improve ridge, elastic net, and random forest.
  - Compares feature-group deltas against a base training-only feature set and reports permutation importances.

## Current Modeling Target

The best current target is:

```text
distance_weighted_efficiency = (speed_m_per_min / avgHr) * log1p(distance_km)
```

This captures progress better than raw pace because early runs were shorter/faster and later runs became longer/slower.

Important caveat: this score is still strongly distance-influenced, so it should be interpreted as endurance-weighted efficiency, not pure speed fitness.

## Current Feature Decision

Kept:

- efficiency factor
- distance-weighted efficiency
- TRIMP-style internal load
- prior 7-day / 42-day TRIMP load
- acute/chronic TRIMP ratio

Removed from the main feature table after exploration:

- Riegel-equivalent features
- FIT aerobic decoupling features

They did not add enough signal in the first pass and made the feature table noisier.

## Current Model Decision

Use `elastic_net` and `random_forest` as the main candidate models for the next stage.

Why:

- the comparison results indicate that elastic net and random forest are the strongest current options
- elastic net keeps a regularized linear model in the mix, which is useful with correlated features and a small dataset
- random forest can capture simple non-linear relationships between training load, recovery context, and performance
- permutation importance works for both models
- both are easier to sanity-check than XGBoost or a neural network on this amount of data

Keep `ridge` as a sanity-check baseline, not as the main model.

Why:

- it is stable, regularized, and interpretable
- it helps show whether elastic net and random forest are learning useful structure or only overfitting noise
- if sleep/wellness features only help random forest but not the linear models, treat the result as promising but uncertain

Do not carry XGBoost or the neural network forward unless `07_model_comparison.ipynb` shows a clear and stable improvement over elastic net and random forest.

## Next Step

Run `08_sleep_wellness_feature_check.ipynb` and decide which sleep/wellness feature groups, if any, improve performance enough to keep.
