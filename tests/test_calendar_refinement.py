"""Rest days, specific conflicts and strength styles using synthetic records."""

from copy import deepcopy
from datetime import date, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from garmin_training.calendar_requests import CalendarWorkoutRequest, STRENGTH_TEMPLATES
from garmin_training.calendar_request_service import create_workout_request, get_workout_request, move_workout_request, update_workout_request, delete_workout_request
from garmin_training.calendar_completion import complete_workout_request, undo_request_completion
from garmin_training.calendar_component import calendar_event
from garmin_training.manual_planning import change_accepted_workout
from garmin_training.planning_inputs import load_input_snapshot, check_input_feasibility, validate_proposal
from garmin_training.planning_lifecycle import create_plan_draft, accept_plan_version, accepted_version, get_active_plan
from garmin_training.weekly_targets import WeeklyTargets, save_weekly_targets
from garmin_training.weekly_validation_service import validate_saved_week
from garmin_training.weekly_validation import describe_conflict
from garmin_training.db.models import CalendarWorkoutRequest as RequestRow
from test_calendar_planning import engine, MONDAY, SUNDAY
from test_planning_lifecycle import sample_plan
from test_planning_ui import ui_engine, start_app, widget, click_day, click_card


def entry(session, offset, kind="recovery"):
    return create_workout_request(session, {"week_start": MONDAY,
        "request_date": MONDAY + timedelta(days=offset), "workout": {"activity_type": kind}})


@pytest.mark.parametrize("extra", [{"intensity": "easy"}, {"duration_min": 30},
                                   {"distance_km": 5}, {"subtype": "easy"}])
def test_rest_contract_does_not_turn_into_training(extra):
    with pytest.raises(ValidationError):
        CalendarWorkoutRequest(week_start=MONDAY, request_date=MONDAY,
                               workout={"activity_type": "recovery", **extra})


def test_rest_crud_and_completion_persist_without_invented_training(engine):
    with Session(engine) as session:
        rest = entry(session, 0, "strength")
        update_workout_request(session, rest.id, {"activity_type": "recovery"})
        move_workout_request(session, rest.id, MONDAY + timedelta(days=1))
        session.commit()
    with Session(engine) as session:
        saved = get_workout_request(session, rest.id)
        assert calendar_event(saved)["title"] == "Rest/Recovery"
        result = validate_saved_week(session, MONDAY, as_of=MONDAY + timedelta(days=2))
        assert [c.code for c in result.conflicts] == ["unperformed_past_request"]
        complete_workout_request(session, rest.id, as_of=MONDAY + timedelta(days=2))
        session.commit()
    with Session(engine) as session:
        result = validate_saved_week(session, MONDAY, as_of=MONDAY + timedelta(days=2))
        assert result.feasible and result.progress["recovery"].accounted_days == 1
        assert not result.training_dates
        undo_request_completion(session, rest.id)
        delete_workout_request(session, rest.id)
        session.commit()
        assert get_workout_request(session, rest.id) is None


def test_exact_week_explains_missing_rest_and_explicit_past_rest_resolves_it(engine):
    from garmin_training.weekly_validation import WeekDayPolicy
    single = WeekDayPolicy(allow_multiple_sessions=False)
    thursday = MONDAY + timedelta(days=3)
    with Session(engine) as session:
        for offset, kind in [(0, "run"), (1, "strength"), (3, "run"), (5, "run")]:
            saved = entry(session, offset, kind)
            if offset < 3:
                complete_workout_request(session, saved.id, as_of=thursday)
        save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=3, strength_days=3,
                                                   dance_days=0, recovery_days=1))
        assert validate_saved_week(session, MONDAY, as_of=thursday).feasible
        result = validate_saved_week(session, MONDAY, as_of=thursday, day_policy=single)
        conflict, = result.conflicts
        explanation = describe_conflict(conflict)
        assert "2 Strength/HYROX" in explanation and "1 Rest/Recovery" in explanation
        assert conflict.dates == (MONDAY + timedelta(days=4), SUNDAY)
        assert "If you actually rested on Wed 23 Sep" in explanation
        rest = entry(session, 2)
        assert not validate_saved_week(session, MONDAY, as_of=thursday, day_policy=single).feasible
        complete_workout_request(session, rest.id, as_of=thursday)
        assert validate_saved_week(session, MONDAY, as_of=thursday).feasible
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY, as_of=thursday)
        check_input_feasibility(session, snapshot)
        assert snapshot["weeks"][0]["targets"]["strength_days"] == 3


def test_rest_and_training_overlap_gives_specific_user_action(engine):
    with Session(engine) as session:
        entry(session, 2)
        entry(session, 2, "run")
        result = validate_saved_week(session, MONDAY, as_of=MONDAY)
        conflict, = result.conflicts
        assert conflict.code == "training_on_recovery_date"
        assert conflict.dates == (MONDAY + timedelta(days=2),)
        assert "Move or delete" in describe_conflict(conflict)


