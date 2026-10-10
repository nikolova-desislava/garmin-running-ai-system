from datetime import date, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from garmin_training.calendar_request_service import create_workout_request, get_workout_request, update_workout_request
from garmin_training.db.base import Base
from garmin_training.db.models import CalendarWorkoutRequest, PlanVersion
from garmin_training.planning_lifecycle import accepted_version, create_plan_draft, get_active_plan
from garmin_training.training_workspace import load_training_week
from garmin_training.ui.calendar_editor import week_events
from test_planning_ui import click_card, click_day, start_app, ui_engine, widget  # noqa: F401
from test_planning_lifecycle import sample_plan


MON = date(2026, 9, 21)


def saved_request(engine, day="2026-09-24", workout=None):
    with Session(engine) as session:
        result = create_workout_request(session, {"week_start": MON, "request_date": day,
            "workout": workout or {"activity_type": "run", "distance_km": 6}})
        session.commit()
        return result


def snapshot(engine):
    with engine.connect() as conn:
        return {table.name: conn.execute(select(table).order_by(*table.primary_key.columns)).all()
                for table in Base.metadata.sorted_tables}


def drag(app, identity, old_day, new_day):
    app.session_state["test_calendar_payload"] = {"callback": "eventChange", "eventChange": {
        "oldEvent": {"id": str(identity), "start": old_day, "allDay": True},
        "event": {"id": str(identity), "start": new_day, "allDay": True}}}
    app.run()
    assert not app.exception


def test_workspace_read_and_navigation_do_not_write_or_relabel_plans(ui_engine):
    before = snapshot(ui_engine)
    app = start_app(select_accepted=False)
    assert widget(app.segmented_control, "Workspace").options == [
        "Training", "Plan", "Insights", "Profile",
    ]
    assert not any(item.label == "Validate as of" for item in app.date_input)
    assert len(app.date_input) == 1  # Only the shared week; setup is separate.
    widget(app.button, "Next week").click().run()
    assert app.session_state["training_week"] == MON + timedelta(days=7)
    assert any("outside the visible week" in item.value for item in app.caption)
    widget(app.button, "Go to current plan").click().run()
    assert app.session_state["training_week"] == MON
    assert snapshot(ui_engine) == before


def test_loader_and_calendar_keep_requests_accepted_and_drafts_distinct(ui_engine):
    request = saved_request(ui_engine, "2026-09-21")
    with Session(ui_engine) as session:
        draft = create_plan_draft(session, sample_plan(), rendered_markdown="# Proposal")
        session.commit()
        draft_id = draft.id
    before = snapshot(ui_engine)
    with Session(ui_engine) as session:
        view = load_training_week(session, MON, as_of=MON)
        assert not session.new and not session.dirty
    events = week_events(view, ["Requested", "Accepted", "Draft"])
    assert len(events) == 3 and len({e["id"] for e in events}) == 3
    assert sum(e.get("editable", True) for e in events) == 2
    assert view.validation.progress["run"].accounted_days == 1
    assert week_events(view, ["Requested"])[0]["id"] == str(request.id)
    assert view.draft.id == draft_id
    with Session(ui_engine) as session:
        another = load_training_week(session, MON + timedelta(days=7), as_of=MON)
    assert another.draft is None and another.requests == []
    assert week_events(another, ["Requested", "Accepted", "Draft"]) == []
    assert snapshot(ui_engine) == before


def test_calendar_merges_explicitly_linked_workout_without_acceptance_controls(ui_engine):
    request = saved_request(ui_engine, "2026-09-21")
    with Session(ui_engine) as session:
        payload = sample_plan()
        payload["sessions"][0].update(calendar_request_id=str(request.id), workout=request.workout.model_dump())
        linked = create_plan_draft(session, payload, rendered_markdown="")
        from garmin_training.planning_lifecycle import accept_plan_version
        accept_plan_version(session, linked.id)
        session.commit()
        view = load_training_week(session, MON, as_of=MON)
    events = week_events(view, ["Requested", "Accepted"])
    assert len(events) == 1 and events[0]["id"] == str(linked.sessions[0].id)
    assert events[0]["title"] == "Easy run"
    app = start_app(select_accepted=False)
    assert [c.label for c in app.checkbox] == ["Pain / injury concern"]
    assert not any(b.label == "Reset generated week" for b in app.button)  # only a fixed linked workout


