"""Synthetic end-to-end checks for persisted four-week running outlooks."""

from datetime import date, timedelta
import os
from uuid import UUID
import pytest
from alembic import command
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from garmin_training.calendar_request_service import create_workout_request
from garmin_training.calendar_completion import complete_workout_request
from garmin_training.db.base import Base
from garmin_training.db.models import TrainingOutlookRevisionRecord
from garmin_training.planner_output import PlanOutput, SUMMARIES
from garmin_training.planning_inputs import check_input_feasibility, load_input_snapshot
from garmin_training.planning_lifecycle import accept_plan_version, create_plan_draft, plan_version_to_json
from garmin_training.running_outlook_service import (
    create_training_outlook,
    get_current_training_outlook,
)
from garmin_training.training_profile import save_training_profile
from garmin_training.weekly_targets import WeeklyTargets, save_weekly_targets
from test_calendar_request_storage import database  # noqa: F401


CUTOFF = date(2026, 10, 4)
START = date(2026, 10, 5)


@pytest.fixture
def outlook_engine():
    url = os.getenv("GARMIN_CALENDAR_TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:")
    parsed = make_url(url)
    if parsed.get_backend_name() == "postgresql":
        assert (parsed.database or "").startswith("calendar_requests_test_")
    engine = create_engine(url)
    assert not inspect(engine).get_table_names()
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


def seed_profile_and_targets(session: Session, *, mileage=True, run_days=3):
    profile = {
        "recent_run_frequency": {"runs_per_week": 3, "period_end": "2026-10-03"},
        "longest_run": {"distance_km": 10.0, "performed_on": "2026-09-28"},
        "running_benchmark": {
            "distance": "5k", "elapsed_seconds": 1500,
            "kind": "actual", "as_of": "2026-10-01",
        },
        "available_weekdays": [0, 1, 2, 3, 4, 5, 6],
        "legacy_preferences_reviewed": True,
    }
    if mileage:
        profile["mileage"] = {"average_km_per_week": 24.0, "period_end": "2026-10-03"}
    save_training_profile(session, profile, expected_revision=0, as_of=CUTOFF)
    for index in range(4):
        week = START + timedelta(days=index * 7)
        save_weekly_targets(session, WeeklyTargets(
            week_start=week,
            run_days=run_days,
            strength_days=0,
            dance_days=0,
            recovery_days=0,
        ))


def response_for(contract: PlanOutput):
    return {
        "focus": "Honor the running outlook",
        "main_risk": "Actual completed distance remains unknown",
        "requested": {},
        "target_sessions": {key: [] for key in contract.target_groups},
        "sessions": [],
        **{key: {field: "Synthetic summary" for field in fields}
           for key, fields in SUMMARIES.items()},
        "rationale": "The actionable outlook supplies running; remaining exact targets are zero.",
    }


