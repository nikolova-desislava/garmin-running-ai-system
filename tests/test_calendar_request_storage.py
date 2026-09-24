"""Synthetic storage checks; optionally repeat against an empty disposable PostgreSQL DB.

GARMIN_CALENDAR_TEST_DATABASE_URL must name a database beginning with
calendar_requests_test_. Never point it at the application database.
"""

from datetime import date, datetime, timezone
import os
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Date, MetaData, create_engine, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

from garmin_training.calendar_requests import CalendarWorkoutRequest as RequestInput
from garmin_training.db.base import Base
from garmin_training.db.models import (
    CalendarWorkoutRequest,
    RecoveryCheckIn,
    RevisionRequest,
    SessionOutcome,
    WeeklyTrainingTargets,
)
from garmin_training.planning_lifecycle import accept_plan_version, create_plan_draft
from test_planning_lifecycle import sample_plan


PREVIOUS_REVISION = "b8e61f24c093"
REVISION = "c4f91a7e2d60"
TABLE = "calendar_workout_requests"
WORKOUT_FIELDS = ("activity_type", "subtype", "distance_km", "duration_min", "intensity", "description")


@pytest.fixture
def database(tmp_path, monkeypatch):
    url = os.getenv("GARMIN_CALENDAR_TEST_DATABASE_URL")
    if url:
        parsed = make_url(url)
        assert parsed.get_backend_name() == "postgresql"
        assert (parsed.database or "").startswith("calendar_requests_test_"), "Disposable test database required"
    else:
        url = f"sqlite:///{tmp_path / 'calendar.db'}"
    engine = create_engine(url)
    assert not inspect(engine).get_table_names(), "Test database must be empty"
    monkeypatch.setenv("GARMIN_DATABASE_URL", url)
    config = Config("alembic.ini")

    def forbid_llm(*args, **kwargs):
        pytest.fail("Calendar storage must not call the planner LLM")

    monkeypatch.setattr("garmin_training.planning.openai_client", forbid_llm)
    try:
        yield engine, config
    finally:
        # Only this fixture's temporary SQLite/disposable PostgreSQL database.
        metadata = MetaData()
        metadata.reflect(bind=engine)
        metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture(params=["metadata", "migration"])
def storage(database, request):
    engine, config = database
    if request.param == "metadata":
        Base.metadata.create_all(engine)
    else:
        command.upgrade(config, "head")
    return engine


def stored_request(**values):
    return CalendarWorkoutRequest(
        **{"week_start": date(2026, 9, 21), "request_date": date(2026, 9, 24),
           "activity_type": "run", **values}
    )


def snapshot(engine):
    """Compare all synthetic legacy rows, including IDs and complete feedback."""
    metadata = MetaData()
    metadata.reflect(bind=engine)
    with engine.connect() as connection:
        return {
            table.name: connection.execute(select(table).order_by(*table.primary_key.columns)).all()
            for table in metadata.sorted_tables
            if table.name not in {TABLE, "alembic_version"}
        }


def seed_existing_data(engine):
    # Build current synthetic entities separately, then insert only columns that
    # existed at this historical migration. Current ORM columns evolve over time.
    seed_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(seed_engine)
    with Session(seed_engine) as session:
        draft = create_plan_draft(session, sample_plan(), rendered_markdown="# Synthetic accepted plan")
        accept_plan_version(session, draft.id)
        checkin = RecoveryCheckIn(checked_in_at=datetime(2026, 9, 21, 12, tzinfo=timezone.utc), energy=3)
        session.add_all([
            checkin,
            SessionOutcome(planned_session_id=draft.sessions[0].id, status="modified",
                           actual_date=date(2026, 9, 21), actual_duration_min=25,
                           perceived_exertion=6, feeling="weak", weak_reasons=["low_energy"],
                           notes="Synthetic feedback", change_reason="Shortened"),
            RevisionRequest(training_plan_id=draft.training_plan_id, from_version_id=draft.id,
                            recovery_checkin=checkin, feedback="Synthetic request", status="cancelled"),
            WeeklyTrainingTargets(week_start=date(2026, 9, 21), run_days=0, strength_days=2),
        ])
        session.commit()
    historical = MetaData()
    historical.reflect(bind=engine)
    with seed_engine.connect() as source, engine.begin() as target:
        for table in historical.sorted_tables:
            if table.name == "alembic_version":
                continue
            rows = source.execute(select(Base.metadata.tables[table.name])).mappings().all()
            if rows:
                target.execute(table.insert(), [{key: row[key].hex if isinstance(row[key], UUID)
                    and engine.dialect.name == "sqlite" else row[key] for key in table.columns.keys()} for row in rows])
    seed_engine.dispose()


def test_reload_optional_details_ids_and_multiple_requests_per_date(storage):
    workouts = [
        {"activity_type": "run"}, {"activity_type": "run"},
        {"activity_type": "strength"}, {"activity_type": "dance"},
        {"activity_type": "run", "subtype": "long", "distance_km": 12.5, "intensity": "easy"},
        {"activity_type": "strength", "subtype": "hyrox", "duration_min": 45.5, "intensity": "hard"},
        {"activity_type": "dance", "duration_min": 60, "intensity": "moderate"},
        {"activity_type": "other", "description": "Mobility", "duration_min": 15},
    ]
    with Session(storage) as session:
        rows = [stored_request(**workout) for workout in workouts]
        session.add_all(rows)
        session.commit()
        ids = [row.id for row in rows]
        assert len(set(ids)) == len(rows)
    storage.dispose()
    with Session(storage) as session:
        for row_id, workout in zip(ids, workouts):
            row = session.get(CalendarWorkoutRequest, row_id)
            assert row.id == row_id
            assert type(row.week_start) is date and type(row.request_date) is date
            assert row.request_date == date(2026, 9, 24)
            for field in WORKOUT_FIELDS:
                assert getattr(row, field) == workout.get(field)
            restored = RequestInput(week_start=row.week_start, request_date=row.request_date,
                                    workout={field: getattr(row, field) for field in WORKOUT_FIELDS
                                             if getattr(row, field) is not None})
            assert restored.workout.model_dump(exclude_none=True) == workout
        # Saving a request does not require or create weekly targets or a plan.
        assert all(not rows for rows in snapshot(storage).values())


