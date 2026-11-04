# Garmin uploads and Reports

The React Reports tab accepts the full Garmin account-export ZIP, ZIPs of original
activities, and individual FIT files (multiple file selection is supported). Plan
has a shortcut to the same screen.

Choose or drop files, review the preview, then select **Import activities**. Nothing
is saved before this action. Cancel discards the preview. Previews expire after an
hour or a server restart. Once saved, history and basic totals refresh immediately.
Use date and activity filters to inspect the results; larger reports come next.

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
