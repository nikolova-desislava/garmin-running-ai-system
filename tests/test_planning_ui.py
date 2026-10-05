from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from streamlit.testing.v1 import AppTest
import streamlit as st

from garmin_training.db.base import Base
from garmin_training.db.models import (
    CalendarWorkoutRequest,
    PlanVersion,
    RevisionRequest,
    SessionOutcome,
    TrainingGoal,
    TrainingOutlookRevisionRecord,
)
from garmin_training.planning_lifecycle import accept_plan_version, accepted_version, create_plan_draft, get_active_plan
from garmin_training.training_profile import save_training_profile
from garmin_training.training_feedback import record_session_outcome
from garmin_training.weekly_inputs import WeeklyInputs
from garmin_training.weekly_targets import WeeklyTargets, get_weekly_targets, save_weekly_targets
from test_planning_lifecycle import sample_plan


APP_PATH = Path(__file__).resolve().parents[1] / "streamlit_app.py"


@pytest.fixture
def ui_engine(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'ui.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        draft = create_plan_draft(session, sample_plan(), rendered_markdown="# Test plan")
        accept_plan_version(session, draft.id)
        session.commit()
    monkeypatch.setattr("garmin_training.db.create_db_engine", lambda: engine)
    monkeypatch.setattr("garmin_training.reports.OUTPUT", tmp_path / "report.md")
    monkeypatch.setattr(
        "garmin_training.weekly_inputs.load_weekly_inputs",
        lambda: WeeklyInputs(date(2026, 9, 21), date(2026, 9, 27), "Test inputs", {}),
    )
    def unexpected_llm_call():
        pytest.fail("Saving feedback and moving workouts must not call the LLM")
    monkeypatch.setattr("garmin_training.planning.openai_client", unexpected_llm_call)
    monkeypatch.setattr("garmin_training.ui.calendar_editor.calendar",
                        lambda **kwargs: st.session_state.pop("test_calendar_payload", {}))
    yield engine
    engine.dispose()


def widget(elements, label):
    return next(item for item in elements if item.label == label)


def start_app(*, select_accepted=True, section='Training'):
    app = AppTest.from_file(APP_PATH, default_timeout=20)
    app.session_state["training_week"] = date(2026, 9, 21)
    app.session_state["workspace_section"] = section
    app.run()
    assert not app.exception
    if select_accepted:
        from garmin_training import db
        with Session(db.create_db_engine()) as session:
            current = accepted_version(get_active_plan(session))
            identity = current.sessions[0].id
        click_card(app, identity)
    return app


def start_setup_app(*, select_accepted=False):
    return start_app(select_accepted=select_accepted, section='Training setup')


def click_card(app, identity):
    app.session_state["test_calendar_payload"] = {
        "callback": "eventClick", "eventClick": {"event": {"id": str(identity), "allDay": True}}}
    app.run()
    assert not app.exception


def click_day(app, day):
    app.session_state["test_calendar_payload"] = {
        "callback": "dateClick", "dateClick": {"allDay": True, "date": f"{day}T00:00:00.000Z"}}
    app.run()
    assert not app.exception


def test_accepted_plan_renders_after_database_session_closes(ui_engine):
    app = start_app()
    assert any(item.value == "Current plan · v1" for item in app.subheader)
    assert widget(app.segmented_control, "Outcome").options == ["Completed", "Changed", "Skipped"]
    assert widget(app.segmented_control, "How did it feel?").value is None
    assert not any(item.label == "Actual duration (minutes)" for item in app.number_input)
    assert not any(item.label in {"Perceived exertion (RPE)", "Perceived intensity"} for item in app.selectbox)
    assert widget(app.segmented_control, "Recovery").value is None
    assert not app.slider
    assert not app.pills
    # Selecting a feeling alone must not save feedback or create a revision.
    widget(app.segmented_control, "How did it feel?").set_value("neutral").run()
    with Session(ui_engine) as session:
        assert session.scalar(select(func.count()).select_from(SessionOutcome)) == 0
    widget(app.button, "Save feedback").click().run()
    assert not app.exception
    assert any("Feedback saved" in item.value for item in app.success)
    with Session(ui_engine) as session:
        outcome = session.scalar(select(SessionOutcome))
        assert outcome.status == "completed" and outcome.feeling == "neutral"
        assert outcome.actual_duration_min is outcome.perceived_exertion is None
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 1
        assert session.scalar(select(func.count()).select_from(RevisionRequest)) == 0


def test_weak_feedback_persists_and_edit_clears_reasons(ui_engine):
    app = start_app()
    widget(app.segmented_control, "How did it feel?").set_value("weak").run()
    app.pills[0].set_value(["sore_muscles", "pace_too_hard"]).run()
    widget(app.text_area, "Workout note (optional)").input("Hills felt difficult").run()
    widget(app.button, "Save feedback").click().run()
    assert not app.exception
    # A fresh app instance verifies database persistence, not just widget state.
    app = start_app()
    assert widget(app.segmented_control, "How did it feel?").value == "weak"
    assert app.pills[0].value == ["sore_muscles", "pace_too_hard"]
    assert widget(app.text_area, "Workout note (optional)").value == "Hills felt difficult"
    widget(app.segmented_control, "How did it feel?").set_value("strong").run()
    assert not app.pills
    widget(app.button, "Save feedback").click().run()
    assert not app.exception
    with Session(ui_engine) as session:
        outcome = session.scalar(select(SessionOutcome))
        assert outcome.feeling == "strong" and outcome.weak_reasons == []
        assert outcome.notes == "Hills felt difficult"
        assert session.scalar(select(func.count()).select_from(SessionOutcome)) == 1


def test_simplified_feedback_preserves_previously_recorded_metrics(ui_engine):
    with Session(ui_engine) as session:
        current = accepted_version(get_active_plan(session))
        record_session_outcome(
            session, current.sessions[0].id, status="modified", actual_date=date(2026, 9, 22),
            actual_duration_min=22, perceived_intensity="hard", perceived_exertion=7,
            replacement_description="Shorter route", change_reason="Limited time", notes="Existing note",
        )
        session.commit()
    app = start_app()
    widget(app.segmented_control, "How did it feel?").set_value("weak").run()
    widget(app.button, "Save feedback").click().run()
    assert not app.exception
    with Session(ui_engine) as session:
        outcome = session.scalar(select(SessionOutcome))
        assert outcome.actual_duration_min == 22 and outcome.perceived_exertion == 7
        assert outcome.actual_date == date(2026, 9, 22) and outcome.perceived_intensity == "hard"
        assert outcome.replacement_description == "Shorter route" and outcome.change_reason == "Limited time"
        assert outcome.notes == "Existing note" and outcome.feeling == "weak"
        assert outcome.weak_reasons == []


def test_changed_and_skipped_show_only_relevant_questions(ui_engine):
    app = start_app()
    widget(app.segmented_control, "Outcome").set_value("modified").run()
    widget(app.text_input, "What changed? (optional)").input("Shortened the run").run()
    widget(app.segmented_control, "How did it feel?").set_value("weak").run()
    app.pills[0].set_value(["low_energy", "other"]).run()
    widget(app.button, "Save feedback").click().run()
    with Session(ui_engine) as session:
        outcome = session.scalar(select(SessionOutcome))
        assert outcome.status == "modified" and outcome.replacement_description == "Shortened the run"
    widget(app.segmented_control, "Outcome").set_value("skipped").run()
    assert not app.pills
    assert not any(item.label == "How did it feel?" for item in app.segmented_control)
    assert not any(item.label == "What changed? (optional)" for item in app.text_input)
    widget(app.text_input, "Why did you skip it? (optional)").input("Work conflict").run()
    widget(app.button, "Save feedback").click().run()
    assert not app.exception
    with Session(ui_engine) as session:
        outcome = session.scalar(select(SessionOutcome))
        assert outcome.status == "skipped" and outcome.change_reason == "Work conflict"
        assert outcome.feeling is None and outcome.weak_reasons == []
        assert outcome.actual_date is outcome.actual_duration_min is outcome.perceived_exertion is None
        assert outcome.replacement_description is None


def test_separate_move_action_keeps_version_history(ui_engine, feedback_clock):
    app = start_app()
    widget(app.date_input, "Move to date").set_value(date(2026, 9, 22))
    widget(app.button, "Move workout").click().run()
    assert not app.exception
    with Session(ui_engine) as session:
        versions = session.scalars(select(PlanVersion).order_by(PlanVersion.version_number)).all()
        assert [version.status for version in versions] == ["superseded", "accepted"]
        assert versions[0].sessions[0].scheduled_date == date(2026, 9, 21)
        assert versions[1].sessions[0].scheduled_date == date(2026, 9, 22)
        outcome = session.scalar(select(SessionOutcome))
        assert outcome.status == "moved" and outcome.feeling is None
        assert outcome.actual_date is outcome.actual_duration_min is outcome.perceived_exertion is None
        moved_id = versions[1].sessions[0].id
    click_card(app, moved_id)
    widget(app.segmented_control, "How did it feel?").set_value("strong").run()
    widget(app.button, "Save feedback").click().run()
    assert not app.exception
    with Session(ui_engine) as session:
        outcome = session.scalar(select(SessionOutcome).where(SessionOutcome.status == 'completed'))
        assert outcome.status == "completed" and outcome.feeling == "strong"
        assert outcome.actual_date == date(2026, 9, 22)
        assert session.scalar(select(func.count()).select_from(SessionOutcome)) == 2


def test_weekly_target_editor_saves_reloads_and_switches_weeks(ui_engine):
    app = start_app()
    widget(app.date_input, "Week").set_value(date(2026, 9, 23)).run()
    assert widget(app.selectbox, "Run days").value == "Auto"
    widget(app.selectbox, "Run days").select(3)
    widget(app.selectbox, "Strength / HYROX days").select(2)
    widget(app.selectbox, "Dance days").select(0)
    widget(app.selectbox, "Rest/Recovery days").select(2)
    widget(app.button, "Save weekly targets").click().run()
    assert not app.exception
    assert any("Weekly targets saved" in item.value for item in app.success)
    with Session(ui_engine) as session:
        saved = get_weekly_targets(session, date(2026, 9, 21))
        assert (saved.run_days, saved.strength_days, saved.dance_days, saved.recovery_days) == (3, 2, 0, 2)
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 1
        assert session.scalar(select(func.count()).select_from(RevisionRequest)) == 0
    app = start_app()
    widget(app.date_input, "Week").set_value(date(2026, 9, 21)).run()
    assert widget(app.selectbox, "Run days").value == 3
    assert widget(app.selectbox, "Dance days").value == 0
    widget(app.date_input, "Week").set_value(date(2026, 9, 28)).run()
    assert widget(app.selectbox, "Run days").value == "Auto"
    widget(app.date_input, "Week").set_value(date(2026, 9, 21)).run()
    widget(app.selectbox, "Run days").select("Auto")
    widget(app.button, "Save weekly targets").click().run()
    with Session(ui_engine) as session:
        assert get_weekly_targets(session, date(2026, 9, 21)).run_days is None


def test_weekly_target_editor_rejects_conflict_without_saving(ui_engine):
    app = start_app()
    widget(app.date_input, "Week").set_value(date(2026, 9, 21)).run()
    widget(app.selectbox, "Run days").select(6)
    widget(app.selectbox, "Rest/Recovery days").select(2)
    widget(app.button, "Save weekly targets").click().run()
    assert not app.exception
    assert any("Run days and recovery days cannot exceed 7" in item.value for item in app.error)
    with Session(ui_engine) as session:
        assert get_weekly_targets(session, date(2026, 9, 21)).run_days is None


def test_four_week_running_outlook_is_created_and_visible_without_an_llm_call(ui_engine):
    start = date(2026, 10, 5)
    with Session(ui_engine) as session:
        save_training_profile(session, {
            "mileage": {"average_km_per_week": 24.0, "period_end": "2026-10-03"},
            "recent_run_frequency": {"runs_per_week": 3, "period_end": "2026-10-03"},
            "longest_run": {"distance_km": 10.0, "performed_on": "2026-09-28"},
            "running_benchmark": {
                "distance": "5k", "elapsed_seconds": 1500,
                "kind": "actual", "as_of": "2026-10-01",
            },
            "legacy_preferences_reviewed": True,
        }, expected_revision=0, as_of=date(2026, 10, 4))
        for offset in range(4):
            save_weekly_targets(session, WeeklyTargets(
                week_start=start + timedelta(days=offset * 7),
                run_days=3,
                strength_days=0,
                dance_days=0,
                recovery_days=0,
            ))
        session.commit()

    app = start_app(select_accepted=False)
    widget(app.date_input, "Week").set_value(start).run()
    widget(app.button, "Create outlook from selected week").click().run()

    assert not app.exception and not app.error
    assert any("Four-week running outlook v1 saved" in item.value for item in app.success)
    assert any("All four weeks contain detailed running workouts" in item.value for item in app.caption)
    assert any("Tempo is below the estimated" in item.value for item in app.caption)
    assert any(
        {"Pace target", "Effort check"} <= set(item.value.columns)
        for item in app.dataframe
    )
    assert any("Week 4:" in item.label and "Provisional" in item.label for item in app.expander)
    with Session(ui_engine) as session:
        row = session.scalar(select(TrainingOutlookRevisionRecord))
        assert row is not None and row.start_date == start and row.status == "current"


def test_calendar_request_editor_saves_and_validator_reads_the_week(ui_engine):
    app = start_app(select_accepted=False)
    click_day(app, "2026-09-24")
    widget(app.number_input, "Distance in km (optional)").set_value(6.0)
    widget(app.button, "Save workout").click().run()
    assert not app.exception
    assert any("Saved workout" in item.value for item in app.success)
    with Session(ui_engine) as session:
        request = session.query(CalendarWorkoutRequest).one()
        assert request.week_start == date(2026, 9, 21)
        assert request.request_date == date(2026, 9, 24)
        assert request.activity_type == "run" and request.distance_km == 6
        request_id = request.id
    app = start_app(select_accepted=False)
    click_card(app, request_id)
    assert widget(app.number_input, "Distance in km (optional)").value == 6.0
    progress = next(item.value for item in app.dataframe if "Accounted days" in item.value.columns)
    assert progress.loc[progress.Activity == "Run", "Accounted days"].iloc[0] == 1


def test_goal_editor_adds_unknown_focus_goal_without_plan_side_effects(ui_engine):
    app = start_setup_app()
    widget(app.text_input, "Goal title").input("Explore a future sport")
    widget(app.text_input, "Focus key").input("future.sport_outcome")
    widget(app.button, "Add goal").click().run()
    assert not app.exception
    assert any("Goal added" in item.value for item in app.success)
    with Session(ui_engine) as session:
        goal = session.query(TrainingGoal).one()
        assert goal.title == "Explore a future sport"
        assert goal.focus_key == "future.sport_outcome"
        assert goal.priority == 1 and goal.revision == 1
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 1
        assert session.scalar(select(func.count()).select_from(RevisionRequest)) == 0
