# Rolling training outlook — approved plan

Updated: 2026-10-04. Architecture and delivery order approved in user discussion.
The shared planning foundation in Stage 1 is now implemented as a read-only
projection and preview. Running trajectories, outlook persistence/generation and
rolling replanning are not implemented yet.

This is the current planning reference for `garmin-running`. It supersedes the
delivery order and conflicting scope/names in [the earlier focused plan](user_first_adaptive_planning.md),
[the original multiweek specification](training_context_multiweek_plan.md), and
[the deferred history/sync proposal](activity_history_sync_plan.md). Existing
policy/composition audits remain supporting research; their numerical examples
are not automatically approved runtime rules.

## Objective and existing foundation

Build a portfolio-quality, evaluated adaptive planner for general improvement
across running, strength and HYROX. Prioritize backend, AI, data and evaluation
quality, delivering a small working vertical slice first. Use the repository
name `garmin-running`; RunSage is only a possible future name.

Maintain an approximately rolling four-week outlook: Week 1 has concrete workouts,
Weeks 2–4 are provisional. After Week 1 is completed/reviewed, propose W2–W5. Four
weeks is a planning horizon, not a physiological block or a mandatory build/deload
cycle. Use `TrainingOutlookRevision` rather than `TrainingBlock`. True training
phases/blocks and race-specific programmes may come later.

Already implemented at `b948508`: saved-profile integration and snapshot v3;
structured goals; exact/Auto weekly category-day counts; dated requests and recurring
commitments; strict editable model output and Python assembly; weekly validation;
draft/accept/discard, manual edit/reset, outcomes and session lineage. Export-based
analytics and Insights reports remain separate from planning prompts. Garmin history
is not connected to planning, and the exploratory running model does not authorize
dose, pace or readiness decisions. Reuse these components; see
[profile integration](training_profile.md) and [recurring calendar](recurring_calendar.md).

## Explicit planning layers

```text
Profile + goals + completed training + recovery + commitments
                           ↓
                 AthleteStateSnapshot
                           ↓
                  MultiweekStrategy
                           ↓
              RunningProgressionTrajectory
                           ↓
                WeeklyPlanningEnvelope
                           ↓
                     SessionIntent
                           ↓
                 Existing weekly planner
                           ↓
                    Concrete workouts
                           ↓
              Existing + combined validation
                           ↓
                  Draft → user acceptance
                           ↓
                   Completion / feedback
                           ↓
            Updated state + rolling outlook revision
```

The strategy also sets strength/HYROX emphasis. Those domains influence running
decisions without requiring separate detailed progression trajectories now.

## Authority and sources

- Saved self-reported mileage, frequency, longest run and dated benchmark provide
  the initial baseline, distinct from future goals. Recent actual outcomes inform
  adaptation; optional Garmin history provides dated supporting evidence. Preserve
  conflicting declarations/measurements and clarify material conflicts rather than
  silently replacing saved answers.
- Keep planned, accepted and performed work separate. Acceptance is not completion.
  Status-only completion supplies activity/date facts, not actual kilometres, pace,
  repetitions, working sets or effort. Skipped/moved attempts are not performed work.
- Unknown is not zero. No records do not prove no training; a recent record does
  not prove complete coverage. Record source identity, dates/period, cutoff, relevant
  revisions, missingness and derivation version. Do not invent confidence percentages.
- Explicit `WeeklyTargets` remain exact user-owned category-day constraints. Auto
  permits recommendations, stored separately in `WeeklyPlanningEnvelope`. Never
  overwrite saved counts with generated recommendations.
- Fixed calendar details, manually protected sessions and completed history retain
  authority. Conflicts require reconsidering the proposal, not rewriting facts.
- Usual weekdays/session length remain preferences. Hard unavailability requires
  authoritative input; do not silently promote a preference to a prohibition.
- Keep Garmin import/sync, raw export scans and report generation outside generation.
  No separate editable baseline database, LLM summary cache or queue is required.

## Proposed contracts

These are proposed contracts, not claims that these classes/tables already exist.
Implement only what the current slice needs, with explicit schema versions.

| Contract | Contents and purpose |
| --- | --- |
| `AthleteStateSnapshot` | Cutoff, profile/goal references, declared baseline, observed performance, actual exposures, recovery, separate future commitments, coverage and missing/conflicting information. A read-only deterministic projection, frozen when used. |
| `SessionExposure` | Stable origin/lineage reference, date, planned-versus-actual status, explicitly known dose and source. Prescribed qualitative demand is not measured fatigue. |
| `MultiweekStrategy` | Goal priorities, running emphasis, strength/HYROX emphasis, trade-offs, continuity decisions and assumptions. |
| `RunningProgressionTrajectory` | Dated intentions with independent progression dimensions, target/range/unit, prior exposure/intent references, conditions and reasons. |
| `WeeklyPlanningEnvelope` | Week dates, authoritative count constraints, separate Auto recommendations, running dose ranges, strength/HYROX intentions, commitments and coordination requirements. |
| `SessionIntent` | Reuse the existing purpose/domains/qualities/composition contract. Add identity, dose and trajectory references as consumers require them. |
| `TrainingOutlookRevision` | Outlook identity, revision/parent reference, horizon dates, cutoff, frozen state, strategy, trajectory, envelopes, policy/library references and change reasons. Persist immutable content when generation is connected. |

