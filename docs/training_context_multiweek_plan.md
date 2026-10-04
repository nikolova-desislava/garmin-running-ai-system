# Automatic training context and multiweek progression

Date: 2026-10-01. Repository inspection and implementation specification only.
**No runtime changes, migrations, data imports, or model calls were made.**

Current approved delivery order (2026-10-04):
[rolling training outlook](training_outlook_plan.md), beginning with its shared
planning foundation slice. The specification below is historical background;
where it differs, the new plan controls. Use `TrainingOutlookRevision`, not a
physiological `TrainingBlock`. Running gets the detailed trajectory; strength/HYROX
get coordinated intentions/selection, with detailed progression deferred. History
is optional support, not an implementation prerequisite.

Status correction: saved-profile planner integration and automatic recurring
calendar materialization are implemented and committed in `b948508`. Descriptions
below of those features as pending, or of recurring application as exclusively
manual, reflect the original specification. Performance report prose is no longer
loaded by the planner; Insights reports remain available. No new outlook behavior
has been implemented by this documentation update.

Implementation follow-up (2026-10-01): [saved profile slice](training_profile.md)
adds the core editor/storage and read-only preview. This includes the subsequently
agreed self-reported four-week mileage, simple gym presets/exceptions and recurring
fixed templates. It does not complete all items below: event-specific goal fields,
automatic history, planner integration, recurring application and block progression
remain later work. The inspection statement above describes the original spec.

Planning follow-up (2026-10-02): [activity history and ongoing sync proposal](activity_history_sync_plan.md)
extends step 2 with an initial export import, a small persistent activity store,
incremental Garmin sync and manual-completion reconciliation. The access route
remains a decision; no connector or history integration has been implemented.

Priority correction (2026-10-02, user clarification): optimize for a personal
Data Science / ML / AI portfolio, with no commercial launch planned. Planning
must start from saved user answers and work without imported history. Ask for
missing or materially outdated inputs through the app, reuse existing answers,
and use dated history only as supporting evidence. Never silently replace user
answers with export-derived values or interpret missing records as no training.
Keep conflicting measurements and declarations distinct and ask for clarification
when the difference matters. The immediate slice is saved-profile integration
with planner snapshots, prompt sources and checks; imported history and automatic
sync are not prerequisites. Existing exports continue to support dated reports.
The delivery order below describes the original broader plan and is superseded
by this priority correction where it makes history a prerequisite.

## Outcome and scope

`garmin-running` should obtain personal inputs through its interface, derive training
history from available records, and apply maintained training policies itself.
The user should not repeatedly prompt a chatbot with their profile or research.

Build a **shared training context, followed by a provisional four-week outlook
with weekly workout acceptance**. Four weeks is a manageable product horizon,
not a scientific requirement or an automatic three-build/one-deload cycle.

The user has reviewed the direction in the [policy audit](training_policy_audit.md)
and [composition audit](workout_composition_audit.md). Their numerical examples
remain labelled heuristics; agreement does not turn them into proven personal
prescriptions. This specification does not activate them or authorize a commit.

## What the current repository already supplies

This is a code-level audit, not an assessment of the freshness of private records.
No application database or personal activity rows were inspected for this task.

