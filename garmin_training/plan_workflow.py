"""Guided four-week workflow over the existing workout builders and lifecycle.

Preview is read-only. Acceptance writes weekly target projections and four
ordinary accepted versions in one transaction. Configuration and source inputs
travel with those versions; no second calendar or workout generator is created.
"""
from copy import deepcopy
from datetime import date, timedelta
from hashlib import sha256
import json
from typing import Literal
from uuid import UUID, uuid4, uuid5, NAMESPACE_URL

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select

from garmin_training.athlete_state import build_athlete_state_snapshot
from garmin_training.calendar_requests import CalendarWorkoutRequest
from garmin_training.db.models import PlanVersion, PlannedSession, TrainingPlan
from garmin_training.hybrid_outlook import build_hybrid_outlook
from garmin_training.joint_schedule import ScheduleSelector, coordinate_outlook_schedule
from garmin_training.plan_rendering import render_plan_markdown
from garmin_training.planning import validate_plan_json_content
from garmin_training.planning_domain import Goal
from garmin_training.planning_inputs import (
    load_input_snapshot, prescription_is_protected, validate_proposal,
)
from garmin_training.planning_lifecycle import create_plan_draft, accept_plan_version
from garmin_training.running_outlook_service import (
    OUTLOOK_BUILDER_VERSION, OutlookBuildInput, build_running_trajectory, actionable_plan_sessions,
    actionable_hybrid_plan_sessions, _manual_removed,
)
from garmin_training.training_outlook import RollingPlanningHorizon, TrainingOutlookRevision, OutlookRevisionReference
from garmin_training.weekly_targets import DayCount, WeeklyTargets, save_weekly_targets
from garmin_training.weekly_validation_service import load_week_validation_input

GOALS = {"running.performance": "General running improvement", "hyrox.performance": "HYROX performance",
         "strength.general": "General strength and fitness"}
WORKFLOW_VERSION = "guided-plan-v2"
AUTO_RHYTHMS = {
    "running.performance": {"run": 2, "strength": 1},
    "hyrox.performance": {"run": 2, "strength": 2},
    "strength.general": {"run": 0, "strength": 3},
}


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class WeeklyRhythm(Contract):
    run_days: DayCount | None = None
    strength_days: DayCount | None = None


class WeekOverride(WeeklyRhythm):
    week_start: date

    @field_validator("week_start", mode="before")
    @classmethod
    def monday(cls, value):
        return CalendarWorkoutRequest.require_monday(CalendarWorkoutRequest.require_calendar_date(value))


class PlanConfiguration(Contract):
    start_date: date
    start_on: date | None = None
    weeks: Literal[4] = 4
    primary_goal: str = "running.performance"
    secondary_goal: str | None = None
    rhythm: WeeklyRhythm = WeeklyRhythm()
    overrides: tuple[WeekOverride, ...] = ()

    @field_validator("start_date", mode="before")
    @classmethod
    def monday(cls, value):
        return CalendarWorkoutRequest.require_monday(CalendarWorkoutRequest.require_calendar_date(value))

    @field_validator("start_on", mode="before")
    @classmethod
    def optional_date(cls, value):
        return None if value is None else CalendarWorkoutRequest.require_calendar_date(value)

    @model_validator(mode="after")
    def validate_configuration(self):
        if self.primary_goal not in GOALS or self.secondary_goal is not None and self.secondary_goal not in GOALS:
            raise ValueError("Choose one of the supported plan goals")
        if self.secondary_goal == self.primary_goal:
            raise ValueError("Primary and secondary goals must differ")
        if self.start_on is not None and not self.start_date <= self.start_on <= self.start_date + timedelta(days=6):
            raise ValueError("The first actionable date must be inside the first plan week")
        dates = [item.week_start for item in self.overrides]
        if len(dates) != len(set(dates)) or any(not self.start_date <= day <= self.end_date for day in dates):
            raise ValueError("Week overrides must be unique and inside the plan")
        return self

    @property
    def actionable_from(self):
        return self.start_on or self.start_date

    @property
    def end_date(self):
        return self.start_date + timedelta(days=27)

    def rhythm_for(self, start):
        return next((item for item in self.overrides if item.week_start == start), self.rhythm)


