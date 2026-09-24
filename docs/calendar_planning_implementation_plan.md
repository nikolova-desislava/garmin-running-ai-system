# Calendar Planning Implementation Plan

Status: Training shows one calendar of workouts with immediate manual saves and direct completion. Requested/Accepted distinctions remain internal; only AI proposals need acceptance. Calendar-aware proposals retain input snapshots and must pass fixed-field/day-count checks before storage and acceptance. Training remains the first Streamlit tab, with Insights and Assistant separate. FastAPI, persisted day policies and deterministic training-load/spacing evaluation remain pending.

Frontend direction was revised after discussion: validate the workflow with a small Streamlit interface first, add FastAPI, and reconsider React once interface limitations justify it. The original React stage below is deferred, not an immediate migration commitment.

## Confirmed requirements

- Plan by calendar date only. Do not introduce start-time controls, hourly availability, or time-of-day scheduling in this milestone.
- Allow the user to leave the entire week automatic, fix selected workout details, or specify all workouts.
- Running choices: optional easy, long, intervals, or tempo subtype; optional total distance and target intensity.
- Strength choices: optional upper body, lower body, HYROX, or full body subtype; optional duration and target intensity. Dance has optional duration/intensity; other activities require a short description and permit duration/intensity.
- For run, strength, and dance, choosing the activity type and date is sufficient. Leave unspecified details null for the future planner to propose under constraints; supplied values remain fixed inputs.
- Add numeric weekly controls for running, strength, dance, and recovery days.
- Keep weekly free-text notes short and optional. Use code and typed data for selections, counts, locking, and validation.
- Preserve accepted plan versions, completed/modified prescriptions, and workout feedback.
- Display a Monday–Sunday calendar with dated workout cards, click-to-add/edit, week switching, and drag-and-drop request moves. Training is the first tab, with the tested `streamlit-calendar==1.4.0` and `streamlit==1.64.0` pinned in runtime requirements.
- Account for a future polished frontend and mobile use. Google Calendar remains a later integration.

## Recommended decisions

These are implementation recommendations, not additional user requirements.

- Build weekly targets together with calendar inputs; they are inputs to scheduling, not a Google Calendar feature.
- Use calendar weeks, Monday through Sunday, for the new editor. Preserve existing historical plan windows without relabeling them. Make overlapping active-plan windows explicit during transition.
- Define the controls consistently as distinct activity days: Run days, Strength/HYROX days, Dance days, and Recovery days. Two runs on one date count as one run day. If session-frequency targets are needed later, represent them separately.
- A supplied number is an exact requested target. Zero means none; an explicit Auto setting means use the documented planning policy. Do not infer an automatic target from missing values without an explainable policy.
- Fixed workouts and performed workouts already in the selected week count toward the totals, without double-counting a workout represented in both a request and a plan.
- Proposed classification: a HYROX session counts toward strength/HYROX days, not automatically toward running days because it contains running intervals. A separately scheduled run can count toward running days on that date.
- Recovery days mean days reserved from run/strength/dance/other training; gentle recovery activities can be allowed explicitly. A small mobility block after strength does not turn that date into a recovery day.
- Unavailable dates are excluded from scheduling, but are not automatically labeled recovery days. An open date need not be filled with a workout.
- Different activity counts can overlap on a date. Do not reject targets just because their sum exceeds seven. Multiple sessions are supported; automatically adding a second session requires an explicit day or weekly policy.
- Reject infeasible combinations with specific conflicts. For example, three fixed run dates conflict with a target of two run days. Do not silently alter targets or fixed workouts.
- Build a small Streamlit editor to validate the planning workflow, then add FastAPI. Reconsider a React/TypeScript planner after practical use; avoid elaborate custom Streamlit calendar development.
- Begin with a responsive web application. PWA installation and native packaging are later decisions, not assumed capabilities of React alone.

## Architecture

Use the existing Python modular monolith and PostgreSQL database.

