"""Versioned upcoming prescription edits and removal of unperformed sessions."""

from copy import deepcopy
from datetime import date, time
from uuid import UUID

from sqlalchemy import select

from garmin_training.calendar_request_service import (
    delete_workout_request, get_workout_request, move_workout_request, update_workout_request,
)
from garmin_training.calendar_requests import CalendarWorkoutRequest, STRENGTH_TEMPLATES
from garmin_training.db.models import PlannedSession, TrainingPlan, SessionOutcome
from garmin_training.planning import validate_plan_json_content
from garmin_training.planning_inputs import TYPE_CATEGORY
from garmin_training.planning_lifecycle import accept_plan_version, create_plan_draft, plan_version_to_json
from garmin_training.training_feedback import get_session_outcome


def render_manual_plan(payload):
    """Render the saved prescription, without retaining an obsolete AI schedule."""
    lines = ["# Weekly Training Plan", f"\n{payload['week_start']} to {payload['week_end']}",
             "\n## Summary", f"Focus: {payload['focus']}", "\n## Weekly Schedule"]
    if not payload["sessions"]:
        lines.append("No workouts scheduled.")
    for item in sorted(payload["sessions"], key=lambda s: s["date"]):
        lines.extend([f"\n### {item['date']} ({item['day']}) — {item['session']}",
                      f"{item['type']} · {item['intensity']} · {item['duration_min']} minutes"])
        if item.get("workout"):
            details = item["workout"]
            if details.get("subtype"):
                lines.append(f"Style: {details['subtype'].replace('_', ' ')}")
            if details.get("distance_km") is not None:
                lines.append(f"Total distance: {details['distance_km']:g} km")
        if item.get("run_format"):
            lines.append(item["run_format"])
        for exercise in item["exercises"]:
            lines.append("- " + ", ".join(f"{key}: {value}" for key, value in exercise.items() if value is not None))
        lines.extend([item["purpose"], f"Fallback: {item['fallback']}"])
    lines.append("\nManual changes saved. Training load and recovery spacing have not been re-evaluated.")
    return "\n\n".join(lines)


