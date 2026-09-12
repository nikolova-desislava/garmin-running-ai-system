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

## Next Step

Compare model families using the same retained columns:

- linear/ridge regression
- tree-based models
- simple neural network

Then add weather/AQI context, because environmental variability is likely a major remaining noise source.