| Input | Current implementation | Reuse / remaining gap |
| --- | --- | --- |
| Goals and priorities | `goals.py`, `planning_domain.Goal`, PostgreSQL `TrainingGoal`, `ui/goals.py`: status, order, optional quantitative target/deadline and revision | Reuse. Improve labels rather than build another goals store. A deadline alone does not identify a race or its format. |
| Weekly demand | `weekly_targets.py`, `ui/training.py`: exact category-day counts or Auto | Reuse unchanged. These are not weekly distance or fatigue budgets. |
| Fixed activities | `calendar_requests.py`, `calendar_request_service.py`, calendar UI: dated typed requests and optional fixed details | Reuse. No recurring commitment engine or dance-style/demand contract. |
| Preferences/equipment/experience | `knowledge/personal_profile/` Markdown/YAML, loaded by `planning.py` and `workout_library.py` | File context exists, not a versioned profile editor. Do not assume all needed fields are present or current. |
| Limitations/recovery | `RecoveryCheckIn` and `ui/feedback.py`: ratings, pain-warning note, time and notes | Reuse check-ins. Distinguish a dated report from persistent exclusions; do not interpret medical restrictions from prose. |
| Completed training | `SessionOutcome`, direct request completion, lineage-aware feedback services | Reuse completion/history semantics. Outcome storage has actual duration/RPE but no actual distance or persistent actual-category override; the simple UI preserves existing metrics rather than collecting all of them. |
| Activity history | `scripts/build_clean_tables.py` produces `activities_clean.csv`/`runs_clean.csv`, IDs, dates, distance, duration and other measurements | Reuse normalized outputs. They are not integrated with PostgreSQL completion facts or a planning-time history service. |
| Additional FIT imports | `scripts/predict_new_activities.py` reads FIT/ZIP exports into model predictions | A separate, model-coupled path, not a canonical history source. Extract parsing later; do not require a trained model for planning history. |
| Planner context | `planning.py` reads profile files, rules/libraries and a generated report; `planning_inputs.py` snapshots goals, calendar, outcomes and feedback | No typed recent baseline, source-coverage description, block state, or complete snapshot of external context. |
| Cross-week state | Accepted plan/session lineage and feedback queries | Durable lifecycle exists; no stateful progression controller. Feedback context defaults to 14 days. |
| Future contracts | `SessionIntent`, `GoalContribution`, `PlanningHorizon`, `BlockIntent` in `planning_domain.py` | Currently not wired into normal planning. `BlockIntent` describes a within-session component, not a multiweek training block. |
| Assistant/report consumers | `agent.py`, `reports.py`, `ui/assistant.py` | Reuse UI and calculations. Assistant context still includes generated/static files and may select the globally active plan while the UI supplies a different selected week. |

The current snapshot protects the saved inputs it contains. It does **not** prove
that changed profile files, workout libraries, or generated reports will make a
draft stale. Extend the snapshot boundary; do not weaken existing checks.

## The user-facing workflow

### Set up once, edit when circumstances change

Within Training, add a compact **Training profile** section beside existing goals:

- Equipment access using catalog-compatible choices, with unknown distinct from none.
- Experience/familiarity by activity or movement family, without inventing lifting
  maximums or converting experience labels into injury-risk scores.
- Preferred/avoided exercises and explicit excluded movements. Keep “dislike”
  separate from “must not prescribe”.
- Dance style and user-described demands, using simple optional choices such as
  jumping, lower-leg demand, or grip/upper-body demand; unknown remains available.
- Usual commitments and optional session-duration preferences, without time-of-day
  scheduling. Confirm whether each is fixed or merely preferred.
- Dated limitations with explicit review/clear controls; absence of a fresh
  check-in must not silently clear a previously declared restriction.

Keep goals/priorities in their existing editor. Add optional event details there
for event-related goals: event kind, distance or HYROX format/division as relevant.
Reuse `Goal.deadline` as the date instead of keeping two competing date fields.
Do not infer a race from every goal deadline or require an event for general goals.

Keep an optional note, but ordinary setup must not depend on writing a prompt,
editing YAML, knowing a focus key, or understanding research terminology.

### Gather automatically before a proposal

Show a small **Planning context** summary:

- Saved goals/profile and their last-confirmed/revision state.
- Observed recent running totals, running days/session counts, longest observed
  run, and relevant gym/dance activity and recorded feedback.
- Actual history versus planned commitments, including adjacent weeks.
- Source coverage, missing quantities, unresolved matches and limitations.

Offer specific actions such as “Review activity match”, “Update equipment”, or
“Import recent activities”. Ask only for information that materially affects the
requested prescription. Unknown history can permit a limited introductory proposal;
it cannot justify confident progression. Optional omissions must not trigger an
endless onboarding questionnaire.

### Continue using the existing weekly workflow

Preview → review → accept/discard stays unchanged. A compact four-week outlook
shows intended emphasis and conditional progression, not four fully accepted
calendars. After completed/skipped/changed feedback, future advice can be recomputed;
accepted workouts change only through existing explicit actions/proposals.

## Shared context contract

Introduce a read-only `TrainingContext` builder used by planning and, subsequently,
assistant/report projections. Proposed module names below are new, not existing.

| Section | Contents and authority |
| --- | --- |
| `profile` | Saved user choices, record revision and confirmation dates |
| `goals` | Existing goal IDs/revisions, priorities, targets and event details |
| `history` | Source-referenced observations, reconciliation status, summary windows and coverage |
| `feedback` | Existing factual outcomes/check-ins, with timestamps and separate subjective fields |
| `commitments` | Dated requests and accepted future work; never labelled performed |
| `block` | Optional selected block revision, intended families and provisional future emphasis |
| `decisions` | Policy version, relevant facts, assumptions, missing-data findings and chosen action |

