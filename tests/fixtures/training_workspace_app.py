"""Browser-only harness for the real app, with synthetic temporary SQLite data.

Run with Streamlit for scripts/check_training_workspace.py. Never opens .env or
the application database, never writes personal notes, and rejects LLM calls.
"""

from datetime import date, datetime, timezone
from pathlib import Path
import runpy
import sys
import tempfile

import streamlit as st
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from garmin_training.calendar_request_service import create_workout_request, move_workout_request
from garmin_training.db.base import Base
from garmin_training.planning_lifecycle import accept_plan_version, create_plan_draft
from garmin_training.weekly_inputs import WeeklyInputs


@st.cache_resource
def synthetic_database():
    directory = Path(tempfile.mkdtemp(prefix="training_workspace_browser_"))
    engine = create_engine(f"sqlite:///{directory / 'synthetic.db'}")
    Base.metadata.create_all(engine)
    plan = {
        "week_start": "2026-09-21", "week_end": "2026-09-27", "focus": "Synthetic training",
        "main_risk": "Synthetic", "sessions": [{
            "day": "Monday", "date": "2026-09-21", "session": "Easy run", "template_id": "easy_run",
            "type": "run", "intensity": "easy", "duration_min": 30, "lower_body_load": "low_to_medium",
            "exercises": [], "run_format": "Easy effort", "purpose": "Synthetic", "fallback": "Synthetic",
        }], "load_check": {}, "risk_flags": {}, "adjustments": {}, "rationale": "Synthetic test only",
    }
    with Session(engine) as session:
        version = create_plan_draft(session, plan, rendered_markdown="# Synthetic accepted plan")
        accept_plan_version(session, version.id)
        for workout in [{"activity_type": "run", "subtype": "easy", "distance_km": 6},
                        {"activity_type": "dance", "duration_min": 60}]:
            create_workout_request(session, {"week_start": "2026-09-21", "request_date": "2026-09-24",
                                              "workout": workout})
        session.commit()
    return engine, directory


def no_llm(*args, **kwargs):
    raise AssertionError("Browser tests must not call an LLM")


def test_move(*args, **kwargs):
    result = move_workout_request(*args, **kwargs)
    if st.session_state.get("synthetic_fail_move"):
        raise ValueError("Synthetic move failure")
    return result


class SyntheticDate(date):
    @classmethod
    def today(cls):
        return date(2026, 9, 21)


engine, directory = synthetic_database()
st.session_state.setdefault("training_week", date(2026, 9, 21))
st.sidebar.caption("Synthetic browser test only")
if st.sidebar.button("Reset synthetic test data"):
    synthetic_database.clear()
    st.session_state.synthetic_reset_count = st.session_state.get('synthetic_reset_count', 0) + 1
    for key in list(st.session_state):
        if key.startswith(("training_", "profile_", "plan_", "workspace_", "assistant_")) or key == "synthetic_fail_move":
            del st.session_state[key]
    st.session_state.workspace_nav = "Training"
    st.rerun()
st.sidebar.caption(f"Test reset: {st.session_state.get('synthetic_reset_count', 0)}")
st.sidebar.checkbox("Simulate failed request move", key="synthetic_fail_move")
# This dedicated test server never restores production dependencies. Streamlit
# can overlap rerun threads; temporary patch contexts can otherwise restore the
# real database factory while another rerun is rendering.
from garmin_training import agent, db, manual_planning, planning, reports, weekly_inputs
from garmin_training import calendar_completion, planning_inputs, training_feedback
from garmin_training import planning_profile
from garmin_training.ui import accepted_editor, calendar_editor, feedback, training, plan_review, training_profile
from garmin_training import planning_assistant
from garmin_training.ui import assistant
from garmin_training.assistant_contracts import AssistantDecision, AssistantAnswer, AssistantSection, CandidateSelection


class BrowserAssistantModel:
    model_name = "synthetic-browser-assistant"
    usage = {}

    def decide(self, question, context, selected, history, memory):
        return AssistantDecision(action="explain_workout" if selected else "inspect_week")

    def answer(self, question, context, selected, evidence, history, **kwargs):
        action = kwargs["action"]
        response_type = "workout_explanation" if selected else "plan_audit"
        section_kind = "reasoning" if selected else "plan_facts"
        return AssistantAnswer(
            answer=f"Synthetic assistant explanation for {selected['name'] if selected else 'this week'}. Context: {context.context_kind}.",
            response_type=response_type,
            sections=(AssistantSection(kind=section_kind, heading="Synthetic details", content="Synthetic browser evidence."),),
        )

    def select(self, *args, **kwargs):
        return CandidateSelection(action="no_change", rationale="Synthetic browser test only.")


planning_assistant.OpenAIAssistantModel = BrowserAssistantModel

db.create_db_engine = lambda: engine
planning_profile.LEGACY_PROFILE_PATHS = ()
reports.OUTPUT = directory / "no_report.md"
weekly_inputs.load_weekly_inputs = lambda: WeeklyInputs(
    date(2026, 9, 21), date(2026, 9, 27), "Synthetic notes", {})
weekly_inputs.save_weekly_inputs = lambda value: directory / "synthetic_notes.md"
planning.openai_client = no_llm
agent.ask_agent = no_llm
calendar_editor.move_workout_request = test_move
accepted_editor.date = SyntheticDate
manual_planning.date = SyntheticDate


class CompletionDate(date):
    @classmethod
    def today(cls):
        return date(2026, 9, 24)


calendar_completion.date = CompletionDate
calendar_editor.date = CompletionDate
accepted_editor.date = CompletionDate
manual_planning.date = CompletionDate
feedback.date = CompletionDate
training.date = CompletionDate
plan_review.date = CompletionDate
planning_inputs.date = CompletionDate
training_feedback.date = CompletionDate
training_profile.date = CompletionDate
assistant.date = CompletionDate


class FeedbackDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        value = datetime(2026, 9, 24, 12, tzinfo=timezone.utc)
        return value.astimezone(tz) if tz else value.replace(tzinfo=None)


training_feedback.datetime = FeedbackDateTime
runpy.run_path(str(ROOT / "streamlit_app.py"), run_name="__main__")
st.sidebar.caption(f"Test ready: fail_move={st.session_state.get('synthetic_fail_move', False)}")
