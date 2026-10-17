"""Constraint-first coordination of running and hybrid outlook sessions.

The workout builders own dose, exercise selection, and progression.  This
module owns only the shared weekly arrangement: it enumerates schedules that
pass explicit constraints, scores their recovery shape, and optionally lets a
bounded model select one of those validated candidates.  The selected result
is validated again before it is applied to the immutable outlook contracts.
"""

from __future__ import annotations

from datetime import date, timedelta
from hashlib import sha256
from itertools import product
import json
import os
from typing import Literal, Protocol

from dotenv import load_dotenv
from openai import OpenAI
from openai.lib._pydantic import to_strict_json_schema
from pydantic import BaseModel, ConfigDict, Field, model_validator

from garmin_training.athlete_state import AthleteStateSnapshot
from garmin_training.hybrid_outlook import HybridOutlook
from garmin_training.running_trajectory import RunningProgressionTrajectory
from garmin_training.weekly_validation import WeekValidationInput
from garmin_training.workout_architecture import DemandVector


JOINT_SCHEDULE_POLICY_ID = "joint-week-schedule-v1"


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SchedulableSession(Contract):
    session_id: str
    label: str
    category: Literal["run", "strength", "hyrox", "other", "dance"]
    role: str
    quality_kind: Literal["tempo", "intervals", "reduced"] | None = None
    demand: DemandVector
    original_date: date
    fixed_date: date | None = None
    user_added: bool = False
    explicit_intensity: str | None = None

    @property
    def is_quality(self) -> bool:
        return self.category == "run" and self.role == "quality"

    @property
    def is_long(self) -> bool:
        return self.category == "run" and self.role == "long"

    @property
    def is_hyrox(self) -> bool:
        return self.category == "hyrox"

    @property
    def is_upper_strength(self) -> bool:
        return self.category == "strength" and self.role == "upper_body_strength"

    @property
    def is_lower_strength(self) -> bool:
        return self.category == "strength" and self.role in {
            "lower_body_strength", "full_body_hybrid_strength",
        }

    @property
    def is_high(self) -> bool:
        return self.is_quality or self.is_hyrox or self.demand.high_intensity_demand == "high"

    @property
    def lower_demanding(self) -> bool:
        return self.demand.lower_body_load in {"medium", "high"}


class ScheduleAssignment(Contract):
    session_id: str
    scheduled_date: date
    label: str
    category: Literal["run", "strength", "hyrox", "other", "dance"]
    role: str
    quality_kind: Literal["tempo", "intervals", "reduced"] | None = None
    demand: DemandVector


class WeekScheduleCandidate(Contract):
    candidate_id: str
    week_start: date
    assignments: tuple[ScheduleAssignment, ...]
    penalty: int = Field(strict=True, ge=0)
    observations: tuple[str, ...] = ()


class WeekScheduleChoice(Contract):
    week_start: date
    candidate_id: str
    rationale: str = Field(min_length=1, max_length=500)


class ScheduleSelection(Contract):
    choices: tuple[WeekScheduleChoice, ...]

    @model_validator(mode="after")
    def unique_weeks(self):
        weeks = [item.week_start for item in self.choices]
        if len(weeks) != len(set(weeks)):
            raise ValueError("Schedule selection must contain one choice per week")
        return self


class ScheduleSelector(Protocol):
    model_name: str

    def select(
        self,
        *,
        candidates: tuple[tuple[WeekScheduleCandidate, ...], ...],
        state: AthleteStateSnapshot,
    ) -> ScheduleSelection: ...


