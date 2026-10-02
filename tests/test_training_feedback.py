from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from garmin_training.db.base import Base
from garmin_training.db.models import SessionOutcome
from garmin_training.planning_lifecycle import accept_plan_version, accepted_version, create_plan_draft, get_active_plan
from garmin_training.training_feedback import (
    create_recovery_checkin,
    format_recent_feedback_context,
    get_recent_checkins,
    get_recent_outcomes,
    get_today_sessions,
    get_session_outcome,
    latest_recovery_checkin,
    record_session_outcome,
)


def plan_payload() -> dict:
    return {
        "week_start": "2026-09-21",
        "week_end": "2026-09-27",
        "focus": "HYROX preparation",
        "main_risk": "Leg fatigue",
        "sessions": [
            {
                "day": "Monday",
                "date": "2026-09-21",
                "session": "Easy run",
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


def test_outcomes_and_checkins_feed_planning_context(feedback_clock) -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        version = create_plan_draft(session, plan_payload(), rendered_markdown="# Plan")
        accept_plan_version(session, version.id)
        planned_session = get_today_sessions(session, on_date=date(2026, 9, 21))[0]

        outcome = record_session_outcome(
            session,
            planned_session.id,
            status="modified",
            actual_date=date(2026, 9, 21),
            actual_duration_min=20,
            perceived_intensity="moderate",
            perceived_exertion=6,
            change_reason="Legs felt tired",
        )
        checkin = create_recovery_checkin(
            session,
            checked_in_at=datetime(2026, 9, 21, 8, tzinfo=timezone.utc),
            energy=3,
            leg_freshness=2,
            sleep_quality=4,
            motivation=4,
            available_time_min=45,
            notes="Prefer a lighter session.",
        )
        session.commit()

        record_session_outcome(
            session,
            planned_session.id,
            status="completed",
            actual_date=date(2026, 9, 21),
            actual_duration_min=22,
            perceived_intensity="moderate",
            perceived_exertion=5,
        )
        session.commit()

        assert session.scalar(select(func.count()).select_from(SessionOutcome)) == 1
        assert outcome.status == "completed"
        assert get_recent_outcomes(session, as_of=date(2026, 9, 21)) == [outcome]
        assert get_recent_checkins(session, as_of=date(2026, 9, 21)) == [checkin]

        context = format_recent_feedback_context(session)
        assert "Easy run — completed, 22 min, RPE 5/10" in context
        assert "energy 3/5, legs 2/5, sleep 4/5, motivation 4/5" in context
        assert "Prefer a lighter session." in context


def test_outcome_survives_two_revisions_without_duplicate_history():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        first = create_plan_draft(session, plan_payload(), rendered_markdown="# First")
        accept_plan_version(session, first.id)
        original = record_session_outcome(session, first.sessions[0].id, status="completed", actual_duration_min=25)
        for _ in range(2):
            draft = create_plan_draft(session, plan_payload(), rendered_markdown="# Revision")
            accept_plan_version(session, draft.id)
            assert get_session_outcome(session, draft.sessions[0]) is original
            result = record_session_outcome(session, draft.sessions[0].id, status="completed", actual_duration_min=26)
            assert result.id == original.id
        assert session.scalar(select(func.count()).select_from(SessionOutcome)) == 1
        assert original.planned_session_id == first.sessions[0].id


def test_completed_session_cannot_be_rewritten_by_acceptance():
    import pytest
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        first = create_plan_draft(session, plan_payload(), rendered_markdown="# First")
        accept_plan_version(session, first.id)
        record_session_outcome(session, first.sessions[0].id, status="completed")
        changed = plan_payload()
        changed["sessions"][0]["duration_min"] = 60
        draft = create_plan_draft(session, changed, rendered_markdown="# Changed")
        with pytest.raises(ValueError, match="preserve sessions"):
            accept_plan_version(session, draft.id)
        assert first.status == "accepted"


def test_skipped_session_has_no_performance_metrics():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        first = create_plan_draft(session, plan_payload(), rendered_markdown="")
        accept_plan_version(session, first.id)
        outcome = record_session_outcome(
            session, first.sessions[0].id, status="skipped",
            actual_duration_min=30, perceived_exertion=5, perceived_intensity="easy",
            feeling="weak", weak_reasons=["sore_muscles"],
        )
        assert outcome.actual_duration_min is outcome.perceived_exertion is outcome.perceived_intensity is None
        assert outcome.feeling is None and outcome.weak_reasons == []


def test_move_creates_accepted_schedule_version_and_preserves_original_outcome(feedback_clock):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        first = create_plan_draft(session, plan_payload(), rendered_markdown="# Original")
        accept_plan_version(session, first.id)
        outcome = record_session_outcome(
            session, first.sessions[0].id, status="moved", moved_to_date=date(2026, 9, 22),
            actual_duration_min=30, perceived_exertion=5,
            feeling="weak", weak_reasons=["sore_muscles"],
        )
        current = accepted_version(get_active_plan(session))
        assert first.status == "superseded" and current.version_number == 2
        assert first.sessions[0].scheduled_date == date(2026, 9, 21)
        assert current.sessions[0].scheduled_date == date(2026, 9, 22)
        assert "2026-09-22 (Tuesday)" in current.rendered_markdown
        assert outcome.actual_date is outcome.actual_duration_min is outcome.perceived_exertion is None
        assert outcome.feeling is None and outcome.weak_reasons == []
        assert get_today_sessions(session, on_date=date(2026, 9, 21)) == []
        result = record_session_outcome(session, current.sessions[0].id, status="completed")
        assert result.id != outcome.id and result.actual_date == date(2026, 9, 22)
        assert outcome.status == 'moved'
        assert session.scalar(select(func.count()).select_from(SessionOutcome)) == 2


def test_recent_feedback_excludes_future_and_stale_records(feedback_clock):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        first = create_plan_draft(session, plan_payload(), rendered_markdown="")
        accept_plan_version(session, first.id)
        outcome = record_session_outcome(
            session, first.sessions[0].id, status="completed", actual_date=date(2026, 9, 22),
        )
        assert get_recent_outcomes(session) == []
        outcome.actual_date = date(2026, 9, 8)
        assert get_recent_outcomes(session) == [outcome]
        outcome.actual_date = date(2026, 9, 7)
        assert get_recent_outcomes(session) == []
        ratings = dict(energy=3, leg_freshness=3, sleep_quality=3, motivation=3)
        create_recovery_checkin(session, checked_in_at=datetime(2026, 9, 7, tzinfo=timezone.utc), **ratings)
        create_recovery_checkin(session, checked_in_at=datetime(2026, 9, 21, 13, tzinfo=timezone.utc), **ratings)
        assert get_recent_checkins(session) == []
        assert latest_recovery_checkin(session) is None
        recent = create_recovery_checkin(session, checked_in_at=datetime(2026, 9, 21, 11, tzinfo=timezone.utc), **ratings)
        assert get_recent_checkins(session) == [recent]
        assert latest_recovery_checkin(session) is recent


def test_workout_feelings_survive_revision_lineage_and_remain_subjective():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        first = create_plan_draft(session, plan_payload(), rendered_markdown="# Original")
        accept_plan_version(session, first.id)
        outcome = record_session_outcome(
            session, first.sessions[0].id, status="completed", feeling="weak",
            weak_reasons=["sore_muscles", "pace_too_hard", "sore_muscles"],
        )
        outcome_id = outcome.id
        draft = create_plan_draft(session, plan_payload(), rendered_markdown="# Revised")
        accept_plan_version(session, draft.id)
        session.commit()
    with Session(engine) as session:
        current = accepted_version(get_active_plan(session))
        outcome = get_session_outcome(session, current.sessions[0])
        assert outcome.id == outcome_id and outcome.feeling == "weak"
        assert outcome.weak_reasons == ["sore_muscles", "pace_too_hard"]
        assert outcome.actual_duration_min is outcome.perceived_exertion is outcome.perceived_intensity is None
        context = format_recent_feedback_context(session, as_of=date(2026, 9, 21))
        assert "Easy run — completed, Felt weak" in context
        assert "user-reported reasons: Sore muscles, Pace felt too hard" in context
        assert "Do not infer pace targets" in context
        assert "RPE 5" not in context
    engine.dispose()


@pytest.mark.parametrize("fields, message", [
    ({"feeling": "tired"}, "Unknown workout feeling"),
    ({"feeling": "weak", "weak_reasons": ["diagnosis"]}, "Unknown reason"),
    ({"feeling": "weak", "weak_reasons": "sore_muscles"}, "Unknown reason"),
    ({"feeling": "strong", "weak_reasons": ["low_energy"]}, "require a weak feeling"),
])
def test_invalid_workout_feelings_do_not_save_outcomes(fields, message):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        first = create_plan_draft(session, plan_payload(), rendered_markdown="# Plan")
        accept_plan_version(session, first.id)
        with pytest.raises(ValueError, match=message):
            record_session_outcome(session, first.sessions[0].id, status="completed", **fields)
        assert session.scalar(select(func.count()).select_from(SessionOutcome)) == 0
    engine.dispose()
