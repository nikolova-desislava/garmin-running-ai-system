from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from garmin_training.db.base import Base
from garmin_training.db.models import PlanVersion, PlannedSession, TrainingPlan
from garmin_training.plan_repository import import_plan_files
from garmin_training.planning_lifecycle import accept_plan_version, create_plan_draft, get_active_plan
from test_planning_lifecycle import sample_plan


def _write_plan(path: Path, *, session_name: str) -> None:
    payload = {
        "week_start": "2026-09-21",
        "week_end": "2026-09-27",
        "focus": "HYROX preparation",
        "main_risk": "Leg fatigue",
        "sessions": [
            {
                "day": "Monday",
                "date": "2026-09-21",
                "session": session_name,
                "template_id": "easy_run",
                "type": "run",
                "intensity": "easy",
                "duration_min": 30,
                "lower_body_load": "low_to_medium",
                "exercises": [],
                "run_format": "30 minutes conversational",
                "purpose": "Aerobic support",
                "fallback": "Shorten if tired",
            }
        ],
        "load_check": {"runs": "1"},
        "risk_flags": {"recovery": "monitor"},
        "adjustments": {"if_tired": "shorten"},
        "rationale": "Keep the week manageable.",
    }
    path.write_text(json.dumps(payload))
    path.with_suffix(".md").write_text(f"# {session_name}\n")


def test_import_creates_version_history_and_is_idempotent(tmp_path) -> None:
    first = tmp_path / "training_plan_2026-09-21.json"
    second = tmp_path / "training_plan_2026-09-21_revised.json"
    _write_plan(first, session_name="Easy run")
    _write_plan(second, session_name="Short easy run")
    first_timestamp = datetime(2026, 9, 20, tzinfo=timezone.utc).timestamp()
    second_timestamp = datetime(2026, 9, 21, tzinfo=timezone.utc).timestamp()
    os.utime(first, (first_timestamp, first_timestamp))
    os.utime(second, (second_timestamp, second_timestamp))

    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        result = import_plan_files(session, [second, first])
        session.commit()

        assert result.plans_created == 1
        assert result.versions_created == 2
        assert result.sessions_created == 2

        plan = session.scalar(select(TrainingPlan))
        versions = session.scalars(select(PlanVersion).order_by(PlanVersion.version_number)).all()
        sessions = session.scalars(select(PlannedSession).order_by(PlannedSession.created_at)).all()

        assert plan is not None and plan.status == "active"
        assert [version.status for version in versions] == ["superseded", "accepted"]
        assert sessions[1].supersedes_session_id == sessions[0].id
        assert versions[1].rendered_markdown == "# Short easy run\n"

        repeated = import_plan_files(session, [first, second])
        session.commit()

        assert repeated.versions_created == 0
        assert repeated.files_skipped == 2
        assert len(session.scalars(select(PlanVersion)).all()) == 2


def test_reimport_does_not_reactivate_old_plan_or_accept_exports(tmp_path):
    legacy = tmp_path / "training_plan_2026-09-21.json"
    exported = tmp_path / "training_plan_2026-09-21_v2.json"
    _write_plan(legacy, session_name="Old run")
    _write_plan(exported, session_name="Unapproved run")
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        import_plan_files(session, [legacy])
        payload = sample_plan()
        payload.update(week_start="2026-09-28", week_end="2026-10-04")
        payload["sessions"][0]["date"] = "2026-09-28"
        new = create_plan_draft(session, payload, rendered_markdown="")
        accept_plan_version(session, new.id)
        result = import_plan_files(session, [legacy, exported])
        session.flush()
        assert result.files_skipped == 2
        assert result.versions_created == 0
        assert get_active_plan(session).id == new.training_plan_id
        assert len(session.scalars(select(TrainingPlan).where(TrainingPlan.status == "active")).all()) == 1


def test_new_legacy_file_cannot_replace_existing_accepted_version(tmp_path):
    legacy = tmp_path / "training_plan_revised.json"
    _write_plan(legacy, session_name="Imported suggestion")
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        accepted = create_plan_draft(session, sample_plan(), rendered_markdown="")
        accept_plan_version(session, accepted.id)
        import_plan_files(session, [legacy])
        assert accepted.status == "accepted"
        assert accepted.training_plan.versions[-1].status == "draft"
