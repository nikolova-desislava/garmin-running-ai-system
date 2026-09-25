"""Saved planning inputs, immutable proposal snapshots and deterministic checks.

The LLM can fill unspecified details and propose Auto counts. It cannot change
fixed fields, invent past performances, or override explicit day counts.
"""

from collections import Counter
from datetime import date, time, timedelta
import json
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import select

from garmin_training.calendar_request_service import list_workout_requests
from garmin_training.calendar_completion import request_completion_dates
from garmin_training.calendar_requests import CalendarWorkoutRequest, WorkoutInput, STRENGTH_TEMPLATES
from garmin_training.goals import list_goals
from garmin_training.weekly_targets import week_start_for
from garmin_training.weekly_validation import COUNTED, validate_week, describe_conflict
from garmin_training.weekly_validation_service import load_week_validation_input


WORKOUT = TypeAdapter(WorkoutInput)
TYPE_CATEGORY = {"run": "run", "strength": "strength", "hyrox": "strength", "dance": "dance",
                 "rest": "recovery", "recovery": "recovery", "mixed": "other", "prehab": "other"}
SUBTYPE_TEMPLATES = {"easy": {"easy_run", "completed_run"}, "long": {"long_run"},
                     "tempo": {"tempo_run"}, "intervals": {"intervals"},
                     **{kind: set(templates) for kind, templates in STRENGTH_TEMPLATES.items()}}


def prescription_is_protected(record, requests):
    """Shared by model-output assembly and final preservation validation."""
    before = record["prescription"]
    request = requests.get(before.get("calendar_request_id"))
    unchanged = request and request["request_date"] == before["date"] and (
        WORKOUT.validate_python(request["workout"]).model_dump() ==
        WORKOUT.validate_python(before["workout"]).model_dump())
    return record["outcome"] in {"completed", "modified"} or (
        before.get("is_fixed") and (not before.get("calendar_request_id") or unchanged))


def validate_workout_details(item):
    """Typed details must agree with the prescription's existing flat fields."""
    if item.get("calendar_request_id"):
        UUID(item["calendar_request_id"])
        if item.get("workout") is None:
            raise ValueError("A calendar-linked session needs structured workout details")
    if item.get("workout") is None:
        if item["template_id"] == "custom":
            raise ValueError("A custom workout needs an Other description")
        return
    details = WORKOUT.validate_python(item["workout"]).model_dump()
    if details["activity_type"] != TYPE_CATEGORY[item["type"]]:
        raise ValueError("Workout activity does not match the session type")
    if details["activity_type"] == "recovery" and (
        item["template_id"] != "rest" or item["intensity"] not in {"very_easy", "easy", "not_reported"}
    ):
        raise ValueError("Rest/Recovery must use the rest template and only gentle optional activity")
    if item["template_id"] == "custom" and details["activity_type"] != "other":
        raise ValueError("Use a library template for run, strength or dance workouts")
    for key in ("intensity", "duration_min"):
        if details.get(key) is not None and details[key] != item[key]:
            raise ValueError(f"Workout {key} does not match the prescription")
    if details.get("subtype") and item["template_id"] not in SUBTYPE_TEMPLATES[details["subtype"]] | {"custom"}:
        raise ValueError("Workout style does not match the selected template")
    if details["activity_type"] == "other" and details["description"] != item["session"]:
        raise ValueError("Use the Other description as the session name")


