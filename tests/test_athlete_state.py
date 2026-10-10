"""Synthetic athlete-state and rolling-outlook foundation checks."""

from datetime import date, datetime, timedelta, timezone
import os

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from garmin_training.athlete_state import AthleteStateSnapshot, build_athlete_state_snapshot
from garmin_training.calendar_completion import complete_workout_request
from garmin_training.calendar_request_service import create_workout_request
from garmin_training.db.base import Base
from garmin_training.db.models import (
    CalendarWorkoutRequest as CalendarRequestRow,
    SessionOutcome,
    TrainingProfile as ProfileRow,
)
from garmin_training.goals import create_goal
from garmin_training.planning_domain import Goal
from garmin_training.planning_lifecycle import accept_plan_version, create_plan_draft
from garmin_training.training_feedback import create_recovery_checkin, record_session_outcome
from garmin_training.training_outlook import (
    OutlookRevisionReference,
    RollingPlanningHorizon,
    TrainingOutlookRevision,
)
from garmin_training.training_profile import save_training_profile


CUTOFF = date(2026, 10, 4)
HORIZON_START = date(2026, 10, 5)
HORIZON_END = date(2026, 11, 1)


@pytest.fixture
def engine():
    url = os.getenv("GARMIN_CALENDAR_TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:")
    parsed = make_url(url)
    if parsed.get_backend_name() == "postgresql":
        assert (parsed.database or "").startswith("calendar_requests_test_")
    value = create_engine(url)
    assert not inspect(value).get_table_names(), "Athlete-state tests require an empty disposable database"
    Base.metadata.create_all(value)
    yield value
    Base.metadata.drop_all(value)
    value.dispose()


def session_payload(start: date, sessions: list[dict]) -> dict:
    default_templates = {"run": "easy_run", "strength": "full_body_hyrox_strength", "dance": "dance"}
    values = []
    for item in sessions:
        day = item["date"]
        values.append({
            "day": day.strftime("%A"), "date": day.isoformat(),
            "session": item.get("name", "Synthetic workout"),
            "template_id": item.get("template_id", default_templates[item["type"]]),
            "type": item["type"], "intensity": item.get("intensity", "moderate"),
            "duration_min": item.get("duration_min"),
            "lower_body_load": item.get("lower_body_load", "medium"),
            "exercises": ([{"name": "Romanian deadlift", "sets": 3, "reps": "6-8"}]
                          if item["type"] == "strength" else []),
            "run_format": item.get("run_format"),
            "purpose": "Synthetic state projection check", "fallback": "Shorten if needed",
            "is_fixed": item.get("is_fixed", False),
            **({"calendar_request_id": str(item["calendar_request_id"])}
               if item.get("calendar_request_id") else {}),
            **({"workout": item["workout"]} if item.get("workout") else {}),
        })
    return {
        "week_start": start.isoformat(), "week_end": (start + timedelta(days=6)).isoformat(),
        "focus": "Synthetic foundation", "main_risk": "Unknown actual dose",
        "sessions": values, "load_check": {}, "risk_flags": {}, "adjustments": {},
        "rationale": "Exercise source and lineage semantics.",
    }


