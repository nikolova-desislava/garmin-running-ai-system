"""Minimal rolling-outlook contracts; no generation or persistence behavior."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from garmin_training.athlete_state import AthleteStateSnapshot
from garmin_training.calendar_requests import CalendarWorkoutRequest


class OutlookContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class OutlookWeek(OutlookContract):
    index: Annotated[int, Field(strict=True, ge=1, le=4)]
    start_date: date
    end_date: date
    detail: Literal["detailed", "provisional"]

    @field_validator("start_date", "end_date", mode="before")
    @classmethod
    def date_only(cls, value):
        return CalendarWorkoutRequest.require_calendar_date(value)

    @model_validator(mode="after")
    def seven_days(self):
        if self.start_date.weekday() != 0 or self.end_date != self.start_date + timedelta(days=6):
            raise ValueError("Outlook weeks must be Monday-Sunday")
        return self


class RollingPlanningHorizon(OutlookContract):
    """Four rolling weeks: one detailed week and three provisional weeks."""

    schema_version: Literal[1] = 1
    start_date: date
    end_date: date
    factual_cutoff: date
    horizon_semantics: Literal["rolling_outlook_not_physiological_block"] = \
        "rolling_outlook_not_physiological_block"
    weeks: tuple[OutlookWeek, ...]

    @field_validator("start_date", "end_date", "factual_cutoff", mode="before")
    @classmethod
    def date_only(cls, value):
        return CalendarWorkoutRequest.require_calendar_date(value)

    @model_validator(mode="after")
    def contiguous_four_weeks(self):
        if len(self.weeks) != 4:
            raise ValueError("A rolling planning horizon contains exactly four weeks")
        if self.start_date.weekday() != 0 or self.end_date != self.start_date + timedelta(days=27):
            raise ValueError("A rolling planning horizon spans four Monday-Sunday weeks")
        for index, week in enumerate(self.weeks, start=1):
            expected_start = self.start_date + timedelta(days=(index - 1) * 7)
            expected_detail = "detailed" if index == 1 else "provisional"
            if week.index != index or week.start_date != expected_start or week.detail != expected_detail:
                raise ValueError("Outlook weeks must be contiguous with only Week 1 detailed")
        return self

    @classmethod
    def four_weeks(cls, start_date: date, *, factual_cutoff: date):
        start = CalendarWorkoutRequest.require_monday(
            CalendarWorkoutRequest.require_calendar_date(start_date))
        cutoff = CalendarWorkoutRequest.require_calendar_date(factual_cutoff)
        weeks = tuple(OutlookWeek(
            index=index, start_date=start + timedelta(days=(index - 1) * 7),
            end_date=start + timedelta(days=index * 7 - 1),
            detail="detailed" if index == 1 else "provisional",
        ) for index in range(1, 5))
        return cls(start_date=start, end_date=start + timedelta(days=27),
                   factual_cutoff=cutoff, weeks=weeks)


class OutlookRevisionReference(OutlookContract):
    outlook_id: UUID = Field(default_factory=uuid4)
    revision_id: UUID = Field(default_factory=uuid4)
    revision_number: Annotated[int, Field(strict=True, ge=1)] = 1
    parent_revision_id: UUID | None = None

    @model_validator(mode="after")
    def valid_parent(self):
        if self.parent_revision_id == self.revision_id:
            raise ValueError("An outlook revision cannot be its own parent")
        if self.revision_number == 1 and self.parent_revision_id is not None:
            raise ValueError("The first outlook revision cannot have a parent")
        if self.revision_number > 1 and self.parent_revision_id is None:
            raise ValueError("Later outlook revisions require a parent revision ID")
        return self


class TrainingOutlookRevision(OutlookContract):
    """Foundation only; strategies, trajectories and persistence arrive later."""

    schema_version: Literal[1] = 1
    reference: OutlookRevisionReference
    horizon: RollingPlanningHorizon
    source_state: AthleteStateSnapshot

    @model_validator(mode="after")
    def same_cutoff(self):
        if self.horizon.factual_cutoff != self.source_state.cutoff_date:
            raise ValueError("Outlook horizon and source athlete state must share a factual cutoff")
        return self


__all__ = [
    "OutlookRevisionReference", "OutlookWeek", "RollingPlanningHorizon",
    "TrainingOutlookRevision",
]
