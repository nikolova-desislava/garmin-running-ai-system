"""Read-only strength/HYROX intentions for the rolling four-week outlook.

This module connects the intent-led workout architecture to the outlook without
changing calendar requests or the production planner.  It uses saved category
targets and future commitments, composes exact catalogue exercises, applies an
explicit evidence-qualified dose template, and preserves unknown loads and
unmeasured completion facts.
"""

from __future__ import annotations

from datetime import date, timedelta
from itertools import combinations
from types import MappingProxyType
from typing import TYPE_CHECKING, Annotated, Literal
from uuid import UUID, uuid5

from pydantic import Field, field_validator, model_validator

from garmin_training.athlete_state import AthleteStateSnapshot, FutureCommitment
from garmin_training.calendar_requests import CalendarWorkoutRequest
from garmin_training.planning_domain import DomainContract, SessionIntent
from garmin_training.running_trajectory import RunningProgressionTrajectory
from garmin_training.weekly_validation import WeekValidationInput
from garmin_training.workout_architecture import ModifierKey, default_exercise_catalog
from garmin_training.workout_composer import WorkoutComposition, WorkoutCompositionRequest, compose_workout
from garmin_training.workout_dose import SessionDose
from garmin_training.workout_dose_policy import apply_dose_template

if TYPE_CHECKING:
    from garmin_training.training_outlook import RollingPlanningHorizon


HYBRID_OUTLOOK_VERSION = "hybrid-outlook-v3"
_IDENTITY_NAMESPACE = UUID("f2c8889c-0e6f-4c28-9b62-b2cf3ca9a7b0")
_AUTO_STRENGTH_DAYS = {
    "running.performance": 1,
    "hyrox.performance": 2,
    "strength.general": 3,
}

HybridFamily = Literal[
    "lower_body_strength",
    "upper_body_strength",
    "full_body_hybrid_strength",
    "hyrox_station_support",
    "hyrox_strength_endurance",
    "hyrox_conditioning",
]
HybridAction = Literal["introduce", "repeat", "maintain", "replace", "reduce", "needs_clarification"]
HybridDimension = Literal["strength_frequency", "session_family", "dose_template", "coordination"]


class HybridOutlookContract(DomainContract):
    """Strict immutable contracts for planned strength/HYROX outlook content."""


class HybridPlanningDecision(HybridOutlookContract):
    decision_id: UUID
    dimension: HybridDimension
    action: HybridAction
    reasons: tuple[str, ...]
    conditions: tuple[str, ...] = ()
    policy_refs: tuple[str, ...]
    unknowns: tuple[str, ...] = ()

    @model_validator(mode="after")
    def unique_text(self) -> "HybridPlanningDecision":
        for values, label in (
            (self.reasons, "reasons"),
            (self.conditions, "conditions"),
            (self.policy_refs, "policy_refs"),
            (self.unknowns, "unknowns"),
        ):
            if not values:
                if label in {"reasons", "policy_refs"}:
                    raise ValueError(f"Hybrid decisions require {label}")
                continue
            if len(values) != len(set(values)):
                raise ValueError(f"Hybrid decision {label} must be unique")
        return self


class HybridSessionIntention(HybridOutlookContract):
    intention_id: UUID
    scheduled_date: date
    planning_status: Literal["actionable", "provisional"]
    action: HybridAction
    family: HybridFamily
    intent: SessionIntent
    composition: WorkoutComposition
    dose: SessionDose
    decision_refs: tuple[UUID, ...]
    prior_intention_refs: tuple[UUID, ...] = ()
    source_commitment_ids: tuple[str, ...] = ()
    change_reasons: tuple[str, ...]
    unknowns: tuple[str, ...] = ()

    @field_validator("scheduled_date", mode="before")
    @classmethod
    def date_only(cls, value):
        return CalendarWorkoutRequest.require_calendar_date(value)

    @model_validator(mode="after")
    def trace_lineage(self) -> "HybridSessionIntention":
        if not self.decision_refs:
            raise ValueError("Hybrid session intentions require decision references")
        if self.dose.archetype_key != self.composition.candidate.archetype_key:
            raise ValueError("Hybrid dose and composition archetypes must match")
        for values, label in (
            (self.decision_refs, "decision references"),
            (self.prior_intention_refs, "prior intention references"),
            (self.source_commitment_ids, "source commitment references"),
            (self.change_reasons, "change reasons"),
            (self.unknowns, "unknowns"),
        ):
            if len(values) != len(set(values)):
                raise ValueError(f"Hybrid session {label} must be unique")
        return self


