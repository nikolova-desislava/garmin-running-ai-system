# RunSage

**A personal running and HYROX planner with contextual AI assistance and auditable adjustments.**

RunSage combines deterministic workout planning with an evidence-grounded LangGraph
assistant. The planner constructs a four-week rolling outlook from a saved baseline,
goals and commitments. The assistant explains that plan and can select bounded changes
that remain pending until the athlete approves them.

**Status: v1.0 preparation.** The core workflow is implemented; evaluation and public
release review are in progress. This is a single-user application, not a validated
coaching system or an authenticated public service.

The v1 interface contains **Training, Plan and Profile**. Insights/performance
reports are temporarily hidden while their analysis and presentation are improved.
The reporting code and existing data remain available for development; reports
will return in a follow-up release after review.

## Try it without private data or API costs

Tested on Python 3.12 and Linux. From the repository root:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-core.txt
streamlit run scripts/demo_app.py
```

The demo creates temporary SQLite storage with a synthetic profile, four accepted
weeks, an external commitment and a manually completed run. Explore **Training**,
**Plan** and **Profile**, inspect workouts, and record feedback. The assistant is
explicitly **scripted/offline**: it demonstrates context and persistence without
pretending to be live AI. It never uses your application database, Garmin export,
private report or API key. Restart the server for a new demo database.

![Training calendar with synthetic workouts](docs/images/demo_training.png)

[See the four-week plan](docs/images/demo_plan.png) and
[scripted assistant preview](docs/images/demo_assistant.png).

## What works

- Guided four-week running, strength and HYROX planning; exact or Auto weekly counts,
  selected start dates, fixed commitments, and preview before acceptance.
- Constraint-first joint scheduling across running and HYROX/strength demand, with a
  bounded LLM choosing only among validator-passed arrangements and a deterministic fallback.
- Structured running prescriptions and rotating gym sessions, with saved decisions
  explaining the baseline, pace calculation, progression and exercise composition.
- Calendar editing, completion, optional actual distance/duration/interval details,
  subjective feedback, and recovery observations.
- Contextual explanations using profile, plan goals, commitments, feedback and local
  evidence passages. Completion never turns prescribed quantities into actuals.
- Bounded exercise substitutions, gym-session reductions and schedule swaps, followed
  by explicit approval, fresh-context checks and an immutable accepted version.

The workout and progression builders are **deterministic policies**, not an
LLM-generated coaching model. The LLM can choose among Python-validated weekly
arrangements, route questions, explain context and select bounded adjustments.
Historical experimental ML does not determine training prescriptions.

## Architecture

```mermaid
flowchart LR
    UI[Streamlit: Training / Plan / Profile] --> State[Typed profile, goals, commitments and feedback]
    State --> Snapshot[Athlete-state projection with provenance]
    Snapshot --> Policy[Deterministic running and gym policies]
    Policy --> Schedule[Validator-passed schedule candidates]
    Schedule --> Select[Bounded LLM selector or deterministic fallback]
    Select --> Preview[Four-week preview]
    Preview --> Approval[Explicit acceptance]
    Approval --> DB[(PostgreSQL: versioned plans and outcomes)]
    DB --> Context[Current assistant context]
    Context --> Graph[Bounded LangGraph workflow]
    Corpus[Reviewed local evidence notes] --> Retrieve[Heading chunks + lexical/character TF-IDF]
    Retrieve --> Graph
    Graph --> Answer[Structured answer and source references]
    Graph --> Candidates[Python-validated alternatives]
    Candidates --> Pending[Pending proposal]
    Pending --> Guard[Approval + fresh-state validation]
    Guard --> DB
