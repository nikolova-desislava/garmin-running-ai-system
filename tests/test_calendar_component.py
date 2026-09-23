from datetime import date
from uuid import uuid4

import pytest

from garmin_training.calendar_component import calendar_action, calendar_event, calendar_options
from garmin_training.calendar_requests import StoredCalendarWorkoutRequest


def test_component_options_and_event_keep_dates_and_disable_resizing():
    row = StoredCalendarWorkoutRequest(id=uuid4(), week_start="2026-09-21", request_date="2026-09-24",
                                      workout={"activity_type": "run", "distance_km": 6})
    event = calendar_event(row)
    assert event["start"] == "2026-09-24" and event["allDay"] is True
    assert event["id"] == str(row.id) and "6 km" in event["title"]
    assert "end" not in event
    options = calendar_options(row.week_start)
    assert options["timeZone"] == "UTC" and options["firstDay"] == 1
    assert options["eventDurationEditable"] is False


@pytest.mark.parametrize("day", ["2026-03-29", "2026-10-25", "2027-01-03"])
def test_day_click_accepts_only_fixed_renderer_midnight(day):
    action = calendar_action({"callback": "dateClick", "dateClick": {"allDay": True, "date": day + "T00:00:00.000Z"}})
    assert action.kind == "add" and action.day == date.fromisoformat(day)


@pytest.mark.parametrize("wire_date,all_day", [
    ("2026-03-28T23:00:00.000Z", True), ("2026-03-29T00:00:00+01:00", True),
    ("2026-03-29T00:00:00.000Z", False), ("2026-02-30T00:00:00.000Z", True),
])
def test_date_shift_or_timed_callback_is_rejected(wire_date, all_day):
    with pytest.raises(ValueError):
        calendar_action({"callback": "dateClick", "dateClick": {"allDay": all_day, "date": wire_date}})


def test_move_checks_identity_and_preserves_date_only_payload():
    identity = str(uuid4())
    payload = {"callback": "eventChange", "eventChange": {
        "oldEvent": {"id": identity, "start": "2026-09-24", "allDay": True},
        "event": {"id": identity, "start": "2026-09-27", "allDay": True},
    }}
    action = calendar_action(payload)
    assert action.old_day == date(2026, 9, 24) and action.day == date(2026, 9, 27)
    payload["eventChange"]["event"]["id"] = str(uuid4())
    with pytest.raises(ValueError, match="identity"):
        calendar_action(payload)
    assert calendar_action({"callback": "eventsSet", "eventsSet": {"events": []}}) is None
