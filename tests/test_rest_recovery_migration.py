"""Upgrade existing records, enforce rest fields, and refuse destructive rollback."""

from datetime import date

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from garmin_training.db.base import Base
from garmin_training.db.models import CalendarWorkoutRequest
from garmin_training.calendar_request_service import create_workout_request
from test_calendar_request_storage import database


def test_rest_migration_preserves_history_constraints_and_roundtrip(database):
    engine, config = database
    command.upgrade(config, "e8b4c20d153f")
    with Session(engine) as session:
        original = create_workout_request(session, {"week_start": "2026-09-21", "request_date": "2026-09-21",
            "workout": {"activity_type": "run", "distance_km": 6}})
        session.get(CalendarWorkoutRequest, original.id).completed_on = date(2026, 9, 21)
        session.commit()
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    with Session(engine) as session:
        old = session.get(CalendarWorkoutRequest, original.id)
        assert old.distance_km == 6 and old.completed_on == date(2026, 9, 21)
        rest = create_workout_request(session, {"week_start": "2026-09-21", "request_date": "2026-09-23",
            "workout": {"activity_type": "recovery"}})
        session.commit()
    for field, value in [("intensity", "easy"), ("duration_min", 10), ("distance_km", 2),
                         ("subtype", "easy"), ("description", "Walking")]:
        with Session(engine) as session:
            setattr(session.get(CalendarWorkoutRequest, rest.id), field, value)
            with pytest.raises(IntegrityError):
                session.flush()
            session.rollback()
    with pytest.raises(ValueError, match="Rest/Recovery"):
        command.downgrade(config, "e8b4c20d153f")
    with Session(engine) as session:
        session.delete(session.get(CalendarWorkoutRequest, rest.id))
        session.commit()
    command.downgrade(config, "e8b4c20d153f")
    command.upgrade(config, "head")
    with Session(engine) as session:
        rows = session.scalars(select(CalendarWorkoutRequest)).all()
        assert len(rows) == 1 and rows[0].id == original.id
        assert rows[0].completed_on == date(2026, 9, 21)