Separate user declarations, device measurements, deterministic calculations,
policy guidance and model interpretation. Evidence citations belong to policies;
personal claims must refer to actual input facts. Unknown is neither zero nor a
model-imputed fact. A feeling is not measured RPE or actual exercise load.

The builder must not write records, import data, advance progression, or call an
LLM. Explicit service actions own writes and transactions.

## History: the critical correctness boundary

### Source and time handling

- Start from `activities_clean.csv` rather than the continuous-run ML subset.
  Include interval and treadmill running; keep uncertain sport classification
  visible. Do not call all watch-recorded HIIT “HYROX”.
- Normalize source-qualified IDs, local activity date, timestamp when available,
  activity category, measured distance, elapsed/timer duration and provenance.
  Keep elapsed and timer durations distinct. The current new-FIT prediction path
  uses timer-based pace, unlike the project's elapsed-pace convention; do not
  copy that calculation into the new history adapter.
- Recompute aggregates at the requested cutoff, not only at each historical run's
  timestamp. Use explicit windows: trailing 7/28-day observations and a separate
  30-day longest-run lookup where the reviewed policy needs it. These windows are
  engineering/policy definitions, not measures of guaranteed tolerance.
- Use the latest permissible observation cutoff, never future dates from the
  selected planning week. Within-day records must also respect generation time.
  Preserve activity-local dates; retain documented UTC check-in semantics rather
  than silently shifting old records. Record timezone/boundary assumptions.
- An export's latest activity date is not proof of complete coverage through that
  date. Track extraction/import time, known coverage and missingness separately.
  Calendar-week totals with unknown coverage are observed/partial totals, not
  verified full weekly mileage. Zero requires evidence of no training, not no rows.

### Deduplication and plan/outcome linking

1. Deduplicate repeated imports by provider identity; conflicting records with
   the same identity need an explicit conflict policy, not double counting.
2. Resolve plan-version lineage so one outcome remains one performance.
3. Connect an imported activity to a saved outcome or direct completion only via
   a confirmed link. Date/type similarity can suggest a match, never confirm it.
4. Linked device measurements and user feedback describe the same performance;
   combine their distinct fields without adding the distance or session twice.
5. If an unlinked manual completion might overlap an imported record, show the
   unresolved case. Do not publish their naive sum as verified total volume or
   frequency. Retain separately labelled observed-source summaries if needed.

The first history adapter can read normalized files: no wholesale activity-table
migration is required. Persist explicit link/classification decisions in a small
service/table so reloads do not require repeated matching. Resolve links to stable
source identity and performance identity, not the latest copied session row.
Missing imported records remain unresolved; never silently move a link.

For manual records, add nullable actual distance/category and an optional
confirmation of prescribed main-work completion through the existing feedback
workflow. Reuse actual-duration/RPE fields. Support direct calendar completions
without manufacturing a plan or outcome just to attach metrics. Design shared
metric/link storage around both existing origin types, with one authoritative
value per field rather than duplicate writable copies. A status-only completion
must remain usable and must not copy prescribed quantities.

Imported history initially informs context, **not** automatic completion of
calendar requests or satisfaction of weekly targets. Those actions retain explicit
confirmation and existing counting semantics. Store category clarification once
for changed/mixed workouts and feed it to the existing validator.

### Avoid coupling to exploratory ML

Do not consume predictions/residuals as readiness, pace prescriptions, or progression
clearance. Extract reusable FIT parsing from scripts with top-level processing
rather than importing/executing a model pipeline. File baselines should work
without model artifacts, FIT classification for every run, or a paid API.

## Minimal multiweek model and decisions

Use one active training block for this single-user app, with explicit start/end,
revision, goal references, event context, selected workout families and an immutable
provisional outlook per revision. Past blocks remain readable. Future weeks are
intentions, not performed sessions or silently accepted plans.

Store a block/revision reference and decision records in plan metadata. Reuse
`SessionIntent` for purpose, anchor goal and composition boundaries where it fits;
do not create a parallel intent model. Add stable family/variant identifiers and
typed dose summaries for selected run/HYROX templates. `BlockIntent` is not a
training-block database model. `GoalContribution` can later record supported
categorical contributions; guessed percentages are out of scope.

For each family, derive exposure history from accepted lineage plus actual
feedback. Generating/accepting a proposal is not completing an exposure. A moved
session is not an extra exposure. An imported run alone does not prove that a
particular interval prescription was executed.