Reuse `PlanningHorizon`'s date concept without making its single `phase` govern all
weeks/dimensions. `BlockIntent` already means a within-session component; do not
repurpose it. Keep `GoalContribution` categorical, without unsupported adaptation
weights. Prefer typed nested content over a table per trajectory dimension.

Later, weekly `PlanVersion` records reference the exact outlook revision used; new
outlooks cannot change those historical references. The state projection needs no
mutable source-of-truth table. Durable outlook persistence belongs to integration,
not the initial foundation. Current records cannot reconstruct what was known before
an old correction; frozen snapshots preserve that distinction for future decisions.

## Running: capability, intensity and exposure

Separate three concepts:

1. **Capability/performance state:** dated actual/estimated benchmarks and observations
   supporting plausible training pace/effort ranges.
2. **Planned intensity:** intended effort or supported pace/range for a segment.
3. **Exposure at that intensity:** distance, duration, repetitions and recovery.

Represent total weekly volume, long-run exposure, quality/hard-running exposure,
frequency, intensity distribution, workout structure and pace/effort prescriptions.
These dimensions may change independently, subject to combined consistency.

Progression can increase work at a given pace, introduce controlled faster segments,
change interval/tempo structures, lengthen repetitions, reduce recoveries where
appropriate, move within an appropriate range, or occasionally change target pace
when justified. Do not assume capability improves every calendar week.

Illustrative only, not an approved numerical prescription:

```text
W1: 9 km comfortable
W2: 10 km comfortable
W3: 10 km, final 3 km at a faster controlled pace
W4: reduced/recovery long run
```

The faster finish contributes to quality/intensity exposure. Long-run and quality
kilometres are subsets of total running volume, not extra quantities to add again.
Do not mandate a universal intensity percentage or automatic fourth-week deload.

Changes record their dimension, action, comparison basis, target/range/unit,
conditions, policy/evidence references, reason and unknowns. Actions include introduce,
repeat, maintain, progress, reduce, replace, drop and needs clarification. Future
steps can reference earlier intentions but must be reconsidered against actual
exposure before becoming the immediate week's prescription.

New run doses need ordered typed segments (warm-up, easy, work, recovery, cool-down),
repetitions, distance/duration and intensity guidance. Python calculates totals and
checks consistency; `run_format` remains readable. Legacy free text stays unresolved
where no structured dose exists; do not invent retrospective quantities.

Benchmark pace arithmetic is deterministic. Deriving training ranges is a separate
reviewed/versioned policy, not an LLM guess. Actual improvement may update the
capability basis; a future goal time or a subjective feeling alone cannot. Unknown
or stale benchmarks permit effort guidance. Exact bounds, supported conversions and
freshness criteria require focused review before activation.

## Strength, HYROX and dance

Strength focuses on weekly frequency, session intention, exercise selection,
compatible combinations, movement/body-region emphasis, user-goal/HYROX support and
interaction with running. The user controls actual weights and progressive overload.
Preserve structured sets/reps/load with units/RPE/RIR where available; missing values
remain unknown. No sophisticated strength progression controller is required now.

HYROX focuses on frequency, intention, identifiable stations/exercises, running and
station combinations, strength endurance and appropriate compromised running.
Distinguish technique, strength and conditioning. A HYROX claim needs relevant content,
not merely a circuit name. Detailed multiweek station progression is deferred.

The outlook contains provisional emphasis for both domains; Week 1 gets concrete
sessions. Shared coordination needs purpose, known running dose and qualitative
lower-body/high-intensity demands. Stage 1 exposes existing supported facts; later
generation adds structured doses. Never infer missing actual demands or running
distance from arbitrary exercise prose.

Keep counting and exposure separate: HYROX remains strength for weekly category
counts, while known embedded running contributes to total running exposure. Do not
count that distance once from a parent total and again from its segments. Modified
or mixed actual activity stays unresolved where classification/details are missing.

Dance retains selectable user-chosen weekly counts and fixed/recurring behavior.
Use supplied demand information as context. Detailed dance programming and conversion
to generic other-activity load are outside this milestone.

## Responsibility boundaries and validation