| Boundary | Responsibility |
| --- | --- |
| Streamlit validation UI | Small date grid/editor for testing targets and workout requests before committing to a richer frontend |
| Possible later React planner | Rich responsive calendar, draft comparison, acceptance, and feedback if real use justifies migration |
| FastAPI and Pydantic | Typed requests/responses and consistent validation/conflict errors |
| Calendar input services | Save dated requests, day policies, weekly targets, and input revisions |
| Scheduling service | Count activity days, choose eligible placements/templates, enforce locks, and report conflicts |
| Workout library | Reusable exercise prescriptions and running structures |
| Existing planning service | Optional LLM completion/explanation of unresolved details using compact structured inputs |
| Existing lifecycle service | Store immutable proposals, validate acceptance, discard, and preserve session lineage |
| PostgreSQL | Authoritative calendar inputs, input snapshots, plan versions, and feedback |
| Future Google adapter | Translate accepted workouts and external events without embedding Google behavior in the scheduler |

The frontend never owns the only copy of a planning rule. Client-side validation is convenience; Python validation is authoritative. Calendar display performs no LLM calls.

### Calendar component evaluation (2026-09-23)

The prototype uses `streamlit-calendar==1.4.0`, a Streamlit wrapper around FullCalendar. Its all-day `dayGridWeek` view supports the required Monday–Sunday cards, multiple requests on one date, date click, event click, and event changes from dragging. The adapter sets `firstDay=1`, `timeZone="UTC"`, `editable=True`, and disables duration resizing. The UTC setting applies only to the component’s browser wire format; domain values remain date-only and the adapter accepts only the component’s exact all-day midnight payload.

The prototype puts Calendar first in `st.tabs`. The component has an open issue describing blank rendering when it is placed in a later tab after navigation. Keeping Calendar first is the tested workaround. The component also has an open dateClick daylight-saving issue; the adapter’s strict payload check and UTC rendering were tested across Berlin, Los Angeles, and Tokyo, including DST boundary weeks.

The synthetic prototype is [calendar_prototype.py](../calendar_prototype.py), with the component adapter in `garmin_training/calendar_component.py` and the browser check in `scripts/check_calendar_prototype.py`. Its browser check passed in all three time zones for render, add, edit, drag, week switching, tab navigation, failed-save rollback, DST/year boundary dates, and reset behavior. Python tests passed **318 tests** at that stage, including nine component tests. The calendar and Streamlit versions are now pinned in the main runtime requirements; Playwright remains an optional test dependency.

Decision: proceed with `streamlit-calendar` for the first real editor prototype, pin the tested version, put Calendar first, use all-day events, and route every drag through `move_workout_request`. Reassess the component after real use; move to a custom component or React only if its tab/date behavior becomes a practical limitation.

### Proposed domain additions

- `WeeklyPlanningSettings`: week start, numeric/Auto targets, optional focus/notes, and an input revision.
- `CalendarWorkoutRequest`: stable ID, local calendar date, activity/subtype, supplied distance/duration/intensity, and explicit fixed fields.
- `DayPlanningPolicy`: open, recovery, or unavailable; whether additional sessions are allowed.
- Immutable planning-input snapshot associated with each generated plan version, including target interpretation and scheduling-policy version.
- Structured subtype and total-distance fields in generated prescriptions where currently only prose exists.

Keep requested fields separate from generated values. A system-selected distance remains editable and is not silently promoted to a user-fixed value. Existing `PlannedSession.is_fixed` is insufficient to express field-level locks; preserve legacy behavior while adding granular validation.

Dates are ISO calendar dates in contracts and SQL `DATE` fields. Do not convert a date-only workout into UTC midnight. Existing optional time columns can remain for compatibility without being populated by the new UI.

### Deterministic planning behavior

1. Load the input revision, accepted plan, performed workouts, and factual feedback.
2. Resolve numeric/Auto targets from explicit, versioned policy and show the effective targets.
3. Calculate already-accounted-for days and remaining requirements.
4. Check fixed entries, unavailable/recovery days, extra-session policy, and basic feasibility.
5. Search a bounded set of eligible schedules and templates with deterministic tie-breaking. Separate hard constraints from ranked preferences. Configured training rules still require evaluation; determinism does not establish their scientific validity.
6. Fill template details where supported. If required information is missing, identify it explicitly rather than inventing precise prescriptions. Use the LLM only for bounded unresolved details or explanations.
7. Validate the complete proposal against targets, fixed fields, and performed prescriptions before storing a draft.
8. At acceptance, detect changed calendar inputs or outcomes and revalidate or require a fresh proposal. Persist the accepted result through the existing lifecycle.

