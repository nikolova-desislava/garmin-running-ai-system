from __future__ import annotations

from datetime import date, time, timedelta
import json
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from garmin_training.db.models import (
    PlanVersion,
    PlannedSession,
    RecoveryCheckIn,
    RevisionRequest,
    TrainingPlan,
)
from garmin_training.planning import validate_plan_json_content


def _plan_with_versions(session: Session, plan_id: UUID) -> TrainingPlan:
    plan = session.scalar(
        select(TrainingPlan)
        .where(TrainingPlan.id == plan_id)
        .with_for_update()
        .options(selectinload(TrainingPlan.versions).selectinload(PlanVersion.sessions))
    )
    if plan is None:
        raise ValueError(f"Training plan not found: {plan_id}")
    return plan


def accepted_version(plan: TrainingPlan) -> PlanVersion | None:
    """Return the plan's single accepted version, if it has one."""

    accepted = [version for version in plan.versions if version.status == "accepted"]
    if len(accepted) > 1:
        raise RuntimeError(f"Training plan {plan.id} has multiple accepted versions")
    return accepted[0] if accepted else None


def get_active_plan(session: Session) -> TrainingPlan | None:
    """Return the active plan with versions, sessions, and outcomes loaded."""

    active_plans = session.scalars(
        select(TrainingPlan)
        .where(TrainingPlan.status == "active")
        .options(
            selectinload(TrainingPlan.versions).selectinload(PlanVersion.training_plan),
            selectinload(TrainingPlan.versions)
            .selectinload(PlanVersion.sessions)
            .selectinload(PlannedSession.outcome)
        )
    ).all()
    if len(active_plans) > 1:
        raise RuntimeError("More than one active training plan exists")
    return active_plans[0] if active_plans else None


def get_plan_version(session: Session, version_id: UUID) -> PlanVersion:
    """Return one version with its plan, sessions, and outcomes loaded."""

    version = session.scalar(
        select(PlanVersion)
        .where(PlanVersion.id == version_id)
        .options(
            selectinload(PlanVersion.training_plan),
            selectinload(PlanVersion.sessions).selectinload(PlannedSession.outcome),
        )
    )
    if version is None:
        raise ValueError(f"Plan version not found: {version_id}")
    return version


def get_latest_draft(session: Session) -> PlanVersion | None:
    """Return the most recently created draft across planning windows."""

    return session.scalar(
        select(PlanVersion)
        .where(PlanVersion.status == "draft")
        .order_by(PlanVersion.created_at.desc(), PlanVersion.version_number.desc())
        .limit(1)
        .options(
            selectinload(PlanVersion.training_plan),
            selectinload(PlanVersion.sessions).selectinload(PlannedSession.outcome),
        )
    )


def plan_version_to_json(version: PlanVersion) -> dict[str, Any]:
    """Convert a stored version back to the planner's structured JSON shape."""

    outlook_links = {
        item["planned_session_id"]: item["outlook_intention_id"]
        for item in version.planner_metadata.get("outlook_session_links", [])
    }
    return {
        "week_start": version.training_plan.start_date.isoformat(),
        "week_end": version.training_plan.end_date.isoformat(),
        "focus": version.focus,
        "main_risk": version.main_risk,
        "sessions": [
            {
                "day": item.scheduled_date.strftime("%A"),
                "date": item.scheduled_date.isoformat(),
                "scheduled_time": item.scheduled_time.isoformat() if item.scheduled_time else None,
                "session": item.name,
                "template_id": item.template_id,
                "type": item.session_type,
                "intensity": item.intensity,
                "duration_min": item.planned_duration_min,
                "lower_body_load": item.lower_body_load,
                "exercises": item.exercises,
                "run_format": item.run_format,
                "purpose": item.purpose,
                "fallback": item.fallback,
                "is_fixed": item.is_fixed,
                **({"outlook_intention_id": outlook_links[str(item.id)]}
                   if str(item.id) in outlook_links else {}),
                **({"calendar_request_id": str(item.calendar_request_id)} if item.calendar_request_id else {}),
                **({"workout": item.workout} if item.workout is not None else {}),
            }
            for item in sorted(version.sessions, key=lambda session: (session.scheduled_date, session.scheduled_time or time.min))
        ],
        "load_check": version.load_check,
        "risk_flags": version.risk_flags,
        "adjustments": version.adjustments,
        "rationale": version.rationale,
    }