The first decision vocabulary is **introduce, repeat, progress, reduce, replace,
drop, or needs clarification**. Inputs include priorities, relevant actual dose,
recovery, fixed commitments and adjacent-week work. A versioned, small policy
table selects allowed actions/dose envelopes; the LLM can fill approved content
and explain choices, not invent progression arithmetic or treat all rules as
hard constraints.

Implement only a few reviewed families initially: easy/long running, one controlled
quality family, one faster interval family, and separate HYROX strength/technique/
conditioning compositions. Preserve useful lower-body templates. Keep exact work,
rest, rounds and total arithmetic testable. Legacy prescriptions remain readable;
unstructured historic doses are unknown, not parsed into confident progressions.

Repeat/reduce stays available when evidence is insufficient. Progression requires
relevant completed exposure and adequate context, not merely a neutral feeling or
another elapsed week. No universal weekly increase, automatic fourth-week deload,
or inferred medical readiness score. Event taper suggestions require explicit
event context and a reviewed applicable policy; unsupported cases are disclosed.

For missed Tuesday work reviewed on Thursday, preserve Tuesday's status and
compare a later reschedule, reduced replacement or drop against remaining demand
and adjacent workouts. Do not silently change fixed fields, make up past work, or
raise next week's target to repay a training debt. The first slice supports this
within existing weekly revisions; cross-week replacement is a new linked proposal
in the destination week, not a hidden mutation of two accepted weeks.

## Persistence, snapshots and recurring commitments

- Use versioned PostgreSQL profile storage with typed validated JSON for small
  nested preference collections; retain existing goal/target/request tables.
  No authentication or multi-tenant platform is needed for this slice.
- Freeze profile values/revision, selected history facts and coverage, confirmed
  links, block revision, adjacent accepted identities and policy/library versions
  in the proposal snapshot. Freeze the exact external context actually used,
  not just a mutable filename. Remove stale report prose as a competing factual
  authority for planning once the structured projection is connected.
- Compare stable relevant content, not file modification time or a newly generated
  timestamp on every read. A reimport with identical facts should not invalidate
  a draft; a corrected relevant activity or changed commitment should.
- New input edits invalidate affected drafts, not accepted historical plans.
  Reject incompatible older drafts with an actionable regeneration message;
  never reconstruct supposedly original snapshots from today's values.
- Manual edits, moves, reset, targeted revision and whole-week revision must
  carry valid context references forward or mark affected progression decisions
  unknown. Copying an old rationale onto a changed prescription is not valid.
- Persist ordinary weekly commitment templates in the profile. In the recurring
  application stage, an explicit **Apply usual commitments to this block** action
  previews and creates dated requests through the existing service. Record a
  unique template/date origin and cancellation exceptions for idempotency.
  Never overwrite individually changed/completed requests or resurrect a deleted
  instance. Editing a template changes future application, not past history.
  No silent request creation during context reads or AI generation.

## Delivery order and affected modules

The combined feature is **large**; deliver small increments. The first increment
is **medium**, and can be divided into contracts/storage and UI/context PRs.

### 1. Saved profile and shared context boundary — implement first

Objective: the user enters stable facts in the app, sees what is known/missing,
and never needs to repeat them in chat.

Proposed additions: `training_profile.py`, `training_context.py`,
`ui/training_profile.py`; profile table/migration in the existing DB layer.
Reuse `goals.py`, `training_feedback.py`, `calendar_request_service.py` and
`training_workspace.py` through read-only adapters.

Deliver:

- Typed profile contract: equipment, familiarity, preferences/exclusions, dance
  demands, usual-commitment templates and dated limitations; explicit unknowns.
- Revision-checked create/update/read services, transaction ownership consistent
  with the goal/calendar services, no user-specific defaults or raw personal data
  in fixtures. Optional typed event details extend goals, with nullable migration.
- Streamlit profile editor and plain-language goal choices backed by the existing
  registry, preserving unsupported/custom goals rather than remapping them silently.
- Read-only context preview gathering existing saved inputs; activity history is
  explicitly unavailable until step 2, not replaced by an LLM guess.
- An explicit review/import path for useful legacy profile values. Never silently
  infer structured restrictions/equipment from prose; preserve the source files.
- No automatic recurring application, block generation, or runtime policy activation
  in this increment. Existing planning continues unchanged until integration.

