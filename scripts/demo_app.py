"""Run with: streamlit run scripts/demo_app.py. No key, PostgreSQL or Garmin data needed."""
from datetime import date
from pathlib import Path
import os
import runpy
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ['ASSISTANT_LANGFUSE_ENABLED'] = 'false'

import streamlit as st
from garmin_training.demo import create_demo_workspace, OfflineDemoModel


@st.cache_resource
def workspace():
    folder = Path(tempfile.mkdtemp(prefix='runsage_demo_'))
    engine, factory, start = create_demo_workspace(folder / 'demo.sqlite')
    return engine, start, folder


engine, start, folder = workspace()
# Dedicated demo process: these replacements persist across Streamlit reruns,
# like the existing browser harness. They cannot reach production resources.
from garmin_training import db, planning, planning_assistant, planning_profile, weekly_inputs, agent
from garmin_training.ui import insights


def no_paid_calls(*args, **kwargs):
    raise ValueError('The offline demo does not make paid calls. Use the normal app for live AI.')


db.create_db_engine = lambda *args, **kwargs: engine
planning_assistant.OpenAIAssistantModel = OfflineDemoModel
planning_profile.LEGACY_PROFILE_PATHS = ()
planning.load_planning_context = lambda: 'Synthetic demo context only.'
planning.openai_client = no_paid_calls
agent.ask_agent = no_paid_calls
planning.plan_output_path = lambda start, end, suffix='': folder / f'plan_{start}_{end}{suffix}.md'
weekly_inputs.load_weekly_inputs = lambda: weekly_inputs.WeeklyInputs(date.today(), date.today(), 'Synthetic demo', {})


def save_demo_notes(value):
    path = folder / 'weekly_inputs.md'
    path.write_text(weekly_inputs.format_weekly_inputs(value))
    return path


weekly_inputs.save_weekly_inputs = save_demo_notes
insights.render_insights = lambda: st.info('Historical analytics are separate from this synthetic planner demo. No private reports are loaded.')
st.session_state.setdefault('training_week', start)
st.sidebar.info('Synthetic offline demo. No Garmin data, application database or paid model calls. Assistant responses are scripted.')
runpy.run_path(str(ROOT / 'streamlit_app.py'), run_name='__main__')