def test_calendar_completion_is_one_click_without_a_plan_change(ui_engine, feedback_clock):
    from garmin_training.calendar_completion import request_completion_dates
    request = saved_request(ui_engine, "2026-09-21", {"activity_type": "strength"})
    app = start_app(select_accepted=False)
    click_card(app, request.id)
    widget(app.button, "Mark completed").click().run()
    assert not app.exception and not app.error
    assert any(h.value == "Completed workout" for h in app.subheader)
    with Session(ui_engine) as session:
        assert request_completion_dates(session) == {request.id: MON}
        assert len(session.scalars(select(PlanVersion)).all()) == 1
        view = load_training_week(session, MON, as_of=MON)
        events = week_events(view, ["Requested", "Accepted"])
        event = next(e for e in events if e["id"] == str(request.id))
        assert event["title"] == "Completed · Strength" and not event["editable"]
    app.run()
    assert any(h.value == "Completed workout" for h in app.subheader)
    widget(app.button, "Undo completion").click().run()
    assert not app.exception and not app.error
    assert widget(app.button, "Mark completed")


def test_new_past_calendar_entry_is_saved_as_completed(ui_engine, feedback_clock, monkeypatch):
    class FixedToday(date):
        @classmethod
        def today(cls):
            return date(2026, 9, 22)
    monkeypatch.setattr("garmin_training.ui.calendar_editor.date", FixedToday)
    monkeypatch.setattr("garmin_training.calendar_completion.date", FixedToday)
    app = start_app(select_accepted=False)
    click_day(app, "2026-09-21")
    widget(app.button, "Save workout").click().run()
    assert any("Added as completed" in item.value for item in app.success)
    with Session(ui_engine) as session:
        row = session.scalars(select(CalendarWorkoutRequest)).one()
        assert row.completed_on == date(2026, 9, 21)


def test_type_changes_are_immediate_and_empty_optional_details_are_saved(ui_engine, feedback_clock):
    app = start_app(select_accepted=False)
    click_day(app, "2026-09-24")
    assert widget(app.number_input, "Distance in km (optional)").value is None
    widget(app.selectbox, "Workout type").set_value("other").run()
    assert not any(item.label == "Distance in km (optional)" for item in app.number_input)
    widget(app.button, "Save workout").click().run()
    assert any("Could not save workout" in e.value for e in app.error)
    with Session(ui_engine) as session:
        assert session.scalars(select(CalendarWorkoutRequest)).all() == []
    widget(app.text_input, "Short description").set_value("Swimming")
    widget(app.button, "Save workout").click().run()
    with Session(ui_engine) as session:
        row = session.scalars(select(CalendarWorkoutRequest)).one()
        assert row.description == "Swimming" and row.duration_min is None and row.intensity is None
        identity = row.id
    click_card(app, identity)
    widget(app.selectbox, "Workout type").set_value("strength").run()
    widget(app.selectbox, "Workout style (optional)").set_value("hyrox")
    widget(app.button, "Save workout").click().run()
    with Session(ui_engine) as session:
        row = session.get(CalendarWorkoutRequest, identity)
        assert row.subtype == "hyrox" and row.description is None and row.distance_km is None


def test_same_day_add_edit_clear_move_to_new_year_and_delete(ui_engine):
    first = saved_request(ui_engine)
    app = start_app(select_accepted=False)
    click_day(app, "2026-09-24")
    widget(app.button, "Save workout").click().run()
    with Session(ui_engine) as session:
        assert len(session.scalars(select(CalendarWorkoutRequest)).all()) == 2
    click_card(app, first.id)
    widget(app.number_input, "Distance in km (optional)").set_value(None)
    widget(app.date_input, "Workout date").set_value(date(2027, 1, 3))
    widget(app.button, "Save workout").click().run()
    assert not app.exception
    assert app.session_state["training_week"] == date(2026, 12, 28)
    with Session(ui_engine) as session:
        moved = get_workout_request(session, first.id)
        assert moved.request_date == date(2027, 1, 3) and moved.workout.distance_km is None
    click_card(app, first.id)
    widget(app.button, "Delete workout").click().run()
    with Session(ui_engine) as session:
        assert get_workout_request(session, first.id) is None
        assert len(session.scalars(select(PlanVersion)).all()) == 1


def test_drag_persists_once_and_failure_remounts_committed_state(ui_engine, monkeypatch, feedback_clock):
    request = saved_request(ui_engine)
    app = start_app(select_accepted=False)
    drag(app, request.id, "2026-09-24", "2026-09-25")
    with Session(ui_engine) as session:
        assert get_workout_request(session, request.id).request_date == date(2026, 9, 25)
    before = snapshot(ui_engine)
    app.run()
    assert snapshot(ui_engine) == before

    from garmin_training.ui import calendar_editor
    original = calendar_editor.move_workout_request

    def fail_after_flush(*args):
        original(*args)
        raise ValueError("Synthetic move failure")

    monkeypatch.setattr(calendar_editor, "move_workout_request", fail_after_flush)
    revision = app.session_state["training_calendar_revision"]
    drag(app, request.id, "2026-09-25", "2026-09-26")
    assert any("Synthetic move failure" in item.value for item in app.error)
    assert app.session_state["training_calendar_revision"] > revision
    assert snapshot(ui_engine) == before


