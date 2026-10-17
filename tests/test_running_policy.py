"""Synthetic checks of approved policy boundaries and their interactions."""

from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from garmin_training.athlete_state import ActualMetrics
from garmin_training.calendar_completion import complete_workout_request
from garmin_training.calendar_request_service import create_workout_request
from garmin_training.running_policy import allocate_distance, roles, week_distance
from garmin_training.running_outlook_service import build_running_trajectory, load_outlook_build_input
from test_running_outlook_service import outlook_engine, seed_profile_and_targets, START, CUTOFF  # noqa: F401


def value_for(engine, *, runs=3, mileage=18.0):
    with Session(engine) as session, session.begin():
        seed_profile_and_targets(session, mileage_km=mileage, run_days=runs)
        return load_outlook_build_input(session, START, cutoff=CUTOFF)


def total(week):
    return sum(x.structure.dose_summary().explicit_distance_km for x in week.sessions)


def test_one_cycle_builds_then_holds_until_baseline_review():
    assert [week_distance(18.0, i) for i in range(8)] == [18, 19, 21, 19, 21, 21, 21, 19]
    assert week_distance(18.0, 2, hold=True) == 18
    assert week_distance(None, 2) is None
    assert week_distance(0.0, 2) == 0
    for baseline in (0.5, 1.0, 3.5, 10.0, 18.0, 80.0):
        for i in (1, 2):
            assert week_distance(baseline, i) <= week_distance(baseline, i - 1) * 1.15 + 1e-9


@pytest.mark.parametrize("count", range(1, 8))
@pytest.mark.parametrize("budget", [3.0, 6.0, 18.0, 40.0, 100.0])
def test_allocation_respects_session_caps_and_long_easy_order(count, budget):
    session_roles = roles(count, quality=budget >= max(6, 2 * count))
    result = allocate_distance(session_roles, [None] * count, budget,
                               session_cap=8.0, quality_total=6.0)
    assert len(result.distances) == count
    assert sum(result.distances) <= budget
    assert all(0 <= x <= 8 and x * 2 == int(x * 2) for x in result.distances)
    longs = [d for role, d in zip(session_roles, result.distances) if role == "long"]
    if longs:
        assert all(d <= max(longs) for role, d in zip(session_roles, result.distances) if role == "easy")
    if sum(result.distances) != budget:
        assert result.notes


def test_fixed_fractional_quantity_survives_budget_and_session_cap():
    result = allocate_distance(["easy", "long"], [12.3, None], 10.0,
                               session_cap=8.0, quality_total=6.0)
    assert result.distances[0] == 12.3
    assert any("fixed run exceeds" in note for note in result.notes)


@pytest.mark.parametrize("runs", range(8))
def test_frequency_edges_build_exact_counts_without_invented_quality(outlook_engine, runs):
    value = value_for(outlook_engine, runs=runs)
    trajectory = build_running_trajectory(value)
    for week in trajectory.weeks:
        assert len(week.sessions) == runs
        assert sum(x.structure.primary_role == "quality" for x in week.sessions) <= 1
        if runs == 0:
            assert all(x.structure.primary_role == "easy" for x in week.sessions)
        long = [x.structure.dose_summary().explicit_distance_km for x in week.sessions
                if x.structure.primary_role == "long"]
        if long:
            assert all(x.structure.dose_summary().explicit_distance_km <= max(long)
                       for x in week.sessions if x.structure.primary_role == "easy")
        volume = next(d for d in week.decisions if d.dimension == "weekly_volume")
        assert volume.target.minimum == pytest.approx(total(week))
    if runs == 1:
        assert total(trajectory.weeks[0]) == 11  # recent 10 km longest + reviewed 10%, not 18 km at once
        assert [week.sessions[0].structure.primary_role for week in trajectory.weeks] == [
            "long", "long", "long", "easy",
        ]
        assert trajectory.weeks[1].long_run_variant == "progressive"
    if runs == 2:
        assert any(x.structure.primary_role == "quality" for x in trajectory.weeks[0].sessions)
    if runs == 4:
        assert total(trajectory.weeks[0]) == 18  # adding frequency is not added mileage