Saving calendar inputs does not mutate an accepted plan. A drag or date edit of a request changes the input; a move of an accepted prescription uses an explicit lifecycle action with the new constraints checked. Preserve the former accepted schedule and outcomes.

## Delivery stages

### 0. Preserve the current baseline

- Keep the user-led PostgreSQL/Streamlit/LLM verification pending until confirmed; automated tests do not replace it.
- Preserve current feedback and versioning behavior, including outcomes across revisions.
- Inventory existing weekly Markdown inputs for a reviewed transfer. Do not overwrite or automatically reinterpret the user's current notes.
- Resolve the recommended counting semantics in the initial contract review.

### Agreed calendar refinement: Rest/Recovery and actionable conflicts

- Use one calendar category labeled **Rest/Recovery**, added by clicking a date through the existing workout-entry flow, with editing and deletion. Optional gentle walking/mobility suggestions belong to that rest entry and do not count as an additional training workout. Count it toward the existing recovery-day target; separate Rest and Active recovery categories are not wanted.
- Include explicit recording of past Rest/Recovery days so weekly accounting can use them without guessing from an empty date. Keep planned reservations distinct from confirmed past activity.
- Ensure strength offers the optional **Upper body / Lower body / Full body / HYROX** choices. Investigate the reported missing choices and reuse the existing subtype contract; include the fix in this increment if straightforward.
- Keep supplied dates/details fixed and numeric weekly targets exact. Conflicts should explain the specific mismatch and suggest concrete changes for the user to choose. Do not silently reduce targets, move workouts, or add multiple sessions to resolve conflicts.
- The user will independently test **next week's** calendar, completion and proposal/revision workflow. Do not claim that verification has passed until confirmed.
- Delivered through the existing calendar contract, table and services: `RecoveryWorkoutInput` stores only activity type `recovery` and date, with no training intensity/duration controls. Migration `f9c5d31e264a` extends the activity constraint and is applied locally; downgrade refuses while rest entries exist. No separate rest table or workflow was added.
- Existing completion and move/delete services work for rest entries. Weekly validation rejects unconfirmed past rest entries and same-date rest/training conflicts; confirmed rest counts once. Planner checks preserve fixed rest dates even with Auto targets and prohibit hard training disguised as rest. Gentle optional activity stays inside the rest session's explanation.
- Strength subtypes already existed in the input editor; the current-plan editor now exposes them too. Shared subtype/template mapping keeps stored details consistent. Manual changes retain exercises for explicit user review, without generating replacement exercises or claiming recalculated load.
- Conflicts now include suggested actions and share one formatter between calendar warnings and pre-generation errors. Capacity errors list remaining counts and eligible dates; if a past blank date could resolve a recovery deficit, the suggestion is conditional on the user actually having rested. Targets and fixed entries are never automatically changed.
- Validation: 496 Python tests passed, including protection of completed rest days against new training with Auto targets. The disposable PostgreSQL test run passed 76 cases and removed its temporary database; local `alembic check` found no schema drift. No live workout records or LLM calls were needed. User-led testing of next week remains pending.
- Chromium checks passed in Berlin, Los Angeles and Tokyo, including strength selection and next-week Rest/Recovery add, drag, reload and delete. The script waits for Streamlit form/calendar reruns and paces browser interactions; the synthetic test server was stopped afterward.

### Follow-up priorities from the user

- Current plan quality is adequate for v1. Later, collect professional-plan examples and explicit instructions, then turn them into evaluation cases for planning improvements.
- Generation latency needs investigation later; measure where time is spent before choosing an optimization. It is outside the current calendar increment.
- Revisit the exploratory ML model after more Garmin data accumulates (the user anticipates roughly another week). Planning remains the priority; model/UI work is a separate workstream.
- Retain the path through a typed FastAPI boundary to a later React frontend.
- Keep evidence-grounded RAG and, if justified, agent orchestration on the roadmap. Portfolio/CV value matters, but each new tool needs a concrete role and evaluation rather than being added solely for novelty.
- Future planning must consider training across week boundaries: retain weekly editing/acceptance while using recent actual training and known upcoming commitments to assess cumulative load and session spacing. The user's example is hard runs on Monday/Saturday, strength on Sunday, and another hard run early the following week. A Monday boundary must not reset training context. Unknown future workouts must remain unknown or explicitly provisional; do not invent them as commitments. Multiweek progression and evaluated spacing/load rules remain future work, not an implemented capability.