def test_ai_cannot_add_training_on_a_confirmed_rest_day_with_auto_targets(engine):
    with Session(engine) as session:
        rest = entry(session, 0)
        complete_workout_request(session, rest.id, as_of=MONDAY)
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY)
        check_input_feasibility(session, snapshot)
        with pytest.raises(ValueError, match="completed Rest/Recovery"):
            validate_proposal(sample_plan(), snapshot)


def rest_plan(session):
    rest = entry(session, 0)
    payload = sample_plan()
    payload["sessions"][0].update(type="rest", template_id="rest", intensity="very_easy",
        session="Rest/Recovery", duration_min=None, exercises=[], run_format=None,
        calendar_request_id=str(rest.id), workout=rest.workout.model_dump())
    return rest, payload


def test_rest_proposal_roundtrip_acceptance_completion_and_manual_move(engine):
    with Session(engine) as session:
        rest, payload = rest_plan(session)
        save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=0, strength_days=0,
                                                   dance_days=0, recovery_days=1))
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY)
        draft = create_plan_draft(session, payload, rendered_markdown="", planner_metadata={"input_snapshot": snapshot})
        accept_plan_version(session, draft.id)
        moved = change_accepted_workout(session, draft.sessions[0].id, changes={"date": MONDAY + timedelta(days=1)})
        assert moved.sessions[0].workout == {"activity_type": "recovery"}
        assert get_workout_request(session, rest.id).request_date == MONDAY + timedelta(days=1)
        complete_workout_request(session, rest.id, as_of=MONDAY + timedelta(days=1))
        result = validate_saved_week(session, MONDAY, as_of=MONDAY + timedelta(days=1))
        assert result.feasible and result.progress["recovery"].accounted_days == 1


@pytest.mark.parametrize("change", ["training", "hard", "omitted", "moved"])
def test_ai_cannot_override_fixed_rest_even_with_auto_targets(engine, change):
    with Session(engine) as session:
        _, payload = rest_plan(session)
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY)
        if change == "training":
            payload["sessions"].append(deepcopy(sample_plan()["sessions"][0]))
        elif change == "hard":
            payload["sessions"][0]["intensity"] = "hard"
        elif change == "omitted":
            payload["sessions"] = []
        else:
            payload["sessions"][0].update(date=str(SUNDAY), day="Sunday")
        with pytest.raises(ValueError):
            create_plan_draft(session, payload, rendered_markdown="", planner_metadata={"input_snapshot": snapshot})


@pytest.mark.parametrize("style", list(STRENGTH_TEMPLATES))
def test_strength_style_edit_updates_linked_input_and_keeps_history(engine, style):
    with Session(engine) as session:
        request = entry(session, 0, "strength")
        payload = sample_plan()
        payload["sessions"][0].update(type="strength", template_id="upper_core_prehab",
            calendar_request_id=str(request.id), workout={"activity_type": "strength"},
            exercises=[{"name": "Example exercise", "sets": 2}])
        original = create_plan_draft(session, payload, rendered_markdown="")
        accept_plan_version(session, original.id)
        changed = change_accepted_workout(session, original.sessions[0].id,
            changes={"workout": {"activity_type": "strength", "subtype": style}})
        assert changed.sessions[0].template_id in STRENGTH_TEMPLATES[style]
        assert get_workout_request(session, request.id).workout.subtype == style
        assert original.sessions[0].template_id == "upper_core_prehab"


def test_rest_calendar_ui_add_reload_complete_undo_delete(ui_engine, feedback_clock):
    app = start_app(select_accepted=False)
    click_day(app, str(MONDAY))
    widget(app.selectbox, "Workout type").select("recovery").run()
    assert not any(w.label in {"Intensity (optional)", "Duration in minutes (optional)"} for w in [*app.selectbox, *app.number_input])
    widget(app.button, "Save workout").click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        row = session.scalar(select(RequestRow))
        identity = row.id
    app = start_app(select_accepted=False)
    click_card(app, identity)
    assert widget(app.selectbox, "Workout type").value == "recovery"
    widget(app.button, "Mark completed").click().run()
    assert not app.error
    widget(app.button, "Undo completion").click().run()
    widget(app.button, "Delete workout").click().run()
    with Session(ui_engine) as session:
        assert session.get(RequestRow, identity) is None


def test_strength_choices_visible_for_existing_plan_card(ui_engine, feedback_clock):
    with Session(ui_engine) as session:
        current = accepted_version(get_active_plan(session))
        item = current.sessions[0]
        item.session_type = "strength"
        item.template_id = "upper_core_prehab"
        item.exercises = [{"name": "Example exercise", "sets": 2}]
        session.commit()
    app = start_app()
    options = widget(app.selectbox, "Workout style (optional)")
    assert options.options == ["Unspecified", "Upper Body", "Lower Body", "Full Body", "HYROX"]
    options.select("lower_body")
    widget(app.button, "Save workout").click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        current = accepted_version(get_active_plan(session))
        assert current.sessions[0].workout["subtype"] == "lower_body"
