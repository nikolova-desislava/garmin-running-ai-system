# Planning workflow refactor

Root causes: PlanOutput already admits `slot=new`, but its context and the generation instruction frame work as filling request slots, without derived target demand. weekly_validation defaults to one new category per empty date (unbounded categories with permission); validate_proposal permits extra sessions only up to existing commitments. revise_training_plan requires an accepted active plan and UI suppresses revision while a draft exists. There is no auditable clear action.

1. Derive explicit category demand from exact targets less fixed/protected/factual dates. Present demand and open dates to the structured planner; retain separate fixed completion and freely scheduled generated output. Keep structured goals and immutable snapshots.
2. Share deterministic scheduling policy: normally at most two training sessions/day, distinct categories (HYROX=strength), rest excludes training. Preserve over-capacity fixed/protected inputs without using them to authorize additions. Update finite-state feasibility, final validation and advisory fatigue findings. Retain explicit availability restrictions.
3. Add whole-week draft revision from explicit draft ID, original immutable snapshot and prior draft context. Save new version and supersede prior draft atomically only on success. Record draft ancestry in metadata; accepted session lineage stays anchored to accepted predecessors.
4. Add accepted-session scoped response/assembly. Copy unrelated prescriptions in Python, prohibit date changes and validate scope again on save/accept. Return reviewable draft; hard conflicts require user resolution. Keep manual editing separately.
5. Add clear_accepted_plan(expected version) as a versioned reset preserving linked calendar, manually fixed and performed prescriptions and all factual history. Preserve targets/goals/requests; do not tombstone cleared generated dates. Scope status changes to this week and retain old versions.
6. UI: whole-week revision within draft review, selected workout AI revision, confirmed clear action for selected week, draft comparison to previous draft. Preserve Accept/Discard and manual editor.

Validation: baseline full suite before code, focused checks after every stage, new explicit scheduling/workflow regressions, full suite and disposable PostgreSQL integration including realistic goals + 3 runs/2 strength/2 fixed dance scenario. No application records are used for tests. Synthetic LLM responses establish contract/lifecycle behavior, not live model quality.

## Implemented behavior

- `scheduling_policy.py` derives demand from exact targets minus fixed/protected/factual category dates. Auto remains undecided. No synthetic calendar requests are created. The structured response retains two separate parts: fixed request completions and freely dated generated sessions. Named `slot` values are only transport references for accepted lineage, not calendar capacity.
- Capacity normally permits two total training sessions per date, including existing fixed/factual work. A generated session cannot duplicate an existing category; HYROX and strength share a category. Three or more fixed/protected sessions are retained, with no generated additions on that date. Rest excludes training. Explicit single-session/unavailable-date policies and manual-removal exclusions remain authoritative. The finite-state feasibility check is not a numerical training optimizer.
- Fixed calendar inputs retain UUID, date and every supplied field. Python fills only permitted unspecified fields. Manually fixed prescriptions and completed/modified/past prescriptions remain protected. Generated work has no calendar-request ID; accepting it does not turn it into a user-authored calendar request.
- Snapshot metadata includes the scheduling-policy version and day-policy values. Existing immutable snapshots are not rewritten; pre-refactor drafts that differ from current inputs require regeneration. Structured active goals and priorities remain JSON inputs; paused goals remain snapshot history.
- `revise_draft_plan(draft_id, feedback)` gives one structured planning call the entire editable weekly problem plus the current draft. On success, `replace_plan_draft` creates a new draft and supersedes the prior draft atomically. Metadata stores `parent_draft_version_id` and feedback. Session predecessor links continue to reference accepted history. Failure/discard during the call preserves the current state. The UI compares the new draft with its parent.
- `revise_accepted_session(session_id, feedback)` uses a separate narrow response containing one workout and rationale. Python copies unrelated sessions and the selected date/identity. Scope, snapshot and complete-week hard constraints are checked on save and again on acceptance. A hard conflict returns a message; the week is never silently redistributed. Targeted proposals also require Accept/Discard. Past, performed, skipped and manually protected sessions cannot use this path. Calendar-fixed fields must be changed through the manual editor. Another pending draft must be reviewed/discarded first.
- Discard supersedes only the draft and cancels its pending revision intent, preserving accepted state and user inputs.
- `clear_accepted_plan(expected_version_id)` creates and accepts a new reset version. It retains linked user workouts, manually fixed prescriptions, completed/modified prescriptions and lineage. Other generated prescriptions are removed from the current version, including generated rest. All old versions/outcomes remain. Goals, targets and requests are unchanged; other weeks and their active status are untouched. Pending drafts for this week are superseded. Reset intentionally does not enforce target fulfilment, because it clears planning; a later AI draft must satisfy targets again. Reset does not create new manual-removal exclusions.
- No database schema or migration changes. Existing status values and JSON metadata suffice. Legacy `revise_training_plan` remains a programmatic compatibility entry point; the UI and CLI use the explicit scoped services. The CLI now requires `--draft UUID` or `--session UUID`.

## Changed files

Scheduling and response boundary: `garmin_training/scheduling_policy.py`, `weekly_validation.py`, `planning_inputs.py`, `planner_output.py`, `planning.py`.

Lifecycle and UI: `garmin_training/planning_lifecycle.py`, `training_workspace.py`, `ui/plan_review.py`, `ui/accepted_editor.py`.

Verification/entry points: `scripts/revise_training_plan.py`, `scripts/check_calendar_planning_database.py`, new `tests/test_scheduling_workflow.py` and `tests/test_scheduling_ui.py`, updated `tests/test_weekly_validation.py`, `tests/test_calendar_planning.py`, `tests/test_calendar_refinement.py`, and `tests/test_training_workspace.py`. `docs/planner_generation.md` links to this change.

## Verification record

| Stage | Result |
| --- | --- |
| Baseline | 574 passed |
| Target demand | 102 passed |
| Capacity and compatibility | 224 passed initially; both corrected cases passed on rerun (226 cases verified) |
| Whole-draft revision | 36 passed |
| Targeted revision | 8 passed |
| Reset and realistic service workflow | 3 passed |
| UI/lifecycle/goals | 51 passed initially; the updated clear-checkbox assertion passed on rerun (52 cases verified) |
| Disposable PostgreSQL | 162 passed; temporary database removed |
| Final full suite | 608 passed in 302.90 seconds, including Phase 1/Phase 2 goal tests |

The realistic service scenario uses four active goals (HYROX, Running, Glute hypertrophy, Mobility), targets of 3 run/2 strength/2 dance days and fixed Tuesday/Saturday dance. No runs or strength workouts are manually scheduled. It generates seven sessions, moves a generated run to Saturday alongside dance, accepts, records a factual completion, discards and accepts targeted revisions, clears while retaining dance/completion, reloads, and generates again. Model responses are synthetic and validated against the actual response schema. This establishes scheduling, lifecycle and persistence behavior, not live LLM training quality.

## Remaining limits

- No new optimizer, autonomous agents, per-workout generation loop, SessionIntent/GoalContribution integration, or Phase 3 work.
- Fatigue/spacing findings are advisory heuristics. They do not establish physiological safety or personalized load optimization.
- Targeted revision currently selects one session on its existing date. A date-wide multi-session edit can be added later using the same scope boundary.
- Day-policy editing/persistence and ambiguous performed-category classification remain deferred as before. The existing single globally active-plan model is preserved; selected historical accepted weeks can now be inspected/reset without changing another week's active status.
- Live paid-model quality and user-led browser review remain separate from the automated synthetic checks.
