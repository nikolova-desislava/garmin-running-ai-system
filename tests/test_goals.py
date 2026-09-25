from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import dialect as postgresql_dialect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from garmin_training.db.base import Base
from garmin_training.db.models import TrainingGoal
from garmin_training.goals import (
    archive_goal,
    create_goal,
    get_goal,
    list_goals,
    pause_goal,
    reorder_active_goals,
    update_goal,
)
from garmin_training.planning_domain import Goal, QuantitativeTarget
from garmin_training.training_capabilities import goal_capability_profile


@pytest.fixture
def db_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'goals.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def make_goal(priority=1, *, focus_key="running.performance", status="active", target=None):
    return Goal(
        id=uuid4(), title=f"Goal {priority}", focus_key=focus_key, intent="improve",
        priority=priority, status=status, target=target,
    )


def test_goal_crud_round_trip_target_deadline_and_revision(db_session):
    assert "JSONB" in str(TrainingGoal.__table__.c.target.type.dialect_impl(postgresql_dialect()))
    target = QuantitativeTarget(metric="10k_time", comparison="lt", value=3300, unit="seconds")
    created = create_goal(db_session, make_goal(target=target))
    assert created.revision == 1
    assert get_goal(db_session, created.id) == created

    updated = update_goal(
        db_session, created.id, expected_revision=1, title="Faster 10k",
        target=target, deadline=date(2027, 1, 1),
    )
    assert updated.id == created.id
    assert updated.revision == 2
    assert updated.target == target
    assert updated.deadline == date(2027, 1, 1)


def test_active_priorities_are_contiguous_and_reorder_normalizes(db_session):
    first = create_goal(db_session, make_goal(1))
    second = create_goal(db_session, make_goal(3, focus_key="glute.hypertrophy"))
    third = create_goal(db_session, make_goal(7, focus_key="dance.participation"))
    assert [goal.priority for goal in list_goals(db_session, include_archived=False)] == [1, 2, 3]

    reordered = reorder_active_goals(db_session, [third.id, first.id, second.id])
    assert [goal.id for goal in reordered] == [third.id, first.id, second.id]
    assert [goal.priority for goal in reordered] == [1, 2, 3]
    assert all(goal.revision == 2 for goal in reordered)


def test_pause_and_archive_remove_goals_from_active_priorities(db_session):
    first = create_goal(db_session, make_goal(1))
    second = create_goal(db_session, make_goal(2, focus_key="glute.hypertrophy"))
    paused = pause_goal(db_session, first.id, expected_revision=1)
    assert paused.status == "paused" and paused.revision == 2
    active = [goal for goal in list_goals(db_session, include_archived=False) if goal.status == "active"]
    assert [(goal.id, goal.priority) for goal in active] == [(second.id, 1)]

    archived = archive_goal(db_session, second.id, expected_revision=2)
    assert archived.status == "archived"
    assert [goal for goal in list_goals(db_session, include_archived=False) if goal.status == "active"] == []
    assert [goal.status for goal in list_goals(db_session)] == ["paused", "archived"]


def test_unknown_focus_is_valid_and_capability_lookup_is_non_blocking(db_session):
    created = create_goal(db_session, make_goal(focus_key="future.sport_outcome"))
    assert created.focus_key == "future.sport_outcome"
    assert goal_capability_profile(created.focus_key) is None


def test_active_priority_unique_index_is_database_protected(db_session):
    db_session.add_all([
        TrainingGoal(id=uuid4(), title="A", focus_key="a", intent="improve", priority=1, status="active", revision=1),
        TrainingGoal(id=uuid4(), title="B", focus_key="b", intent="improve", priority=1, status="active", revision=1),
    ])
    with pytest.raises(IntegrityError):
        db_session.commit()
