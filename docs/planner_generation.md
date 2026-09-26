# Faster, simpler plan generation

Rebuilt on 2026-09-25 after the earlier uncommitted implementation was removed.

## Scheduling workflow update (2026-09-26)

The planner now derives open scheduling demand from weekly targets and supports compatible two-session days. Draft weeks can be revised before acceptance; accepted sessions have a narrowly scoped revision path. A confirmed, versioned clear action preserves fixed inputs and factual history. See [Planning workflow refactor](planning_workflow_refactor.md) for contracts, lifecycle semantics and verification. The earlier benchmark below predates this scheduling change.

## How it works

1. Existing preflight checks load a frozen input snapshot and reject infeasible requests before calling the model.
2. `planner_output.py` builds one strict response contract. Each required workout has a named slot; fixed dates/details and database UUIDs are absent from model output. Optional retained sessions use short slot names, which Python maps to saved IDs.
3. The model returns only editable workouts and concise plan summaries, once, as JSON. Protected and past prescriptions are copied verbatim in Python. Weekday, session type, Other name and repeated intensity/duration fields are derived rather than generated twice.
4. Existing content, calendar, preservation, target and stale-snapshot validators check the assembled plan. The existing transaction saves a draft; acceptance remains explicit.
5. `plan_rendering.py` renders Markdown from that same plan. Exports use temporary files. An export failure returns the saved draft with a warning; **Export plan files** retries locally without another model call.

This adds two small application modules. It does not add a migration, a new orchestration layer, automatic semantic retries, or another model. Existing historical JSON/fenced exports remain readable. The user's Luna model selection is preserved.

### Acceptance after switching weeks

The input snapshot now loads accepted history for the selected date range, including a week whose plan was superseded when another week became active. Previously it consulted only the globally active plan, while saving still attached predecessors from the selected week's accepted version. This mismatch caused `Each retained accepted session needs a unique valid source_session_id` on acceptance. The range-based lookup also preserves that week's completed/fixed workouts and manually removed entries.

Drafts already generated without that history must be regenerated; acceptance now explains this instead of reporting an ID error. Existing records are not rewritten. Regression cases cover generation, save, acceptance and reload after switching weeks for ordinary, fixed and completed workouts, plus rejection of an older incomplete draft without changing the active plan. The full 550-test suite and 131 disposable PostgreSQL checks passed after this fix. Diagnosis used a read-only application database transaction; no application records were changed and no model calls were made.

## Measured speed

Four paid requests, alternating baseline/current then current/baseline, used the same frozen next-week snapshot, shared data context and `gpt-6-luna`. The baseline is commit `42e1d17` with its original Markdown-plus-JSON prompt. Each version used its own output instructions, default reasoning, no SDK retries, a 180-second timeout and a 16,000 output-token cap (not reached).

| Version | API times | Valid plans | Median output tokens |
| --- | --- | --- | --- |
| Committed planner | 55.65 s, 60.10 s | 1 / 2 | 7,760 |
| Simplified rebuild | 27.91 s, 33.82 s | 2 / 2 | 3,275 |

The rebuilt planner's median API time was **30.86 s versus 57.88 s: 46.7% lower**. Output tokens, including reasoning, fell **57.8%**. The input was larger (43,178 versus 38,076 tokens) because of the strict response schema, so this is not a claim of lower total token use or cost. The first call of each version had no cached input; both second calls had almost fully cached input.

Including validation and Markdown rendering, the rebuilt plans were ready in **27.97 s and 33.89 s**. The successful baseline plan took **60.16 s**; its other response failed on a malformed UUID. Both valid rebuilt plans contained nine sessions. Context preparation took 0.14 s; request preparation took about 0.01 s for baseline and 0.08 s for the rebuild. These timings exclude database persistence and Streamlit rerendering.

This is a two-run-per-version spot check of one existing week with four protected sessions and five editable requests. It supports a speed improvement for this workflow, not a universal latency or reliability guarantee, and does not score training quality. It is not a benchmark of an entirely automatic empty week. The failed baseline response is included in API timing but is not counted as a successful plan.

Private requests, responses, assembled plans and source hashes are ignored under `artifacts/benchmarks/planner_speed_20260925T070231Z/`. No application database was accessed by the benchmark and no plan was saved or accepted.

Reproduce with a private frozen snapshot:

```bash
.venv/bin/python scripts/benchmark_plan_generation.py \
  --snapshot artifacts/benchmarks/custom_workout_fix/snapshot.json \
  --baseline-ref 42e1d17 --pairs 2
```

This performs four paid requests. `--pairs 1` performs two. A trusted baseline revision is executed as local code; the script does not change the checkout.

## Verification

- Full regression run: **543 tests passed**.
- After adding the final three renderer/rollback/UI cases: **all 50 focused planner-output tests passed**; there are now 546 tests collected. The full-suite count predates those three additions.
- Final disposable PostgreSQL run: **127 tests passed**, including the new contract checks, ID binding, generation/revision, failed revision retry, stale inputs, rollback after flush, export failure/retry, discard, acceptance and reload. Its temporary database was removed. The UI case itself uses synthetic SQLite.
- Successful API test doubles validate against the actual request schema; malformed outputs are explicit negative tests.
- No real user workout or plan records were changed. User-led acceptance/restart verification remains separate.
