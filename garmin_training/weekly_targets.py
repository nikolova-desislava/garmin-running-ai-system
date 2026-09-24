"""Typed, date-only weekly target storage; scheduling consumes these in a later step."""

from datetime import date, timedelta
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from garmin_training.db.models import WeeklyTrainingTargets


DayCount = Annotated[int, Field(strict=True, ge=0, le=7)]
TARGET_LABELS = {
    "run_days": "Run days",
    "strength_days": "Strength / HYROX days",
    "dance_days": "Dance days",
    "recovery_days": "Rest/Recovery days",
}


def week_start_for(day: date) -> date:
    return day - timedelta(days=day.weekday())


class WeeklyTargets(BaseModel):
    """Numbers request distinct activity days; None means Auto, not zero."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    week_start: date
    run_days: DayCount | None = None
    strength_days: DayCount | None = None
    dance_days: DayCount | None = None
    recovery_days: DayCount | None = None

    @field_validator("week_start")
    @classmethod
    def require_monday(cls, value: date) -> date:
        if value.weekday() != 0:
            raise ValueError("Week start must be a Monday")
        return value

    @model_validator(mode="after")
    def check_recovery_space(self) -> "WeeklyTargets":
        if self.recovery_days is not None:
            for field in ("run_days", "strength_days", "dance_days"):
                count = getattr(self, field)
                if count is not None and count + self.recovery_days > 7:
                    raise ValueError(f"{TARGET_LABELS[field]} and recovery days cannot exceed 7 combined")
        # Different training types can share a date; their sum need not be <= 7.
        return self


def get_weekly_targets(session: Session, on_date: date) -> WeeklyTargets:
    """Read the containing calendar week without creating a record on a page view."""
    start = week_start_for(on_date)
    stored = session.get(WeeklyTrainingTargets, start)
    values = {field: getattr(stored, field) for field in TARGET_LABELS} if stored else {}
    return WeeklyTargets(week_start=start, **values)


def save_weekly_targets(session: Session, targets: WeeklyTargets) -> WeeklyTargets:
    """Save one week; the caller owns the transaction. No plan or LLM operations."""
    targets = WeeklyTargets.model_validate(targets.model_dump())
    stored = session.get(WeeklyTrainingTargets, targets.week_start)
    if stored is None:
        stored = WeeklyTrainingTargets(week_start=targets.week_start)
        session.add(stored)
    for field in TARGET_LABELS:
        setattr(stored, field, getattr(targets, field))
    session.flush()
    return targets