class HybridWeekOutlook(HybridOutlookContract):
    index: Annotated[int, Field(strict=True, ge=1, le=4)]
    start_date: date
    end_date: date
    planning_status: Literal["actionable", "provisional"]
    requested_strength_days: int | None = Field(default=None, strict=True, ge=0, le=7)
    recommended_strength_days: int | None = Field(default=None, strict=True, ge=0, le=7)
    completed_strength_days: int = Field(default=0, strict=True, ge=0, le=7)
    decisions: tuple[HybridPlanningDecision, ...]
    sessions: tuple[HybridSessionIntention, ...]
    assumptions: tuple[str, ...] = ()
    unknowns: tuple[str, ...] = ()

    @field_validator("start_date", "end_date", mode="before")
    @classmethod
    def date_only(cls, value):
        return CalendarWorkoutRequest.require_calendar_date(value)

    @model_validator(mode="after")
    def valid_week(self) -> "HybridWeekOutlook":
        if self.start_date.weekday() != 0 or self.end_date != self.start_date + timedelta(days=6):
            raise ValueError("Hybrid outlook weeks must be Monday-Sunday")
        if self.requested_strength_days is None and self.recommended_strength_days is None:
            raise ValueError("Auto strength weeks require a recommendation or explicit unknown")
        decision_ids = {item.decision_id for item in self.decisions}
        if len(decision_ids) != len(self.decisions):
            raise ValueError("Hybrid decision IDs must be unique within a week")
        dates = [item.scheduled_date for item in self.sessions]
        if len(dates) != len(set(dates)):
            raise ValueError("Hybrid outlook sessions must use distinct dates")
        for session in self.sessions:
            if not self.start_date <= session.scheduled_date <= self.end_date:
                raise ValueError("Hybrid session must fall within its week")
            if not set(session.decision_refs) <= decision_ids:
                raise ValueError("Hybrid session decision references must resolve within its week")
        if self.requested_strength_days is not None:
            if len(self.sessions) + self.completed_strength_days != self.requested_strength_days:
                raise ValueError("Explicit Strength/HYROX target must equal completed and planned days")
        return self


class HybridOutlook(HybridOutlookContract):
    schema_version: Literal[1] = 1
    policy_id: Literal["hybrid-workout-outlook-v1"] = "hybrid-workout-outlook-v1"
    builder_version: str = HYBRID_OUTLOOK_VERSION
    start_date: date
    end_date: date
    factual_cutoff: date
    weeks: tuple[HybridWeekOutlook, ...]
    assumptions: tuple[str, ...] = ()
    unknowns: tuple[str, ...] = ()

    @model_validator(mode="after")
    def contiguous(self) -> "HybridOutlook":
        if len(self.weeks) != 4:
            raise ValueError("A hybrid outlook contains exactly four weeks")
        if self.start_date.weekday() != 0 or self.end_date != self.start_date + timedelta(days=27):
            raise ValueError("A hybrid outlook spans four Monday-Sunday weeks")
        intention_ids: set[UUID] = set()
        for index, week in enumerate(self.weeks, start=1):
            expected_start = self.start_date + timedelta(days=(index - 1) * 7)
            if (week.index != index or week.start_date != expected_start
                    or week.planning_status != ("actionable" if index == 1 else "provisional")):
                raise ValueError("Hybrid outlook weeks must be contiguous and correctly staged")
            for session in week.sessions:
                if session.prior_intention_refs and not set(session.prior_intention_refs) <= intention_ids:
                    raise ValueError("Hybrid prior intention references must point to an earlier week")
                if session.intention_id in intention_ids:
                    raise ValueError("Hybrid intention IDs must be unique across the outlook")
                intention_ids.add(session.intention_id)
        return self


