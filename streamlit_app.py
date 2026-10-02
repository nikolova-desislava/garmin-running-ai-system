"""Thin Streamlit shell: Training, Insights, and Assistant."""

import streamlit as st

from garmin_training.ui.assistant import render_assistant
from garmin_training.ui.insights import render_insights
from garmin_training.ui.state import initialize
from garmin_training.ui.training import render_training
from garmin_training.ui.setup import render_setup


st.set_page_config(page_title="RunSage", layout="wide")
initialize()
st.title("RunSage")
training, setup, insights, assistant = st.tabs(
    ["Training", "Training setup", "Insights", "Assistant"], key="workspace_section", on_change="rerun",
)
# Training is first: the tested calendar wrapper needs a visible initial mount.
if training.open:
    with training:
        render_training()
if insights.open:
    with insights:
        render_insights()
if setup.open:
    with setup:
        render_setup()
if assistant.open:
    with assistant:
        render_assistant()
