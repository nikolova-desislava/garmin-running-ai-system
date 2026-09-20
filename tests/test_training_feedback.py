from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from garmin_training.db.base import Base
from garmin_training.db.models import SessionOutcome
from garmin_training.planning_lifecycle import accept_plan_version, create_plan_draft
from garmin_training.training_feedback import (
    create_recovery_checkin,
    format_recent_feedback_context,
    get_recent_checkins,
    get_recent_outcomes,
    get_today_sessions,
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


def test_outcomes_and_checkins_feed_planning_context() -> None:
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