class PlanPreview(Contract):
    id: UUID = Field(default_factory=uuid4)
    workflow_version: Literal["guided-plan-v2"] = WORKFLOW_VERSION
    configuration: PlanConfiguration
    cutoff: date
    changed_week: date | None = None
    source_fingerprint: str
    outlook: TrainingOutlookRevision
    resolved_targets: tuple[WeeklyTargets, ...]
    plans: tuple[dict, ...]
    schedule_choice_ids: tuple[str, ...] = ()
    schedule_selection_source: str = "deterministic_policy"
    schedule_selection_rationales: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def complete_schedule_audit(self):
        if len(self.schedule_choice_ids) != 4 or len(self.schedule_selection_rationales) != 4:
            raise ValueError("A plan preview requires one audited schedule choice per week")
        return self


def configuration_goals(config: PlanConfiguration) -> tuple[Goal, ...]:
    """Plan-local priorities; saved long-term goal records are never rewritten."""
    return tuple(Goal(id=uuid5(NAMESPACE_URL, f"guided-plan:{key}"), title=GOALS[key], focus_key=key,
                      intent="prepare" if key == "hyrox.performance" else "improve", priority=index)
                 for index, key in enumerate(filter(None, (config.primary_goal, config.secondary_goal)), 1))


def _sources(session, config, cutoff):
    snapshots = tuple(load_input_snapshot(session, config.start_date + timedelta(days=7 * index),
        config.start_date + timedelta(days=7 * index + 6), as_of=cutoff, include_outlook=False) for index in range(4))
    state = build_athlete_state_snapshot(session, cutoff=cutoff,
        commitment_start=config.start_date, commitment_end=config.end_date)
    # Older rolling windows cannot be merged by guessing session lineage.
    overlapping = session.scalars(select(TrainingPlan).join(PlanVersion).where(
        PlanVersion.status == "accepted", TrainingPlan.start_date <= config.end_date,
        TrainingPlan.end_date >= config.start_date)).all()
    if any(plan.start_date.weekday() != 0 or plan.end_date != plan.start_date + timedelta(days=6)
           for plan in overlapping):
        raise ValueError("An older rolling accepted plan overlaps these dates. Choose a non-overlapping start date; its history will be preserved.")
    # A guided plan is a reviewed four-week proposal from the currently saved
    # baseline. Do not silently place its first week midway through an older
    # rolling outlook. Changed-week rebuilds retain this same configuration and
    # therefore the same anchor.
    anchor = config.start_date
    payload = {"builder": OUTLOOK_BUILDER_VERSION, "state": state.model_dump(mode="json"), "snapshots": snapshots, "anchor": str(anchor)}
    fingerprint = sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return state, snapshots, anchor, fingerprint


def _retained(snapshot, *, preserve_all=False):
    requests = {item["id"]: item for week in snapshot["weeks"] for item in week["requests"]}
    return [deepcopy(record["prescription"]) for record in snapshot["accepted_sessions"]
            if preserve_all or prescription_is_protected(record, requests)
            or record["prescription"]["date"] <= snapshot["as_of"]]


def _commitment_session(request):
    workout = deepcopy(request["workout"])
    kind = workout["activity_type"]
    if kind in {"run", "strength"}:
        raise ValueError("A running or strength commitment was not composed; review its date and details.")
    return dict(day=date.fromisoformat(request["request_date"]).strftime("%A"), date=request["request_date"],
        scheduled_time=None, session=workout.get("description") or request.get("recurring_name") or
            ("Rest/Recovery" if kind == "recovery" else "Dance"),
        template_id={"other": "custom", "dance": "dance", "recovery": "rest"}[kind],
        type={"other": "mixed", "recovery": "rest"}.get(kind, kind),
        intensity=workout.get("intensity") or "not_reported", duration_min=workout.get("duration_min"),
        lower_body_load="not_reported", exercises=[], run_format=None,
        purpose="Preserve your saved commitment.", fallback="Adjust this commitment if your availability changes.",
        is_fixed=True, calendar_request_id=request["id"], workout=workout)