class OpenAIScheduleSelector:
    """One structured call that can choose only among validated schedules."""

    def __init__(self, *, client=None, model: str | None = None):
        load_dotenv()
        api_key = os.getenv("OPENAI_API_KEY")
        if client is None and not api_key:
            raise RuntimeError("OPENAI_API_KEY is missing")
        self.client = client or OpenAI(api_key=api_key)
        self.model_name = model or os.getenv(
            "OPENAI_SCHEDULE_MODEL", os.getenv("OPENAI_MODEL", "gpt-6-luna")
        )

    def select(self, *, candidates, state):
        payload = {
            "goals": [goal.model_dump(mode="json") for goal in state.goals if goal.status == "active"],
            "preferences": state.profile.model_dump(mode="json") if state.profile else None,
            "weeks": [[item.model_dump(mode="json") for item in week] for week in candidates],
        }
        response = self.client.responses.create(
            model=self.model_name,
            instructions=(
                "Choose exactly one supplied candidate for each week of a running/HYROX plan. All candidates have "
                "already passed hard scheduling constraints. Prefer lower penalty, useful spacing of demanding "
                "lower-body sessions, and the athlete's stated goal and preferences. A planned demand is not measured "
                "fatigue. Do not invent, edit, or move sessions and do not claim physiological optimality."
            ),
            input=json.dumps(payload, ensure_ascii=False),
            text={"format": {"type": "json_schema", "name": "ScheduleSelection",
                             "schema": to_strict_json_schema(ScheduleSelection), "strict": True}},
            max_output_tokens=1800,
            store=False,
        )
        if getattr(response, "status", "completed") != "completed" or not response.output_text.strip():
            raise ValueError("The schedule selector did not return a complete choice")
        return ScheduleSelection.model_validate_json(response.output_text)


def running_session_demand(session, long_variant: str | None) -> DemandVector:
    role = session.structure.primary_role
    if role == "quality":
        return DemandVector(
            lower_body_load="high", upper_body_load="none", aerobic_demand="high",
            high_intensity_demand="high", impact_demand="high",
            technical_complexity="medium", recovery_demand="high",
        )
    if role == "long":
        harder = long_variant in {"progressive", "hotspot"}
        return DemandVector(
            lower_body_load="high" if harder else "medium", upper_body_load="none",
            aerobic_demand="high", high_intensity_demand="medium" if harder else "low",
            impact_demand="medium", technical_complexity="low", recovery_demand="high",
        )
    return DemandVector(
        lower_body_load="low", upper_body_load="none", aerobic_demand="medium",
        high_intensity_demand="low", impact_demand="low",
        technical_complexity="low", recovery_demand="low",
    )


def _hybrid_demand(session) -> DemandVector:
    profile = session.composition.policy_review.demand_profile
    return profile.demand


def _outlook_sessions(running, hybrid, week_index):
    run_week = running.weeks[week_index]
    hybrid_week = hybrid.weeks[week_index]
    values = []
    for item in run_week.sessions:
        values.append(SchedulableSession(
            session_id=str(item.intention_id), label=item.structure.purpose, category="run",
            role=item.structure.primary_role, quality_kind=(run_week.quality_emphasis
                if item.structure.primary_role == "quality" else None),
            demand=running_session_demand(item, run_week.long_run_variant),
            original_date=item.scheduled_date,
            fixed_date=item.scheduled_date if item.source_commitment_ids else None,
        ))
    for item in hybrid_week.sessions:
        values.append(SchedulableSession(
            session_id=str(item.intention_id), label=item.intent.purpose,
            category="hyrox" if item.family.startswith("hyrox") else "strength",
            role=item.family, demand=_hybrid_demand(item), original_date=item.scheduled_date,
            fixed_date=item.scheduled_date if item.source_commitment_ids else None,
        ))
    return tuple(values)