### 1. Calendar inputs and weekly targets

First slice delivered: `WeeklyTrainingTargets` stores counts independently of generated plans; `weekly_targets.py` validates 0–7/Auto values and Monday-start weeks; the Inputs tab saves/reloads each week's targets. Run/strength/dance days may overlap, but each category plus recovery days must fit within seven days. Migration `b8e61f24c093` is applied to local PostgreSQL. The full suite passed 110 tests after this slice. This does not implement Auto resolution, calendar requests, input revisions/snapshots, or planner enforcement.

- Add Pydantic contracts, database entities, and Alembic migrations.
- Add reusable CRUD services for targets, requests, and day policies.
- Add input revisions and immutable snapshots; preserve legacy plan fields and records.
- Validate activity-specific fields, numeric bounds, dates, and fixed/Auto distinctions.

Done when partially specified weeks round-trip through persistence, zero differs from Auto, and legacy plans/feedback remain readable.

#### Next small slice: dated workout requests

Contract-only increment completed (2026-09-22), with optional details clarified by the user: `garmin_training/calendar_requests.py` defines `CalendarWorkoutRequest` with `week_start`, `request_date`, and a `workout` object whose `activity_type` selects the allowed fields. Run permits an optional easy/long/intervals/tempo subtype and distance in km; strength permits optional upper_body/lower_body/hyrox/full_body and duration in minutes. Dance permits optional duration; other requires a trimmed description of 1–200 characters and permits duration. All four permit intensity (very_easy/easy/moderate/hard/variable). Run, strength, and dance can contain only the activity type. Optional fields remain null when omitted or explicitly null, leaving those details for future planning. Non-null supplied fields represent fixed inputs for later planning; no planner enforcement is implemented here.

The contract accepts Python dates and ISO YYYY-MM-DD strings, rejects timestamps and timezones, and checks that each workout belongs to its selected Monday–Sunday week. Each activity has its own schema, matching the intended type-first form. Positive finite numeric amounts and activity-specific fields are validated; multiple requests can share a date. The initial contract increment did not create database storage; the subsequent storage increment is described below.

Validation result after making workout details optional: 101 synthetic contract cases passed, including activity selection, type-only requests, omitted/explicit-null details, invalid cross-activity fields, numeric bounds, week/month/year boundaries, date-only JSON round trips, and same-date requests. The full suite at that point passed **211 tests**.

Storage increment completed (2026-09-22): `garmin_training/db/models.py` defines a separate SQLAlchemy `CalendarWorkoutRequest` mapped to `calendar_workout_requests`. Each row has a stable UUID, `week_start`/`request_date` SQL DATE columns, and activity/subtype/distance/duration/intensity/description columns with optional details nullable. UUIDs are generated on ORM insertion. A non-unique week/date index supports later weekly loading and allows multiple same-date requests. Database checks enforce Monday/week membership, controlled activity/subtype/intensity values, activity-specific fields, positive amounts, and a short description for other activities. The table has no plan/session/weekly-target foreign keys; requests can exist without targets and do not enforce weekly counts.

Migration `c4f91a7e2d60` (after `b8e61f24c093`) creates only this table and index. Its downgrade removes only request storage; it must not be used on a populated application database unless intentionally deleting those inputs. The migration has been applied to local PostgreSQL, and `alembic check` reports no new upgrade operations.

Storage verification: the full suite passed **269 tests**. All **58 new storage cases** also passed in a disposable local PostgreSQL database, which was removed afterward. Tests exercise both metadata-created and migrated schemas, null details, stable IDs, fresh-session reloads, same-date requests, date/week boundaries, invalid direct writes, schema agreement, and preservation of all synthetic existing plan/feedback/target rows through upgrade, request insert/edit/delete, downgrade, and re-upgrade. The PostgreSQL suite can be repeated using `GARMIN_CALENDAR_TEST_DATABASE_URL` pointing to an empty disposable database named `calendar_requests_test_*`; its fixture removes test tables after each case. Live user data was not used for automated tests.

