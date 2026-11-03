from datetime import date
from types import SimpleNamespace

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from streamlit.testing.v1 import AppTest

from garmin_training.db.models import AssistantThread
from garmin_training.ui.assistant import _target_widget_key
from test_planning_ui import APP_PATH, ui_engine, widget  # noqa: F401


def test_assistant_target_widget_is_scoped_to_the_visible_week():
    base = {
        'context_kind': 'preview', 'context_id': 'preview-id',
        'source_fingerprint': 'same-preview-fingerprint',
    }
    first = SimpleNamespace(**base, week_start=date(2026, 11, 9))
    second = SimpleNamespace(**base, week_start=date(2026, 11, 16))

    assert _target_widget_key('plan_assistant', first) != _target_widget_key('plan_assistant', second)


def test_legacy_assistant_navigation_returns_to_training_without_model_or_thread(ui_engine):
    app = AppTest.from_file(APP_PATH, default_timeout=20)
    app.session_state["training_week"] = date(2026, 9, 21)
    app.session_state["workspace_section"] = "Assistant"
    app.session_state["workspace_nav"] = "Assistant"
    app.run()

    assert not app.exception and not app.error
    assert any(item.value == "Training" for item in app.header)
    assert "Assistant" not in widget(app.segmented_control, "Workspace").options
    with Session(ui_engine) as session:
        assert session.scalar(select(func.count()).select_from(AssistantThread)) == 0
def test_message_renders_repeated_intro_once_and_preserves_distinct_caution():
    def render_fixture():
        from garmin_training.ui.assistant import _render_message
        _render_message({
            'role': 'assistant', 'content': 'Use dumbbells; keep the same sets and reps.',
            'sections': [
                {'heading': 'Recommendation', 'content': 'Use dumbbells; keep the same sets and reps.'},
                {'heading': 'Watch for', 'content': 'Stop if the movement causes pain.'},
            ],
            'limitations': ['Stop if the movement causes pain.', 'This does not identify the cause of pain.'],
            'citations': [],
        }, {})
    app = AppTest.from_function(render_fixture).run()
    assert not app.exception
    assert [item.value for item in app.markdown].count('Use dumbbells. Keep the same sets and reps.') == 1
    assert any(item.value == 'Stop if the movement causes pain.' for item in app.markdown)
    assert [item.value for item in app.caption] == ['This does not identify the cause of pain.']


def test_workout_panel_keeps_prescription_visible_and_only_calls_model_on_submit(ui_engine, monkeypatch):
    from test_planning_ui import start_app
    from test_planning_assistant import FakeAssistantModel
    from garmin_training.assistant_contracts import AssistantDecision
    fake = FakeAssistantModel(AssistantDecision(action='explain_workout'))
    monkeypatch.setattr('garmin_training.planning_assistant.OpenAIAssistantModel', lambda: fake)
    app = start_app()
    assert not app.error and not app.exception
    assert app.session_state['workspace_section'] == 'Training'
    assert any('Training assistant' in item.value for item in app.markdown)
    assert fake.answer_calls == 0
    with Session(ui_engine) as session:
        assert session.scalar(select(func.count()).select_from(AssistantThread)) == 0
    assert not any(item.label in {'Show evidence', 'Check plan'} for item in app.button)
    assert not any(item.label == 'Saved planning reasons' for item in app.expander)
    widget(app.button, 'Explain this workout').click().run()
    assert not app.error and not app.exception
    assert fake.answer_calls == 0  # this legacy fixture has no recorded selection reason
    assert any('not recorded' in item.value for item in app.markdown)
    assert any(item.label == 'Why this plan?' for item in app.expander)
    app.chat_input[0].set_value('What about its scientific support?').run()
    assert not app.error and not app.exception
    assert fake.answer_calls == 1
    assert app.session_state['workspace_section'] == 'Training'


def test_preview_panel_changes_scope_on_week_switch_and_works_after_acceptance(ui_engine, monkeypatch):
    from datetime import timedelta
    from garmin_training.plan_workflow import build_plan_preview, PlanConfiguration
    from garmin_training.weekly_targets import week_start_for
    from test_planning_assistant import FakeAssistantModel
    from garmin_training.assistant_contracts import AssistantDecision
    selected_workouts = []

    class RecordingAssistantModel(FakeAssistantModel):
        def decide(self, question, context, selected, history, memory):
            selected_workouts.append(selected)
            return super().decide(question, context, selected, history, memory)

    fake = RecordingAssistantModel(AssistantDecision(action='inspect_week'))
    monkeypatch.setattr('garmin_training.planning_assistant.OpenAIAssistantModel', lambda: fake)
    start = week_start_for(date.today()) + timedelta(days=7)
    with Session(ui_engine) as session:
        preview = build_plan_preview(session, PlanConfiguration(start_date=start))
    app = AppTest.from_file(APP_PATH, default_timeout=45)
    app.session_state['workspace_section'] = 'Plan'
    app.session_state['workspace_nav'] = 'Plan'
    app.session_state['training_week'] = start
    app.session_state['plan_step'] = 3
    app.session_state['plan_preview'] = preview.model_dump(mode='json')
    app.run()
    assert not app.error and not app.exception
    assert fake.answer_calls == 0
    target = widget(app.selectbox, 'Ask about')
    target.set_value(target.options[1]).run()
    widget(app.button, 'Explain this workout').click().run()
    assert not app.error and not app.exception
    assert selected_workouts[-1] is not None
    assert date.fromisoformat(selected_workouts[-1]['date']) >= start
    assert len(app.chat_message) == 2
    widget(app.radio, 'Plan week').set_value(1).run()
    assert not app.error and not app.exception
    assert len(app.chat_message) == 0
    widget(app.button, 'Accept plan and add to calendar').click().run()
    assert not app.error and not app.exception
    assert any('Accepted plan' in item.value for item in app.caption)
    assert len(app.chat_message) == 0