def _external_fixed(state, week_start, represented_ids):
    values = []
    for item in state.future_commitments:
        if not week_start <= item.scheduled_date <= week_start + timedelta(days=6):
            continue
        if item.commitment_id in represented_ids or item.activity_type in {"recovery", "rest"}:
            continue
        subtype = item.prescribed.subtype
        category = "hyrox" if item.activity_type == "hyrox" or subtype == "hyrox" else item.activity_type
        if category not in {"other", "dance"}:
            continue
        intensity = item.prescribed.intensity
        demand_level = "low" if intensity in {"very_easy", "easy"} else "high" if intensity == "hard" else "unknown"
        values.append(SchedulableSession(
            session_id=item.commitment_id, label=item.name or category.title(), category=category,
            role=subtype or category, original_date=item.scheduled_date, fixed_date=item.scheduled_date,
            user_added=True, explicit_intensity=intensity,
            demand=DemandVector(
                lower_body_load=demand_level, upper_body_load="unknown", aerobic_demand=demand_level,
                high_intensity_demand=demand_level, impact_demand="unknown",
                technical_complexity="unknown", recovery_demand=demand_level,
            ),
        ))
    return tuple(values)


def same_day_pair_allowed(first: SchedulableSession, second: SchedulableSession) -> bool:
    pair = (first, second)
    if any(item.is_quality for item in pair):
        other = second if first.is_quality else first
        return other.is_upper_strength
    if any(item.is_hyrox for item in pair):
        other = second if first.is_hyrox else first
        return (other.category == "other" and other.user_added
                and other.explicit_intensity in {"very_easy", "easy"})
    return False


def _valid_day(items: tuple[SchedulableSession, ...]) -> bool:
    if len(items) <= 1:
        return True
    if len(items) > 2:
        return False
    return same_day_pair_allowed(*items)


def _penalty(assignments, sessions):
    by_id = {item.session_id: item for item in sessions}
    dated = sorted(
        ((day, by_id[identity]) for identity, day in assignments.items()),
        key=lambda value: (value[0], value[1].session_id),
    )
    penalty = 0
    observations = []
    hard = [(day, item) for day, item in dated if item.is_high]
    for (first_day, _), (second_day, _) in zip(hard, hard[1:]):
        gap = (second_day - first_day).days
        if gap == 1:
            penalty += 80
            observations.append("Two high-demand sessions are on consecutive days.")
    lower = [(day, item) for day, item in dated if item.lower_demanding]
    for (first_day, _), (second_day, _) in zip(lower, lower[1:]):
        if (second_day - first_day).days == 1:
            penalty += 30
            observations.append("Two medium/high lower-body sessions are on consecutive days.")
    for day, item in dated:
        if not item.is_long:
            continue
        for other_day, other in dated:
            if other.session_id == item.session_id:
                continue
            if abs((other_day - day).days) == 1 and (other.is_quality or other.is_hyrox or other.is_lower_strength):
                penalty += 45
                observations.append("The long run is adjacent to another demanding lower-body session.")
    training_days = sorted(set(assignments.values()))
    penalty += sum(4 for first, second in zip(training_days, training_days[1:]) if (second - first).days == 1)
    penalty += sum(12 for day in training_days if len([value for value in assignments.values() if value == day]) > 1)
    ordered_categories = ["run" if item.category == "run" else "strength" for _, item in dated]
    penalty += sum(18 for first, second in zip(ordered_categories, ordered_categories[1:])
                   if first == second)
    penalty += sum(abs((day - by_id[identity].original_date).days) for identity, day in assignments.items()
                   if by_id[identity].fixed_date is None)
    return penalty, tuple(dict.fromkeys(observations))


def _is_high_assignment(item: ScheduleAssignment) -> bool:
    return (
        item.category == "hyrox"
        or item.category == "run" and item.role == "quality"
        or item.demand.high_intensity_demand == "high"
    )


def _is_lower_assignment(item: ScheduleAssignment) -> bool:
    return item.demand.lower_body_load in {"medium", "high"}


def _is_demanding_long_neighbour(item: ScheduleAssignment) -> bool:
    return (
        item.category == "hyrox"
        or item.category == "run" and item.role == "quality"
        or item.category == "strength" and item.role in {
            "lower_body_strength", "full_body_hybrid_strength",
        }
    )


