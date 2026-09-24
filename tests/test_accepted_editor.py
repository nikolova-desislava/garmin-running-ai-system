from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from garmin_training.db.models import PlanVersion
from garmin_training.planning_lifecycle import accepted_version, get_active_plan
from garmin_training.training_feedback import record_session_outcome
from test_planning_ui import ui_engine, start_app, widget, click_card


def test_edit_and_remove_accepted_workout_in_calendar(ui_engine, feedback_clock):
    app = start_app()
    widget(app.text_input, "Workout name").set_value("Short run")
    widget(app.number_input, "Planned duration (minutes)").set_value(20.5)
    widget(app.number_input, "Total distance (km)").set_value(4.0)
    widget(app.button, "Save workout").click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        current = accepted_version(get_active_plan(session))
        identity = current.sessions[0].id
        assert current.sessions[0].name == "Short run"
        assert current.sessions[0].workout["distance_km"] == 4
        assert current.sessions[0].planned_duration_min == 20.5
    click_card(app, identity)
    assert not any(button.label == "Delete workout" for expander in app.expander for button in expander.button)
    widget(app.button, "Delete workout").click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        assert not accepted_version(get_active_plan(session)).sessions
        versions = session.scalars(select(PlanVersion).order_by(PlanVersion.version_number)).all()
        assert [v.status for v in versions] == ["superseded", "superseded", "accepted"]
        assert versions[0].sessions[0].name == "Easy run"
    app.run()
    assert any(s.value == "Current plan · v3" for s in app.subheader)


@pytest.mark.parametrize("status", ["completed", "modified"])
def test_recorded_workout_shows_disabled_delete_with_explanation(ui_engine, feedback_clock, status):
    with Session(ui_engine) as session:
        current = accepted_version(get_active_plan(session))
        record_session_outcome(session, current.sessions[0].id, status=status)
        session.commit()
    app = start_app()
    assert widget(app.button, "Delete workout").disabled
    assert any("Delete is unavailable" in item.value for item in app.caption)
    assert widget(app.button, "Save feedback")


@pytest.mark.parametrize("status", [None, "skipped"])
def test_past_accepted_workout_can_be_deleted_without_opening_an_expander(ui_engine, feedback_clock, monkeypatch, status):
    class LaterDate(date):
        @classmethod
        def today(cls):
            return date(2026, 10, 5)

    monkeypatch.setattr("garmin_training.ui.accepted_editor.date", LaterDate)
    monkeypatch.setattr("garmin_training.manual_planning.date", LaterDate)
    if status:
        with Session(ui_engine) as session:
            current = accepted_version(get_active_plan(session))
            record_session_outcome(session, current.sessions[0].id, status=status)
            session.commit()
    app = start_app()
    assert not widget(app.button, "Delete workout").disabled
    assert not any(button.label == "Delete workout" for expander in app.expander for button in expander.button)
    assert not any(button.label == "Save workout" for button in app.button)
    widget(app.button, "Delete workout").click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        versions = session.scalars(select(PlanVersion).order_by(PlanVersion.version_number)).all()
        assert [v.status for v in versions] == ["superseded", "accepted"]
        assert len(versions[0].sessions) == 1 and versions[1].sessions == []
        if status:
            assert versions[0].sessions[0].outcome.status == status
    app.run()
    assert any(s.value == "Current plan · v2" for s in app.subheader)
