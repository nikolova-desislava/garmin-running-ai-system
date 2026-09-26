"""Synthetic policy examples and an independent small-week feasibility oracle."""

from datetime import date, datetime, timedelta
from itertools import product
import random
from uuid import uuid4

import pytest
from pydantic import ValidationError

from garmin_training.calendar_requests import CalendarWorkoutRequest
from garmin_training.weekly_targets import WeeklyTargets
from garmin_training.weekly_validation import (
    PerformedWorkout, WeekDayPolicy, WeekValidationInput, WeekValidationResult, validate_week,
)


MON = date(2026, 9, 21)
DAYS = tuple(MON + timedelta(days=i) for i in range(7))


def request(day=MON, kind="run", **details):
    return CalendarWorkoutRequest(week_start=MON, request_date=day,
                                  workout={"activity_type": kind, **details})


def performed(day=MON, kind="run", **kwargs):
    return PerformedWorkout(outcome_id=kwargs.pop("outcome_id", uuid4()),
                            performed_date=day, category=kind, **kwargs)


def check(*, requests=(), performed=(), policy=None, as_of=MON, **targets):
    return validate_week(WeekValidationInput(
        targets=WeeklyTargets(week_start=MON, **targets), as_of=as_of,
        requests=requests, performed=performed, day_policy=policy or WeekDayPolicy()))


def codes(result):
    return {item.code for item in result.conflicts}


def test_date_union_deduplicates_requests_and_performances_without_claiming_completion():
    actual = performed()
    result = check(requests=[request(distance_km=20), request(distance_km=5), request(DAYS[2])],
                   performed=[actual, actual, performed()], run_days=3)
    assert result.feasible
    run = result.progress["run"]
    assert run.requested_dates == run.accounted_dates == (MON, DAYS[2])
    assert run.performed_dates == (MON,)
    assert (run.accounted_days, run.remaining_days) == (2, 1)
    assert (run.feasible_min, run.feasible_max) == (3, 3)


def test_existing_same_date_categories_allowed_and_hyrox_is_strength_only():
    result = check(requests=[request(kind="strength", subtype="hyrox"), request(kind="dance")],
                   run_days=0, strength_days=1, dance_days=1, recovery_days=6)
    assert result.feasible
    assert result.progress["run"].accounted_days == 0
    assert result.training_dates == (MON,)


def test_auto_is_a_conditional_range_and_zero_is_an_exact_prohibition():
    result = check(run_days=0, strength_days=2, recovery_days=2)
    assert result.feasible
    assert result.progress["run"].feasible_max == 0
    dance = result.progress["dance"]
    assert dance.target is dance.remaining_days is None
    assert (dance.feasible_min, dance.feasible_max) == (0, 5)
    assert "target_exceeded" in codes(check(run_days=0, requests=[request()]))


@pytest.mark.parametrize("source", ["requested", "performed"])
def test_fixed_days_exceeding_target_return_specific_conflict(source):
    values = {"requests": [request(), request(DAYS[1])]} if source == "requested" else {
        "performed": [performed(), performed(DAYS[1])], "as_of": DAYS[1]}
    result = check(run_days=1, **values)
    conflict = next(item for item in result.conflicts if item.code == "target_exceeded")
    assert conflict.category == "run" and conflict.dates == DAYS[:2]
    assert not result.feasible
    assert result.progress["run"].remaining_days == 0
    assert all(item.feasible_min is item.feasible_max is None for item in result.progress.values())


@pytest.mark.parametrize("source", ["requested", "performed"])
def test_training_conflicts_with_explicit_recovery(source):
    values = {"requests": [request()]} if source == "requested" else {"performed": [performed()]}
    result = check(policy=WeekDayPolicy(recovery_dates={MON}), **values)
    assert "training_on_recovery_date" in codes(result)


def test_recovery_activity_after_training_does_not_make_a_recovery_day():
    result = check(performed=[performed(kind="recovery"), performed()], recovery_days=0)
    assert result.feasible
    assert result.progress["recovery"].performed_dates == ()
    assert result.progress["run"].performed_dates == (MON,)


def test_performed_recovery_day_cannot_gain_training_even_with_multiple_sessions():
    result = check(performed=[performed(kind="recovery")], run_days=7,
                   policy=WeekDayPolicy(allow_multiple_sessions=True))
    assert codes(result) == {"insufficient_date_capacity"}


