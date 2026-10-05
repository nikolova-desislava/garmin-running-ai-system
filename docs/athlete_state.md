# Shared planning foundation

Stage 1 of the approved [rolling training outlook](training_outlook_plan.md) added a
typed, read-only athlete-state projection and minimal outlook contracts. That bounded
stage did not alter generation, prompts, accepted plans, database tables or reports.
Stage 3 now consumes the projection through a separately created outlook revision;
the state builder itself remains read only.

## State contract and time boundaries

`garmin_training/athlete_state.py` defines `AthleteStateSnapshot` schema version 1
and derivation version `athlete-state-v1`. The snapshot records:

- one explicit factual cutoff date;
- a trailing 28-day inclusive local-calendar window for saved completion facts;
- a trailing 14-day inclusive UTC-calendar window for recovery check-ins;
- the selected outlook's local-date commitment window;
- current profile and goal revisions, source IDs, dated declarations, capability
  observations, actual exposure, recovery, future commitments, coverage statements,
  missing-data indicators and conflicts.

This is a projection of current records with dated observations through the cutoff,
not a reconstruction of the database as it looked in the past. Current profile and
goal revisions are labelled accordingly. A profile observation dated after the
cutoff is excluded and reported. Workout dates remain local calendar dates; recovery
timestamps are preserved in UTC and selected using UTC day boundaries.

Missing rows never become zero. An explicit self-reported zero remains a declaration
with its profile revision and observation period. Manual completion coverage is
always partial because no imported Garmin history adapter is connected.

## Authority and reconciliation

The projection keeps four kinds of information separate:

| Information | Representation |
| --- | --- |
| Self-reported starting point | `DeclaredObservation`, including exact 28-day mileage period where stored |
| Capability evidence | Dated actual/estimated benchmark; future goal targets remain goals |
| Completed training | `SessionExposure` with only explicit actual/perceived metrics |
| Future work | Requested, accepted or recurring `FutureCommitment` with prescribed context |

Completed outcomes use their stable outcome identity and session lineage. Direct
calendar completions use the calendar-request identity. When a completed outcome is
explicitly linked to that request, the outcome is authoritative and the request is
not emitted again. If legacy data contains multiple performed outcomes for one
explicit request or lineage, the deepest/latest lineage record is projected and a
`duplicate_performed_lineage` conflict is exposed. No date/name/type similarity is
used for reconciliation.

For a completed prescription, the session type may identify what the user confirmed
completing, while prescribed intensity, duration and distance stay in
`prescribed_context`. Actual distance, lifting sets and embedded HYROX running remain
unknown because current outcome storage does not collect them. A modified workout's
actual activity type also remains unknown. Skipped and moved attempts create no
exposure.

Dated requests and accepted sessions are reconciled through `calendar_request_id`.
Accepted copies are deduplicated by request or lineage. Recurring templates are
projected without creating records; an existing occurrence ledger/request link adds
template provenance to the dated commitment, and deleted or overridden occurrences
are not recreated by the projection.

## Outlook foundation and preview

`garmin_training/training_outlook.py` defines:

- `RollingPlanningHorizon`: exactly four contiguous detailed Monday–Sunday weeks, with
  Week 1 actionable and Weeks 2–4 provisional. Its semantics explicitly say this is
  a rolling outlook, not a physiological block.
- `OutlookRevisionReference`: outlook series identity, revision identity/number and
  parent revision identity.
- `TrainingOutlookRevision`: the minimal immutable contract tying a horizon to the
  frozen `AthleteStateSnapshot` that informed it.

These objects have JSON round-trip tests. `running_outlook_service.py` now persists a
frozen `TrainingOutlookRevision` and builds its running trajectory; it does not turn
the state projection into a mutable source-of-truth table. The Training profile/context
panel still labels the state and policy as a setup preview and keeps it distinct from
the exact saved outlook revision used by weekly planner snapshot v4.

## Verification and next stage

Synthetic tests cover JSON round trips, explicit zero versus unknown, current
benchmark versus future goal, prescribed versus actual quantities, direct/linked
completion reconciliation, superseded-session lineage, conflicting legacy lineage,
modified/skipped behavior, UTC recovery cutoffs, future-observation exclusion,
future accepted/requested/recurring commitments, stable repeated reads and protection
against flush/commit. The path requires no Garmin files, model artifacts or model
calls.

Verification on 2026-10-04: all **799 Python tests passed**. The disposable local
PostgreSQL run passed **312 tests** against metadata-created and migrated schemas and
removed its synthetic database. No paid model call or application-record write was
made. The repository PostgreSQL service was returned to its prior stopped state.

Stage 2 added the minimal running trajectory representation, purposeful template
catalog and versioned benchmark-to-pace/RPE preview. Stage 3 now freezes this
projection inside persisted outlook revisions and feeds only the actionable Week 1
running intentions into the weekly planner. See
[the running outlook implementation](running_outlook.md).