def load_input_snapshot(session, start: date, end: date, *, as_of: date | None = None):
    """Read inputs and accepted identities before an LLM call, without writes."""
    from garmin_training.db.models import TrainingPlan
    from garmin_training.planning_lifecycle import accepted_version, plan_version_to_json
    from garmin_training.training_feedback import get_session_outcome, format_recent_feedback_context

    as_of = as_of or date.today()
    weeks = []
    monday = week_start_for(start)
    while monday <= end:
        inputs = load_week_validation_input(session, monday, as_of=as_of)
        saved_requests = list_workout_requests(session, monday)
        completed = request_completion_dates(session, [r.id for r in saved_requests], as_of=as_of)
        requests = [r.model_dump(mode="json") for r in saved_requests
                    if start <= r.request_date <= end and r.id not in completed]
        weeks.append({"targets": inputs.targets.model_dump(mode="json"), "requests": requests,
                      "completed_requests": [{"request_id": str(r.id), "date": completed[r.id].isoformat(),
                                              "activity_type": r.workout.activity_type}
                                             for r in saved_requests if r.id in completed],
                      "performed": [p.model_dump(mode="json") for p in sorted(inputs.performed, key=lambda p: str(p.outcome_id))]})
        monday += timedelta(days=7)
    # Saving resolves lineage within this date range, even when accepting another
    # week has superseded its plan. Generation must use that same accepted history.
    plan = session.scalar(select(TrainingPlan).where(
        TrainingPlan.start_date == start, TrainingPlan.end_date == end))
    current = accepted_version(plan) if plan else None
    accepted = []
    if current:
        payload = plan_version_to_json(current)
        for item, stored in zip(payload["sessions"], sorted(current.sessions,
                               key=lambda s: (s.scheduled_date, s.scheduled_time or time.min))):
            outcome = get_session_outcome(session, stored)
            accepted.append({"prescription": {**item, "source_session_id": str(stored.id)},
                             "outcome": outcome.status if outcome else None})
    accepted.sort(key=lambda record: record["prescription"]["source_session_id"])
    goals = [goal.model_dump(mode="json") for goal in list_goals(session, include_archived=False)]
    return {"schema_version": 2, "counting_policy": "weekly-day-counts-v1", "start": start.isoformat(), "end": end.isoformat(),
            "as_of": as_of.isoformat(), "weeks": weeks,
            "feedback_context": format_recent_feedback_context(session, as_of=as_of),
            "base_version_id": str(current.id) if current else None, "accepted_sessions": accepted,
            "manual_removed": current.planner_metadata.get("manual_removed", []) if current else [],
            "goals": goals}


def check_input_feasibility(session, snapshot):
    """Reject actionable input conflicts before spending an LLM call."""
    start, end, as_of = (date.fromisoformat(snapshot[k]) for k in ("start", "end", "as_of"))
    for week in snapshot["weeks"]:
        monday = date.fromisoformat(week["targets"]["week_start"])
        explicit = any(week["targets"][f"{kind}_days"] is not None for kind in COUNTED)
        if explicit and (monday < start or monday + timedelta(days=6) > end):
            raise ValueError("Weekly targets need a full Monday–Sunday proposal. Select a calendar week.")
        if explicit or week["requests"]:
            result = validate_week(load_week_validation_input(session, monday, as_of=as_of))
            messages = []
            for conflict in result.conflicts:
                if not explicit and conflict.code == "unclassified_performed_workout":
                    continue
                messages.append(describe_conflict(conflict))
            if messages:
                raise ValueError("Resolve calendar inputs first: " + " ".join(dict.fromkeys(messages)))


def ensure_snapshot_current(session, snapshot):
    if snapshot["as_of"] < date.today().isoformat():
        raise ValueError("This draft was generated on an earlier day. Generate a fresh proposal.")
    current = load_input_snapshot(session, date.fromisoformat(snapshot["start"]),
                                  date.fromisoformat(snapshot["end"]),
                                  as_of=date.fromisoformat(snapshot["as_of"]))
    if snapshot.get("schema_version", 1) < 2:
        if current["goals"]:
            raise ValueError(
                "This draft predates structured goals. Generate a fresh proposal before accepting."
            )
        legacy_current = dict(current)
        legacy_current.pop("goals", None)
        legacy_current["schema_version"] = 1
        if legacy_current != snapshot:
            raise ValueError("Inputs, feedback or accepted workouts changed. Generate a fresh proposal before accepting.")
        return
    if current["base_version_id"] and not snapshot["base_version_id"]:
        raise ValueError("This draft is missing the week's accepted-session history. "
                         "Generate a fresh proposal before accepting.")
    if current != snapshot:
        raise ValueError("Inputs, feedback or accepted workouts changed. Generate a fresh proposal before accepting.")


