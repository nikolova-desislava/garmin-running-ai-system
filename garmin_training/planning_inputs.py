"""Saved planning inputs, immutable proposal snapshots and deterministic checks.

The LLM can fill unspecified details and propose Auto counts. It cannot change
fixed fields, invent past performances, or override explicit day counts.
"""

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
from garmin_training.scheduling_policy import POLICY_VERSION, validate_same_day
from garmin_training.planning_profile import load_planning_profile, validate_profile_exercises, check_profile_ready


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


def load_input_snapshot(session, start: date, end: date, *, as_of: date | None = None,
                        include_outlook: bool = True):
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
        from garmin_training.recurring_calendar import recurring_names
        names = recurring_names(session, [r.id for r in saved_requests])
        completed = request_completion_dates(session, [r.id for r in saved_requests], as_of=as_of)
        requests = [{**r.model_dump(mode="json"), **({'recurring_name': names[r.id]} if r.id in names else {})} for r in saved_requests
                    if start <= r.request_date <= end and r.id not in completed]
        weeks.append({"targets": inputs.targets.model_dump(mode="json"), "requests": requests,
                      "day_policy": inputs.day_policy.model_dump(mode="json"),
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
    if current and current.planner_metadata.get("guided_plan"):
        include_outlook = False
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
    plan_context = {}
    if current and current.planner_metadata.get("guided_plan"):
        from garmin_training.plan_workflow import PlanConfiguration, configuration_goals
        config = PlanConfiguration.model_validate(current.planner_metadata["guided_plan"]["configuration"])
        plan_context = {"saved_goals": goals, "plan_configuration": config.model_dump(mode="json")}
        goals = [goal.model_dump(mode="json") for goal in configuration_goals(config)]
    from garmin_training.running_outlook_service import (
        actionable_outlook_snapshot,
    )
    outlook = actionable_outlook_snapshot(session, start, as_of=as_of) if include_outlook else None
    return {"schema_version": 4, "counting_policy": "weekly-day-counts-v1", "start": start.isoformat(), "end": end.isoformat(),
            "scheduling_policy": POLICY_VERSION,
            "as_of": as_of.isoformat(), "weeks": weeks,
            "feedback_context": format_recent_feedback_context(session, as_of=as_of),
            "base_version_id": str(current.id) if current else None, "accepted_sessions": accepted,
            "manual_removed": current.planner_metadata.get("manual_removed", []) if current else [],
            "goals": goals, "planning_profile": load_planning_profile(session, as_of=as_of),
            "running_outlook": outlook, **plan_context,
            **({"workflow": "guided_plan"} if not include_outlook else {})}


def snapshot_week_input(snapshot, week):
    """Use the same frozen scheduling problem for preflight and output checks."""
    from garmin_training.weekly_validation import WeekValidationInput
    requests = {r['id']: r for w in snapshot['weeks'] for r in w['requests']}
    monday = date.fromisoformat(week['targets']['week_start'])
    sunday = monday + timedelta(days=6)
    protected = []
    for record in snapshot['accepted_sessions']:
        item = record['prescription']
        if (prescription_is_protected(record, requests) and not item.get('calendar_request_id')
                and record['outcome'] not in {'completed', 'modified', 'skipped'}
                and snapshot['as_of'] <= item['date']
                and monday.isoformat() <= item['date'] <= sunday.isoformat()):
            protected.append({'date': item['date'], 'category': TYPE_CATEGORY[item['type']]})
    for item in (snapshot.get('running_outlook') or {}).get('actionable_sessions', []):
        if monday.isoformat() <= item['date'] <= sunday.isoformat():
            protected.append({
                'date': item['date'],
                'category': TYPE_CATEGORY[item['type']],
            })
    return WeekValidationInput(targets=week['targets'], as_of=snapshot['as_of'],
        requests=[{k: r[k] for k in ('week_start', 'request_date', 'workout')} for r in week['requests']],
        performed=week['performed'], day_policy=week.get('day_policy', {}), protected=protected,
        blocked_additions=[r for r in snapshot['manual_removed'] if monday.isoformat() <= r['date'] <= sunday.isoformat()])


def check_input_feasibility(session, snapshot):
    """Reject actionable input conflicts before spending an LLM call."""
    check_profile_ready(snapshot)
    start, end, as_of = (date.fromisoformat(snapshot[k]) for k in ("start", "end", "as_of"))
    for week in snapshot["weeks"]:
        monday = date.fromisoformat(week["targets"]["week_start"])
        explicit = any(week["targets"][f"{kind}_days"] is not None for kind in COUNTED)
        if explicit and (monday < start or monday + timedelta(days=6) > end):
            raise ValueError("Weekly targets need a full Monday–Sunday proposal. Select a calendar week.")
        if explicit or week["requests"]:
            result = validate_week(snapshot_week_input(snapshot, week))
            messages = []
            for conflict in result.conflicts:
                if not explicit and conflict.code == "unclassified_performed_workout":
                    continue
                messages.append(describe_conflict(conflict))
            if messages:
                raise ValueError("Resolve calendar inputs first: " + " ".join(dict.fromkeys(messages)))


def ensure_snapshot_current(session, snapshot):
    required = {'as_of', 'start', 'end', 'weeks', 'base_version_id', 'accepted_sessions', 'manual_removed'}
    if not isinstance(snapshot, dict) or not required <= snapshot.keys():
        raise ValueError('This legacy draft is missing required planning history. Its saved contents remain viewable. '
                         'Discard it and generate a fresh proposal before revising or accepting.')
    if snapshot.get('schema_version', 1) not in (1, 2, 3, 4):
        raise ValueError('This draft uses an unsupported snapshot schema. Generate a fresh proposal with the current planner.')
    try:
        for key in ('as_of', 'start', 'end'):
            CalendarWorkoutRequest.require_calendar_date(snapshot[key])
    except (TypeError, ValueError) as error:
        raise ValueError('This draft has incomplete planning dates. Discard it and generate a fresh proposal.') from error
    if snapshot["as_of"] < date.today().isoformat():
        raise ValueError("This draft was generated on an earlier day. Generate a fresh proposal.")
    current = load_input_snapshot(session, date.fromisoformat(snapshot["start"]),
                                  date.fromisoformat(snapshot["end"]),
                                  as_of=date.fromisoformat(snapshot["as_of"]),
                                  include_outlook=snapshot.get("workflow") != "guided_plan")
    if snapshot.get("workflow") == "guided_plan":
        # The guided workflow freezes all four weeks before acceptance. Its
        # sessions belong to that preview, independently of the legacy current
        # Week 1 outlook. All mutable source fields are still compared below.
        current["running_outlook"] = snapshot.get("running_outlook")
    if snapshot.get("schema_version", 1) < 2 and current["goals"]:
        raise ValueError("This draft predates structured goals. Generate a fresh proposal before accepting.")
    if snapshot.get("schema_version", 1) < 3 or "planning_profile" not in snapshot:
        raise ValueError("This draft predates saved-profile planning. Generate a fresh proposal; its original inputs cannot be reconstructed.")
    if snapshot.get("schema_version", 1) < 4 or "running_outlook" not in snapshot:
        raise ValueError(
            "This draft predates running-outlook integration. Generate a fresh proposal; "
            "its original outlook inputs cannot be reconstructed."
        )
    if snapshot['planning_profile'] != current['planning_profile']:
        raise ValueError("Training profile or legacy preferences changed. Generate a fresh proposal before accepting.")
    if current["base_version_id"] and not snapshot["base_version_id"]:
        raise ValueError("This draft is missing the week's accepted-session history. "
                         "Generate a fresh proposal before accepting.")
    if snapshot.get('scheduling_policy') != POLICY_VERSION:
        raise ValueError('This draft predates the current scheduling policy. Discard it and generate a fresh proposal; '
                         'historical inputs will not be reconstructed.')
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
        "Schedule up to two different training categories per date, including fixed commitments; preserve fixed overload without adding to it. "
        "Do not restore manually removed workouts unless a new explicit request asks for them."
    )


def validate_proposal(payload, snapshot, *, revision_scope=None):
    """Check one-to-one request fulfilment, fixed values, facts and day counts."""
    if (payload["week_start"], payload["week_end"]) != (snapshot["start"], snapshot["end"]):
        raise ValueError("Proposal must match the input snapshot dates")
    items = payload["sessions"]
    requests = {r["id"]: r for w in snapshot["weeks"] for r in w["requests"]}
    old = {r["prescription"]["source_session_id"]: r for r in snapshot["accepted_sessions"]}
    linked = {}
    sources = {}
    outlook = {
        item["outlook_intention_id"]: item
        for item in (snapshot.get("running_outlook") or {}).get("actionable_sessions", [])
    }
    seen_outlook = {}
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
        intention_id = item.get("outlook_intention_id")
        if intention_id:
            if intention_id in outlook:
                if intention_id in seen_outlook:
                    raise ValueError("Each actionable outlook intention needs one valid unique identity")
                expected = outlook[intention_id]
                if any(item.get(key) != value for key, value in expected.items()
                       if key != "source_session_id"):
                    raise ValueError("A weekly proposal cannot rewrite its actionable outlook session")
                seen_outlook[intention_id] = item
            elif not source or source not in old or (
                old[source]["prescription"].get("outlook_intention_id") != intention_id
            ):
                raise ValueError("An outlook intention ID must resolve to the current outlook or accepted lineage")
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
        if (not request_id and {"date": item["date"], "category": TYPE_CATEGORY[item["type"]]} in snapshot["manual_removed"]
                and (not source or any(item.get(k) != old[source]['prescription'].get(k) for k in ('date', 'type')))):
            raise ValueError(
                f"The proposal put {TYPE_CATEGORY[item['type']]} on {item['date']}, where you previously "
                "manually removed that activity. Generate again to schedule it on another allowed date, "
                "or add a calendar workout there if you want to allow it again. "
                "Reset generated week preserves individual workout deletions.")
    if set(seen_outlook) != set(outlook):
        raise ValueError("Proposal omitted an actionable outlook intention")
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
        protected = prescription_is_protected(record, requests) or (before['date'] < snapshot['as_of'] and record['outcome'] != 'skipped')
        if protected:
            after = sources.get(identity)
            # Missing optional legacy keys equal their serialized defaults.
            if after is None or any(after.get(k, False if k == "is_fixed" else None) != v
                                    for k, v in before.items() if k != "source_session_id"):
                raise ValueError("Proposal must preserve completed/modified and manually fixed workouts")
    changed = [item for item in items if not (
        item.get('source_session_id') in old and (
            prescription_is_protected(old[item['source_session_id']], requests)
            or item['date'] < snapshot['as_of']
            or revision_scope and item['source_session_id'] != revision_scope['session_id']) and all(
            item.get(key) == old[item['source_session_id']]['prescription'].get(key)
            for key in ('exercises', 'run_format', 'workout', 'template_id', 'session', 'duration_min', 'intensity')))]
    validate_profile_exercises(changed, snapshot.get('planning_profile'))
    for week in snapshot["weeks"]:
        monday = date.fromisoformat(week["targets"]["week_start"])
        dates = {kind: set() for kind in (*COUNTED, "other", "unknown")}
        entries = []
        factual_training = {p['performed_date'] for p in week['performed'] if p['category'] != 'recovery'}
        for performed in week["performed"]:
            dates[performed["category"]].add(performed["performed_date"])
            if performed['category'] != 'recovery' or performed['performed_date'] not in factual_training:
                entries.append((performed['performed_date'], performed['category'], True))
        for item in items:
            day = date.fromisoformat(item["date"])
            source = old.get(item.get("source_session_id"))
            # Facts replace their planned day and category, including actual-date corrections.
            if monday <= day <= monday + timedelta(days=6) and item["date"] >= snapshot["as_of"] and (
                not source or source["outcome"] not in {"completed", "modified", "skipped"}
            ):
                dates[TYPE_CATEGORY[item["type"]]].add(item["date"])
                entries.append((item['date'], TYPE_CATEGORY[item['type']],
                                bool(item.get('calendar_request_id') in requests or
                                     source and prescription_is_protected(source, requests))))
        policy = week.get('day_policy', {})
        for day, category, fixed in entries:
            if not fixed and day in policy.get('unavailable_dates', []):
                raise ValueError(f'{day}: unavailable for generated sessions; choose an available date.')
            if category != 'recovery' and day in policy.get('recovery_dates', []):
                raise ValueError(f'{day}: training conflicts with a reserved Rest/Recovery day.')
        if policy.get('allow_multiple_sessions') is False:
            for day in {d for d, _, _ in entries} - set(policy.get('multiple_session_dates', [])):
                training = [(k, fixed) for d, k, fixed in entries if d == day and k != 'recovery']
                if len(training) > 1 and any(not fixed for _, fixed in training):
                    raise ValueError(f'{day}: availability permits only one training session.')
        training_dates = set().union(*(dates[k] for k in dates if k != "recovery"))
        reserved_rest = {r["request_date"] for r in week["requests"] if r["workout"]["activity_type"] == "recovery"}
        performed_training = {p["performed_date"] for p in week["performed"] if p["category"] != "recovery"}
        reserved_rest |= {p["performed_date"] for p in week["performed"]
                          if p["category"] == "recovery"} - performed_training
        if reserved_rest & training_dates:
            raise ValueError("Proposal adds training on a fixed or completed Rest/Recovery day")
        validate_same_day(entries)
        dates["recovery"] -= training_dates
        explicit = any(week["targets"][f"{kind}_days"] is not None for kind in COUNTED)
        if explicit and dates["unknown"]:
            raise ValueError("Changed/mixed outcomes need a category before enforcing numeric weekly targets")
        for kind in COUNTED:
            target = week["targets"][f"{kind}_days"]
            if target is not None and len(dates[kind]) != target:
                raise ValueError(f"Proposal has {len(dates[kind])} {kind} days; the weekly target is {target}")


def validate_revision_scope(payload, snapshot, scope):
    """Rechecked on save AND acceptance; an LLM cannot expand a targeted edit."""
    selected = scope['session_id']
    before = {r['prescription']['source_session_id']: r['prescription'] for r in snapshot['accepted_sessions']}
    after = {i.get('source_session_id'): i for i in payload['sessions']}
    if selected not in before or set(after) != set(before) or len(after) != len(payload['sessions']):
        raise ValueError('A targeted revision must retain every accepted session and its lineage.')
    for identity, original in before.items():
        fields = ('date', 'scheduled_time', 'calendar_request_id', 'is_fixed') if identity == selected else set(original) | set(after[identity])
        if any(after[identity].get(k, False if k == 'is_fixed' else None) != original.get(k, False if k == 'is_fixed' else None)
               for k in fields):
            raise ValueError('A targeted revision can change only the selected prescription, on its original date. Unrelated sessions must remain unchanged.')
