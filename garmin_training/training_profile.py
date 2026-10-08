"""User-declared setup, independent of scientific policies and plan generation."""

from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from garmin_training.calendar_requests import CalendarWorkoutRequest, WorkoutInput
from garmin_training.db.models import TrainingProfile as ProfileRow


Text = Annotated[str, Field(strict=True, min_length=1, max_length=500)]
Experience = Literal["new", "some_experience", "experienced"]
GymAccess = Literal["hyrox_gym", "standard_gym", "home_limited"]
Equipment = Literal["sled", "ski_erg", "rower", "wall_ball", "sandbag", "free_weights", "machines"]
Demand = Literal["jumping", "lower_leg", "grip_upper_body"]
Day = Annotated[int, Field(strict=True, ge=0, le=6)]


class ProfileContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class MileageReport(ProfileContract):
    """A declaration for exactly 21 inclusive dates, never a measured baseline."""

    average_km_per_week: Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
    period_end: date
    source: Literal["self_reported"] = "self_reported"

    @field_validator("period_end", mode="before")
    @classmethod
    def date_only(cls, value):
        return CalendarWorkoutRequest.require_calendar_date(value)

    @property
    def period_start(self):
        return self.period_end - timedelta(days=20)


class Familiarity(ProfileContract):
    running: Experience | None = None
    strength: Experience | None = None
    hyrox: Experience | None = None
    plyometrics: Experience | None = None


class RecentRunFrequency(ProfileContract):
    runs_per_week: Annotated[int, Field(strict=True, ge=0, le=7)]
    period_end: date
    source: Literal["self_reported"] = "self_reported"

    @field_validator("period_end", mode="before")
    @classmethod
    def date_only(cls, value):
        return CalendarWorkoutRequest.require_calendar_date(value)


class LongestRunReport(ProfileContract):
    distance_km: Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
    performed_on: date
    source: Literal["self_reported"] = "self_reported"

    @field_validator("performed_on", mode="before")
    @classmethod
    def date_only(cls, value):
        return CalendarWorkoutRequest.require_calendar_date(value)


class RunningBenchmark(ProfileContract):
    distance: Literal["5k", "10k", "half_marathon", "marathon"]
    elapsed_seconds: Annotated[int, Field(strict=True, gt=0)]
    kind: Literal["actual", "estimate"]
    as_of: date
    source: Literal["self_reported"] = "self_reported"

    @field_validator("as_of", mode="before")
    @classmethod
    def date_only(cls, value):
        return CalendarWorkoutRequest.require_calendar_date(value)


def parse_finish_time(value: str) -> int:
    """Explicit MM:SS or HH:MM:SS, stored as elapsed seconds."""
    parts = value.strip().split(":")
    if len(parts) not in (2, 3) or any(not p.isascii() or not p.isdigit() for p in parts):
        raise ValueError("Finish time must use MM:SS or HH:MM:SS")
    values = [int(p) for p in parts]
    if any(v >= 60 for v in values[1:]):
        raise ValueError("Finish time seconds (and minutes in HH:MM:SS) must be below 60")
    seconds = sum(v * 60 ** i for i, v in enumerate(reversed(values)))
    if seconds <= 0:
        raise ValueError("Finish time must be positive")
    return seconds


def format_finish_time(seconds: int) -> str:
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}"


class RecurringCommitment(ProfileContract):
    """A fixed weekly template, NOT a dated request or a performed workout."""

    id: UUID = Field(default_factory=uuid4)
    name: Text
    weekday: Day
    workout: WorkoutInput
    starts_on: date
    ends_on: date | None = None

    @field_validator("starts_on", "ends_on", mode="before")
    @classmethod
    def date_only(cls, value):
        return None if value is None else CalendarWorkoutRequest.require_calendar_date(value)

    @model_validator(mode="after")
    def ordered(self):
        if self.ends_on is not None and self.ends_on < self.starts_on:
            raise ValueError("Commitment end must not precede its start")
        return self


class Limitation(ProfileContract):
    id: UUID = Field(default_factory=uuid4)
    description: Text
    reported_on: date
    review_on: date | None = None
    cleared_on: date | None = None

    @field_validator("reported_on", "review_on", "cleared_on", mode="before")
    @classmethod
    def date_only(cls, value):
        return None if value is None else CalendarWorkoutRequest.require_calendar_date(value)

    @model_validator(mode="after")
    def ordered(self):
        if any(day is not None and day < self.reported_on for day in (self.review_on, self.cleared_on)):
            raise ValueError("Review/clear date must not precede the limitation report")
        return self