def compare_plan_versions(current: PlanVersion, proposed: PlanVersion) -> list[dict[str, str]]:
    """Compare all prescriptions without dropping sessions sharing a date."""

    before_plan = plan_version_to_json(current)
    after_plan = plan_version_to_json(proposed)

    def group_sessions(payload):
        grouped = {}
        for item in payload["sessions"]:
            grouped.setdefault(item["date"], []).append(item)
        return {
            day: sorted(items, key=lambda item: json.dumps(item, sort_keys=True))
            for day, items in grouped.items()
        }

    def describe(value):
        return json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) if value else "—"

    current_by_date = group_sessions(before_plan)
    proposed_by_date = group_sessions(after_plan)
    changes = []
    for scheduled_date in sorted(set(current_by_date) | set(proposed_by_date)):
        before = current_by_date.get(scheduled_date, [])
        after = proposed_by_date.get(scheduled_date, [])
        if before != after:
            changes.append(
                {
                    "date": scheduled_date,
                    "accepted": describe(before),
                    "proposed": describe(after),
                }
            )
    before_details = {key: value for key, value in before_plan.items() if key != "sessions"}
    after_details = {key: value for key, value in after_plan.items() if key != "sessions"}
    if before_details != after_details:
        changes.append({"date": "Plan details", "accepted": describe(before_details), "proposed": describe(after_details)})
    return changes


def create_plan_draft(
    session: Session,
    plan_data: dict[str, Any],
    *,
    rendered_markdown: str,
    planner_metadata: dict[str, Any] | None = None,
) -> PlanVersion:
    """Create an immutable draft version from validated planner output."""

    validate_plan_json_content(plan_data)
    if planner_metadata and planner_metadata.get("input_snapshot"):
        from garmin_training.planning_inputs import validate_proposal, ensure_snapshot_current
        ensure_snapshot_current(session, planner_metadata["input_snapshot"])
        validate_proposal(plan_data, planner_metadata["input_snapshot"], revision_scope=planner_metadata.get("revision_scope"))
        if planner_metadata.get('revision_scope'):
            from garmin_training.planning_inputs import validate_revision_scope
            validate_revision_scope(plan_data, planner_metadata['input_snapshot'], planner_metadata['revision_scope'])
    start = date.fromisoformat(plan_data["week_start"])
    end = date.fromisoformat(plan_data["week_end"])
    plan = session.scalar(
        select(TrainingPlan)
        .where(TrainingPlan.start_date == start, TrainingPlan.end_date == end)
        .options(selectinload(TrainingPlan.versions).selectinload(PlanVersion.sessions))
    )
    if plan is None:
        plan = TrainingPlan(start_date=start, end_date=end, status="draft")
        session.add(plan)
        session.flush()

    previous = accepted_version(plan)
    if previous and previous.planner_metadata.get("guided_plan") and not (planner_metadata or {}).get("guided_plan"):
        # Manual edits and ordinary weekly revisions retain their parent plan's
        # configuration, so the guided workflow remains available afterward.
        planner_metadata = {**(planner_metadata or {}), "guided_plan": previous.planner_metadata["guided_plan"]}
    previous_sessions = list(previous.sessions) if previous else []
    used_predecessors = set()
    outlook_links = []
    version = PlanVersion(
        training_plan=plan,
        version_number=max((item.version_number for item in plan.versions), default=0) + 1,
        status="draft",
        focus=plan_data["focus"],
        main_risk=plan_data["main_risk"],
        rationale=plan_data["rationale"],
        load_check=plan_data["load_check"],
        risk_flags=plan_data["risk_flags"],
        adjustments=plan_data["adjustments"],
        rendered_markdown=rendered_markdown,
        planner_metadata=planner_metadata or {},
    )
    for item in plan_data["sessions"]:
        scheduled_date = date.fromisoformat(item["date"])
        source_id = item.get("source_session_id")
        candidates = [old for old in previous_sessions if (
            str(old.id) == source_id if source_id else (
                old.scheduled_date == scheduled_date
                and old.session_type == item["type"]
                and old.template_id == item["template_id"]
            )
        )]
        if source_id and len(candidates) != 1:
            raise ValueError("source_session_id must reference the accepted version")
        if len(candidates) > 1:
            raise ValueError("Ambiguous session lineage; provide source_session_id")
        predecessor = candidates[0] if candidates else None
        if predecessor and predecessor.id in used_predecessors:
            raise ValueError("A source session may only be used once per version")
        if predecessor:
            used_predecessors.add(predecessor.id)
        planned = PlannedSession(
            supersedes=predecessor,
            scheduled_date=scheduled_date,
            scheduled_time=time.fromisoformat(item["scheduled_time"]) if item.get("scheduled_time") else None,
            name=item["session"],
            template_id=item["template_id"],
            session_type=item["type"],
            intensity=item["intensity"],
            planned_duration_min=item["duration_min"],
            lower_body_load=item["lower_body_load"],
            exercises=item["exercises"],
            run_format=item["run_format"],
            purpose=item["purpose"],
            fallback=item["fallback"],
            is_fixed=bool(item.get("is_fixed", False)),
            calendar_request_id=UUID(item["calendar_request_id"]) if item.get("calendar_request_id") else None,
            workout=item.get("workout"),
        )
        version.sessions.append(planned)
        if item.get("outlook_intention_id"):
            outlook_links.append((item["outlook_intention_id"], planned))
    session.add(version)
    session.flush()
    if outlook_links:
        version.planner_metadata = {
            **version.planner_metadata,
            "outlook_session_links": [
                {
                    "outlook_intention_id": intention_id,
                    "planned_session_id": str(planned.id),
                }
                for intention_id, planned in outlook_links
            ],
        }
        session.flush()
    return version


