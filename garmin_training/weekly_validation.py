"""Read-only weekly day counting and feasibility, independent of the planner/LLM.

This checks date capacity, not workout safety, load, spacing or prescriptions.
Auto remains an unconstrained target with a feasible range, not a recommendation.
"""

from datetime import date, timedelta
from collections import Counter
from itertools import combinations
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator

from garmin_training.calendar_requests import CalendarWorkoutRequest
from garmin_training.weekly_targets import WeeklyTargets
from garmin_training.scheduling_policy import remaining_capacity


CalendarDate = Annotated[date, BeforeValidator(CalendarWorkoutRequest.require_calendar_date)]
Category = Literal["run", "strength", "dance", "other", "recovery", "unknown"]
COUNTED = ("run", "strength", "dance", "recovery")
POLICY_VERSION = "weekly-day-counts-v1"
LABELS = {"run": "Run", "strength": "Strength/HYROX", "dance": "Dance",
          "recovery": "Rest/Recovery", "other": "Other"}


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PerformedWorkout(Contract):
    """One actual outcome, classified explicitly when the source is ambiguous."""

    outcome_id: UUID
    performed_date: CalendarDate
    category: Category


class WeekDayPolicy(Contract):
    """Transient validation inputs; persistence/editor are a later slice.

    Two different training categories may share a date by default. Explicit False
    restricts additions to one session; date overrides can restore the two limit.
    Fixed overload is preserved; it never permits further generated additions.
    """

    recovery_dates: frozenset[CalendarDate] = frozenset()
    unavailable_dates: frozenset[CalendarDate] = frozenset()
    allow_multiple_sessions: bool = Field(default=True, strict=True)
    multiple_session_dates: frozenset[CalendarDate] = frozenset()


class CategoryDate(Contract):
    date: CalendarDate
    category: Category


class WeekValidationInput(Contract):
    targets: WeeklyTargets
    as_of: CalendarDate
    requests: tuple[CalendarWorkoutRequest, ...] = ()
    performed: tuple[PerformedWorkout, ...] = ()
    day_policy: WeekDayPolicy = Field(default_factory=WeekDayPolicy)
    protected: tuple[CategoryDate, ...] = ()
    blocked_additions: tuple[CategoryDate, ...] = ()

    @field_validator("targets", mode="before")
    @classmethod
    def require_target_calendar_date(cls, value):
        # WeeklyTargets predates the strict calendar contract; reject timestamps
        # here before its date coercion can discard the time component.
        if isinstance(value, WeeklyTargets):
            start = value.week_start
        elif isinstance(value, dict):
            start = value.get("week_start")
        else:
            start = None
        CalendarWorkoutRequest.require_calendar_date(start)
        return value

    @model_validator(mode="after")
    def check_week(self) -> "WeekValidationInput":
        start = CalendarWorkoutRequest.require_calendar_date(self.targets.week_start)
        for request in self.requests:
            if request.week_start != start:
                raise ValueError("Every request must belong to the target week")
        dates = set(self.day_policy.recovery_dates | self.day_policy.unavailable_dates
                    | self.day_policy.multiple_session_dates)
        dates.update(item.performed_date for item in self.performed)
        dates.update(item.date for item in (*self.protected, *self.blocked_additions))
        if any(not 0 <= (day - start).days <= 6 for day in dates):
            raise ValueError("All performed workouts and day policies must belong to the target week")
        if any(item.performed_date > self.as_of for item in self.performed):
            raise ValueError("Performed workouts cannot be after as_of")
        by_id = {}
        for item in self.performed:
            if item.outcome_id in by_id and by_id[item.outcome_id] != item:
                raise ValueError("Conflicting representations of the same outcome")
            by_id[item.outcome_id] = item
        return self


class DayProgress(Contract):
    target: int | None
    requested_dates: tuple[CalendarDate, ...]
    performed_dates: tuple[CalendarDate, ...]
    accounted_dates: tuple[CalendarDate, ...]
    accounted_days: int
    remaining_days: int | None
    feasible_min: int | None
    feasible_max: int | None


class WeekConflict(Contract):
    code: str
    message: str
    category: str | None = None
    dates: tuple[CalendarDate, ...] = ()
    outcome_ids: tuple[UUID, ...] = ()
    suggestions: tuple[str, ...] = ()