def test_hard_commitment_keeps_quality_and_baseline_for_two_run_week(outlook_engine):
    value_for(outlook_engine, runs=2)
    with Session(outlook_engine) as session, session.begin():
        create_workout_request(session, {
            "week_start": START, "request_date": START + timedelta(days=2),
            "workout": {"activity_type": "other", "description": "Demanding class", "intensity": "hard"},
        })
        value = load_outlook_build_input(session, START, cutoff=CUTOFF)
    week = build_running_trajectory(value).weeks[0]
    assert total(week) == 18
    assert week.progression_stage == "establish"
    quality = next(x for x in week.sessions if x.structure.primary_role == "quality")
    assert quality.structure.dose_summary().explicit_distance_km == 7


def test_missing_frequency_does_not_scale_down_saved_baseline(outlook_engine):
    value = value_for(outlook_engine)
    state = value.state.model_copy(update={"declared_baseline": tuple(
        x for x in value.state.declared_baseline if x.metric != "recent_runs_per_week")})
    assert total(build_running_trajectory(value.model_copy(update={"state": state})).weeks[0]) == 18


def test_unknown_and_zero_baselines_have_different_explanations(outlook_engine):
    value = value_for(outlook_engine, mileage=0.0)
    zero = build_running_trajectory(value)
    unknown_state = value.state.model_copy(update={"declared_baseline": tuple(
        x for x in value.state.declared_baseline if x.metric != "average_run_distance_per_week")})
    unknown = build_running_trajectory(value.model_copy(update={"state": unknown_state}))
    assert any("baseline is zero" in x for x in zero.unknowns)
    assert any("distance is unknown" in x for x in unknown.unknowns)
    for trajectory in (zero, unknown):
        assert all(x.structure.primary_role != "quality" for week in trajectory.weeks for x in week.sessions)
        assert all(x.structure.dose_summary().distance_coverage == "none"
                   for week in trajectory.weeks for x in week.sessions)


def test_short_recent_longest_constrains_every_session_before_share_minima(outlook_engine):
    value = value_for(outlook_engine, mileage=30.0)
    observations = tuple(x.model_copy(update={"value": 4.0}) if x.metric == "longest_recent_run" else x
                         for x in value.state.declared_baseline)
    result = build_running_trajectory(value.model_copy(update={
        "state": value.state.model_copy(update={"declared_baseline": observations})}))
    assert all(x.structure.dose_summary().explicit_distance_km <= 4.0 for x in result.weeks[0].sessions)
    assert any("allocated" in reason for d in result.weeks[0].decisions for reason in d.reasons)


@pytest.mark.parametrize("actual_distance", [None, 10.0])
def test_completed_quality_keeps_its_role_and_actuals_are_optional(outlook_engine, actual_distance):
    value_for(outlook_engine)
    with Session(outlook_engine) as session, session.begin():
        request = create_workout_request(session, {
            "week_start": START, "request_date": START,
            "workout": {"activity_type": "run", "subtype": "intervals", "distance_km": 99.0},
        })
        complete_workout_request(session, request.id, as_of=START)
        value = load_outlook_build_input(session, START, cutoff=START + timedelta(days=1))
    exposures = tuple(x.model_copy(update={"actual": ActualMetrics(distance_km=actual_distance)})
                      for x in value.state.actual_exposures)
    value = value.model_copy(update={"state": value.state.model_copy(update={"actual_exposures": exposures})})
    trajectory = build_running_trajectory(value)
    week = trajectory.weeks[0]
    assert week.completed_run_days == 1
    assert sorted(x.structure.primary_role for x in week.sessions) == ["easy", "long"]
    assert all(x.structure.dose_summary().distance_coverage == "complete" for x in week.sessions)
    assert total(week) <= (18 - actual_distance if actual_distance else 13)
    assert all(x.scheduled_date > START for x in week.sessions)
    next_quality = next(
        x for x in trajectory.weeks[1].sessions if x.structure.primary_role == "quality"
    )
    assert next_quality.structure.family == "faster_aerobic"
    if actual_distance is None:
        assert any("actual weekly total remains unknown" in x for x in trajectory.unknowns)


def test_partial_start_is_a_bridge_then_first_full_week_establishes(outlook_engine):
    value = value_for(outlook_engine)
    value = value.model_copy(update={"actionable_from": START + timedelta(days=2)})
    result = build_running_trajectory(value)
    assert result.progression_anchor_date == START + timedelta(days=7)
    assert [w.progression_stage for w in result.weeks] == ["establish", "establish", "build", "build"]
    assert total(result.weeks[0]) <= 13
    assert total(result.weeks[1]) == 18
    assert all(x.scheduled_date >= START + timedelta(days=2) for x in result.weeks[0].sessions)