Service increment completed: `garmin_training/calendar_request_service.py` provides `create_workout_request`, `get_workout_request`, `list_workout_requests`, `update_workout_request`, `move_workout_request`, and `delete_workout_request`. It converts between the nested Pydantic input and flat SQLAlchemy row, returning `StoredCalendarWorkoutRequest` records with stable UUIDs that remain usable after the database session closes. The caller owns the session and transaction; writes flush but never commit.

Detail edits submit a complete replacement workout: omitted/null optional fields become unspecified, changing activity clears irrelevant old fields, and the date/week/ID remain unchanged. A date move accepts only a calendar date and derives its Monday-start week, preserving ID and all workout details even across week/month/year boundaries. Multiple requests can share the destination date, and same-date moves are valid. A missing single read returns None; missing edit/move/delete raises `WorkoutRequestNotFoundError`. Weekly listing requires a Monday and orders results by date then ID. The move function can support either calendar dragging or a date picker; it does not move accepted plan sessions or check target/recovery constraints.

Service verification: **309 tests passed** in the full suite. All **40 new service cases** also passed against a disposable PostgreSQL database, removed afterward. Tests cover all activity types and optional details, reloads, empty reads, week isolation, duplicate dates, detail clearing/type changes, cross-week/year moves, missing IDs, invalid edits/dates without partial writes, rollback of every mutation, and preservation of every existing synthetic plan/feedback/target table. No new migration, application-record writes, or LLM calls were needed.

The initial form/table Calendar tab has been replaced by the agreed visual Training workspace. `streamlit_app.py` is now a navigation shell; `garmin_training/ui/` contains training, calendar/editor, feedback, plan review/notes, insights, assistant, and shared navigation state. `garmin_training/training_workspace.py` loads targets, requests, validation, the accepted plan and its lineage-aware outcomes, and the most recent overlapping draft. Existing plan date ranges are preserved; the calendar filters their visible cards to the selected week. No migration was required.

Clicking an empty date opens a contextual request editor, changing activity immediately updates its fields, and blank optional amounts remain null even after clearing saved values. Request edits/deletes detect stale editor snapshots; drag callbacks check the saved original date. A failed transaction remounts the calendar from committed data; a handled callback is not replayed. Accepted and draft cards cannot be dragged: accepted moves use the existing explicit lifecycle action and drafts are reviewed as whole proposals. Visibility controls distinguish requests, accepted sessions, and draft previews without inventing links between them.

Weekly targets, progress, recovery check-ins, and plan review share Training. Validation uses today's date and shows plain-language conflicts with dates. The existing single notes document retains its original date range across week navigation. Generation now accepts the selected calendar week and consumes saved calendar inputs; revisions retain their original plan window. Assistant adds selected-week requests/targets/validation to questions. Per-week note persistence, policy editors and user-led live verification remain pending.

Browser verification uses the real application shell through `tests/fixtures/training_workspace_app.py`, with a synthetic temporary SQLite database and LLM calls blocked, via `scripts/check_training_workspace.py`. Python regressions cover the shared week, separate card states, immediate type switching, optional-value clearing, same-day requests, cross-year moves, stale edits, rollback, feedback, and draft acceptance/discard.

Verification (2026-09-23): **412 Python tests passed**. Chromium checks passed for Europe/Berlin, America/Los_Angeles, and Asia/Tokyo, covering click/add, immediate field updates, edit, drag, failed-save rollback, week/tab navigation, reload persistence, feedback opening, and deletion. No live PostgreSQL records or LLM calls were used. User-led live verification remains pending.

