"""Date-only adapter shared by the Training workspace and calendar prototype.

The renderer uses a fixed UTC coordinate system solely to prevent the wrapper's
dateClick.toISOString() from shifting the clicked day. No timezone conversion
or timestamp enters the domain. Accept only its exact midnight wire format.
"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from garmin_training.calendar_requests import CalendarWorkoutRequest, StoredCalendarWorkoutRequest


COLORS = {"run": "#247461", "strength": "#7655a0", "hyrox": "#b6537a",
          "dance": "#536d83", "other": "#536d83", "mixed": "#536d83",
          "recovery": "#687078", "rest": "#687078"}


def activity_label(value):
    return "Rest/Recovery" if value == "recovery" else value.title()


def subtype_label(value):
    return "HYROX" if value == "hyrox" else value.replace("_", " ").title() if value else "Unspecified"


def calendar_options(week_start: date) -> dict:
    return {
        "initialView": "dayGridWeek", "initialDate": week_start.isoformat(),
        "firstDay": 1, "timeZone": "UTC", "headerToolbar": False,
        "editable": True, "eventStartEditable": True, "eventDurationEditable": False,
        "eventResizableFromStart": False, "selectable": False,
        "displayEventTime": False, "eventDisplay": "block", "height": 450,
        "dayHeaderFormat": {"weekday": "short", "month": "short", "day": "numeric"},
    }


def calendar_event(request: StoredCalendarWorkoutRequest) -> dict:
    workout = request.workout
    detail = getattr(workout, "subtype", None)
    title = (subtype_label(detail) + " " if detail else "") + activity_label(workout.activity_type)
    if workout.activity_type == "other":
        title = workout.description
    if getattr(workout, "distance_km", None) is not None:
        title += f" · {workout.distance_km:g} km"
    elif getattr(workout, "duration_min", None) is not None:
        title += f" · {workout.duration_min:g} min"
    return {"id": str(request.id), "title": title, "start": request.request_date.isoformat(),
            "allDay": True, "color": COLORS[workout.activity_type]}


@dataclass(frozen=True)
class CalendarAction:
    kind: str
    request_id: UUID | None = None
    day: date | None = None
    old_day: date | None = None


def calendar_action(payload: dict) -> CalendarAction | None:
    """Reject malformed/timed callbacks; never turn eventsSet into a write."""
    callback = payload.get("callback")
    if callback not in {"dateClick", "eventClick", "eventChange"}:
        return None
    value = payload[callback]
    if callback == "dateClick":
        wire_date = value.get("date")
        suffix = "T00:00:00.000Z"
        if value.get("allDay") is not True or not isinstance(wire_date, str) or not wire_date.endswith(suffix):
            raise ValueError("Unexpected day-click format; no date was saved")
        day = CalendarWorkoutRequest.require_calendar_date(wire_date.removesuffix(suffix))
        return CalendarAction("add", day=day)
    event = value["event"]
    if event.get("allDay") is not True:
        raise ValueError("Only date-only workouts are supported")
    request_id = UUID(event["id"])
    if callback == "eventClick":
        return CalendarAction("edit", request_id=request_id)
    previous = value["oldEvent"]
    if UUID(previous["id"]) != request_id or previous.get("allDay") is not True:
        raise ValueError("Moved workout identity changed")
    day = CalendarWorkoutRequest.require_calendar_date(event["start"])
    old_day = CalendarWorkoutRequest.require_calendar_date(previous["start"])
    return CalendarAction("move", request_id=request_id, day=day, old_day=old_day)
