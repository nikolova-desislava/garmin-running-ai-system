# Calendar Planning Implementation Plan

Status: incremental implementation started. The first small delivery adds weekly target persistence, typed validation, and an editor in Streamlit. The targets are not yet consumed by plan generation. Calendar workout entry, scheduling, snapshots, and FastAPI remain pending.

Frontend direction was revised after discussion: validate the workflow with a small Streamlit interface first, add FastAPI, and reconsider React once interface limitations justify it. The original React stage below is deferred, not an immediate migration commitment.

## Confirmed requirements

- Plan by calendar date only. Do not introduce start-time controls, hourly availability, or time-of-day scheduling in this milestone.
- Allow the user to leave the entire week automatic, fix selected workout details, or specify all workouts.
- Running choices: easy, long, intervals, tempo; optional total distance and target intensity.
- Strength choices: upper body, lower body, HYROX, full body; optional target intensity. Dance has a duration; other activities have a short description.
- Add numeric weekly controls for running, strength, dance, and recovery days.
- Keep weekly free-text notes short and optional. Use code and typed data for selections, counts, locking, and validation.
- Preserve accepted plan versions, completed/modified prescriptions, and workout feedback.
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
| React planner | Weekly target controls, date grid, workout editor, draft comparison, acceptance, and feedback |
| FastAPI and Pydantic | Typed requests/responses and consistent validation/conflict errors |
| Calendar input services | Save dated requests, day policies, weekly targets, and input revisions |
| Scheduling service | Count activity days, choose eligible placements/templates, enforce locks, and report conflicts |
| Workout library | Reusable exercise prescriptions and running structures |
| Existing planning service | Optional LLM completion/explanation of unresolved details using compact structured inputs |
| Existing lifecycle service | Store immutable proposals, validate acceptance, discard, and preserve session lineage |
| PostgreSQL | Authoritative calendar inputs, input snapshots, plan versions, and feedback |
| Future Google adapter | Translate accepted workouts and external events without embedding Google behavior in the scheduler |

The frontend never owns the only copy of a planning rule. Client-side validation is convenience; Python validation is authoritative. Calendar display performs no LLM calls.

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

### 1. Calendar inputs and weekly targets

First slice delivered: `WeeklyTrainingTargets` stores counts independently of generated plans; `weekly_targets.py` validates 0–7/Auto values and Monday-start weeks; the Inputs tab saves/reloads each week's targets. Run/strength/dance days may overlap, but each category plus recovery days must fit within seven days. Migration: `b8e61f24c093`. This does not implement Auto resolution, calendar requests, input revisions/snapshots, or planner enforcement.

- Add Pydantic contracts, database entities, and Alembic migrations.
- Add reusable CRUD services for targets, requests, and day policies.
- Add input revisions and immutable snapshots; preserve legacy plan fields and records.
- Validate activity-specific fields, numeric bounds, dates, and fixed/Auto distinctions.

Done when partially specified weeks round-trip through persistence, zero differs from Auto, and legacy plans/feedback remain readable.

### 2. Scheduling and proposal validation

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

First implement a simple Streamlit week/date editor over the services and use it for real training weeks. The React scope below is a later option if the interface becomes the main limitation.

- Create a React + TypeScript frontend; Vite is the proposed build setup for an existing FastAPI backend.
- Implement weekly target number controls with an explicit Auto choice and an optional short notes field.
- Build a date-only weekly calendar with add/edit/remove actions and a workout editor. No hourly grid or time controls.
- Show fixed versus generated values, target progress, remaining requirements, and conflicts. Manual editing remains possible when automatic filling is disabled.
- Add draft review, acceptance/discard, and the existing strong/neutral/weak feedback flow.
- Provide a compact agenda/day-card view on narrow screens instead of squeezing seven columns onto a phone.
- Establish a small reusable set of layout, typography, color, form, and status components. Choose a calendar library only if it improves on a simple date grid; keep its event format outside the domain model.
- Leave report/chat migration to later focused work.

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
