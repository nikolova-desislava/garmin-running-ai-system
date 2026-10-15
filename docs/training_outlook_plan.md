# Rolling training outlook — approved plan

Proposed next AI milestone (2026-10-09): see the
[complete assistant v1 delivery plan](ai_engineering_delivery_plan.md).
Its latest sequence starts with evidence retrieval and workout explanations, then
conversation, validated session/weekly adjustments and evaluated deployment.
It does not alter the approved workout policies
or implement new runtime behavior; existing stage notes below describe prior work.

Updated: 2026-10-04. Architecture and delivery order approved in user discussion.
Stages 1–3 are implemented: the shared state projection, running policy contracts,
immutable four-week running outlook revisions, visible detailed workouts, and the
Week 1 handoff to the existing weekly proposal lifecycle. A read-only hybrid
strength/HYROX preview now sits inside the outlook; feedback-driven adaptation,
combined validation and accepted strength/HYROX planner handoff remain next.

This is the current planning reference for `garmin-running`. It supersedes the
delivery order and conflicting scope/names in [the earlier focused plan](user_first_adaptive_planning.md),
[the original multiweek specification](training_context_multiweek_plan.md), and
[the deferred history/sync proposal](activity_history_sync_plan.md). Existing
policy/composition audits remain supporting research; their numerical examples
are not automatically approved runtime rules.

## Guided workflow update (2026-10-07)

The approved workflow now connects a short setup, plan-wide Auto/exact rhythm,
typed run, Strength/HYROX and Other activity commitments, detailed four-week preview and atomic
acceptance into the calendar. It reuses the existing running and hybrid policies.
This supersedes the Week 1-only handoff described in the historical stage notes
below for the new guided flow; the standalone legacy outlook remains available.
See [guided plan creation](plan_creation_workflow.md) for ownership, acceptance,
week overrides and compatibility limits.

The guided UI now presents this as a four-step workspace with compact workout
cards, explicit known/unknown distance labels, direct one-off removal, recurring
occurrence skips and series removal. Commitment deletion reuses versioned
accepted-plan editing when necessary; completed history remains protected.
Plan creation and four-week inspection live in the dedicated Plan workspace.
Training keeps a compact active-plan summary above the calendar, while Profile
is the single editor for saved athlete context. The unused Assistant navigation
entry is hidden. Only one selected week's detailed workouts render at a time.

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

## Planning contracts

This table describes the approved architecture. The implementation sections below
state which contracts exist in the current slice. Keep explicit schema versions and
add only the storage required by each stage.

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
remain unknown. The composed session now uses explicit blueprints: lower body has
hinge, squat/lunge and hip-extension anchors; upper body has pull, push, shoulder
and trunk anchors; full body combines push, pull, hinge, squat/lunge and trunk.
Additional slots remain available for plyometrics, isolation, prehab, core and
goal-specific work. No sophisticated strength progression controller is required
now.

HYROX focuses on frequency, intention, identifiable stations/exercises, running and
station combinations, strength endurance and appropriate compromised running.
Distinguish strength support, station technique and conditioning. The current
composition blueprints combine selected stations with lower, upper and trunk support
for strength-support sessions; technique sessions remain controlled station practice;
conditioning sessions retain their separate run/station dose. A HYROX claim needs
relevant content, not merely a circuit name. Detailed multiweek station progression
is deferred.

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
2. **Minimal running trajectory representation (implemented):** independent dimensions, workout
   structures, intensity prescriptions, conditions and references. The proposed
   running behavior was isolated for review in
   [the approved running outlook policy](running_outlook_policy_approval.md) before
   the conservative subset was activated in Stage 3.
3. **Outlook → existing weekly planner (implemented):** persist immutable revisions,
   show detailed workouts in all four weeks, and copy the actionable Week 1 running
   intentions into the existing draft/accept lifecycle. Existing targets and calendar
   validation remain authoritative.
4. **Feedback-driven running adaptation:** revise volume, long-run, quality and
   structure decisions from completed facts and lightweight feedback, retaining
   missing-data fallbacks and explicit reasons.
5. **Strength/HYROX session quality (read-only preview implemented):** intentions,
   purposeful families, relevant exercises/stations and compatible combinations
   are previewed beside running; preserve available dose fields. Calendar/planner
   handoff and detailed progression remain deferred.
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
  four detailed weeks with Week 1 actionable and Weeks 2–4 provisional,
  revision/parent references, and a
  `TrainingOutlookRevision` containing its frozen source state and optional running
  trajectory. `running_outlook_service.py` now persists that contract separately.
- The existing Training profile/context panel now shows the full state and horizon
  as a labelled setup preview. It explicitly distinguishes that preview from the
  frozen outlook revision and weekly planner snapshot v4.

See [the Stage 1 contract and projection notes](athlete_state.md).
Verification: all 799 Python tests passed; 312 disposable PostgreSQL tests passed and
the synthetic database was removed. No paid model calls or application records were
used.

## Stage 2 implementation: running representation and policy preview

Stage 2 added contracts and transparent policy calculations without activating the
production planner:

- `running_pace.py` implements the versioned Daniels–Gilbert benchmark calculation,
  explicit actual/estimated freshness windows, practical five-second pace ranges,
  RPE/talk-test guidance and limitations. Stale or absent benchmarks produce no pace
  prescription.
- `running_trajectory.py` represents independent progression decisions, their factual
  basis and unknowns, the existing `SessionIntent`, ordered run segments, explicit
  time/distance arithmetic, recovery, primary role, segment intensity, prior-intention
  links and purposeful template-selection reasons.
- Pace prescriptions must match a current frozen benchmark profile. Segment arithmetic
  never converts prescribed pace into an inferred duration, and planned quantities
  remain separate from completed exposure.
- All four weeks may contain detailed prescriptions. Week 1 is actionable while Weeks
  2–4 remain provisional. `TrainingOutlookRevision` may carry the trajectory and checks
  that its horizon and factual cutoff match the source state.
- The existing context panel shows the selected benchmark, pace bands, RPE, template
  metadata and policy unknowns as a separate read-only preview. At completion of
  Stage 2, production snapshot v3 and generation still used their existing inputs.

Stage 2 verification on 2026-10-04: 20 focused tests passed, all 806 Python tests
passed, and 312 disposable PostgreSQL checks passed before the synthetic database was
removed. It added no migration, paid model call or application-record write.

## Stage 3 implementation: persisted four-week running outlook

`running_outlook_service.py` now creates a deterministic, reviewable outlook from the
approved policy boundary:

- It loads one `AthleteStateSnapshot` plus the existing target/validation input for
  each of four Monday–Sunday weeks. Saved run-day targets are exact. Auto uses the
  saved recent run frequency; if neither exists, creation stops instead of guessing.
- It uses the self-reported recent weekly distance as the starting basis for persistent
  establish/build/recovery/return stages. The first stable build adds approximately
  6%, the second approximately 10%, and scheduled recovery removes approximately
  10%; totals round to 0.5 km, and progression
  without explicit actual distance is capped at 20% above that saved baseline. When
  distance is unknown, it prescribes explicit time and effort without inventing
  kilometres. A declared longest recent run bounds generated long-run steps; fixed
  requested quantities retain authority.
- It assigns easy, quality and long-run roles around known calendar/accepted
  commitments, recovery dates and availability. Demanding HYROX, strength/dance
  commitments, active limitations or low recovery make the running structures more
  conservative. This is a scheduling heuristic, not measured fatigue.
- Quality sessions alternate between below-threshold tempo and above-threshold
  intervals, and each family progresses when it next appears. Templates use practical
  100 m repetition units, a short 1–2 km warm-up, direct work after warm-up, an
  exactly 1 km distance cooldown and timed walking recoveries; walking is excluded
  from running distance. Scheduled recovery retains a reduced quality dose, while
  adverse recovery can replace it with easy running. Long runs rotate purposefully
  between comfortable, progressive-finish
  and controlled-middle hotspot variants. Generated three-run weeks keep quality at
  25–35% of total running distance and the long run at 35–45%, with easy running
  receiving the remainder. Every segment has an explicit dose, session-specific pace
  when supported, and secondary RPE guidance. Four weeks remains a rolling display
  rather than a self-contained physiological block; the dated stage persists when the
  view rolls.
- Every revision freezes source state, horizon, trajectory, builder version and input
  fingerprint in `training_outlook_revisions`. Refreshing unchanged inputs is
  idempotent; changed or rolled inputs create a parent-linked revision while keeping
  old content. A partial unique index permits only one current single-user outlook.
- The dedicated Plan workspace exposes all four detailed weeks through compact
  summaries and a selected-week view. Training keeps only a compact plan summary
  above the calendar. Creating or refreshing the outlook makes no model call and
  accepts no workouts.
- Weekly planner snapshot v4 stores the exact outlook revision and actionable session
  identities. Python copies those run prescriptions unchanged into the weekly draft;
  the existing model composes only remaining category demand. The existing draft,
  validation, acceptance, feedback and report lifecycle remains in place.
- A current-input fingerprint prevents generation from using a stale outlook after
  profile, target, completion, feedback or commitment changes. Existing calendar
  preflight and final weekly validation still enforce dates, counts, fixed details and
  performed history.

The exact revision link lives in the immutable `PlanVersion.planner_metadata` input
snapshot. The same metadata records each outlook intention ID beside its persisted
planned-session ID, so acceptance and later serialization retain explicit lineage
without extra plan/session columns. The outlook never converts accepted/planned
quantities into completed exposure and never infers distance, pace or embedded HYROX
running from status.

Stage 4 should use explicit completed facts and lightweight feedback to decide whether
to preserve, reduce, replace or cautiously progress each dimension when the horizon
rolls. It should also add explicit strength/HYROX weekly intentions and combined-demand
review. AI-assisted outlook revision, imported Garmin activity matching and detailed
strength/HYROX progression remain outside Stage 3.