- Completed: a `CalendarWorkoutRequest` table with a stable ID and a separate Pydantic input contract for the selected calendar week, workout date, activity type, subtype, and optional distance/duration/intensity/description fields.
- Use date-only values; do not add start times, time zones, hourly availability, or Google Calendar behavior.
- Keep these requests separate from generated `PlannedSession` rows. Editing a request must not mutate an accepted plan or create a plan version.
- Completed: reusable create/get/list/update/move/delete services with explicit activity-specific validation and transaction ownership.
- Add a small Streamlit week editor that displays Monday-Sunday dates and supports multiple requested workouts on a date.
- Do not call an LLM and do not make plan generation consume the requests in this slice.
- Test database migration, date/week boundaries, activity-specific validation, CRUD persistence, multiple same-date requests, app reload, and absence of plan/LLM side effects.

Done when the user can enter Thursday and Sunday runs, optionally fix subtype/distance/intensity, add strength or dance on other dates, reload the app, and see the same requests preserved.

### 2. Scheduling and proposal validation

#### Delivered increment: one calendar and direct completion (2026-09-24)

Ordinary workout cards replace the Requested/Accepted visibility controls. The remaining toggle previews AI proposals. Explicitly linked input/plan cards merge for display, while unrelated legacy records remain distinct. Manual additions and changes save immediately; AI changes still require acceptance. Cards expose editing, deletion and completion as applicable, with factual completed records protected against accidental rewriting.

`calendar_completion.py` records a user's confirmation on the saved workout date. Inputs without a plan store only nullable `completed_on` (migration `e8b4c20d153f`); linked current prescriptions reuse existing `SessionOutcome` records. No plan or LLM call is needed and no actual distance, duration, effort or feeling is inferred. Future completions and stale edits are rejected. Direct completion is reversible with Undo completion; linked outcome corrections use the existing feedback editor.

Weekly validation counts confirmed dates and removes completed inputs from pending obligations. Planning snapshots retain activity/date facts separately from fixed future requests, prevent double counting explicit links, and become stale when completion changes. Feedback context includes these facts without treating requested amounts as measured performance. This resolves past-input blockers when the user actually performed the workouts.

Verification: **476 tests passed**, **57 integration/migration cases passed** against disposable PostgreSQL, and Chromium passed in Berlin, Los Angeles and Tokyo, including completion/reload/undo. Migration `e8b4c20d153f` is applied locally with no schema drift. The browser harness retains synthetic dependencies across overlapping reruns. No live LLM calls were made; full user-led planning verification remains pending.

#### Delivered increment: accepted editing and calendar-aware proposals

`manual_planning.change_accepted_workout` saves explicit edits/removals as a new accepted version, retaining prior sessions and feedback lineage. The contextual editor supports upcoming dates within the plan window, name, duration, intensity, run details/total distance and exercises. **Delete accepted workout** appears directly beneath the selected card's name/date, outside the collapsed editor, and permits removal of unperformed sessions even after their scheduled date. Completed/modified records show a disabled button with an explanation. Past prescriptions cannot be rewritten; feedback corrections are separate. Explicit manual changes supersede pending drafts. Linked request edits/deletions happen in the same transaction, while editing a request alone still leaves the accepted plan unchanged. Manual changes do not perform target/load/spacing optimization.

`planning_inputs.py` captures the selected range's targets, requests, factual performances, feedback and accepted session identities in each proposal's metadata. `planning.py` uses these inputs for generation/revision; `planning_lifecycle.py` checks them both before storage and before acceptance. Checks cover one-to-one request fulfilment, all supplied fields/dates, exact category-day counts, completed/manual protections, canonical date-only values, no new past prescriptions and no additional same-date training beyond existing commitments. Auto counts remain model proposals for human review. A changed input, feedback, accepted version or calendar day makes an existing draft stale. Validation failures leave the accepted plan intact and failed revision attempts can be retried.

Migration `d7a3b19f042e` adds nullable request UUIDs and typed workout JSON to immutable planned sessions, with no foreign key to mutable requests, and preserves fractional planned durations. Existing rows are left unlinked. The migration is applied locally and `alembic check` reports no new upgrade operations. PostgreSQL tests run through `scripts/check_calendar_planning_database.py` using a disposable database and synthetic records only. Browser checks include accepted edits/removal and reloads in three time zones. No live LLM generation or user-record editing was performed during verification.

