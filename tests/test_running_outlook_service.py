"""Synthetic end-to-end checks for persisted four-week running outlooks."""

from datetime import date, timedelta
import os
from uuid import UUID
import pytest
from alembic import command
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from garmin_training.calendar_request_service import create_workout_request
from garmin_training.calendar_completion import complete_workout_request
from garmin_training.athlete_state import ActualMetrics, SessionExposure
from garmin_training.db.base import Base
from garmin_training.db.models import TrainingOutlookRevisionRecord
from garmin_training.planner_output import PlanOutput, SUMMARIES
from garmin_training.planning_inputs import check_input_feasibility, load_input_snapshot
from garmin_training.planning_lifecycle import accept_plan_version, create_plan_draft, plan_version_to_json
from garmin_training.running_outlook_service import (
    build_running_trajectory,
    create_training_outlook,
    get_current_training_outlook,
    load_outlook_build_input,
)
from garmin_training.training_profile import save_training_profile
from garmin_training.weekly_targets import WeeklyTargets, save_weekly_targets
from test_calendar_request_storage import database  # noqa: F401


CUTOFF = date(2026, 10, 4)
START = date(2026, 10, 5)


@pytest.fixture
def outlook_engine():
    url = os.getenv("GARMIN_CALENDAR_TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:")
    parsed = make_url(url)
    if parsed.get_backend_name() == "postgresql":
        assert (parsed.database or "").startswith("calendar_requests_test_")
    engine = create_engine(url)
    assert not inspect(engine).get_table_names()
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


def seed_profile_and_targets(
    session: Session, *, mileage=True, mileage_km=24.0, run_days=3, strength_days=0,
    benchmark_seconds=1500,
):
    profile = {
        "recent_run_frequency": {"runs_per_week": 3, "period_end": "2026-10-03"},
        "longest_run": {"distance_km": 10.0, "performed_on": "2026-09-28"},
        "running_benchmark": {
            "distance": "5k", "elapsed_seconds": benchmark_seconds,
            "kind": "actual", "as_of": "2026-10-01",
        },
        "available_weekdays": [0, 1, 2, 3, 4, 5, 6],
        "legacy_preferences_reviewed": True,
    }
    if mileage:
        profile["mileage"] = {
            "average_km_per_week": mileage_km,
            "period_end": "2026-10-03",
        }
    save_training_profile(session, profile, expected_revision=0, as_of=CUTOFF)
    for index in range(4):
        week = START + timedelta(days=index * 7)
        save_weekly_targets(session, WeeklyTargets(
            week_start=week,
            run_days=run_days,
            strength_days=strength_days,
            dance_days=0,
            recovery_days=0,
        ))


def test_five_k_pace_drives_faster_intervals_and_controlled_long_sections(outlook_engine):
    with Session(outlook_engine) as session, session.begin():
        seed_profile_and_targets(session, benchmark_seconds=5 * 327)
        value = load_outlook_build_input(session, START, cutoff=CUTOFF)

    trajectory = build_running_trajectory(value)
    progressive = next(
        item for item in trajectory.weeks[0].sessions
        if item.structure.template_id == "progressive_long"
    )
    long_work = next(segment for segment in progressive.structure.segments if segment.kind == "work")
    intervals = next(
        item for item in trajectory.weeks[1].sessions
        if item.structure.primary_role == "quality"
    )
    interval_work = next(segment for segment in intervals.structure.segments if segment.kind == "work")

    assert (long_work.intensity.pace.fastest_seconds_per_km,
            long_work.intensity.pace.slowest_seconds_per_km) == (350, 370)
    assert (interval_work.intensity.pace.fastest_seconds_per_km,
            interval_work.intensity.pace.slowest_seconds_per_km) == (295, 303)


