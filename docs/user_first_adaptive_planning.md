# User-first adaptive planning — historical focused delivery plan

Superseded for future work on 2026-10-04 by the approved
[rolling training outlook plan](training_outlook_plan.md). Start with that document's
**Next implementation: shared planning foundation** section. The older delivery
sequence below is retained as design history, not the current implementation order.
The new scope separates capability, prescribed intensity and exposure; adds detailed
running trajectories first; and defers detailed strength/HYROX progression.

Implementation status correction: profile integration and recurring calendar behavior
are committed in `b948508`. The original restriction below that recurring templates
remain inert was superseded by [recurring calendar integration](recurring_calendar.md).
No new outlook or progression runtime behavior is implemented by this documentation update.

Date: 2026-10-02. Delivery 1 is implemented for review; deliveries 2 and 3 remain
proposals. See [profile integration](training_profile.md) for behavior and validation.
No account access, personal-data edits, schema migration or paid calls were needed.

## Objective and scope

Deliver a compact, evaluated planning system for a personal Data Science / ML / AI
portfolio. It must work from saved self-reported inputs, preserve user control,
and expose the facts and rules behind its decisions. Imported history is optional
support and automatic Garmin sync is a later workstream.

This was the 2026-10-02 delivery plan. It superseded the history-first sequencing in
`training_context_multiweek_plan.md` and `activity_history_sync_plan.md`; those
documents retain the broader design and deferred work.

## Architecture decision: reuse the stored profile as the baseline

`TrainingProfile` already provides a typed, revision-checked PostgreSQL record.
Extend that record rather than adding a separate baseline database, caching
service, job queue or LLM-generated profile summary.

On save, validate and persist user answers. On generation, load that small record
alongside existing goals, targets, calendar inputs and recent app feedback.
Produce a compact deterministic projection and freeze it in the proposal snapshot.
There are no Garmin requests, raw activity scans, report generation, history
aggregation or extra LLM calls in this path.

The stored answers are self-reported, not imported measurements. A deterministic
projection is a view of those answers, not a second editable source of truth.
Age-dependent findings are evaluated at generation time so a saved estimate does
not stay permanently fresh because its derived view was cached.

The existing speed benchmark measured context preparation at 0.14 seconds and
median model API time at 30.86 seconds for one particular workload. This supports
measuring the actual bottleneck, not promising identical timings for this change.
Instrument input loading, projection, model time and validation separately; also
record prompt/output tokens. Do not add cache invalidation machinery without a
measured need. See `planner_generation.md` for benchmark limitations.

## Inputs and their meaning

Reuse existing goals, exact weekly counts, calendar, recovery, gym/equipment,
experience, preferences/exclusions, limitations and duration preferences.

Extend the running baseline narrowly:

| Field | Meaning |
| --- | --- |
| Average km/week and 28-day period | Existing self-reported exposure baseline; not a future mileage target or capacity score. |
| Usual recent runs/week | Optional recent frequency for that period; distinct from desired weekly run days. |
| Longest recent run and date | Optional reported completed distance; supports initial long-run selection without inventing it from average mileage. |
| One current performance benchmark | Optional 5K, 10K, half-marathon or marathon distance plus finish time; actual result/date or estimate/as-of date. |

One benchmark is sufficient for the input contract. Do not ask for results at all
four distances or create a race-history editor. A current performance estimate is
not a goal time. Future goal times remain in the existing goal contract.

Blank means unknown, and zero mileage means reported no running. Date ranges,
positive finite quantities, non-future observation dates and time units must be
validated. An old personal best is not silently presented as current ability.
Keep existing profile JSON readable with missing new fields treated as unknown.
Use explicit schema-version compatibility; do not rewrite old plan snapshots.

Ask in the app only for missing or materially outdated answers that affect the
chosen decision. Reuse answers between weeks. Unknown pace permits effort-based
prescriptions. Avoid universal default numerical paces or inferred lifting weights.

## Delivery 1 — saved inputs actually control weekly proposals

Modules: `training_profile.py`, `ui/training_profile.py`, `training_context.py`,
`planning_inputs.py`, `planning.py`, `workout_library.py` and lifecycle checks.

- Extend the profile contract/editor with the bounded running baseline above.
- Feed a compact profile projection into generation and both revision paths.
  The preview shows the same values actually supplied to planning.
- Version the snapshot contract; include profile values/revision and derivation
  version. Relevant changes stale pending proposals before save/acceptance.
  Retain accepted versions and handle older drafts with explicit regeneration.
- Separate personal inputs from general workout catalogs and reviewed policies.
  Remove competing personal Markdown/YAML values from both prompt loading and
  the exercise-selection guide, not merely from `CONTEXT_PATHS`.
- Review legacy personal values once against the saved setup before retiring them
  as active inputs. Preserve the files as an archive; do not silently parse prose
  into restrictions or discard still-relevant limitations during the transition.
  The current structured schema is not a complete replacement: outdoor/treadmill
  preferences, preferred spacing between runs, conditional acceptance of disliked
  exercises and preferred session composition are examples of unmapped nuances.
  Audit each meaningful statement with a destination: existing field, a small
  justified new field, an explicit saved additional-preference note, general
  policy, or user-reviewed obsolete/conflicting guidance. A supported field does
  not prove its value has actually been saved. Do not switch off a legacy source
  while relevant information remains unmapped; resolve precedence explicitly
  during transition. Do not promote legacy rest/counting guidance into policy
  where it conflicts with the current calendar contract.