def snapshot_context(snapshot):
    active_goals = [goal for goal in snapshot.get("goals", []) if goal.get("status") == "active"]
    planner_snapshot = dict(snapshot)
    planner_snapshot["goals"] = active_goals
    return (
        "Authoritative planning inputs and accepted identities (JSON):\n" + json.dumps(planner_snapshot) + "\n"
        "These dated inputs override conflicting legacy weekly notes. Every request must appear exactly once, "
        "using calendar_request_id and workout (the same typed activity/details shape). Preserve its date and "
        "every non-null field exactly; fill null fields conservatively. Keep flat intensity/duration consistent. "
        "For Other use type mixed, template custom and its description as session name. For other activities "
        "use the library templates. Run distance_km is the total including warm-up and cool-down. "
        "Retain source_session_id for accepted sessions. Preserve completed/modified prescriptions exactly. "
        "completed_requests are factual activity/date confirmations, not future prescriptions. "
        "Do not add them as new sessions or infer their distance, duration or effort from requested details. "
        "Preserve is_fixed sessions unless their linked calendar request was changed by the user. "
        "Omit skipped prescriptions from future work; do not invent past workouts. "
        "Count DISTINCT DATES by activity, HYROX as strength. Count actual completed work on its actual date. "
        "Explicit weekly counts are exact; null means Auto, which you may propose with a brief rationale. "
        "Recovery counts only explicit rest/recovery dates without training; do not infer unrecorded past rest. "
        "Calendar activity_type recovery means Rest/Recovery: use type rest or recovery and the rest template. "
        "Optional gentle walking/mobility belongs in its explanation, never an additional training session. "
        "Add at most one workout per date unless the user already requested or accepted multiple. "
        "Do not restore manually removed workouts unless a new explicit request asks for them."
    )