def cross_week_penalty(previous: WeekScheduleCandidate, following: WeekScheduleCandidate) -> int:
    """Continue ordinary consecutive-day scoring across a calendar-week boundary."""
    previous_day = previous.week_start + timedelta(days=6)
    following_day = following.week_start
    left = tuple(item for item in previous.assignments if item.scheduled_date == previous_day)
    right = tuple(item for item in following.assignments if item.scheduled_date == following_day)
    if not left or not right:
        return 0
    penalty = 4
    if any(_is_high_assignment(first) and _is_high_assignment(second)
           for first in left for second in right):
        penalty += 80
    if any(_is_lower_assignment(first) and _is_lower_assignment(second)
           for first in left for second in right):
        penalty += 30
    if any(
        (first.category == "run" and first.role == "long" and _is_demanding_long_neighbour(second))
        or (second.category == "run" and second.role == "long" and _is_demanding_long_neighbour(first))
        for first in left for second in right
    ):
        penalty += 45
    broad_left = {"run" if item.category == "run" else "strength"
                  if item.category in {"strength", "hyrox"} else item.category for item in left}
    broad_right = {"run" if item.category == "run" else "strength"
                   if item.category in {"strength", "hyrox"} else item.category for item in right}
    if broad_left & broad_right:
        penalty += 18
    return penalty


def _combination_score(items: tuple[WeekScheduleCandidate, ...]) -> tuple[int, int]:
    boundary = sum(cross_week_penalty(first, second) for first, second in zip(items, items[1:]))
    return sum(item.penalty for item in items) + boundary, boundary


def _best_candidate_combination(candidates):
    return min(
        product(*candidates),
        key=lambda items: (*_combination_score(items), tuple(item.candidate_id for item in items)),
    )


def _candidate_id(week_start, assignments):
    value = "|".join(f"{key}:{assignments[key].isoformat()}" for key in sorted(assignments))
    return sha256(f"{week_start}:{value}".encode()).hexdigest()[:16]


