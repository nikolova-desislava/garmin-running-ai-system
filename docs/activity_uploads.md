# Garmin uploads and Reports

The React Reports tab accepts the full Garmin account-export ZIP, ZIPs of original
activities, and individual FIT files (multiple file selection is supported). Plan
has a shortcut to the same screen.

Open **Import files**, choose or drop files, review the preview, then select **Import activities**. Nothing
is saved before this action. Cancel discards the preview. Previews expire after an
hour or a server restart. Once saved, the Training Overview refreshes immediately.
Use period and sport filters to inspect the results.

## Setup

Install `requirements-core.txt` (now includes `fitdecode==0.11.0`), back up the
existing database, and run `alembic upgrade head`. Build the frontend with
`npm run build` in `frontend/`, then restart `python -m garmin_training.web_api`.
The demo also supports imports, but its database disappears on server restart.

## First-version behavior

- Full exports use `*_summarizedActivities.json`. Embedded FIT originals are not
  counted again. FIT-only ZIPs, including nested archives, use the FIT decoder.
- Garmin export distances are converted from centimetres to metres and times
  from milliseconds to seconds. FIT session fields already use metres/seconds.
- Missing metrics remain unknown. Elapsed, timer and moving durations stay
  separate; displayed pace uses elapsed duration, including pauses.
- Dates use recorded local time when available, otherwise UTC, visibly labelled
  on the date. No current laptop timezone is assigned to historical recordings.
- Stable Garmin IDs or FIT recording IDs/hashes prevent repeated imports.
  Existing IDs are skipped, not overwritten; correction/replacement is a later
  feature. Files with different IDs but exactly matching start timestamps are
  flagged as possible overlaps and skipped unless explicitly kept as distinct.
  This is a conservative check, not comprehensive duplicate detection.
- Activities in the same upload are checked against one another. Acceptance
  checks again against saved records, including other files just imported.
- Each file is saved in its own transaction. If a multi-file import fails partway,
  completed files remain saved and unprocessed previews remain available.
- Saved history is independent of planned workouts and manual completion. This
  screen's totals use imported activities only; imports do not complete workouts,
  change planning baselines, or replan training.
- The database keeps normalized activity summaries and an import log. Original
  uploads are temporary and discarded after parsing; keep your Garmin export
  locally for future lap, stream and wellness imports. No uploaded data is sent
  to a model or third-party service.
- Sleep/wellness, GPS streams, laps, strength sets, charts, AI narratives and
  reconciliation with manual completions are outside this first slice.

Limits: 2 GB per upload, 128 MB per activity/summary member, 4 GB expanded per
archive pass, 100,000 activities and archive entries, and three nested ZIP levels.
ZIP paths are read directly, never extracted to disk. FIT CRC errors are reported.
Malformed individual records/files are skipped with warnings when other usable
activities exist. Rejected/empty previews save nothing.

Verification: `python -m pytest tests/test_activity_import.py tests/test_web_api.py`.
Uses synthetic exports, actual generated FIT bytes and a disposable SQLite database;
no personal export or application database is needed. The full suite is deferred
until the next release as requested.

2026-11-04: all 15 focused checks passed, including schema/model agreement and
downgrade protection. The production React build and dependency check passed.
An in-app browser check exercised ZIP selection, preview, acceptance, refreshed
totals, the date-filter empty state, and the Plan shortcut. Only synthetic data
and a temporary demo database were used; the real Garmin export and persistent
application database have not been imported/migrated in this pass.

## Training Overview

The Reports page opens with the last four complete Monday–Sunday weeks in the
Europe/Sofia calendar. This week, this month and custom ranges are available.
Cards show sessions, recorded timer duration, running kilometres and active days.
A single non-running sport replaces running kilometres with average known timer
duration. All running includes supported running subtypes.

Comparisons use the immediately preceding equal-length period and the same sport
filter. A period without prior recordings has no comparison baseline. Time and
distance comparisons require complete relevant measurements in both periods.
Coverage counts remain visible; saved history is not assumed to be complete.

