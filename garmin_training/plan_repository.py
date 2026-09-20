from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import json
import re
from pathlib import Path
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from garmin_training.db.models import PlanVersion, PlannedSession, TrainingPlan
from garmin_training.planning import validate_plan_json_content


@dataclass(frozen=True)
class PlanImportResult:
    plans_created: int = 0
    versions_created: int = 0
    sessions_created: int = 0
    files_skipped: int = 0


def _read_plan(path: Path) -> dict:
    plan = json.loads(path.read_text())
    validate_plan_json_content(plan)
    return plan


def _rendered_markdown(json_path: Path) -> str:
    markdown_path = json_path.with_suffix(".md")
    return markdown_path.read_text() if markdown_path.exists() else ""


def _source_files(plan: TrainingPlan) -> set[str]:
    return {
        str(Path(version.planner_metadata["source_file"]).resolve())
        for version in plan.versions
        if version.planner_metadata.get("source_file")
    }


def import_plan_files(session: Session, paths: Iterable[Path]) -> PlanImportResult:
    """Import legacy plan JSON as immutable plan versions.

    The caller owns the transaction. Re-importing the same source files is safe.
    """

    plans_created = versions_created = sessions_created = files_skipped = 0
    parsed = []
    for path in paths:
        if re.search(r"_v\d+$", path.stem):
            # Database exports are not legacy imports or evidence of approval.
            files_skipped += 1
            continue
        parsed.append((path, _read_plan(path)))
    parsed.sort(key=lambda item: (item[0].stem.count("_revised"), item[0].name))
    new_plans: list[TrainingPlan] = []
    had_active_plan = session.scalar(select(TrainingPlan.id).where(TrainingPlan.status == "active")) is not None

    for path, plan_data in parsed:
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
            plans_created += 1
            new_plans.append(plan)

        source_file = str(path.resolve())
        if source_file in _source_files(plan):
            files_skipped += 1
            continue

        bootstrap = plan in new_plans
        accepted_versions = [version for version in plan.versions if version.status == "accepted"] if bootstrap else []
        for version in accepted_versions:
            version.status = "superseded"
        if accepted_versions:
            session.flush()

        previous_sessions = [
            planned_session
            for version in plan.versions
            for planned_session in version.sessions
            if version.version_number == max(existing.version_number for existing in plan.versions)
        ] if plan.versions else []

        version = PlanVersion(
            training_plan=plan,
            version_number=max((existing.version_number for existing in plan.versions), default=0) + 1,
            status="accepted" if bootstrap else "draft",
            focus=plan_data["focus"],
            main_risk=plan_data["main_risk"],
            rationale=plan_data["rationale"],
            load_check=plan_data["load_check"],
            risk_flags=plan_data["risk_flags"],
            adjustments=plan_data["adjustments"],
            rendered_markdown=_rendered_markdown(path),
            planner_metadata={"source_file": source_file, "imported_from": "legacy_json"},
        )

        for session_data in plan_data["sessions"]:
            scheduled_date = date.fromisoformat(session_data["date"])
            matches = [item for item in previous_sessions if (
                item.scheduled_date == scheduled_date
                and item.session_type == session_data["type"]
                and item.template_id == session_data["template_id"]
                and item.name == session_data["session"]
            )]
            if not matches:
                matches = [item for item in previous_sessions if item.scheduled_date == scheduled_date]
            predecessor = matches[0] if len(matches) == 1 else None
            if predecessor is not None:
                previous_sessions.remove(predecessor)
            version.sessions.append(
                PlannedSession(
                    supersedes=predecessor,
                    scheduled_date=scheduled_date,
                    name=session_data["session"],
                    template_id=session_data["template_id"],
                    session_type=session_data["type"],
                    intensity=session_data["intensity"],
                    planned_duration_min=session_data["duration_min"],
                    lower_body_load=session_data["lower_body_load"],
                    exercises=session_data["exercises"],
                    run_format=session_data["run_format"],
                    purpose=session_data["purpose"],
                    fallback=session_data["fallback"],
                    is_fixed=False,
                )
            )

        session.add(version)
        session.flush()
        versions_created += 1
        sessions_created += len(version.sessions)

    if new_plans:
        latest_plan = max(new_plans, key=lambda item: (item.end_date, item.start_date))
        for plan in new_plans:
            plan.status = "active" if plan is latest_plan and not had_active_plan else "superseded"

    return PlanImportResult(
        plans_created=plans_created,
        versions_created=versions_created,
        sessions_created=sessions_created,
        files_skipped=files_skipped,
    )