def change_accepted_workout(session, session_id: UUID, *, changes: dict | None = None,
                            delete: bool = False, as_of: date | None = None,
                            expected_date: date | None = None, move_reason: str | None = None,
                            move_note: str | None = None):
    """Save immediately; caller owns commit/rollback. Never calls an LLM.

    Upcoming prescriptions can be edited; past unperformed work can only be
    rescheduled (date-only) or removed. Old prescriptions/outcomes
    remain in the prior version. Linked calendar inputs change in the same
    transaction so the next proposal cannot undo the user's explicit edit.
    """
    as_of = as_of or date.today()
    planned = session.get(PlannedSession, session_id)
    if planned is None:
        raise ValueError("Workout no longer exists")
    current = planned.plan_version
    plan = session.scalar(select(TrainingPlan).where(TrainingPlan.id == current.training_plan_id)
                          .with_for_update().execution_options(populate_existing=True))
    session.refresh(current)
    if current.status != "accepted":
        raise ValueError("The accepted plan changed. Reopen the current workout before editing.")
    outcome = get_session_outcome(session, planned)
    if outcome and outcome.status in {"completed", "modified"}:
        raise ValueError("Completed/changed workouts are protected. Use feedback to correct the record.")
    if expected_date is not None and planned.scheduled_date != expected_date:
        raise ValueError("This workout changed elsewhere. Reopen the current workout.")
    changes = deepcopy(changes or {})
    date_only = set(changes) == {'date'}
    if planned.scheduled_date < as_of and not delete and not date_only:
        raise ValueError("Past workouts can be deleted, but not rewritten. Use feedback to correct the record.")
    allowed = {"date", "session", "intensity", "duration_min", "run_format", "exercises", "workout"}
    if set(changes) - allowed or (delete and changes):
        raise ValueError("Unsupported workout edit")
    payload = plan_version_to_json(current)
    selected = None
    for item, stored in zip(payload["sessions"], sorted(current.sessions,
                           key=lambda s: (s.scheduled_date, s.scheduled_time or time.min))):
        item["source_session_id"] = str(stored.id)
        if stored.id == session_id:
            selected = item
    if delete:
        payload["sessions"].remove(selected)
    else:
        selected.update(changes)
        if changes:
            # An explicit edit creates a new user-owned prescription. Retain the
            # session lineage, but do not claim it is still the exact outlook intention.
            selected.pop("outlook_intention_id", None)
        destination = CalendarWorkoutRequest.require_calendar_date(selected["date"])
        if destination < as_of:
            raise ValueError("Move an upcoming workout to today or a future date")
        if not plan.start_date <= destination <= plan.end_date:
            raise ValueError("Move within this saved plan's date range. Transfers between separate weeks are not supported yet.")
        if date_only and destination == planned.scheduled_date:
            raise ValueError("Choose a different date for the move")
        selected.update(date=destination.isoformat(), day=destination.strftime("%A"), is_fixed=True)
        if not isinstance(selected["session"], str) or not 1 <= len(selected["session"].strip()) <= 200:
            raise ValueError("Workout name must contain 1–200 characters")
        selected["session"] = selected["session"].strip()
        if selected.get("workout"):
            details = selected["workout"] = deepcopy(selected["workout"])
            if details["activity_type"] not in {"run", "recovery"}:
                details["duration_min"] = selected["duration_min"]
            if details["activity_type"] != "recovery":
                details["intensity"] = None if selected["intensity"] == "not_reported" else selected["intensity"]
            if details["activity_type"] == "strength" and details.get("subtype") in STRENGTH_TEMPLATES:
                templates = STRENGTH_TEMPLATES[details["subtype"]]
                if selected["template_id"] not in templates:
                    selected["template_id"] = templates[0]
                selected["type"] = "hyrox" if details["subtype"] == "hyrox" else "strength"
            if details["activity_type"] == "other":
                details["description"] = selected["session"]
    validate_plan_json_content(payload)
    rescheduled = not delete and destination != planned.scheduled_date
    if rescheduled and outcome is None:
        session.add(SessionOutcome(planned_session=planned, status='moved',
            change_reason=move_reason, notes=move_note, weak_reasons=[],
            replacement_description=f'Rescheduled to {destination.isoformat()}.'))
        session.flush()
    if planned.calendar_request_id:
        linked = get_workout_request(session, planned.calendar_request_id)
        if linked:
            if delete:
                delete_workout_request(session, linked.id)
            else:
                update_workout_request(session, linked.id, selected["workout"])
                move_workout_request(session, linked.id, destination)
        elif not delete:
            selected.pop("calendar_request_id", None)
    removed = deepcopy(current.planner_metadata.get("manual_removed", []))
    if delete:
        removed.append({"date": planned.scheduled_date.isoformat(), "category": TYPE_CATEGORY[planned.session_type]})
    # Keep historical AI analysis on the old version, not beside a changed schedule.
    payload.update(load_check={}, risk_flags={}, adjustments={},
                   rationale="User edited the accepted schedule; load and spacing have not been re-evaluated.")
    draft = create_plan_draft(session, payload, rendered_markdown=render_manual_plan(payload),
                              planner_metadata={"operation": "manual_delete" if delete else "manual_reschedule" if rescheduled else "manual_edit",
                                                "rescheduled_session_ids": [str(planned.id)] if rescheduled else [],
                                                "reschedule": {"from_date": planned.scheduled_date.isoformat(),
                                                               "to_date": destination.isoformat(), "reason": move_reason} if rescheduled else None,
                                                "from_version_id": str(current.id), "manual_removed": removed})
    return accept_plan_version(session, draft.id, activate_plan=False)
