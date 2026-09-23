"""Browser-only harness for the real app, with synthetic temporary SQLite data.

Run with Streamlit for scripts/check_training_workspace.py. Never opens .env or
the application database, never writes personal notes, and rejects LLM calls.
"""

from datetime import date
from pathlib import Path
import runpy
import sys
import tempfile
from unittest.mock import patch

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


engine, directory = synthetic_database()
st.session_state.setdefault("training_week", date(2026, 9, 21))
st.sidebar.caption("Synthetic browser test only")
if st.sidebar.button("Reset synthetic test data"):
    synthetic_database.clear()
    for key in list(st.session_state):
        if key.startswith("training_") or key in {"synthetic_fail_move", "workspace_section"}:
            del st.session_state[key]
    st.rerun()
st.sidebar.checkbox("Simulate failed request move", key="synthetic_fail_move")
with (
    patch("garmin_training.db.create_db_engine", lambda: engine),
    patch("garmin_training.reports.OUTPUT", directory / "no_report.md"),
    patch("garmin_training.weekly_inputs.load_weekly_inputs",
          lambda: WeeklyInputs(date(2026, 9, 21), date(2026, 9, 27), "Synthetic notes", {})),
    patch("garmin_training.weekly_inputs.save_weekly_inputs", lambda value: directory / "synthetic_notes.md"),
    patch("garmin_training.planning.openai_client", no_llm),
    patch("garmin_training.agent.ask_agent", no_llm),
    patch("garmin_training.ui.calendar_editor.move_workout_request", test_move),
):
    runpy.run_path(str(ROOT / "streamlit_app.py"), run_name="__main__")
st.sidebar.caption(f"Test ready: fail_move={st.session_state.get('synthetic_fail_move', False)}")