def test_long_variation_preserves_weekly_distance_and_keeps_quality(outlook_engine):
    value = value_for(outlook_engine)
    result = build_running_trajectory(value)
    varied = [w for w in result.weeks if w.long_run_variant != "comfortable"]
    assert [w.long_run_variant for w in varied] == ["progressive", "hotspot"]
    assert [total(w) for w in result.weeks] == [18, 19, 21, 19]
    for week in varied:
        long = next(x for x in week.sessions if x.structure.primary_role == "long")
        assert sum(x.distance_metres or 0 for x in long.structure.segments) / 1000 == \
            long.structure.dose_summary().explicit_distance_km
        faster_km = sum((x.distance_metres or 0) / 1000
                        for x in long.structure.segments if x.kind == "work")
        assert 0.20 <= faster_km / long.structure.dose_summary().explicit_distance_km <= 0.25
        assert any(x.structure.primary_role == "quality" for x in week.sessions)
        assert any("distance unchanged" in reason.lower()
                   for d in week.decisions for reason in d.reasons)


def test_high_declared_weekly_load_limits_cycle_to_one_varied_long_run(outlook_engine):
    value = value_for(outlook_engine)
    weeks = tuple(week.model_copy(update={
        "targets": week.targets.model_copy(update={"strength_days": 3}),
    }) for week in value.weeks)

    result = build_running_trajectory(value.model_copy(update={"weeks": weeks}))

    assert [week.long_run_variant for week in result.weeks] == [
        "progressive", "comfortable", "comfortable", "comfortable",
    ]


def test_quality_segments_are_direct_and_totals_reconcile(outlook_engine):
    value = value_for(outlook_engine, mileage=24.0)
    for week in build_running_trajectory(value).weeks:
        for item in week.sessions:
            if item.structure.primary_role != "quality":
                continue
            segments = item.structure.segments
            assert segments[0].kind == "warm_up" and 1000 <= segments[0].distance_metres <= 2000
            assert segments[1].kind == "work"
            assert segments[-1].kind == "cool_down" and segments[-1].distance_metres == 1000
            assert all(x.kind != "easy" for x in segments)
            assert all(x.distance_metres is None or x.distance_metres % 100 == 0 for x in segments)


def test_reviewed_claim_references_resolve_and_preserve_limits():
    from garmin_training.evidence_rag import passages_for_source_refs
    from garmin_training.running_policy import POLICY_REFS
    refs = tuple(x for x in POLICY_REFS if "#" in x)
    passages = passages_for_source_refs(refs)
    assert len(passages) == len(refs)
    assert all(x.source_kind == "policy_review" for x in passages)
    assert any("observational" in x.text for x in passages)


@pytest.mark.parametrize("stale", [False, True])
def test_unavailable_recent_longest_is_disclosed_without_cutting_weekly_baseline(outlook_engine, stale):
    value = value_for(outlook_engine)
    observations = tuple(
        x.model_copy(update={"observed_on": CUTOFF - timedelta(days=35)})
        if x.metric == "longest_recent_run" else x
        for x in value.state.declared_baseline if stale or x.metric != "longest_recent_run"
    )
    result = build_running_trajectory(value.model_copy(update={
        "state": value.state.model_copy(update={"declared_baseline": observations})}))
    assert total(result.weeks[0]) == 18
    assert any("longest run is unknown or older" in x for x in result.unknowns)
    assert all(w.long_run_variant == "comfortable" for w in result.weeks)


