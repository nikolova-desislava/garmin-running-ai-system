"""Thin Streamlit shell: Training, Insights, and Assistant."""

import streamlit as st

from garmin_training.ui.assistant import render_assistant
from garmin_training.ui.insights import render_insights
from garmin_training.ui.state import initialize
from garmin_training.ui.training import render_training


st.set_page_config(page_title="Garmin Training Dashboard", layout="wide")
initialize()
st.title("Garmin Training Dashboard")
training, insights, assistant = st.tabs(
    ["Training", "Insights", "Assistant"], key="workspace_section", on_change="rerun",
)
# Training is first: the tested calendar wrapper needs a visible initial mount.
if training.open:
    with training:
        render_training()
if insights.open:
    with insights:
        render_insights()
if assistant.open:
    with assistant:
        render_assistant()