Remaining boundaries: no deterministic training-load/spacing solver, persisted recovery/unavailable-date policies, per-week notes or actual-category editor. Numeric targets require known performed categories; changed/mixed outcomes without classification block enforcement. Manual changes and old plans keep their historical prescriptions; new generated proposals use the snapshot checks. FastAPI/React and user-led real-week verification remain separate steps.

Verification: the full regression run passed **454 tests**. A final correction makes a manually entered zero duration fail validation instead of clearing a linked request; all **40 focused calendar-planning tests** passed afterward, including the added regression. **38 PostgreSQL integration/migration cases** passed in a disposable database, and the browser checks passed in Berlin, Los Angeles and Tokyo. The local migration is applied; no live LLM calls or workout-record edits were made.

#### Delivered increment: weekly counting and conflict validation

`garmin_training/weekly_validation.py` provides typed inputs/results and the pure `validate_week` function. `garmin_training/weekly_validation_service.py` provides `load_week_validation_input` and `validate_saved_week`, loading saved targets, requests, and factual outcomes without writes or LLM calls. The planning-input integration now uses this policy for preflight feasibility, with proposal-specific checks at draft creation and acceptance.

The explicit policy version is `weekly-day-counts-v1`:

- Count distinct dates per run, strength/HYROX, dance, and recovery category. Multiple requests/outcomes in one category on one date contribute one day. The union of requested and performed dates avoids double-counting without asserting that a requested prescription was completed.
- Numbers are exact targets; zero prohibits that category. Auto stays null and returns a feasible minimum/maximum conditional on the other targets and date restrictions. These marginal ranges are not jointly chosen targets or training recommendations. No automatic target is selected yet.
- Completed run/strength/HYROX/dance/rest/recovery sessions map to their corresponding categories. Changed outcomes and completed mixed/prehab sessions require explicit classification through the transient `outcome_categories` argument; free text is never interpreted. `other` occupies a training date without contributing to run/strength/dance targets. Unknown classifications block confirmation.
- Only completed/modified outcomes count as performed. Use actual date, falling back to scheduled date for legacy rows with no actual date; exclude dates outside the selected week and after `as_of`. Query outcomes across plan versions, so a single outcome attached to a superseded session remains factual and is counted once. Planned prescriptions without outcomes do not count as performed.
- `WeekDayPolicy` accepts explicit recovery/unavailable dates and permission for multiple sessions across the week or on selected dates. These policy inputs are transient, with persistence and editing deferred. Recovery excludes training; a recovery activity alongside training does not make a recovery day. An unavailable date supplies no new capacity and is not implicitly recovery; an explicit recovery reservation can coincide with it. Actual training is still counted on an unavailable date.
- Already fixed same-date categories are allowed. By default, feasibility can add one training category to an empty eligible date; adding categories to occupied dates or several categories to an empty date requires explicit multiple-session permission. Recovery/unavailable restrictions still apply. This counts category days, not individual session placements.
- New capacity starts on `as_of`, inclusive. Past unperformed requests generate conflicts rather than silently satisfying a target; a same-category performance on that date resolves the day-count conflict only. Past empty dates are not retrospectively labeled recovery. Explicit recovery reservations count as commitments, not proof of past recovery.
- Return structured conflicts for target excess, training on recovery dates, requests on unavailable dates, unknown performed categories, unperformed past requests, and insufficient remaining date capacity. Feasibility exhausts seven-day count possibilities and returns no schedule. It does not evaluate workload, spacing, medical safety, or exercise prescriptions.

For example, four run days, three strength days, two dance days, and two recovery days cannot fit under the default one-new-category-per-date rule. They can fit when multiple sessions are explicitly permitted. Three already committed run dates always conflict with an exact target of two.

Verification (2026-09-23): **399 tests passed**, including **81 new cases** (27 pure-policy cases and 54 adapter cases). Synthetic tests cover the counting contract, boundary dates, policy conflicts, independent enumeration of 80 small scheduling scenarios, saved-input reloads, outcome lineage, actual-date filtering, transient classifications, and preservation of all database state. Database adapter tests exercise both metadata-created and Alembic-migrated temporary SQLite schemas. This increment did not run against PostgreSQL or write application records. Live PostgreSQL/Streamlit/LLM verification remains separate.

