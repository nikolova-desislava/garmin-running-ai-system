"""Explicitly seed the reviewed structured goals for the current profile.

This script intentionally contains reviewed values rather than parsing
knowledge/personal_profile/goals.md. Use --apply once the values have been
reviewed; the default is a dry run.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
import sys
from uuid import UUID

sys.path.append(str(Path(__file__).resolve().parents[1]))

from garmin_training.db import create_db_engine, create_session_factory
from garmin_training.goals import create_goal, list_goals
from garmin_training.planning_domain import Goal


SEED_GOALS = (
    Goal(
        id=UUID("00000000-0000-4000-8000-000000000001"),
        title="Prepare for HYROX Women Doubles Pro",
        focus_key="hyrox.performance",
        intent="prepare",
        priority=1,
        deadline=date(2026, 12, 5),
    ),
    Goal(
        id=UUID("00000000-0000-4000-8000-000000000002"),
        title="Improve running performance",
        focus_key="running.performance",
        intent="improve",
        priority=2,
    ),
    Goal(
        id=UUID("00000000-0000-4000-8000-000000000003"),
        title="Maintain functional strength",
        focus_key="strength.maintenance",
        intent="maintain",
        priority=3,
    ),
    Goal(
        id=UUID("00000000-0000-4000-8000-000000000004"),
        title="Support dance participation",
        focus_key="dance.participation",
        intent="maintain",
        priority=4,
    ),
    Goal(
        id=UUID("00000000-0000-4000-8000-000000000005"),
        title="Build glute hypertrophy",
        focus_key="glute.hypertrophy",
        intent="improve",
        priority=5,
    ),
    Goal(
        id=UUID("00000000-0000-4000-8000-000000000006"),
        title="Improve hip mobility",
        focus_key="hip.mobility",
        intent="improve",
        priority=6,
    ),
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Write the reviewed goals to PostgreSQL.")
    args = parser.parse_args()

    if not args.apply:
        for goal in SEED_GOALS:
            print(goal.model_dump(mode="json"))
        print("Dry run only. Re-run with --apply to persist these goals.")
        return

    session_factory = create_session_factory(create_db_engine())
    with session_factory.begin() as session:
        existing = list_goals(session)
        if existing:
            raise SystemExit("Structured goals already exist; refusing to overwrite them.")
        for goal in SEED_GOALS:
            create_goal(session, goal)
        print(f"Seeded {len(SEED_GOALS)} structured goals.")


if __name__ == "__main__":
    main()
