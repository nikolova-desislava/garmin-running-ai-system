from datetime import date, datetime, timezone

import pytest
from pydantic import ValidationError

from garmin_training.calendar_requests import (
    CalendarWorkoutRequest,
    DanceWorkoutInput,
    OtherWorkoutInput,
    RunWorkoutInput,
    StrengthWorkoutInput,
)


def request(workout, **dates):
    return CalendarWorkoutRequest.model_validate({
        "week_start": "2026-09-21",
        "request_date": "2026-09-24",
        "workout": workout,
        **dates,
    })


@pytest.mark.parametrize("subtype", ["easy", "long", "intervals", "tempo"])
def test_run_choices_and_unspecified_values(subtype):
    result = request({"activity_type": "run", "subtype": subtype})
    assert isinstance(result.workout, RunWorkoutInput)
    assert result.workout.subtype == subtype
    assert result.workout.distance_km is None
    assert result.workout.intensity is None


@pytest.mark.parametrize("subtype", ["upper_body", "lower_body", "hyrox", "full_body"])
def test_strength_choices_and_optional_duration(subtype):
    result = request({"activity_type": "strength", "subtype": subtype})
    assert isinstance(result.workout, StrengthWorkoutInput)
    assert result.workout.duration_min is None
    assert result.workout.intensity is None


@pytest.mark.parametrize("activity_type,optional_fields", [
    ("run", ["subtype", "distance_km", "intensity"]),
    ("strength", ["subtype", "duration_min", "intensity"]),
    ("dance", ["duration_min", "intensity"]),
])
@pytest.mark.parametrize("explicit_nulls", [False, True])
def test_type_only_requests_leave_details_for_future_planning(activity_type, optional_fields, explicit_nulls):
    workout = {"activity_type": activity_type}
    if explicit_nulls:
        workout.update(dict.fromkeys(optional_fields))
    result = request(workout)
    for field in optional_fields:
        assert getattr(result.workout, field) is None
    restored = CalendarWorkoutRequest.model_validate_json(result.model_dump_json())
    assert restored == result
    assert restored.workout.model_dump(exclude_none=True) == {"activity_type": activity_type}


@pytest.mark.parametrize("workout,expected_type", [
    ({"activity_type": "run", "distance_km": 6}, RunWorkoutInput),
    ({"activity_type": "strength", "duration_min": 45}, StrengthWorkoutInput),
    ({"activity_type": "run", "subtype": "intervals", "distance_km": 8.5,
      "intensity": "hard"}, RunWorkoutInput),
    ({"activity_type": "strength", "subtype": "hyrox", "duration_min": 45,
      "intensity": "moderate"}, StrengthWorkoutInput),
    ({"activity_type": "dance", "duration_min": 60}, DanceWorkoutInput),
    ({"activity_type": "other", "description": "Mobility"}, OtherWorkoutInput),
    ({"activity_type": "other", "description": "Cycling", "duration_min": 30,
      "intensity": "easy"}, OtherWorkoutInput),
])
def test_activity_selection_and_round_trip_preserve_supplied_fields(workout, expected_type):
    original = request(workout)
    assert isinstance(original.workout, expected_type)
    assert original.workout.model_dump(exclude_none=True) == workout
    restored = CalendarWorkoutRequest.model_validate_json(original.model_dump_json())
    assert restored == original
    assert type(restored.request_date) is date
    assert restored.model_dump(mode="json")["request_date"] == "2026-09-24"


@pytest.mark.parametrize("workout", [
    {"activity_type": "run", "subtype": "upper_body"},
    {"activity_type": "run", "subtype": "easy", "duration_min": 30},
    {"activity_type": "strength", "subtype": "tempo"},
    {"activity_type": "strength", "subtype": "upper_body", "distance_km": 5},
    {"activity_type": "dance", "duration_min": 60, "subtype": "easy"},
    {"activity_type": "dance", "duration_min": 60, "distance_km": 5},
    {"activity_type": "other", "description": "Cycling", "subtype": "long"},
    {"activity_type": "other", "description": "Cycling", "distance_km": 5},
    {"activity_type": "run", "subtype": "easy", "description": "Extra"},
    {"activity_type": "strength", "subtype": "upper_body", "description": "Extra"},
    {"activity_type": "dance", "duration_min": 60, "description": "Extra"},
])
def test_activity_specific_fields_reject_incompatible_inputs(workout):
    with pytest.raises(ValidationError):
        request(workout)