Stage 3 verification on 2026-10-04: all 814 Python tests passed. All 319 integration
and migration checks passed against a disposable PostgreSQL database, which was then
removed. Migration `7d91c3a4e6f2` is applied locally and `alembic check` reports no
schema drift. No paid model call or application data write was made; the local
PostgreSQL service remains running.

The approved running-policy refinement was implemented on 2026-10-05 and adjusted
on 2026-10-15 after guided-plan review. It adds the persistent staged volume trajectory,
approximately 6% first-build / 10% later-build and 10% scheduled recovery arithmetic, practical
distance rounding, generated-week role proportions, purposeful long-run variants,
alternating tempo/interval template families, timed walking recoveries and
session-specific pace ranges. The full Python suite passed 819 tests. The disposable
PostgreSQL check was attempted but could not connect because the local PostgreSQL
service was unavailable; no application records or paid model calls were used.

## Workout architecture foundation (2026-10-07)

The first architecture slice for strength, HYROX and future workout composition
is now represented by typed, serializable contracts in
`garmin_training/workout_architecture.py`. It extends the existing
`SessionIntent` with optional structured primary/secondary stimulus and body-focus
fields, then keeps archetype selection, purposeful modifiers, exact exercise
catalogue references, broad demand bands and deterministic local validation in a
separate module. `ExplicitDose` preserves unknown quantities separately from an
explicit zero. The initial demand values are labelled scaffolding and are not
connected to the production planner or prompts. The companion policy layer adds
versioned evidence references, limitations, goal-to-stimulus mappings and a
read-only candidate review without claiming calibrated fatigue or optimal doses.
The read-only composer can now select a compatible archetype and exact catalogue
exercise candidates while leaving all concrete dose fields unknown. The dose
contracts preserve planned quantities and arithmetic separately from completed
exposure. The read-only `workout_dose_policy.py` layer adds provenance-carrying
examples for general/upper/full-body strength, HYROX station support, separate
station technique, and controlled conditioning. Strength-oriented templates
request at least five exercises and a 12-set floor with a 15-set target; this is
an application heuristic, while circuit rounds remain a separate quantity.

`hybrid_outlook.py` now uses the saved Strength/HYROX target, future commitments,
availability, recovery and exact exercise preferences to build a four-week
preview. It gives lower-body strength the primary role, adds a purposeful
secondary plyometric stimulus only when the saved familiarity supports it, and
uses one HYROX strength-endurance session plus supporting general strength for an
active HYROX goal, with a harder conditioning circuit reserved for a suitable
build week; it no longer inserts a separate technique-only session. Completed
dates and fixed commitments are accounted for as
facts; they are not converted into invented doses. The preview is stored in the
existing outlook revision and shown in Training. Actionable Week 1 sessions are
handed through the existing outlook snapshot into the generated weekly draft;
the user still controls acceptance, while provisional Weeks 2–4 remain outside
the draft. The outlook itself creates no calendar requests; the guided workflow
handles acceptance and its optional bounded schedule-selector call separately.
The exact exercise list now has a small deterministic rotation: blueprint
anchors remain stable, one strength slot changes by week, and the HYROX station
slot rotates across the catalogue.
See
[the workout architecture notes](workout_planning_architecture.md).

The guided-plan workflow now adds a shared constraint-first schedule coordinator
after both builders compose their sessions. Running-primary Auto is 2 runs + 1
supporting strength session; HYROX-primary Auto is 2 runs + 1 HYROX + 1 supporting
strength session; strength-primary Auto is 3 strength sessions. The three-session
strength default is a product choice within broad 2–3 day resistance-training
guidance, not proof that three is optimal for every athlete. The coordinator treats
long and quality runs as explicit lower-body demand, keeps quality/HYROX standalone
except for the reviewed upper-body or easy-Other pairings, and penalizes poor spacing.
An optional structured model selects only among validator-passed arrangements; a
deterministic lowest-penalty fallback remains available. Workout content, running
progression and accepted-plan lifecycle stay owned by their existing components.

## Repository constraints

| Current constraint | Treatment |
| --- | --- |
| Multiweek strategy and weekly-envelope types are not active runtime layers | Add them only when strength/HYROX coordination or feedback adaptation needs them. |
| Capability mappings and canonical movement vocabulary differ | Align and test references before relying on them for selection; avoid a huge ontology. |
| Exact-window accepted loading and one globally active plan | Keep detailed plans week-scoped; separately project adjacent weeks. Outlook is not an active `TrainingPlan`. |
| Free-text run/exercise doses | Introduce typed new doses with legacy compatibility, without invented backfill. |
| Outcomes lack actual distance/structured execution | Keep unknown in stage 1; add explicit measurements/confirmation when needed. |
| Hard availability policies are not fully persisted | Preserve preference/constraint distinction; extend only for a scoped consumer. |
| Overlapping static policies and incomplete external-context snapshots | Review/version/freeze relevant policy context when generation is integrated. |
| Offline evaluator accepts older snapshots while runtime snapshots use v4 | Add version-aware evaluation with integration; do not relabel old snapshots. |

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
