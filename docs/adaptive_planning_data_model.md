# Adaptive Planning Data Model

## Purpose

The adaptive planner needs to distinguish four things that are currently mixed together in generated Markdown/JSON files:

1. what was planned;
2. which version was accepted;
3. what actually happened;
4. why the plan changed.

This document defines the domain model before PostgreSQL tables, API endpoints, or UI forms are implemented. The first implementation remains single-user and avoids authentication or multi-tenant complexity.

## Core Entities

### TrainingPlan

The stable identity for one planning window, such as 2026-09-19 through 2026-09-25.

Key fields:

- `id`
- `start_date`
- `end_date`
- `status`: `draft`, `active`, `completed`, or `superseded`
- `created_at`

A plan is not replaced when it is revised. It owns a sequence of versions.

### PlanVersion

An immutable snapshot of the complete plan at a point in time.

Key fields:

- `id`
- `training_plan_id`
- `version_number`
- `status`: `draft`, `accepted`, or `superseded`
- `focus`
- `main_risk`
- `rationale`
- structured load checks, risk flags, and adjustments
- rendered Markdown for display/audit
- planner model and prompt/configuration metadata
- `created_at`

Only one version of an active plan should be accepted. Revisions create a new version instead of mutating the previous version. This makes changes explainable and removes filenames such as `_revised_revised`.

### PlannedSession

A session prescribed by a particular plan version.

Key fields:

- `id`
- `plan_version_id`
- `supersedes_session_id`, when the session is a revision of an earlier one
- `scheduled_date`
- optional scheduled time
- `name`, `template_id`, `type`, and `intensity`
- planned duration and lower-body load
- run format or structured exercises
- purpose and fallback
- whether the session is fixed or flexible

Sessions remain version-specific because moving, replacing, or removing a session is part of the plan history.

### SessionOutcome

The user's record of what happened relative to an accepted planned session.

Key fields:

- `id`
- `planned_session_id`
- `status`: `completed`, `modified`, `skipped`, or `moved`
- actual date, duration, and perceived intensity
- optional perceived exertion and notes
- optional `feeling`: `strong`, `neutral`, or `weak`; no selection remains unknown
- optional `weak_reasons`: a list of `sore_muscles`, `pace_too_hard`, `low_energy`, and/or `other`, used only for a weak feeling on a completed/modified workout
- skip/change reason
- optional replacement-session description
- optional links to one or more imported Garmin activities later
- `recorded_at`

The outcome is deliberately separate from Garmin activity data. Garmin can show that an activity occurred, but usually cannot explain whether it satisfied the plan, was modified, or was skipped for a particular reason.

The Streamlit form displays `modified` as **Changed** and keeps **Move workout** separate. It asks for a feeling and optional reasons instead of manual duration, intensity, and RPE; older factual metrics remain stored when feedback is edited. Skipped/moved outcomes have no workout feeling or performance metrics. Saving feedback does not trigger a revision. Feelings and reasons enter planning context as subjective user reports and must not be converted to RPE, pace targets, or automatic load reductions. Recovery check-ins remain available in a collapsed optional section.

Migration `a72d4e9b031f` adds nullable feeling/reason fields without backfilling guesses into existing feedback. Apply it with `alembic upgrade head` before using the updated app.

### RecoveryCheckIn

A timestamped subjective snapshot used when generating or revising a plan.

Key fields:

- `id`
- check-in date/time
- energy, leg freshness/soreness, sleep quality, and motivation
- pain or warning note without medical diagnosis
- available time and free-text context

Subjective check-ins complement wearable measurements rather than pretending to be equivalent to them.

### RevisionRequest

The audit record explaining why one plan version led to another.

Key fields:

- `id`
- `training_plan_id`
- `from_version_id`
- `to_version_id`, populated after a revision succeeds
- user feedback
- optional recovery check-in that triggered the revision
- request status and failure details
- `created_at`

This provides training examples and evaluation cases later: context, original plan, requested change, revised plan, and eventual outcome.

## Relationships

```text
TrainingPlan 1 ─── * PlanVersion 1 ─── * PlannedSession
      │                   │                       │
      │                   │                       └── 0..1 SessionOutcome
      │                   │
      └── * RevisionRequest ── from/to ──────────┘

RecoveryCheckIn 0..1 ─── * RevisionRequest
GarminActivity  * ─── * SessionOutcome   (later integration)
```

## Lifecycle

1. Weekly inputs and recent data create `TrainingPlan` and version 1.
2. Deterministic validation runs before the version can be accepted.
3. The user accepts version 1, making the plan active.
4. The user records outcomes and recovery check-ins during the week.
5. Feedback creates a `RevisionRequest` against the accepted version.
6. The planner proposes version 2; validation and a before/after comparison are shown.
7. If accepted, version 2 becomes accepted and version 1 becomes superseded.
8. At the end of the window, the plan is completed and its planned-versus-actual history becomes evaluation data.

## Architectural Boundaries

- PostgreSQL will store operational truth and relationships.
- Generated Markdown is a presentation/export format, not the source of truth.
- Garmin activities remain factual observations; plan outcomes express intent and adherence.
- Deterministic code owns validation, statuses, version numbers, and acceptance transitions.
- The LLM may propose a plan or revision but may not directly mutate accepted state.
- Existing JSON artifacts will be importable so the current work is preserved.

## Deferred Decisions

- Authentication and multiple users.
- Native mobile synchronization and notifications.
- Detailed exercise-set completion tracking.
- Automatic matching between planned sessions and Garmin activities.
- Nutrition entities.

These are intentionally deferred because they do not affect the correctness of the first adaptive planning loop.