_FAMILY_CONFIG = MappingProxyType({
    "lower_body_strength": {
        "archetype": "lower_body", "blueprint": "lower_strength", "stimulus": "strength", "quality": "strength",
        "template": "strength_support", "body": "lower_body",
    },
    "upper_body_strength": {
        "archetype": "upper_body", "blueprint": "upper_strength", "stimulus": "strength", "quality": "strength",
        "template": "upper_body_strength", "body": "upper_body",
    },
    "full_body_hybrid_strength": {
        "archetype": "full_body", "blueprint": "full_body_strength", "stimulus": "strength", "quality": "strength",
        "template": "full_body_hybrid_strength", "body": "full_body",
    },
    "hyrox_station_support": {
        "archetype": "hyrox", "blueprint": "hyrox_strength_station", "stimulus": "hyrox_conditioning", "quality": "hyrox_conditioning",
        "template": "hyrox_station_support", "body": "full_body",
    },
    "hyrox_strength_endurance": {
        "archetype": "hyrox", "blueprint": "hyrox_strength_station", "stimulus": "strength_endurance",
        "quality": "strength_endurance", "template": "hyrox_station_support", "body": "full_body",
    },
    "hyrox_conditioning": {
        "archetype": "hyrox", "blueprint": "hyrox_conditioning", "stimulus": "hyrox_conditioning", "quality": "hyrox_conditioning",
        "template": "hyrox_conditioning", "body": "full_body",
    },
})


def _identity(kind: str, *parts: object) -> UUID:
    return uuid5(_IDENTITY_NAMESPACE, ":".join((kind, *(str(part) for part in parts))))


def _hyrox_goal(state: AthleteStateSnapshot) -> bool:
    return any(goal.status == "active" and goal.focus_key == "hyrox.performance" for goal in state.goals)


def _preferred_exercises(state: AthleteStateSnapshot, *, plyometric: bool = False) -> tuple[str, ...]:
    catalog = default_exercise_catalog()
    excluded = _excluded_exercises(state)
    values = tuple(
        key for key in (state.profile.preferred_exercises if state.profile else ())
        if key in catalog and key not in excluded
    )
    if plyometric:
        values = (*values, *(
            key for key in ("box_jump", "pogo_hop", "explosive_lunge")
            if key in catalog and key not in excluded
        ))
    return tuple(dict.fromkeys(values))


def _excluded_exercises(state: AthleteStateSnapshot) -> tuple[str, ...]:
    """Resolve only exact saved exclusions and explicit unavailable equipment."""

    if state.profile is None:
        return ()
    catalog = default_exercise_catalog()
    unavailable = set(state.profile.unavailable_equipment)
    movements = set(state.profile.excluded_movements)
    excluded = {
        key for key, definition in catalog.items()
        if (unavailable and set(definition.equipment) & unavailable)
        or (movements and set(definition.movement_patterns) & movements)
    }
    excluded.update(key for key in state.profile.avoided_exercises if key in catalog)
    return tuple(sorted(excluded))


