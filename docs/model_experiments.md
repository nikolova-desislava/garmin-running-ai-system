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
