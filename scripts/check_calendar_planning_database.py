"""Run synthetic planner/migration checks in a disposable local PostgreSQL DB."""

import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from garmin_training.db import database_url


def main():
    url = make_url(database_url())
    if url.get_backend_name() != "postgresql" or url.host not in {"localhost", "127.0.0.1"}:
        raise ValueError("This check requires local PostgreSQL")
    name = f"calendar_requests_test_{uuid4().hex}"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT",
                          connect_args={"connect_timeout": 5})
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        result = subprocess.run([sys.executable, "-m", "pytest", "--tb=short",
                                 "tests/test_calendar_planning.py", "tests/test_planning_input_migration.py",
                                 "tests/test_calendar_completion.py", "tests/test_completion_migration.py",
                                 "tests/test_calendar_refinement.py", "tests/test_rest_recovery_migration.py",
                                 "tests/test_planner_output.py", "tests/test_scheduling_workflow.py",
                                 "tests/test_legacy_plan_compatibility.py",
                                 "tests/test_training_profile.py", "tests/test_training_cleanup.py",
                                 "tests/test_profile_planning.py", "tests/test_recurring_calendar.py",
                                 "tests/test_athlete_state.py", "tests/test_running_outlook_service.py",
                                 "tests/test_running_policy.py",
                                 "tests/test_plan_workflow.py", "tests/test_planning_assistant.py"],
                                env={**os.environ, "GARMIN_CALENDAR_TEST_DATABASE_URL":
                                     url.set(database=name).render_as_string(hide_password=False)}, check=False)
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()
        print("Disposable PostgreSQL database removed.")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
