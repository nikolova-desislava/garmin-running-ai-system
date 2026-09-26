"""Training review actions through the real UI and synthetic persistence."""
import json
from datetime import timedelta

from sqlalchemy.orm import Session

from garmin_training import planning
from garmin_training.calendar_request_service import create_workout_request, list_workout_requests
from garmin_training.planning_lifecycle import accepted_version, get_active_plan, get_plan_version
from test_planning_ui import ui_engine, start_app, widget
from test_planner_output import fake_api
from test_scheduling_workflow import workout_on, targeted_api
from test_planning_lifecycle import sample_plan
from test_calendar_planning import MONDAY


def configure(monkeypatch, tmp_path):
    monkeypatch.setattr(planning, 'plan_output_path', lambda start, end, suffix='': tmp_path / f'plan{suffix}.md')
    monkeypatch.setattr(planning, 'load_planning_context', lambda: 'Synthetic context')
    monkeypatch.setattr(planning, 'format_workout_menu', lambda: 'Synthetic workouts')
    monkeypatch.setattr(planning, 'format_exercise_selection_guide', lambda: 'Synthetic preferences')


def test_generate_revise_whole_draft_without_accepting(ui_engine, feedback_clock, monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path)
    changed = sample_plan()
    changed['sessions'] = [workout_on(5)]
    api = fake_api(monkeypatch, [json.dumps(sample_plan()), json.dumps(changed)])
    app = start_app(select_accepted=False)
    widget(app.button, 'Generate plan').click().run()
    assert not app.exception and not app.error
    assert widget(app.button, 'Accept draft')
    widget(app.text_area, 'Changes to draft week').set_value('Move the run to Saturday')
    widget(app.button, 'Revise whole week').click().run()
    assert not app.exception and not app.error
    assert len(api.calls) == 2
    assert any('previous draft v2' in c.value for c in app.caption)
    with Session(ui_engine) as session:
        current = accepted_version(get_active_plan(session))
        assert current.version_number == 1
        revised = next(v for v in current.training_plan.versions if v.status == 'draft')
        assert revised.version_number == 3 and revised.sessions[0].scheduled_date == MONDAY + timedelta(days=5)
        revised_id = revised.id
    widget(app.button, 'Discard draft').click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        assert get_plan_version(session, revised_id).status == 'superseded'
        assert accepted_version(get_active_plan(session)).version_number == 1


def test_selected_accepted_session_revision_has_review_actions(ui_engine, feedback_clock, monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path)
    targeted_api(monkeypatch, workout_on(0, duration_min=20))
    app = start_app()
    assert not any(b.label == 'Generate revision' for b in app.button)
    widget(app.text_area, 'Session change').set_value('Shorten this run')
    widget(app.button, 'Revise this session').click().run()
    assert not app.exception and not app.error
    assert any('Targeted session revision' in i.value for i in app.info)
    assert not any(b.label == 'Revise whole week' for b in app.button)
    widget(app.button, 'Accept draft').click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        current = accepted_version(get_active_plan(session))
        assert current.sessions[0].planned_duration_min == 20
        assert current.sessions[0].supersedes_session_id is not None


def test_clear_requires_confirmation_and_preserves_fixed_inputs_on_reload(ui_engine, feedback_clock):
    with Session(ui_engine) as session:
        request = create_workout_request(session, {'week_start': MONDAY, 'request_date': MONDAY + timedelta(days=1),
                                                 'workout': {'activity_type': 'dance'}})
        request_id = request.id
        session.commit()
    app = start_app(select_accepted=False)
    assert widget(app.button, 'Clear accepted plan').disabled
    widget(app.checkbox, 'I confirm clearing the accepted generated plan for this week').check().run()
    assert not widget(app.button, 'Clear accepted plan').disabled
    widget(app.button, 'Clear accepted plan').click().run()
    assert not app.exception and not app.error
    app.run()
    assert widget(app.button, 'Clear accepted plan').disabled
    with Session(ui_engine) as session:
        current = accepted_version(get_active_plan(session))
        assert current.sessions == [] and current.version_number == 2
        assert [r.id for r in list_workout_requests(session, MONDAY)] == [request_id]
