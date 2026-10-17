# Recurring classes on the calendar

Recurring commitments create ordinary dated calendar requests. The guided plan
can save typed runs, Strength/HYROX sessions, or a named `Other` activity with its
weekday and relevant optional details. Saving applies it to the
selected current/future week; opening another current/future Training week or
starting plan generation applies that week's occurrences before loading inputs.

An Other commitment counts toward the existing external workload context. A
Friday class does not invent a dance category or create an additional AI-scheduled
dance day. Existing conflict validation reports incompatible targets before a
paid generation call.
The class name survives calendar rendering and AI proposal assembly.

## Series changes and exceptions

- Reopening/reloading/generating does not duplicate the same template/week.
- Edit or move a calendar card to change only that occurrence. Delete workout skips
  the occurrence permanently; reopening the week does not recreate it. For an
  accepted workout this uses the existing versioned manual-edit/delete lifecycle.
- Edit the recurring template to update future untouched requests, including weeks
  already opened. Accepted occurrences keep their reviewed prescription when the
  template is edited; change those explicitly on their calendar card.
- Removing the series removes every future, uncompleted, untouched occurrence. If
  an occurrence is already in an accepted plan, removal creates a new accepted plan
  version without that workout while retaining the old version as history.
- Completed, past and individually edited occurrences remain protected. A notice
  explains any occurrence that could not follow the series change/removal.
- No past weeks are backfilled. A class earlier in the current week is a scheduled
  commitment, not an attendance fact: mark it completed if attended, or delete it.
  Actual kilometres, effort and duration are never inferred from recurrence.
- Existing manually entered workouts are not matched by name/date. They remain
  independent; delete a duplicate manually if the same class was entered separately.
- Goals, weekly targets, strength composition and numerical running paces are unchanged.
  Skipping a class does not reduce a numeric weekly target; change that target too
  if you want fewer activity days rather than another session elsewhere in the week.

## Implementation

`recurring_calendar.py` is the transactional write service. UI/generation call it
before read-only workspace/snapshot services. Profile save and occurrence changes
share one transaction. The profile row serializes materialization; a composite
primary key enforces one occurrence per template/week. A nullable unique request
link and durable exception flag preserve skips and moves after request deletion.
Manual request services mark exceptions, including calls from accepted-workout edits.
Series removal reuses the same versioned accepted-workout deletion service; it does
not mutate an accepted plan row in place.
Recurring names join into the frozen snapshot; ordinary request IDs/date/details
continue to drive counting, acceptance checks and stale-draft detection.

Migration `4fa81c6d205b` adds only `recurring_calendar_occurrences`; it neither
creates workouts nor infers historical completion. Downgrade refuses to discard
populated occurrence history. Apply with `.venv/bin/alembic upgrade head`.

Verification uses synthetic SQLite/PostgreSQL data and schema-validated model doubles;
no live workout-quality or scientific-policy claim is made.

2026-10-03: all **793 Python tests** and **306 disposable PostgreSQL checks** passed; the synthetic database was
removed. Migration `4fa81c6d205b` is applied locally and `alembic check` reports no
schema drift. No application workout/completion records were seeded or rewritten,
and no paid model calls were made.

`scripts/check_recurring_calendar.py` passed in Chromium for Europe/Berlin,
America/Los_Angeles and Asia/Tokyo. It verifies the Friday card, persistence without
duplicates, a durable skipped occurrence, the next week's occurrence and series
removal. Run it against `tests/fixtures/training_workspace_app.py` on port 8766;
the fixture uses disposable SQLite and blocks live model/application-DB access.
An explicit synthetic-reset marker prevents racing the harness reset with tab clicks.