| Layer | Owns |
| --- | --- |
| LLM | Strategic emphasis, goal trade-offs, progression-action choices, session intentions, purposeful workout variation and explanations. |
| Calculations | Dates, dose totals, planned/completed comparisons, overlap accounting, pace arithmetic and reviewed policy calculations. |
| Validation | Schema/units/references, fixed fields, exact counts, availability, protected outcomes, dose consistency, applicable progression bounds and combined scheduling requirements. |
| Evidence | Small reviewed/versioned policy pack; clearly distinguish supported principles from heuristics. No automatic internet research during generation. |
| Later ML/statistics | Performance trends, expected performance, response patterns and personalization after sufficient data/evaluation. |

Do not hard-code a complete coaching methodology. LLM reasoning chooses meaningful
intentions and trade-offs within objective constraints. Distinguish training advisories
from hard rules. No exact physiological fatigue score or invented objective function.

Validate the assembled combined week, including adjacent-week context. The strategy
must not assume light strength/HYROX while generation produces demanding sessions.
A general optimizer is deferred until measured scheduling failures justify it.

## Rolling replanning

At week review, derive new state and propose the next outlook revision. Skipped runs,
shortened long runs, unusually hard HYROX, exceeded running volume, skipped strength,
poor recovery or availability changes can change dose, structure, pace and emphasis.
Update only supplied facts and preserve missing quantities.

Preserve earlier outlook revisions, accepted prescriptions, completion facts, fixed
commitments and valid continuity decisions. Workout families and planned recovery
periods change for an explicit reason. Rolling W1–W4 to W2–W5 must not perpetually
postpone recovery. Never add automatic repayment mileage.

Feedback can mark the outlook as needing review; it does not automatically call an
LLM or accept changes. Accepted weekly changes retain the explicit proposal workflow.
Respect reset/edit/move/targeted-revision scopes; invalidate or recompute affected
summaries instead of copying obsolete explanations onto changed workouts.

## Delivery order

1. **Shared planning foundation:** athlete-state projection and horizon contracts;
   the bounded next-chat scope is below.
2. **Minimal running trajectory representation:** independent dimensions, workout
   structures, intensity prescriptions, conditions and references.
3. **Outlook → Week 1 envelope → existing planner:** persist revisions and link
   detailed weekly proposals. Include basic combined validation at this stage.
4. **Useful running progression:** reviewed volume, long-run, quality, intensity
   structure and pace/effort policies with missing-data fallbacks.
5. **Strength/HYROX session quality:** intentions, relevant exercises/stations and
   compatible combinations coordinated with running; preserve available dose fields.
6. **Richer multi-goal reconciliation and combined validation:** overlapping demands,
   trade-offs, adjacent-week context and clear conflicts.
7. **Rolling replanning:** adapt remaining intentions from actual completion/feedback,
   preserving history and explaining changes.
8. **Evaluation and refinement:** compare independent-week, repeat-week and outlook
   approaches on identical scenarios. Tests/fixtures start in stage 1; this stage
   is the broader comparative assessment, not the first testing stage.
9. **Detailed strength/HYROX progression:** later, only if it adds enough value.

## Stage 1 implementation: shared planning foundation

Stage 1 is a small read-only vertical slice. It does not implement later stages.

### Deliverables

1. Typed, serializable `AthleteStateSnapshot` and minimal source/observation/exposure
   contracts, reusing existing types. Include cutoff and schema/derivation versions;
   define observation windows and date/time semantics explicitly.
2. Reusable read-only projection from saved profile/goals, factual outcomes, direct
   calendar completion, recovery and relevant accepted/fixed commitments. Separate
   future commitments from facts. Resolve lineage and explicit links so one actual
   performance is counted once.
3. Minimal horizon/outlook contracts for dates, revision references, source state and
   detailed-versus-provisional week semantics. Do not build placeholder engines for
   every future layer: trajectory detail is stage 2 and persistence/generation stage 3.
4. Reuse the existing context preview to show known facts, sources/dates and relevant
   unknowns. Label the new full projection as a preview, not yet the input to production
   generation. Do not duplicate the profile editor or imply automatic fitness inference.
5. Synthetic tests, documentation and relevant existing regression checks. This path
   must work without Garmin files or model artifacts.

Likely components: `training_context.py`, `planning_domain.py`, small new
`athlete_state.py` / `training_exposure.py` / outlook-contract module as justified,
and existing profile/context UI. Reuse `training_profile.py`, `planning_profile.py`,
`goals.py`, `training_feedback.py`, `calendar_completion.py` and `training_workspace.py`.
Inspect adapters' cutoff/lineage behavior before reuse. Read-only projection must
not invoke recurring synchronization or create calendar entries.

### Completion criteria

- Unknown versus explicit zero, declarations versus actual quantities, current
  benchmark versus future goal, and planned versus performed are distinguishable.
- Missing profile/history works without fabricated defaults. Imported history remains
  explicitly unavailable until a real adapter is implemented.
