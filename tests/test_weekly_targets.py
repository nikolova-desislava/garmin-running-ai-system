from datetime import date

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from garmin_training.db.base import Base
from garmin_training.db.models import WeeklyTrainingTargets
from garmin_training.weekly_targets import WeeklyTargets, get_weekly_targets, save_weekly_targets, week_start_for


def test_weekly_targets_persist_update_and_keep_weeks_separate(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'targets.db'}")
    Base.metadata.create_all(engine)
    first_week = date(2026, 9, 21)
    second_week = date(2026, 9, 28)
    with Session(engine) as session:
        empty = get_weekly_targets(session, date(2026, 9, 27))
        assert empty == WeeklyTargets(week_start=first_week)
        assert session.scalar(select(func.count()).select_from(WeeklyTrainingTargets)) == 0
        save_weekly_targets(session, WeeklyTargets(week_start=first_week, run_days=3, dance_days=0))
        save_weekly_targets(session, WeeklyTargets(week_start=second_week, run_days=2, recovery_days=2))
        session.commit()
    with Session(engine) as session:
        saved = get_weekly_targets(session, first_week)
        assert saved.run_days == 3 and saved.dance_days == 0 and saved.strength_days is None
        save_weekly_targets(session, WeeklyTargets(week_start=first_week, run_days=0))
        session.commit()
    with Session(engine) as session:
        saved = get_weekly_targets(session, first_week)
        assert saved.run_days == 0 and saved.dance_days is None
        assert get_weekly_targets(session, second_week).run_days == 2
        assert session.scalar(select(func.count()).select_from(WeeklyTrainingTargets)) == 2
    engine.dispose()


@pytest.mark.parametrize("value", [-1, 8, 2.5, True, "3"])
def test_day_counts_require_integers_between_zero_and_seven(value):
    with pytest.raises(ValidationError):
        WeeklyTargets(week_start=date(2026, 9, 21), run_days=value)


@pytest.mark.parametrize("field", ["run_days", "strength_days", "dance_days"])
def test_recovery_days_cannot_overlap_training_days(field):
    with pytest.raises(ValidationError, match="recovery days cannot exceed 7"):
        WeeklyTargets(week_start=date(2026, 9, 21), recovery_days=2, **{field: 6})


def test_training_categories_can_overlap_and_auto_is_unknown():
    targets = WeeklyTargets(week_start=date(2026, 9, 21), run_days=4, strength_days=3, dance_days=2, recovery_days=2)
    assert targets.run_days + targets.strength_days + targets.dance_days + targets.recovery_days > 7
    assert WeeklyTargets(week_start=date(2026, 9, 21), recovery_days=7).run_days is None
    assert WeeklyTargets.model_validate_json(targets.model_dump_json()) == targets


def test_week_dates_normalize_across_year_boundary_and_contract_requires_monday():
    assert week_start_for(date(2027, 1, 3)) == date(2026, 12, 28)
    assert week_start_for(date(2027, 1, 4)) == date(2027, 1, 4)
    with pytest.raises(ValidationError, match="Monday"):
        WeeklyTargets(week_start=date(2026, 9, 22))
