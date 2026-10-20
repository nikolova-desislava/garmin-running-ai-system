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
from garmin_training.db.models import AssistantProposal, AssistantRun, AssistantThread, PlannedSession, TrainingPlan
from garmin_training.manual_planning import render_manual_plan
from garmin_training.planning import validate_plan_json_content
from garmin_training.planning_lifecycle import (
    accept_plan_version, create_plan_draft, get_plan_version, plan_version_to_json,
)
from garmin_training.scheduling_policy import scheduling_advisories, validate_same_day
from garmin_training.training_profile import get_training_profile
from garmin_training.training_feedback import get_session_outcome
from garmin_training.workout_architecture import WORKOUT_BLUEPRINTS, default_exercise_catalog


ADJUSTMENT_POLICY_VERSION = "assistant-adjustments-v3"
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


def _equipment_key(value: str) -> str:
    """Normalize catalogue spelling without guessing equipment equivalence."""
    normalized = _normalized(value).replace(" ", "_")
    return {
        "dumbbell": "dumbbells",
        "kettlebell": "kettlebells",
        "band": "bands",
    }.get(normalized, normalized)


def _candidate_id(kind: str, payload: dict) -> str:
    digest = sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:24]
    return f"{kind}-{digest}"


def workout_adjustment_blocker(workout: WorkoutView, *, as_of: date) -> str | None:
    """Explain immutable boundaries before offering an adjustment or calling selection."""
    if workout.completed or workout.outcome:
        return "This workout already has recorded feedback. Use feedback to correct the record."
    if workout.date < as_of:
        return "Past prescriptions cannot be rewritten. Record feedback or use the calendar to reschedule."
    if workout.fixed or workout.calendar_request_id is not None:
        return "This workout is a fixed or linked calendar commitment. Use the manual editor to change it."
    return None


def _raw_session(session: Session, workout: WorkoutView, *, as_of: date) -> PlannedSession:
    stored = session.get(PlannedSession, workout.session_id)
    if stored is None or stored.plan_version_id != workout.version_id:
        raise ValueError("The selected workout is no longer available")
    if stored.plan_version.status != "accepted":
        raise ValueError("The selected workout is no longer in the accepted plan")
    # Re-read stored facts: the view can predate feedback or a manual edit.
    if get_session_outcome(session, stored) is not None:
        raise ValueError("Workouts with recorded feedback cannot be adjusted")
    if stored.scheduled_date < as_of:
        raise ValueError("Past prescriptions cannot be adjusted")
    if stored.is_fixed or stored.calendar_request_id is not None:
        raise ValueError("This workout is fixed or linked. Use the manual editor to change it")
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
    stored = _raw_session(session, workout, as_of=week.as_of or date.today())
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
    unavailable = {_equipment_key(item) for item in (saved.profile.unavailable_equipment if saved else ())}
    required_equipment = {_equipment_key(item) for item in requested_equipment}
    existing = {_normalized(str(item.get("name", ""))) for item in stored.exercises}
    alternatives = []
    for exercise in catalog.values():
        if exercise.exercise_key == current.exercise_key or _normalized(exercise.label) in existing:
            continue
        if not set(current.movement_patterns) & set(exercise.movement_patterns):
            continue
        if _normalized(exercise.label) in avoided or _normalized(exercise.exercise_key) in avoided:
            continue
        exercise_equipment = {_equipment_key(item) for item in exercise.equipment}
        if unavailable and exercise_equipment and exercise_equipment.issubset(unavailable):
            continue
        if required_equipment and exercise_equipment.isdisjoint(required_equipment):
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


