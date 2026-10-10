# Activity history and ongoing Garmin sync — proposal

Research update 2026-10-09: see [actual activity import and adaptation](activity_import_adaptation_plan.md)
for the current Strava API assessment, optional completion-picker workflow,
unplanned-training handling, reporting and proposed delivery sequence. This is
still a proposal; no connector or new numerical adaptation policy is approved.

Deferred workstream. The approved delivery plan is
[rolling training outlook](training_outlook_plan.md), starting with the shared
planning foundation. Profile integration and recurring commitments are already
implemented. The history-first ordering later in this document is historical;
imports/sync and reconciliation are optional supporting work, not prerequisites
for the outlook. No connector route has been selected by this approval.

Date: 2026-10-02. Planning only; no connector installation, account access,
imports, migrations, scheduling, or planner changes have been performed.

Priority update from user discussion: this is a later supporting workstream,
not a prerequisite for adaptive planning. The project prioritizes a personal
Data Science / ML / AI portfolio, not commercial deployment. Connect saved user
answers to planning first; historical data may support those answers but must
not silently replace them. The user plans to request a fresh export after this
week's runs. Keep existing export-based reports usable in the meantime. The
connector choice and any live access still need to be settled before integration.

## Proposed outcome

Use the existing export to seed history once. Incrementally fetch new and changed
activities thereafter. Both routes feed one validated history store that planning,
reports, and later ML can read without depending on how records arrived.

This extends step 2 of [the multiweek plan](training_context_multiweek_plan.md).
Ongoing sync now belongs in that step. Bring forward a small PostgreSQL activity
store instead of making planning depend indefinitely on generated CSV files.
Raw files remain private and immutable; a full activity-stream warehouse is deferred.

## Access decision

The choice between personal-use automation and official-only access is pending
user preference. Do not interpret this proposal as authorization to log in.

| Route | Role and limits |
| --- | --- |
| Existing Garmin export | Historical seed and recovery fallback; retain its source identity and unknown coverage. |
| Official Garmin Activity API | Preferred supported route if access is approved. Garmin documents business-only access, approval, OAuth 2.0, activity files and push/ping-pull delivery. A personal portfolio project cannot assume eligibility. |
| Unofficial `python-garminconnect` | Candidate for a personal-account sync experiment. The project documents activity access, interactive login/MFA and reusable tokens. Access can break; isolate this dependency and retain file import. |

The official Health API is a separate feed for all-day measures. First implement
activity summaries; add sleep/resting-HR/HRV and their separate coverage contracts
afterward. Do not treat activity ingestion as complete recovery-data ingestion.

Do not route the core AI history pipeline through Strava as a shortcut. Its
current API policy restricts AI/ML uses, including derived data and model context;
its stated personal MCP exception is a separate access route, not permission for
this proposed database pipeline.

Sources checked 2026-10-02:

- [Garmin program FAQ](https://developer.garmin.com/gc-developer-program/program-faq/)
- [Garmin Activity API](https://developer.garmin.com/gc-developer-program/activity-api/)
- [Garmin Health API](https://developer.garmin.com/gc-developer-program/health-api/)
- [python-garminconnect documentation](https://github.com/cyberjunky/python-garminconnect)
- [Strava API policy, sections 3.5 and 5.3](https://www.strava.com/legal/api_policy)

## Shared data path

Export or connector → private raw capture → source-specific normalization →
PostgreSQL activity history → confirmed performance links → training context.

Keep fetching, normalization, history calculations and model inference separate.
The planner reads persisted observations; generating a proposal does not log into
Garmin or silently trigger an import.

Existing code to reuse or extract:

- `scripts/build_clean_tables.py`: activity export fields, units and local dates.
  Extract pure activity normalization from its top-level whole-export processing.
- `scripts/classify_runs_from_fit.py`: inspect reusable parsing where detailed FIT
  data is needed; basic activity history must not require FIT classification.
- `scripts/predict_new_activities.py`: currently depends on feature/model files,
  uses filenames as IDs and computes timer-based pace. Do not use its prediction
  output as the history authority. Preserve the project's elapsed-time pace.
- Existing outcome lineage and direct calendar completion services: keep these as
  the authorities for manually recorded completion and subjective feedback.

## Minimum persistent records

Exact table names are to be settled during implementation:

1. **Activity identity/current revision:** provider, local source-account identity,
   provider activity ID as a string, sport/subsport, UTC start when available,
   source local date/time and timezone provenance, nullable measured distance,
   elapsed/timer/moving durations separately, and optional summary HR.
2. **Activity observations/revisions:** original raw reference/hash, normalized
   values, observation time, adapter/schema version and source modification time
   when available. Corrections retain prior observations for reproducibility.
3. **Import/sync runs and checkpoint:** requested window, pages/batches completed,
   successful cutoff, counts, source coverage claims, safe error summaries and
   last-success time. Tokens and passwords do not belong in these records.
4. **Confirmed performance links:** attach an imported activity to an existing
   outcome lineage or direct completion. Preserve link history and corrections.

Matching export and connector records requires verified provider/account/activity
identity. Different transport names must not create two Garmin activities.
Standalone FIT files without a verified provider ID retain a separate identity;
filename or date similarity cannot establish equivalence.

Missing measurements stay null. Units are adapter-specific: the export's scaling
must not be copied blindly to API values. Preserve all activity types; running
includes treadmill and interval sessions. Ambiguous HIIT does not imply HYROX.

## Import and sync behavior

- Start with a preview showing new, unchanged, corrected, conflicting and rejected
  records. Applying an import writes history only, never workouts or completion.
- Reimporting identical records is a no-op. Changed values create a new revision;
  contradictory source values use explicit precedence/conflict rules, not silent
  last-write-wins. An old export cannot overwrite a newer confirmed correction.
- Initial sync catches up from the export, including overlap. Routine runs reread
  a configurable recent window for delayed uploads and edits. A provisional
  14-day overlap is an engineering default, not a completeness guarantee; allow
  explicit older-range refresh and later a less frequent broader reconciliation.
- Persist successful batches and advance checkpoints only across durably handled
  data. Failed pages leave a partial run that can safely resume. Prevent concurrent
  runs for the same source account; retries must not duplicate activities.
- Use bounded retries/backoff and honor rate limits. Authentication failure shows
  reconnect-required; it does not retry passwords indefinitely or bypass controls.
- Absence from a response does not establish deletion. Handle explicit deletions
  separately; retain the provenance of decisions already made from earlier data.
- Record three distinct facts: last successful sync, observed activity dates and
  what source interval was successfully queried. None proves all real-world
  training was recorded. Empty/failed imports must not imply zero training.
- For a personal connector, authenticate interactively outside chat; store tokens
  privately outside Git. The app exposes only read operations even if the library
  supports writes. Review account compatibility and applicable terms before use.
- After a manual sync is reliable, schedule the same CLI job once daily on the
  existing host. It runs only while the host is available; catch up on the next
  run and keep Sync now available. Streamlit reruns do not own the scheduler.
  A later always-on host can run the same service. Official push delivery can
  replace polling if that access route is approved.

## Reconcile with recorded training

Suggest matches using date, activity and available quantities, then require a
confirmed link. Two same-day runs remain distinct. Linked measurements and
subjective feedback describe one performance; they must not be added twice.

Unresolved overlaps remain visible. Until resolved, show separately labelled
source totals rather than an inflated combined total. A Garmin import does not
automatically mark a calendar workout complete or satisfy weekly targets.

Add optional actual metrics/classification through the existing feedback path,
supporting direct completions as well as accepted-plan outcomes. Define one owner
and explicit precedence for each actual value; never copy prescribed kilometres
into actual distance just because the workout was marked completed.

## Delivery slices and checks

1. **Access experiment and shared contract.** Select the access route. With account
   access explicitly authorized, verify a bounded read, token reuse, pagination,
   provider identity and sample schema; keep samples private. Otherwise design
   and test the contract against synthetic data and the export format.
2. **Persistent history and initial import.** Add the narrow migration, reusable
   normalization and preview/apply CLI. Cover duplicate imports, revisions, units,
   local/UTC dates, missing IDs/metrics and preservation of application records.
3. **Incremental sync and status.** Add resumable fetching, overlapping refresh,
   safe credential handling, run logs, Sync now and daily scheduling. Demonstrate
   recovery after partial/network/authentication failures without duplicate rows.
4. **Reconciliation and history preview.** Persist confirmed links; expose actual
   metrics and unresolved cases. Compute trailing 7/28-day summaries and longest
   observed run with explicit cutoff/coverage. Test lineage copies, direct
   completion undo, two same-day activities, late edits and future exclusion.
5. **Planner integration.** Extend immutable snapshots with profile revision,
   selected history observations, link decisions, coverage and policy versions.
   New relevant facts stale pending proposals; identical syncs do not. Preserve
   accepted snapshots and distinguish retrospective corrected history from what
   was known when a plan was generated. Reuse this context for later consumers.

Then implement the provisional four-week outlook and conditional progression from
the existing multiweek specification. Automatic recurring requests, new training
rules and new ML models are separate changes.

For each slice use synthetic fixtures, focused/full regressions and disposable
PostgreSQL migration checks. Verify a bounded real read/import separately with
explicit scope; never treat mocked sync as proof of live account compatibility.
Completion means an activity synced to Garmin Connect reaches history without
another full export, reruns are safe, freshness is visible, and linking manual
feedback does not inflate measured volume or rewrite accepted plans.