def generate_week_candidates(
    state: AthleteStateSnapshot,
    week_input: WeekValidationInput,
    running: RunningProgressionTrajectory,
    hybrid: HybridOutlook,
    week_index: int,
    *,
    limit: int = 6,
    manual_removed: tuple[tuple[date, str], ...] = (),
) -> tuple[WeekScheduleCandidate, ...]:
    week_start = week_input.targets.week_start
    outlook = _outlook_sessions(running, hybrid, week_index)
    represented_ids = {
        source
        for item in (*running.weeks[week_index].sessions, *hybrid.weeks[week_index].sessions)
        for source in item.source_commitment_ids
    }
    fixed_external = _external_fixed(state, week_start, represented_ids)
    sessions = (*outlook, *fixed_external)
    assignments: dict[str, date] = {}
    for item in sessions:
        if item.fixed_date is not None:
            assignments[item.session_id] = item.fixed_date
    for day in sorted(set(assignments.values())):
        fixed_items = tuple(
            item for item in sessions if item.fixed_date == day
        )
        if not _valid_day(fixed_items):
            labels = ", ".join(item.label for item in fixed_items)
            raise ValueError(
                f"{day}: fixed commitments conflict with the shared scheduling rules ({labels}). "
                "Move one commitment before creating the plan."
            )
    # Explicit fixed/factual clashes are preserved. Generated work may not add
    # to them unless the resulting two-session pair is explicitly permitted.
    blocked = set(week_input.day_policy.unavailable_dates | week_input.day_policy.recovery_dates)
    blocked.update(
        item.request_date for item in week_input.requests
        if item.workout.activity_type == "recovery"
    )
    blocked.update(item.performed_date for item in week_input.performed)
    movable = [item for item in sessions if item.fixed_date is None]
    available = tuple(
        week_start + timedelta(days=offset) for offset in range(7)
        if week_start + timedelta(days=offset) >= state.cutoff_date
        and week_start + timedelta(days=offset) not in blocked
    )
    # A bounded beam keeps candidate generation fast at six or seven weekly
    # sessions while still presenting several distinct validator-passed choices.
    # Hard constraints are applied before pruning; the score only ranks valid
    # partial arrangements.
    by_id = {item.session_id: item for item in sessions}
    beam: list[dict[str, date]] = [dict(assignments)]
    for item in movable:
        expanded: list[tuple[int, str, dict[str, date]]] = []
        for partial in beam:
            for day in available:
                removed_category = "strength" if item.category == "hyrox" else item.category
                if (day, removed_category) in manual_removed:
                    continue
                day_items = tuple(
                    by_id[identity] for identity, assigned_day in partial.items()
                    if assigned_day == day
                )
                if not _valid_day((*day_items, item)):
                    continue
                proposed = {**partial, item.session_id: day}
                score, _ = _penalty(proposed, sessions)
                expanded.append((score, _candidate_id(week_start, proposed), proposed))
        expanded.sort(key=lambda value: (value[0], value[1]))
        beam = [value[2] for value in expanded[:48]]
        if not beam:
            break
    if not beam:
        # Beam pruning ranks candidates, but it must never create a false
        # infeasibility result. Fall back to a complete depth-first feasibility
        # search before reporting a conflict.
        def find_feasible(index: int, partial: dict[str, date]) -> dict[str, date] | None:
            if index == len(movable):
                return partial
            item = movable[index]
            removed_category = "strength" if item.category == "hyrox" else item.category
            for day in available:
                if (day, removed_category) in manual_removed:
                    continue
                day_items = tuple(
                    by_id[identity] for identity, assigned_day in partial.items()
                    if assigned_day == day
                )
                if not _valid_day((*day_items, item)):
                    continue
                found = find_feasible(index + 1, {**partial, item.session_id: day})
                if found is not None:
                    return found
            return None

        feasible = find_feasible(0, dict(assignments))
        beam = [feasible] if feasible is not None else []
    results: list[tuple[int, str, dict[str, date], tuple[str, ...]]] = []
    for assignment in beam:
        score, observations = _penalty(assignment, sessions)
        results.append((score, _candidate_id(week_start, assignment), assignment, observations))
    if not results:
        raise ValueError(
            f"Week of {week_start}: no arrangement satisfies recovery dates, fixed commitments, and session spacing. "
            "Move a fixed commitment or reduce an exact weekly count."
        )
    results.sort(key=lambda item: (item[0], item[1]))
    unique = []
    seen = set()
    for score, identity, assignment, observations in results:
        shape = tuple(sorted(assignment.items()))
        if shape not in seen:
            unique.append(WeekScheduleCandidate(
                candidate_id=identity, week_start=week_start,
                assignments=tuple(ScheduleAssignment(
                    session_id=key, scheduled_date=value, label=by_id[key].label,
                    category=by_id[key].category, role=by_id[key].role,
                    quality_kind=by_id[key].quality_kind,
                    demand=by_id[key].demand,
                ) for key, value in shape),
                penalty=score, observations=observations,
            ))
            seen.add(shape)
        if len(unique) == limit:
            break
    return tuple(unique)


def _apply_choices(running, hybrid, selected):
    assignments = {entry.session_id: entry.scheduled_date for candidate in selected
                   for entry in candidate.assignments}
    run_weeks = []
    for week in running.weeks:
        sessions = tuple(item.model_copy(update={"scheduled_date": assignments.get(str(item.intention_id), item.scheduled_date)})
                         for item in week.sessions)
        run_weeks.append(week.model_copy(update={"sessions": sessions}))
    hybrid_weeks = []
    for week in hybrid.weeks:
        sessions = tuple(item.model_copy(update={"scheduled_date": assignments.get(str(item.intention_id), item.scheduled_date)})
                         for item in week.sessions)
        hybrid_weeks.append(week.model_copy(update={"sessions": sessions}))
    # Revalidate the complete contracts after applying the bounded choice.
    return (
        RunningProgressionTrajectory.model_validate(running.model_copy(update={"weeks": tuple(run_weeks)}).model_dump()),
        HybridOutlook.model_validate(hybrid.model_copy(update={"weeks": tuple(hybrid_weeks)}).model_dump()),
    )


