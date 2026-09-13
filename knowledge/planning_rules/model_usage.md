# Model Usage Rules

## Current V1 Model

- Dataset: continuous runs only.
- Target: `distance_weighted_efficiency`.
- Model: random forest.
- Features: base training/load features only.

## Use The Model For

- Expected continuous-run performance score.
- Above/below expectation analysis.
- Personal trend context.

## Do Not Use The Model For

- Interval workout quality prediction.
- Medical or injury conclusions.
- Exact race-time prediction.
- Fully automated plan generation without evidence and constraints.

## Uncertainty Notes

- Small personal dataset.
- Export currently ends before the newest activities unless manually added.
- Intervals are tracked but excluded from the v1 prediction target.

