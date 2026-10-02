# Saved training profile — first implementation slice

Open **Training setup → Training profile and context → Edit training profile**.
Saving setup does not call an LLM, change workouts/targets, or apply recurring
templates to the calendar. This profile is **not yet consumed by AI proposals**;
the interface states that boundary explicitly.

## Included

- Average weekly running distance in km/week, for 28 inclusive dates ending on
  the chosen date. The default period ends yesterday. Zero means no running;
  blank or “Not sure / clear saved running estimate” means unknown. The saved
  estimate is explicitly self-reported, never device-measured. Old reports retain
  their original period; editing another field does not make them current.
- HYROX-equipped gym, standard gym, home/limited equipment, or unspecified.
  Optional unavailable-equipment exceptions; no inferred working weights.
- Optional experience, preferred/disliked/excluded movements, dance styles/demands,
  usual available weekdays and preferred session length. Unknown availability
  differs from explicitly selecting no days. Availability is a preference here,
  not a new calendar constraint.
- Weekly fixed commitment templates: name, weekday, typed activity, optional
  duration where supported, first/last eligible dates. Save one new template at a
  time; reopen to add another, edit, or remove. Templates are not actual workouts
  or dated requests. Their later application will need explicit preview/confirmation.
- Dated limitations with explicit clearance; review dates do not automatically
  remove them. Cleared limitations retain identity and dates.
- A read-only context preview gathering existing goals, targets, calendar inputs
  and recent recorded feedback. Imported activity history is explicitly unavailable
  in this slice; completion does not imply actual kilometres.

Goals, priorities, quantitative targets and deadlines remain in the existing goal
editor. Event-specific details and simpler goal labels are still follow-up work.
Legacy personal files are untouched: no automatic extraction/backfill of personal
facts or restrictions. Existing values can be reviewed and entered explicitly in
the new editor. No personal defaults are committed.

## Backend and migration

- `training_profile.py`: typed declarations and revision-checked read/save services.
  Callers own transactions. Expected revision zero means initial creation; stale
  creation/update fails rather than overwriting someone else's edit.
- `training_context.py`: read-only projection using existing services; no processing
  pipelines, model files, raw exports, database writes, or LLM calls.
- `ui/training_profile.py`: optional editor with a captured revision, explicit
  reload/cancel, and a context preview independent of chat.
- Migration `2d8e6f10a943` adds only `training_profile`, with a single-user identity,
  revision, validated JSON content and timestamps. No records are seeded. Downgrade
  refuses a populated profile table to avoid silent loss of setup data.

For a deployment not yet migrated, run `.venv/bin/alembic upgrade head`. The
profile panel reports unavailable storage without disabling the rest of Training.

## Verification

2026-10-01: 696 Python tests passed, including 39 profile/context/UI checks.
The disposable PostgreSQL run passed 217 checks and removed its synthetic database.
Migration `2d8e6f10a943` is applied locally; Alembic reports no schema drift.
No personal profile values were seeded and no paid model calls were made.
Browser save/reload/unknown/context checks passed in Berlin and Los Angeles.
The Tokyo run remains unverified: resetting the synthetic harness triggered a
missing week-picker session-state key before the profile form loaded. The browser
script therefore exits unsuccessfully; this is not a three-timezone pass. The
synthetic server was stopped after verification.

```bash
.venv/bin/python -m pytest tests/test_training_profile.py tests/test_training_profile_ui.py
.venv/bin/python scripts/check_calendar_planning_database.py
```

Browser checks: start the synthetic fixture with
`.venv/bin/streamlit run tests/fixtures/training_workspace_app.py --server.port 8766`,
then run `.venv/bin/python scripts/check_training_profile.py`. This checks profile
save/reload and clearing mileage in Berlin, Los Angeles and Tokyo browser contexts.
It requires the Chromium version installed by `.venv/bin/python -m playwright install chromium`.

The second command uses a separately named disposable local PostgreSQL database
and removes only that synthetic database afterward. Tests cover unknown/zero,
invalid values, date boundaries, JSON round trips, caller rollback, stale writes,
save/reload in a fresh UI session, explicit clearing, recurring-template isolation,
read-only context, additive migration and protected downgrade. They do not establish
live workout quality or a scientifically valid progression prescription.

Next: connect/reconcile actual history, extend immutable snapshots with the
authoritative profile/context, and then implement the reviewed composition and
multiweek policies. See [the implementation plan](training_context_multiweek_plan.md).
