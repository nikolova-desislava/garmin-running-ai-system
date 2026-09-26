"""Synthetic planner/manual-edit integration; no live records or LLM calls."""

from copy import deepcopy
from datetime import date
from types import SimpleNamespace
import os

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.engine import make_url

from garmin_training.calendar_request_service import create_workout_request, get_workout_request, update_workout_request
from garmin_training.db.base import Base
from garmin_training.db.models import PlanVersion, RevisionRequest
from garmin_training.manual_planning import change_accepted_workout
from garmin_training.planning import generate_training_plan, revise_training_plan
from garmin_training.planning_inputs import check_input_feasibility, load_input_snapshot, validate_proposal
from garmin_training.planning_lifecycle import (
    accept_plan_version, accepted_version, create_plan_draft, get_active_plan, plan_version_to_json,
)
from garmin_training.training_feedback import get_session_outcome, record_session_outcome, create_recovery_checkin
from garmin_training.weekly_targets import WeeklyTargets, save_weekly_targets
from test_planning_database_integration import FakeResponses, response_text
from test_planning_lifecycle import sample_plan


MONDAY = date(2026, 9, 21)
SUNDAY = date(2026, 9, 27)


@pytest.fixture
def engine(tmp_path, monkeypatch, feedback_clock):
    url = os.getenv("GARMIN_CALENDAR_TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'planning.db'}"
    parsed = make_url(url)
    if parsed.get_backend_name() != "sqlite":
        assert parsed.get_backend_name() == "postgresql" and parsed.database.startswith("calendar_requests_test_")
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    monkeypatch.setattr("garmin_training.db.create_db_engine", lambda: engine)
    monkeypatch.setattr("garmin_training.planning.load_planning_context", lambda: "Synthetic notes")
    monkeypatch.setattr("garmin_training.planning.format_workout_menu", lambda: "Synthetic menu")
    monkeypatch.setattr("garmin_training.planning.format_exercise_selection_guide", lambda: "Synthetic exercises")
    monkeypatch.setattr("garmin_training.planning.plan_output_path",
                        lambda start, end, suffix="": tmp_path / f"plan{suffix}.md")
    def forbidden():
        pytest.fail("This action must not call the LLM")
    monkeypatch.setattr("garmin_training.planning.openai_client", forbidden)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


def requested_plan(session, *, workout=None):
    workout = workout or {"activity_type": "run", "subtype": "easy", "distance_km": 6, "intensity": "easy"}
    request = create_workout_request(session, {"week_start": MONDAY, "request_date": MONDAY, "workout": workout})
    payload = sample_plan()
    payload["sessions"][0].update(calendar_request_id=str(request.id), workout=request.workout.model_dump())
    if workout["activity_type"] == "dance":
        payload["sessions"][0].update(type="dance", template_id="dance", duration_min=workout.get("duration_min"))
    return request, payload


def accept_next_week(session):
    payload = sample_plan()
    payload.update(week_start="2026-09-28", week_end="2026-10-04")
    payload["sessions"][0].update(date="2026-09-28")
    version = create_plan_draft(session, payload, rendered_markdown="Next week")
    accept_plan_version(session, version.id)
    return version


@pytest.mark.parametrize("protection", ["ordinary", "fixed", "completed"])
def test_return_to_superseded_week_generate_accept_reload(engine, monkeypatch, protection):
    with Session(engine) as session:
        _, payload = requested_plan(session)
        payload["sessions"][0]["is_fixed"] = protection == "fixed"
        first = create_plan_draft(session, payload, rendered_markdown="Original")
        accept_plan_version(session, first.id)
        if protection == "completed":
            record_session_outcome(session, first.sessions[0].id, status="completed")
        source_id, first_id = first.sessions[0].id, first.id
        first.planner_metadata = {"manual_removed": [{"date": "2026-09-23", "category": "strength"}]}
        next_week = accept_next_week(session)
        next_plan_id = next_week.training_plan_id
        session.commit()

    fake = FakeResponses([response_text(payload)])
    monkeypatch.setattr("garmin_training.planning.openai_client", lambda: SimpleNamespace(responses=fake))
    result = generate_training_plan(week_start=MONDAY)
    with Session(engine) as session:
        draft = session.get(PlanVersion, result.version_id)
        snapshot = draft.planner_metadata["input_snapshot"]
        assert snapshot["base_version_id"] == str(first_id)
        assert snapshot["accepted_sessions"][0]["prescription"]["source_session_id"] == str(source_id)
        assert snapshot["manual_removed"] == [{"date": "2026-09-23", "category": "strength"}]
        assert draft.sessions[0].supersedes_session_id == source_id
        accept_plan_version(session, draft.id)
        session.commit()
    with Session(engine) as session:
        version = session.get(PlanVersion, result.version_id)
        assert version.status == "accepted"
        assert version.sessions[0].supersedes_session_id == source_id
        assert session.get(PlanVersion, first_id).status == "superseded"
        assert get_active_plan(session).id == version.training_plan_id != next_plan_id
        if protection == "completed":
            assert get_session_outcome(session, version.sessions[0]).status == "completed"
        if protection == "fixed":
            assert version.sessions[0].is_fixed


def test_legacy_draft_missing_same_week_history_requires_regeneration(engine):
    with Session(engine) as session:
        first = create_plan_draft(session, sample_plan(), rendered_markdown="Original")
        accept_plan_version(session, first.id)
        next_week = accept_next_week(session)
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY)
        # Reproduce an already-saved draft from the old active-plan-only loader.
        snapshot.update(base_version_id=None, accepted_sessions=[], manual_removed=[])
        draft = create_plan_draft(session, sample_plan(), rendered_markdown="Legacy draft")
        draft.planner_metadata = {"input_snapshot": snapshot}
        draft_id, active_id = draft.id, next_week.training_plan_id
        session.commit()
    with Session(engine) as session:
        with pytest.raises(ValueError, match="accepted-session history.*Generate a fresh proposal"):
            accept_plan_version(session, draft_id)
        session.rollback()
    with Session(engine) as session:
        assert session.get(PlanVersion, draft_id).status == "draft"
        assert get_active_plan(session).id == active_id