def test_accepted_cards_drag_with_original_schedule_in_history(ui_engine, feedback_clock):
    with Session(ui_engine) as session:
        identity = accepted_version(get_active_plan(session)).sessions[0].id
    app = start_app(select_accepted=False)
    drag(app, identity, "2026-09-21", "2026-09-23")
    assert not app.error
    with Session(ui_engine) as session:
        current = accepted_version(get_active_plan(session))
        assert current.sessions[0].scheduled_date == date(2026, 9, 23)
        assert current.sessions[0].supersedes_session_id == identity
        from garmin_training.db.models import PlannedSession
        assert session.get(PlannedSession, identity).scheduled_date == MON


def test_stale_request_edit_does_not_overwrite_external_changes(ui_engine):
    request = saved_request(ui_engine)
    app = start_app(select_accepted=False)
    click_card(app, request.id)
    with Session(ui_engine) as session:
        update_workout_request(session, request.id, {"activity_type": "run", "distance_km": 8})
        session.commit()
    widget(app.number_input, "Distance in km (optional)").set_value(7)
    widget(app.button, "Save workout").click().run()
    assert any("changed elsewhere" in item.value for item in app.error)
    with Session(ui_engine) as session:
        assert get_workout_request(session, request.id).workout.distance_km == 8


@pytest.mark.parametrize("action,expected", [("Accept draft", "accepted"), ("Discard draft", "superseded")])
def test_draft_preview_uses_whole_proposal_lifecycle(ui_engine, action, expected):
    with Session(ui_engine) as session:
        draft = create_plan_draft(session, sample_plan(), rendered_markdown="# Synthetic proposal")
        session.commit()
        draft_id, workout_id = draft.id, draft.sessions[0].id
    app = start_app(select_accepted=False)
    click_card(app, workout_id)
    assert any(item.value == "Proposed workout" for item in app.subheader)
    assert not any(item.label == 'Outcome' for item in app.segmented_control)
    widget(app.button, action).click().run()
    assert not app.exception
    with Session(ui_engine) as session:
        assert session.get(PlanVersion, draft_id).status == expected


def test_weekly_notes_retired_without_reading_or_writing_archive(ui_engine, monkeypatch):
    saved = []
    monkeypatch.setattr("garmin_training.weekly_inputs.save_weekly_inputs", lambda value: saved.append(value))
    app = start_app(select_accepted=False)
    widget(app.button, "Next week").click().run()
    assert not any(item.label == 'Current Goal Focus' for item in app.text_area)
    assert not any(item.label == 'Save weekly notes' for item in app.button)
    from garmin_training.planning import CONTEXT_PATHS
    assert not any(path.name == 'weekly_inputs.md' for path in CONTEXT_PATHS)
    assert saved == []


def test_conflicts_are_friendly_and_saving_targets_recomputes_progress(ui_engine):
    saved_request(ui_engine)
    app = start_app(select_accepted=False)
    widget(app.selectbox, "Run days").select(0)
    widget(app.button, "Save weekly targets").click().run()
    assert any("exceed the exact target of 0" in item.value for item in app.warning)
    assert not any("target_exceeded" in item.value or "None–None" in item.value for item in app.warning)
    progress = next(item.value for item in app.dataframe if "Accounted days" in item.value.columns)
    assert progress.loc[progress.Activity == "Run", "Feasible range"].iloc[0] == "Resolve conflicts first"


def test_generation_uses_shared_week_and_opens_new_draft_without_widget_state_error(ui_engine, monkeypatch):
    from types import SimpleNamespace

    class FixedDate(date):
        @classmethod
        def today(cls):
            return date(2026, 9, 23)

    monkeypatch.setattr("garmin_training.ui.plan_review.date", FixedDate)
    calls = []

    def generate(*, week_start):
        calls.append(week_start)
        with Session(ui_engine) as session:
            draft = create_plan_draft(session, sample_plan(), rendered_markdown="# Synthetic generation")
            session.commit()
            return SimpleNamespace(version_id=draft.id)

    monkeypatch.setattr("garmin_training.planning.generate_training_plan", generate)
    app = start_app(select_accepted=False)
    widget(app.button, "Generate week proposal").click().run()
    assert not app.exception and calls == [date(2026, 9, 21)]
    assert widget(app.radio, "Calendar view").value == 'Review proposal'
    assert any("Proposed draft" in item.value for item in app.subheader)
    widget(app.button, "Next week").click().run()
    widget(app.button, "Next week").click().run()
    assert not widget(app.button, "Generate week proposal").disabled
