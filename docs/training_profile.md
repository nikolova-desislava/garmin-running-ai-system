# Saved training profile and planner integration

Open **Training setup → Training profile and context → Edit training profile**.
Saving setup does not call an LLM or change weekly targets/accepted workouts.
Recurring classes now populate the calendar and update future untouched requests;
see [recurring calendar behavior](recurring_calendar.md). Generation, whole-draft revision and selected-session
revision now consume the saved self-reported profile. The preview uses the same
personal-context builder. Saving changes makes older proposals require regeneration;
accepted workouts and their historical snapshots stay unchanged.

## Planner integration (2026-10-02)

- The existing PostgreSQL JSON record remains the only editable profile store.
  New optional fields load as unknown in old profiles; no database migration,
  record backfill or imported history is required.
- Added usual recent runs/week and period end, longest recent run and date, and
  one optional 5K/10K/half-marathon/marathon benchmark with elapsed time, actual
  result versus current estimate, and date. These are self-reported starting
  points, not goals or verified capacity. Numerical training-pace conversion and
  progression policies are not enabled. The UI offers explicit clearing controls.
- `planning_profile.py` creates a frozen personal-context projection: saved answers,
  revision, dated findings, known exercise/equipment checks and legacy fallback.
  Generation reads this small profile alongside existing calendar/feedback inputs;
  it never imports Garmin data, computes historical aggregates or adds an LLM call.
- Snapshot version 3 stores that context. Profile or active fallback-file changes
  invalidate pending proposals at revision, save and acceptance. Earlier snapshots
  remain readable but require regeneration; they are never retroactively rewritten.
- Exclusions matching catalog names/IDs or movement-pattern IDs are mapped
  deterministically. Unknown exclusions prompt clarification before a model call.
  Known station requirements and explicitly named unavailable equipment are checked
  in generated exercise names. This is not semantic validation of arbitrary prose,
  all possible exercise aliases, medical limitations or equipment alternatives.
  Unchanged protected work and unrelated sessions in a targeted revision are retained.
- The general exercise guide no longer independently reloads personal YAML.
  General catalogs, evidence references and existing training rules remain.
- The full performance report is removed only from planner inputs. Report generation,
  files, charts, display and download in Insights are unchanged.

### Preserving legacy preferences

The old Markdown/YAML sources are **not automatically retired or deleted**.
Until reviewed, their complete text remains labelled fallback in the frozen
personal context; saved answers override conflicts. Current goals, fixed inputs,
weekly counts and Rest/Recovery definitions override legacy scheduling guidance.

Use **Review legacy preferences before switching sources** in the profile editor.
Preserve useful values in the structured fields or **Additional preferences and
constraints**. Conditional treadmill preferences, spacing and preferred session
composition can remain explicit notes rather than being guessed into new rules.
Only selecting **Use saved profile only — I have preserved the relevant legacy
preferences** and saving disables that fallback. Unchecking it restores fallback.
Merely saving a profile does not assert that legacy information has been migrated.
No personal values were seeded or migrated during implementation.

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
  time; reopen to add another, edit, or remove. Templates produce linked dated
  calendar requests when saving or opening current/future weeks. They never imply completion.
- Dated limitations with explicit clearance; review dates do not automatically
  remove them. Cleared limitations retain identity and dates.
- A read-only context preview gathering existing goals, targets, calendar inputs
  and recent recorded feedback. It now also shows the source-qualified
  `AthleteStateSnapshot`, four-week horizon and running-policy preview,
  including current benchmark pace bands paired with RPE or an explicit unknown/stale
  message. This setup view remains a preview rather than the weekly planner snapshot.
  Creating a four-week outlook separately freezes the state used for the outlook;
  weekly snapshot v4 then references its exact revision and actionable sessions.
  Imported activity history remains explicitly unavailable; completion does not
  imply actual kilometres.

Goals, priorities, quantitative targets and deadlines remain in the existing goal
editor. Event-specific details and simpler goal labels are still follow-up work.
Legacy personal files are untouched: review and migration are explicit as described
above. No personal defaults are committed.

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

2026-10-02 integration: all **770 Python tests passed**. The disposable PostgreSQL
run passed **284 checks** and removed its synthetic database. New regressions cover
older profile JSON, optional baseline validation/clearing, explicit legacy review,
generation and both revision paths, immutable accepted snapshots, stale drafts,
constraint checks, and keeping reports independent of planning. Model responses
were test doubles; this does not establish live generated-workout quality.
No new migration, application-record writes or paid model calls were needed.
Chromium passed baseline/benchmark/legacy-review save, reload, clear and context
checks in Berlin, Los Angeles and Tokyo, including recorded recovery context.
The harness uses keyboard controls for Streamlit's styled checkbox/popover controls;
the synthetic fixture excludes personal legacy files and blocks live model calls.

In a synthetic SQLite check, 25 full snapshot loads had a median of about 40 ms
with a small saved profile (1,834 characters of personal context). This measures
local input preparation only, not PostgreSQL or model latency; no historical
processing or extra model call occurs in this path.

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
baseline/benchmark/review save, reload and clearing in Berlin, Los Angeles and Tokyo.
It requires the Chromium version installed by `.venv/bin/python -m playwright install chromium`.

The second command uses a separately named disposable local PostgreSQL database
and removes only that synthetic database afterward. Tests cover unknown/zero,
invalid values, date boundaries, JSON round trips, caller rollback, stale writes,
save/reload in a fresh UI session, explicit clearing, recurring-template isolation,
read-only context, additive migration and protected downgrade. They do not establish
live workout quality or a scientifically valid progression prescription.

Next: reviewed, bounded running volume/pace decisions, then evaluated adaptation.
Imported history is optional supporting work. See the current
[focused implementation plan](user_first_adaptive_planning.md).
