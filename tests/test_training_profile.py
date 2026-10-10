"""Synthetic contracts, persistence and context; never the application database."""

from datetime import date, datetime, timedelta

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from pydantic import ValidationError
from sqlalchemy import event, inspect, select
from sqlalchemy.orm import Session

from garmin_training.db.base import Base
from garmin_training.db.models import TrainingProfile as ProfileRow
from garmin_training.training_context import build_training_context
from garmin_training.training_profile import (
    Limitation, MileageReport, ProfileRevisionConflict, RecurringCommitment,
    TrainingProfile, get_training_profile, save_training_profile,
)
from test_calendar_request_storage import database, storage, seed_existing_data, snapshot  # noqa: F401


TODAY = date(2026, 10, 1)
MONDAY = date(2026, 9, 28)


def example():
    return TrainingProfile(mileage={"average_km_per_week": 18.5, "period_end": "2026-09-30"},
        gym_access="hyrox_gym", unavailable_equipment=("ski_erg",),
        familiarity={"strength": "some_experience"}, dance_styles=("Example style",),
        dance_demands=("jumping",), preferred_exercises=("Squat",),
        commitments=({"name": "Example class", "weekday": 2, "starts_on": "2026-10-01",
                      "workout": {"activity_type": "dance", "duration_min": 60}},),
        limitations=({"description": "Example movement restriction", "reported_on": "2026-09-28"},))


def test_unknown_zero_and_four_week_period_are_distinct():
    assert TrainingProfile().mileage is None
    assert TrainingProfile().gym_access is None
    assert TrainingProfile().available_weekdays is None
    assert TrainingProfile(available_weekdays=()).available_weekdays == ()
    report = MileageReport(average_km_per_week=0, period_end="2026-09-30")
    assert report.average_km_per_week == 0
    assert report.period_start == date(2026, 9, 10)
    assert (report.period_end - report.period_start).days + 1 == 21
    assert report.source == "self_reported"


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf"), True, "20"])
def test_mileage_rejects_invalid_quantities(value):
    with pytest.raises(ValidationError):
        MileageReport(average_km_per_week=value, period_end=TODAY)


@pytest.mark.parametrize("changes", [
    {"gym_access": "assume_everything"}, {"unavailable_equipment": ["sled", "sled"]},
    {"familiarity": {"strength": "expert_coach"}}, {"preferred_session_minutes": 0},
    {"available_weekdays": [True]}, {"available_weekdays": [7]}, {"available_weekdays": [1, 1]},
    {"dance_demands": ["jumping", "jumping"]}, {"dance_styles": ["   "]},
    {"preferred_exercises": ["Squat", "squat"]},
    {"preferred_exercises": ["Squat"], "avoided_exercises": ["squat"]},
    {"preferred_exercises": ["Squat"], "excluded_movements": ["squat"]},
    {"unknown_field": "not silently ignored"},
])
def test_profile_rejects_ambiguous_or_invalid_values(changes):
    with pytest.raises(ValidationError):
        TrainingProfile(**changes)


def test_dates_are_date_only_and_limitation_does_not_expire():
    with pytest.raises(ValidationError):
        MileageReport(average_km_per_week=5, period_end=datetime(2026, 9, 30))
    with pytest.raises(ValidationError):
        Limitation(description="Restriction", reported_on=TODAY, cleared_on=TODAY - timedelta(days=1))
    restriction = Limitation(description=" Restriction ", reported_on=MONDAY, review_on=MONDAY)
    assert restriction.description == "Restriction"
    assert restriction.cleared_on is None
    with pytest.raises(ValidationError):
        RecurringCommitment(name="Class", weekday=1, workout={"activity_type": "dance"},
                            starts_on=TODAY, ends_on=MONDAY)


def test_duplicate_template_ids_rejected_and_json_round_trip():
    profile = example()
    assert TrainingProfile.model_validate_json(profile.model_dump_json()) == profile
    with pytest.raises(ValidationError):
        TrainingProfile(commitments=(profile.commitments[0], profile.commitments[0]))
    with pytest.raises(ValidationError):
        TrainingProfile(limitations=(profile.limitations[0], profile.limitations[0]))


def test_save_reload_revision_and_no_other_changes(storage):
    before = snapshot(storage)
    with Session(storage) as session:
        assert get_training_profile(session) is None
        saved = save_training_profile(session, example(), expected_revision=0, as_of=TODAY)
        assert saved.revision == 1
        session.commit()
    with Session(storage) as session:
        loaded = get_training_profile(session)
        assert loaded.profile == saved.profile
        assert loaded.revision == 1
        updated = save_training_profile(session, TrainingProfile(), expected_revision=1, as_of=TODAY)
        assert updated.revision == 2
        session.commit()
    after = snapshot(storage)
    assert {k: v for k, v in before.items() if k != "training_profile"} == {
        k: v for k, v in after.items() if k != "training_profile"}
    with Session(storage) as session:
        assert get_training_profile(session).profile.mileage is None