def test_generation_uses_snapshot_exact_targets_and_fractional_details(engine, monkeypatch):
    with Session(engine) as session:
        request, payload = requested_plan(session, workout={"activity_type": "dance", "duration_min": 45.5})
        save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=0, dance_days=1))
        session.commit()
    fake = FakeResponses([response_text(payload)])
    monkeypatch.setattr("garmin_training.planning.openai_client", lambda: SimpleNamespace(responses=fake))
    result = generate_training_plan(week_start=MONDAY)
    assert str(request.id) in fake.calls[0]["input"] and '"dance_days": 1' in fake.calls[0]["input"]
    with Session(engine) as session:
        version = session.get(PlanVersion, result.version_id)
        assert version.status == "draft" and version.sessions[0].planned_duration_min == 45.5
        snapshot = deepcopy(version.planner_metadata["input_snapshot"])
        assert snapshot["weeks"][0]["requests"][0]["workout"]["duration_min"] == 45.5
        accept_plan_version(session, version.id)
        session.commit()
        assert version.planner_metadata["input_snapshot"] == snapshot


@pytest.mark.parametrize("change,match", [
    ("date", "fixed workout date"), ("distance", "fixed workout detail"),
    ("intensity", "fixed workout detail"), ("subtype", "fixed workout detail"),
    ("missing", "omitted"), ("duplicate", "exactly once"),
    ("target", "weekly target"), ("extra_session", "multiple workouts"),
])
def test_invalid_model_proposals_never_become_drafts(engine, change, match):
    with Session(engine) as session:
        _, payload = requested_plan(session)
        save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=1))
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY)
        item = payload["sessions"][0]
        if change == "date":
            item.update(date="2026-09-22", day="Tuesday")
        elif change in {"distance", "intensity", "subtype"}:
            field, value = {"distance": ("distance_km", 7), "intensity": ("intensity", "hard"), "subtype": ("subtype", None)}[change]
            item["workout"][field] = value
            if change == "intensity":
                item["intensity"] = value
        elif change == "missing":
            payload["sessions"] = []
        elif change == "duplicate":
            payload["sessions"].append(deepcopy(item))
        elif change in {"target", "extra_session"}:
            extra = sample_plan()["sessions"][0]
            if change == "target":
                extra.update(date="2026-09-22", day="Tuesday")
            payload["sessions"].append(extra)
        with pytest.raises(ValueError, match=match):
            create_plan_draft(session, payload, rendered_markdown="", planner_metadata={"input_snapshot": snapshot})
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 0


