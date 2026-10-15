from datetime import date

from sqlalchemy.orm import Session

from garmin_training.training_profile import TrainingProfile, get_training_profile, save_training_profile
from test_planning_ui import start_setup_app as start_app, ui_engine, widget  # noqa: F401


MILEAGE = "Average weekly mileage · last 3 weeks"


def edit(app):
    widget(app.button, "Edit baseline and commitments").click().run()
    return app


def test_compact_profile_saves_visible_baseline_and_other_commitment(ui_engine):
    app = edit(start_app(select_accepted=False))
    assert widget(app.number_input, MILEAGE).value is None
    assert not any(item.label == "Equipment access" for item in app.selectbox)
    widget(app.number_input, MILEAGE).set_value(24.0)
    widget(app.number_input, "Longest run · last 4 weeks (km)").set_value(10.0)
    widget(app.selectbox, "Distance").set_value("5k")
    widget(app.text_input, "Finish time").set_value("25:30")
    widget(app.text_input, "Name").set_value("Friday class")
    widget(app.selectbox, "Every").set_value(4)
    widget(app.number_input, "Duration in minutes (optional)").set_value(60.0)
    widget(app.button, "Save profile").click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        profile = get_training_profile(session).profile
        assert profile.mileage.average_km_per_week == 24
        assert (profile.mileage.period_end - profile.mileage.period_start).days == 20
        assert profile.longest_run.distance_km == 10
        assert profile.running_benchmark.elapsed_seconds == 1530
        assert profile.running_benchmark.kind == "actual"
        assert profile.commitments[0].workout.activity_type == "other"
    app = edit(start_app(select_accepted=False))
    assert widget(app.number_input, MILEAGE).value == 24


def test_open_form_cannot_overwrite_newer_saved_profile(ui_engine):
    app = edit(start_app(select_accepted=False))
    with Session(ui_engine) as session:
        save_training_profile(session, TrainingProfile(), expected_revision=0)
        session.commit()
    widget(app.number_input, MILEAGE).set_value(10.0)
    widget(app.button, "Save profile").click().run()
    assert any("changed elsewhere" in error.value.lower() for error in app.error)
    widget(app.button, "Reload").click().run()
    widget(app.button, "Cancel").click().run()
    with Session(ui_engine) as session:
        assert get_training_profile(session).revision == 1


def test_legacy_dance_template_is_edited_into_common_other_category(ui_engine):
    with Session(ui_engine) as session:
        save_training_profile(session, {"commitments": [{"name": "Example class", "weekday": 2,
            "starts_on": "2026-09-01", "workout": {"activity_type": "dance"}}]}, expected_revision=0)
        session.commit()
    app = edit(start_app(select_accepted=False))
    assert not any(item.label == "Activity" for item in app.selectbox)
    widget(app.button, "Save profile").click().run()
    with Session(ui_engine) as session:
        assert get_training_profile(session).profile.commitments[0].workout.activity_type == "other"


def test_typed_run_commitment_survives_profile_edit(ui_engine):
    with Session(ui_engine) as session:
        save_training_profile(session, {"commitments": [{
            "name": "Sunday long run", "weekday": 6, "starts_on": date.today().isoformat(),
            "workout": {"activity_type": "run", "subtype": "long", "distance_km": 8.0},
        }]}, expected_revision=0)
        session.commit()
    app = edit(start_app(select_accepted=False))
    assert widget(app.selectbox, "Run type").value == "long"
    assert widget(app.number_input, "Distance in km (optional)").value == 8.0
    widget(app.button, "Save profile").click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        workout = get_training_profile(session).profile.commitments[0].workout
        assert workout.activity_type == "run"
        assert workout.subtype == "long"
        assert workout.distance_km == 8.0


def test_bad_pr_does_not_save_profile(ui_engine):
    app = edit(start_app(select_accepted=False))
    widget(app.selectbox, "Distance").set_value("10k")
    widget(app.text_input, "Finish time").set_value("40:99")
    widget(app.button, "Save profile").click().run()
    assert not app.exception
    assert any("below 60" in error.value for error in app.error)
    with Session(ui_engine) as session:
        assert get_training_profile(session) is None


def test_recurring_profile_save_materializes_named_other(ui_engine, monkeypatch, feedback_clock):
    from garmin_training import planning_inputs
    from garmin_training.calendar_request_service import list_workout_requests
    monkeypatch.setattr("garmin_training.ui.training_profile.date", planning_inputs.date)
    app = edit(start_app(select_accepted=False))
    widget(app.text_input, "Name").set_value("Friday class")
    widget(app.selectbox, "Every").set_value(4)
    widget(app.number_input, "Duration in minutes (optional)").set_value(60.0)
    widget(app.button, "Save profile").click().run()
    assert not app.error and not app.exception
    with Session(ui_engine) as session:
        request = next(r for r in list_workout_requests(session, date(2026, 9, 21))
                       if r.workout.activity_type == "other")
        assert request.workout.description == "Friday class"
        assert request.request_date == date(2026, 9, 25)
