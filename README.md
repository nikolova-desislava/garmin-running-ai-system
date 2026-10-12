# Garmin Running Analysis

Personal Garmin running analysis for understanding training progress, interval structure, and early modeling signals.

Raw Garmin exports live under `data/` and are ignored by Git. Processed outputs are also ignored and can be regenerated.

## Run the App

From the repository root, with dependencies installed in `.venv` and database credentials configured in the ignored `.env`:

```bash
source .venv/bin/activate
docker compose up -d --wait
alembic upgrade head
streamlit run streamlit_app.py
```

Open http://localhost:8501. Run `alembic upgrade head` after updating the code to apply pending database migrations.

The app has four workspaces: **Training**, **Plan**, **Insights**, and **Profile**. Training is the default calendar for one selected Monday–Sunday week. Plan owns guided four-week creation, review and adjustment; only one week's details display at a time. Clicking a workout opens a focused prescription-and-assistant workspace without shrinking the calendar. Plan shows the same contextual assistant below the selected week. Insights contains reports, and Profile is the compact editor for the running baseline and recurring external commitments. Goals and weekly targets remain in their existing Training controls.

In **Training**, click an empty calendar date to add a workout; optional details may stay blank. A workout added to a past date is automatically recorded as completed. Workouts use stable colours by type and appear together on one calendar, without Requested/Accepted controls. Click a card to review it, use **Complete or update result**, edit it, or delete it. Drag unperformed workouts to reschedule them; the edit date is an accessible fallback. Only AI proposals need Accept/Discard; **Preview AI proposal** shows their proposed cards. Explicitly linked inputs and current plan sessions appear as one card; unrelated older records are never merged by guesswork.

Choose **Rest/Recovery** in the same date-click editor to reserve a rest day. It counts toward the **Rest/Recovery days** target; optional gentle walking/mobility is part of rest, not an extra workout. For a past day, explicitly mark the entry completed if you rested. Empty past dates are never assumed to be rest. A rest entry cannot share its date with ordinary training without a conflict.

Strength offers optional **Upper Body / Lower Body / Full Body / HYROX** choices both when adding entries and when editing current plan workouts. Changing a plan workout's style preserves its exercises for you to review/edit; it does not regenerate exercises automatically. Conflicts show the remaining category counts, relevant dates, and suggested actions. Fixed dates/details and exact weekly targets remain under your control.

**Mark completed** records that you did the workout on its saved date. Optional actual duration, distance, interval details and easier/as-expected/harder feedback are stored only when entered; prescribed quantities are never copied into actuals. Completed calendar inputs count toward weekly progress and stop being future planning obligations. **Undo completion** corrects an accidental input completion before editing/deleting it. Workouts already in a plan use their existing feedback records; **Completed**, **Changed**, **Skipped**, optional feelings/reasons and date corrections remain available. Saving feedback never generates a revision.

Use the visible **Training assistant** in a workout or Plan review. Ask about exercise combinations, evidence, progression, paces, plan quality, or how to handle the workout today while keeping the prescription visible. Previews support explanations only; accepted workouts support validated adjustment proposals. Opening the workspace makes no model call. The LangGraph workflow reads typed records and explicitly linked original planning decisions, retrieves local evidence, and produces structured answers. Typed conversation memory prevents repeated clarification of resolved facts; symptom-aware handling stays separate from ordinary fatigue and cannot diagnose or silently edit a plan. Substitutions, limited-time/ordinary-fatigue variants, and remaining-week swaps remain pending until accepted. See [the assistant architecture and evaluation guide](docs/planning_assistant.md).

**Move workout** is a separate action that creates and accepts a schedule version. The separate recovery check-in is optional and collapsed by default. Feelings are stored independently of RPE and performance metrics; existing recorded metrics are retained when editing feedback. Garmin activity linking and pace derivation are not yet part of this flow.

In **Training → Edit weekly targets**, save run, strength/HYROX, dance, and recovery day counts (0–7 or **Auto**) for the displayed week. These are distinct activity days; Auto leaves a count undecided and zero requests none. Progress and plain-language conflicts refresh after saved changes. Auto feasible ranges describe capacity, not recommended targets. Validation uses today's date automatically and never changes accepted plans.