class TrainingProfile(ProfileContract):
    schema_version: Literal[1] = 1
    mileage: MileageReport | None = None
    recent_run_frequency: RecentRunFrequency | None = None
    longest_run: LongestRunReport | None = None
    running_benchmark: RunningBenchmark | None = None
    additional_preferences: Annotated[str, Field(max_length=20000)] = ""
    legacy_preferences_reviewed: bool = False
    gym_access: GymAccess | None = None
    unavailable_equipment: tuple[Equipment, ...] = ()
    familiarity: Familiarity = Field(default_factory=Familiarity)
    preferred_exercises: tuple[Text, ...] = ()
    avoided_exercises: tuple[Text, ...] = ()
    excluded_movements: tuple[Text, ...] = ()
    dance_styles: tuple[Text, ...] = ()
    # None means unknown; () means the user explicitly selected none.
    dance_demands: tuple[Demand, ...] | None = None
    available_weekdays: tuple[Day, ...] | None = None
    preferred_session_minutes: Annotated[int, Field(strict=True, gt=0, le=1440)] | None = None
    commitments: tuple[RecurringCommitment, ...] = ()
    limitations: tuple[Limitation, ...] = ()

    @model_validator(mode="after")
    def unique_values(self):
        fields = ("preferred_exercises", "avoided_exercises", "excluded_movements", "dance_styles",
                  "unavailable_equipment", "dance_demands", "available_weekdays")
        for name in fields:
            values = getattr(self, name) or ()
            normalized = [v.casefold() if isinstance(v, str) else v for v in values]
            if len(normalized) != len(set(normalized)):
                raise ValueError(f"Duplicate values in {name}")
        preferred = {v.casefold() for v in self.preferred_exercises}
        if preferred & {v.casefold() for v in (*self.avoided_exercises, *self.excluded_movements)}:
            raise ValueError("An exercise cannot be both preferred and avoided/excluded")
        for name in ("commitments", "limitations"):
            ids = [item.id for item in getattr(self, name)]
            if len(ids) != len(set(ids)):
                raise ValueError(f"Duplicate identities in {name}")
        return self


class SavedTrainingProfile(ProfileContract):
    revision: Annotated[int, Field(strict=True, gt=0)]
    updated_at: datetime
    profile: TrainingProfile


class ProfileRevisionConflict(ValueError):
    pass


def get_training_profile(session: Session) -> SavedTrainingProfile | None:
    """No writes, defaults persisted, private files read, or LLM calls."""
    with session.no_autoflush:
        row = session.execute(select(ProfileRow.revision, ProfileRow.updated_at, ProfileRow.content)
                              .where(ProfileRow.id == 1)).one_or_none()
    if row is None:
        return None
    return SavedTrainingProfile(revision=row.revision, updated_at=row.updated_at, profile=row.content)


def save_training_profile(session: Session, profile: TrainingProfile | dict, *,
                          expected_revision: int, as_of: date | None = None) -> SavedTrainingProfile:
    """Atomic compare-and-swap; caller owns commit/rollback. Zero means create."""
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError("Expected revision must be a non-negative integer")
    value = TrainingProfile.model_validate(profile)
    today = as_of or date.today()
    if value.mileage and value.mileage.period_end > today:
        raise ValueError("Reported mileage cannot include future dates")
    if any(day > today for day in (
        *([value.recent_run_frequency.period_end] if value.recent_run_frequency else []),
        *([value.longest_run.performed_on] if value.longest_run else []),
        *([value.running_benchmark.as_of] if value.running_benchmark else []),
    )):
        raise ValueError("Running baseline observations cannot have future dates")
    if any(item.reported_on > today or (item.cleared_on and item.cleared_on > today)
           for item in value.limitations):
        raise ValueError("Limitation reports/clearances cannot be future-dated")
    content = value.model_dump(mode="json")
    stamp = datetime.now(timezone.utc)
    if expected_revision == 0:
        try:
            session.execute(insert(ProfileRow).values(id=1, revision=1, content=content, updated_at=stamp))
        except IntegrityError as error:
            raise ProfileRevisionConflict("Profile changed elsewhere. Reload before saving.") from error
    else:
        result = session.execute(update(ProfileRow).where(
            ProfileRow.id == 1, ProfileRow.revision == expected_revision
        ).values(content=content, revision=expected_revision + 1, updated_at=stamp)
            .execution_options(synchronize_session=False))
        if result.rowcount != 1:
            raise ProfileRevisionConflict("Profile changed elsewhere. Reload before saving.")
    return SavedTrainingProfile(revision=expected_revision + 1, updated_at=stamp, profile=value)