@pytest.mark.parametrize("change", ["request", "target", "accepted", "outcome", "checkin"])
def test_changed_inputs_make_proposal_stale_without_losing_snapshot(engine, change):
    with Session(engine) as session:
        request, payload = requested_plan(session)
        accepted = create_plan_draft(session, payload, rendered_markdown="original")
        accept_plan_version(session, accepted.id)
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY)
        draft = create_plan_draft(session, payload, rendered_markdown="proposal", planner_metadata={"input_snapshot": snapshot})
        if change == "request":
            update_workout_request(session, request.id, {"activity_type": "run", "distance_km": 7})
        elif change == "target":
            save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=0))
        elif change == "accepted":
            change_accepted_workout(session, accepted.sessions[0].id, changes={"session": "Manual name"})
        elif change == "outcome":
            record_session_outcome(session, accepted.sessions[0].id, status="completed")
        else:
            create_recovery_checkin(session, energy=2, leg_freshness=3, sleep_quality=3, motivation=3)
        with pytest.raises(ValueError, match="fresh proposal|Only a draft"):
            accept_plan_version(session, draft.id)
        assert draft.planner_metadata["input_snapshot"] == snapshot


def test_conflicting_targets_block_before_llm(engine):
    with Session(engine) as session:
        requested_plan(session)
        save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=0))
        session.commit()
    with pytest.raises(ValueError, match="exceed"):
        generate_training_plan(week_start=MONDAY)


def test_manual_edit_move_delete_keep_history_and_linked_inputs(engine):
    with Session(engine) as session:
        request, payload = requested_plan(session)
        first = create_plan_draft(session, payload, rendered_markdown="original")
        accept_plan_version(session, first.id)
        edited = change_accepted_workout(session, first.sessions[0].id, changes={
            "session": "Short easy run", "duration_min": 20.5, "date": date(2026, 9, 22),
            "workout": {"activity_type": "run", "subtype": "easy", "distance_km": 4}})
        assert first.status == "superseded" and first.sessions[0].planned_duration_min == 30
        assert edited.sessions[0].supersedes_session_id == first.sessions[0].id
        assert edited.sessions[0].is_fixed and edited.sessions[0].workout["distance_km"] == 4
        assert get_workout_request(session, request.id).request_date == date(2026, 9, 22)
        assert get_workout_request(session, request.id).workout.distance_km == 4
        assert "2026-09-22" in edited.rendered_markdown and "20.5" in edited.rendered_markdown
        empty = change_accepted_workout(session, edited.sessions[0].id, delete=True)
        assert empty.status == "accepted" and empty.sessions == []
        assert get_workout_request(session, request.id) is None
        assert len(first.sessions) == len(edited.sessions) == 1
        session.commit()
    with Session(engine) as session:
        assert not accepted_version(get_active_plan(session)).sessions
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 3


@pytest.mark.parametrize("status", ["completed", "modified"])
@pytest.mark.parametrize("delete", [False, True])
def test_performed_workouts_cannot_be_edited_or_deleted(engine, status, delete):
    with Session(engine) as session:
        first = create_plan_draft(session, sample_plan(), rendered_markdown="original")
        accept_plan_version(session, first.id)
        record_session_outcome(session, first.sessions[0].id, status=status)
        with pytest.raises(ValueError, match="protected"):
            change_accepted_workout(session, first.sessions[0].id, delete=delete,
                                    changes=None if delete else {"duration_min": 20})
        assert first.status == "accepted" and len(first.sessions) == 1


def test_stale_manual_editor_and_caller_rollback(engine):
    with Session(engine) as session:
        first = create_plan_draft(session, sample_plan(), rendered_markdown="original")
        accept_plan_version(session, first.id)
        identity = first.sessions[0].id
        session.commit()
        change_accepted_workout(session, identity, changes={"duration_min": 20})
        session.rollback()
        assert accepted_version(get_active_plan(session)).sessions[0].planned_duration_min == 30
        change_accepted_workout(session, identity, changes={"duration_min": 25})
        with pytest.raises(ValueError, match="plan changed"):
            change_accepted_workout(session, identity, delete=True)


def test_completed_lineage_survives_editing_another_workout(engine):
    payload = sample_plan()
    payload["sessions"].append({**deepcopy(payload["sessions"][0]), "date": "2026-09-22", "day": "Tuesday"})
    with Session(engine) as session:
        first = create_plan_draft(session, payload, rendered_markdown="original")
        accept_plan_version(session, first.id)
        outcome = record_session_outcome(session, first.sessions[0].id, status="completed", actual_duration_min=30)
        edited = change_accepted_workout(session, first.sessions[1].id, delete=True)
        assert get_session_outcome(session, edited.sessions[0]).id == outcome.id
        assert edited.sessions[0].planned_duration_min == 30


