from datetime import date, timedelta
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from streamlit.testing.v1 import AppTest

from garmin_training.db.models import PlanVersion
from garmin_training.weekly_targets import week_start_for
from test_planning_ui import ui_engine, APP_PATH, widget  # noqa: F401


def test_guided_create_preview_accept_and_calendar_navigation(ui_engine):
    start = week_start_for(date.today()) + timedelta(days=7)
    app = AppTest.from_file(APP_PATH, default_timeout=45)
    app.session_state['training_week'] = start
    app.run()
    widget(app.button, 'Create plan').click().run()
    widget(app.button, 'Continue to weekly rhythm').click().run()
    assert not app.exception and not app.error
    assert widget(app.selectbox, 'Runs per week').value == 'Auto'
    widget(app.button, 'Continue to commitments').click().run()
    widget(app.text_input, 'Other activity name').set_value('Dance class')
    widget(app.selectbox, 'Activity intensity').set_value('hard')
    widget(app.button, 'Save commitment').click().run()
    widget(app.button, 'Build plan preview').click().run()
    assert not app.exception and not app.error
    assert any('Week 4' in exp.label for exp in app.expander)
    with Session(ui_engine) as session:
        before = session.scalar(select(func.count()).select_from(PlanVersion))
    widget(app.button, 'Accept plan and add to calendar').click().run()
    assert not app.exception and not app.error
    with Session(ui_engine) as session:
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == before + 4
    for _ in range(3):
        widget(app.button, 'Next week').click().run()
        assert not app.exception and not app.error
    assert any(exp.label == 'Change this week' for exp in app.expander)
    widget(app.selectbox, 'Runs this week').set_value(1)
    widget(app.button, 'Preview week changes').click().run()
    assert not app.exception and not app.error
    widget(app.button, 'Accept plan and add to calendar').click().run()
    assert not app.exception and not app.error