- Implement deterministic day counting, target feasibility, scheduling, and fixed-field preservation.
- Reuse existing templates; retain model outputs as weak evidence, not planning authority.
- Connect structured inputs to the current planner and lifecycle. Remove superseded free-text scheduling sections from its input, retaining relevant goals/preferences/evidence.
- Ensure target validation applies to generation, revisions, and accepted-plan moves.
- Preserve rationale and evidence references. General generation-latency tuning remains a separate scope.

Done when all-auto, partially fixed, and fully specified weeks work, and infeasible requests return actionable conflicts.

### 3. FastAPI boundary

- Expose calendar inputs, weekly targets, validation, generation/revision, draft review/acceptance/discard, and feedback through thin typed endpoints.
- Reuse Python services rather than duplicate logic in route handlers.
- Return field-level errors and target/constraint conflicts in a consistent format.
- Include input/version identifiers to prevent accepting or overwriting stale state.
- Produce OpenAPI contracts for the frontend. Keep database credentials and LLM credentials on the backend.

Done when an API client can perform the full planning loop on temporary data without Streamlit.

### 4. Validate the small UI, then reassess React

First implement a simple Streamlit week/date editor over the services and use it for real training weeks. React is a later option if the interface becomes the main limitation.

- Use the Streamlit editor for real planning weeks and record the interface limitations that actually appear.
- If those limitations justify migration, create a React + TypeScript frontend over FastAPI; Vite is the proposed build setup.
- A later rich frontend can show fixed versus generated values, target progress, remaining requirements, conflicts, draft review, and feedback.
- A phone layout should use compact agenda/day cards instead of squeezing seven columns onto a narrow screen.
- Leave report/chat migration to later focused work unless regular use demonstrates a clear benefit.

Done when a user can set weekly counts, fix Thursday/Sunday runs, generate the remaining week, review/accept, record feedback, and reload with all state preserved.

### 5. Evaluate, then extend

- Evaluate preservation of fixed fields, target satisfaction, explanation quality, and usability on representative cases.
- Add evidence RAG after the structured planning context and API are stable; Google integration is not a prerequisite.
- Add date-only `.ics` export and later Google publishing to a dedicated training calendar. Use stable workout identities across revisions to avoid duplicate external events. Sync errors must not undo acceptance.
- Import selected external date commitments later if useful. Hourly free/busy scheduling is outside the current requirement.
- Improve mobile installation/deployment after the responsive workflow is dependable. Consider PWA, Capacitor, or Expo based on actual requirements for app-store delivery, native UI, offline operation, and device integration.
- Before access beyond the local development machine, provide authenticated HTTPS access to the Python backend. Installing a web frontend on a phone does not move PostgreSQL or planning execution onto the device.

## Verification

Use synthetic data and temporary databases for automated checks. Cover:

- Counting distinct days, same-date mixed activities, and HYROX classification.
- Fixed and performed workouts counting toward targets without duplication.
- Zero versus Auto; conflicting exact targets; recovery and unavailable dates.
- Field locks, completed/modified prescription preservation, and lineage through revisions.
- Input edits after generation; feedback changes before acceptance; legacy date windows.
- Date-only serialization without timezone shifts, including month/year boundaries.
- Migration preservation, API errors, frontend persistence, and the review/acceptance flow.
- No LLM invocation on calendar edits, count calculation, feedback saves, or deterministic validation.

Live LLM evaluation and user-led acceptance remain separate from mocked automated tests.

## Frontend/mobile rationale and references

React can be added alongside an existing backend; Vite is one documented integration route. This allows a scoped planner frontend without a backend rewrite: [React integration guidance](https://react.dev/learn/add-react-to-an-existing-project).

A React web UI does not automatically become a React Native UI. Capacitor can package a web application for native platforms while retaining web rendering: [Capacitor documentation](https://capacitorjs.com/docs). Expo supports React Native applications targeting web and native platforms, but moving a DOM-based calendar there would require UI adaptation: [Expo web documentation](https://docs.expo.dev/workflow/web/).

Recommendation: validate the workflow in Streamlit first and build reusable backend contracts. React web is a later frontend option; revisit native UI only when concrete device capabilities justify it.