def build_plan_preview(
    session,
    config: PlanConfiguration,
    *,
    cutoff=None,
    changed_week=None,
    schedule_selector: ScheduleSelector | None = None,
    schedule_choice_ids: tuple[str, ...] | None = None,
) -> PlanPreview:
    """Reuse existing dose/progression policies, overriding only the workflow inputs."""
    config = PlanConfiguration.model_validate(config.model_dump())
    if changed_week is None and config.actionable_from != config.start_date:
        raise ValueError(
            "New four-week plans start on Monday so every week has a complete training budget. "
            "Use the calendar for the current partial week, then choose the next Monday."
        )
    cutoff = cutoff or date.today()
    if config.end_date < cutoff:
        raise ValueError("Choose the current week or a future start date")
    state, snapshots, anchor, fingerprint = _sources(session, config, cutoff)
    if changed_week is not None and changed_week not in {week_start for week_start in
            (config.start_date + timedelta(days=7 * i) for i in range(4))}:
        raise ValueError("The changed week must belong to this plan")
    retained = [item for snap in snapshots for item in _retained(snap,
        preserve_all=changed_week is not None and snap["start"] != changed_week.isoformat())]
    kept_ids = {item["source_session_id"] for item in retained}
    # Replace only unprotected generated prescriptions. Explicit request links
    # remain commitments even when the old accepted prescription is replaceable.
    commitments = []
    for item in state.future_commitments:
        if item.status != "accepted" or kept_ids.intersection(map(str, item.lineage_session_ids)):
            commitments.append(item)
        elif item.commitment_id.startswith("calendar_request:"):
            commitments.append(item.model_copy(update={"status": "requested"}))
    goals = configuration_goals(config)
    state = state.model_copy(update={"future_commitments": tuple(commitments), "goals": goals})
    horizon = RollingPlanningHorizon.four_weeks(config.start_date, factual_cutoff=cutoff)
    raw_weeks = [load_week_validation_input(session, week.start_date, as_of=cutoff) for week in horizon.weeks]
    targets, notes = [], []
    for week in raw_weeks:
        start = week.targets.week_start
        rhythm = config.rhythm_for(start)
        if changed_week is not None and start != changed_week:
            targets.append(week.targets)
            continue
        fixed_dates = {kind: {p.performed_date for p in week.performed if p.category == kind}
                       for kind in ("run", "strength", "dance", "recovery")}
        for item in commitments:
            if start <= item.scheduled_date <= start + timedelta(days=6):
                kind = {"hyrox": "strength", "rest": "recovery"}.get(item.activity_type, item.activity_type)
                if kind in fixed_dates:
                    fixed_dates[kind].add(item.scheduled_date)
        values = {}
        eligible_from = max(cutoff, config.actionable_from) if start == config.start_date else cutoff
        future_free = sum(start + timedelta(days=i) >= eligible_from and
                          start + timedelta(days=i) not in fixed_dates["recovery"] for i in range(7))
        for kind in ("run", "strength"):
            explicit = getattr(rhythm, f"{kind}_days")
            factual = len({p.performed_date for p in week.performed if p.category == kind})
            goal_default = AUTO_RHYTHMS[config.primary_goal][kind]
            recommended = max(len(fixed_dates[kind]), min(goal_default, future_free + factual))
            requested = explicit if explicit is not None else recommended
            values[f"{kind}_days"] = max(requested, len(fixed_dates[kind]))
            if requested < len(fixed_dates[kind]):
                notes.append(
                    f"Week of {start}: preserved {len(fixed_dates[kind])} factual/fixed {kind} days "
                    f"even though the selected target was {requested}."
                )
        # Auto can shrink to fit the remaining dates; exact choices never do.
        # Run and gym builders currently prefer separate dates. Existing fixed
        # pairings are preserved and consume only their original dates.
        fixed_training = {item.scheduled_date for item in commitments
                          if item.activity_type in {"run", "strength", "hyrox", "recovery", "rest"}}
        open_days = sum(start + timedelta(days=i) >= eligible_from and
                        start + timedelta(days=i) not in fixed_training for i in range(7))
        deficits = {kind: max(0, values[f"{kind}_days"] - len(fixed_dates[kind]))
                    for kind in ("run", "strength")}
        while sum(deficits.values()) > open_days:
            partial_first_week = start == config.start_date and config.actionable_from > start
            reducible = [kind for kind in deficits if deficits[kind] > 0 and (
                getattr(rhythm, f"{kind}_days") is None or partial_first_week
            )]
            if not reducible:
                break
            kind = max(reducible, key=lambda k: (deficits[k], k == "strength"))
            deficits[kind] -= 1
            values[f"{kind}_days"] -= 1
            if partial_first_week and getattr(rhythm, f"{kind}_days") is not None:
                notes.append(
                    f"Week of {start}: reduced the first partial week's {kind} total to "
                    f"{values[f'{kind}_days']} because the plan starts on {config.actionable_from}."
                )
        for kind in ("run", "strength"):
            if getattr(rhythm, f"{kind}_days") is None:
                notes.append(
                    f"Week of {start}: Auto recommends {values[f'{kind}_days']} {kind} days "
                    f"for the {GOALS[config.primary_goal].lower()} default."
                )
        targets.append(WeeklyTargets(week_start=start, **values,
            dance_days=len(fixed_dates["dance"]), recovery_days=len(fixed_dates["recovery"])))
    builder_targets = []
    for week, target in zip(raw_weeks, targets):
        if changed_week is not None and target.week_start != changed_week:
            counts = {}
            for kind in ("run", "strength"):
                dates = {p.performed_date for p in week.performed if p.category == kind}
                dates.update(c.scheduled_date for c in commitments
                    if {"hyrox": "strength"}.get(c.activity_type, c.activity_type) == kind
                    and target.week_start <= c.scheduled_date <= target.week_start + timedelta(days=6))
                counts[f"{kind}_days"] = len(dates)
            builder_targets.append(target.model_copy(update=counts))
        else:
            builder_targets.append(target)
    weeks = tuple(week.model_copy(update={"targets": target}) for week, target in zip(raw_weeks, builder_targets))
    manual_removed = set(_manual_removed(session, config.start_date, config.end_date))
    for offset in range((config.actionable_from - config.start_date).days):
        day = config.start_date + timedelta(days=offset)
        manual_removed.update({(day, "run"), (day, "strength")})
    value = OutlookBuildInput(state=state, horizon=horizon, weeks=weeks,
                              manual_removed=tuple(sorted(manual_removed)), actionable_from=config.actionable_from)
    trajectory = build_running_trajectory(value, progression_anchor=anchor)
    hybrid = build_hybrid_outlook(state, horizon, weeks, trajectory, manual_removed=value.manual_removed)
    trajectory, hybrid, selected_choices, selection_source, selection_rationales, schedule_notes = coordinate_outlook_schedule(
        state, weeks, trajectory, hybrid, selector=schedule_selector, choice_ids=schedule_choice_ids,
        manual_removed=value.manual_removed,
    )
    notes.extend(schedule_notes)
    outlook = TrainingOutlookRevision(reference=OutlookRevisionReference(), horizon=horizon,
        source_state=state, running_trajectory=trajectory, hybrid_outlook=hybrid)
    plans = []
    for index, (snapshot, target) in enumerate(zip(snapshots, targets)):
        items = _retained(snapshot, preserve_all=changed_week is not None
                          and snapshot["start"] != changed_week.isoformat())
        generated = [*actionable_plan_sessions(outlook, week_index=index),
                     *actionable_hybrid_plan_sessions(outlook, week_index=index)]
        items.extend(generated)
        linked = {item.get("calendar_request_id") for item in items}
        for request in snapshot["weeks"][0]["requests"]:
            if request["id"] not in linked:
                items.append(_commitment_session(request))
        plan = dict(week_start=snapshot["start"], week_end=snapshot["end"], focus=GOALS[config.primary_goal],
            main_risk="Adjust future training when recovery or availability changes.",
            sessions=sorted(items, key=lambda item: item["date"]),
            load_check={"runs": target.run_days, "strength_hyrox": target.strength_days},
            risk_flags={}, adjustments={}, rationale="Existing workout policies within your shared weekly rhythm.")
        check = deepcopy(snapshot)
        check["weeks"][0]["targets"] = target.model_dump(mode="json")
        check["running_outlook"] = {"actionable_sessions": generated}
        validate_plan_json_content(plan)
        if changed_week is None or target.week_start == changed_week:
            validate_proposal(plan, check)
        plans.append(plan)
    return PlanPreview(configuration=config, cutoff=cutoff, changed_week=changed_week, source_fingerprint=fingerprint,
        outlook=outlook, resolved_targets=tuple(targets), plans=tuple(plans),
        schedule_choice_ids=selected_choices, schedule_selection_source=selection_source,
        schedule_selection_rationales=selection_rationales,
        notes=tuple(notes))