def _family_sequence(
    *, count: int, goal_focus: str | None, conditioning: bool = False,
    existing: tuple[HybridFamily, ...] = (),
) -> tuple[HybridFamily, ...]:
    if count <= 0:
        return ()
    if goal_focus == "hyrox.performance":
        # HYROX Auto plans contain one actual HYROX session and one supporting
        # strength session. A typed fixed commitment can satisfy either slot.
        desired: list[HybridFamily] = [
            "hyrox_conditioning" if conditioning else "hyrox_strength_endurance",
            "lower_body_strength", "upper_body_strength",
            "full_body_hybrid_strength",
        ]
        remaining = list(existing)
        values = []
        for family in desired:
            equivalent = next((item for item in remaining if
                               item == family or item.startswith("hyrox") and family.startswith("hyrox")), None)
            if equivalent is not None:
                remaining.remove(equivalent)
            else:
                values.append(family)
        return tuple(values[:count])
    desired = (["lower_body_strength"] if goal_focus == "running.performance" else
               ["full_body_hybrid_strength"]) if count == 1 and not existing else [
        "lower_body_strength", "upper_body_strength", "full_body_hybrid_strength",
        "upper_body_strength",
    ]
    remaining = list(existing)
    values = []
    for family in desired:
        if family in remaining:
            remaining.remove(family)
        else:
            values.append(family)
    return tuple(values[:count])


def _rotation_plan(family: HybridFamily, week_index: int) -> tuple[int, tuple[str, ...]]:
    """Return a small, purposeful exercise rotation for one outlook week.

    The blueprint still determines the required movement/station slots.  This
    only changes which exact catalogue exercise fills one slot, keeping the
    main structure stable while avoiding the same list every week.
    """

    slot_by_family = {
        "lower_body_strength": {
            2: "lower_knee_dominant",
            3: "lower_hip_extension",
            4: "lower_hinge",
        },
        "upper_body_strength": {
            2: "upper_pull",
            3: "upper_push",
            4: "upper_shoulder",
        },
        "full_body_hybrid_strength": {
            2: "full_knee_dominant",
            3: "full_push",
            4: "full_hinge",
        },
    }
    if family in slot_by_family:
        slot = slot_by_family[family].get(week_index)
        return (1, (slot,)) if slot else (0, ())
    if family == "hyrox_station_support" and week_index >= 2:
        # Keep the first station (normally sled work, subject to preferences)
        # as the anchor and rotate the secondary station exposure.
        return (week_index - 1, ("hyrox_station",))
    if family == "hyrox_strength_endurance" and week_index >= 2:
        return (week_index - 1, ("hyrox_station",))
    if family == "hyrox_conditioning":
        return (week_index - 1, ("hyrox_conditioning_station",) if week_index >= 2 else ())
    return (0, ())


def _adverse_recovery(state: AthleteStateSnapshot) -> bool:
    if state.profile and state.profile.active_limitations:
        return True
    if state.recovery_observations and state.recovery_observations[-1].feeling == "low":
        return True
    return False


def plans_conditioning(state: AthleteStateSnapshot, week_input: WeekValidationInput, week_index: int,
                       *, progression_anchor: date | None = None) -> bool:
    """Shared planning signal, not a recovery observation or actual exposure."""
    target = week_input.targets.strength_days
    offset = ((week_input.targets.week_start - progression_anchor).days // 7
              if progression_anchor is not None else week_index - 1)
    return (_hyrox_goal(state) and (target if target is not None else 2) >= 2
            and offset >= 0 and offset % 4 == 2 and not _adverse_recovery(state))