def compatible_equipment_message(
    session: Session,
    week: WeekView,
    workout: WorkoutView,
    *,
    target_exercise: str,
    requested_equipment: tuple[str, ...] = (),
) -> str | None:
    """Explain when the existing exercise already supports the requested equipment.

    This is a catalogue fact and creates no plan mutation. It is deliberately narrow:
    no requested equipment means the user may want a substitution for another reason.
    """
    if not requested_equipment:
        return None
    stored = _raw_session(session, workout, as_of=week.as_of or date.today())
    target = next(
        (item for item in stored.exercises
         if _normalized(str(item.get("name", ""))) == _normalized(target_exercise)),
        None,
    )
    if target is None:
        raise ValueError("Choose an exercise exactly as it appears in this workout")
    catalog = default_exercise_catalog()
    lookup = {_normalized(key): item for key, item in catalog.items()}
    lookup.update({_normalized(item.label): item for item in catalog.values()})
    current = lookup.get(_normalized(str(target.get("name", ""))))
    if current is None:
        raise ValueError("This exercise is not linked to the reviewed exercise catalogue")
    supported = {_equipment_key(item) for item in current.equipment}
    requested = {_equipment_key(item) for item in requested_equipment}
    usable = sorted(supported & requested)
    if not usable:
        return None
    equipment = ", ".join(item.replace("_", " ") for item in usable)
    return (
        f"You can use {equipment} for {current.label}. Keep the same sets and reps. "
        "There’s no need to replace the exercise."
    )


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
    stored = _raw_session(session, workout, as_of=week.as_of or date.today())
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
                summary=f"Remove {removed['name']} and keep the other exercises as planned.",
                source_version_id=stored.plan_version_id, source_session_id=stored.id,
                source_fingerprint=week.source_fingerprint, changes=changes,
                features={"reason": reason, "removed_exercise": removed["name"],
                          "remaining_known_sets": remaining_sets, "policy": ADJUSTMENT_POLICY_VERSION},
                findings=(
                    "This keeps the main movements but reduces the total work.",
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
                label="Reduce accessory sets",
                summary=f"Remove one set from {', '.join(reductions)}, leaving {total_sets} sets in total."
                        + (" Change the session effort from hard to moderate." if stored.intensity == "hard" else ""),
                source_version_id=stored.plan_version_id, source_session_id=stored.id,
                source_fingerprint=week.source_fingerprint, changes=changes,
                features={"reason": reason, "reduced_exercises": reductions,
                          "remaining_known_sets": total_sets, "policy": ADJUSTMENT_POLICY_VERSION},
                findings=(
                    "Pain, illness or unusual ongoing fatigue needs a different approach.",
                ),
            ))
    return tuple(candidates)


def _allows_requested_pair(moving: dict, other: dict) -> bool:
    """Apply the same reviewed same-day combinations used by four-week scheduling."""
    def category(item):
        workout = item.get("workout") or {}
        if item.get("type") == "hyrox" or workout.get("subtype") == "hyrox":
            return "hyrox"
        return workout.get("activity_type") or item.get("type")

    def quality(item):
        workout = item.get("workout") or {}
        return category(item) == "run" and workout.get("subtype") in {"tempo", "intervals"}

    def upper_strength(item):
        return category(item) == "strength" and item.get("template_id") == "upper_core_prehab"

    pair = (moving, other)
    if any(quality(item) for item in pair):
        companion = other if quality(moving) else moving
        return upper_strength(companion)
    if any(category(item) == "hyrox" for item in pair):
        companion = other if category(moving) == "hyrox" else moving
        workout = companion.get("workout") or {}
        return (workout.get("activity_type") == "other"
                and workout.get("intensity") in {"very_easy", "easy"})
    return False