def test_create_and_update_are_rolled_back_by_caller(storage):
    profile = example()
    with Session(storage) as session:
        save_training_profile(session, profile, expected_revision=0, as_of=TODAY)
        session.rollback()
        assert get_training_profile(session) is None
        save_training_profile(session, profile, expected_revision=0, as_of=TODAY)
        session.commit()
        save_training_profile(session, TrainingProfile(), expected_revision=1, as_of=TODAY)
        session.rollback()
        assert get_training_profile(session).profile == profile
        assert get_training_profile(session).revision == 1


def test_stale_edit_and_concurrent_create_are_rejected(storage):
    with Session(storage) as session:
        save_training_profile(session, example(), expected_revision=0, as_of=TODAY)
        session.commit()
    with Session(storage) as editor:
        old = get_training_profile(editor)
        editor.rollback()
        with Session(storage) as other:
            save_training_profile(other, TrainingProfile(gym_access="standard_gym"), expected_revision=1)
            other.commit()
        with pytest.raises(ProfileRevisionConflict):
            save_training_profile(editor, old.profile, expected_revision=old.revision, as_of=TODAY)
        editor.rollback()
        with pytest.raises(ProfileRevisionConflict):
            save_training_profile(editor, old.profile, expected_revision=0, as_of=TODAY)
        editor.rollback()
        assert get_training_profile(editor).profile.gym_access == "standard_gym"


def test_future_reports_rejected_before_write(storage):
    with Session(storage) as session:
        with pytest.raises(ValueError, match="future"):
            save_training_profile(session, {"mileage": {"average_km_per_week": 1, "period_end": "2026-10-02"}},
                                  expected_revision=0, as_of=TODAY)
        with pytest.raises(ValueError, match="future"):
            save_training_profile(session, {"limitations": [{"description": "Test", "reported_on": "2026-10-02"}]},
                                  expected_revision=0, as_of=TODAY)
        assert get_training_profile(session) is None


def test_context_reads_existing_facts_without_writes_or_inferred_mileage(storage):
    seed_existing_data(storage)
    with Session(storage) as session:
        save_training_profile(session, example(), expected_revision=0, as_of=TODAY)
        session.commit()
    before = snapshot(storage)
    with Session(storage) as session:
        def fail(*args):
            pytest.fail("Read-only context must not flush or commit")
        event.listen(session, "before_flush", fail)
        event.listen(session, "before_commit", fail)
        # Pending changes must not be flushed by any nested query.
        session.add(ProfileRow(id=1, revision=10, content={}))
        context = build_training_context(session, MONDAY, as_of=TODAY)
        assert context.profile.profile.mileage.source == "self_reported"
        assert context.history_status == "unavailable"
        assert "Synthetic feedback" in context.feedback
        assert not context.week.requests  # a recurring template is not a request
    assert snapshot(storage) == before


def test_context_missing_profile_and_future_week_feedback_cutoff(storage):
    seed_existing_data(storage)
    with Session(storage) as session:
        context = build_training_context(session, date(2026, 10, 12), as_of=date(2026, 9, 20))
        assert context.profile is None
        assert "Synthetic feedback" not in context.feedback
        assert any("not been saved" in finding for finding in context.missing)


def test_migration_additive_matches_models_and_protects_populated_downgrade(database):
    engine, config = database
    command.upgrade(config, "1b7c2d9e4f60")
    seed_existing_data(engine)
    before = profile_migration_snapshot(engine)
    command.upgrade(config, "head")
    after = profile_migration_snapshot(engine)
    assert {name: after[name] for name in before} == before
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    with Session(engine) as session:
        save_training_profile(session, example(), expected_revision=0, as_of=TODAY)
        session.commit()
    with pytest.raises(ValueError, match="contains data"):
        command.downgrade(config, "1b7c2d9e4f60")
    assert "training_profile" in inspect(engine).get_table_names()


def test_empty_migration_downgrade_preserves_existing_tables(database):
    engine, config = database
    command.upgrade(config, "head")
    seed_existing_data(engine)
    before = profile_migration_snapshot(engine)
    command.downgrade(config, "1b7c2d9e4f60")
    assert "training_profile" not in inspect(engine).get_table_names()
    assert profile_migration_snapshot(engine) == {
        k: v for k, v in before.items()
        if k not in {
            "training_profile",
            "recurring_calendar_occurrences",
            "training_outlook_revisions",
            "assistant_threads",
            "assistant_runs",
            "assistant_proposals",
        }
    }


def profile_migration_snapshot(engine):
    # Compare every field that existed before the profile migration. The later
    # recovery migration's added fields have their own preservation tests.
    later_columns = {
        'recovery_checkins': {'feeling', 'reasons'},
        'session_outcomes': {'actual_distance_km', 'actual_interval_details', 'difficulty'},
        'calendar_workout_requests': {
            'actual_distance_km', 'actual_duration_min', 'actual_difficulty', 'actual_interval_details',
        },
    }
    return {name: [{key: value for key, value in row._mapping.items()
                   if key not in later_columns.get(name, set())} for row in rows]
            for name, rows in snapshot(engine).items()}
