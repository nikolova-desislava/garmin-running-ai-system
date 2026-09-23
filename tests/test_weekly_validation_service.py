"""Read-only adapter checks against synthetic metadata-created and migrated DBs."""

from datetime import date, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from garmin_training.calendar_request_service import create_workout_request
from garmin_training.db.base import Base
from garmin_training.db.models import CalendarWorkoutRequest, SessionOutcome, WeeklyTrainingTargets
from garmin_training.planning_lifecycle import accept_plan_version, create_plan_draft
from garmin_training.training_feedback import record_session_outcome
from garmin_training.weekly_targets import WeeklyTargets, save_weekly_targets
from garmin_training.weekly_validation import WeekDayPolicy
from garmin_training.weekly_validation_service import validate_saved_week
from test_calendar_request_storage import database, seed_existing_data, storage  # noqa: F401
from test_planning_lifecycle import sample_plan


MON = date(2026, 9, 21)


def snapshot(engine):
    with engine.connect() as conn:
        return {table.name: conn.execute(select(table).order_by(*table.primary_key.columns)).all()
                for table in Base.metadata.sorted_tables}


def add_outcome(session, *, kind="run", status="completed", actual_date=MON):
    payload = sample_plan()
    payload["sessions"][0]["type"] = kind
    if kind in {"strength", "hyrox", "mixed"}:
        payload["sessions"][0]["exercises"] = [{"name": "Synthetic exercise", "duration": "10 min"}]
    draft = create_plan_draft(session, payload, rendered_markdown="# Synthetic")
    accept_plan_version(session, draft.id)
    outcome = SessionOutcome(planned_session_id=draft.sessions[0].id, status=status, actual_date=actual_date)
    session.add(outcome)
    session.flush()
    return outcome


def test_empty_week_is_read_only_and_does_not_create_targets(storage):
    before = snapshot(storage)
    with Session(storage) as session:
        result = validate_saved_week(session, MON.isoformat(), as_of=MON)
        assert result.feasible
        assert all(p.target is None and p.accounted_days == 0 for p in result.progress.values())
        assert not session.new and not session.dirty
        session.commit()
    assert snapshot(storage) == before


def test_saved_requests_targets_and_actuals_combine_after_reload_without_mutation(storage):
    with Session(storage) as session:
        save_weekly_targets(session, WeeklyTargets(week_start=MON, run_days=2, strength_days=1))
        create_workout_request(session, {"week_start": MON, "request_date": MON,
                                        "workout": {"activity_type": "run", "distance_km": 6}})
        create_workout_request(session, {"week_start": MON, "request_date": MON + timedelta(days=2),
                                        "workout": {"activity_type": "strength", "subtype": "hyrox"}})
        add_outcome(session)
        session.commit()
    before = snapshot(storage)
    with Session(storage) as session:
        result = validate_saved_week(session, MON, as_of=MON)
        assert result.feasible
        assert result.progress["run"].accounted_days == 1
        assert result.progress["run"].remaining_days == 1
        assert result.progress["strength"].remaining_days == 0
        session.commit()
    assert snapshot(storage) == before


@pytest.mark.parametrize("kind,category", [
    ("run", "run"), ("strength", "strength"), ("hyrox", "strength"),
    ("dance", "dance"), ("rest", "recovery"), ("recovery", "recovery"),
    ("mixed", None), ("prehab", None),
])
def test_completed_activity_classification_is_explicit(storage, kind, category):
    with Session(storage) as session:
        outcome = add_outcome(session, kind=kind)
        result = validate_saved_week(session, MON, as_of=MON)
        assert result.feasible == (category is not None)
        if category:
            assert result.progress[category].performed_dates == (MON,)
            assert sum(p.accounted_days for p in result.progress.values()) == 1
        else:
            assert result.conflicts[0].code == "unclassified_performed_workout"
            assert result.conflicts[0].outcome_ids == (outcome.id,)


def test_changed_workouts_require_transient_classification_never_parse_notes(storage):
    with Session(storage) as session:
        outcome = add_outcome(session, status="modified")
        outcome.notes = "Actually danced; this text must not be interpreted."
        session.commit()
        outcome_id = outcome.id
    before = snapshot(storage)
    with Session(storage) as session:
        result = validate_saved_week(session, MON, as_of=MON)
        assert not result.feasible and result.progress["run"].accounted_days == 0
        classified = validate_saved_week(session, MON, as_of=MON, outcome_categories={outcome_id: "dance"})
        assert classified.feasible and classified.progress["dance"].accounted_days == 1
        assert not validate_saved_week(session, MON, as_of=MON).feasible
        with pytest.raises(ValidationError):
            validate_saved_week(session, MON, as_of=MON, outcome_categories={outcome_id: "unsupported"})
        session.commit()
    assert snapshot(storage) == before