Weekly bars switch between timer duration, sessions and running distance. Empty
weeks remain visible and boundary weeks are labelled partial. The sport table
shows share of known timer duration. Search and sorting affect only the activity
list, which displays 20 rows per page; summaries use the full selected period.
Activity pace continues to use elapsed duration including pauses, clearly labelled.
The short recap is calculated from saved records and makes no model calls.

The overview automatically syncs activity summaries from Garmin when opened or
when its date range changes, using GARMIN_PERSONAL_API_KEY from the server's local
.env. It fetches all sports for the selected period plus the equal-length previous
period. A successful covering sync is reused for 15 minutes; Sync from Garmin
forces a refresh. The last successful sync and fetched date range are displayed.
Demo mode never connects to the real account.

The API's metre/second fields are normalized separately from export units.
Pagination is bounded at 10,000 activities; incomplete or failed fetches save
nothing. A successful fetch is saved in one transaction. Existing Garmin IDs are
updated, repeated IDs are not duplicated, and possible overlaps with differently
identified recordings are skipped and counted. Sync does not delete saved records
when Garmin removes an activity; deletion reconciliation is a later feature.
Keys and tokens stay server-side and are never stored in the activity database.
File imports remain available in a collapsed section.

Validation: all 18 focused overview/import/API checks passed, production frontend
build passed, and Chrome checks passed at desktop and 390px phone widths using
synthetic data (filters, chart metrics, search/sort, import access, invalid dates
and empty states).

Garmin sync validation: 25 focused sync/overview/import/API checks passed. A live
read through temporary storage returned 47 activities across the selected and
comparison periods on 9 November 2026; repeat access used the successful sync cache.

## Individual run details

Select a running activity's name in Recorded activities to open its detail view.
The first visit downloads its original Garmin FIT recording and saves decoded
measurements in the separate run_details table. Apply `alembic upgrade head`
when updating an existing installation. Summary sync continues to use lightweight
activity summaries; changes to a summary invalidate that run's detail cache.
Refresh run from Garmin explicitly reloads edited originals.

The view includes distance, timer and elapsed duration, selectable average pace,
average/maximum HR, elevation gain/loss, aligned pace/HR/elevation charts, and an
expandable cadence chart. Axes switch between distance and elapsed time; a shared
pointer/keyboard slider selects the same measurement across charts. Cadence is
converted from FIT running cycles to both-foot steps per minute. Pace comes from
recorded speed, with gaps for zero/missing speed. Missing samples and recording
gaps longer than 60 seconds break chart lines; chart sampling retains local extrema.
Negative altitude is valid. Summary and lap timing are explicitly labelled.

Pace and heart rate default to a focused vertical range based on the run's typical
measurements, weighted by recording time. Brief extremes are clamped visually and
marked in amber at the chart edges; selecting a marker or moving the shared cursor
shows the original value. Each chart has a Full range toggle. Sustained variation
widens the focused range, and a dashed line shows the recorded run average when it
falls within view. No measurements or summary statistics are changed.

Recorded laps retain Garmin's distances, timer/elapsed durations, HR and ascent.
Calculated kilometre splits use interpolated cumulative-distance crossings and
elapsed time, including pauses, with the last partial kilometre labelled. Splits
are withheld for missing/reset distance, late-starting records, or gaps over 60
seconds. The unsampled finish is never extrapolated. Calculated split HR is
trapezoid/time-weighted and requires 90% temporal coverage; max HR and ascent are
not estimated for those splits. Run detail views contain no factual recap or AI
commentary. The existing period recap in Training Overview is unchanged.

Only a single-session running FIT is currently supported. A Garmin activity ID is
required for download; FIT-only imports without one display an explanatory error.
ZIP contents are read in memory, without extracting supplied filenames. Original
ZIP/FIT bytes are not retained. Download/parse failure leaves an existing cache
intact. Demo mode can display seeded cache records but cannot download private data.

Validation: 31 focused checks passed, production build passed, and desktop/mobile
browser checks covered run navigation, axes, keyboard exploration, cadence, split
modes, cache reuse, refresh and failure recovery. One real run decoded into 554
samples and 15 laps; its recording gaps correctly prevented calculated splits.
