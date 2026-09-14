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
- Supporting the LLM's explanation of performance.

## Agent Interpretation Rule

- Raw and processed Garmin data describe what actually happened.
- The v1 ML model adds one structured signal: what was better or worse than expected for continuous runs.
- The LLM should combine data, model output, personal context, and evidence, but should not base explanations solely on the model.
- Model outputs should be treated as context for interpretation, not as the final truth.

## Do Not Use The Model For

- Interval workout quality prediction.
- Medical or injury conclusions.
- Exact race-time prediction.
- Fully automated plan generation without evidence and constraints.

## Uncertainty Notes

- Small personal dataset.
- Export currently ends before the newest activities unless manually added.
- Intervals are tracked but excluded from the v1 prediction target.
