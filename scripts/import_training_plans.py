from __future__ import annotations

from pathlib import Path
import sys


sys.path.append(str(Path(__file__).resolve().parents[1]))

from garmin_training.db import create_db_engine, create_session_factory
from garmin_training.plan_repository import import_plan_files


def main() -> None:
    paths = sorted(Path("artifacts/plans").glob("training_plan_*.json"))
    if not paths:
        raise FileNotFoundError("No training plan JSON files found under artifacts/plans")

    session_factory = create_session_factory(create_db_engine())
    with session_factory.begin() as session:
        result = import_plan_files(session, paths)

    print(
        "Plan import complete: "
        f"{result.plans_created} plans, "
        f"{result.versions_created} versions, "
        f"{result.sessions_created} sessions created; "
        f"{result.files_skipped} files already imported."
    )


if __name__ == "__main__":
    main()
