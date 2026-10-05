from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from garmin_training.db.base import Base
from garmin_training.goals import create_goal, update_goal
from garmin_training.planning_domain import Goal
from garmin_training.planner_output import PlanOutput
from garmin_training.planning_inputs import ensure_snapshot_current, load_input_snapshot


def make_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'planning-goals.db'}")
    Base.metadata.create_all(engine)
    return engine


def test_snapshot_contains_active_and_paused_goals_but_planner_context_only_active(tmp_path):
    engine = make_session(tmp_path)
    with Session(engine) as session:
        active = create_goal(session, Goal(title="Active", focus_key="future.active", intent="improve", priority=1))
        paused = create_goal(session, Goal(title="Paused", focus_key="future.paused", intent="maintain", priority=1, status="paused"))
        snapshot = load_input_snapshot(session, date(2026, 9, 21), date(2026, 9, 27), as_of=date.today())
        assert snapshot["schema_version"] == 4
        assert {goal["id"] for goal in snapshot["goals"]} == {str(active.id), str(paused.id)}
        context = PlanOutput(snapshot).context()
        assert "Active" in context
        assert "Paused" not in context
    engine.dispose()


def test_editing_active_or_paused_goal_makes_snapshot_stale(tmp_path):
    engine = make_session(tmp_path)
    with Session(engine) as session:
        active = create_goal(session, Goal(title="Active", focus_key="future.active", intent="improve", priority=1))
        paused = create_goal(session, Goal(title="Paused", focus_key="future.paused", intent="maintain", priority=1, status="paused"))
        snapshot = load_input_snapshot(session, date(2026, 9, 21), date(2026, 9, 27), as_of=date.today())
        update_goal(session, active.id, expected_revision=active.revision, title="Changed active")
        with pytest.raises(ValueError, match="Inputs, feedback or accepted workouts changed"):
            ensure_snapshot_current(session, snapshot)

        snapshot = load_input_snapshot(session, date(2026, 9, 21), date(2026, 9, 27), as_of=date.today())
        update_goal(session, paused.id, expected_revision=paused.revision, title="Changed paused")
        with pytest.raises(ValueError, match="Inputs, feedback or accepted workouts changed"):
            ensure_snapshot_current(session, snapshot)
    engine.dispose()


def test_old_snapshot_is_readable_until_structured_goals_exist(tmp_path):
    engine = make_session(tmp_path)
    with Session(engine) as session:
        current = load_input_snapshot(session, date(2026, 9, 21), date(2026, 9, 27), as_of=date.today())
        old = dict(current)
        old.pop("goals")
        old["schema_version"] = 1
        with pytest.raises(ValueError, match="predates saved-profile"):
            ensure_snapshot_current(session, old)

        create_goal(session, Goal(title="New", focus_key="future.new", intent="improve", priority=1))
        with pytest.raises(ValueError, match="predates structured goals"):
            ensure_snapshot_current(session, old)
    engine.dispose()