- Outcomes from superseded versions remain factual; lineage copies count once.
  Direct completion and linked outcomes reconcile by identity, never guessed date/name
  matching. Skipped/moved attempts add no performed exposure; ambiguous modified
  workouts do not inherit the original activity/dose as fact.
- Future observations are excluded. Selecting a future week does not advance the
  factual cutoff. Preserve local calendar dates and documented UTC check-in boundaries.
  Current corrected records are not misrepresented as historical as-known snapshots.
- Explicit actual duration/RPE is preserved. Actual distance, lifting dose and embedded
  running stay unknown when absent. Never copy planned amounts into actual quantities
  or parse narrative instructions into confident measured values.
- No flush, commit, record creation, import/sync, model call or progression advancement
  from the builder. Repeated reads with identical inputs/cutoff are stable.
- Contract round trips and preview work on synthetic data. Relevant existing profile,
  generation, acceptance, feedback and recurring-calendar regressions remain intact.

For this first slice, leave production prompts, snapshot v3, weekly generation,
numerical policies, accepted plans, feedback collection and database schema unchanged.
Additional actual metrics/confirmation UI and durable outlook storage belong to later
consumers. Never rewrite historical plan snapshots to fit new contracts.

### Implemented 2026-10-04

- `athlete_state.py` defines schema-versioned source, date-window, declaration,
  capability, actual-exposure, recovery, future-commitment, coverage, missing-data
  and conflict contracts. Its builder reads current saved records with an explicit
  cutoff, a 28-local-date completion window and a 14-UTC-day recovery window.
- Session outcomes are keyed by explicit outcome/request/lineage identities.
  Superseded-version lineage and explicitly linked calendar completions are emitted
  once; conflicting duplicate performed outcomes are surfaced rather than summed.
  Completed prescriptions retain their planned context separately. Modified sessions
  remain unclassified, and prescribed distance/duration never becomes an actual.
- Dated requests, accepted sessions and saved recurring templates are projected as
  future commitments for the selected horizon without materializing requests.
  Existing recurring occurrence links and deletion/override ledger records prevent
  template duplication.
- `training_outlook.py` defines the four contiguous Monday–Sunday week horizon,
  detailed Week 1 versus provisional Weeks 2–4, revision/parent references, and a
  foundation `TrainingOutlookRevision` containing its frozen source state. These are
  contracts only; nothing is persisted or generated from them yet.
- The existing Training profile/context panel now shows the full state and horizon
  as a labelled preview above the unchanged production planner context. It explicitly
  says the projection is not an input to current generation or snapshot v3.

See [the Stage 1 contract and projection notes](athlete_state.md). Stage 2 is the
minimal running trajectory representation described in the delivery order above.
Verification: all 799 Python tests passed; 312 disposable PostgreSQL tests passed and
the synthetic database was removed. No paid model calls or application records were
used.

## Repository constraints

| Current constraint | Treatment |
| --- | --- |
| Intent/horizon/capability types exist outside runtime planning | Reuse incrementally; do not claim scaffolding is active functionality. |
| Capability mappings and canonical movement vocabulary differ | Align and test references before relying on them for selection; avoid a huge ontology. |
| Exact-window accepted loading and one globally active plan | Keep detailed plans week-scoped; separately project adjacent weeks. Outlook is not an active `TrainingPlan`. |
| Free-text run/exercise doses | Introduce typed new doses with legacy compatibility, without invented backfill. |
| Outcomes lack actual distance/structured execution | Keep unknown in stage 1; add explicit measurements/confirmation when needed. |
| Hard availability policies are not fully persisted | Preserve preference/constraint distinction; extend only for a scoped consumer. |
| Overlapping static policies and incomplete external-context snapshots | Review/version/freeze relevant policy context when generation is integrated. |
| Offline evaluator accepts v2 while runtime snapshots use v3 | Add version-aware evaluation with integration; do not relabel old snapshots. |

## Evaluation and exclusions

Use injected clocks, synthetic records, pure calculations and lifecycle regressions.
Use disposable PostgreSQL for later persistence/migration work. Add sequence cases for
missing history, sparse actual dose, skipped/shortened work, poor recovery, changed
availability/priorities, embedded running and week-boundary spacing. Measure hard
constraint failures, unsupported progression, continuity, traceability, human workout
quality, response validity, latency and tokens separately. Paid model comparisons
remain a separately scoped batch; retain failures. Software tests do not establish
improved athletic outcomes.

Defer race-specific plans/tapers, universal sport support, automatic research for new
goals, detailed dance programming/generic-other migration, injury prediction, medical
recommendations, exact fatigue scores, large ontologies, complex optimization,
mandatory Garmin sync, broad RAG infrastructure, new frontend/API work, learned
personalization, nutrition and detailed strength/HYROX progression. Existing historical
reports remain available and independent of this work.