def replace_plan_draft(session, draft_id, plan_data, *, rendered_markdown, planner_metadata):
    """Supersede an unaccepted draft only after its replacement is validated.

    Draft ancestry is separate from prescription lineage, which still references
    the accepted version. Caller owns the transaction and rollback.
    """
    draft = get_plan_version(session, draft_id)
    _plan_with_versions(session, draft.training_plan_id)
    session.refresh(draft)
    if draft.status != 'draft':
        raise ValueError('This draft changed or was discarded. Reopen the current draft.')
    if planner_metadata.get('input_snapshot') != draft.planner_metadata.get('input_snapshot'):
        raise ValueError('Draft revision must retain its original input snapshot. Generate a fresh proposal.')
    if (plan_data['week_start'], plan_data['week_end']) != (
            draft.training_plan.start_date.isoformat(), draft.training_plan.end_date.isoformat()):
        raise ValueError('Draft revision must retain the week dates')
    version = create_plan_draft(session, plan_data, rendered_markdown=rendered_markdown,
        planner_metadata={**planner_metadata, 'parent_draft_version_id': str(draft.id)})
    draft.status = 'superseded'
    for revision in session.scalars(select(RevisionRequest).where(
            RevisionRequest.to_version_id == draft.id, RevisionRequest.status == 'pending')):
        revision.to_version = version
    session.flush()
    return version


def request_revision(
    session: Session,
    plan_id: UUID,
    feedback: str,
    *,
    recovery_checkin: RecoveryCheckIn | None = None,
) -> RevisionRequest:
    """Record revision intent against the currently accepted version."""

    if not feedback.strip():
        raise ValueError("Revision feedback cannot be empty")
    plan = _plan_with_versions(session, plan_id)
    current = accepted_version(plan)
    if current is None or plan.status != "active":
        raise ValueError("A revision requires an active accepted plan version")
    pending = session.scalar(
        select(RevisionRequest).where(
            RevisionRequest.training_plan_id == plan.id,
            RevisionRequest.status == "pending",
        )
    )
    if pending is not None:
        raise ValueError("This plan already has a pending revision request")

    revision = RevisionRequest(
        training_plan=plan,
        from_version=current,
        recovery_checkin=recovery_checkin,
        feedback=feedback.strip(),
        status="pending",
    )
    session.add(revision)
    session.flush()
    return revision


