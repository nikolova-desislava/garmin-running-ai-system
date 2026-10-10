"""Bounded, validated alternatives for the planning assistant.

The LLM may select among these candidates but cannot invent candidate contents.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import date, time
from hashlib import sha256
import json
import re
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from garmin_training.assistant_contracts import AdjustmentCandidate, WeekView, WorkoutView
from garmin_training.db.models import AssistantProposal, AssistantRun, PlannedSession
from garmin_training.manual_planning import render_manual_plan
from garmin_training.planning import validate_plan_json_content
from garmin_training.planning_lifecycle import (
    accept_plan_version, create_plan_draft, get_plan_version, plan_version_to_json,
)
from garmin_training.scheduling_policy import scheduling_advisories, validate_same_day
from garmin_training.training_profile import get_training_profile
from garmin_training.workout_architecture import WORKOUT_BLUEPRINTS, default_exercise_catalog


ADJUSTMENT_POLICY_VERSION = "assistant-adjustments-v1"
TEMPLATE_BLUEPRINTS = {
    "lower_strength_glute": "lower_strength",
    "upper_core_prehab": "upper_strength",
    "full_body_hyrox_strength": "full_body_strength",
    "hyrox_strength_station": "hyrox_strength_station",
    "hyrox_station_technique": "hyrox_station_technique",
    "hyrox_conditioning": "hyrox_conditioning",
}


def _normalized(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _candidate_id(kind: str, payload: dict) -> str:
    digest = sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:24]
    return f"{kind}-{digest}"


def _raw_session(session: Session, workout: WorkoutView) -> PlannedSession:
    stored = session.get(PlannedSession, workout.session_id)
    if stored is None or stored.plan_version_id != workout.version_id:
        raise ValueError("The selected workout is no longer available")
    if stored.plan_version.status != "accepted":
        raise ValueError("The selected workout is no longer in the accepted plan")
    if workout.completed:
        raise ValueError("Completed or changed workouts cannot be adjusted")
    if workout.fixed:
        raise ValueError("This workout is fixed. Use the manual editor to change it")
    return stored


def substitution_candidates(
    session: Session,
    week: WeekView,
    workout: WorkoutView,
    *,
    target_exercise: str,
    requested_equipment: tuple[str, ...] = (),
    limit: int = 4,
) -> tuple[AdjustmentCandidate, ...]:
    stored = _raw_session(session, workout)
    catalog = default_exercise_catalog()
    lookup = {_normalized(key): item for key, item in catalog.items()}
    lookup.update({_normalized(item.label): item for item in catalog.values()})
    target_index = next(
        (index for index, item in enumerate(stored.exercises)
         if _normalized(str(item.get("name", ""))) == _normalized(target_exercise)),
        None,
    )
    if target_index is None:
        raise ValueError("Choose an exercise exactly as it appears in this workout")
    current = lookup.get(_normalized(str(stored.exercises[target_index].get("name", ""))))
    if current is None:
        raise ValueError("This exercise is not linked to the reviewed exercise catalogue")

    saved = get_training_profile(session)
    avoided = {
        _normalized(value)
        for value in ((*saved.profile.avoided_exercises, *saved.profile.excluded_movements) if saved else ())
    }
    unavailable = set(saved.profile.unavailable_equipment if saved else ())
    required_equipment = set(requested_equipment)
    existing = {_normalized(str(item.get("name", ""))) for item in stored.exercises}
    alternatives = []
    for exercise in catalog.values():
        if exercise.exercise_key == current.exercise_key or _normalized(exercise.label) in existing:
            continue
        if not set(current.movement_patterns) & set(exercise.movement_patterns):
            continue
        if _normalized(exercise.label) in avoided or _normalized(exercise.exercise_key) in avoided:
            continue
        if unavailable and set(exercise.equipment) and set(exercise.equipment).issubset(unavailable):
            continue
        if required_equipment and set(exercise.equipment).isdisjoint(required_equipment):
            continue
        overlap = len(set(current.movement_patterns) & set(exercise.movement_patterns))
        goal_overlap = len(set(current.goal_tags) & set(exercise.goal_tags))
        alternatives.append((overlap, goal_overlap, exercise.exercise_key, exercise))
    alternatives.sort(key=lambda item: (-item[0], -item[1], item[2]))

    candidates = []
    for _, _, _, alternative in alternatives:
        exercises = deepcopy(stored.exercises)
        exercises[target_index] = {**exercises[target_index], "name": alternative.label}
        if not _preserves_required_slots(stored.template_id, exercises, lookup):
            continue
        changes = {"exercises": exercises}
        payload = {"session_id": str(stored.id), "changes": changes}
        candidates.append(AdjustmentCandidate(
            candidate_id=_candidate_id("substitution", payload), kind="exercise_substitution",
            label=f"Replace {current.label} with {alternative.label}",
            summary=(
                f"Preserves the shared movement pattern: "
                f"{', '.join(sorted(set(current.movement_patterns) & set(alternative.movement_patterns)))}."
            ),
            source_version_id=stored.plan_version_id, source_session_id=stored.id,
            source_fingerprint=week.source_fingerprint, changes=changes,
            features={
                "from_exercise_key": current.exercise_key,
                "to_exercise_key": alternative.exercise_key,
                "shared_patterns": sorted(set(current.movement_patterns) & set(alternative.movement_patterns)),
                "equipment": list(alternative.equipment),
                "policy": ADJUSTMENT_POLICY_VERSION,
            },
            findings=("Shared movement pattern does not prove identical loading or personal response.",),
        ))
        if len(candidates) >= limit:
            break
    return tuple(candidates)


def _numeric_sets(exercises: list[dict]) -> int | None:
    values = []
    for item in exercises:
        value = item.get("sets")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        values.append(int(value))
    return sum(values)


def _preserves_required_slots(template_id: str, exercises: list[dict], lookup: dict) -> bool:
    blueprint_key = TEMPLATE_BLUEPRINTS.get(template_id)
    blueprint = WORKOUT_BLUEPRINTS.get(blueprint_key) if blueprint_key else None
    if blueprint is None:
        return False
    definitions = [lookup.get(_normalized(str(item.get("name", "")))) for item in exercises]
    return all(
        any(definition and set(definition.movement_patterns) & set(slot.allowed_patterns)
            for definition in definitions)
        for slot in blueprint.slots if slot.required
    )


def session_adjustment_candidates(
    session: Session,
    week: WeekView,
    workout: WorkoutView,
    *,
    reason: str,
) -> tuple[AdjustmentCandidate, ...]:
    stored = _raw_session(session, workout)
    if reason not in {"limited_time", "ordinary_fatigue"}:
        raise ValueError("This adjustment reason is not supported by the reviewed policy")
    if stored.session_type not in {"strength", "hyrox", "mixed", "prehab"}:
        return ()
    catalog = default_exercise_catalog()
    lookup = {_normalized(item.label): item for item in catalog.values()}
    exercises = deepcopy(stored.exercises)
    total_sets = _numeric_sets(exercises)
    candidates = []

    accessory_patterns = {"glute_isolation", "lower_limb_prehab", "trunk_control", "carry", "shoulder"}
    removable = [
        index for index, item in enumerate(exercises)
        if (matched := lookup.get(_normalized(str(item.get("name", ""))))) is not None
        and set(matched.movement_patterns) & accessory_patterns
        and _preserves_required_slots(
            stored.template_id, [value for position, value in enumerate(exercises) if position != index], lookup,
        )
    ]
    if reason == "limited_time" and len(exercises) >= 5 and removable:
        index = removable[-1]
        removed_sets = exercises[index].get("sets")
        remaining_sets = total_sets - int(removed_sets) if total_sets is not None and isinstance(removed_sets, (int, float)) else None
        if remaining_sets is not None and remaining_sets >= 12:
            shortened = deepcopy(exercises)
            removed = shortened.pop(index)
            changes = {"exercises": shortened}
            payload = {"session_id": str(stored.id), "changes": changes}
            candidates.append(AdjustmentCandidate(
                candidate_id=_candidate_id("shorten", payload), kind="session_adjustment",
                label=f"Shorten by removing {removed['name']}",
                summary="Keeps the earlier session anchors and removes one catalogue-matched accessory.",
                source_version_id=stored.plan_version_id, source_session_id=stored.id,
                source_fingerprint=week.source_fingerprint, changes=changes,
                features={"reason": reason, "removed_exercise": removed["name"],
                          "remaining_known_sets": remaining_sets, "policy": ADJUSTMENT_POLICY_VERSION},
                findings=(
                    "The remaining exercises still cover every required blueprint slot.",
                    "Shortening preserves structure but does not guarantee an equivalent training effect.",
                ),
            ))
    if reason == "ordinary_fatigue" and total_sets is not None and total_sets > 12 and removable:
        reduced = deepcopy(exercises)
        reductions = []
        for index in reversed(removable):
            if total_sets <= 12:
                break
            value = reduced[index].get("sets")
            if isinstance(value, (int, float)) and value > 1:
                reduced[index]["sets"] = int(value) - 1
                total_sets -= 1
                reductions.append(reduced[index]["name"])
        if reductions:
            changes = {"exercises": reduced, "intensity": "moderate" if stored.intensity == "hard" else stored.intensity}
            payload = {"session_id": str(stored.id), "changes": changes}
            candidates.append(AdjustmentCandidate(
                candidate_id=_candidate_id("fatigue", payload), kind="session_adjustment",
                label="Keep the session anchors and trim accessory sets",
                summary=f"Reduces one set from {', '.join(reductions)} while retaining {total_sets} known sets.",
                source_version_id=stored.plan_version_id, source_session_id=stored.id,
                source_fingerprint=week.source_fingerprint, changes=changes,
                features={"reason": reason, "reduced_exercises": reductions,
                          "remaining_known_sets": total_sets, "policy": ADJUSTMENT_POLICY_VERSION},
                findings=(
                    "This is a reviewed product adjustment for ordinary fatigue, not a readiness measurement.",
                    "Pain, illness, or persistent unusual fatigue requires a different decision.",
                ),
            ))
    return tuple(candidates)


def week_schedule_candidates(
    session: Session,
    week: WeekView,
    *,
    as_of: date,
    limit: int = 4,
) -> tuple[AdjustmentCandidate, ...]:
    if week.plan_version_id is None:
        return ()
    version = get_plan_version(session, week.plan_version_id)
    editable = [
        item for item in version.sessions
        if week.week_start <= item.scheduled_date <= week.week_end
        and item.scheduled_date >= as_of and not item.is_fixed and item.calendar_request_id is None
        and not (item.outcome and item.outcome.status in {"completed", "modified"})
    ]
    candidates = []
    for index, first in enumerate(editable):
        for second in editable[index + 1:]:
            if first.scheduled_date == second.scheduled_date:
                continue
            payload = plan_version_to_json(version)
            mapping = {str(first.id): second.scheduled_date, str(second.id): first.scheduled_date}
            for item, stored in zip(payload["sessions"], sorted(
                version.sessions, key=lambda row: (row.scheduled_date, row.scheduled_time or time.min)
            )):
                item["source_session_id"] = str(stored.id)
                destination = mapping.get(str(stored.id))
                if destination:
                    item.update(date=destination.isoformat(), day=destination.strftime("%A"), is_fixed=True)
            try:
                validate_plan_json_content(payload)
                validate_same_day([
                    (date.fromisoformat(item["date"]),
                     "strength" if item["type"] == "hyrox" else item["type"],
                     bool(item.get("is_fixed")) and item.get("source_session_id") not in mapping)
                    for item in payload["sessions"]
                ])
            except ValueError:
                continue
            demanding = [{"date": item["date"], "intensity": item["intensity"],
                          "lower_body_load": item["lower_body_load"]} for item in payload["sessions"]]
            warnings = tuple(scheduling_advisories(demanding))
            changes = {"date_swaps": {key: value.isoformat() for key, value in mapping.items()}}
            identity_payload = {"version": str(version.id), **changes}
            candidates.append(AdjustmentCandidate(
                candidate_id=_candidate_id("schedule", identity_payload), kind="week_schedule",
                label=f"Swap {first.name} and {second.name}",
                summary=f"Move {first.name} to {second.scheduled_date} and {second.name} to {first.scheduled_date}.",
                source_version_id=version.id, source_fingerprint=week.source_fingerprint,
                changes=changes,
                features={
                    "first": {"name": first.name, "date": first.scheduled_date.isoformat(),
                              "intensity": first.intensity, "lower_body_load": first.lower_body_load},
                    "second": {"name": second.name, "date": second.scheduled_date.isoformat(),
                               "intensity": second.intensity, "lower_body_load": second.lower_body_load},
                    "advisories": list(warnings), "policy": ADJUSTMENT_POLICY_VERSION,
                }, findings=warnings,
            ))
            if len(candidates) >= limit:
                return tuple(candidates)
    return tuple(candidates)


def accept_assistant_proposal(session: Session, proposal_id: UUID, *, as_of: date) -> PlanVersion | None:
    """Revalidate and apply one pending candidate exactly once."""
    proposal = session.scalar(select(AssistantProposal).where(
        AssistantProposal.id == proposal_id).with_for_update())
    if proposal is None:
        raise ValueError("Assistant proposal no longer exists")
    if proposal.status != "pending":
        if proposal.status == "accepted" and proposal.accepted_version_id:
            return get_plan_version(session, proposal.accepted_version_id)
        raise ValueError("Assistant proposal is no longer pending")
    version = get_plan_version(session, proposal.source_version_id)
    if version.status != "accepted":
        proposal.status = "expired"
        session.flush()
        return None
    from garmin_training.assistant_context import load_week_context
    current, _ = load_week_context(session, version.training_plan.start_date, as_of=as_of,
                                   selected_session_id=proposal.source_session_id,
                                   accepted_plan_id=version.training_plan_id)
    if current.source_fingerprint != proposal.source_fingerprint:
        proposal.status = "expired"
        session.flush()
        return None

    payload = plan_version_to_json(version)
    ordered_sessions = sorted(
        version.sessions,
        key=lambda row: (row.scheduled_date, row.scheduled_time or time.min),
    )
    if len(payload["sessions"]) != len(ordered_sessions):
        raise ValueError("The proposal source plan could not be reconstructed safely")
    for item, stored in zip(payload["sessions"], ordered_sessions):
        item["source_session_id"] = str(stored.id)
    if proposal.kind in {"exercise_substitution", "session_adjustment"}:
        target = next((item for item in payload["sessions"]
                       if item.get("source_session_id") == str(proposal.source_session_id)), None)
        if target is None:
            raise ValueError("The proposal target is no longer in the accepted plan")
        target.update(deepcopy(proposal.payload["changes"]))
        target["is_fixed"] = True
    else:
        swaps = proposal.payload["changes"]["date_swaps"]
        for item in payload["sessions"]:
            destination = swaps.get(item.get("source_session_id"))
            if destination:
                day = date.fromisoformat(destination)
                item.update(date=destination, day=day.strftime("%A"), is_fixed=True)
    validate_plan_json_content(payload)
    draft = create_plan_draft(
        session, payload, rendered_markdown=render_manual_plan(payload),
        planner_metadata={
            "rationale_original_sessions": version.planner_metadata.get("rationale_original_sessions",
                version.planner_metadata.get("input_snapshot", {}).get("running_outlook", {}).get("actionable_sessions", [])),
            "operation": "assistant_adjustment", "assistant_proposal_id": str(proposal.id),
            "assistant_candidate_id": proposal.candidate_id, "from_version_id": str(version.id),
            "policy": ADJUSTMENT_POLICY_VERSION,
        },
    )
    accepted = accept_plan_version(session, draft.id, activate_plan=False)
    proposal.status = "accepted"
    proposal.accepted_version_id = accepted.id
    run = session.get(AssistantRun, proposal.run_id)
    if run is not None:
        run.status = "completed"
    session.flush()
    return accepted


def reject_assistant_proposal(session: Session, proposal_id: UUID) -> None:
    proposal = session.scalar(select(AssistantProposal).where(
        AssistantProposal.id == proposal_id).with_for_update())
    if proposal is None:
        raise ValueError("Assistant proposal no longer exists")
    if proposal.status == "accepted":
        raise ValueError("An accepted proposal cannot be rejected")
    proposal.status = "rejected"
    run = session.get(AssistantRun, proposal.run_id)
    if run is not None:
        run.status = "completed"
    session.flush()


__all__ = [
    "ADJUSTMENT_POLICY_VERSION", "accept_assistant_proposal", "reject_assistant_proposal",
    "session_adjustment_candidates", "substitution_candidates", "week_schedule_candidates",
]