def seed_projection(session: Session):
    save_training_profile(session, {
        "mileage": {"average_km_per_week": 0.0, "period_end": "2026-10-03"},
        "recent_run_frequency": {"runs_per_week": 3, "period_end": "2026-10-03"},
        "longest_run": {"distance_km": 9.0, "performed_on": "2026-09-30"},
        "running_benchmark": {
            "distance": "5k", "elapsed_seconds": 1500, "kind": "estimate", "as_of": "2026-10-01",
        },
        "gym_access": "hyrox_gym",
        "commitments": [{
            "name": "Friday dance", "weekday": 4, "starts_on": "2026-10-01",
            "workout": {"activity_type": "dance", "duration_min": 60.0},
        }],
    }, expected_revision=0, as_of=CUTOFF)
    create_goal(session, Goal(title="Future 10K", focus_key="run_10k", intent="prepare", priority=1,
                              target={"metric": "finish_time", "comparison": "lte",
                                      "value": 3000.0, "unit": "seconds"},
                              deadline=date(2027, 4, 1)))

    linked_past = create_workout_request(session, {
        "week_start": "2026-09-28", "request_date": "2026-09-28",
        "workout": {"activity_type": "run", "subtype": "easy", "distance_km": 6.0},
    })
    direct = create_workout_request(session, {
        "week_start": "2026-09-28", "request_date": "2026-09-30",
        "workout": {"activity_type": "run", "subtype": "long", "distance_km": 8.0},
    })
    past = create_plan_draft(session, session_payload(date(2026, 9, 28), [
        {"date": date(2026, 9, 28), "type": "run", "duration_min": 35.0,
         "calendar_request_id": linked_past.id,
         "workout": {"activity_type": "run", "subtype": "easy", "distance_km": 6.0}},
        {"date": date(2026, 10, 1), "type": "strength", "duration_min": 50.0,
         "template_id": "full_body_hyrox_strength", "workout": {"activity_type": "strength", "duration_min": 50.0}},
        {"date": date(2026, 10, 2), "type": "run", "duration_min": 25.0,
         "template_id": "easy_run", "workout": {"activity_type": "run", "distance_km": 4.0}},
    ]), rendered_markdown="")
    accept_plan_version(session, past.id)
    record_session_outcome(session, past.sessions[0].id, status="completed",
                           actual_duration_min=32, actual_distance_km=5.8,
                           actual_interval_details="Continuous easy run", difficulty="as_expected",
                           perceived_intensity="easy", perceived_exertion=4.0,
                           feeling="weak", weak_reasons=["low_energy"])
    record_session_outcome(session, past.sessions[1].id, status="modified",
                           actual_duration_min=40, perceived_exertion=7.0,
                           replacement_description="Different session")
    record_session_outcome(session, past.sessions[2].id, status="skipped")
    # Synthetic legacy duplicate: the explicit session/request link must make the
    # outcome authoritative rather than emitting another direct completion.
    session.get(CalendarRequestRow, linked_past.id).completed_on = date(2026, 9, 28)
    complete_workout_request(session, direct.id, as_of=CUTOFF)

    # Copy the performed sessions into a later accepted revision. Outcomes stay on
    # their original rows, so the state projection must still emit each only once.
    revised = create_plan_draft(session, session_payload(date(2026, 9, 28), [
        {"date": date(2026, 9, 28), "type": "run", "duration_min": 35.0,
         "calendar_request_id": linked_past.id,
         "workout": {"activity_type": "run", "subtype": "easy", "distance_km": 6.0}},
        {"date": date(2026, 10, 1), "type": "strength", "duration_min": 50.0,
         "template_id": "full_body_hyrox_strength", "workout": {"activity_type": "strength", "duration_min": 50.0}},
        {"date": date(2026, 10, 2), "type": "run", "duration_min": 25.0,
         "template_id": "easy_run", "workout": {"activity_type": "run", "distance_km": 4.0}},
    ]), rendered_markdown="")
    accept_plan_version(session, revised.id)

    future_request = create_workout_request(session, {
        "week_start": "2026-10-05", "request_date": "2026-10-06",
        "workout": {"activity_type": "dance", "duration_min": 75.0, "intensity": "moderate"},
    })
    future = create_plan_draft(session, session_payload(HORIZON_START, [
        {"date": date(2026, 10, 6), "type": "dance", "duration_min": 75.0,
         "name": "Accepted dance", "is_fixed": True, "calendar_request_id": future_request.id,
         "workout": {"activity_type": "dance", "duration_min": 75.0, "intensity": "moderate"}},
    ]), rendered_markdown="")
    accept_plan_version(session, future.id)

    create_recovery_checkin(session, checked_in_at=datetime(2026, 10, 4, 23, tzinfo=timezone.utc),
                            feeling="low", reasons=["poor_sleep"])
    create_recovery_checkin(session, checked_in_at=datetime(2026, 9, 20, 23, tzinfo=timezone.utc),
                            feeling="great")
    create_recovery_checkin(session, checked_in_at=datetime(2026, 10, 5, tzinfo=timezone.utc),
                            feeling="great")
    session.commit()
    return linked_past.id, direct.id, future_request.id, revised.sessions[0].id


