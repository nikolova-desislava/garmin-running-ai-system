from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace
import pytest

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from garmin_training.db.base import Base
from garmin_training.db.models import PlanVersion, RevisionRequest
from garmin_training.planning import generate_training_plan, revise_training_plan
from garmin_training.planning_lifecycle import accept_plan_version, create_plan_draft, request_revision
from garmin_training.training_feedback import create_recovery_checkin, record_session_outcome


def plan_payload(session_name: str) -> dict:
    return {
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


def response_text(payload: dict) -> str:
    return (
        "# Weekly Training Plan\n\n"
        "## Summary\n"
        f"- Focus: {payload['focus']}\n\n"
        "```plan_json\n"
        f"{json.dumps(payload)}\n"
        "```\n"
    )


from planner_fakes import FakeResponses


def test_generation_revision_and_acceptance_use_database_versions(tmp_path, monkeypatch, feedback_clock) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'plans.db'}")
    Base.metadata.create_all(engine)
    fake_responses = FakeResponses(
        [
            response_text(plan_payload("Easy run")),
            response_text(plan_payload("Easy run")),
        ]
    )
    fake_client = SimpleNamespace(responses=fake_responses)

    monkeypatch.setattr("garmin_training.db.create_db_engine", lambda: engine)
    monkeypatch.setattr("garmin_training.planning.openai_client", lambda: fake_client)
    monkeypatch.setattr("garmin_training.planning.load_planning_context", lambda: "Synthetic planning context")
    monkeypatch.setattr("garmin_training.planning.format_workout_menu", lambda: "Easy run")
    monkeypatch.setattr("garmin_training.planning.format_exercise_selection_guide", lambda: "Test exercise guide")
    monkeypatch.setattr(
        "garmin_training.planning.planning_window_dates",
        lambda _window: (__import__("datetime").date(2026, 9, 21), __import__("datetime").date(2026, 9, 27)),
    )
    monkeypatch.setattr(
        "garmin_training.planning.plan_output_path",
        lambda start, end, suffix="": tmp_path / f"training_plan_{start}_to_{end}{suffix}.md",
    )

    generated = generate_training_plan()
    assert generated.version_number == 1
    assert generated.status == "draft"
    assert generated.markdown_path.name.endswith("_v1.md")

    with Session(engine) as session:
        accept_plan_version(session, generated.version_id)
        accepted = session.get(PlanVersion, generated.version_id)
        record_session_outcome(
            session,
            accepted.sessions[0].id,
            status="modified",
            actual_duration_min=20,
            perceived_exertion=6,
            change_reason="Legs felt tired",
            feeling="weak",
            weak_reasons=["sore_muscles"],
        )
        create_recovery_checkin(
            session,
            energy=3,
            leg_freshness=2,
            sleep_quality=4,
            motivation=4,
            notes="Prefer a lighter session.",
        )
        session.commit()

    revised = revise_training_plan("Make Monday shorter")
    assert revised.version_number == 2
    assert revised.status == "draft"
    assert revised.markdown_path.name.endswith("_v2.md")
    revision_prompt = fake_responses.calls[1]["input"]
    assert "Legs felt tired" in revision_prompt
    assert "Prefer a lighter session." in revision_prompt
    assert "Felt weak" in revision_prompt
    assert "user-reported reasons: Sore muscles" in revision_prompt
    assert "Do not infer pace targets" in revision_prompt

    with Session(engine) as session:
        versions = session.scalars(select(PlanVersion).order_by(PlanVersion.version_number)).all()
        revision = session.scalar(select(RevisionRequest))
        assert [version.status for version in versions] == ["accepted", "draft"]
        assert revision is not None and revision.status == "pending"
        assert revision.to_version_id == revised.version_id

        accept_plan_version(session, revised.version_id)
        session.commit()

        assert versions[0].status == "superseded"
        assert versions[1].status == "accepted"
        assert revision.status == "completed"


@pytest.mark.parametrize("failed_step", ["load_planning_context", "format_workout_menu", "openai_client"])
def test_revision_setup_failure_does_not_block_retry(tmp_path, monkeypatch, failed_step):
    engine = create_engine(f"sqlite:///{tmp_path / 'failure.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        first = create_plan_draft(session, plan_payload("Easy run"), rendered_markdown="")
        accept_plan_version(session, first.id)
        plan_id = first.training_plan_id
        session.commit()
    monkeypatch.setattr("garmin_training.db.create_db_engine", lambda: engine)
    # This setup-failure regression must not depend on a developer's API key or
    # private planning files before it reaches the step being tested.
    monkeypatch.setattr("garmin_training.planning.openai_client", lambda: SimpleNamespace(
        responses=SimpleNamespace(create=lambda **kwargs: pytest.fail("Setup must fail before a provider request")),
    ))
    monkeypatch.setattr("garmin_training.planning.load_planning_context", lambda: "Synthetic context")
    monkeypatch.setattr("garmin_training.planning.format_workout_menu", lambda: "Synthetic menu")
    def fail():
        raise RuntimeError("Setup failed")
    monkeypatch.setattr(f"garmin_training.planning.{failed_step}", fail)
    with pytest.raises(RuntimeError, match="Setup failed"):
        revise_training_plan("Please revise")
    with Session(engine) as session:
        assert session.scalar(select(RevisionRequest)).status == "failed"
        assert request_revision(session, plan_id, "Retry").status == "pending"


def test_generation_rejects_wrong_requested_window_before_saving(monkeypatch):
    from garmin_training.planning import _store_draft_and_export

    def unexpected_database_access():
        pytest.fail("A rejected window must not access the database")
    monkeypatch.setattr("garmin_training.db.create_db_engine", unexpected_database_access)
    with pytest.raises(ValueError, match="requested date range"):
        _store_draft_and_export(
            response_text(plan_payload("Run")), planner_metadata={},
            expected_window=(date(2026, 9, 28), date(2026, 10, 4)),
        )
