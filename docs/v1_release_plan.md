# RunSage v1.0 delivery checklist

Scope update, 2026-11-03: the [interview specification](../.plans/workout-explanation-evidence-spec.md)
supersedes the assistant adjustment/symptom scope below. Current work preserves planning
and feedback, narrows the assistant to explanations and adds an evidence trail. See the
[implementation guide](planning_assistant.md). Earlier entries remain historical. React,
reports, data imports and adaptation are deferred.

Scope agreed 2026-10-14: a personal running/HYROX planner with contextual,
evidence-grounded assistance, manual feedback, and auditable approved adjustments.
Improve the existing Python/Streamlit/LangGraph application. Historical analytics,
predictive ML, automatic activity sync, a frontend rewrite, and new coaching policies
are outside this implementation pass.

Scope update approved 2026-10-19: v1 exposes Training, Plan and Profile. The
Insights/performance-report workspace is temporarily hidden, with old navigation
state redirected to Training. Report modules, scripts and data are retained for
development. Improving reports is not a v1 release gate; assistant evaluation and
the existing publication gates below remain the priority.

Verification for this navigation change: three existing synthetic UI checks passed
(workspace read/navigation, retired Assistant navigation, and guided preview/accept/
calendar navigation). An additional isolated Streamlit shell check passed four
retired-state/target cases and navigation through all three visible workspaces
without calling the report renderer. No paid calls or application-record changes.

## Phase 1: core workflow

Owner-requested review, 2026-10-20:
[v1 training rules and evidence](v1_training_rules_review.md) audits strength/HYROX
repetition, enforced defaults, older conflicting guidance, secondary goals and
fixed-commitment semantics. Recommendations are pending explicit approval.
Preserve the positively reviewed weekly layout; this is not authorization for
another workout or scheduling redesign.
Follow-up clarification: preserve the owner's compound-led strength templates
and Contreras-informed lower-body structure. The next proposed polish is
assistant explanations, clearer contextual question shortcuts, and interval
display formatting only. The owner approved and the implementation now scopes
the selector to the visible week, makes its selected workout authoritative for
ordinary follow-ups, and keeps explicit name/date/day references as overrides.
The selected date and workout remain visible beside the question controls. Raw
Saved planning reasons are hidden from the normal panel but retained in typed
assistant context. Contextual example questions replace the Show evidence and
Check plan shortcuts; cited answers still expose Sources. Multi-phase run formats
render as a list without changing the saved prescription. Specific combination
bans remain a separate approval item.

Focused verification passed the complete planning-assistant test module, the
assistant UI module, the interval-display unit case, and a Streamlit preview
flow that selects a non-first workout, submits a question, changes weeks and
accepts the plan. Tests used model doubles and synthetic SQLite only. No paid
call, personal record, workout-generation rule, migration or dependency changed.

Live selection verification, 2026-10-20: the owner authorized at most five Luna
provider calls. A durable Luna-only evaluator used four calls for two complete
turns and left the fifth unused. The visible target was the non-first Thursday
upper-body workout while conversation memory deliberately pointed at Monday's
lower-body workout. Both answers identified Thursday 29 October Upper Body
Strength, no repair or proposal was needed, and full synthetic training-state
integrity checks passed. Usage was 158,035 input and 1,502 output tokens. See the
[reviewed answers](../evaluations/assistant/results/2026-10-20_luna_selection_answers.md).

Preview equipment/substitution questions are also a v1 assistant UX item. The
current blanket proposal boundary produced an unhelpful wall-ball/no-medicine-ball
answer and incorrectly pointed to Edit schedule. Keep previews write-safe while
allowing grounded read-only options; separately review a preview-local validated
substitution path. No behavior change is authorized by this note.

Workout freeze decision, 2026-10-20: keep the current hard avoidance of a second
hinge, lunge or vertical-pull family and the one-primer limit for v1. The owner is
satisfied with current generated workouts, so no workout-selection code change is
warranted without a concrete blocked use case. Assistant/UI refinement proceeds
without reopening workout generation.

