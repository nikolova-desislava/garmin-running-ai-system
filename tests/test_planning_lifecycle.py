from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from garmin_training.db.base import Base
from garmin_training.db.models import TrainingPlan
from garmin_training.planning_lifecycle import (
    accept_plan_version,
    accepted_version,
    attach_revision_draft,
    create_plan_draft,
    compare_plan_versions,
    discard_plan_version,
    get_active_plan,
    request_revision,
)


def sample_plan(session_name: str = "Easy run") -> dict:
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


def test_plan_revision_acceptance_lifecycle() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        first = create_plan_draft(
            session,
            sample_plan(),
            rendered_markdown="# Version 1",
            planner_metadata={"model": "test-model"},
        )
        assert first.version_number == 1
        assert first.status == "draft"
        assert get_active_plan(session) is None

        accept_plan_version(session, first.id)
        session.commit()
        plan = session.get(TrainingPlan, first.training_plan_id)
        assert plan is not None and plan.status == "active"
        assert accepted_version(plan) is first

        revision = request_revision(session, plan.id, "Make Monday shorter")
        second = attach_revision_draft(
            session,
            revision.id,
            sample_plan("Short easy run"),
            rendered_markdown="# Version 2",
        )
        assert second.version_number == 2
        assert second.status == "draft"
        assert second.sessions[0].supersedes_session_id == first.sessions[0].id

        accept_plan_version(session, second.id)
        session.commit()

        active = get_active_plan(session)
        assert active is not None and active.id == plan.id
        assert first.status == "superseded"
        assert second.status == "accepted"
        assert revision.status == "completed"


def test_accepting_new_plan_supersedes_previous_active_plan() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        first = create_plan_draft(session, sample_plan(), rendered_markdown="# First")
        accept_plan_version(session, first.id)

        next_week = sample_plan()
        next_week["week_start"] = "2026-09-28"
        next_week["week_end"] = "2026-10-04"
        next_week["sessions"][0]["date"] = "2026-09-28"
        second = create_plan_draft(session, next_week, rendered_markdown="# Second")
        accept_plan_version(session, second.id)
        session.commit()

        assert first.training_plan.status == "superseded"
        assert second.training_plan.status == "active"
        assert get_active_plan(session).id == second.training_plan.id


def test_discarding_revision_draft_cancels_request() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        first = create_plan_draft(session, sample_plan(), rendered_markdown="# First")
        accept_plan_version(session, first.id)
        revision = request_revision(session, first.training_plan_id, "Try a shorter run")
        draft = attach_revision_draft(
            session,
            revision.id,
            sample_plan("Short run"),
            rendered_markdown="# Draft",
        )

        discard_plan_version(session, draft.id)
        session.commit()

        assert first.status == "accepted"
        assert draft.status == "superseded"
        assert revision.status == "cancelled"


def test_explicit_lineage_handles_same_day_sessions_and_moves():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        payload = sample_plan()
        payload["sessions"].append({**payload["sessions"][0], "session": "Evening run"})
        first = create_plan_draft(session, payload, rendered_markdown="")
        accept_plan_version(session, first.id)
        with pytest.raises(ValueError, match="Ambiguous session lineage"):
            with session.begin_nested():
                create_plan_draft(session, payload, rendered_markdown="")
        for item, stored in zip(payload["sessions"], first.sessions):
            item["source_session_id"] = str(stored.id)
        payload["sessions"][1].update(date="2026-09-22", day="Tuesday")
        draft = create_plan_draft(session, payload, rendered_markdown="")
        assert [item.supersedes_session_id for item in draft.sessions] == [item.id for item in first.sessions]


@pytest.mark.parametrize("attach_first", [False, True])
def test_accepting_alternative_cancels_obsolete_revision(attach_first):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        first = create_plan_draft(session, sample_plan(), rendered_markdown="")
        accept_plan_version(session, first.id)
        request = request_revision(session, first.training_plan_id, "Shorter please")
        if attach_first:
            obsolete = attach_revision_draft(session, request.id, sample_plan(), rendered_markdown="")
        alternative = create_plan_draft(session, sample_plan(), rendered_markdown="")
        accept_plan_version(session, alternative.id)
        assert request.status == "cancelled"
        if attach_first:
            assert obsolete.status == "superseded"
        with pytest.raises(ValueError, match="not awaiting a draft"):
            attach_revision_draft(session, request.id, sample_plan(), rendered_markdown="")
        assert request_revision(session, first.training_plan_id, "Try again").status == "pending"


@pytest.mark.parametrize("change, message", [
    ({"date": "2030-01-01"}, "outside"),
    ({"day": "Tuesday"}, "weekday"),
])
def test_draft_rejects_invalid_session_dates(change, message):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    payload = sample_plan()
    payload["sessions"][0].update(change)
    with Session(engine) as session, pytest.raises(ValueError, match=message):
        create_plan_draft(session, payload, rendered_markdown="")


@pytest.mark.parametrize("field, changed", [
    ("run_format", "20 minutes run/walk"),
    ("exercises", [{"name": "Calf raise", "sets": 3}]),
    ("fallback", "Walk instead"),
    ("is_fixed", True),
    ("scheduled_time", "18:00:00"),
])
def test_comparison_reports_prescription_changes_on_multi_session_days(field, changed):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        payload = sample_plan()
        payload["sessions"].append({**payload["sessions"][0], "session": "Evening run"})
        first = create_plan_draft(session, payload, rendered_markdown="")
        payload["sessions"][0][field] = changed
        draft = create_plan_draft(session, payload, rendered_markdown="")
        changes = compare_plan_versions(first, draft)
        assert len(changes) == 1
        assert field in changes[0]["proposed"]
        assert "Evening run" in changes[0]["proposed"]
        assert "Easy run" in changes[0]["proposed"]
        assert changes[0]["accepted"] != changes[0]["proposed"]