def _validate_schedule_change(session: Session, week: WeekView, version, payload: dict,
                              moves: dict[str, str], *, as_of: date,
                              require_swap: bool = False) -> None:
    """Use existing scheduling rules with explicit links, commitments and actuals."""
    from garmin_training.planning_inputs import TYPE_CATEGORY

    changed = {item.id: item for item in version.sessions if str(item.id) in moves}
    if not moves or len(changed) != len(moves):
        raise ValueError("A schedule adjustment must reference saved workouts")
    if require_swap and (len(changed) != 2 or
            sorted(moves.values()) != sorted(item.scheduled_date.isoformat() for item in changed.values())):
        raise ValueError("A schedule adjustment must preserve the original pair of dates")
    for identity, item in ((str(identity), item) for identity, item in changed.items()):
        destination = date.fromisoformat(moves[identity])
        if (not week.week_start <= item.scheduled_date <= week.week_end
                or not week.week_start <= destination <= week.week_end
                or destination < as_of or item.scheduled_date < as_of
                or item.is_fixed or item.calendar_request_id is not None
                or get_session_outcome(session, item) is not None):
            raise ValueError("Only future editable workouts without feedback can be swapped")

    affected = set(moves.values()) | {item.scheduled_date.isoformat() for item in changed.values()}
    entries = []
    represented_sessions = {str(item.id) for item in version.sessions}
    represented_requests = {f"calendar_request:{item.calendar_request_id}" for item in version.sessions if item.calendar_request_id}
    for raw, stored in zip(payload["sessions"], sorted(
            version.sessions, key=lambda row: (row.scheduled_date, row.scheduled_time or time.min))):
        if raw["date"] not in affected or get_session_outcome(session, stored) is not None:
            continue
        if str(stored.id) in moves and {"date": raw["date"], "category": TYPE_CATEGORY[raw["type"]]} in version.planner_metadata.get("manual_removed", []):
            raise ValueError("The proposed date contains a manual exclusion for this activity")
        entries.append((raw["date"], TYPE_CATEGORY[raw["type"]], str(stored.id) not in moves))
    for commitment in week.future_commitments:
        if commitment.scheduled_date.isoformat() not in affected:
            continue
        if represented_sessions.intersection(map(str, commitment.lineage_session_ids)):
            continue
        if commitment.commitment_id in represented_requests:
            continue
        entries.append((commitment.scheduled_date.isoformat(),
                        TYPE_CATEGORY.get(commitment.activity_type, commitment.activity_type), True))
    for exposure in week.actual_history:
        if exposure["performed_on"] in affected:
            activity = exposure.get("performed_activity_type")
            entries.append((exposure["performed_on"], TYPE_CATEGORY.get(activity, "unknown"), True))
    validate_same_day(entries)
    if not require_swap:
        by_date = {}
        for raw in payload["sessions"]:
            by_date.setdefault(raw["date"], []).append(raw)
        for identity, destination in moves.items():
            moving = next(raw for raw in payload["sessions"]
                          if raw.get("source_session_id") == identity)
            companions = [raw for raw in by_date[destination] if raw is not moving]
            if companions and not all(_allows_requested_pair(moving, other) for other in companions):
                raise ValueError("The requested date conflicts with the shared same-day scheduling rules")


def _validate_schedule_swap(session: Session, week: WeekView, version, payload: dict,
                            swaps: dict[str, str], *, as_of: date) -> None:
    _validate_schedule_change(
        session, week, version, payload, swaps, as_of=as_of, require_swap=True,
    )