@pytest.mark.parametrize("workout", [
    {}, {"activity_type": "swim"},
    {"activity_type": "other"}, {"activity_type": "other", "description": None},
    {"activity_type": "other", "description": "   "},
    {"activity_type": "other", "description": "x" * 201},
    {"activity_type": "other", "description": 123},
    {"activity_type": "run", "subtype": "easy", "intensity": "maximum"},
])
def test_missing_required_fields_and_invalid_controlled_values(workout):
    with pytest.raises(ValidationError):
        request(workout)


@pytest.mark.parametrize("intensity", ["very_easy", "easy", "moderate", "hard", "variable"])
def test_controlled_intensities(intensity):
    assert request({"activity_type": "dance", "duration_min": 60,
                    "intensity": intensity}).workout.intensity == intensity


@pytest.mark.parametrize("workout,field", [
    ({"activity_type": "run", "subtype": "long"}, "distance_km"),
    ({"activity_type": "strength", "subtype": "full_body"}, "duration_min"),
    ({"activity_type": "dance"}, "duration_min"),
    ({"activity_type": "other", "description": "Mobility"}, "duration_min"),
])
@pytest.mark.parametrize("value", [0, -1, float("inf"), float("nan"), True, "30"])
def test_amounts_require_positive_finite_numbers(workout, field, value):
    with pytest.raises(ValidationError):
        request({**workout, field: value})


def test_description_trims_whitespace():
    assert request({"activity_type": "other", "description": "  Mobility  "}).workout.description == "Mobility"


@pytest.mark.parametrize("start,day", [
    ("2026-09-21", "2026-09-21"), ("2026-09-21", "2026-09-27"),
    ("2026-09-28", "2026-10-04"), ("2026-12-28", "2027-01-03"),
])
def test_week_boundaries_including_month_and_year(start, day):
    result = request({"activity_type": "dance", "duration_min": 60},
                     week_start=start, request_date=day)
    assert result.request_date == date.fromisoformat(day)


@pytest.mark.parametrize("day", ["2026-09-20", "2026-09-28"])
def test_dates_outside_selected_week_are_rejected(day):
    with pytest.raises(ValidationError, match="selected Monday"):
        request({"activity_type": "dance", "duration_min": 60}, request_date=day)


def test_week_start_must_be_monday():
    with pytest.raises(ValidationError, match="Monday"):
        request({"activity_type": "dance", "duration_min": 60}, week_start="2026-09-22")


@pytest.mark.parametrize("field", ["week_start", "request_date"])
@pytest.mark.parametrize("value", [
    datetime(2026, 9, 21), datetime(2026, 9, 21, tzinfo=timezone.utc),
    "2026-09-21T00:00:00", "2026-09-21T00:00:00+02:00", "2026-09-21T00:00:00Z",
    1790035200, True, "20260921", "2026-W39-1", "2026-02-30", None,
])
def test_dates_reject_times_timestamps_and_non_iso_dates(field, value):
    with pytest.raises(ValidationError, match="calendar date"):
        request({"activity_type": "dance", "duration_min": 60}, **{field: value})


def test_python_dates_and_multiple_requests_on_same_date():
    dates = {"week_start": date(2026, 9, 21), "request_date": date(2026, 9, 24)}
    first = request({"activity_type": "run", "subtype": "easy"}, **dates)
    second = request({"activity_type": "strength", "subtype": "upper_body"}, **dates)
    assert first.request_date == second.request_date
    assert first.workout.activity_type != second.workout.activity_type


def test_unknown_fields_and_accidental_mutation_are_rejected():
    workout = {"activity_type": "run", "subtype": "easy"}
    with pytest.raises(ValidationError, match="Extra inputs"):
        request(workout, start_time="09:00")
    original = request(workout)
    with pytest.raises(ValidationError, match="frozen"):
        original.request_date = date(2026, 9, 28)
    with pytest.raises(ValidationError, match="frozen"):
        original.workout.subtype = "upper_body"