def test_revision_assembles_updated_fixed_requests_without_model_copying(engine, monkeypatch):
    with Session(engine) as session:
        request, payload = requested_plan(session)
        first = create_plan_draft(session, payload, rendered_markdown="original")
        accept_plan_version(session, first.id)
        update_workout_request(session, request.id, {"activity_type": "run", "distance_km": 7})
        session.commit()
    fixed = deepcopy(payload)
    fixed["sessions"][0]["workout"]["distance_km"] = 7
    fake = FakeResponses([response_text(payload)])
    monkeypatch.setattr("garmin_training.planning.openai_client", lambda: SimpleNamespace(responses=fake))
    result = revise_training_plan("Use my updated inputs")
    with Session(engine) as session:
        revisions = session.scalars(select(RevisionRequest).order_by(RevisionRequest.created_at)).all()
        assert [r.status for r in revisions] == ["pending"]
        assert accepted_version(get_active_plan(session)).sessions[0].workout["distance_km"] == 6
        accept_plan_version(session, result.version_id)
        assert accepted_version(get_active_plan(session)).sessions[0].workout["distance_km"] == 7


def test_count_actual_dates_recovery_exclusion_and_same_day_requests(engine):
    with Session(engine) as session:
        _, payload = requested_plan(session)
        # Two requests on one date are two sessions, but one running day.
        request, duplicate = requested_plan(session)
        payload["sessions"].extend(duplicate["sessions"])
        save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=1, recovery_days=0))
        rest = {**sample_plan()["sessions"][0], "type": "rest", "template_id": "rest", "session": "Rest"}
        payload["sessions"].append(rest)
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY)
        with pytest.raises(ValueError, match="Rest/Recovery"):
            validate_proposal(payload, snapshot)
        payload["sessions"].remove(rest)
        validate_proposal(payload, snapshot)
        first = create_plan_draft(session, payload, rendered_markdown="")
        accept_plan_version(session, first.id)
        record_session_outcome(session, first.sessions[0].id, status="completed", actual_date=date(2026, 9, 22))
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY, as_of=date(2026, 9, 22))
        proposed = plan_version_to_json(first)
        for item, stored in zip(proposed["sessions"], first.sessions):
            item["source_session_id"] = str(stored.id)
        validate_proposal(proposed, snapshot)
        assert snapshot["weeks"][0]["performed"][0]["performed_date"] == "2026-09-22"


@pytest.mark.parametrize("change", [{"duration_min": -1}, {"duration_min": float("inf")},
                                    {"date": "2026-10-01"}, {"session": " "}, {"type": "dance"}])
def test_invalid_manual_edits_leave_current_version_untouched(engine, change):
    with Session(engine) as session:
        first = create_plan_draft(session, sample_plan(), rendered_markdown="original")
        accept_plan_version(session, first.id)
        with pytest.raises(ValueError):
            change_accepted_workout(session, first.sessions[0].id, changes=change)
        assert first.status == "accepted"
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 1


def test_removed_and_manually_fixed_workouts_survive_later_proposals(engine):
    with Session(engine) as session:
        first = create_plan_draft(session, sample_plan(), rendered_markdown="original")
        accept_plan_version(session, first.id)
        edited = change_accepted_workout(session, first.sessions[0].id, changes={"duration_min": 20})
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY)
        with pytest.raises(ValueError, match="manually fixed"):
            validate_proposal(sample_plan(), snapshot)
        change_accepted_workout(session, edited.sessions[0].id, delete=True)
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY)
        with pytest.raises(ValueError, match="manually removed"):
            validate_proposal(sample_plan(), snapshot)


@pytest.mark.parametrize("workout,type_,template", [
    ({"activity_type": "run"}, "run", "easy_run"),
    ({"activity_type": "strength", "subtype": "upper_body", "duration_min": 35.5}, "strength", "upper_core_prehab"),
    ({"activity_type": "strength", "subtype": "hyrox"}, "hyrox", "hyrox_station_technique"),
    ({"activity_type": "dance"}, "dance", "dance"),
    ({"activity_type": "other", "description": "Pilates", "duration_min": 45.5}, "mixed", "custom"),
])
def test_all_workout_kinds_and_optional_fields_roundtrip(engine, workout, type_, template):
    with Session(engine) as session:
        request = create_workout_request(session, {"week_start": MONDAY, "request_date": MONDAY, "workout": workout})
        payload = sample_plan()
        payload["sessions"][0].update(type=type_, template_id=template, workout=request.workout.model_dump(),
                                      calendar_request_id=str(request.id), duration_min=workout.get("duration_min", 30),
                                      session=workout.get("description", "Workout"),
                                      exercises=[{"name": "Synthetic exercise", "sets": 2}] if type_ in {"strength", "hyrox"} else [])
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY)
        version = create_plan_draft(session, payload, rendered_markdown="", planner_metadata={"input_snapshot": snapshot})
        identity = version.id
        session.commit()
    with Session(engine) as session:
        accept_plan_version(session, identity)
        item = plan_version_to_json(session.get(PlanVersion, identity))["sessions"][0]
        assert item["workout"] == request.workout.model_dump()
        assert item["calendar_request_id"] == str(request.id)