def test_one_run_weeks_use_recent_long_run_capacity_and_recommend_two_runs(outlook_engine):
    with Session(outlook_engine) as session, session.begin():
        seed_profile_and_targets(session, mileage_km=18.0, run_days=1)
        value = load_outlook_build_input(session, START, cutoff=CUTOFF)

    trajectory = build_running_trajectory(value)
    roles = [week.sessions[0].structure.primary_role for week in trajectory.weeks]
    distances = [week.sessions[0].structure.prescribed_running_distance_km()
                 for week in trajectory.weeks]

    assert roles == ["long", "long", "long", "easy"]
    assert distances[0] > 6.0
    assert all(distance < 18.0 for distance in distances)
    assert any(
        "at least two runs" in reason
        for week in trajectory.weeks for decision in week.decisions for reason in decision.reasons
    )


def test_partial_opening_week_only_generates_easy_bridge_running(outlook_engine):
    with Session(outlook_engine) as session, session.begin():
        seed_profile_and_targets(session, mileage_km=18.0, run_days=2)
        value = load_outlook_build_input(session, START, cutoff=CUTOFF).model_copy(
            update={"actionable_from": START + timedelta(days=5)}
        )

    trajectory = build_running_trajectory(value)
    first = trajectory.weeks[0]

    assert all(item.scheduled_date >= START + timedelta(days=5) for item in first.sessions)
    assert {item.structure.primary_role for item in first.sessions} == {"easy"}
    assert any(
        "easy bridge" in reason
        for decision in first.decisions for reason in decision.reasons
    )


def response_for(contract: PlanOutput):
    return {
        "focus": "Honor the running outlook",
        "main_risk": "Actual completed distance remains unknown",
        "requested": {},
        "target_sessions": {key: [] for key in contract.target_groups},
        "sessions": [],
        **{key: {field: "Synthetic summary" for field in fields}
           for key, fields in SUMMARIES.items()},
        "rationale": "The actionable outlook supplies running; remaining exact targets are zero.",
    }


