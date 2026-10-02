from datetime import date
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

from garmin_training.db.models import TrainingGoal
from test_calendar_request_storage import seed_existing_data, snapshot


def test_goal_migration_is_additive_and_round_trips_target(tmp_path, monkeypatch):
    database_url = f"sqlite:///{tmp_path / 'migration.db'}"
    monkeypatch.setenv("GARMIN_DATABASE_URL", database_url)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(database_url)
    inspector = inspect(engine)
    assert "training_goals" in inspector.get_table_names()
    assert {column["name"] for column in inspector.get_columns("training_goals")} == {
        "id", "title", "focus_key", "intent", "priority", "status", "target", "deadline", "revision", "created_at",
    }
    with Session(engine) as session:
        row = TrainingGoal(
            id=uuid4(), title="Test", focus_key="future.goal", intent="improve",
            priority=1, status="active", target={"metric": "distance", "comparison": "gte", "value": 10, "unit": "km"},
            deadline=date(2027, 1, 1), revision=1,
        )
        session.add(row)
        session.commit()
        loaded = session.scalar(select(TrainingGoal))
        assert loaded is not None and loaded.target["unit"] == "km"
    engine.dispose()


def test_goal_migration_preserves_existing_plan_and_feedback_rows(tmp_path, monkeypatch):
    database_url = f"sqlite:///{tmp_path / 'preserve.db'}"
    monkeypatch.setenv("GARMIN_DATABASE_URL", database_url)
    config = Config("alembic.ini")
    command.upgrade(config, "f9c5d31e264a")
    engine = create_engine(database_url)
    seed_existing_data(engine)
    before = snapshot(engine)
    command.upgrade(config, "1b7c2d9e4f60")  # Isolate this additive goal migration.
    after = snapshot(engine)
    assert {name: after[name] for name in before} == before
    engine.dispose()
