# Actual activity import, optional linking, and adaptive planning — research proposal

Priority update (2026-10-09): the user now prioritizes an AI engineering portfolio
release using manual completion and optional details. Connections/import work is
deferred, not a prerequisite. See the proposed
[complete assistant v1 delivery plan](ai_engineering_delivery_plan.md)
for the evidence-first implementation sequence; the source research below remains reference.

Researched: 2026-10-09. Status: proposal for review, not approved implementation.
No account access, connector installation, imports, migrations, or runtime changes.
This updates the source-selection research in [the earlier history proposal](activity_history_sync_plan.md).
Existing workout policies and the [outlook architecture](training_outlook_plan.md) remain the foundation.

## Recommendation and correction

Build actual training history independently of the plan, then optional links,
date-range reports, and evaluated adaptation. Keep Streamlit for this milestone.
The user need not follow our prescriptions for real training to be useful.

My earlier recommendation to use Strava as the core AI history source omitted
material restrictions. The existing history proposal already warned about this;
the current primary sources confirm that the warning still applies.

Strava's June 2026 policy restricts AI use, including derived data and model
context (§5.3), analytics (§5.4), persistent retrieval stores (§5.5), and caching
beyond seven days (§6.2). The personal Strava MCP exception (§3.5) is a separate
route. Deletions and revocation also require cleanup. These conflict with our
intended durable history/AI pipeline; obtain written clarification before treating
REST ingestion as suitable. User-confirmed linking does not resolve these source
restrictions. [Current API policy](https://www.strava.com/legal/api_policy)

Recommended first source: original activity files obtained directly from Garmin
or the recording device, plus the existing Garmin export. Do not substitute a
Strava-API-derived file or a paraphrased metric and call it independent data.
Keep source permissions explicit. If automatic import is essential, evaluate a
direct Garmin connector separately rather than promising Strava-backed adaptation.

## What Strava technically exposes

The API offers activity lists, individual details, laps and streams. The table
describes technical availability, not permission for our intended downstream use.

| Data | Availability |
| --- | --- |
| Identity, sport, date, timezone, distance, elapsed/moving time, elevation, speed | Activity summaries |
| Heart rate and cadence | When recorded and exposed |
| Splits, laps, best efforts, calories, description | Detailed activity, where present |
| Time, distance, GPS, altitude, speed, HR, cadence, temperature, power sequences | Available streams; recording-dependent |

Source: [activity and stream reference](https://developers.strava.com/docs/reference/).

Missing sensor data must remain unknown. Manual Strava entries are user reports,
not device measurements. Do not assume access to sleep, all-day HRV, Body Battery,
training readiness, complete strength sets, or HYROX station execution from these
activity endpoints. Strength-set upload support does not establish read support;
the changelog also documents obscured activity start times, so precise matching
must tolerate unknown time. [Changelog](https://developers.strava.com/docs/changelog/)

For this project's normalized observations, store elapsed, moving and timer
durations independently. Retain elapsed-time pace as the existing canonical
measure; expose moving pace separately if useful. Whole-session pace does not
identify work-repetition pace or establish a race benchmark. Manual corrections
remain separate from original source observations.

## Access, cost, latency, and engineering effort

- **Account access:** OAuth consent; `activity:read` excludes Only You activities,
  while `activity:read_all` includes them. Request only needed read access and
  retain granted scopes. Localhost callbacks are supported. Access tokens expire
  after six hours and require refresh-token handling.
  [Authentication](https://developers.strava.com/docs/authentication/)
- **Cost:** a developer subscription is required; existing subscribers pay no
  additional Standard Tier API fee. Start with the owner's account and use the
  dashboard to expand to ten athletes; larger access requires review.
  [Developer FAQ](https://communityhub.strava.com/developers-knowledge-base-14/strava-api-faq-12906)
  The pricing page returned €9.99/month or €59.99/year during this research, but
  its extracted country selector was unspecified: verify the user's checkout
  rather than treating this as a guaranteed German price.
  [Pricing](https://www.strava.com/pricing)
- **Quotas:** default read limits are 100 requests/15 minutes and 1,000/day;
  overall limits are 200/15 minutes and 2,000/day. The documented ten-athlete
  upgrade doubles these. Read actual dashboard/response limits, handle 429s and
  persist retry state. [Rate limits](https://developers.strava.com/docs/rate-limits/)
- **Speed:** fetching a short recent list should be light, but no live latency
  was measured. Engineering estimate: seconds to tens of seconds for a small
  sync under normal conditions, with errors/rate limits making it longer.
  Once fetched, the picker should query local data instead of waiting on the
  provider. Detailed history can take substantially longer.
- **Request budget illustration:** at the list endpoint's default 30 entries per
  page, 90 activities need three data pages plus a possible empty termination
  page. Fetching one detail and one combined-stream response for each adds 180
  requests. Thus start with summaries and fetch detail only when needed, rather
  than downloading all streams. This is request arithmetic, not a benchmark or
  authorization to archive API responses.
- **Automatic updates:** webhooks notify activity creation/deletion and selected
  changes; they send IDs rather than complete workouts. A reachable callback
  must acknowledge within two seconds; process fetching outside the callback.
  Not every metric edit produces a notification. Start with Sync now, then add
  webhooks and bounded reconciliation if the chosen provider supports them.
  [Webhooks](https://developers.strava.com/docs/webhooks/)

OAuth plus listing is a small integration. Reliable ingestion, correction,
deduplication, linking and evaluation are the substantial work. No new hosting is
needed for a local file importer; hosted callbacks, storage and later optional
model calls have separate costs. No paid model call is needed to normalize data,
link an activity, calculate a report or apply a deterministic adaptation policy.

## Source options

| Route | Assessment for this project |
| --- | --- |
| Direct Garmin/device files and existing export | Recommended initial route; user uploads files instead of typing measurements. Not automatic, but independent of Strava REST access. |
| Official Garmin Activity API | Supported OAuth and push/pull activity delivery, but approval and business eligibility are obstacles for a personal portfolio project. |
| Unofficial personal Garmin connector | Possible automation experiment on the user's own account; not an official integration or a promised public-app solution. |
| Strava REST | Good technical activity access; do not make it the adaptive/AI data authority without provider clarification covering this actual use. |
| Strava personal MCP | A separate personal exploration option; not a replacement design for this application's persistent multi-user history. |

Garmin supports original activity exports, commonly FIT, and bulk activity CSVs.
FIT includes session/lap/record data suitable for progressive detail extraction.
[Export instructions](https://support.garmin.com/en-GB/?faq=2gAni4SRVe9gYo1UDT9d37),
[FIT activity structure](https://developer.garmin.com/fit/articles/file-types/activity.html).

Garmin documents no general licensing/maintenance fee for its business-only
developer program, with possible fees for some metrics; eligibility is not assured.
[Program FAQ](https://developer.garmin.com/gc-developer-program/program-faq/),
[Activity API](https://developer.garmin.com/gc-developer-program/activity-api/).

The unofficial `python-garminconnect` project documents login/MFA, reusable tokens
and activity access. It can break when Garmin changes its services; live access
and appropriate use need a separate bounded decision. Do not collect other users'
Garmin passwords or silently install it in this slice.
[Project documentation](https://github.com/cyberjunky/python-garminconnect)

## User workflow

This workflow applies to a source whose data we may retain and use for the intended
features. If Strava grants appropriate access, its adapter can use the same UX.

1. **Bring activities into the app.** Initially upload original files or import
   a chosen export window. Later connect an approved source and use Sync now.
   Imported records appear as actual activity cards, without creating fake plans.
2. **Complete workout → Choose recorded activity.** Show nearby same-sport
   candidates with date, distance, time and source. Broaden the date filter when
   needed. Manual completion stays available if nothing was recorded.
3. **Confirm the relationship.** Select Completed or Changed, with optional
   existing feeling/reason feedback. Choosing an activity never proves every
   prescribed interval, exercise or pace was followed.
4. **Training outside the plan stays useful.** It appears automatically in
   actual history. Linking is optional and answers which prescription it fulfils,
   not whether training occurred. Do not require an inbox decision on every
   imported activity before it can be included in source-specific totals.
5. **Resolve exceptions only.** Ask about duplicate-looking manual/imported
   records, ambiguous sport types, or a conflicting link. No silent date-based
   merge, double completion, or invented skipped status for an untouched plan.
6. **Review an updated plan.** Offer a compact explanation and changes to future
   sessions. Accept or keep the current plan; syncing never accepts a revision.

Example: a planned 6 km interval session is replaced by an actual 8 km easy run.
Record 8 km of actual running once, retain the original prescription, and let the
user mark the relationship Changed. Without a link, the 8 km still contributes
to history; the interval workout remains unresolved rather than automatically
completed or skipped. The user may instead be following another training plan.

## Reuse and minimum architecture

Repository inspection confirms the reusable pieces, and the missing connection:

- `athlete_state.py` already separates actual metrics, prescribed context,
  provenance and unknowns, but has no imported-activity source today.
- `training_feedback.py` / `SessionOutcome` own completion and feelings through
  session lineage; the current row has actual duration but no imported activity
  relation or measured-distance field. Do not overload notes to add these.
- `calendar_completion.py` owns direct confirmations; linking must support those
  as well as accepted plan outcomes.
- `plan_workflow.py`, `running_outlook_service.py`, `hybrid_outlook.py` and
  `planning_lifecycle.py` already provide generation and acceptance boundaries.
- `reports.py` currently requires processed CSV/model artifacts. Add a narrow
  history-backed date-range report path without making it require model files.
- `scripts/build_clean_tables.py` contains export conversions; extract pure
  normalization. The old FIT script's fuzzy matching and default-to-continuous
  classification must not become authoritative identity or workout classification.

Proposed flow:

```text
Permitted source → normalization → actual history → optional confirmed plan link
                                         ↓
                              factual exposure projection
                               ↙                     ↘
                       date-range reports       athlete state
                                                      ↓
                                         adaptation decision + reasons
                                                      ↓
                                         existing builders/validators
                                                      ↓
                                             review → acceptance
```

Use a few ordinary PostgreSQL tables, not a new infrastructure stack:

- **Activity and revisions:** provider/account/activity identity, nullable
  measurements in explicit units, sport, source local date, UTC time when known,
  observation time, normalization version, raw-file reference/hash and current
  revision. Distinguish device observations, provider estimates and manual values.
- **Import run:** selected range, coverage, success/partial/failure, counts and
  last successful checkpoint. Reimports are idempotent; interrupted imports resume.
- **Confirmed link:** activity identity to existing logical session lineage or
  direct calendar completion, with change/unlink history. Begin with one activity
  per workout and one workout per activity. Split recordings remain separate
  until explicit multi-part grouping is added; never sum them by guesswork.

One factual exposure owns each actual training event. Linking merges its display
and counting with existing completion/feedback; it does not add another exposure.
Undoing a link retains the actual activity. Reject linking to two plan versions
or unrelated workouts concurrently. Explicit cross-source identity can reconcile
the same recording; date/distance similarity only suggests a duplicate.
Pending ambiguous overlaps show separate source totals or excluded quantities,
not a falsely precise combined total.

Keep imports separate from generation. Freeze exact source revisions, decisions
and calculation versions when a proposal is built. Relevant corrections invalidate
pending proposals; no-op syncs do not. Preserve accepted history subject to source
retention obligations. Store secrets privately and sanitize errors/logs. If a
connector is added, use OAuth state validation, single-use callback handling and
serialized token refresh; UI reruns must not repeat imports or token exchanges.

## Adaptation and reports

The first adaptation is an explainable policy, not a newly trained fitness model.
It can react to actual workload, available dates, recovery and user feedback using
the existing builders. Specific dose/pace thresholds require a separate policy
review; this proposal does not approve new numerical progression rules.

- Distinguish actual exposure from adherence. Choosing another workout is not
  evidence of poor recovery or lost fitness; ask for a reason only when useful.
- Show self-reported and observed baselines side by side. Sparse logs do not prove
  a low training baseline; zero imported workouts does not prove a rest week.
- Preserve explicit targets and commitments. Explain when evidence suggests a
  change and ask for acceptance, rather than silently changing saved preferences.
- Keep capability, prescribed pace and exposure at pace separate. More mileage
  or faster whole-run pace alone does not justify a faster benchmark.
- Future revisions should remain useful even with no links and no followed plan.
  Defer new ML training until observations, target definition and temporal
  evaluation justify it. The existing exploratory model remains a weak signal.

Ad hoc reports should initially allow date range and sport selection, with actual
volume/frequency/duration, longest observed run, consistent pace summaries and
HR where available. Compare planned versus actual only when explicit links exist.
Unlinked planned work is unknown adherence, not a miss. Show source coverage and
separate treadmill/trail/interval contexts before interpreting trends. Build
charts and calculations first; optional AI narrative follows only for permitted
data and must not turn correlation into a causal claim.

## Delivery order and acceptance

1. **Source decision and shared actual history.** Direct-file/export adapter,
   minimal schema, units/provenance/coverage, and import preview/apply. A repeated
   import creates no duplicate; corrections retain history. No connector required.
2. **Activities in Training and completion picker.** Actual cards, optional
   confirmed links, Changed/manual alternatives, undo and duplicate exceptions.
   Two same-day runs remain distinct; a linked run counts once across revisions.
3. **Date-range reports and state integration.** Use the same factual query for
   reports and athlete state. Include unplanned training, freeze source revisions,
   and handle missing data and stale drafts. Preserve the existing Insights path.
4. **Evaluated adaptive proposals.** Generate only future changes; show reasons,
   retain protected work, and accept through existing lifecycle. Compare against
   unchanged-plan and existing-policy baselines using frozen synthetic scenarios
   and permitted historical replay. Test missed/replaced work, another external
   plan, low recovery, new commitments, partial history and late corrections.
5. **Automate the chosen permitted source.** Bounded read-only live experiment,
   incremental catch-up, retries and sync status; schedule or webhooks later.
   This can move earlier if automation is essential and access is resolved.

Tests should cover source units, unknown versus zero, elapsed versus moving pace,
midnight/DST/hidden times, partial imports, duplicates, concurrent linking, lineage,
unlinking, source deletions, stale snapshots and rollback. Temporal replay must use
only information available at its cutoff, including when corrections arrived.
Report technical success separately from evidence of improved athletic outcomes.
Use synthetic public demos; personal records and tokens stay untracked.

For portfolio value, demonstrate a reproducible loop from observations to an
explained, validated proposal, with measured failure recovery and evaluation.
That remains valuable while workout prescriptions are refined and does not
require moving to React or claiming a learned adaptive model prematurely.

## If Strava is still the preferred source

Before implementation, resolve whether this registered application may retain
activity history, calculate per-user reports, join activities to prescriptions,
drive deterministic adaptation, and supply derived features to ML/LLM consumers.
Ask Strava for a written answer covering retention and downstream use, not merely
permission to call activity endpoints. No message has been sent and no developer
subscription should be purchased on the assumption this architecture is allowed.

The immediate implementation recommendation is **actual history + optional linking
from direct original files**, with the data-source adapter replaceable later.