def _candidate_dates(
    week_input: WeekValidationInput,
    *,
    running_dates: set[date],
    strength_dates: set[date],
    as_of: date,
    preferred_weekdays: tuple[int, ...] | None,
    count: int,
    removed: set[date],
) -> tuple[date, ...]:
    start = week_input.targets.week_start
    days = [start + timedelta(days=index) for index in range(7)]
    preferred = {value: index for index, value in enumerate(preferred_weekdays or ())}
    available = [
        day for day in days
        if day >= as_of
        # Running dates are provisional until the shared scheduler coordinates
        # both domains. Keep only same-category facts/commitments unavailable
        # here so the composer can build every requested hybrid intention.
        and day not in strength_dates
        and day not in removed
        and day not in week_input.day_policy.unavailable_dates
        and day not in week_input.day_policy.recovery_dates
    ]
    if count <= 0:
        return ()
    if len(available) < count:
        return tuple(available)

    def score(selection: tuple[date, ...]):
        all_strength = strength_dates | set(selection)
        kinds = []
        for day in sorted(running_dates | all_strength):
            if day in running_dates and day in all_strength:
                kinds.append("mixed")
            elif day in running_dates:
                kinds.append("run")
            else:
                kinds.append("strength")
        streak = longest = 0
        previous = None
        same_type_transitions = 0
        for kind in kinds:
            if kind == previous and kind != "mixed":
                streak += 1
                same_type_transitions += 1
            else:
                streak = 1
            longest = max(longest, streak)
            previous = kind
        adjacent_strength = sum(
            (later - earlier).days == 1
            for earlier, later in zip(sorted(all_strength), sorted(all_strength)[1:])
        )
        preference_cost = sum(
            preferred.get(day.weekday(), len(preferred) + day.weekday())
            for day in selection
        )
        return (
            longest,
            same_type_transitions,
            adjacent_strength,
            preference_cost,
            selection,
        )

    return min(combinations(available, count), key=score)


def _commitment_family(commitment: FutureCommitment, *, hyrox_goal: bool) -> HybridFamily | None:
    if commitment.activity_type not in {"strength", "hyrox"}:
        return None
    if commitment.activity_type == "hyrox" or commitment.prescribed.subtype == "hyrox":
        return "hyrox_strength_endurance"
    return {
        "lower_body": "lower_body_strength",
        "upper_body": "upper_body_strength",
        "full_body": "full_body_hybrid_strength",
    }.get(commitment.prescribed.subtype or "full_body", "full_body_hybrid_strength")


