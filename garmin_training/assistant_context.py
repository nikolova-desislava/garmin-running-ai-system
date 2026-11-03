"""Read-only current-state tools for the planning assistant."""

from __future__ import annotations

from datetime import date, timedelta
from hashlib import sha256
import json
import re
from uuid import UUID, NAMESPACE_URL, uuid5

from sqlalchemy.orm import Session

from garmin_training.assistant_contracts import ExerciseView, WeekView, WorkoutView
from garmin_training.athlete_state import build_athlete_state_snapshot
from garmin_training.training_workspace import load_training_week
from garmin_training.weekly_targets import week_start_for
from garmin_training.workout_architecture import default_exercise_catalog
from garmin_training.assistant_rationale import recorded_rationale, outlook_summary, audit_workouts
from garmin_training.planning_lifecycle import plan_version_to_json
from garmin_training.planning_claims import week_planning_claims, workout_planning_claims
from garmin_training.explanation_content import enrich_workout


def _normalized(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _catalog_lookup():
    catalog = default_exercise_catalog()
    lookup = {}
    for key, exercise in catalog.items():
        lookup[_normalized(key)] = exercise
        lookup[_normalized(exercise.label)] = exercise
    return lookup


def _exercise_view(raw: dict, lookup) -> ExerciseView:
    matched = lookup.get(_normalized(str(raw.get("name", ""))))
    return ExerciseView(
        name=str(raw.get("name") or "Unspecified exercise"),
        exercise_key=matched.exercise_key if matched else None,
        sets=raw.get("sets"), reps=raw.get("reps"), duration=raw.get("duration"),
        distance=raw.get("distance"), rest=raw.get("rest"), notes=raw.get("notes"),
        movement_patterns=matched.movement_patterns if matched else (),
        roles=matched.exercise_roles if matched else (),
        muscle_tags=matched.muscle_tags if matched else (),
        primary_muscles=matched.primary_muscles if matched else (),
        supporting_muscles=matched.supporting_muscles if matched else (),
        muscle_notes=matched.muscle_notes if matched else None,
        muscle_source_refs=matched.muscle_source_refs if matched else (),
        movement_family=matched.movement_family if matched else None,
        goal_tags=matched.goal_tags if matched else (),
        combine_with=matched.combine_with if matched else (),
        demand=matched.demand_floor.model_dump(mode="json") if matched else {},
        catalogue_source=matched.source_ref if matched else None,
    )


def _workout(item, outcome, lookup) -> WorkoutView:
    distance = (item.workout or {}).get("distance_km") if item.workout else None
    outcome_data = None
    if outcome is not None:
        outcome_data = {
            "status": outcome.status,
            "actual_date": outcome.actual_date.isoformat() if outcome.actual_date else None,
            "actual_duration_min": outcome.actual_duration_min,
            "actual_distance_km": outcome.actual_distance_km,
            "actual_interval_details": outcome.actual_interval_details,
            "difficulty": outcome.difficulty,
            "perceived_intensity": outcome.perceived_intensity,
            "perceived_exertion": outcome.perceived_exertion,
            "feeling": outcome.feeling,
            "weak_reasons": tuple(outcome.weak_reasons or ()),
            "change_reason": outcome.change_reason,
            "replacement_description": outcome.replacement_description,
            "notes": outcome.notes,
        }
    return WorkoutView(
        session_id=item.id, version_id=item.plan_version_id, date=item.scheduled_date,
        name=item.name, session_type=item.session_type, intensity=item.intensity,
        lower_body_load=item.lower_body_load, duration_min=item.planned_duration_min,
        distance_km=distance, purpose=item.purpose, fallback=item.fallback,
        run_format=item.run_format,
        exercises=tuple(_exercise_view(raw, lookup) for raw in item.exercises),
        fixed=item.is_fixed, calendar_request_id=item.calendar_request_id,
        completed=bool(outcome and outcome.status in {"completed", "modified"}),
        outcome=outcome_data,
        source_refs=(f"plan_version:{item.plan_version_id}", f"planned_session:{item.id}"),
    )


def load_week_context(
    session: Session,
    week_start: date,
    *,
    as_of: date,
    selected_session_id: UUID | None = None,
    accepted_plan_id: UUID | None = None,
) -> tuple[WeekView, WorkoutView | None]:
    start = week_start_for(week_start)
    view = load_training_week(session, start, as_of=as_of, accepted_plan_id=accepted_plan_id)
    lookup = _catalog_lookup()
    workouts = tuple(
        _workout(item, view.outcomes.get(item.id), lookup)
        for item in (view.accepted.sessions if view.accepted else ())
        if start <= item.scheduled_date <= start + timedelta(days=6)
    )
    guided = view.accepted.planner_metadata.get("guided_plan", {}) if view.accepted else {}
    outlook = guided.get("outlook") or {}
    if view.accepted:
        from datetime import time
        saved = sorted(view.accepted.sessions, key=lambda item: (item.scheduled_date, item.scheduled_time or time.min))
        raws = dict(zip((item.id for item in saved), plan_version_to_json(view.accepted)["sessions"]))
        originals = view.accepted.planner_metadata.get("rationale_original_sessions",
            view.accepted.planner_metadata.get("input_snapshot", {}).get("running_outlook", {}).get("actionable_sessions", []))
        workouts = tuple(item.model_copy(update={"rationale": recorded_rationale(raws[item.session_id], outlook, originals)}) for item in workouts)
    workouts = tuple(enrich_workout(item.model_copy(update={"planning_claims": workout_planning_claims(item)})) for item in workouts)
    state = build_athlete_state_snapshot(
        session, cutoff=as_of, commitment_start=start, commitment_end=start + timedelta(days=27),
    )
    names = {f"calendar_request:{request.id}": view.recurring_names.get(request.id)
             or getattr(request.workout, "description", None) for request in view.requests}
    commitments = tuple(item.model_copy(update={"name": names[item.commitment_id]})
                        if not item.name and names.get(item.commitment_id) else item
                        for item in state.future_commitments)
    saved_goals = tuple(goal.model_dump(mode="json") for goal in state.goals if goal.status == "active")
    goals = saved_goals
    if guided.get("configuration"):
        from garmin_training.plan_workflow import PlanConfiguration, configuration_goals
        goals = tuple(goal.model_dump(mode="json") for goal in configuration_goals(
            PlanConfiguration.model_validate(guided["configuration"])))
    recovery = tuple(item.model_dump(mode="json") for item in state.recovery_observations)
    missing = tuple(item.message for item in state.missing_data)
    raw = {
        "week": start.isoformat(), "version": str(view.accepted.id) if view.accepted else None,
        "workouts": [item.model_dump(mode="json") for item in workouts], "goals": goals,
        "recovery": recovery, "missing": missing,
        "outlook": outlook_summary(outlook),
        "baseline": [item.model_dump(mode="json") for item in state.declared_baseline],
        "actual_history": [item.model_dump(mode="json") for item in state.actual_exposures],
        "profile": state.profile.model_dump(mode="json") if state.profile else {},
        "as_of": as_of.isoformat(), "saved_goals": saved_goals,
        "weekly_targets": view.targets.model_dump(mode="json"),
        "calendar_validation": view.validation.model_dump(mode="json"),
        "future_commitments": [item.model_dump(mode="json") for item in commitments],
    }
    fingerprint = sha256(json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    context = WeekView(
        week_start=start, week_end=start + timedelta(days=6), as_of=as_of,
        plan_version_id=view.accepted.id if view.accepted else None,
        plan_focus=view.accepted.focus if view.accepted else None,
        workouts=workouts, goals=goals, recovery=recovery, missing_data=missing,
        saved_goals=saved_goals, weekly_targets=view.targets,
        calendar_validation=view.validation, future_commitments=commitments,
        source_fingerprint=fingerprint,
        outlook=outlook_summary(outlook),
        athlete_baseline=tuple(item.model_dump(mode="json") for item in state.declared_baseline),
        actual_history=tuple(item.model_dump(mode="json") for item in state.actual_exposures),
        profile_context=state.profile.model_dump(mode="json") if state.profile else {},
        context_id=str(view.accepted.id) if view.accepted else None,
        audit_findings=audit_workouts(workouts),
        planning_claims=week_planning_claims(workouts),
    )
    selected = next((item for item in workouts if item.session_id == selected_session_id), None)
    return context, selected


def preview_context(preview, week_index: int) -> WeekView:
    """Frozen explanation-only context; preview identities are never database workout IDs."""
    from garmin_training.plan_workflow import PlanPreview
    preview = PlanPreview.model_validate(preview)
    plan = preview.plans[week_index]
    outlook = preview.outlook.model_dump(mode="json")
    from garmin_training.running_outlook_service import actionable_plan_sessions, actionable_hybrid_plan_sessions
    originals = [*actionable_plan_sessions(preview.outlook, week_index=week_index),
                 *actionable_hybrid_plan_sessions(preview.outlook, week_index=week_index)]
    lookup = _catalog_lookup()
    state = preview.outlook.source_state
    def factual_outcome(raw):
        source_id = raw.get("source_session_id")
        request_id = raw.get("calendar_request_id")
        exposure = next((x for x in state.actual_exposures if (
            source_id and source_id in {str(identity) for identity in x.lineage_session_ids}
        ) or (request_id and x.performance_id == f"calendar_request:{request_id}")), None)
        if exposure is None:
            return None
        return {"status": exposure.completion_kind, "actual_date": exposure.performed_on.isoformat(),
                "actual": exposure.actual.model_dump(mode="json"), "performance_id": exposure.performance_id}
    workouts = tuple(WorkoutView(
        session_id=uuid5(NAMESPACE_URL, f"preview:{preview.id}:{week_index}:{index}"),
        version_id=preview.id, date=date.fromisoformat(raw["date"]), name=raw["session"],
        session_type=raw["type"], intensity=raw["intensity"], lower_body_load=raw["lower_body_load"],
        duration_min=raw.get("duration_min"), distance_km=(raw.get("workout") or {}).get("distance_km"),
        purpose=raw.get("purpose", ""), fallback=raw.get("fallback", ""), run_format=raw.get("run_format"),
        exercises=tuple(_exercise_view(e, lookup) for e in raw.get("exercises", [])),
        fixed=bool(raw.get("is_fixed")), calendar_request_id=raw.get("calendar_request_id"),
        source_refs=(f"preview:{preview.id}",),
        completed=factual_outcome(raw) is not None, outcome=factual_outcome(raw),
        rationale=recorded_rationale(raw, outlook, originals),
    ) for index, raw in enumerate(plan["sessions"]))
    workouts = tuple(enrich_workout(item.model_copy(update={"planning_claims": workout_planning_claims(item)})) for item in workouts)
    fingerprint = sha256(preview.model_dump_json().encode()).hexdigest()
    return WeekView(
        week_start=date.fromisoformat(plan["week_start"]), week_end=date.fromisoformat(plan["week_end"]),
        as_of=preview.cutoff, weekly_targets=preview.resolved_targets[week_index],
        future_commitments=state.future_commitments,
        context_kind="preview", context_id=str(preview.id), plan_focus=plan.get("focus"),
        workouts=workouts, outlook=outlook_summary(outlook), source_fingerprint=fingerprint,
        goals=tuple(g.model_dump(mode="json") for g in state.goals),
        athlete_baseline=tuple(x.model_dump(mode="json") for x in state.declared_baseline),
        actual_history=tuple(x.model_dump(mode="json") for x in state.actual_exposures),
        profile_context=state.profile.model_dump(mode="json") if state.profile else {},
        recovery=tuple(x.model_dump(mode="json") for x in state.recovery_observations),
        missing_data=tuple(x.message for x in state.missing_data), audit_findings=audit_workouts(workouts),
        planning_claims=week_planning_claims(workouts),
    )


__all__ = ["load_week_context"]
