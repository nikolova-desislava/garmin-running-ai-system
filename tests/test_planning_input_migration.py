"""Exercise the new migration against synthetic existing plans and feedback."""

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import MetaData, inspect, select, text

from garmin_training.db.base import Base
from test_calendar_request_storage import database, seed_existing_data


def test_workout_snapshot_migration_preserves_rows_and_fractional_minutes(database):
    engine, config = database
    command.upgrade(config, "c4f91a7e2d60")
    seed_existing_data(engine)
    old = MetaData()
    old.reflect(bind=engine)
    with engine.connect() as connection:
        before = {t.name: connection.execute(select(t)).all() for t in old.sorted_tables if t.name != "alembic_version"}
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert {t.name: connection.execute(select(t)).all() for t in old.sorted_tables if t.name != "alembic_version"} == before
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
        assert connection.execute(text("SELECT workout, calendar_request_id FROM planned_sessions")).one() == (None, None)
    assert inspect(engine).get_foreign_keys("planned_sessions") == [
        fk for fk in inspect(engine).get_foreign_keys("planned_sessions") if "calendar_request_id" not in fk["constrained_columns"]]
    with engine.begin() as connection:
        connection.execute(text("UPDATE planned_sessions SET planned_duration_min = 45.5"))
    with pytest.raises(ValueError, match="fractional"):
        command.downgrade(config, "c4f91a7e2d60")
    with engine.begin() as connection:
        assert connection.execute(text("SELECT planned_duration_min FROM planned_sessions")).scalar() == 45.5
        connection.execute(text("UPDATE planned_sessions SET planned_duration_min = 30"))
    command.downgrade(config, "c4f91a7e2d60")
    assert "workout" not in {c["name"] for c in inspect(engine).get_columns("planned_sessions")}
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert {t.name: connection.execute(select(t)).all() for t in old.sorted_tables if t.name != "alembic_version"} == before