def test_empty_projection_round_trip_preserves_unknown_instead_of_zero(engine):
    with Session(engine) as session:
        state = build_athlete_state_snapshot(
            session, cutoff=CUTOFF, commitment_start=HORIZON_START, commitment_end=HORIZON_END)
    assert state.declared_baseline == ()
    assert state.actual_exposures == ()
    assert state.coverage[0].status == "no_records"
    assert {item.code for item in state.missing_data} >= {
        "profile_not_saved", "running_mileage_unknown", "manual_history_no_records",
        "imported_activity_history_unavailable",
    }
    assert AthleteStateSnapshot.model_validate_json(state.model_dump_json()) == state


def test_projection_keeps_declarations_actuals_and_commitments_separate(engine):
    with Session(engine) as session:
        linked_id, direct_id, future_id, _ = seed_projection(session)
        state = build_athlete_state_snapshot(
            session, cutoff=CUTOFF, commitment_start=HORIZON_START, commitment_end=HORIZON_END)

    mileage = next(item for item in state.declared_baseline
                   if item.metric == "average_run_distance_per_week")
    assert mileage.value == 0  # explicit self-report, distinct from missing history
    assert mileage.period.start_date == date(2026, 9, 13)
    assert state.capability_observations[0].kind == "estimated_benchmark"
    assert state.goals[0].target.value == 3000  # a goal, not current capability

    assert len(state.actual_exposures) == 3
    completed = next(item for item in state.actual_exposures
                     if item.performance_id.startswith("session_outcome:") and item.completion_kind == "completed")
    assert completed.performed_activity_type == "run"
    assert completed.actual.duration_min == 32 and completed.actual.distance_km == 5.8
    assert completed.actual.pace_min_per_km == pytest.approx(32 / 5.8)
    assert completed.actual.interval_details == "Continuous easy run"
    assert completed.actual.difficulty == "as_expected" and completed.actual.perceived_exertion == 4
    assert completed.actual.feeling == "weak" and completed.actual.weak_reasons == ("low_energy",)
    assert "distance_km" not in completed.missing_actual_fields
    assert "pace_min_per_km" not in completed.missing_actual_fields
    assert completed.prescribed_context.distance_km == 6
    assert len(completed.lineage_session_ids) == 1  # physical outcome identity is emitted once

    modified = next(item for item in state.actual_exposures if item.completion_kind == "modified")
    assert modified.performed_activity_type is None
    assert modified.actual.duration_min == 40 and modified.actual.distance_km is None
    assert "activity_type" in modified.missing_actual_fields

    direct = next(item for item in state.actual_exposures
                  if item.performance_id == f"calendar_request:{direct_id}")
    assert direct.prescribed_context.distance_km == 8
    assert direct.actual.distance_km is None and direct.actual.duration_min is None
    assert all(item.completion_kind != "skipped" for item in state.actual_exposures)
    assert sum(str(linked_id) in ref.source_id for item in state.actual_exposures
               for ref in item.source_refs) == 1  # explicit link provenance, not a second exposure

    accepted = [item for item in state.future_commitments
                if item.commitment_id == f"calendar_request:{future_id}"]
    assert len(accepted) == 1 and accepted[0].status == "accepted"
    assert accepted[0].prescribed.duration_min == 75
    assert len([item for item in state.future_commitments if item.status == "recurring_template"]) == 4
    assert len(state.recovery_observations) == 1
    assert state.recovery_observations[0].checked_in_at == datetime(2026, 10, 4, 23, tzinfo=timezone.utc)


