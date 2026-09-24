"""Calendar workout input contracts; no persistence or planning operations.

Select ``workout.activity_type`` first, then supply that activity's fields.
All non-null workout values and the request date are user-fixed inputs for
future planning. Omitted/None optional values are unresolved, not defaults
for a planner. This module does not enforce those future planning constraints.
"""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# Reuse concrete planner choices without importing its LLM dependencies.
# Unspecified intensity is None here, rather than the planner's "not_reported".
Intensity = Literal["very_easy", "easy", "moderate", "hard", "variable"]
PositiveAmount = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
ShortDescription = Annotated[str, Field(strict=True, min_length=1, max_length=200)]

STRENGTH_TEMPLATES = {
    "upper_body": ("upper_core_prehab",),
    "lower_body": ("lower_strength_glute",),
    "full_body": ("full_body_hyrox_strength",),
    "hyrox": ("hyrox_station_technique", "hyrox_strength_endurance", "full_body_hyrox_strength"),
}


class _WorkoutInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    intensity: Intensity | None = None


class RunWorkoutInput(_WorkoutInput):
    activity_type: Literal["run"]
    subtype: Literal["easy", "long", "intervals", "tempo"] | None = None
    distance_km: PositiveAmount | None = None


class StrengthWorkoutInput(_WorkoutInput):
    activity_type: Literal["strength"]
    subtype: Literal["upper_body", "lower_body", "hyrox", "full_body"] | None = None
    duration_min: PositiveAmount | None = None


class DanceWorkoutInput(_WorkoutInput):
    activity_type: Literal["dance"]
    duration_min: PositiveAmount | None = None


class RecoveryWorkoutInput(BaseModel):
    """A rest day; gentle walking/mobility is optional, not another workout."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    activity_type: Literal["recovery"]


class OtherWorkoutInput(_WorkoutInput):
    activity_type: Literal["other"]
    description: ShortDescription
    duration_min: PositiveAmount | None = None

    @field_validator("description", mode="before")
    @classmethod
    def trim_description(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


WorkoutInput = Annotated[
    RunWorkoutInput | StrengthWorkoutInput | DanceWorkoutInput | OtherWorkoutInput | RecoveryWorkoutInput,
    Field(discriminator="activity_type"),
]


class CalendarWorkoutRequest(BaseModel):
    """One dated request in a selected Monday–Sunday week.

    Example input (also accepted via ``model_validate_json``)::

        {
            "week_start": "2026-09-21",
            "request_date": "2026-09-24",
            "workout": {
                "activity_type": "run", "subtype": "easy", "distance_km": 6
            }
        }

    Accept Python dates or ISO YYYY-MM-DD strings, never timestamps. Multiple
    requests may share a date. Record identities belong to the separate database rows.
    Run, strength, and dance require only the activity type within ``workout``;
    details can be left unresolved for future planning. Other requires a short
    description to identify the requested activity.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    week_start: date
    request_date: date
    workout: WorkoutInput

    @field_validator("week_start", "request_date", mode="before")
    @classmethod
    def require_calendar_date(cls, value: object) -> date:
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        if isinstance(value, str):
            try:
                parsed = date.fromisoformat(value)
            except ValueError:
                pass
            else:
                if parsed.isoformat() == value:
                    return parsed
        raise ValueError("Use a calendar date (YYYY-MM-DD), without a time or timezone")

    @field_validator("week_start")
    @classmethod
    def require_monday(cls, value: date) -> date:
        if value.weekday() != 0:
            raise ValueError("Week start must be a Monday")
        return value

    @model_validator(mode="after")
    def require_date_in_week(self) -> "CalendarWorkoutRequest":
        if not 0 <= (self.request_date - self.week_start).days <= 6:
            raise ValueError("Workout date must belong to the selected Monday–Sunday week")
        return self


class StoredCalendarWorkoutRequest(CalendarWorkoutRequest):
    """Validated calendar input plus its persistent identity, safe outside a DB session."""

    id: UUID
