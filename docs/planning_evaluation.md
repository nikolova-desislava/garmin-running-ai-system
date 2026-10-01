# Workout-quality evaluation baseline

This is an offline evaluator beside the planner. It does not generate workouts,
alter planning behavior, load `.env`, connect to PostgreSQL, accept plans, or call
an LLM. No new dependencies or migrations are required.

## Run it

From the repository root:

```bash
# Validate/export the synthetic cases. Model output evaluation remains pending.
.venv/bin/python scripts/evaluate_planning.py

# Assess existing exports without modifying them.
.venv/bin/python scripts/evaluate_planning.py --plans-dir artifacts/plans

# Assess an explicit selection with known provenance and optional snapshots.
.venv/bin/python scripts/evaluate_planning.py --manifest /path/to/samples.json

# Evaluator regressions: synthetic, offline, no user data required.
.venv/bin/python -m pytest tests/test_planning_evaluation.py
```

Each invocation writes to a new ignored `artifacts/evaluations/planning_*`
directory. `--output-dir` may specify a different **new** directory; existing
directories are refused so previous baselines/reviews cannot be overwritten.
Reports can contain personal information and should remain untracked.

Outputs:

- `report.md`: scenario coverage, structure/constraint results, findings and limitations.
- `results.json`: machine-readable observations, input/output hashes, supplied
  provenance/usage, original snapshots when supplied, evaluator source hashes and Git revision.
- `scenarios.json`: fully expanded, frozen synthetic inputs and their hashes.
- `review_packet.md`: saved prescriptions with original inputs where available.
- `human_review.csv`: blank review rows; this is a worksheet, not automated scoring.

All supplied outputs are retained, including malformed outputs and explicitly
recorded generation failures. Identical files are identified; historical plan
versions are not independent trials. File names are never evidence that a plan
was accepted or produced by a particular model.

## What is measured

| Layer | Method | Meaning |
| --- | --- | --- |
| Scenario preflight | Native `validate_week` on frozen inputs | Input feasibility, not model quality |
| Output structure | Existing plan-content validator | Current stored-plan compatibility, not full prescription quality |
| Snapshot constraints | Native preflight and `validate_proposal`, on copies | Target/fixed/history checks only when a compatible original snapshot exists |
| Catalog coverage | Exact normalized exercise ID/name matching | Unmatched names remain unresolved, never fuzzy goal-support claims |
| Pattern coverage | Selected required pattern groups from the current composition rules | Review finding only when every exercise can be matched |
| Set volume | Explicit numeric/integer-string/range set counts against catalog caps | Review heuristic; does not distinguish warm-up sets from hard working sets |
| Run execution | Missing `run_format` | Execution detail absent; free text otherwise requires review |
| Spacing | Existing advisory checks using declared intensity/load | Model labels, not measured physiological fatigue |
| Repetition/two-a-days | Descriptive counts | Not penalties; appropriate repetition and necessary doubles can be good |
| Goals/explanations/practicality | Human rubric | Not inferred from template names or fluent prose |

Ranges such as `3–4` are retained as bounds; phrases such as `two rounds if fresh`
are unknown. Partial set counts are labeled partial. A set-cap finding is not a
claim that the workout is unsafe or that a medical threshold has been crossed.
The pattern rules in `planning_evaluation.py` are explicit translations of a
small subset of `exercise_composition_rules.yaml`; their changes need review.

Missing/obsolete snapshots yield **unavailable**, not pass. There is no live
stale-input check, acceptance simulation, targeted-revision scope check, or
cross-week load calculation in this evaluator. Current runtime tests cover the
existing lifecycle. No total quality score allows soft findings to compensate
for constraint failures.

## Scenario set and intended comparisons

`evaluations/planning/scenarios.yaml` contains 14 synthetic cases, all anchored
to the same Monday and explicit `as_of` dates:

- Running versus HYROX priority: identical inputs except ordered goals.
- Normal versus poor recovery: identical inputs except subjective feedback.
- Fixed dance; eight sessions with rest; restricted capacity; impossible capacity.
- Completed history plus a future manual prescription.
- Missed Tuesday; approaching deadline; mobility priority; Auto with missing
  history; strength-only week with a zero running target.