Repository inspection started from clean commit `7f2a49c`.

| Requirement | Existing implementation | Remaining work |
| --- | --- | --- |
| Profile, goals, four-week preview and acceptance | `training_profile`, `plan_workflow`, running/hybrid builders; atomic weekly versions | Preserve existing policies; verify integration edge cases |
| Calendar, commitments, editing and feedback | Calendar services, recurring ledger, versioned manual edits, optional actual metrics; completion linking across accepted weeks corrected in this pass | Continue representative end-to-end checks |
| Contextual explanations and evidence | Typed context, explicit rationale links, local passage retrieval, bounded LangGraph; current commitments/targets and plan-local goals added in this pass | Evaluate whether generated answers actually use this context correctly |
| Approved adjustments | Python candidate pool, pending proposals, fingerprint checks, versioned acceptance; past/linked/recorded-work and commitment checks strengthened in this pass | Live review of alternative selection and explanations |
| Reliable conversation | Structured output, bounded retries, clarification memory, persisted runs; stale-history replay and tied-timestamp lookup corrected | Representative live multi-turn quality review is still required |

Priorities for this pass:

1. Complete assistant context and stale-proposal detection, reusing the existing
   athlete-state and weekly calendar projections.
2. Close adjustment protection and scheduling gaps without changing workout recipes.
3. Correct completion linking across accepted weeks.
4. Run focused synthetic regressions and relevant database checks; record actual
   results and distinguish these from live-model quality evaluation.

Acceptance: no model call silently changes a plan; past/linked/recorded work cannot
enter the assistant candidate pool; changed calendar/targets/date invalidate pending
approval; conflicting swaps are excluded; completion remains a single factual record
attached to its accepted prescription, with missing actual quantities left unknown.

The first implementation pass also makes unsupported whole-session equipment or
preference requests explain the supported exercise-substitution path, rather than
failing inside the candidate builder. Legacy multiweek plans use the conversation's
selected week when accepting a proposal. No exercise recipe, running progression,
pace formula, schema migration, private training record or paid model call changed.

This is an incremental Phase 1 delivery, not a release-readiness declaration. The
remaining priorities are a representative synthetic end-to-end demonstration and
review of real assistant answers using the existing evaluation cases. Broader
running-dose adjustments are not in the current assistant's supported mutation set;
it supports exercise substitutions, bounded gym reductions and weekly swaps.

### Verification: 2026-10-14

- **189 passed** in the broader synthetic regression run: planner preview/acceptance,
  assistant orchestration/model boundary/UI/evaluation/safety, calendar completion,
  calendar planning, outcomes, athlete state and scheduling.
- **46 passed** against a disposable local PostgreSQL database for assistant and
  completion services; the temporary database was removed. No application records
  were changed.
- **11 passed** in the final focused guard/conversation run, including the two
  additional unsupported-adjustment cases. This overlaps the broader run; it is
  not an additional 11 unique scenarios.
- `git diff --check` passed. No paid calls, fresh browser session, full-repository
  test run, commit, push or release tag was performed in this pass.

The initial regression run exposed a tied-timestamp conversation bug and a missing
date-window argument in a new fixture. Both were corrected before the successful
final checks. The tests exercise model doubles and deterministic boundaries; they
do not establish live answer quality, clinical safety or optimal training.

Reproduce the core regression selection from the repository root:

```bash
.venv/bin/pytest -o addopts='' -q \
  tests/test_planning_assistant.py tests/test_calendar_completion.py \
  tests/test_assistant_model.py tests/test_assistant_ui.py \
  tests/test_assistant_evaluation.py tests/test_assistant_safety.py \
  tests/test_plan_workflow.py tests/test_plan_workflow_ui.py \
  tests/test_planning_lifecycle.py tests/test_athlete_state.py \
  tests/test_scheduling_workflow.py tests/test_training_feedback.py \
  tests/test_calendar_planning.py --tb=short
```

