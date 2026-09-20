from __future__ import annotations

from datetime import date
from io import StringIO

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from garmin_training.db.base import Base
from garmin_training.db.models import PlanVersion, PlannedSession, SessionOutcome, TrainingPlan


EXPECTED_TABLES = {
    "training_plans",
    "plan_versions",
    "planned_sessions",
    "session_outcomes",
    "recovery_checkins",
    "revision_requests",
}


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def test_metadata_contains_adaptive_planning_tables() -> None:
    assert EXPECTED_TABLES <= set(Base.metadata.tables)


def test_plan_version_session_and_outcome_relationships(db_session: Session) -> None:
    plan = TrainingPlan(start_date=date(2026, 9, 21), end_date=date(2026, 9, 27), status="active")
    version = PlanVersion(
        training_plan=plan,
        version_number=1,
        status="accepted",
        focus="HYROX preparation",
        main_risk="Accumulated leg fatigue",
        rationale="Space hard sessions and retain recovery.",
        load_check={"runs": "2"},
        risk_flags={"recovery": "monitor"},
        adjustments={"if_tired": "shorten"},
        rendered_markdown="# Weekly Training Plan",
        planner_metadata={"model": "test-model"},
    )
    planned_session = PlannedSession(
        plan_version=version,
        scheduled_date=date(2026, 9, 22),
        name="Easy run",
        template_id="easy_run",
        session_type="run",
        intensity="easy",
        planned_duration_min=30,
        lower_body_load="low_to_medium",
        exercises=[],
        run_format="30 minutes conversational",
        purpose="Aerobic support",
        fallback="Use a short run/walk if tired.",
        is_fixed=False,
    )
    outcome = SessionOutcome(
        planned_session=planned_session,
        status="modified",
        actual_date=date(2026, 9, 22),
        actual_duration_min=22,
        perceived_exertion=4,
        change_reason="Legs felt heavy",
    )

    db_session.add(plan)
    db_session.commit()

    stored = db_session.get(TrainingPlan, plan.id)
    assert stored is not None
    assert stored.versions[0].sessions[0].outcome is outcome
    assert outcome.change_reason == "Legs felt heavy"


def test_only_one_plan_version_can_be_accepted(db_session: Session) -> None:
    plan = TrainingPlan(start_date=date(2026, 9, 21), end_date=date(2026, 9, 27))
    common = {
        "training_plan": plan,
        "focus": "Test",
        "main_risk": "Test",
        "rationale": "Test",
        "rendered_markdown": "# Test",
    }
    db_session.add_all(
        [
            PlanVersion(version_number=1, status="accepted", **common),
            PlanVersion(version_number=2, status="accepted", **common),
        ]
    )

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_initial_migration_upgrades_and_downgrades(tmp_path, monkeypatch) -> None:
    database_path = tmp_path / "migration.db"
    database_url = f"sqlite:///{database_path}"
    monkeypatch.setenv("GARMIN_DATABASE_URL", database_url)
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)

    command.upgrade(config, "head")
    engine = create_engine(f"sqlite:///{database_path}")
    assert EXPECTED_TABLES <= set(inspect(engine).get_table_names())

    command.downgrade(config, "base")
    assert not (EXPECTED_TABLES & set(inspect(engine).get_table_names()))


def test_migrations_preserve_percent_encoded_database_passwords(monkeypatch):
    # Offline mode exercises Alembic configuration without connecting anywhere.
    url = "postgresql+psycopg://test:p%40ss%25word@localhost/test"
    monkeypatch.setenv("GARMIN_DATABASE_URL", url)
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    command.upgrade(config, "head", sql=True)
    assert config.get_main_option("sqlalchemy.url") == url
    assert "CREATE TABLE training_plans" in output.getvalue()