def accept_plan_preview(session, preview: PlanPreview, *, as_of=None) -> tuple[UUID, ...]:
    """Atomically accept exactly the preview; retrying the same acceptance is harmless."""
    preview = PlanPreview.model_validate(preview.model_dump())
    if preview.cutoff != (as_of or date.today()):
        raise ValueError("This preview is from an earlier day. Build a fresh preview before accepting.")
    # Existing plan rows serialize competing accepts; unique week windows protect
    # the first creation. A savepoint also rolls back every week on later failure.
    with session.begin_nested():
        session.scalars(select(TrainingPlan).where(TrainingPlan.start_date <= preview.configuration.end_date,
            TrainingPlan.end_date >= preview.configuration.start_date).with_for_update()).all()
        existing = [v for v in session.scalars(select(PlanVersion).join(TrainingPlan).where(
                    TrainingPlan.start_date >= preview.configuration.start_date,
                    TrainingPlan.end_date <= preview.configuration.end_date))
                    if v.planner_metadata.get("guided_plan", {}).get("preview_id") == str(preview.id)]
        if existing:
            if len(existing) != (1 if preview.changed_week else 4) or any(v.status != "accepted" for v in existing):
                raise ValueError("This plan has since changed. Create a new preview.")
            return tuple(v.id for v in sorted(existing, key=lambda v: v.training_plan.start_date))
        _, _, _, current = _sources(session, preview.configuration, preview.cutoff)
        if current != preview.source_fingerprint:
            raise ValueError("Profile, goals, calendar, targets or feedback changed. Build a fresh preview.")
        # Reconstruct from the frozen sources to reject altered preview payloads.
        rebuilt = build_plan_preview(
            session, preview.configuration, cutoff=preview.cutoff, changed_week=preview.changed_week,
            schedule_choice_ids=preview.schedule_choice_ids,
        )
        if (rebuilt.plans != preview.plans or rebuilt.resolved_targets != preview.resolved_targets
                or rebuilt.outlook.model_dump(exclude={"reference"}) != preview.outlook.model_dump(exclude={"reference"})):
            raise ValueError("Preview contents changed. Build a fresh preview before accepting.")
        for target in preview.resolved_targets:
            if preview.changed_week is None or target.week_start == preview.changed_week:
                save_weekly_targets(session, target)
        versions = []
        for index, plan in enumerate(preview.plans):
            start, end = date.fromisoformat(plan["week_start"]), date.fromisoformat(plan["week_end"])
            if preview.changed_week is not None and start != preview.changed_week:
                continue
            snapshot = load_input_snapshot(session, start, end, as_of=preview.cutoff, include_outlook=False)
            snapshot["running_outlook"] = {"actionable_sessions": [
                *actionable_plan_sessions(preview.outlook, week_index=index),
                *actionable_hybrid_plan_sessions(preview.outlook, week_index=index),
            ]}
            version = create_plan_draft(session, deepcopy(plan), rendered_markdown=render_plan_markdown(plan),
                planner_metadata={"input_snapshot": snapshot, "guided_plan": {
                    "preview_id": str(preview.id), "configuration": preview.configuration.model_dump(mode="json"),
                    "source_fingerprint": preview.source_fingerprint, "workflow_version": WORKFLOW_VERSION,
                    "outlook": preview.outlook.model_dump(mode="json"),
                    "schedule_selection": {
                        "source": preview.schedule_selection_source,
                        "candidate_id": preview.schedule_choice_ids[index],
                        "rationale": preview.schedule_selection_rationales[index],
                    },
                }})
            accept_plan_version(session, version.id, activate_plan=not versions and preview.changed_week is None)
            versions.append(version.id)
        return tuple(versions)