def test_create_persist_and_link_actionable_outlook_to_weekly_draft(outlook_engine, monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return CUTOFF

    monkeypatch.setattr("garmin_training.planning_inputs.date", FixedDate)
    with Session(outlook_engine) as session:
        seed_profile_and_targets(session)
        request = create_workout_request(session, {
            "week_start": START,
            "request_date": START + timedelta(days=3),
            "workout": {"activity_type": "run", "subtype": "easy", "distance_km": 6.0},
        })
        session.commit()

    with Session(outlook_engine) as session, session.begin():
        outlook = create_training_outlook(session, START, cutoff=CUTOFF)
        revision_id = outlook.reference.revision_id

    trajectory = outlook.running_trajectory
    assert trajectory is not None
    assert [week.planning_status for week in trajectory.weeks] == [
        "actionable", "provisional", "provisional", "provisional",
    ]
    assert all(len({item.scheduled_date for item in week.sessions}) == 3
               for week in trajectory.weeks)
    assert [week.progression_stage for week in trajectory.weeks] == [
        "establish", "build", "build", "recovery",
    ]
    assert [round(sum(item.structure.dose_summary().explicit_distance_km
                      for item in week.sessions), 1)
               for week in trajectory.weeks] == [24.0, 25.5, 28.0, 25.0]
    assert [week.quality_emphasis for week in trajectory.weeks] == [
        "tempo", "intervals", "tempo", "reduced",
        ]
    quality = [
        next((item for item in week.sessions if item.structure.primary_role == "quality"), None)
        for week in trajectory.weeks
    ]
    assert [item.structure.template_id if item else None for item in quality] == [
        "tempo_3x1500m", "intervals_11x400m", "tempo_2x2800m", "intervals_3x800m",
    ]
    assert [week.long_run_variant for week in trajectory.weeks] == [
        "progressive", "comfortable", "hotspot", "comfortable",
    ]
    assert [
        (segment.repetitions, segment.distance_metres)
        for segment in quality[1].structure.segments if segment.kind == "work"
    ] == [(11, 400.0)]
    assert [segment.kind for segment in quality[1].structure.segments] == [
        "warm_up", "work", "cool_down",
    ]
    assert quality[1].structure.segments[0].distance_metres == 1_100
    interval_pace = next(
        segment.intensity.pace for segment in quality[1].structure.segments
        if segment.kind == "work"
    )
    assert interval_pace is not None
    assert interval_pace.fastest_seconds_per_km <= 270
    for week in trajectory.weeks[:3]:
        total = sum(item.structure.dose_summary().explicit_distance_km
                    for item in week.sessions)
        quality_total = sum(
            item.structure.dose_summary().explicit_distance_km
            for item in week.sessions if item.structure.primary_role == "quality"
        )
        long_total = sum(
            item.structure.dose_summary().explicit_distance_km
            for item in week.sessions if item.structure.primary_role == "long"
        )
        assert 0.20 <= quality_total / total <= 0.35  # soft shares yield to template fit
        assert 0.35 <= long_total / total <= 0.46  # fixed easy quantity takes priority
        assert 0.25 <= (total - quality_total - long_total) / total <= 0.40
    for week in trajectory.weeks:
        for intention in week.sessions:
            for segment in intention.structure.segments:
                assert segment.distance_metres is None or segment.distance_metres % 100 == 0
                assert segment.intensity.pace is not None
            if intention.structure.primary_role in {"easy", "long"}:
                distance = intention.structure.dose_summary().explicit_distance_km
                assert distance * 2 == int(distance * 2)
    for intention in (item for item in quality if item is not None):
        assert intention.structure.segments[0].kind == "warm_up"
        assert intention.structure.segments[0].distance_metres >= 1_000
        assert intention.structure.segments[-1].kind == "cool_down"
        assert intention.structure.segments[-1].distance_metres == 1_000
        assert 1_000 <= intention.structure.segments[0].distance_metres <= 2_000
        for segment in intention.structure.segments:
            if segment.recovery_between is not None:
                assert segment.recovery_between.mode == "walk"
                assert segment.recovery_between.distance_metres is None
                assert segment.recovery_between.duration_seconds in {45, 60, 90, 120}
            if segment.kind == "recovery":
                assert segment.mode == "walk"
                assert segment.distance_metres is None
    first_tempo = next(
        segment.intensity.pace for segment in quality[0].structure.segments
        if segment.kind == "work"
    )
    longer_tempo = next(
        segment.intensity.pace for segment in quality[2].structure.segments
        if segment.kind == "work"
    )
    assert first_tempo is not None and longer_tempo is not None
    assert first_tempo.fastest_seconds_per_km > longer_tempo.fastest_seconds_per_km
    assert first_tempo.fastest_seconds_per_km == 310
    assert first_tempo.slowest_seconds_per_km == 320
    assert all(
        segment.intensity.pace_source == "benchmark_session_specific"
        for segment in quality[0].structure.segments if segment.kind == "work"
    )
    linked = [item for item in trajectory.weeks[0].sessions
              if f"calendar_request:{request.id}" in item.source_commitment_ids]
    assert len(linked) == 1 and linked[0].structure.dose_summary().explicit_distance_km == 6

    with Session(outlook_engine) as session:
        snapshot = load_input_snapshot(session, START, START + timedelta(days=6), as_of=CUTOFF)
        assert snapshot["schema_version"] == 4
        assert snapshot["running_outlook"]["revision_id"] == str(revision_id)
        assert len(snapshot["running_outlook"]["actionable_sessions"]) == 3
        assert any(
            "120 sec walk recovery" in item["run_format"]
            for item in snapshot["running_outlook"]["actionable_sessions"]
        )
        tempo_session = next(
            item for item in snapshot["running_outlook"]["actionable_sessions"]
            if item["workout"]["subtype"] == "tempo"
        )
        assert tempo_session["workout"]["distance_km"] is not None
        check_input_feasibility(session, snapshot)
        contract = PlanOutput(snapshot)
        payload = contract.assemble(response_for(contract))
        assert len([item for item in payload["sessions"] if item["type"] == "run"]) == 3

    with Session(outlook_engine) as session, session.begin():
        version = create_plan_draft(
            session,
            payload,
            rendered_markdown="Synthetic outlook-linked proposal",
            planner_metadata={"input_snapshot": snapshot, "manual_removed": []},
        )
        assert version.planner_metadata["input_snapshot"]["running_outlook"]["revision_id"] == str(revision_id)
        assert {
            item["outlook_intention_id"]
            for item in version.planner_metadata["input_snapshot"]["running_outlook"]["actionable_sessions"]
        } == {
            item["outlook_intention_id"]
            for item in snapshot["running_outlook"]["actionable_sessions"]
        }
        links = version.planner_metadata["outlook_session_links"]
        assert len(links) == 3
        assert {item["outlook_intention_id"] for item in plan_version_to_json(version)["sessions"]} == {
            item["outlook_intention_id"] for item in links
        }
        accepted = accept_plan_version(session, version.id)
        assert accepted.status == "accepted"


def test_actionable_hybrid_outlook_is_handed_to_the_weekly_draft(outlook_engine):
    with Session(outlook_engine) as session:
        seed_profile_and_targets(session, strength_days=2)
        session.commit()

    with Session(outlook_engine) as session, session.begin():
        outlook = create_training_outlook(session, START, cutoff=CUTOFF)

    with Session(outlook_engine) as session:
        snapshot = load_input_snapshot(session, START, START + timedelta(days=6), as_of=CUTOFF)
        actionable = snapshot["running_outlook"]["actionable_sessions"]
        assert len(actionable) == 5
        assert sum(item["type"] == "run" for item in actionable) == 3
        assert sum(item["type"] in {"strength", "hyrox"} for item in actionable) == 2
        assert all(
            any(exercise["reps"] is not None or exercise["distance"] is not None
                for exercise in item["exercises"])
            for item in actionable if item["type"] in {"strength", "hyrox"}
        )
        contract = PlanOutput(snapshot)
        payload = contract.assemble(response_for(contract))
        assert len(payload["sessions"]) == 5
        assert {item["type"] for item in payload["sessions"]} == {"run", "strength"}
        check_input_feasibility(session, snapshot)


def test_idempotent_refresh_and_rolling_revision_preserve_overlapping_workouts(outlook_engine):
    with Session(outlook_engine) as session:
        seed_profile_and_targets(session)
        session.commit()
    with Session(outlook_engine) as session, session.begin():
        first = create_training_outlook(session, START, cutoff=CUTOFF)
    with Session(outlook_engine) as session, session.begin():
        same = create_training_outlook(session, START, cutoff=CUTOFF)
        assert same.reference.revision_id == first.reference.revision_id
        save_weekly_targets(session, WeeklyTargets(
            week_start=START + timedelta(days=28),
            run_days=3, strength_days=0, dance_days=0, recovery_days=0,
        ))
    with Session(outlook_engine) as session, session.begin():
        rolled = create_training_outlook(session, START + timedelta(days=7), cutoff=CUTOFF)

    assert rolled.reference.outlook_id == first.reference.outlook_id
    assert rolled.reference.parent_revision_id == first.reference.revision_id
    assert rolled.reference.revision_number == 2
    assert rolled.running_trajectory.progression_anchor_date == START
    assert [week.progression_stage for week in rolled.running_trajectory.weeks] == [
        "build", "build", "recovery", "return",
    ]
    assert any(
        item.structure.template_id.startswith("intervals_")
        and any(segment.distance_metres == 800 for segment in item.structure.segments if segment.kind == "work")
        for item in rolled.running_trajectory.weeks[-1].sessions
    )
    before = {item.scheduled_date: (item.intention_id, item.structure)
              for week in first.running_trajectory.weeks[1:]
              for item in week.sessions}
    after = {item.scheduled_date: (item.intention_id, item.structure)
             for week in rolled.running_trajectory.weeks[:3]
             for item in week.sessions}
    assert before == after
    with Session(outlook_engine) as session:
        rows = session.scalars(select(TrainingOutlookRevisionRecord).order_by(
            TrainingOutlookRevisionRecord.revision_number)).all()
        assert [row.status for row in rows] == ["superseded", "current"]


def test_unknown_distance_uses_time_and_effort_without_fabricating_kilometres(outlook_engine):
    with Session(outlook_engine) as session:
        seed_profile_and_targets(session, mileage=False, run_days=2)
        session.commit()
    with Session(outlook_engine) as session, session.begin():
        outlook = create_training_outlook(session, START, cutoff=CUTOFF)

    trajectory = outlook.running_trajectory
    assert "Average recent running distance is unknown" in trajectory.unknowns[0]
    for week in trajectory.weeks:
        assert len(week.sessions) == 2
        for intention in week.sessions:
            summary = intention.structure.dose_summary()
            assert summary.distance_coverage == "none"
            assert summary.duration_coverage == "complete"
            assert summary.explicit_duration_min > 0
            assert all(segment.intensity.effort.minimum >= 2
                       for segment in intention.structure.segments)


def test_generated_role_shares_respect_bounds_after_half_km_rounding(outlook_engine):
    with Session(outlook_engine) as session:
        seed_profile_and_targets(session, mileage_km=13.0)
        session.commit()
    with Session(outlook_engine) as session, session.begin():
        outlook = create_training_outlook(session, START, cutoff=CUTOFF)

    week = outlook.running_trajectory.weeks[0]
    total = sum(item.structure.dose_summary().explicit_distance_km for item in week.sessions)
    quality = sum(
        item.structure.dose_summary().explicit_distance_km
        for item in week.sessions if item.structure.primary_role == "quality"
    )
    long_run = sum(
        item.structure.dose_summary().explicit_distance_km
        for item in week.sessions if item.structure.primary_role == "long"
    )
    assert 0.25 <= quality / total <= 0.35
    assert 0.35 <= long_run / total <= 0.45
    assert all(
        item.structure.dose_summary().explicit_distance_km * 2
        == int(item.structure.dose_summary().explicit_distance_km * 2)
        for item in week.sessions
    )


def test_recent_weak_run_feedback_suppresses_build_and_quality(outlook_engine):
    with Session(outlook_engine) as session:
        seed_profile_and_targets(session)
        session.commit()
    with Session(outlook_engine) as session:
        value = load_outlook_build_input(session, START, cutoff=CUTOFF)
    weak_run = SessionExposure(
        performance_id="session_outcome:synthetic-weak-run",
        performed_on=CUTOFF - timedelta(days=1),
        date_basis="user_reported",
        completion_kind="completed",
        performed_activity_type="run",
        classification_basis="completed_prescription",
        actual=ActualMetrics(feeling="weak", weak_reasons=("low_energy",)),
        source_refs=(),
    )
    state = value.state.model_copy(update={
        "actual_exposures": (*value.state.actual_exposures, weak_run),
    })
    trajectory = build_running_trajectory(value.model_copy(update={"state": state}))

    assert [week.progression_stage for week in trajectory.weeks] == [
        "recovery", "build", "build", "recovery",
    ]
    assert trajectory.weeks[0].quality_emphasis == "reduced"
    assert all(item.structure.primary_role != "quality" for item in trajectory.weeks[0].sessions)
    assert any(item.structure.primary_role == "quality" for item in trajectory.weeks[1].sessions)


def test_scheduled_recovery_reduces_volume_by_ten_percent_and_keeps_reduced_quality(
    outlook_engine,
):
    with Session(outlook_engine) as session:
        seed_profile_and_targets(session)
        session.commit()
    with Session(outlook_engine) as session, session.begin():
        outlook = create_training_outlook(session, START, cutoff=CUTOFF)

    week = outlook.running_trajectory.weeks[3]
    total = sum(item.structure.dose_summary().explicit_distance_km for item in week.sessions)
    quality = [item for item in week.sessions if item.structure.primary_role == "quality"]
    assert total == 25.0
    assert len(quality) == 1
    assert week.quality_emphasis == "reduced"
    assert quality[0].structure.dose_summary().explicit_distance_km == 5.0


def test_recent_baseline_supports_one_new_cycle_without_indefinite_compounding(outlook_engine):
    with Session(outlook_engine) as session:
        seed_profile_and_targets(session)
        session.commit()
    with Session(outlook_engine) as session:
        value = load_outlook_build_input(session, START, cutoff=CUTOFF)

    trajectory = build_running_trajectory(
        value,
        progression_anchor=START - timedelta(weeks=5),
    )
    weekly_totals = [
        sum(item.structure.dose_summary().explicit_distance_km for item in week.sessions)
        for week in trajectory.weeks
    ]

    assert weekly_totals == [25.5, 28.0, 25.0, 28.0]  # one cycle from the dated baseline
    assert any(
        item.structure.template_id == "interval_ladder_200_400_800_400_200"
        for week in trajectory.weeks for item in week.sessions
    )


def test_outlook_requires_an_explicit_or_saved_run_count(outlook_engine):
    with Session(outlook_engine) as session:
        save_training_profile(session, {
            "mileage": {"average_km_per_week": 10.0, "period_end": "2026-10-03"},
            "legacy_preferences_reviewed": True,
        }, expected_revision=0, as_of=CUTOFF)
        session.commit()
    with Session(outlook_engine) as session, session.begin():
        with pytest.raises(ValueError, match="Set the selected week's Run days target"):
            create_training_outlook(session, START, cutoff=CUTOFF)


def test_completed_run_without_actual_distance_does_not_become_zero_remaining_volume(
    outlook_engine,
):
    with Session(outlook_engine) as session:
        seed_profile_and_targets(session)
        completed = create_workout_request(session, {
            "week_start": START,
            "request_date": START + timedelta(days=1),
            "workout": {"activity_type": "run", "subtype": "easy", "distance_km": 6.0},
        })
        complete_workout_request(session, completed.id, as_of=START + timedelta(days=2))
        session.commit()
    with Session(outlook_engine) as session, session.begin():
        outlook = create_training_outlook(
            session, START, cutoff=START + timedelta(days=2)
        )

    week = outlook.running_trajectory.weeks[0]
    assert week.completed_run_days == 1 and len(week.sessions) == 2
    assert all(item.structure.prescribed_running_distance_km() is not None
               for item in week.sessions)
    assert sum(item.structure.prescribed_running_distance_km() for item in week.sessions) < 24
    assert any("without explicit actual distance" in item
               for item in outlook.running_trajectory.unknowns)


def test_explicit_zero_run_target_remains_zero(outlook_engine):
    with Session(outlook_engine) as session:
        seed_profile_and_targets(session, run_days=0)
        session.commit()
    with Session(outlook_engine) as session, session.begin():
        outlook = create_training_outlook(session, START, cutoff=CUTOFF)

    for week in outlook.running_trajectory.weeks:
        assert week.requested_run_days == 0 and not week.sessions
        volume = next(item for item in week.decisions if item.dimension == "weekly_volume")
        assert volume.target.minimum == volume.target.maximum == 0


def test_outlook_migration_preserves_history_on_downgrade(database):
    engine, config = database
    command.upgrade(config, "head")
    with engine.begin() as connection:
        table = TrainingOutlookRevisionRecord.__table__
        uuid_value = UUID("11111111-1111-1111-1111-111111111111")
        connection.execute(table.insert(), {
            "id": uuid_value,
            "outlook_id": uuid_value,
            "revision_number": 1,
            "status": "current",
            "start_date": START,
            "end_date": START + timedelta(days=27),
            "factual_cutoff": CUTOFF,
            "input_fingerprint": "a" * 64,
            "content": {},
        })
    with pytest.raises(ValueError, match="history exists"):
        command.downgrade(config, "4fa81c6d205b")
    assert "training_outlook_revisions" in inspect(engine).get_table_names()
    with engine.begin() as connection:
        connection.execute(TrainingOutlookRevisionRecord.__table__.delete())
    command.downgrade(config, "4fa81c6d205b")
    assert "training_outlook_revisions" not in inspect(engine).get_table_names()
