from datetime import date
from uuid import uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import MetaData, select, text

from garmin_training.db.base import Base
from test_calendar_request_storage import database


def test_completion_migration_preserves_requests_and_refuses_loss_of_logs(database):
    engine, config = database
    command.upgrade(config, "d7a3b19f042e")
    metadata = MetaData()
    metadata.reflect(engine)
    table = metadata.tables["calendar_workout_requests"]
    identity = uuid4()
    with engine.begin() as connection:
        connection.execute(table.insert(), {"id": identity.hex if engine.dialect.name == "sqlite" else identity,
                                             "week_start": date(2026, 9, 21), "request_date": date(2026, 9, 21),
                                             "activity_type": "run", "distance_km": 6})
        before = connection.execute(select(table)).all()
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.execute(select(table)).all() == before
        assert connection.execute(text("SELECT completed_on FROM calendar_workout_requests")).scalar() is None
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    with engine.begin() as connection:
        connection.execute(text("UPDATE calendar_workout_requests SET completed_on = '2026-09-21'"))
    with pytest.raises(ValueError, match="completion records"):
        command.downgrade(config, "d7a3b19f042e")
    with engine.begin() as connection:
        assert connection.execute(select(table)).all() == before
        connection.execute(text("UPDATE calendar_workout_requests SET completed_on = NULL"))
    command.downgrade(config, "d7a3b19f042e")
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.execute(select(table)).all() == before
