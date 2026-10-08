# Guided plan creation

Implemented 2026-10-07. This workflow reuses the running trajectory, pace and
workout policies, hybrid composer, dose templates, weekly validation, and
versioned calendar lifecycle. It introduces no model call or migration.

## User flow

Plan → **Create plan**:

1. Confirm a read-only saved-profile summary and choose the exact first
   actionable date. The first calendar week may therefore be partial; earlier
   completed history remains factual context. Profile is the single editing home
   for the running baseline and recurring commitments.
2. Choose a supported primary goal, optional secondary goal, and
   one run/strength rhythm for all four weeks. Auto remains null in the plan
   configuration; its initial recommendation is two days per category, bounded
   by commitments and remaining dates. Exact numbers (including zero) are never
   silently reduced.
3. Review existing commitments and add named Other activities with Easy,
   Moderate or High intensity and optional duration. One-off commitments can be
   removed directly, a recurring date can be skipped without recreation, and a
   recurring series can be removed. Accepted removals use the existing versioned
   calendar lifecycle; completed work remains protected.
4. Review detailed workouts for all four weeks, including running stages,
   distances, paces when supported, and strength/HYROX exercises and reps.
5. Accept once. All four weeks appear as ordinary accepted workouts in the
   existing calendar. Future prescriptions remain editable; acceptance is not
   evidence that a workout was completed.

**Adjust this week** previews a run/strength count override. Acceptance changes
only that week's version and target projection; other weeks keep their accepted
versions. Fixed/manual work, past prescriptions and completed/modified work are
retained. Infeasible exact counts produce a conflict rather than deleting protected
work. Standalone weekly tools remain under Advanced weekly planning.

## Ownership and implementation

`plan_workflow.py` owns typed `PlanConfiguration`, `WeeklyRhythm`, `WeekOverride`
and `PlanPreview` contracts, preview construction and acceptance orchestration.
It resolves defaults/overrides once into `WeeklyTargets`, supplies those inputs
to the existing builders, and uses their existing concrete-session adapters for
every week. The selected plan goal supplies the builders' goal context; saved
long-term goals remain unchanged and provide initial UI suggestions.

Before acceptance, weekly target records and plan records are unchanged.
The UI uses the existing recurring ledger to materialize explicitly saved classes
before capturing inputs. Saving a profile or commitment is an explicit separate
setup action. Preview content lives in the Streamlit session until acceptance;
a server restart requires building it again.

Acceptance stores the shared configuration, exact outlook, source fingerprint
and preview identity in existing `PlanVersion.planner_metadata`. It also writes
resolved weekly target rows as compatibility projections for existing calendar
and planner readers. The accepted configuration preserves Auto versus exact
choices even when a resolved weekly projection is numeric. Existing standalone
weekly target edits remain explicit local edits; starting a new guided plan
uses the defaults shown in its wizard, not silent inheritance from old rows.

Each week retains its existing TrainingPlan/PlanVersion window and lineage.
The first week becomes globally active under the existing lifecycle; the calendar
loads accepted versions by selected dates, including future weeks. There is no
second calendar store. Ordinary manual edits and weekly revisions inherit the
shared configuration so later guided edits remain available.

All four initial acceptances run inside a savepoint owned by the caller's outer
transaction. Failure in any week rolls back all versions and target writes.
Repeated acceptance of the same unchanged preview does not duplicate workouts.
Current source fingerprints and the existing snapshot guards reject stale inputs;
rebuilding the preview checks that its displayed prescriptions were not altered.
Guided snapshots freeze their own session handoff and do not depend on the legacy
single-current-outlook pointer. Legacy overlapping multiweek accepted windows
require a non-overlapping start; no fuzzy lineage merge or historical rewrite is
performed.

## Other activities and retained history

New dance/classes are named Other activities. Existing `dance` records keep their
stored category and remain editable. New commitment intensity uses existing
`easy`, `moderate`, `hard` values (High is the label for hard). High Other activity
commitments enter the same conservative running coordination check as existing
hard dance/strength commitments. These are prescribed demands, not measured
fatigue. A completed accepted Other workout keeps its explicit category without
inventing duration, distance or exertion.

## Verification and limits

Synthetic service and Streamlit tests cover Auto and zero, four-week calendar
acceptance, named commitments, stale and tampered previews, rollback after a
later-week failure, week overrides, manual protections, completion classification
and preserved earlier history. Existing workflow regressions are also run.
The complete suite passed 875 tests. The disposable PostgreSQL run passed 340
integration and migration checks and removed its temporary database. A real
Chromium check against the synthetic fixture passed setup, rhythm, commitment
creation, selected-week review, four-week acceptance and return to the compact
Training summary; its server was stopped afterward.
No application workout records or paid calls are used in verification.

Eight/twelve-week horizons and goal-specific race strategies remain future work.
This release intentionally uses the current four-week workout policies. Auto is
a simple capacity recommendation, not a learned optimizer or fitness assessment.
Advanced legacy weekly planning remains available for compatibility.

## Interface and navigation

The top-level navigation is Training, Plan, Insights and Profile. The unused
Assistant entry is hidden until it has real plan/actual tools to orchestrate.
Training owns the selected-week calendar and shows only a compact active-plan
summary with View plan and Adjust week actions. Profile is the only place that
edits the saved running baseline and recurring external commitments. Goals and
weekly targets remain in their existing Training controls; compatibility fields
remain readable but are not requested by the compact baseline editor.

Plan owns creation, four-week inspection and week adjustment. Its focused steps
are Starting point, Weekly schedule, Commitments and Review. A progress indicator
and persistent summary keep the selected goal, dates and shared rhythm visible.
Starting point is read-only and links to Profile for changes.

Commitments render as dated cards with explicit fixed/recurring labels and
removal actions. The review presents a compact four-week, seven-day schedule grid
with coloured workout cards. The selected week's details remain available below
it for pace, interval structure, exercises and repetitions without turning the
overview into a long vertical list.
When any run distance is missing, the summary says distance unknown rather than
displaying zero. Workout cards distinguish generated prescriptions from saved
commitments and show run format, duration, intensity, exercises, sets and
repetitions when known.

The accepted-plan view uses the same selected-week presentation. Standalone
weekly controls, accepted-plan export/reset and legacy details remain collapsed
under Advanced weekly planning on Training.
