# Testing

## Saved training profile

`tests/test_training_profile.py` exercises declarations, persistence, migrations
and read-only context with synthetic data. `tests/test_training_profile_ui.py`
checks save/reload, stale forms, unknown mileage, limitations and recurring-template
isolation through Streamlit AppTest. The disposable PostgreSQL runner also includes
profile storage/migration tests. See [profile setup](training_profile.md).

## Offline planning-quality baseline

`tests/test_planning_evaluation.py` tests the offline evaluator with synthetic
inputs, blocked model/database entry points, and temporary output directories.
It covers frozen scenarios, controlled input pairs, constraint preservation,
unknown versus failed checks, catalog matching, set-volume heuristics, malformed
outputs, provenance, and non-overwriting reports. This is separate from evidence
that a model produces good plans. See [the evaluation guide](planning_evaluation.md)
for the 14 scenarios, CLI, review rubric, and requirements for a future paid batch.

This project uses tests mostly as pipeline and data-contract checks. The goal is not to freeze exact row counts, exact model scores, or exact report text. Garmin exports will grow over time, so the tests focus on invariants that should remain true as the dataset changes.

Run the tests from the repository root:

```bash
pytest
```

If `pytest` is not installed in the active environment:

```bash
pip install -r requirements.txt
```

## Test Layers

### Processed Data Contracts

`tests/test_processed_data_contracts.py`

Checks that the core processed CSV files exist, are non-empty, and expose required columns. It also verifies one-row-per-activity tables have unique `activityId` values, basic run fields are plausible, and boolean contract columns remain boolean-like.

These tests catch common pipeline breakages such as missing outputs, renamed columns, broken unit conversions, invalid dates, duplicated joins, and impossible run values.

### Join And Classification Contracts

`tests/test_join_and_classification_contracts.py`

Checks that FIT classification covers all cleaned runs, modeling/features tables preserve the cleaned run set, and `run_type_fit` is consistent with interval/continuous flags.

These tests protect the boundary between raw cleaned runs, FIT-derived classification, and model-facing tables.

### Feature Contracts

`tests/test_feature_contracts.py`

Checks that derived efficiency features match their documented formulas, feature values are finite/plausible, and selected rolling features can be recomputed using only earlier runs. It also checks the v1 model feature list against a denylist of current-run, target-derived, or clearly post-workout fields.

These tests are not a full leakage proof, but they catch obvious future-data and target-leakage mistakes.

### Model Artifact Contracts

`tests/test_model_artifact_contracts.py`

Checks that the v1 model artifacts exist, `metrics.json` has the expected shape, feature importance matches the saved model feature list, test predictions line up with the chronological holdout split, and saved row counts match processed data.

These tests do not require exact metrics. They verify that the model output is structurally valid and still evaluated chronologically.

### Report Artifact Contracts

`tests/test_report_artifact_contracts.py`

Checks that the generated performance report exists, contains expected high-level sections, and that expected figure files exist as non-empty PNGs.

This is a smoke test for report generation, not a visual design approval test.

### Weather Context Contracts

`tests/test_weather_context.py`

Checks that weather enrichment groups runs by location, combines weather and air-quality responses, and joins hourly context back to runs by local start hour.

These tests mock Open-Meteo responses, so they validate pipeline logic without requiring network access.

### Planning Contracts

`tests/test_planning_contracts.py`

Checks that the planner prompt includes the evidence-based rules, extracted evidence index and workout library, and requests one JSON response. Markdown is rendered locally from the assembled plan.

These tests also check that the planner can format a candidate workout menu and exercise-selection guide from the structured YAML libraries, parse/write structured plan JSON next to markdown outputs, validate generated plan JSON against known workout template IDs and allowed session fields, and summarize plan load with review warnings. They do not call the OpenAI API. They protect the planning context and output contract.

`tests/test_planner_output.py` covers the strict editable-output contract, fixed input/UUID assembly, exact protected-session copying, exercise quantities, response completion, stale snapshots, rollback after flush, revision retry, exports, rendering and the saved-draft export UI. Successful fake responses must satisfy the actual API schema.

The simplified rebuild passed 543 full-suite tests, followed by all 50 focused output tests after three final cases were added. The final disposable PostgreSQL run passed 127 tests and removed its database. Two live current-version generations passed on a frozen snapshot, taking 27.97 s and 33.89 s through validation/rendering. See [implementation and paired speed results](planner_generation.md) for methodology, baseline failures and limitations. Real user-led acceptance/restart verification remains pending.

### Database Model And Migration Contracts

`tests/test_database_models.py`

Checks that the adaptive-planning schema contains the expected tables, persists a plan/version/session/outcome lifecycle, prevents multiple accepted versions of the same plan, and can run the initial Alembic migration both forwards and backwards against a temporary database.

### Planning Lifecycle And Feedback Contracts

`tests/test_planning_lifecycle.py`, `tests/test_planning_database_integration.py`, and `tests/test_training_feedback.py`

Checks draft acceptance/discarding, revision status transitions, database-backed LLM generation without real API calls, session-outcome updates, recovery check-ins, and inclusion of recent recorded feedback in revision prompts.

### Workout Library Contracts

`tests/test_workout_library_contracts.py`

Checks that the structured running workout YAML has the expected top-level shape, required workout fields, unique workout/variant IDs, and selection rules that reference existing workout templates.

It also checks the structured strength/HYROX YAML has concepts, session slots, constraints, reusable components, session templates, and template-selection rules that reference valid templates/components. The exercise catalog, composition rules, and personal exercise preferences are checked for stable schema and valid references.

`tests/test_workout_library_loader.py`

Checks that project code can load the structured workout libraries and query workouts, variants, templates, components, categories, lower-body-load groups, exercises by movement pattern, and exercises by goal.

## When To Update Tests

Update tests when a project contract intentionally changes, such as:

- adding or renaming model-facing columns
- changing run classification labels
- changing the v1 target
- changing the model split strategy
- adding/removing required report figures

Do not update tests just because a new Garmin export changes row counts, dates, model metrics, or report values. Those are expected to evolve.