def saved_plan_configuration(session, on_date: date, *, latest_fallback: bool = False) -> PlanConfiguration | None:
    """Find the shared configuration through current accepted weekly versions."""
    versions = session.scalars(select(PlanVersion).join(TrainingPlan).where(
        PlanVersion.status == "accepted", TrainingPlan.start_date <= on_date + timedelta(days=27),
        TrainingPlan.end_date >= on_date - timedelta(days=27)).order_by(PlanVersion.created_at.desc(), PlanVersion.version_number.desc()))
    fallback = None
    for version in versions:
        config = version.planner_metadata.get("guided_plan", {}).get("configuration")
        if config:
            value = PlanConfiguration.model_validate(config)
            fallback = fallback or value
            if value.start_date <= on_date <= value.end_date:
                return value
    return fallback if latest_fallback else None


def remove_fixed_commitment(session, request_id: UUID, *, as_of: date | None = None):
    """Remove a dated commitment, versioning an accepted workout when linked.

    Recurring occurrences are marked as explicit exceptions by the existing
    calendar deletion service, so reopening the week does not recreate them.
    Completed or changed workouts remain protected by the existing lifecycle.
    """
    linked = list(session.scalars(
        select(PlannedSession)
        .join(PlanVersion)
        .where(
            PlannedSession.calendar_request_id == request_id,
            PlanVersion.status == "accepted",
        )
    ))
    if len(linked) > 1:
        raise ValueError(
            "This commitment belongs to overlapping accepted plans. Remove it from its calendar card."
        )
    if linked:
        from garmin_training.manual_planning import change_accepted_workout

        return change_accepted_workout(
            session, linked[0].id, delete=True, as_of=as_of
        )
    from garmin_training.calendar_request_service import delete_workout_request

    delete_workout_request(session, request_id)
    return None