def build_hybrid_outlook(
    state: AthleteStateSnapshot,
    horizon: RollingPlanningHorizon,
    weeks: tuple[WeekValidationInput, ...],
    running_trajectory: RunningProgressionTrajectory | None,
    *,
    manual_removed: tuple[tuple[date, str], ...] = (),
) -> HybridOutlook:
    """Build detailed hybrid intentions without writing calendar sessions."""

    hyrox_goal = _hyrox_goal(state)
    active_goal = next((goal.focus_key for goal in state.goals if goal.status == "active"), None)
    removed_by_week = {
        index: {day for day, category in manual_removed if category in {"strength", "hyrox"}
                and horizon.start_date + timedelta(days=(index - 1) * 7) <= day
                <= horizon.start_date + timedelta(days=index * 7 - 1)}
        for index in range(1, 5)
    }
    last_by_family: dict[HybridFamily, UUID] = {}
    hybrid_weeks: list[HybridWeekOutlook] = []
    global_unknowns: set[str] = set()
    global_assumptions = {
        "Strength/HYROX intentions use the saved Strength/HYROX day target; they do not add calendar requests.",
        "A 12-set floor and 15-set target apply to strength-oriented templates; loads remain unknown until explicitly supplied.",
        "General strength exercises can support running and HYROX; station work is rotated rather than repeated in every session.",
        "A HYROX-primary Auto plan allocates one HYROX session and one supporting strength session each week.",
    }
    for week_index, (week, week_input) in enumerate(zip(horizon.weeks, weeks), start=1):
        target = week_input.targets.strength_days
        performed_dates = {item.performed_date for item in week_input.performed if item.category == "strength"}
        commitments = tuple(
            item for item in state.future_commitments
            if week.start_date <= item.scheduled_date <= week.end_date
            and item.activity_type in {"strength", "hyrox"}
        )
        commitment_dates = {item.scheduled_date for item in commitments}
        recommended = target if target is not None else _AUTO_STRENGTH_DAYS.get(active_goal, 2)
        remaining = max(0, recommended - len(performed_dates) - len(commitment_dates))
        running_dates = {
            item.scheduled_date for item in (running_trajectory.weeks[week_index - 1].sessions
                                              if running_trajectory is not None else ())
        }
        dates = _candidate_dates(
            week_input,
            running_dates=running_dates,
            strength_dates=commitment_dates | performed_dates,
            as_of=state.cutoff_date,
            preferred_weekdays=state.profile.available_weekdays if state.profile else None,
            count=remaining,
            removed=removed_by_week[week_index],
        )
        if len(dates) < remaining:
            global_unknowns.add(
                f"Week {week_index} could not place all recommended Strength/HYROX sessions without a calendar conflict."
            )
        fixed = []
        for commitment in commitments:
            family = _commitment_family(commitment, hyrox_goal=hyrox_goal)
            if family is not None:
                fixed.append((commitment.scheduled_date, family, commitment))
        use_conditioning = plans_conditioning(
            state, week_input, week_index,
            progression_anchor=running_trajectory.progression_anchor_date if running_trajectory else None,
        )
        generated_families = _family_sequence(
            count=len(dates), goal_focus=active_goal,
            conditioning=use_conditioning,
            existing=tuple(family for _, family, _ in fixed),
        )
        assignments = fixed + [
            (day, family, None) for day, family in zip(dates, generated_families)
        ]
        assignments.sort(key=lambda item: (item[0], item[1]))
        session_family_decision = HybridPlanningDecision(
            decision_id=_identity("decision", week.start_date, "session_family"),
            dimension="session_family",
            action="introduce" if week_index == 1 else "maintain",
            reasons=(
                "Preserve explicit fixed Strength/HYROX commitments and fill only the remaining target days.",
                "Use general strength as the base with purposeful station emphasis for a HYROX goal."
                if hyrox_goal else "Use general lower, upper, or full-body strength families for hybrid support.",
            ),
            conditions=("HYROX sessions are coordinated with running and strength demand by the shared scheduler.",),
            policy_refs=(HYBRID_OUTLOOK_VERSION, "docs/workout_planning_architecture.md"),
            unknowns=(
                ("Strength/HYROX target is Auto and therefore a recommendation.",)
                if target is None else ()
            ),
        )
        frequency_decision = HybridPlanningDecision(
            decision_id=_identity("decision", week.start_date, "strength_frequency"),
            dimension="strength_frequency",
            action="maintain",
            reasons=("Respect the saved exact category target or keep the Auto recommendation separate from the target.",),
            policy_refs=(HYBRID_OUTLOOK_VERSION, "weekly-day-counts-v1"),
            unknowns=(
                ("Auto Strength/HYROX day count is not a user-owned exact target.",)
                if target is None else ()
            ),
        )
        decisions = (frequency_decision, session_family_decision)
        sessions: list[HybridSessionIntention] = []
        for ordinal, (scheduled, family, commitment) in enumerate(assignments, start=1):
            config = _FAMILY_CONFIG[family]
            plyometric = (
                family == "lower_body_strength"
                and week_index == 2
                and state.profile is not None
                and state.profile.familiarity.plyometrics in {"some_experience", "experienced"}
            )
            secondary = "power" if plyometric else None
            modifiers: tuple[ModifierKey, ...] = ("plyometric",) if plyometric else ()
            preferred = _preferred_exercises(state, plyometric=plyometric)
            # A fixed/requested commitment is preserved as supplied. Rotation
            # applies only to outlook-generated sessions so it cannot silently
            # rewrite a user's accepted or recurring workout.
            rotation_index, rotation_slots = (
                _rotation_plan(family, week_index) if commitment is None else (0, ())
            )
            intent = SessionIntent(
                purpose=(
                    "Build lower-body strength with a purposeful power primer."
                    if plyometric else
                    f"Develop {family.replace('_', ' ')} within the hybrid outlook."
                ),
                anchor_goal_id=next((goal.id for goal in state.goals if goal.status == "active"), None),
                domains=("strength", "hyrox") if family.startswith("hyrox") else ("strength",),
                primary_quality=config["quality"],
                secondary_qualities=(("power",) if plyometric else ()),
                primary_stimulus=config["stimulus"],
                secondary_stimulus=secondary,
                body_focus=config["body"],
            )
            request = WorkoutCompositionRequest(
                intent=intent,
                goal_focus="hyrox.performance" if hyrox_goal else active_goal,
                preferred_archetype_key=config["archetype"],
                blueprint_key=config["blueprint"],
                rotation_index=rotation_index,
                rotation_slots=rotation_slots,
                requested_modifier_keys=modifiers,
                preferred_exercise_keys=preferred,
                excluded_exercise_keys=_excluded_exercises(state),
                minimum_exercises=5 if family in {
                    "lower_body_strength", "upper_body_strength", "full_body_hybrid_strength",
                    "hyrox_station_support", "hyrox_strength_endurance", "hyrox_conditioning",
                } else 0,
            )
            composition = compose_workout(request)
            application = apply_dose_template(composition, config["template"])
            missing_doses = [
                finding.message for finding in application.findings
                if finding.code == "dose_template_rule_missing"
            ]
            if missing_doses:
                raise ValueError(
                    "Cannot build a complete workout with the selected exercises. "
                    + " ".join(missing_doses)
                )
            prior = (last_by_family[family],) if family in last_by_family else ()
            unknowns = tuple(sorted(
                set(composition.unknowns)
                | set(application.dose.unknowns)
                | {finding.message for finding in composition.policy_review.findings}
                | {finding.message for finding in application.findings}
            ))
            intention_id = _identity("intention", scheduled, family, ordinal, commitment.commitment_id if commitment else "generated")
            sessions.append(HybridSessionIntention(
                intention_id=intention_id,
                scheduled_date=scheduled,
                planning_status="actionable" if week_index == 1 else "provisional",
                action="introduce" if not prior else "maintain",
                family=family,
                intent=intent,
                composition=composition,
                dose=application.dose,
                decision_refs=tuple(item.decision_id for item in decisions),
                prior_intention_refs=prior,
                source_commitment_ids=((commitment.commitment_id,) if commitment else ()),
                change_reasons=(
                    "Preserve the fixed Strength/HYROX commitment and add only its typed preview."
                    if commitment else
                    "Fill the remaining saved Strength/HYROX day target with a deterministic, reviewable family.",
                    *(
                        (
                            f"Rotate the exact catalogue exercise in {', '.join(rotation_slots)} while preserving the blueprint anchors.",
                        )
                        if rotation_slots else ()
                    ),
                ),
                unknowns=unknowns,
            ))
            last_by_family[family] = intention_id
        assumptions = []
        if target is None:
            assumptions.append(
                f"Auto Strength/HYROX target represented as a separate {recommended}-day "
                "goal-specific recommendation for this preview."
            )
        if hyrox_goal:
            assumptions.append("The HYROX allocation uses strength-endurance or controlled conditioning, not a technique-only family.")
        hybrid_weeks.append(HybridWeekOutlook(
            index=week_index,
            start_date=week.start_date,
            end_date=week.end_date,
            planning_status="actionable" if week_index == 1 else "provisional",
            requested_strength_days=target,
            recommended_strength_days=recommended,
            completed_strength_days=len(performed_dates),
            decisions=decisions,
            sessions=tuple(sessions),
            assumptions=tuple(dict.fromkeys(assumptions)),
            unknowns=tuple(sorted(set(global_unknowns))),
        ))
    if not hyrox_goal:
        global_assumptions.add("No active HYROX performance goal was found, so the preview uses general hybrid strength families.")
    return HybridOutlook(
        start_date=horizon.start_date,
        end_date=horizon.end_date,
        factual_cutoff=horizon.factual_cutoff,
        weeks=tuple(hybrid_weeks),
        assumptions=tuple(sorted(global_assumptions)),
        unknowns=tuple(sorted(global_unknowns)),
    )


__all__ = [
    "HYBRID_OUTLOOK_VERSION",
    "HybridFamily",
    "HybridOutlook",
    "HybridPlanningDecision",
    "HybridSessionIntention",
    "HybridWeekOutlook",
    "build_hybrid_outlook",
]