Definition of done: saving and restarting restores profile values; stale editors
cannot overwrite newer values; preview needs no chatbot prompt, model artifact,
LLM call or activity file; unknown and excluded inputs remain distinguishable.

### 2. Actual-history adapter and reconciliation

Proposed `activity_history.py` plus narrow persistence/UI for confirmed links and
missing actual metrics. Consume normalized Garmin outputs; isolate useful FIT
parsing as needed. Build cutoff-correct summaries and coverage findings. Do not
add Strava/Garmin API authentication or a full raw activity warehouse yet.

Done when synthetic imported/manual/lineage records produce correct summaries,
ambiguous overlap is visible, and data gaps prevent unjustified progression.

### 3. Connect authoritative context and reviewed composition

Update `planning_inputs.py`, `planning.py`, `planner_output.py`,
`planning_lifecycle.py`, `manual_planning.py` and the relevant libraries together.
Version the new snapshot contract. Introduce policy IDs and typed dose envelopes
for the small selected family set, retaining existing renderer/output compatibility.
Update the evaluator alongside each new rule. Structured profile/history must
override conflicting legacy context; remove duplicate authoritative prompt sources.

Done when proposals consume the same facts displayed in the UI and stale inputs,
invalid dose arithmetic, unavailable equipment and fixed-field violations are
handled deterministically. No claim of a complete scientific coaching engine.

### 4. Provisional block outlook and conditional progression

Proposed `training_blocks.py` and `progression.py`; minimal block revision storage,
family exposure projection and a compact outlook in Training. Add explicit recurring
commitment application with exception handling here. Keep detailed generation and
acceptance week-scoped. Implement cross-week context and missed-work decisions,
without automatic edits or a generic scheduling optimizer.

Done when a synthetic sequence of completed, changed and skipped weeks produces
explainable repeat/progress/reduce choices while earlier accepted history remains
unchanged. This is the first genuinely multiweek release, not merely a longer prompt.

### Immediately afterward

Give Assistant the same selected-week/context and actual decision records; add
planned-versus-performed and block-progress summaries to Insights. Then evaluate
automatic activity ingestion against this established history contract. Keep major
UI replacement, RAG infrastructure, new prediction models and nutrition deferred.

## Evaluation and release gates

Extend the existing baseline rather than replace it. Use synthetic dates and
injected clocks; unit/UI tests need no paid model or personal records.

| Area | Required cases |
| --- | --- |
| Profile | Unknown versus none; prefer versus exclude; save/reload; clear limitation explicitly; stale revision; no personal defaults |
| History | All run types; elapsed/timer distinction; missing quantities; stale/partial exports; future records; boundary dates; imports independent of ML |
| Identity | Duplicate import; same-ID conflicting measurements; two genuine same-day runs; explicit link; unresolved overlap; lineage copies; changed completion/date; direct completion undo |
| Snapshots | Profile/history/policy/block edits stale affected drafts; identical reimport stable; same-day correction; old draft readable but rejected where incompatible |
| Composition | Two/three-run roles; mixed priorities; technique not forced to meet hard-set quotas; work/rest arithmetic; embedded running; missing equipment |
| Multiweek | Repeat after an uncertain exposure; no progression from acceptance alone; missed work; fatigue/limitations; goal change; approaching event; insufficient capacity; adjacent-week spacing |
| Lifecycle | Accept/discard/reset distinct; fixed/completed/manual protection; targeted scope; week switching; changes do not rewrite historical doses/reasons |
| Recurrence | Apply twice; edit one date; skip/delete one instance; change template; completed instance protected; no duplicate creation on rerun |
| Explanations | Facts reference records; rules reference policy versions; assumptions labelled; unsupported goal-transfer claims absent |

Run focused regression tests at each increment, then the existing full suite.
Validate migrations and relational behaviour in disposable PostgreSQL, never the
user's workout database. Browser checks use synthetic data. Live model comparisons
require separately approved paid calls with frozen inputs; passing mock-response
tests establishes mechanics, not workout quality. Retain failures and uncertainty
instead of hiding them in one composite score.

The saved-profile editor/storage slice of step 1 is implemented. The immediate
next work is its integration into actual proposal inputs and stale-input checks,
using saved user answers first and allowing imported history to be absent.
Then build the evaluated adaptive loop/four-week outlook. The history/sync proposal
remains follow-up work for fresher reports and optional planning support. Deferred
event fields and simpler goal choices remain explicit follow-up work.