def test_planned_hyrox_conditioning_keeps_quality_and_allows_spaced_hotspot(outlook_engine):
    from garmin_training.planning_domain import Goal
    from garmin_training.hybrid_outlook import build_hybrid_outlook
    value = value_for(outlook_engine)
    state = value.state.model_copy(update={"goals": (
        Goal(title="HYROX", focus_key="hyrox.performance", intent="prepare", priority=1),
    )})
    weeks = tuple(w.model_copy(update={"targets": w.targets.model_copy(update={"strength_days": 2})})
                  for w in value.weeks)
    value = value.model_copy(update={"state": state, "weeks": weeks})
    result = build_running_trajectory(value)
    hybrid = build_hybrid_outlook(state, value.horizon, weeks, result)
    assert any(x.family == "hyrox_conditioning" for x in hybrid.weeks[2].sessions)
    assert result.weeks[2].long_run_variant == "hotspot"
    assert total(result.weeks[2]) == 21
    quality = next(x for x in result.weeks[2].sessions if x.structure.primary_role == "quality")
    assert quality.structure.prescribed_running_distance_km() == 6.5
    # Ordinary strength in the opening week does not reduce the running baseline.
    assert total(result.weeks[0]) == 18


def test_fixed_fractional_quality_distance_is_preserved_by_composed_workout(outlook_engine):
    value_for(outlook_engine)
    with Session(outlook_engine) as session, session.begin():
        request = create_workout_request(session, {
            "week_start": START, "request_date": START + timedelta(days=1),
            "workout": {"activity_type": "run", "subtype": "intervals", "distance_km": 6.37},
        })
        value = load_outlook_build_input(session, START, cutoff=CUTOFF)
    result = build_running_trajectory(value)
    fixed = next(x for x in result.weeks[0].sessions if f"calendar_request:{request.id}" in x.source_commitment_ids)
    assert fixed.structure.prescribed_running_distance_km() == pytest.approx(6.37)
    assert all(x.distance_metres % 100 == 0 for x in fixed.structure.segments if x.kind == "work")


@pytest.mark.parametrize(
    "policy_version",
    ["running-allocation-v1", "running-allocation-v2", "running-allocation-v3"],
)
def test_new_policy_claims_resolve_sources_and_do_not_relabel_old_plans(policy_version):
    from uuid import uuid4
    from garmin_training.assistant_contracts import WorkoutView, WorkoutRationale
    from garmin_training.planning_claims import workout_planning_claims
    workout = WorkoutView(
        session_id=uuid4(), version_id=uuid4(), date=START, name="Easy run", session_type="run",
        intensity="easy", lower_body_load="low", purpose="Aerobic endurance", fallback="Review fatigue",
        source_refs=(),
    )
    old = workout_planning_claims(workout)
    new = workout_planning_claims(workout.model_copy(update={"rationale": WorkoutRationale(
        status="recorded", decisions=({"policy_refs": [policy_version]},),
    )}))
    assert not any("running_policy_research_2026_10" in ref for claim in old for ref in claim.evidence_refs)
    linked = [claim for claim in new if any("running_policy_research_2026_10" in ref for ref in claim.evidence_refs)]
    assert len(linked) == 1
    assert linked[0].basis == "evidence_informed_application"
    assert "observational" in " ".join(linked[0].limitations)
    assert any(c.basis == "application_heuristic" and "build percentages" in c.statement for c in new)


@pytest.mark.parametrize('intensity', ['easy', 'moderate', None])
def test_hyrox_label_without_hard_intensity_does_not_remove_two_run_quality(outlook_engine, intensity):
    with Session(outlook_engine) as session, session.begin():
        seed_profile_and_targets(session, mileage_km=18.0, run_days=2, strength_days=1)
        create_workout_request(session, {
            'week_start': START, 'request_date': START + timedelta(days=2),
            'workout': {'activity_type': 'strength', 'subtype': 'hyrox', 'intensity': intensity},
        })
        value = load_outlook_build_input(session, START, cutoff=CUTOFF)
    week = build_running_trajectory(value).weeks[0]
    assert any(x.structure.primary_role == 'quality' for x in week.sessions)


def test_recovery_uses_achievable_composed_peak_when_session_limits_bind(outlook_engine):
    value = value_for(outlook_engine, mileage=30.0)
    observations = tuple(x.model_copy(update={"value": 4.0}) if x.metric == "longest_recent_run" else x
                         for x in value.state.declared_baseline)
    result = build_running_trajectory(value.model_copy(update={
        "state": value.state.model_copy(update={"declared_baseline": observations})}))
    peak = max(total(w) for w in result.weeks[:3])
    recovery_target = round(peak * 0.9 * 2) / 2
    assert recovery_target - 0.5 <= total(result.weeks[3]) <= recovery_target
    assert any("composed peak" in r for d in result.weeks[3].decisions for r in d.reasons)