def test_create_persist_and_link_actionable_outlook_to_weekly_draft(outlook_engine, monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return CUTOFF

    monkeypatch.setattr("garmin_training.planning_inputs.date", FixedDate)
    with Session(outlook_engine) as session:
        seed_profile_and_targets(session)
        request = create_workout_request(session, {
            "week_start": START,
            "request_date": START + timedelta(days=3),
            "workout": {"activity_type": "run", "subtype": "easy", "distance_km": 6.0},
        })
        session.commit()

    with Session(outlook_engine) as session, session.begin():
        outlook = create_training_outlook(session, START, cutoff=CUTOFF)
        revision_id = outlook.reference.revision_id

    trajectory = outlook.running_trajectory
    assert trajectory is not None
    assert [week.planning_status for week in trajectory.weeks] == [
        "actionable", "provisional", "provisional", "provisional",
    ]
    assert all(len({item.scheduled_date for item in week.sessions}) == 3
               for week in trajectory.weeks)
    assert all(round(sum(item.structure.dose_summary().explicit_distance_km
                         for item in week.sessions), 1) == 24.0
               for week in trajectory.weeks)
    linked = [item for item in trajectory.weeks[0].sessions
              if f"calendar_request:{request.id}" in item.source_commitment_ids]
    assert len(linked) == 1 and linked[0].structure.dose_summary().explicit_distance_km == 6

    with Session(outlook_engine) as session:
        snapshot = load_input_snapshot(session, START, START + timedelta(days=6), as_of=CUTOFF)
        assert snapshot["schema_version"] == 4
        assert snapshot["running_outlook"]["revision_id"] == str(revision_id)
        assert len(snapshot["running_outlook"]["actionable_sessions"]) == 3
        check_input_feasibility(session, snapshot)
        contract = PlanOutput(snapshot)
        payload = contract.assemble(response_for(contract))
        assert len([item for item in payload["sessions"] if item["type"] == "run"]) == 3

    with Session(outlook_engine) as session, session.begin():
        version = create_plan_draft(
            session,
            payload,
            rendered_markdown="Synthetic outlook-linked proposal",
            planner_metadata={"input_snapshot": snapshot, "manual_removed": []},
        )
        assert version.planner_metadata["input_snapshot"]["running_outlook"]["revision_id"] == str(revision_id)
        assert {
            item["outlook_intention_id"]
            for item in version.planner_metadata["input_snapshot"]["running_outlook"]["actionable_sessions"]
        } == {
            item["outlook_intention_id"]
            for item in snapshot["running_outlook"]["actionable_sessions"]
        }
        links = version.planner_metadata["outlook_session_links"]
        assert len(links) == 3
        assert {item["outlook_intention_id"] for item in plan_version_to_json(version)["sessions"]} == {
            item["outlook_intention_id"] for item in links
        }
        accepted = accept_plan_version(session, version.id)
        assert accepted.status == "accepted"


def test_idempotent_refresh_and_rolling_revision_preserve_overlapping_workouts(outlook_engine):
    with Session(outlook_engine) as session:
        seed_profile_and_targets(session)
        session.commit()
    with Session(outlook_engine) as session, session.begin():
        first = create_training_outlook(session, START, cutoff=CUTOFF)
    with Session(outlook_engine) as session, session.begin():
        same = create_training_outlook(session, START, cutoff=CUTOFF)
        assert same.reference.revision_id == first.reference.revision_id
        save_weekly_targets(session, WeeklyTargets(
            week_start=START + timedelta(days=28),
            run_days=3, strength_days=0, dance_days=0, recovery_days=0,
        ))
    with Session(outlook_engine) as session, session.begin():
        rolled = create_training_outlook(session, START + timedelta(days=7), cutoff=CUTOFF)

    assert rolled.reference.outlook_id == first.reference.outlook_id
    assert rolled.reference.parent_revision_id == first.reference.revision_id
    assert rolled.reference.revision_number == 2
    before = {item.scheduled_date: (item.intention_id, item.structure)
              for week in first.running_trajectory.weeks[1:]
              for item in week.sessions}
    after = {item.scheduled_date: (item.intention_id, item.structure)
             for week in rolled.running_trajectory.weeks[:3]
             for item in week.sessions}
    assert before == after
    with Session(outlook_engine) as session:
        rows = session.scalars(select(TrainingOutlookRevisionRecord).order_by(
            TrainingOutlookRevisionRecord.revision_number)).all()
        assert [row.status for row in rows] == ["superseded", "current"]


def test_unknown_distance_uses_time_and_effort_without_fabricating_kilometres(outlook_engine):
    with Session(outlook_engine) as session:
        seed_profile_and_targets(session, mileage=False, run_days=2)
        session.commit()
    with Session(outlook_engine) as session, session.begin():
        outlook = create_training_outlook(session, START, cutoff=CUTOFF)

    trajectory = outlook.running_trajectory
    assert "Average recent running distance is unknown" in trajectory.unknowns[0]
    for week in trajectory.weeks:
        assert len(week.sessions) == 2
        for intention in week.sessions:
            summary = intention.structure.dose_summary()
            assert summary.distance_coverage == "none"
            assert summary.duration_coverage == "complete"
            assert summary.explicit_duration_min > 0
            assert all(segment.intensity.effort.minimum >= 2
                       for segment in intention.structure.segments)


def test_outlook_requires_an_explicit_or_saved_run_count(outlook_engine):
    with Session(outlook_engine) as session:
        save_training_profile(session, {
            "mileage": {"average_km_per_week": 10.0, "period_end": "2026-10-03"},
            "legacy_preferences_reviewed": True,
        }, expected_revision=0, as_of=CUTOFF)
        session.commit()
    with Session(outlook_engine) as session, session.begin():
        with pytest.raises(ValueError, match="Set the selected week's Run days target"):
            create_training_outlook(session, START, cutoff=CUTOFF)


def test_completed_run_without_actual_distance_does_not_become_zero_remaining_volume(
    outlook_engine,
):
    with Session(outlook_engine) as session:
        seed_profile_and_targets(session)
        completed = create_workout_request(session, {
            "week_start": START,
            "request_date": START + timedelta(days=1),
            "workout": {"activity_type": "run", "subtype": "easy", "distance_km": 6.0},
        })
        complete_workout_request(session, completed.id, as_of=START + timedelta(days=2))
        session.commit()
    with Session(outlook_engine) as session, session.begin():
        outlook = create_training_outlook(
            session, START, cutoff=START + timedelta(days=2)
        )

    week = outlook.running_trajectory.weeks[0]
    assert week.completed_run_days == 1 and len(week.sessions) == 2
    assert all(item.structure.dose_summary().distance_coverage == "none"
               for item in week.sessions)
    assert any("without explicit actual distance" in item
               for item in outlook.running_trajectory.unknowns)


def test_explicit_zero_run_target_remains_zero(outlook_engine):
    with Session(outlook_engine) as session:
        seed_profile_and_targets(session, run_days=0)
        session.commit()
    with Session(outlook_engine) as session, session.begin():
        outlook = create_training_outlook(session, START, cutoff=CUTOFF)

    for week in outlook.running_trajectory.weeks:
        assert week.requested_run_days == 0 and not week.sessions
        volume = next(item for item in week.decisions if item.dimension == "weekly_volume")
        assert volume.target.minimum == volume.target.maximum == 0


def test_outlook_migration_preserves_history_on_downgrade(database):
    engine, config = database
    command.upgrade(config, "head")
    with engine.begin() as connection:
        table = TrainingOutlookRevisionRecord.__table__
        uuid_value = UUID("11111111-1111-1111-1111-111111111111")
        connection.execute(table.insert(), {
            "id": uuid_value,
            "outlook_id": uuid_value,
            "revision_number": 1,
            "status": "current",
            "start_date": START,
            "end_date": START + timedelta(days=27),
            "factual_cutoff": CUTOFF,
            "input_fingerprint": "a" * 64,
            "content": {},
        })
    with pytest.raises(ValueError, match="history exists"):
        command.downgrade(config, "4fa81c6d205b")
    assert "training_outlook_revisions" in inspect(engine).get_table_names()
    with engine.begin() as connection:
        connection.execute(TrainingOutlookRevisionRecord.__table__.delete())
    command.downgrade(config, "4fa81c6d205b")
    assert "training_outlook_revisions" not in inspect(engine).get_table_names()
