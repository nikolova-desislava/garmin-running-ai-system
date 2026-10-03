# Recurring classes on the calendar

Recurring commitments in **Training setup → Training profile and context** now
create ordinary dated calendar requests. Save a class with its name, weekday,
activity, optional duration and first/last eligible dates. Saving applies it to the
selected current/future week; opening another current/future Training week or
starting plan generation applies that week's occurrences before loading inputs.

The class counts toward its existing activity-category target. A Friday dance
class accounts for one dance day; it does not raise your weekly target or create
an additional AI-scheduled dance day when the target is already satisfied. Existing
conflict validation reports incompatible targets before a paid generation call.
The class name survives calendar rendering and AI proposal assembly.

## Series changes and exceptions

- Reopening/reloading/generating does not duplicate the same template/week.
- Edit or move a calendar card to change only that occurrence. Delete workout skips
  the occurrence permanently; reopening the week does not recreate it. For an
  accepted workout this uses the existing versioned manual-edit/delete lifecycle.
- Edit the recurring template to update future untouched requests, including weeks
  already opened. Remove the template to remove those future untouched requests.
- Accepted, completed, past and individually edited occurrences retain their saved
  values. A notice explains when a template change leaves a past/completed/accepted
  card intact. Change an accepted occurrence explicitly on its calendar card.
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
