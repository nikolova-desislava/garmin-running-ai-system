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
    assert any("Shared athlete-state and running-policy preview" in item.value for item in app.info)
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


def test_running_baseline_and_legacy_review_save_reload_clear(ui_engine, monkeypatch, tmp_path):
    legacy = tmp_path / 'legacy.md'
    legacy.write_text('Synthetic treadmill preference to preserve.')
    monkeypatch.setattr('garmin_training.planning_profile.LEGACY_PROFILE_PATHS', (legacy,))
    app = start_app(select_accepted=False)
    widget(app.button, 'Edit training profile').click().run()
    assert any('Synthetic treadmill preference' in block.value for block in app.code)
    assert not widget(app.checkbox, 'Use saved profile only — I have preserved the relevant legacy preferences').value
    widget(app.number_input, 'Usual recent runs per week (optional)').set_value(3)
    widget(app.number_input, 'Longest recent run in km (optional)').set_value(8.0)
    widget(app.selectbox, 'Current performance benchmark (optional)').set_value('5k')
    widget(app.text_input, 'Benchmark finish time (MM:SS or HH:MM:SS)').set_value('25:30')
    widget(app.selectbox, 'Benchmark source').set_value('estimate')
    widget(app.text_area, 'Additional preferences and constraints (optional)').set_value('Preserved synthetic treadmill preference.')
    widget(app.checkbox, 'Use saved profile only — I have preserved the relevant legacy preferences').check()
    widget(app.button, 'Save training profile').click().run()
    assert not app.error and not app.exception
    with Session(ui_engine) as session:
        profile = get_training_profile(session).profile
        assert profile.recent_run_frequency.runs_per_week == 3
        assert profile.longest_run.distance_km == 8
        assert profile.running_benchmark.elapsed_seconds == 1530
        assert profile.running_benchmark.kind == 'estimate'
        assert profile.legacy_preferences_reviewed
    app = start_app(select_accepted=False)
    widget(app.button, 'Show saved planning context').click().run()
    assert not app.error and not app.exception
    widget(app.button, 'Edit training profile').click().run()
    assert widget(app.text_input, 'Benchmark finish time (MM:SS or HH:MM:SS)').value == '0:25:30'
    widget(app.checkbox, 'Clear saved running frequency').check()
    widget(app.checkbox, 'Clear saved longest run').check()
    widget(app.checkbox, 'Clear saved performance benchmark').check()
    widget(app.button, 'Save training profile').click().run()
    assert not app.error and not app.exception
    with Session(ui_engine) as session:
        profile = get_training_profile(session).profile
        assert profile.running_benchmark is profile.longest_run is profile.recent_run_frequency is None
        assert profile.additional_preferences == 'Preserved synthetic treadmill preference.'


def test_bad_benchmark_does_not_save_profile(ui_engine):
    app = start_app(select_accepted=False)
    widget(app.button, 'Edit training profile').click().run()
    widget(app.selectbox, 'Current performance benchmark (optional)').set_value('10k')
    widget(app.text_input, 'Benchmark finish time (MM:SS or HH:MM:SS)').set_value('40:99')
    widget(app.button, 'Save training profile').click().run()
    assert not app.exception
    assert any('below 60' in error.value for error in app.error)
    with Session(ui_engine) as session:
        assert get_training_profile(session) is None


def test_recurring_profile_save_shows_class_and_delete_skips_occurrence(ui_engine, monkeypatch, feedback_clock):
    from garmin_training import planning_inputs
    from garmin_training.calendar_request_service import list_workout_requests
    from garmin_training.training_workspace import load_training_week
    from garmin_training.ui.calendar_editor import week_events
    from test_planning_ui import start_app as start_training
    monkeypatch.setattr('garmin_training.ui.training_profile.date', planning_inputs.date)
    app = start_app(select_accepted=False)
    widget(app.button, 'Edit training profile').click().run()
    widget(app.text_input, 'Commitment name').set_value('Friday class')
    widget(app.selectbox, 'Every').set_value(4)
    widget(app.number_input, 'Duration in minutes (dance, strength or other only)').set_value(60.0)
    widget(app.button, 'Save training profile').click().run()
    assert not app.error and not app.exception
    with Session(ui_engine) as session:
        requests = list_workout_requests(session, date(2026, 9, 21))
        request = next(r for r in requests if r.workout.activity_type == 'other')
        assert request.workout.description == 'Friday class'
        assert request.request_date == date(2026, 9, 25)
        view = load_training_week(session, date(2026, 9, 21), as_of=date(2026, 9, 21))
        assert any('Friday class' in event['title'] for event in week_events(view, ['Requested']))
    app = start_training(select_accepted=False)
    app.session_state['training_editor'] = {'kind': 'request', 'id': str(request.id),
                                            'snapshot': request.model_dump(mode='json')}
    app.run()
    widget(app.button, 'Delete workout').click().run()
    assert not app.error and not app.exception
    app = start_training(select_accepted=False)
    assert not app.error and not app.exception
    with Session(ui_engine) as session:
        assert not list_workout_requests(session, date(2026, 9, 21))