Nine are development cases and five are held out from prompt tuning. The held-out
label is an evaluation procedure, not a claim that these public fixtures are secret.
Do not repeatedly tune against the held-out cases. When changing the suite, version
it and preserve earlier input hashes. Paired comparisons require the same complete
context/model configuration and differ only in the designated input. The two
priority scenarios must not inherit contradictory priorities from private context.

Expected behavior is a rubric, not one golden schedule. The deadline case does
not invent a fixed race request. The missed-workout case tests historical honesty
and existing remaining-demand behavior; it does not claim an implemented
replacement-decision service. A future sequence benchmark should cover deloads,
goal changes over time, activity matching, and explicit missed-session lineage.

## Human review: start with three plans

Choose a normal week, a crowded/fixed-commitment week, and a revision. If original
inputs are absent, review execution and internal coherence only; mark goal
alignment and personalized factual grounding `NA`. User experience after doing a
workout is separate evidence from reading its prescription.

For each assessable dimension use **1 = major shortcomings**, **3 = usable with
specific changes**, **5 = convincing and practical**, with 2/4 for intermediate
judgments. Record a concrete session/block reference and a short reason. Leave
unreviewed cells blank; use `NA` with a reason for insufficient information.

| Dimension | 1 | 3 | 5 |
| --- | --- | --- | --- |
| Goal alignment | Ignores priorities or claims support absent from content | Supports main goal but compromises unclear | Content supports priorities and explains what is deferred |
| Prescription quality | Missing execution details or internally contradictory dose | Executable, with some volume/pattern/detail changes needed | Clear, coherent exercises/run format, quantities and effort guidance |
| Recovery trade-offs | Ignores supplied commitments or recovery facts | Broadly plausible, with an unexplained cluster | Explains sensible trade-offs and alternatives from known context |
| Diversity and continuity | Pointless repetition or random changes | Some useful stability/variation | Stable anchors and purposeful variation; no novelty for its own sake |
| Explanation grounding | Invented facts or unsupported support claims | Mixes facts and plausible interpretation | Distinguishes facts, general guidance, and assumptions with checkable basis |
| Practical usefulness | Cannot realistically execute it | Usable after edits | Fits supplied constraints and offers coherent fallback choices |

Do not equate five points with clinical safety or proven adaptation. Equipment,
time, experience and known working weights must be supplied before judging
personal suitability. Do not reward fabricated precision.

The CSV is intentionally a simple reviewer worksheet. It is not ingested back
into the automated report, and the evaluator does not invent reviewer scores.
When comparing versions, conceal model/variant labels from reviewers and use the
same anchors, input context and sample selection. An LLM judge is not required.

## Supplying saved outputs

A manifest contains `version: 1` and `samples`. Paths are relative to the manifest.
Use `origin: synthetic` for hand-authored fixtures; they never count as model
trials. `origin: saved_export` means the original producer/status is unknown.

```json
{
  "version": 1,
  "samples": [
    {
      "id": "running_priority_baseline_1",
      "origin": "model_output",
      "scenario_id": "running_priority",
      "snapshot_sha256": "COPY_FROM_EXPORTED_SCENARIOS_JSON",
      "plan_path": "response.json",
      "format": "editable",
      "model": "actual-model-identifier",
      "latency_seconds": 30.2,
      "input_tokens": 1000,
      "output_tokens": 2000
    }
  ]
}
```

`editable` means the strict `PlanOutput` response; `assembled` means exported plan
JSON. For a historical plan with known original inputs, use `snapshot_path`
instead of `scenario_id`/`snapshot_sha256`. Never attach a synthetic snapshot to an
unrelated saved plan. Snapshot hashes verify case association, not that someone
actually used those inputs in a model call: retain the generation request too.

Record every attempted generation. For failures replace `plan_path` with
`generation_error`, for example `"Timed out before a response was obtained"`.
Do not omit failures or selectively retain attractive outputs. Usage/model fields
are supplied provenance, not values the evaluator can independently authenticate.

This runner deliberately has **no generation flag**. A later explicitly approved
paid batch should capture the complete synthetic request/context, response,
snapshot, model/settings, timestamps, usage and latency without saving application
drafts. Start with development cases and at least three repeats per compared
configuration. Evaluate held-out cases after choosing the change; disclose small
sample size and variation. The impossible case should be rejected before any call.

The first comparison should hold the model and full context constant while
changing only composition behavior. Keep correctness, heuristic findings, human
ratings and operational costs separate. Improvement means better measured
prescriptions without lost hard-constraint compliance, not proven fitness gains.
