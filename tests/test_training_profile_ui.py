from datetime import date

from sqlalchemy.orm import Session

from garmin_training.training_profile import TrainingProfile, get_training_profile, save_training_profile
from test_planning_ui import start_setup_app as start_app, ui_engine, widget  # noqa: F401
from test_training_workspace import snapshot


MILEAGE = "Average weekly running distance over the last four weeks (km/week)"


def test_profile_unknowns_save_reload_and_context_do_not_change_plans(ui_engine):
    before = snapshot(ui_engine)
    app = start_app(select_accepted=False)
    widget(app.button, "Edit training profile").click().run()
    assert not app.exception
    assert widget(app.number_input, MILEAGE).value is None
    widget(app.number_input, MILEAGE).set_value(0.0)
    widget(app.selectbox, "Equipment access").set_value("hyrox_gym")
    widget(app.multiselect, "Equipment exceptions: unavailable (optional)").set_value(["ski_erg"])
    widget(app.text_input, "Commitment name").set_value("Example class")
    widget(app.selectbox, "Every").set_value(2)
    widget(app.number_input, "Duration in minutes (dance, strength or other only)").set_value(60.0)
    widget(app.button, "Save training profile").click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        saved = get_training_profile(session)
        assert saved.profile.mileage.average_km_per_week == 0
        assert saved.profile.mileage.source == "self_reported"
        assert saved.profile.gym_access == "hyrox_gym"
        assert saved.profile.unavailable_equipment == ("ski_erg",)
        assert saved.profile.commitments[0].weekday == 2
        assert saved.profile.commitments[0].workout.duration_min == 60
    after = snapshot(ui_engine)
    assert {k: v for k, v in before.items() if k != "training_profile"} == {
        k: v for k, v in after.items() if k != "training_profile"}
    # New Streamlit session, not just widget memory.
    app = start_app(select_accepted=False)
    widget(app.button, "Edit training profile").click().run()
    assert widget(app.number_input, MILEAGE).value == 0
    assert widget(app.selectbox, "Equipment access").value == "hyrox_gym"
    widget(app.checkbox, "Not sure / clear saved running estimate").check()
    widget(app.button, "Save training profile").click().run()
    assert not app.exception and not app.error
    widget(app.button, "Show saved planning context").click().run()
    assert not app.exception and not app.error
    assert any("history is not connected" in i.value for i in app.info)
    with Session(ui_engine) as session:
        assert get_training_profile(session).profile.mileage is None


def test_open_form_cannot_overwrite_newer_saved_profile(ui_engine):
    app = start_app(select_accepted=False)
    widget(app.button, "Edit training profile").click().run()
    with Session(ui_engine) as session:
        save_training_profile(session, TrainingProfile(gym_access="standard_gym"), expected_revision=0)
        session.commit()
    widget(app.selectbox, "Equipment access").set_value("hyrox_gym")
    widget(app.button, "Save training profile").click().run()
    assert not app.exception
    assert any("changed elsewhere" in e.value for e in app.error)
    widget(app.button, "Reload saved profile").click().run()
    assert widget(app.selectbox, "Equipment access").value == "standard_gym"
    widget(app.button, "Cancel profile editing").click().run()
    with Session(ui_engine) as session:
        assert get_training_profile(session).revision == 1


def test_limitation_requires_explicit_clear_and_retains_history(ui_engine):
    app = start_app(select_accepted=False)
    widget(app.button, "Edit training profile").click().run()
    widget(app.text_input, "Add a limitation (optional; not a diagnosis)").set_value("Example restriction")
    widget(app.button, "Save training profile").click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        restriction = get_training_profile(session).profile.limitations[0]
        assert restriction.cleared_on is None
    widget(app.button, "Edit training profile").click().run()
    widget(app.checkbox, "Explicitly clear this limitation").check()
    widget(app.button, "Save training profile").click().run()
    with Session(ui_engine) as session:
        cleared = get_training_profile(session).profile.limitations[0]
        assert cleared.id == restriction.id
        assert cleared.cleared_on == date.today()


def test_remove_recurring_template_does_not_remove_calendar_records(ui_engine):
    from garmin_training.calendar_request_service import create_workout_request
    with Session(ui_engine) as session:
        save_training_profile(session, {"commitments": [{"name": "Example class", "weekday": 2,
            "starts_on": "2026-09-01", "workout": {"activity_type": "dance"}}]}, expected_revision=0)
        create_workout_request(session, {"week_start": "2026-09-21", "request_date": "2026-09-23",
                                         "workout": {"activity_type": "dance"}})
        session.commit()
    before = snapshot(ui_engine)
    app = start_app(select_accepted=False)
    widget(app.button, "Edit training profile").click().run()
    widget(app.checkbox, "Remove this template").check()
    widget(app.button, "Save training profile").click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        assert get_training_profile(session).profile.commitments == ()
    assert snapshot(ui_engine)["calendar_workout_requests"] == before["calendar_workout_requests"]