@pytest.mark.parametrize("values", [
    {"activity_type": "swim"}, {"activity_type": None},
    {"subtype": "upper_body"}, {"activity_type": "strength", "subtype": "tempo"},
    {"activity_type": "dance", "subtype": "easy"},
    {"activity_type": "other", "description": "Mobility", "subtype": "easy"},
    {"intensity": "maximum"}, {"distance_km": 0}, {"distance_km": -1},
    {"distance_km": float("inf")}, {"activity_type": "strength", "distance_km": 5},
    {"duration_min": 30}, {"activity_type": "dance", "duration_min": 0},
    {"activity_type": "dance", "duration_min": float("inf")},
    {"activity_type": "other"}, {"activity_type": "other", "description": "   "},
    {"activity_type": "other", "description": "x" * 201}, {"description": "Extra"},
    {"week_start": date(2026, 9, 22)}, {"week_start": None}, {"request_date": None},
    {"request_date": date(2026, 9, 20)}, {"request_date": date(2026, 9, 28)},
])
def test_database_rejects_invalid_direct_writes(storage, values):
    # PostgreSQL rejects oversized VARCHAR input before evaluating the CHECK;
    # SQLite uses the explicit length CHECK because it does not enforce VARCHAR length.
    error = DataError if storage.dialect.name == "postgresql" and len(values.get("description", "")) > 200 else IntegrityError
    with Session(storage) as session:
        session.add(stored_request(**values))
        with pytest.raises(error):
            session.commit()


@pytest.mark.parametrize("week_start,request_date", [
    (date(2026, 9, 21), date(2026, 9, 21)),
    (date(2026, 9, 21), date(2026, 9, 27)),
    (date(2026, 9, 28), date(2026, 10, 4)),
    (date(2026, 12, 28), date(2027, 1, 3)),
])
def test_storage_accepts_week_boundaries(storage, week_start, request_date):
    with Session(storage) as session:
        row = stored_request(week_start=week_start, request_date=request_date)
        session.add(row)
        session.commit()
        session.refresh(row)
        assert row.week_start == week_start and row.request_date == request_date


def test_schema_has_date_only_columns_no_plan_links_and_matches_metadata(database):
    engine, config = database
    command.upgrade(config, REVISION)
    inspector = inspect(engine)
    columns = {column["name"]: column for column in inspector.get_columns(TABLE)}
    assert set(columns) == {"id", "week_start", "request_date", *WORKOUT_FIELDS}
    assert isinstance(columns["week_start"]["type"], Date)
    assert isinstance(columns["request_date"]["type"], Date)
    assert inspector.get_foreign_keys(TABLE) == []
    assert inspector.get_unique_constraints(TABLE) == []
    indexes = inspector.get_indexes(TABLE)
    assert any(index["column_names"] == ["week_start", "request_date"] and not index["unique"]
               for index in indexes)
    command.upgrade(config, "head")
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"include_object":
            lambda obj, name, type_, reflected, compare_to: type_ != "table" or name == TABLE})
        assert compare_metadata(context, Base.metadata) == []


def test_upgrade_edits_and_downgrade_preserve_existing_plans_and_feedback(database):
    engine, config = database
    command.upgrade(config, PREVIOUS_REVISION)
    seed_existing_data(engine)
    before = snapshot(engine)
    assert all(before.values()), "Every legacy table should contain synthetic preservation data"
    command.upgrade(config, REVISION)
    assert snapshot(engine) == before

    # Use this historical schema directly: current ORM fields may be newer.
    historical = MetaData()
    historical.reflect(engine)
    table = historical.tables[TABLE]
    identity = uuid4()
    row_id = identity.hex if engine.dialect.name == "sqlite" else identity
    values = {"id": row_id, "week_start": date(2026, 9, 21), "request_date": date(2026, 9, 24), "activity_type": "run"}
    with engine.begin() as connection:
        connection.execute(table.insert(), values)
    assert snapshot(engine) == before
    with engine.begin() as connection:
        connection.execute(table.update().where(table.c.id == row_id).values(distance_km=6, request_date=date(2026, 9, 27)))
    assert snapshot(engine) == before
    with engine.begin() as connection:
        row = connection.execute(select(table).where(table.c.id == row_id)).one()
        assert row.id == row_id and row.distance_km == 6
        connection.execute(table.delete().where(table.c.id == row_id))
        assert connection.execute(select(table)).first() is None
        # Downgrade is also tested with a populated request table.
        connection.execute(table.insert(), {**values, "activity_type": "dance"})
    assert snapshot(engine) == before

    command.downgrade(config, PREVIOUS_REVISION)
    assert TABLE not in inspect(engine).get_table_names()
    assert snapshot(engine) == before
    command.upgrade(config, REVISION)
    with engine.connect() as connection:
        assert connection.execute(select(table)).all() == []
    assert snapshot(engine) == before