def coordinate_outlook_schedule(
    state: AthleteStateSnapshot,
    weeks: tuple[WeekValidationInput, ...],
    running: RunningProgressionTrajectory,
    hybrid: HybridOutlook,
    *,
    selector: ScheduleSelector | None = None,
    choice_ids: tuple[str, ...] | None = None,
    manual_removed: tuple[tuple[date, str], ...] = (),
):
    """Return coordinated outlooks, stable choice IDs, source, and notes."""

    candidates = tuple(
        generate_week_candidates(
            state, week, running, hybrid, index, manual_removed=manual_removed,
        )
        for index, week in enumerate(weeks)
    )
    by_week = [{item.candidate_id: item for item in values} for values in candidates]
    best_combination = _best_candidate_combination(candidates)
    source = "deterministic_policy"
    notes = []
    selected = []
    rationales = []
    if choice_ids is not None:
        if len(choice_ids) != len(candidates):
            raise ValueError("Stored schedule choices do not match the four-week outlook")
        for index, identity in enumerate(choice_ids):
            if identity not in by_week[index]:
                raise ValueError("The selected schedule is stale; create a fresh preview")
            selected.append(by_week[index][identity])
            rationales.append("Reuse the frozen validator-passed schedule reviewed in this preview.")
        source = "frozen_validated_choice"
    elif selector is not None and any(len(items) > 1 for items in candidates):
        try:
            selection = selector.select(candidates=candidates, state=state)
            choices = {item.week_start: item for item in selection.choices}
            if set(choices) != {items[0].week_start for items in candidates}:
                raise ValueError("Schedule selector must choose exactly one candidate per week")
            for index, items in enumerate(candidates):
                choice = choices[items[0].week_start]
                if choice.candidate_id not in by_week[index]:
                    raise ValueError("Schedule selector chose an unknown candidate")
                selected.append(by_week[index][choice.candidate_id])
                rationales.append(choice.rationale)
            source = f"llm:{selector.model_name}"
            chosen = tuple(selected)
            if (_combination_score(chosen)[1] > _combination_score(best_combination)[1]
                    and _combination_score(chosen)[0] > _combination_score(best_combination)[0]):
                selected = list(best_combination)
                rationales = [
                    "Use the lowest-penalty four-week arrangement, including week boundaries."
                    for _ in candidates
                ]
                source = "deterministic_policy"
                notes.append(
                    "The bounded selector chose avoidable cross-week fatigue, so the validated "
                    "four-week minimum-penalty arrangement was used."
                )
        except Exception:
            selected = list(best_combination)
            rationales = ["Use the lowest-penalty four-week arrangement." for _ in candidates]
            notes.append("The bounded schedule selector was unavailable, so the lowest-penalty validated arrangement was used.")
    else:
        selected = list(best_combination)
        rationales = ["Use the lowest-penalty four-week arrangement." for _ in candidates]
    coordinated = _apply_choices(running, hybrid, tuple(selected))
    return (
        *coordinated, tuple(item.candidate_id for item in selected), source,
        tuple(rationales), tuple(notes),
    )


__all__ = [
    "JOINT_SCHEDULE_POLICY_ID", "OpenAIScheduleSelector", "ScheduleAssignment", "ScheduleSelection",
    "SchedulableSession", "WeekScheduleCandidate", "WeekScheduleChoice",
    "coordinate_outlook_schedule", "generate_week_candidates", "running_session_demand",
    "same_day_pair_allowed", "cross_week_penalty",
]
