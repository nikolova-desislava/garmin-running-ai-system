# Model Experiments

## 2026-09-16: Recent Activity Load Features

Notebook: `notebooks/09_recent_activity_load_feature_experiment.ipynb`

Purpose: test whether compact prior non-running activity features improve the v1 continuous-run model.

Candidate features tested:

- `prior_7d_strength_count`
- `prior_7d_dance_count`
- `prior_7d_other_sport_count`
- `prior_48h_aerobic_te_sum`
- `prior_48h_anaerobic_te_sum`
- `had_strength_last_48h`
- `had_dance_last_48h`
- `had_hard_activity_last_48h`
- `days_since_last_strength`

Feature groups compared:

- base v1 feature set
- base + 7-day sport counts
- base + 48-hour aerobic/anaerobic training-effect sums
- base + 48-hour recency/hardness flags
- base + all candidate features

Result:

- `base_plus_sport_counts` had the best RMSE (`0.267` vs base `0.270`), but the improvement was very small and MAE was slightly worse than base.
- Recent aerobic/anaerobic training-effect sums worsened the model in this split.
- Recency flags worsened the model in this split.
- The full candidate feature set did not improve meaningfully and increased feature count from 12 to 21.
- `prior_7d_strength_count` had small positive permutation importance in the best variant, but the signal is weak.

Decision:

Do not add the full candidate set to the production v1 model yet.

Keep prior sport counts as a promising idea to revisit with stronger temporal backtesting. If any features are promoted next, prefer a narrow experiment with only:

- `prior_7d_strength_count`
- `prior_7d_dance_count`
- `prior_7d_other_sport_count`

Before productionizing, move prior-activity feature generation into the pipeline and add tests that verify the windows are prior-only.

## 2026-09-16: Pre-Run Recovery Features

Notebook: `notebooks/10_pre_run_recovery_feature_experiment.ipynb`

Purpose: test whether a compact set of pre-run sleep/recovery features improves the v1 continuous-run model without using full-day or end-of-day fields.

Timing rule:

Daily recovery rows are eligible only when their `sleep_end_gmt` is before the run's Garmin `start_time_gmt`. This is meant to avoid using sleep/recovery records that were not available before the run.

Candidate features tested:

- `pre_run_sleep_score`
- `pre_run_body_battery_sleepend`
- `pre_run_resting_hr`
- `pre_run_hrv`
- `pre_run_3sleep_score_avg`

Feature groups compared:

- base v1 feature set
- base + latest pre-run sleep score
- base + 3-sleep pre-run sleep-score average
- base + both sleep-score features
- base + four pre-run recovery features
- base + all recovery candidates

Result:

- `base_plus_3sleep_score_avg` had the best RMSE (`0.270` vs base `0.270`), but the improvement was tiny and MAE was slightly worse than base.
- Latest pre-run sleep score was slightly worse than base.
- The four-feature recovery set worsened performance.
- The full recovery candidate set worsened performance further.
- `pre_run_3sleep_score_avg` had near-zero permutation importance in the best group.
- HRV had meaningful missingness.

Decision:

Do not add these recovery features to the production v1 model yet.

Keep the pre-run 3-sleep average as a weak idea to revisit only with stronger temporal backtesting or a different target. If these features are revisited, keep the sleep-end-before-run timing rule and add pipeline tests for that constraint.