def week_schedule_candidates(
    session: Session,
    week: WeekView,
    *,
    as_of: date,
    limit: int = 4,
    target_session_id: UUID | None = None,
    destination_date: date | None = None,
) -> tuple[AdjustmentCandidate, ...]:
    if week.plan_version_id is None:
        return ()
    version = get_plan_version(session, week.plan_version_id)
    if version.status != "accepted":
        return ()
    editable = [
        item for item in version.sessions
        if week.week_start <= item.scheduled_date <= week.week_end
        and item.scheduled_date >= as_of and not item.is_fixed and item.calendar_request_id is None
        and get_session_outcome(session, item) is None
    ]
    if target_session_id is not None or destination_date is not None:
        if target_session_id is None or destination_date is None:
            return ()
        target = next((item for item in editable if item.id == target_session_id), None)
        if target is None or target.scheduled_date == destination_date:
            return ()
        payload = plan_version_to_json(version)
        move = {str(target.id): destination_date.isoformat()}
        for raw, stored in zip(payload["sessions"], sorted(
                version.sessions, key=lambda row: (row.scheduled_date, row.scheduled_time or time.min)
        )):
            raw["source_session_id"] = str(stored.id)
            if stored.id == target.id:
                raw.update(
                    date=destination_date.isoformat(), day=destination_date.strftime("%A"), is_fixed=True,
                )
        try:
            validate_plan_json_content(payload)
            _validate_schedule_change(
                session, week, version, payload, move, as_of=as_of,
            )
        except ValueError:
            return ()
        demanding = [{"date": item["date"], "intensity": item["intensity"],
                      "lower_body_load": item["lower_body_load"]} for item in payload["sessions"]]
        warnings = tuple(scheduling_advisories(demanding))
        changes = {"date_moves": move}
        identity_payload = {"version": str(version.id), **changes}
        return (AdjustmentCandidate(
            candidate_id=_candidate_id("schedule-move", identity_payload), kind="week_schedule",
            label=f"Move {target.name} to {destination_date:%A %d %b}",
            summary=(f"Move {target.name} from {target.scheduled_date:%A %d %b} "
                     f"to {destination_date:%A %d %b}; every other workout keeps its date."),
            source_version_id=version.id, source_session_id=target.id,
            source_fingerprint=week.source_fingerprint, changes=changes,
            features={
                "workout": {"name": target.name, "from": target.scheduled_date.isoformat(),
                            "to": destination_date.isoformat(), "intensity": target.intensity,
                            "lower_body_load": target.lower_body_load},
                "advisories": list(warnings), "policy": ADJUSTMENT_POLICY_VERSION,
            }, findings=warnings,
        ),)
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
                _validate_schedule_swap(session, week, version, payload,
                    {key: value.isoformat() for key, value in mapping.items()}, as_of=as_of)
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
    # Serialize acceptance with the existing manual editor's plan-level lock.
    session.scalar(select(TrainingPlan).where(TrainingPlan.id == version.training_plan_id)
                   .with_for_update().execution_options(populate_existing=True))
    session.refresh(version)
    if version.status != "accepted":
        proposal.status = "expired"
        session.flush()
        return None
    from garmin_training.assistant_context import load_week_context
    thread = session.get(AssistantThread, proposal.thread_id)
    if thread is None:
        raise ValueError("Assistant conversation no longer exists")
    current, _ = load_week_context(session, thread.selected_week, as_of=as_of,
                                   selected_session_id=proposal.source_session_id,
                                   accepted_plan_id=version.training_plan_id)
    if current.source_fingerprint != proposal.source_fingerprint:
        proposal.status = "expired"
        session.flush()
        return None
    if proposal.payload.get("features", {}).get("policy") != ADJUSTMENT_POLICY_VERSION:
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
        selected = next((item for item in current.workouts if item.session_id == proposal.source_session_id), None)
        if selected is None:
            raise ValueError("The proposal target is no longer in the selected week")
        _raw_session(session, selected, as_of=as_of)
        target = next((item for item in payload["sessions"]
                       if item.get("source_session_id") == str(proposal.source_session_id)), None)
        if target is None:
            raise ValueError("The proposal target is no longer in the accepted plan")
        target.update(deepcopy(proposal.payload["changes"]))
        target["is_fixed"] = True
    elif proposal.kind == "week_schedule":
        changes = proposal.payload["changes"]
        moves = changes.get("date_moves") or changes.get("date_swaps")
        if not moves:
            raise ValueError("The schedule proposal contains no dated change")
        for item in payload["sessions"]:
            destination = moves.get(item.get("source_session_id"))
            if destination:
                day = date.fromisoformat(destination)
                item.update(date=destination, day=day.strftime("%A"), is_fixed=True)
        if "date_moves" in changes:
            _validate_schedule_change(session, current, version, payload, moves, as_of=as_of)
        else:
            _validate_schedule_swap(session, current, version, payload, moves, as_of=as_of)
    else:
        raise ValueError("Unsupported assistant proposal kind")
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
    "ADJUSTMENT_POLICY_VERSION", "accept_assistant_proposal", "compatible_equipment_message",
    "reject_assistant_proposal",
    "session_adjustment_candidates", "substitution_candidates", "week_schedule_candidates",
]