def test_unavailable_dates_are_not_automatically_recovery_or_future_capacity():
    policy = WeekDayPolicy(unavailable_dates={MON})
    result = check(policy=policy)
    assert result.feasible and result.progress["recovery"].accounted_days == 0
    assert result.progress["recovery"].feasible_max == 6
    assert "request_on_unavailable_date" in codes(check(policy=policy, requests=[request()]))
    # Actual performance remains factual even if the date is now unavailable.
    result = check(policy=policy, performed=[performed()])
    assert result.feasible and result.progress["run"].accounted_days == 1
    result = check(policy=WeekDayPolicy(unavailable_dates={MON}, recovery_dates={MON}))
    assert result.feasible and result.progress["recovery"].accounted_days == 1


def test_other_occupies_a_training_date_without_counting_as_run_strength_or_dance():
    result = check(requests=[request(kind="other", description="Swimming")], recovery_days=7)
    assert codes(result) == {"insufficient_date_capacity"}
    assert result.training_dates == (MON,)
    assert all(result.progress[kind].accounted_days == 0 for kind in ("run", "strength", "dance"))


def test_unknown_performance_blocks_confirmation_until_explicitly_classified():
    actual = performed(kind="unknown")
    result = check(performed=[actual, actual])
    assert codes(result) == {"unclassified_performed_workout"}
    assert result.conflicts[0].outcome_ids == (actual.outcome_id,)
    assert result.training_dates == (MON,)


def test_past_requests_need_same_category_date_evidence_today_remains_eligible():
    result = check(requests=[request(), request(DAYS[1])], as_of=DAYS[1])
    assert codes(result) == {"unperformed_past_request"}
    assert result.conflicts[0].dates == (MON,)
    assert check(requests=[request()], performed=[performed()], as_of=DAYS[1]).feasible
    assert "unperformed_past_request" in codes(check(
        requests=[request()], performed=[performed(kind="strength")], as_of=DAYS[1]))


def test_no_backfilling_past_days_and_no_implicit_recovery():
    result = check(as_of=DAYS[5])
    assert all(item.feasible_max == 2 for item in result.progress.values())
    result = check(as_of=DAYS[-1] + timedelta(days=1))
    assert result.feasible
    assert all(item.feasible_max == 0 for item in result.progress.values())
    assert not check(as_of=DAYS[-1] + timedelta(days=1), run_days=1).feasible
    assert check(as_of=MON - timedelta(days=1), run_days=7).feasible


def test_multiple_sessions_default_to_two_with_explicit_restrictions():
    targets = dict(run_days=4, strength_days=3, dance_days=2, recovery_days=2)
    assert check(**targets).feasible
    assert not check(**targets, policy=WeekDayPolicy(allow_multiple_sessions=False)).feasible
    assert check(**targets, policy=WeekDayPolicy(allow_multiple_sessions=True)).feasible
    # Only Sunday remains; permission on Saturday cannot unlock it.
    args = dict(as_of=DAYS[-1], run_days=1, strength_days=1, requests=[request(DAYS[-1])])
    assert check(**args).feasible
    assert not check(**args, policy=WeekDayPolicy(allow_multiple_sessions=False)).feasible
    assert not check(**args, policy=WeekDayPolicy(allow_multiple_sessions=False, multiple_session_dates={DAYS[-2]})).feasible
    assert check(**args, policy=WeekDayPolicy(allow_multiple_sessions=False, multiple_session_dates={DAYS[-1]})).feasible


@pytest.mark.parametrize("field", ["recovery_dates", "unavailable_dates", "multiple_session_dates"])
def test_day_policy_dates_must_belong_to_week(field):
    with pytest.raises(ValidationError, match="belong to the target week"):
        check(policy=WeekDayPolicy(**{field: {MON - timedelta(days=1)}}))


@pytest.mark.parametrize("value", [datetime(2026, 9, 21), "2026-09-21T00:00:00Z", 1790000000])
def test_contract_rejects_timestamps_in_all_date_inputs(value):
    with pytest.raises(ValidationError, match="calendar date"):
        check(as_of=value)
    with pytest.raises(ValidationError, match="calendar date"):
        WeekDayPolicy(unavailable_dates=[value])
    with pytest.raises(ValidationError, match="calendar date"):
        performed(value)
    with pytest.raises(ValidationError, match="calendar date"):
        WeekValidationInput(targets={"week_start": value}, as_of=MON)