def test_fixed_linked_manual_details_are_protected_until_request_changes(engine):
    with Session(engine) as session:
        request, payload = requested_plan(session)
        first = create_plan_draft(session, payload, rendered_markdown="original")
        accept_plan_version(session, first.id)
        manual = change_accepted_workout(session, first.sessions[0].id, changes={"run_format": "User run format"})
        proposal = plan_version_to_json(manual)
        proposal["sessions"][0]["run_format"] = "Different AI format"
        with pytest.raises(ValueError, match="manually fixed"):
            validate_proposal(proposal, load_input_snapshot(session, MONDAY, SUNDAY))
        update_workout_request(session, request.id, {"activity_type": "run", "distance_km": 7})
        proposal["sessions"][0]["workout"]["distance_km"] = 7
        validate_proposal(proposal, load_input_snapshot(session, MONDAY, SUNDAY))


def test_future_session_cannot_be_moved_into_past_by_planner(engine):
    with Session(engine) as session:
        payload = sample_plan()
        payload["sessions"][0].update(date="2026-09-23", day="Wednesday")
        first = create_plan_draft(session, payload, rendered_markdown="")
        accept_plan_version(session, first.id)
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY, as_of=date(2026, 9, 22))
        proposal = plan_version_to_json(first)
        proposal["sessions"][0].update(date="2026-09-21", day="Monday", source_session_id=str(first.sessions[0].id))
        with pytest.raises(ValueError, match="past"):
            validate_proposal(proposal, snapshot)


@pytest.mark.parametrize("invalid_date", ["20260921", "2026-W39-1"])
def test_proposal_dates_must_be_canonical_to_prevent_double_counting(engine, invalid_date):
    with Session(engine) as session:
        payload = sample_plan()
        payload["sessions"][0]["date"] = invalid_date
        with pytest.raises(ValueError, match="calendar date"):
            create_plan_draft(session, payload, rendered_markdown="")


def test_manual_zero_duration_is_rejected_not_silently_cleared_from_linked_request(engine):
    with Session(engine) as session:
        request, payload = requested_plan(session, workout={"activity_type": "dance", "duration_min": 45.5})
        first = create_plan_draft(session, payload, rendered_markdown="")
        accept_plan_version(session, first.id)
        with pytest.raises(ValueError, match="greater than 0"):
            change_accepted_workout(session, first.sessions[0].id, changes={"duration_min": 0})
        assert first.status == "accepted" and first.sessions[0].planned_duration_min == 45.5
        assert get_workout_request(session, request.id).workout.duration_min == 45.5


def test_past_workout_edit_remains_blocked_while_delete_is_allowed(engine):
    with Session(engine) as session:
        first = create_plan_draft(session, sample_plan(), rendered_markdown="original")
        accept_plan_version(session, first.id)
        with pytest.raises(ValueError, match="not rewritten"):
            change_accepted_workout(session, first.sessions[0].id, changes={"duration_min": 20}, as_of=date(2026, 10, 5))
        assert first.status == "accepted" and first.sessions[0].planned_duration_min == 30
        deleted = change_accepted_workout(session, first.sessions[0].id, delete=True, as_of=date(2026, 10, 5))
        assert deleted.sessions == [] and first.sessions[0].planned_duration_min == 30


def test_past_request_error_names_each_activity_and_date_without_mutation(engine):
    with Session(engine) as session:
        run, _ = requested_plan(session)
        strength = create_workout_request(session, {"week_start": MONDAY, "request_date": date(2026, 9, 22),
                                                    "workout": {"activity_type": "strength"}})
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY, as_of=date(2026, 9, 24))
        with pytest.raises(ValueError) as error:
            check_input_feasibility(session, snapshot)
        message = str(error.value)
        assert "Run is in the past" in message and "Mon 21 Sep" in message
        assert "Strength/HYROX is in the past" in message and "Tue 22 Sep" in message
        assert "Mark completed" in message
        assert get_workout_request(session, run.id) == run
        assert get_workout_request(session, strength.id) == strength
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 0