def test_projection_is_read_only_stable_and_future_week_does_not_advance_cutoff(engine):
    with Session(engine) as session:
        seed_projection(session)
    with Session(engine) as session:
        def fail(*_):
            pytest.fail("Athlete-state projection must not flush or commit")
        event.listen(session, "before_flush", fail)
        event.listen(session, "before_commit", fail)
        session.add(ProfileRow(id=1, revision=99, content={}))
        first = build_athlete_state_snapshot(
            session, cutoff=CUTOFF, commitment_start=HORIZON_START, commitment_end=HORIZON_END)
        second = build_athlete_state_snapshot(
            session, cutoff=CUTOFF, commitment_start=HORIZON_START, commitment_end=HORIZON_END)
    assert first == second and first.cutoff_date == CUTOFF
    assert all(item.performed_on <= CUTOFF for item in first.actual_exposures)
    assert all(item.checked_in_at.date() <= CUTOFF for item in first.recovery_observations)


def test_profile_observations_after_cutoff_are_excluded_not_backdated(engine):
    with Session(engine) as session:
        save_training_profile(session, {
            "mileage": {"average_km_per_week": 20.0, "period_end": "2026-10-05"},
            "running_benchmark": {
                "distance": "5k", "elapsed_seconds": 1450, "kind": "actual", "as_of": "2026-10-05",
            },
        }, expected_revision=0, as_of=date(2026, 10, 5))
        session.commit()
        state = build_athlete_state_snapshot(
            session, cutoff=CUTOFF, commitment_start=HORIZON_START, commitment_end=HORIZON_END)
    assert state.declared_baseline == () and state.capability_observations == ()
    assert "profile_observation_after_cutoff" in {item.code for item in state.missing_data}


def test_conflicting_lineage_outcomes_are_reported_and_counted_once(engine):
    with Session(engine) as session:
        linked_id, _, _, copied_session_id = seed_projection(session)
        session.add(SessionOutcome(
            planned_session_id=copied_session_id, status="completed",
            actual_date=date(2026, 9, 28), actual_duration_min=31,
        ))
        session.commit()
        state = build_athlete_state_snapshot(
            session, cutoff=CUTOFF, commitment_start=HORIZON_START, commitment_end=HORIZON_END)
    linked = [item for item in state.actual_exposures
              if any(str(linked_id) in ref.source_id for ref in item.source_refs)]
    assert len(linked) == 1 and linked[0].actual.duration_min == 31
    assert [item.code for item in state.conflicts] == ["duplicate_performed_lineage"]


def test_rolling_horizon_and_revision_contracts_round_trip(engine):
    horizon = RollingPlanningHorizon.four_weeks(HORIZON_START, factual_cutoff=CUTOFF)
    assert horizon.end_date == HORIZON_END
    assert [week.content_detail for week in horizon.weeks] == ["detailed"] * 4
    assert [week.planning_status for week in horizon.weeks] == [
        "actionable", "provisional", "provisional", "provisional",
    ]
    assert horizon.horizon_semantics == "rolling_outlook_not_physiological_block"
    with Session(engine) as session:
        state = build_athlete_state_snapshot(
            session, cutoff=CUTOFF, commitment_start=HORIZON_START, commitment_end=HORIZON_END)
    revision = TrainingOutlookRevision(
        reference=OutlookRevisionReference(), horizon=horizon, source_state=state)
    assert TrainingOutlookRevision.model_validate_json(revision.model_dump_json()) == revision
    with pytest.raises(ValidationError, match="share a factual cutoff"):
        TrainingOutlookRevision(
            reference=OutlookRevisionReference(),
            horizon=RollingPlanningHorizon.four_weeks(
                HORIZON_START, factual_cutoff=date(2026, 10, 3)),
            source_state=state,
        )