Click a current plan workout to see **Delete workout** immediately. Uncompleted workouts can be deleted even after their scheduled date. For upcoming workouts, **Edit workout** lets you change the date, name, duration, intensity, run details/distance or exercises. Saving immediately creates a new accepted version internally; the previous prescription and feedback remain in history. A linked calendar input is updated or removed in the same transaction. Completed/changed plan workouts show a disabled delete button with an explanation; correct their feedback separately. Manual edits do not recalculate training load or recovery spacing.

**Generate or revise** now uses saved calendar requests and weekly targets as well as notes and feedback. Generate uses the selected Monday–Sunday week; revisions retain the accepted plan's original range. Supplied dates/details and exact day counts are checked before a proposal can be saved or accepted. Auto counts are proposed by the planner for review. Draft cards appear in Training with a change summary and Accept/Discard below; your accepted plan stays active until acceptance. Each proposal retains its input snapshot. Changed inputs, feedback, accepted workouts or a new calendar day require a fresh proposal.

**Weekly notes · current planner** retains the single notes document and its original range. Calendar inputs take precedence over conflicting legacy scheduling notes. Persistent per-week notes, day-policy editors and explicit classification of changed/mixed outcomes remain deferred; numeric targets cannot be enforced when performed activity categories are unknown. See the [counting policy](docs/calendar_planning_implementation_plan.md#delivered-increment-weekly-counting-and-conflict-validation).

If generation reports a past workout without recorded completion, open its card and use **Mark completed** if you did it, or move/delete it otherwise. The error names its activity and date. Older plan workouts may have no input link, so deleting one does not remove another workout merely because it has a similar date or activity.

The visual calendar uses the tested `streamlit-calendar==1.4.0` and `streamlit==1.64.0` versions pinned in `requirements.txt`. UI modules live under `garmin_training/ui/`; `training_workspace.py` loads the shared read-only weekly view. For browser checks, run `streamlit run tests/fixtures/training_workspace_app.py --server.port 8766 --server.address 127.0.0.1`, then `python scripts/check_training_workspace.py` with the optional Playwright/Chromium dependencies installed. This harness uses only synthetic temporary SQLite data and rejects LLM calls.

`planning_inputs.py` captures and checks proposal inputs; `manual_planning.py` versions explicit edits; `calendar_completion.py` records completion independently of AI generation. Migration `c71e5a9d2b40` adds optional manual actuals plus durable assistant threads, runs and pending proposals. `python scripts/check_calendar_planning_database.py` tests calendar/planning operations and migrations in a disposable local PostgreSQL database. `python scripts/evaluate_assistant.py --output-dir <new-directory>` compares the three local retrieval methods on 30 frozen cases without model or database calls. Automated checks use synthetic data and fake model responses; live-model quality review remains separate.

## Current Pipeline

Run from the repository root.

One command:

```bash
python scripts/run_pipeline.py
```

The main pipeline is offline by default. To also refresh historical weather and
air-quality context from Open-Meteo, run:

```bash
python scripts/run_pipeline.py --with-weather
```

After regenerating pipeline outputs, run the data-contract tests:

```bash
pytest
```

The tests check processed-table contracts, join integrity, run classification consistency, prior-only feature behavior, model artifacts, and report artifacts. See `docs/testing.md` for details.

Script order:

1. `scripts/build_clean_tables.py`
   - Reads raw Garmin JSON exports.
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

5. `scripts/train_v1_running_model.py`
   - Trains the v1 running performance model.
   - Uses continuous runs, base training/load features only, and a random forest model.
   - Saves generated artifacts under `artifacts/models/v1_running_performance/`.

Optional weather step:

- `scripts/enrich_run_weather_context.py`
  - Reads GPS runs from `data/processed/running_model_table.csv`.
  - Fetches hourly historical weather and air quality from Open-Meteo.
  - Joins context by location group and local start hour.
  - Output: `data/processed/run_weather_context.csv`.
  - This file is generated and ignored with the rest of `data/`.

## Reusable Python Layer

The `garmin_training/` package contains callable logic that scripts, notebooks, tests, and a future frontend can reuse:

- `garmin_training.agent.ask_agent(question, mode)`
  - Builds the right context for performance, planning, evidence, or general questions and calls the OpenAI API.
- `garmin_training.planning_assistant.run_assistant_turn(...)`
  - Runs the bounded evidence/context graph, persists an inspectable run, and optionally creates a validated pending proposal.
- `garmin_training.planning.generate_training_plan(planning_window="next_7_days")`
  - Reads weekly input markdown, personal context, planning rules, evidence notes, and the latest report to draft a date-ranged training plan.
- `garmin_training.planning.revise_training_plan(feedback)`
  - Revises the latest weekly plan using the same planning context plus user feedback.
- `garmin_training.reports.generate_performance_report()`
  - Builds the markdown performance report and report figures from processed tables and v1 model artifacts.
- `garmin_training.weather.build_run_weather_context()`
  - Enriches GPS runs with Open-Meteo hourly weather and air-quality context.

The files in `scripts/` are command-line entry points. Some are thin wrappers around `garmin_training/`; the ingestion, feature, and model-training scripts remain standalone pipeline stages until they are worth refactoring into the package.

## Notebook Reading Order

Notebooks are analysis history and reporting aids. They are not required to run the pipeline.

- `notebooks/01_exploration.ipynb`
  - Earliest Garmin activity exploration.

- `notebooks/02_cleaning_and_analysis.ipynb`
  - Original cleaning and preliminary analysis notebook.
  - The reproducible cleaning path now lives in `scripts/build_clean_tables.py`.

- `notebooks/03_run_classification.ipynb`
  - Review notebook for FIT-based interval classification.

- `notebooks/04_continuous_run_improvement_model.ipynb`
  - First raw pace model.
  - Useful as a baseline, but pace alone was not a good target.

- `notebooks/05_distance_weighted_efficiency_model.ipynb`
  - Tests the custom score:
    `distance_weighted_efficiency = (speed_m_per_min / avgHr) * log1p(distance_km)`.

- `notebooks/06_sports_science_feature_analysis.ipynb`
  - Reviews retained sports-science features.
  - Includes correlation checks and feature importance.

- `notebooks/07_model_comparison.ipynb`
  - Compares the same feature set across ridge, elastic net, random forest, XGBoost, and a small neural network.
  - Uses chronological train/test splits, baseline comparisons, and permutation feature importances for the best models.

- `notebooks/08_sleep_wellness_feature_check.ipynb`
  - Tests whether sleep/wellness feature groups improve ridge, elastic net, and random forest.
  - Compares feature-group deltas against a base training-only feature set and reports permutation importances.

- `notebooks/09_recent_activity_load_feature_experiment.ipynb`
  - Tests compact prior activity features for strength, dance, other sports, and 48-hour Garmin training-effect load.
  - Finds only a very small RMSE improvement from 7-day sport counts, so the full candidate set is not promoted to v1.

- `notebooks/10_pre_run_recovery_feature_experiment.ipynb`
  - Tests pre-run sleep/recovery features using only daily rows whose sleep ended before the run start.
  - Finds only a tiny RMSE improvement from a 3-sleep score average, so recovery features are not promoted to v1.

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

Use `random_forest` as the v1 model.

Why:

- continuous runs provide more data and better match the future agent/planning use case than the narrower clean-aerobic subset
- random forest had the best continuous-run performance among the tested models
- random forest can capture simple non-linear relationships between training load, recovery context, and performance
- permutation importance works naturally with it
- it is easier to sanity-check than XGBoost or a neural network on this amount of data

Use only the base training/load feature set for v1.

Why:

- sleep/wellness features did not improve the continuous random forest enough to trust
- `stress_averageStressLevel` gave only a tiny RMSE gain and slightly worse MAE
- `health_hrv_value` and `restingHeartRate` worsened the continuous random forest result
- all-wellness feature sets were worse than the base training/load feature set

Keep elastic net, ridge, and sleep/wellness experiments as analysis history, not as the v1 production path.

## V1 Model Output

`scripts/train_v1_running_model.py` writes:

- `artifacts/models/v1_running_performance/model.joblib`
- `artifacts/models/v1_running_performance/metrics.json`
- `artifacts/models/v1_running_performance/test_predictions.csv`
- `artifacts/models/v1_running_performance/feature_importance.csv`
- `artifacts/models/v1_running_performance/new_activity_predictions.csv` when `scripts/predict_new_activities.py` is run

Current held-out test metrics:

- MAE: `0.189`
- RMSE: `0.270`
- normalized MAE: `0.780`
- normalized RMSE: `1.112`
- MAPE: `10.15%`

The v1 model beats both simple baselines on the held-out test split.

## New Activity Prediction

Put manually exported recent `.fit` or `.zip` activity files under `data/new_activities/`, then run:

```bash
python scripts/predict_new_activities.py
```

This parses the new FIT files, applies the same interval/continuous classification rule, predicts only continuous runs with the saved v1 model, and writes `artifacts/models/v1_running_performance/new_activity_predictions.csv`.

## Knowledge Layer

`knowledge/` contains the starting schema for the future RAG/planning layer:

- `knowledge/evidence_sources/sources.md`: external cited evidence for later RAG.
- `knowledge/personal_profile/`: goals, preferences, and constraints.
- `knowledge/planning_rules/`: training-plan and model-usage rules.

## Agent Context

Build the generated v1 agent context with:

```bash
python scripts/build_agent_context.py
```

This writes `artifacts/agent_context/agent_context.md`, which combines model metrics, feature importance, prediction examples, personal context, planning rules, and the evidence source index.

Build the generated v1 performance report with:

```bash
python scripts/explain_performance.py
```

This writes `artifacts/reports/performance_report.md`, a compact markdown report covering trends, best runs, other activities, model expectations, contributors, and caveats. Figures are saved under `artifacts/reports/figures/`.

In `performance` mode, `scripts/ask_agent.py` includes this report when it exists.

Generate a draft weekly training plan with:

```bash
python scripts/generate_training_plan.py
```

This reads the planning context, stores a draft version in PostgreSQL, and exports Markdown/JSON as `artifacts/plans/training_plan_YYYY-MM-DD_to_YYYY-MM-DD_vN.*`. The draft must be accepted in Streamlit before it becomes the active plan.

Revise the latest plan for the same week with:

```bash
python scripts/revise_training_plan.py "Add dance Friday at 18:00 and make the week lighter."
```

This records the feedback against the accepted database version, stores the LLM response as the next draft version, and exports a matching `_vN` Markdown/JSON pair. Accepting it supersedes the previous accepted version; discarding it cancels the pending revision.

In `planning` mode, `scripts/ask_agent.py` includes the accepted PostgreSQL plan when one exists.

Agent experiments and model-choice notes are documented in `docs/agent_experiments.md`.

Ask the CLI agent with:

```bash
python scripts/ask_agent.py --mode performance "Which were my best runs?"
python scripts/ask_agent.py --mode planning "Is this training week realistic?"
python scripts/ask_agent.py --mode evidence "What does the evidence say about plyometrics?"
```

`evidence` mode uses simple tag/keyword retrieval from `knowledge/evidence_sources/sources.md` so the agent receives only the most relevant evidence sections. This is the first lightweight RAG step; no vector database is used yet.

## Next Step

The rolling four-week running outlook is now visible and persisted as immutable
revisions. It uses source-qualified athlete state, weekly targets, recovery and known
commitments to build four detailed weeks, with Week 1 actionable and Weeks 2–4
provisional. A versioned benchmark-to-pace policy supplies pace ranges paired with
RPE when the saved benchmark is current; otherwise the plan stays effort based.
The running trajectory uses persistent establish/build/recovery/return stages, 0.5 km
rounding for easy and long runs, and purposeful tempo/interval templates with 100 m
repetition units. The outlook UI puts pace before RPE when a benchmark supports it.
See the [Stage 1 notes](docs/athlete_state.md), the
[approved running policy](docs/running_outlook_policy_approval.md), and the
[training outlook plan](docs/training_outlook_plan.md).

The existing weekly proposal flow now copies the outlook's actionable running
sessions unchanged and lets the existing planner compose the remaining categories.
Next, adapt rolling revisions from completion/feedback and add explicit strength/HYROX
coordination. Detailed strength/HYROX progression and Garmin sync remain deferred.
