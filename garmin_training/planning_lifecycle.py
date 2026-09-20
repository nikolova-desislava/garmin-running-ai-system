from __future__ import annotations

from datetime import date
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
            selectinload(TrainingPlan.versions)
            .selectinload(PlanVersion.sessions)
            .selectinload(PlannedSession.outcome)
        )
    ).all()
    if len(active_plans) > 1:
        raise RuntimeError("More than one active training plan exists")
    return active_plans[0] if active_plans else None


def create_plan_draft(
    session: Session,
    plan_data: dict[str, Any],
    *,
    rendered_markdown: str,
    planner_metadata: dict[str, Any] | None = None,
) -> PlanVersion:
    """Create an immutable draft version from validated planner output."""

    validate_plan_json_content(plan_data)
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
    previous_sessions = {
        planned_session.scheduled_date: planned_session
        for planned_session in (previous.sessions if previous else [])
    }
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
        version.sessions.append(
            PlannedSession(
                supersedes=previous_sessions.get(scheduled_date),
                scheduled_date=scheduled_date,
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
            )
        )
    session.add(version)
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
    if current is None:
        raise ValueError("A revision requires an accepted plan version")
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


def accept_plan_version(session: Session, version_id: UUID) -> PlanVersion:
    """Atomically make a draft the accepted version and activate its plan."""

    version = session.get(PlanVersion, version_id)
    if version is None:
        raise ValueError(f"Plan version not found: {version_id}")
    if version.status == "accepted":
        return version
    if version.status != "draft":
        raise ValueError("Only a draft plan version can be accepted")

    plan = _plan_with_versions(session, version.training_plan_id)
    for other_plan in session.scalars(
        select(TrainingPlan).where(
            TrainingPlan.status == "active",
            TrainingPlan.id != plan.id,
        )
    ):
        other_plan.status = "superseded"

    for other_version in plan.versions:
        if other_version.id != version.id and other_version.status in {"accepted", "draft"}:
            other_version.status = "superseded"
    session.flush()

    version.status = "accepted"
    plan.status = "active"
    linked_revision = session.scalar(
        select(RevisionRequest).where(RevisionRequest.to_version_id == version.id)
    )
    if linked_revision is not None:
        linked_revision.status = "completed"
    session.flush()
    return version