- Remove the entire generated performance report from the planning prompt.
  Reports continue to exist for the user; their historical narrative is not a
  current baseline. Optional imported support is introduced later through a
  dated structured summary, never an unrestricted report injection.
  This changes only the planner's context dependency. Preserve report generation,
  files, charts, display and download in the Insights/Performance Report tab.
- Match exercise/equipment choices to existing catalog identities where possible.
  Known exclusions and explicitly unavailable equipment get deterministic checks;
  unresolved free text requires clarification if needed, not a claim that simple
  string matching guarantees semantic compliance. Gym presets are not a verified
  inventory. Preferences remain distinct from hard exclusions.
- Recurring templates remain inert; ordinary availability remains a preference.
  Do not silently create calendar commitments or change exact weekly targets.

Done when profile changes demonstrably affect generated proposals, exclusions
are checked where explicitly mapped, stale drafts are rejected, old records remain
readable, and the workflow works with no history files or model artifacts.

## Delivery 2 — bounded volume and pace decisions

Add one small pure policy module, provisionally `running_policy.py`, plus typed
decision/dose fields integrated with existing output assembly and validation.
Reuse the existing reviewed policy audits; numerical prescriptions still need a
short explicit review before activation, not a new broad literature project.

Separate three responsibilities:

1. User declarations describe recent volume, experience and current performance.
2. Versioned deterministic rules produce eligible run roles and dose/pace bounds.
3. The existing single LLM call proposes the schedule/content within those bounds
   and explains the decision using the supplied facts and policy identifiers.

Start with easy, long and one controlled quality family. Do not implement every
race-distance training system, taper policy or performance-prediction model.
For HYROX/strength/dance retain the existing weekly planning and constraints;
dedicated longitudinal load/weight progression for these domains is deferred.

Benchmark pace is calculated from duration/distance. Converting a benchmark into
training ranges is a separate, documented heuristic with a supported domain and
policy version; it must not be invented by the LLM or presented as measured
physiology. Capture all four benchmark distances if useful, but use effort-based
guidance when a supported conversion is unavailable, the benchmark is outdated,
or the user has no estimate. Never use a future goal time as current capability.

The bounded policy review must settle initial volume/long-run envelopes, pace
conversion scope, benchmark freshness and missing-input behavior. These are
review items inside this delivery, not implicitly approved numerical rules.
Mileage informs initial dose but does not by itself prove tolerance. Do not apply
an automatic weekly percentage increase or infer pace from weekly mileage.

Done when arithmetic, supported pace conversion, missing-data fallbacks and
out-of-envelope rejection are testable independently of any model call.

## Delivery 3 — a small adaptive loop and portfolio evaluation

- Store a versioned provisional four-week outlook using the existing multiweek
  design, with only the selected week's detailed workouts accepted at a time.
- Start longitudinal adaptation with the selected running families. Produce
  explicit repeat/progress/reduce/replace decisions; preserve the other domains
  and adjacent-week commitments as context and scheduling constraints.
- Reuse feedback storage; add only optional actual run quantities or explicit
  confirmation of prescribed work needed by a progression decision. A status-only
  completion remains valid but does not supply invented distance, intervals or pace.
- Actual outcomes and newly confirmed benchmarks support future decisions.
  Subjective feeling alone does not establish a faster race capability. Factual
  uncertainty can result in repeating a dose or asking a focused question.
- Record relevant inputs, policy version and reasons with the proposal. Preserve
  missed work and prior prescriptions; do not create repayment mileage or silently
  modify other accepted weeks. Existing reset/move/revise protections remain.

Extend the existing evaluation harness rather than building another framework:

- Compare the current independent-week planner, a simple repeat-week baseline and
  the new adaptive policy on identical frozen scenarios.
- Include no history, no pace benchmark, conflicting legacy inputs, excluded
  equipment, sparse completion details, skipped/changed work and goal changes.
- Measure hard-constraint violations, unsupported dose/pace changes, traceability,
  human workout-quality ratings, valid-response rate, latency and token usage.
- Keep policy mechanics, live LLM quality and athletic outcomes as separate claims.
  Mocked tests and synthetic multiweek sequences do not establish improved fitness.
- Use focused/full regressions and disposable PostgreSQL for schema/lifecycle work.
  A small frozen-input paid generation comparison is a separately scoped batch.

The portfolio deliverable is an end-to-end demonstration plus an evaluation report
showing improvements, remaining failures and architectural tradeoffs. Rule-based
adaptation is identified as such; it is not marketed as a trained ML model.

## Later: historical support and reports

Continue historical reports from the current export, labelled with observed dates.
When the new export arrives, process it separately from generation. Later compute
dated summaries/benchmark candidates at import time and store them for review.

Self-reported answers remain the planning baseline. Imported evidence may suggest
an update; explicit user confirmation changes the baseline. Preserve conflicting
measurements rather than editing historical facts to match the user's estimate.
No import automatically replaces answers, accepts a proposal or marks work done.

Automatic Garmin sync, full activity reconciliation, wellness feeds, broader
strength/HYROX progression, RAG, new predictive ML, a new frontend and deployment
expansion remain subsequent work. After reviewing Delivery 1, the next implementation
is the bounded policy work in Delivery 2; its numerical rules still need review.