def test_invalid_input_and_unvalidated_copies_are_rejected():
    with pytest.raises(ValidationError, match="after as_of"):
        check(performed=[performed(DAYS[1])])
    with pytest.raises(ValidationError, match="target week"):
        check(performed=[performed(MON - timedelta(days=1))])
    with pytest.raises(ValidationError, match="same outcome"):
        first = performed()
        check(performed=[first, performed(kind="strength", outcome_id=first.outcome_id)])
    other_week = CalendarWorkoutRequest(week_start="2026-09-28", request_date="2026-09-28",
                                        workout={"activity_type": "run"})
    with pytest.raises(ValidationError, match="target week"):
        check(requests=[other_week])
    original = WeekValidationInput(targets=WeeklyTargets(week_start=MON), as_of=MON)
    with pytest.raises(ValidationError):
        validate_week(original.model_copy(update={"targets": original.targets.model_copy(update={"run_days": -1})}))
    with pytest.raises(ValidationError):
        WeekDayPolicy(allow_multiple_sessions="false")


@pytest.mark.parametrize("start", [date(2026, 12, 28), date(2026, 10, 26), date(2026, 3, 23)])
def test_year_and_dst_weeks_round_trip_as_dates(start):
    inputs = WeekValidationInput(targets=WeeklyTargets(week_start=start), as_of=start,
                                day_policy=WeekDayPolicy(recovery_dates={start + timedelta(days=6)}))
    assert WeekValidationInput.model_validate_json(inputs.model_dump_json()) == inputs
    result = validate_week(inputs)
    assert WeekValidationResult.model_validate_json(result.model_dump_json()) == result
    assert result.progress["recovery"].accounted_days == 1


def test_counting_does_not_mutate_inputs_and_is_order_independent():
    inputs = WeekValidationInput(targets=WeeklyTargets(week_start=MON, run_days=0), as_of=MON,
                                requests=[request(DAYS[1]), request()])
    before = inputs.model_dump_json()
    result = validate_week(inputs)
    assert inputs.model_dump_json() == before
    assert result == validate_week(inputs.model_copy(update={"requests": tuple(reversed(inputs.requests))}))


def test_feasible_ranges_match_independent_three_day_enumeration():
    """Enumerate full assignments, unlike the production count-state algorithm."""
    rng = random.Random(20260923)
    kinds = ("run", "strength", "dance", "recovery")
    for _ in range(80):
        target = tuple(rng.choice([None, 0, 1, 2, 3]) for _ in kinds)
        multiple = rng.choice([True, False])
        blocked = {day for day in DAYS[4:] if rng.random() < 0.25}
        fixed_day = rng.choice(DAYS[4:])
        fixed = rng.choice([None, "run", "strength", "dance", "other"])
        if fixed:
            blocked.discard(fixed_day)
        possible_days = []
        for day in DAYS[4:]:
            baseline = {fixed} if day == fixed_day and fixed else set()
            options = []
            for bits in product([0, 1], repeat=4):
                activities = {kind for kind, present in zip(kinds, bits) if present}
                if not (baseline - {"other"}) <= activities:
                    continue
                if "recovery" in activities and (len(activities) > 1 or baseline):
                    continue
                additions = activities - baseline
                if day in blocked and additions:
                    continue
                if len(activities - {"recovery"}) + int("other" in baseline) > (2 if multiple else 1):
                    continue
                options.append(bits)
            possible_days.append(options)
        totals = {tuple(sum(bits[index] for bits in schedule) for index in range(4))
                  for schedule in product(*possible_days)}
        feasible = {counts for counts in totals if all(t is None or t == c for t, c in zip(target, counts))}
        requests = [] if fixed is None else [request(fixed_day, fixed, **({"description": "Swimming"} if fixed == "other" else {}))]
        result = check(as_of=DAYS[4], requests=requests,
                       policy=WeekDayPolicy(allow_multiple_sessions=multiple, unavailable_dates=blocked),
                       **{f"{kind}_days": count for kind, count in zip(kinds, target)})
        assert result.feasible == bool(feasible), (target, multiple, blocked, fixed)
        for index, kind in enumerate(kinds):
            assert result.progress[kind].feasible_min == (min(c[index] for c in feasible) if feasible else None)
            assert result.progress[kind].feasible_max == (max(c[index] for c in feasible) if feasible else None)
