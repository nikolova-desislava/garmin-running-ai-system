from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from garmin_training.db.models import RecoveryCheckIn, SessionOutcome, PlanVersion
from garmin_training.planning_lifecycle import accepted_version, get_active_plan, create_plan_draft
from garmin_training.training_feedback import record_session_outcome
from test_planning_ui import ui_engine, start_app, widget, click_card
from test_training_workspace import drag, snapshot
from test_planning_lifecycle import sample_plan


def test_setup_is_separate_and_switching_tabs_keeps_week_and_records(ui_engine):
    before = snapshot(ui_engine)
    app = start_app(select_accepted=False)
    assert not any(item.label in {'Goal title', 'Focus key'} for item in app.text_input)
    assert not any(item.label == 'Edit baseline and commitments' for item in app.button)
    widget(app.segmented_control, 'Workspace').set_value('Profile').run()
    assert widget(app.button, 'Edit baseline and commitments')
    assert not any(item.label == 'Add goal' for item in app.button)
    assert not any(item.label == 'Generate week proposal' for item in app.button)
    widget(app.segmented_control, 'Workspace').set_value('Training').run()
    assert app.session_state['training_week'] == date(2026, 9, 21)
    assert not app.exception and snapshot(ui_engine) == before


def test_simple_recovery_saves_only_explicit_answers_without_changing_plan(ui_engine, feedback_clock):
    app = start_app(select_accepted=False)
    assert widget(app.button, 'Save recovery check-in').disabled
    assert not app.slider and not any('time' in item.label.lower() for item in app.number_input)
    widget(app.segmented_control, 'Recovery').set_value('low').run()
    widget(app.pills, 'Why low? (optional)').set_value(['poor_sleep', 'soreness']).run()
    widget(app.checkbox, 'Pain / injury concern').check().run()
    widget(app.text_area, 'Recovery note (optional)').set_value('Synthetic note')
    widget(app.button, 'Save recovery check-in').click().run()
    assert not app.error and not app.exception
    with Session(ui_engine) as session:
        row = session.scalars(select(RecoveryCheckIn)).one()
        assert row.feeling == 'low' and row.reasons == ['poor_sleep', 'soreness', 'injury']
        assert row.energy is row.available_time_min is None
        assert row.notes == 'Synthetic note'
        assert len(session.scalars(select(PlanVersion)).all()) == 1
    widget(app.segmented_control, 'Recovery').set_value('great').run()
    assert not app.pills
    widget(app.button, 'Save recovery check-in').click().run()
    with Session(ui_engine) as session:
        row = session.scalars(select(RecoveryCheckIn).where(RecoveryCheckIn.feeling == 'great')).one()
        assert row.reasons == ['injury']  # Pain concern remains accessible; stale low reasons are not saved.


def test_missed_workout_drag_persists_without_inheriting_skipped_state(ui_engine, feedback_clock, monkeypatch):
    class Thursday(date):
        @classmethod
        def today(cls):
            return date(2026, 9, 24)
    for module in ('manual_planning', 'planning_inputs', 'ui.calendar_editor', 'ui.accepted_editor', 'ui.feedback'):
        monkeypatch.setattr(f'garmin_training.{module}.date', Thursday)
    with Session(ui_engine) as session:
        old = accepted_version(get_active_plan(session))
        identity = old.sessions[0].id
        record_session_outcome(session, identity, status='skipped', notes='Missed Monday')
        session.commit()
    app = start_app(select_accepted=False)
    drag(app, identity, '2026-09-21', '2026-09-25')
    assert not app.error
    with Session(ui_engine) as session:
        current = accepted_version(get_active_plan(session))
        moved_id = current.sessions[0].id
        assert current.sessions[0].scheduled_date == date(2026, 9, 25)
        assert session.scalars(select(SessionOutcome)).one().status == 'skipped'
    click_card(app, moved_id)
    assert not any('Saved: Skipped' in item.value for item in app.caption)
    assert widget(app.button, 'Complete or update result').disabled  # Friday is still in the future.


def test_drag_rejects_completed_stale_and_proposed_workouts(ui_engine, feedback_clock):
    with Session(ui_engine) as session:
        old = accepted_version(get_active_plan(session))
        identity = old.sessions[0].id
        record_session_outcome(session, identity, status='completed')
        session.commit()
    before = snapshot(ui_engine)
    app = start_app(select_accepted=False)
    drag(app, identity, '2026-09-21', '2026-09-22')
    assert any('protected' in item.value for item in app.error)
    assert snapshot(ui_engine) == before


def test_stale_drag_callback_cannot_move_a_replaced_workout_again(ui_engine, feedback_clock):
    with Session(ui_engine) as session:
        identity = accepted_version(get_active_plan(session)).sessions[0].id
    app = start_app(select_accepted=False)
    drag(app, identity, '2026-09-21', '2026-09-23')
    assert not app.error
    before = snapshot(ui_engine)
    drag(app, identity, '2026-09-21', '2026-09-25')
    assert app.error and snapshot(ui_engine) == before
    with Session(ui_engine) as session:
        draft = create_plan_draft(session, sample_plan(), rendered_markdown='Synthetic draft')
        session.commit()
        proposed_id = draft.sessions[0].id
    before = snapshot(ui_engine)
    app.run()
    drag(app, proposed_id, '2026-09-21', '2026-09-22')
    assert any('Switch to Current week' in item.value for item in app.error)
    assert snapshot(ui_engine) == before
