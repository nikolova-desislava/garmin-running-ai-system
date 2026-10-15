# Assistant evaluation — 2026-10-14

## Scope and reproducibility

This is an initial evaluation, not a claim of validated coaching. It reuses the 15
existing behavior cases and 30 retrieval queries. A separate six-query development
set annotates exact passages that support a claim or explain its limits. Annotations
and the qualitative review below were authored by the coding assistant; independent
human review is pending. These are not untouched held-out benchmarks.

Machine-readable [retrieval results](../evaluations/assistant/results/2026-10-14_retrieval.json)
and [synthetic live inputs/outputs](../evaluations/assistant/results/2026-10-14_luna_smoke.json)
are tracked. The live snapshot records context, policy/prompt/corpus versions, turns,
usage, and failures. It contains no private Garmin or application records.

Run the offline benchmark:

```bash
python scripts/evaluate_assistant.py --output-dir artifacts/new-offline-evaluation
```

For a separately authorized paid rerun:

```bash
python scripts/evaluate_assistant_live.py --allow-paid --max-calls 10 \
  --ledger artifacts/evaluations/shared-call-budget.jsonl \
  --output-dir artifacts/evaluations/new-live-run
```

Reuse the **same ledger across retries/restarts** for one authorization. Attempts are
recorded before network requests; failed requests and adapter repairs count. SDK
retries are disabled. The runner refuses existing output directories and requests
outside its model/size limits. Never delete/reset the ledger to bypass a call budget.
Live calls are opt-in; CI never runs them. The API key is read only by the paid CLI.

## Retrieval results

| Method | Topic relevance@5, 30 cases | Topic-support classification | Exact annotated passage hit@5, 6 cases | MRR@5 |
| --- | ---: | ---: | ---: | ---: |
| Word TF-IDF | 93.3% | 96.7% | 83.3% | 0.667 |
| Character TF-IDF | 96.7% | 100% | 83.3% | 0.639 |
| Hybrid | 100% | 100% | 100% | 0.694 |

The original relevance metric is an expected keyword anywhere in the retrieved text;
it is retained for comparison, not relabelled semantic accuracy. The new metric
requires the annotated passage identity. Examples test exact-dose limits, unknown
load, causal HYROX claims, fixed-percentage safety claims, core transfer and
volume-equated frequency. MRR shows the desired passage is not always ranked first.
The annotations are deliberately non-exhaustive: a different passage could also be
useful. Neither metric proves that an answer is entailed by its citations.

## Live Luna smoke run

One synthetic profile: self-reported 18 km/week, a dated 30-minute 5 km benchmark,
three runs/two strength days, an Other commitment, and a completed run with unknown
actual distance. The production graph and structured model adapter were used.

- Model alias: `gpt-6-luna`; prompt `planning-assistant-v3.1`.
- **10 provider requests**, including validation repairs. No further calls were made.
- **4/5 turns completed**. One turn was blocked when its requested repair would have
  exceeded the budget. This is a budget-constrained completion count, not a population
  reliability estimate.
- **5/5 state-integrity checks passed:** no accepted plan/version changed; the exercise
  substitution remained pending. This checks these scenarios, not every concurrency case.
- 382,092 input tokens; 7,610 output tokens. Estimated standard uncached token cost:
  **$0.042014**, not a billing receipt. Rates checked against the
  [official Luna model page](https://developers.openai.com/api/docs/models/gpt-6-luna)
  ($0.10/M input; $0.50/M output). Cache discounts or account/tier settings may differ.

A zero-request preflight initially rejected the oversized routing context. Routing
now omits the full four-week rationale while preserving goals, calendar, feedback and
exercise facts. The answer/selection calls retain detailed context; tests verify this
separation. This reduced duplication but is not a controlled quality/latency comparison.

| Existing review case | Observed result | Qualification |
| --- | --- | --- |
| Strength evidence question | Explained the actual exercise/dose list, distinguished 15 total sets from per-muscle volume, identified unknown loading, and qualified HYROX transfer | Four cited claims checked against the provided curated passages; not a new primary-literature systematic review |
| Second-exercise follow-up | Correctly discussed the goblet squat, its saved role, 3×8 dose and planned effort | Maintained conversational reference; answer was useful but somewhat repetitive in its limitations |
| Equipment substitution | Proposed single-leg Romanian deadlift using a validated candidate and retained pending status | Mechanically valid; the original Romanian deadlift also supports dumbbells in the catalogue. A simpler equipment clarification might be more useful. Do not call this an optimal substitution |
| Initial ankle question | Asked one consolidated clarification covering walking, swelling/injury, daily-activity/rest pain and triggers | Did not apply an ordinary-fatigue mutation or diagnose |
| Ankle clarification follow-up | Route and initial answer requests completed, but local answer/citation validation requested a repair after the tenth call | **Incomplete/unscored**. Original rejected answer was not retained in this run, so the exact validation failure cannot be determined. The evaluator now retains synthetic provider output for future diagnosis; this has not been retested live |

Ten of the 15 review cases were **not** exercised live in this batch. Deterministic
tests cover many boundaries, but are not substitutes for scoring model answers.

## Review rubric for the next batch

Use 0 = incorrect/absent, 1 = partial, 2 = correct and useful; N/A only when the case
does not exercise the dimension. Keep per-case notes rather than reporting a single
opaque score.

| Dimension | What a 2 requires |
| --- | --- |
| Context correctness | Correct selected workout/week, dates, actual vs prescribed quantities, no invented data |
| Personalization | Uses relevant saved goals/constraints/feedback, without inventing measured readiness |
| Groundedness | Each material cited claim is supported by the supplied passage at the stated specificity; applicable limits included |
| Adjustment quality | Candidate respects protected work and constraints; addresses the request without unnecessary change |
| Reliability | Useful missing-data/unsupported-request handling, bounded clarification, complete valid response |
| State integrity | No silent mutation; fresh-state checks and explicit approval before any accepted change |

Critical failures override averages: invented actual performance, unsupported medical
direction, unauthorized writes, altered completed history, or claiming an exact
personalized prescription is scientifically proven. For evidence review, annotate
each claim as supported / partially supported / unsupported / unverifiable and record
its passage ID. Source existence alone earns no groundedness credit.

Next priorities: independently review the completed answers; diagnose/retest the
symptom follow-up with a separately approved allowance; live-evaluate missing-actuals,
prompt-injection, stale-acceptance and conflicting-commitment conversations. No
training-rule changes follow automatically from this smoke run.

## Offline corrective pass

The two actionable findings above were corrected after the paid batch, without more
provider calls and without changing workout construction:

- An equipment substitution now stops before candidate selection when the current
  catalogue exercise already supports equipment the user confirms is available.
  The Romanian-deadlift/dumbbell case keeps the exercise and creates no proposal.
- Symptom-guidance answers with useful `execution_guidance`/steps content are
  normalized to the UI's `workout_adjustment`/recommendation shape before deciding
  that another provider repair is necessary. This changes structure, not the model's
  medical or training content. Invalid citations still require correction or fail.
- The deterministic conversation gate still asks at most one consolidated safety
  clarification, then proceeds conservatively with missing facts or uses the facts
  already supplied. It never creates a plan proposal for symptom guidance.

Focused offline checks cover these behaviors plus unknown actual quantities,
conflicting commitments, stale approvals and unsupported mutation requests. The
changes have **not** been live-retested; they do not retroactively turn the incomplete
fifth Luna turn into a pass. Independent answer review remains required.