def attach_revision_draft(
    session: Session,
    revision_id: UUID,
    plan_data: dict[str, Any],
    *,
    rendered_markdown: str,
    planner_metadata: dict[str, Any] | None = None,
) -> PlanVersion:
    """Create and attach a draft produced for a pending revision request."""

    revision = session.get(RevisionRequest, revision_id)
    if revision is None:
        raise ValueError(f"Revision request not found: {revision_id}")
    if revision.status != "pending" or revision.to_version_id is not None:
        raise ValueError("Revision request is not awaiting a draft")

    plan = _plan_with_versions(session, revision.training_plan_id)
    current = accepted_version(plan)
    if plan.status != "active" or current is None or current.id != revision.from_version_id:
        raise ValueError("Revision request no longer targets the active accepted version")
    if (
        plan_data.get("week_start") != plan.start_date.isoformat()
        or plan_data.get("week_end") != plan.end_date.isoformat()
    ):
        raise ValueError("A revision must preserve the training plan date range")

    version = create_plan_draft(
        session,
        plan_data,
        rendered_markdown=rendered_markdown,
        planner_metadata=planner_metadata,
    )
    revision.to_version = version
    session.flush()
    return version


def fail_revision_request(session: Session, revision_id: UUID, details: str) -> None:
    """Record a failed LLM revision attempt so a later retry is not blocked."""

    revision = session.get(RevisionRequest, revision_id)
    if revision is None:
        raise ValueError(f"Revision request not found: {revision_id}")
    if revision.status == "pending":
        revision.status = "failed"
        revision.failure_details = details
    session.flush()


def discard_plan_version(session: Session, version_id: UUID) -> None:
    """Remove a draft from consideration and cancel its pending revision."""

    version = session.get(PlanVersion, version_id)
    if version is None:
        raise ValueError(f"Plan version not found: {version_id}")
    if version.status != "draft":
        raise ValueError("Only a draft plan version can be discarded")
    version.status = "superseded"
    linked_revision = session.scalar(
        select(RevisionRequest).where(RevisionRequest.to_version_id == version.id)
    )
    if linked_revision is not None and linked_revision.status == "pending":
        linked_revision.status = "cancelled"
    session.flush()


def accept_plan_version(session: Session, version_id: UUID, *, activate_plan: bool = True) -> PlanVersion:
    """Atomically make a draft the accepted version and activate its plan."""

    version = session.get(PlanVersion, version_id)
    if version is None:
        raise ValueError(f"Plan version not found: {version_id}")
    if version.status == "accepted":
        return version
    if version.status != "draft":
        raise ValueError("Only a draft plan version can be accepted")

    plan = _plan_with_versions(session, version.training_plan_id)
    validate_plan_json_content(plan_version_to_json(version))
    if version.planner_metadata.get("input_snapshot"):
        from garmin_training.planning_inputs import ensure_snapshot_current, validate_proposal
        ensure_snapshot_current(session, version.planner_metadata["input_snapshot"])
        payload = plan_version_to_json(version)
        for item, stored in zip(payload["sessions"], sorted(version.sessions,
                               key=lambda s: (s.scheduled_date, s.scheduled_time or time.min))):
            if stored.supersedes_session_id:
                item["source_session_id"] = str(stored.supersedes_session_id)
        validate_proposal(payload, version.planner_metadata["input_snapshot"], revision_scope=version.planner_metadata.get("revision_scope"))
        if version.planner_metadata.get('revision_scope'):
            from garmin_training.planning_inputs import validate_revision_scope
            validate_revision_scope(payload, version.planner_metadata['input_snapshot'], version.planner_metadata['revision_scope'])
    # A revision may change upcoming work, but must preserve recorded sessions.
    from garmin_training.training_feedback import get_session_outcome

    previous = accepted_version(plan)
    if previous:
        fields = ("scheduled_date", "scheduled_time", "name", "template_id", "session_type",
                  "intensity", "planned_duration_min", "lower_body_load", "exercises", "run_format", "workout")
        successors = {item.supersedes_session_id: item for item in version.sessions}
        for old in previous.sessions:
            outcome = get_session_outcome(session, old)
            if outcome is not None and outcome.status in {"completed", "modified"}:
                replacement = successors.get(old.id)
                if replacement is None or any(getattr(old, field) != getattr(replacement, field) for field in fields):
                    raise ValueError("A draft must preserve sessions with recorded completed/modified outcomes")
    affected_plan_ids = [plan.id]
    for other_plan in (session.scalars(
        select(TrainingPlan).where(
            TrainingPlan.status == "active",
            TrainingPlan.id != plan.id,
        )
    ) if activate_plan else []):
        other_plan.status = "superseded"
        affected_plan_ids.append(other_plan.id)

    for other_version in plan.versions:
        if other_version.id != version.id and other_version.status in {"accepted", "draft"}:
            other_version.status = "superseded"
    session.flush()

    version.status = "accepted"
    if activate_plan:
        plan.status = "active"
    for revision in session.scalars(select(RevisionRequest).where(
        RevisionRequest.training_plan_id.in_(affected_plan_ids),
        RevisionRequest.status == "pending",
    )):
        revision.status = "completed" if revision.to_version_id == version.id else "cancelled"
        if revision.status == "cancelled" and revision.to_version is not None:
            revision.to_version.status = "superseded"
    session.flush()
    return version