@pytest.mark.parametrize("status", ["skipped", "moved"])
def test_skipped_and_moved_outcomes_are_not_performance(storage, status):
    with Session(storage) as session:
        outcome = add_outcome(session, status=status)
        result = validate_saved_week(session, MON, as_of=MON, outcome_categories={outcome.id: "run"})
        assert result.feasible and result.training_dates == ()
        assert result.progress["run"].accounted_days == 0


@pytest.mark.parametrize("actual_date,as_of,expected", [
    (MON - timedelta(days=1), MON, 0),
    (MON, MON, 1),
    (MON + timedelta(days=1), MON, 0),
    (MON + timedelta(days=6), MON + timedelta(days=6), 1),
    (MON + timedelta(days=7), MON + timedelta(days=8), 0),
    (None, MON, 1),
    (MON, MON - timedelta(days=1), 0),
])
def test_actual_dates_control_membership_with_legacy_fallback(storage, actual_date, as_of, expected):
    with Session(storage) as session:
        add_outcome(session, actual_date=actual_date)
        result = validate_saved_week(session, MON, as_of=as_of)
        assert result.feasible and result.progress["run"].accounted_days == expected


def test_actual_date_can_move_performance_into_another_week(storage):
    with Session(storage) as session:
        actual = MON + timedelta(days=8)
        add_outcome(session, actual_date=actual)
        result = validate_saved_week(session, MON + timedelta(days=7), as_of=actual)
        assert result.progress["run"].performed_dates == (actual,)


def test_outcome_on_older_version_counts_once_after_two_revisions(storage):
    with Session(storage) as session:
        first = create_plan_draft(session, sample_plan(), rendered_markdown="# Original")
        accept_plan_version(session, first.id)
        outcome = record_session_outcome(session, first.sessions[0].id, status="completed")
        for _ in range(2):
            draft = create_plan_draft(session, sample_plan(), rendered_markdown="# Revision")
            accept_plan_version(session, draft.id)
        session.commit()
        assert outcome.planned_session_id == first.sessions[0].id
    before = snapshot(storage)
    with Session(storage) as session:
        result = validate_saved_week(session, MON, as_of=MON)
        assert result.feasible and result.progress["run"].accounted_days == 1
        session.commit()
    assert snapshot(storage) == before


def test_conflicting_validation_preserves_all_legacy_state(storage):
    seed_existing_data(storage)
    before = snapshot(storage)
    with Session(storage) as session:
        result = validate_saved_week(session, MON, as_of=MON,
                                     day_policy=WeekDayPolicy(recovery_dates={MON}))
        assert not result.feasible
        assert {c.code for c in result.conflicts} == {"training_on_recovery_date", "unclassified_performed_workout"}
        session.commit()
    assert snapshot(storage) == before


def test_pending_changes_never_flush_or_commit_during_validation(storage, monkeypatch):
    with Session(storage) as session:
        add_outcome(session)
        save_weekly_targets(session, WeeklyTargets(week_start=MON, run_days=2))
        session.commit()
    before = snapshot(storage)
    writes = []

    def record_sql(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE"}:
            writes.append(statement)

    event.listen(storage, "before_cursor_execute", record_sql)
    try:
        with Session(storage) as session:
            target = session.get(WeeklyTrainingTargets, MON)
            target.run_days = 3
            pending = CalendarWorkoutRequest(week_start=MON, request_date=MON, activity_type="dance")
            session.add(pending)

            def forbidden(*args, **kwargs):
                pytest.fail("Validation cannot flush or commit caller-owned changes")

            monkeypatch.setattr(session, "flush", forbidden)
            monkeypatch.setattr(session, "commit", forbidden)
            result = validate_saved_week(session, MON, as_of=MON)
            assert result.feasible and pending in session.new and target in session.dirty
            session.rollback()
        assert not writes
    finally:
        event.remove(storage, "before_cursor_execute", record_sql)
    assert snapshot(storage) == before


@pytest.mark.parametrize("week,as_of", [
    (MON + timedelta(days=1), MON), (datetime(2026, 9, 21), MON),
    (MON, "2026-09-21T00:00:00Z"),
])
def test_service_validates_monday_and_date_only_values(storage, week, as_of):
    with Session(storage) as session, pytest.raises(ValueError):
        validate_saved_week(session, week, as_of=as_of)