def validate_proposal(payload, snapshot):
    """Check one-to-one request fulfilment, fixed values, facts and day counts."""
    if (payload["week_start"], payload["week_end"]) != (snapshot["start"], snapshot["end"]):
        raise ValueError("Proposal must match the input snapshot dates")
    items = payload["sessions"]
    requests = {r["id"]: r for w in snapshot["weeks"] for r in w["requests"]}
    old = {r["prescription"]["source_session_id"]: r for r in snapshot["accepted_sessions"]}
    linked = {}
    sources = {}
    for item in items:
        source = item.get("source_session_id")
        # Compatibility with older outputs: retain an unambiguous identity only.
        if not source:
            candidates = [identity for identity, record in old.items()
                          if item.get("calendar_request_id") and record["prescription"].get("calendar_request_id") == item["calendar_request_id"]]
            if not candidates:
                candidates = [identity for identity, record in old.items() if all(
                record["prescription"].get(k) == item.get(k) for k in ("date", "type", "template_id"))]
            if len(candidates) == 1:
                source = item["source_session_id"] = candidates[0]
        if source:
            if source not in old or source in sources:
                raise ValueError("Each retained accepted session needs a unique valid source_session_id")
            sources[source] = item
        if item.get("scheduled_time") and (source not in old or
                item["scheduled_time"] != old[source]["prescription"].get("scheduled_time")):
            raise ValueError("Calendar planning uses dates only; do not add workout times")
        request_id = item.get("calendar_request_id")
        if request_id:
            if request_id in linked:
                raise ValueError("A calendar request must appear exactly once")
            linked[request_id] = item
            if request_id not in requests and not (source in old and old[source]["outcome"] in {"completed", "modified"}):
                raise ValueError("Proposal refers to a removed or unknown calendar request")
        if item["date"] < snapshot["as_of"] and source not in old:
            raise ValueError("A proposal cannot invent a workout in the past")
        if item["date"] < snapshot["as_of"] and source in old and any(
            item.get(key) != old[source]["prescription"].get(key)
            for key in ("date", "session", "type", "template_id", "duration_min", "intensity", "exercises", "run_format", "workout")
        ):
            raise ValueError("A proposal cannot rewrite past prescriptions or move future work into the past")
        if not source and not request_id and {"date": item["date"], "category": TYPE_CATEGORY[item["type"]]} in snapshot["manual_removed"]:
            raise ValueError("A proposal cannot restore a manually removed workout without a new request")
    for identity, request in requests.items():
        item = linked.get(identity)
        if item is None:
            raise ValueError("Proposal omitted a calendar workout request")
        if item["date"] != request["request_date"]:
            raise ValueError("Proposal changed a fixed workout date")
        details = WORKOUT.validate_python(item.get("workout")).model_dump()
        if any(details.get(k) != v for k, v in request["workout"].items() if v is not None):
            raise ValueError("Proposal changed a fixed workout detail")
    for identity, record in old.items():
        before = record["prescription"]
        protected = prescription_is_protected(record, requests)
        if protected:
            after = sources.get(identity)
            # Missing optional legacy keys equal their serialized defaults.
            if after is None or any(after.get(k, False if k == "is_fixed" else None) != v
                                    for k, v in before.items() if k != "source_session_id"):
                raise ValueError("Proposal must preserve completed/modified and manually fixed workouts")
    # An accepted multi-session date or explicit requests can authorize that many
    # future sessions. Rest/mobility blocks are not permission to add extra training.
    capacity = Counter(r["prescription"]["date"] for r in old.values()
                       if TYPE_CATEGORY[r["prescription"]["type"]] != "recovery")
    requested_capacity = Counter(r["request_date"] for r in requests.values()
                                 if r["workout"]["activity_type"] != "recovery")
    counts = Counter(i["date"] for i in items if TYPE_CATEGORY[i["type"]] != "recovery")
    if any(n > max(1, capacity[day], requested_capacity[day]) for day, n in counts.items()):
        raise ValueError("Proposal added multiple workouts on a date without an existing commitment")
    for week in snapshot["weeks"]:
        monday = date.fromisoformat(week["targets"]["week_start"])
        dates = {kind: set() for kind in (*COUNTED, "other", "unknown")}
        for performed in week["performed"]:
            dates[performed["category"]].add(performed["performed_date"])
        for item in items:
            day = date.fromisoformat(item["date"])
            source = old.get(item.get("source_session_id"))
            # Facts replace their planned day and category, including actual-date corrections.
            if monday <= day <= monday + timedelta(days=6) and item["date"] >= snapshot["as_of"] and (
                not source or source["outcome"] not in {"completed", "modified", "skipped"}
            ):
                dates[TYPE_CATEGORY[item["type"]]].add(item["date"])
        training_dates = set().union(*(dates[k] for k in dates if k != "recovery"))
        reserved_rest = {r["request_date"] for r in week["requests"] if r["workout"]["activity_type"] == "recovery"}
        performed_training = {p["performed_date"] for p in week["performed"] if p["category"] != "recovery"}
        reserved_rest |= {p["performed_date"] for p in week["performed"]
                          if p["category"] == "recovery"} - performed_training
        if reserved_rest & training_dates:
            raise ValueError("Proposal adds training on a fixed or completed Rest/Recovery day")
        dates["recovery"] -= training_dates
        explicit = any(week["targets"][f"{kind}_days"] is not None for kind in COUNTED)
        if explicit and dates["unknown"]:
            raise ValueError("Changed/mixed outcomes need a category before enforcing numeric weekly targets")
        for kind in COUNTED:
            target = week["targets"][f"{kind}_days"]
            if target is not None and len(dates[kind]) != target:
                raise ValueError(f"Proposal has {len(dates[kind])} {kind} days; the weekly target is {target}")