def describe_conflict(conflict: WeekConflict) -> str:
    """Use the same actionable explanation in the calendar and planner errors."""
    dates = ", ".join(day.strftime("%a %d %b") for day in conflict.dates)
    return " ".join([conflict.message, *([f"Dates: {dates}."] if dates else []), *conflict.suggestions])


class WeekValidationResult(Contract):
    policy_version: str = POLICY_VERSION
    week_start: CalendarDate
    as_of: CalendarDate
    feasible: bool
    progress: dict[str, DayProgress]
    training_dates: tuple[CalendarDate, ...]
    conflicts: tuple[WeekConflict, ...]


def validate_week(inputs: WeekValidationInput) -> WeekValidationResult:
    """Count date unions and exhaust the seven-day capacity space without writes.

    Requests and outcomes are not linked: a shared category/date contributes one
    day, but this does not assert that a request's prescription was completed.
    """
    # Revalidate copies constructed without Pydantic validation as well.
    inputs = WeekValidationInput.model_validate(inputs.model_dump())
    start, policy = inputs.targets.week_start, inputs.day_policy
    days = tuple(start + timedelta(days=offset) for offset in range(7))
    requested = {kind: set() for kind in (*COUNTED, "other", "unknown")}
    performed = {kind: set() for kind in requested}
    for item in inputs.requests:
        requested[item.workout.activity_type].add(item.request_date)
    requested["recovery"].update(policy.recovery_dates)
    for item in inputs.performed:
        performed[item.category].add(item.performed_date)
    for item in inputs.protected:
        requested[item.category].add(item.date)
    accounted = {kind: requested[kind] | performed[kind] for kind in requested}
    training = set().union(*(accounted[kind] for kind in accounted if kind != "recovery"))
    # A recovery block alongside training is not a recovery day.
    performed["recovery"] -= training
    accounted["recovery"] = requested["recovery"] | performed["recovery"]
    conflicts = []

    def conflict(code, message, *, category=None, dates=(), outcome_ids=(), suggestions=()):
        conflicts.append(WeekConflict(code=code, message=message, category=category,
                                      dates=tuple(sorted(dates)), outcome_ids=tuple(sorted(set(outcome_ids))),
                                      suggestions=tuple(suggestions)))

    overlap = requested["recovery"] & training
    if overlap:
        conflict("training_on_recovery_date", "Training and Rest/Recovery are on the same date; it cannot count as a rest day.",
                 dates=overlap, suggestions=["Move or delete the training entry or the Rest/Recovery entry on that date."])
    requested_training = set().union(*(requested[kind] for kind in ("run", "strength", "dance", "other")))
    overlap = requested_training & policy.unavailable_dates
    if overlap:
        conflict("request_on_unavailable_date", "A fixed workout is on an unavailable date; move it or change availability.", dates=overlap)
    unknown = [item for item in inputs.performed if item.category == "unknown"]
    if unknown:
        conflict("unclassified_performed_workout", "Classify changed or mixed performed workouts before confirming weekly counts.",
                 dates={item.performed_date for item in unknown}, outcome_ids=[item.outcome_id for item in unknown])
    for kind in ("run", "strength", "dance", "other", "recovery"):
        overdue = {day for day in requested[kind] - performed[kind] if day < inputs.as_of}
        if overdue:
            conflict("unperformed_past_request", f"{LABELS[kind]} is in the past without recorded completion.",
                     category=kind, dates=overdue, suggestions=[
                         "Open the entry and choose Mark completed if it happened; otherwise move or delete it."])
    targets = tuple(getattr(inputs.targets, f"{kind}_days") for kind in COUNTED)
    for kind, target in zip(COUNTED, targets):
        if target is not None and len(accounted[kind]) > target:
            conflict("target_exceeded", f"{LABELS[kind]}: {len(accounted[kind])} committed days exceed the exact target of {target}.",
                     category=kind, dates=accounted[kind], suggestions=[
                         f"Increase the {LABELS[kind]} target to at least {len(accounted[kind])}, or remove an uncompleted entry. "
                         "Moving it to another day in this week does not reduce the day count unless it shares a date in the same category."])

    # Each state is a count tuple, never a proposed schedule. Dynamic programming
    # merges equivalent states; at most 8**4 count tuples exist for seven dates.
    states = {(0, 0, 0, 0)} if not conflicts else set()
    # Requests/outcomes may describe the same category/date without an explicit
    # link in this pure contract. Use their maximum, never count the same factual
    # outcome ID twice. Saved adapters omit completed linked requests entirely.
    request_counts = Counter((r.request_date, r.workout.activity_type) for r in inputs.requests)
    actual_counts = Counter((r.performed_date, r.category) for r in {p.outcome_id: p for p in inputs.performed}.values())
    protected_counts = Counter((r.date, r.category) for r in inputs.protected)
    for day in days:
        if not states:
            break
        fixed = {kind for kind in COUNTED if day in accounted[kind]}
        choices = {tuple(int(kind in fixed) for kind in COUNTED)}
        can_add = day >= inputs.as_of and day not in policy.unavailable_dates and "recovery" not in fixed
        if can_add:
            missing = [kind for kind in COUNTED[:3] if kind not in fixed and
                       not any(b.date == day and b.category == kind for b in inputs.blocked_additions)]
            multiple = policy.allow_multiple_sessions or day in policy.multiple_session_dates
            occupied = sum(max(request_counts[day, k], actual_counts[day, k]) + protected_counts[day, k]
                           for k in (*COUNTED[:3], 'other', 'unknown'))
            max_added = min(len(missing), remaining_capacity(occupied, multiple=multiple))
            for size in range(1, max_added + 1):
                for added in combinations(missing, size):
                    choices.add(tuple(int(kind in fixed or kind in added) for kind in COUNTED))
            if day not in training and not any(b.date == day and b.category == 'recovery' for b in inputs.blocked_additions):
                choices.add((0, 0, 0, 1))
        next_states = set()
        for state in states:
            for choice in choices:
                result = tuple(a + b for a, b in zip(state, choice))
                if all(target is None or count <= target for count, target in zip(result, targets)):
                    next_states.add(result)
        states = next_states
    feasible_states = {state for state in states if all(target is None or count == target for count, target in zip(state, targets))}
    if not conflicts and not feasible_states:
        remaining = ", ".join(f"{max(0, target - len(accounted[kind]))} {LABELS[kind]} day(s)"
                              for kind, target in zip(COUNTED, targets)
                              if target is not None and target > len(accounted[kind]))
        available = [day for day in days if day >= inputs.as_of and day not in policy.unavailable_dates
                     and day not in accounted["recovery"] and (day not in training or
                     policy.allow_multiple_sessions or day in policy.multiple_session_dates)]
        choices = ["Reduce a weekly target, free an eligible date, or move a fixed commitment. Generated training uses at most two different activity categories per date. Rest/Recovery must stay separate from training."]
        past_empty = [day for day in days if day < inputs.as_of and day not in training
                      and day not in accounted["recovery"]]
        if past_empty and targets[3] is not None and targets[3] > len(accounted["recovery"]):
            choices.append("If you actually rested on " + ", ".join(day.strftime("%a %d %b") for day in past_empty)
                           + ", add Rest/Recovery there and mark it completed. Empty past dates are not assumed to be rest.")
        conflict("insufficient_date_capacity",
                 f"Remaining targets need {remaining}. They cannot fit the {len(available)} date(s) available for additions under the current rules.",
                 dates=available, suggestions=choices)
    progress = {}
    for index, kind in enumerate(COUNTED):
        target = targets[index]
        progress[kind] = DayProgress(
            target=target, requested_dates=tuple(sorted(requested[kind])),
            performed_dates=tuple(sorted(performed[kind])), accounted_dates=tuple(sorted(accounted[kind])),
            accounted_days=len(accounted[kind]),
            remaining_days=None if target is None else max(0, target - len(accounted[kind])),
            feasible_min=min(state[index] for state in feasible_states) if feasible_states else None,
            feasible_max=max(state[index] for state in feasible_states) if feasible_states else None,
        )
    return WeekValidationResult(week_start=start, as_of=inputs.as_of, feasible=not conflicts,
                                progress=progress, training_dates=tuple(sorted(training)), conflicts=tuple(conflicts))