This now collects the two additional routing cases as well. The existing
`scripts/check_calendar_planning_database.py` includes the changed service tests in
its broader disposable-PostgreSQL check. Never point synthetic tests at the
application database.

## Phase 2: evaluation

### Catalogue and workout audit: 2026-10-20

The [full catalogue audit](exercise_catalogue_v1_audit.md) inspected all 34
supported exercises and two synthetic four-week hybrid outlooks. All muscle tags
currently come from pattern defaults. The audit also reproduced a second jump
without a dose rule and jump ordering inconsistent with existing primer guidance,
plus lunge/pulling overlap that needs a bounded composition review. Focused
workout checks passed, demonstrating that these quality gaps are not covered by
the present structural guarantees. The audit itself changed no runtime policies.
The owner subsequently approved the [bounded implementation](exercise_catalogue.md):
explicit metadata for all 34 exercises, complete doses, primer ordering and narrow
duplicate-family selection rules. The synthetic review packet covers normal,
crowded and fatigue cases. Owner practicality review and a final authorized live
assistant retest remain open before freezing v1.

### Owner communication review: 2026-10-20

The owner reviewed the October 19 transcript and requested concise, friendly answers.
Implemented fixed-copy/display improvements and tested five authorized structure,
fatigue and muscle-emphasis questions with Luna (8 provider calls, all five state
checks passed). Live v3.7 outputs still showed stock caveats and unhelpful preference
boundaries. Final v3.8 prompt and read-only explanation routing corrections are
offline-verified only. See [the communication review](assistant_evaluation_results.md#communication-review--2026-10-20).
Muscle-specific dose adjustment is not newly supported. Owner review of the new
answers and final usability checks remain open; this is not a release-readiness pass.

### Follow-up: 2026-10-19

- [x] Use the newly authorized Luna-only allowance: **20/20 requests consumed**,
  including one validation repair and a two-call corrective retest. No calls remain.
- [x] Evaluate ten synthetic conversation cases: initial prompt v3.5 completed
  9/10, with all ten full training-state checks passing. Retain the failed case.
- [x] Correct the missing-actuals label/headline validation failure. Both original
  provider answers pass offline replay; prompt v3.6 completes a fresh-context
  live retest in two calls with training state unchanged.
- [x] Review supplied passage support and saved facts, with explicit per-case
  findings and readable transcripts in [the results](assistant_evaluation_results.md#luna-release-follow-up--2026-10-19).
- [ ] Owner/independent review of usefulness and claim support. This coding-agent
  review is not independent validation.
- [ ] Broader live coverage: seven of the original fifteen cases still lack a
  dedicated live exercise. The batch covers eight original cases plus two direct-move
  extensions. Existing synthetic checks do not replace those live results.

The prior October 14 results below remain historical observations. No complete
rerun of the ten-case batch on v3.6, fresh PostgreSQL check or hosted CI run is
claimed. No workout construction or progression policy changed in this follow-up.

### Implementation pass: 2026-10-14

- [x] Preserve the existing 15 review cases and 30 retrieval queries; add six
  exact-passage support/limitation annotations and reproducible comparative metrics.
- [x] Run a synthetic live multi-turn batch with a durable request ledger and
  disabled SDK retries. **10/10 requests from the original allowance used.**
- [x] Save synthetic inputs/outputs, prompt/policy/corpus versions, usage and honest
  qualitative findings in [the evaluation report](assistant_evaluation_results.md).
- [ ] Independently review the answers and passage annotations. Four of five turns
  completed; the symptom follow-up required a repair after the cap and is incomplete.
- [ ] Live-retest the corrected equipment and symptom flows and cover the remaining
  ten behavior cases under a separately approved paid allowance.

Offline follow-up implemented: compatible equipment now returns an explicit no-change
answer without a proposal; symptom answer sections are normalized before using a
provider repair. The conversation gate, state-integrity checks and existing edge-case
tests cover repeated clarification, unknown actuals, commitment conflicts, stale
approval and unsupported requests. Live retesting and independent review remain open.

The initial batch reduced routing-only context duplication in prompt v3.1; the
offline follow-up is prompt v3.2. Full rationale remains available to answers and
candidate selection. No exercise recipe, pace or progression policy changed. Hybrid
retrieval found an annotated supporting/limiting
passage for 6/6 development queries; this is not independent entailment validation.

Initial verification: **303 core tests passed** from a copied source tree without
`.env`, private profile/week files, notebooks, data or generated artifacts, using the
existing Python 3.12 environment. A final provider-output retention test also passed;
the earlier focused evaluation/model/demo run passed 14 tests. Counts overlap.

Final reproducibility pass: `requirements-dev.txt` installed into a new Python 3.12
virtual environment and `pip check` found no broken requirements. From a fresh
publication-style copy with the private paths above removed, **306 core tests passed**
in 663.52 seconds; the offline 30-query/15-review-case evaluation reproduced; and
Chromium passed Training, Plan, scripted assistant and Profile. A final fresh focused
run covering the post-suite equipment, symptom and evaluation-contract changes passed
**4 tests** (31 deselected). Hosted CI and a new PostgreSQL run were not performed.

Reuse the 15 assistant review cases and existing planner/retrieval tooling. Add
representative multi-turn cases for context, missing facts, conflicting constraints,
and approval/state preservation. Review claim support, not just retrieval keywords.
Publish deterministic results separately from human-scored model answers, including
failures and limitations. Estimate the number and cost of live calls and obtain
approval before paid evaluation. Passing synthetic tests is not a coaching-quality
or physiological-effectiveness claim.

## Phase 3: release preparation

Prepared in this pass:

- [x] Isolated synthetic SQLite demo with four accepted weeks and explicitly scripted
  assistant; requires neither Garmin data nor an API key.
- [x] Current README, Mermaid architecture, configuration example and pinned direct
  core/dev dependency lists; historical pipeline documentation retained separately.
- [x] Core-test and offline-retrieval GitHub Actions workflow; synthetic screenshots.
- [x] Non-destructive tracked-file/history-path privacy review.

Remaining release gates, in order:

1. **Assistant quality:** complete the independent rubric review and resolve/retest
   incomplete or misleading behavior; report scope and failures without coaching claims.
2. **Reproducibility:** the fresh Python 3.12 installation, demo, core suite and
   retrieval reproduction pass locally. Hosted CI must still pass after publication.
3. **Privacy/license:** review the five personal-context files and two notebooks in
   [the publication review](public_release_review.md), choose a publication approach
   and license. Do not delete private files or rewrite history without approval.
4. **Usability:** owner completes profile → preview → accept → complete/feedback →
   contextual question → approve/reject adjustment, with no lost or silently changed work.
5. **Release:** review final README/media/results, then explicitly authorize the
   commit, v1.0 tag and publication. None has been performed.

- Provide a synthetic demo requiring no private data, plus a documented startup path.
- Update README, architecture diagram, configuration/dependencies and CI for core tests.
- Review tracked personal content and history; no destructive cleanup or history rewrite.
- Publish evaluation results, known limitations, and screenshots or a short workflow demo.
- Complete an explicit release checklist before creating an approved v1.0 tag.

## Later

Target a report follow-up in 1–2 weeks, subject to data readiness and review:
reproducible trends and selected exploratory correlations, explicit coverage and
uncertainty, and structured AI explanations grounded in computed results. Restore
Insights after validating the calculations and explanations. Prompt-driven report
generation can follow the initial structured report.

Manual Garmin import and useful descriptive analytics follow core stability. Keep
experimental predictions separate until training/inference consistency, temporal
validation and baseline comparisons support them. Automatic sync, React/FastAPI,
broader adaptation and additional plan lengths are not v1.0 prerequisites.