def resettable_sessions(version, outcomes, start, end):
    """Identify only generated, unperformed prescriptions in the selected dates."""
    return [item for item in version.sessions if start <= item.scheduled_date <= end
            and not item.calendar_request_id and not item.is_fixed
            and not (outcomes.get(item.id) and outcomes[item.id].status in {'completed', 'modified'})]


def clear_accepted_plan(session: Session, version_id: UUID, *, week_start: date | None = None) -> PlanVersion:
    """Versioned reset, scoped to exactly the selected accepted plan window.

    Deliberately leaves targets unmet: this is a user reset, not an AI proposal.
    No calendar, target, goal or outcome rows are changed. Removed generated
    work is eligible for future planning; existing manual deletion memory stays.
    """
    from garmin_training.training_feedback import get_session_outcome
    from garmin_training.plan_rendering import render_plan_markdown
    from garmin_training.planning_inputs import load_input_snapshot

    current = get_plan_version(session, version_id)
    plan = _plan_with_versions(session, current.training_plan_id)
    session.refresh(current)
    if current.status != 'accepted':
        raise ValueError('The accepted week changed. Reopen it before clearing the plan.')
    start, end = plan.start_date, plan.end_date
    if week_start is not None:
        from garmin_training.calendar_requests import CalendarWorkoutRequest
        start = CalendarWorkoutRequest.require_monday(CalendarWorkoutRequest.require_calendar_date(week_start))
        end = start + timedelta(days=6)
        if start > plan.end_date or end < plan.start_date:
            raise ValueError('The selected week does not overlap this accepted plan. Reopen the intended week.')
    outcomes = {item.id: get_session_outcome(session, item) for item in current.sessions}
    remove_ids = {item.id for item in resettable_sessions(current, outcomes, start, end)}
    payload = plan_version_to_json(current)
    retained = []
    for item, stored in zip(payload['sessions'], sorted(current.sessions,
            key=lambda s: (s.scheduled_date, s.scheduled_time or time.min))):
        if stored.id not in remove_ids:
            retained.append({**item, 'source_session_id': str(stored.id)})
    payload.update(sessions=retained, load_check={}, risk_flags={}, adjustments={},
                   rationale='User cleared generated planning for this week. Fixed workouts and factual history remain; weekly targets may need a new plan.')
    reset = create_plan_draft(session, payload, rendered_markdown=render_plan_markdown(payload),
        planner_metadata={'operation': 'clear_accepted_plan', 'from_version_id': str(current.id),
                          'reset_date_range': [start.isoformat(), end.isoformat()],
                          'manual_removed': current.planner_metadata.get('manual_removed', []),
                          'cleared_input_snapshot': load_input_snapshot(session, plan.start_date, plan.end_date)})
    # Keep the selected week's active/superseded status and all other weeks intact.
    return accept_plan_version(session, reset.id, activate_plan=False)
