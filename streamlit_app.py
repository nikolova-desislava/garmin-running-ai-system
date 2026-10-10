"""Thin Streamlit shell: calendar, plan, insights, and profile."""

import streamlit as st

from garmin_training.ui.insights import render_insights
from garmin_training.ui.plan import render_plan
from garmin_training.ui.state import initialize
from garmin_training.ui.training import render_training
from garmin_training.ui.setup import render_setup


st.set_page_config(page_title="RunSage", layout="wide")
initialize()
if st.session_state.workspace_section == "Assistant":
    st.session_state.workspace_section = "Training"
    st.session_state.workspace_nav = "Training"
st.title("RunSage")
if target := st.session_state.pop("workspace_target", None):
    st.session_state.workspace_section = target
    st.session_state.workspace_nav = target
st.session_state.setdefault("workspace_nav", st.session_state.workspace_section)


def select_workspace():
    st.session_state.workspace_section = st.session_state.get("workspace_nav", "Training")


section = st.segmented_control(
    "Workspace", ["Training", "Plan", "Insights", "Profile"],
    key="workspace_nav", label_visibility="collapsed", on_change=select_workspace,
)
if section == "Training":
    render_training()
elif section == "Plan":
    render_plan()
elif section == "Insights":
    render_insights()
else:
    render_setup()