```

See [architecture and boundaries](docs/architecture.md) and the
[assistant implementation guide](docs/planning_assistant.md).

## Run with persistent storage and live AI

Install `requirements-core.txt`, then configure a new checkout:

```bash
test -f .env || cp .env.example .env
# Edit .env: choose a local password and matching GARMIN_DATABASE_URL.
docker compose up -d --wait
alembic upgrade head
streamlit run streamlit_app.py
```

Keep an existing `.env`; do not overwrite your credentials. Compose provides
PostgreSQL 17. `OPENAI_API_KEY` enables submitted live assistant requests, bounded
schedule selection and legacy AI proposal controls. Without it, plan creation uses
the deterministic schedule fallback. `OPENAI_ASSISTANT_MODEL` and
`OPENAI_SCHEDULE_MODEL` default to `OPENAI_MODEL`, then `gpt-6-luna`. Opening a workout does not make a paid request. Hosted tracing
is opt-in and requires the optional `langfuse` dependency from `requirements.txt`.

Run migrations after updates. Back up PostgreSQL before deploying changes.
There is no authentication or multi-user isolation; keep the server local.

## Evaluation and tests

```bash
python -m pip install -r requirements-dev.txt
python scripts/check_core.py
python scripts/evaluate_assistant.py --output-dir artifacts/my-offline-evaluation
```

CI runs the synthetic core suite without private data, PostgreSQL or provider
credentials. The separate disposable-PostgreSQL checker exercises persistence and
migrations. Tests requiring generated historical data are outside the core command.

For the optional Chromium demo check, install the browser with
`python -m playwright install chromium`, start
`streamlit run scripts/demo_app.py --server.port 8771`, then run
`python scripts/check_release_demo.py` in a second terminal. This checks navigation
and the scripted assistant and refreshes the synthetic screenshots; it is not a
complete browser regression suite.

Evaluation distinguishes:

1. **Deterministic correctness:** contracts, protected history, stale approval,
   lineage, completion counting and workflow integration.
2. **Retrieval:** the existing 30 topic cases plus exact supporting/limiting passage
   annotations. Keyword relevance alone does not establish claim support.
3. **Live assistant quality:** a small budgeted synthetic Luna smoke run and explicit
   qualitative review. Structural success does not establish useful coaching.

See [evaluation results and rubric](docs/assistant_evaluation_results.md). Paid runs
require `--allow-paid` and a shared durable ledger. The default cap is ten requests;
`--max-calls` supports up to twenty only within an explicitly authorized allowance.
The cap includes application retries, and SDK retries are disabled. The evaluator
permits only `gpt-6-luna`.

## Limits and release scope

- Exact progression percentages, distance proportions and exercise recipes are
  application policies. Broad research does not prove an exact personalized dose.
- Retrieval uses curated summaries and lexical/character TF-IDF, not trained
  embeddings. Citation validation checks availability, not semantic entailment.
- Feedback is manual and optional; missing metrics remain unknown. Activity API
  synchronization and automatic performance-driven replanning are deferred.
- The assistant is not a diagnostic or rehabilitation service. Symptom handling
  is bounded guidance, not clinical validation.
- Historical analytics/prediction remain experimental and separate from planning.
  Their weak validation and known consistency issues are documented in the
  [historical pipeline notes](docs/historical_pipeline.md).
- Core direct dependencies are pinned to tested versions, not a complete transitive
  lockfile. Fresh installation and hosted CI need verification before release.

[The release checklist](docs/v1_release_plan.md) tracks remaining acceptance criteria.
Public release is also gated on [privacy/history review](docs/public_release_review.md)
and the owner's license choice. No v1.0 tag has been created.

## Repository map

| Location | Responsibility |
| --- | --- |
| `garmin_training/` | Reusable contracts, policies, persistence and assistant services |
| `garmin_training/ui/` | Streamlit presentation |
| `knowledge/evidence_sources/` | Reviewed notes and source registry |
| `knowledge/workout_library/` | Exercise catalogue and workout templates |
| `evaluations/assistant/` | Retrieval annotations and assistant review cases |
| `scripts/` | Demo, evaluation, verification and historical pipeline entry points |
| `tests/` | Synthetic service, policy, model-boundary and UI regressions |
| `docs/` | Architecture, decisions, evaluation and release checklist |

Raw exports and generated artifacts stay outside version control. The release review
records remaining tracked personal-context files that need an approved cleanup decision.
