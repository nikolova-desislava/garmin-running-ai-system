from datetime import date, timedelta
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from streamlit.testing.v1 import AppTest

from garmin_training.db.models import PlanVersion
from garmin_training.weekly_targets import week_start_for
from test_planning_ui import ui_engine, APP_PATH, widget  # noqa: F401


def test_run_structure_is_split_into_readable_phases_without_changing_text():
    from garmin_training.ui.plan_workflow import _run_format_parts

    value = "1.5 km warm up → 3 x 1 km work with 120 sec walk recovery → 1 km cool down"

    assert _run_format_parts(value) == (
        "1.5 km warm up",
        "3 x 1 km work with 120 sec walk recovery",
        "1 km cool down",
    )


def test_guided_create_preview_accept_and_calendar_navigation(ui_engine):
    start = week_start_for(date.today()) + timedelta(days=7)
    app = AppTest.from_file(APP_PATH, default_timeout=45)
    app.session_state['training_week'] = start
    app.run()
    widget(app.button, 'Create plan').click().run()
    assert app.session_state['workspace_section'] == 'Plan'
    widget(app.button, 'Continue to weekly schedule').click().run()
    assert not app.exception and not app.error
    assert widget(app.selectbox, 'Runs per week').value == 'Auto'
    widget(app.button, 'Continue to commitments').click().run()
    widget(app.text_input, 'Other activity name').set_value('Dance class')
    widget(app.selectbox, 'Activity intensity').set_value('hard')
    widget(app.button, 'Save commitment').click().run()
    widget(app.button, 'Build plan preview').click().run()
    assert not app.exception and not app.error
    assert len(widget(app.radio, 'Plan week').options) == 4
    with Session(ui_engine) as session:
        before = session.scalar(select(func.count()).select_from(PlanVersion))
    widget(app.button, 'Accept plan and add to calendar').click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == before + 4
    assert len(widget(app.radio, 'Plan week').options) == 4
    assert len([item for item in app.subheader if item.value.startswith('Week ')]) == 1
    widget(app.button, 'Back to calendar').click().run()
    assert app.session_state['workspace_section'] == 'Training'
    assert widget(app.button, 'View plan')
    for _ in range(3):
        widget(app.button, 'Next week').click().run()
        assert not app.exception and not app.error
    widget(app.button, 'Adjust week').click().run()
    assert app.session_state['workspace_section'] == 'Plan'
    widget(app.selectbox, 'Runs this week').set_value(1)
    widget(app.button, 'Preview week changes').click().run()
    assert not app.exception and not app.error
    widget(app.button, 'Accept plan and add to calendar').click().run()
    assert not app.exception and not app.error


def test_commitment_step_can_skip_occurrence_and_remove_series(ui_engine):
    from garmin_training.calendar_request_service import list_workout_requests
    from garmin_training.training_profile import get_training_profile

    start = week_start_for(date.today()) + timedelta(days=7)
    app = AppTest.from_file(APP_PATH, default_timeout=45)
    app.session_state['training_week'] = start
    app.session_state['workspace_section'] = 'Plan'
    app.run()
    widget(app.button, 'Create plan').click().run()
    widget(app.button, 'Continue to weekly schedule').click().run()
    widget(app.button, 'Continue to commitments').click().run()
    widget(app.text_input, 'Other activity name').set_value('Friday dance')
    widget(app.checkbox, 'Repeat weekly during this plan').check()
    widget(app.button, 'Save commitment').click().run()
    assert not app.exception and not app.error
    assert widget(app.button, 'Remove series')
    widget(app.button, 'Skip this date').click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        assert list_workout_requests(session, start) == []
        assert len(get_training_profile(session).profile.commitments) == 1
    widget(app.button, 'Remove series').click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        assert get_training_profile(session).profile.commitments == ()


def test_commitment_step_adds_typed_recurring_run(ui_engine):
    from garmin_training.calendar_request_service import list_workout_requests
    from garmin_training.training_profile import get_training_profile

    start = week_start_for(date.today()) + timedelta(days=7)
    app = AppTest.from_file(APP_PATH, default_timeout=45)
    app.session_state['training_week'] = start
    app.session_state['workspace_section'] = 'Plan'
    app.run()
    widget(app.button, 'Create plan').click().run()
    widget(app.button, 'Continue to weekly schedule').click().run()
    widget(app.button, 'Continue to commitments').click().run()
    choices = widget(app.selectbox, 'Commitment type')
    assert set(choices.options) == {'Other activity', 'Run', 'Strength', 'HYROX'}
    choices.set_value('run').run()
    widget(app.selectbox, 'Run type').set_value('long')
    widget(app.number_input, 'Distance in km (optional)').set_value(8.0)
    widget(app.checkbox, 'Repeat weekly during this plan').check()
    widget(app.button, 'Save commitment').click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        template = get_training_profile(session).profile.commitments[0]
        assert template.name == 'Long run'
        assert template.workout.activity_type == 'run'
        assert template.workout.subtype == 'long'
        assert template.workout.distance_km == 8
        request = list_workout_requests(session, start)[0]
        assert request.workout == template.workout


def test_guided_workspace_shows_progress_and_compact_review(ui_engine):
    start = week_start_for(date.today()) + timedelta(days=7)
    app = AppTest.from_file(APP_PATH, default_timeout=45)
    app.session_state['training_week'] = start
    app.session_state['workspace_section'] = 'Plan'
    app.run()
    assert any('Build a plan around your real schedule' in item.value for item in app.markdown)
    widget(app.button, 'Create plan').click().run()
    assert any('Starting point' in item.value and 'Weekly schedule' in item.value for item in app.markdown)
    assert not any(item.label == 'Recent average running km/week (optional)' for item in app.number_input)
    start_picker = widget(app.date_input, 'Plan starts on')
    start_picker.set_value(start + timedelta(days=2)).run()
    assert app.session_state['plan_start_on'] == start + timedelta(days=2)
    assert widget(app.button, 'Continue to weekly schedule').disabled
    assert any('Choose a Monday' in item.value for item in app.warning)
    start_picker.set_value(start).run()
    assert not widget(app.button, 'Continue to weekly schedule').disabled
    assert widget(app.button, 'Edit profile')
    widget(app.button, 'Continue to weekly schedule').click().run()
    widget(app.button, 'Continue to commitments').click().run()
    widget(app.button, 'Build plan preview').click().run()
    assert not app.exception and not app.error
    assert any('Review the complete four-week plan' in item.value for item in app.subheader)
    weeks = widget(app.radio, 'Plan week')
    assert len(weeks.options) == 4
    assert weeks.options == ['Week 1', 'Week 2', 'Week 3', 'Week 4']
    assert any('distance unknown' in item.value for item in app.caption)
    weeks.set_value(3).run()
    assert any(item.value.startswith('Week 4') for item in app.subheader)
    assert widget(app.button, 'Edit commitments')
    assert widget(app.button, 'Rebuild preview')


def test_starting_point_links_to_single_profile_editor_and_resumes(ui_engine):
    start = week_start_for(date.today()) + timedelta(days=7)
    app = AppTest.from_file(APP_PATH, default_timeout=45)
    app.session_state['training_week'] = start
    app.session_state['workspace_section'] = 'Plan'
    app.run()
    widget(app.button, 'Create plan').click().run()
    widget(app.button, 'Edit profile').click().run()
    assert app.session_state['workspace_section'] == 'Profile'
    assert widget(app.button, 'Edit baseline and commitments')
    assert app.session_state['plan_step'] == 0
    widget(app.segmented_control, 'Workspace').set_value('Plan').run()
    assert widget(app.button, 'Continue to weekly schedule')
