"""Thin Streamlit shell: training, plan, and profile for v1."""

import streamlit as st

from garmin_training.ui.plan import render_plan
from garmin_training.ui.state import initialize
from garmin_training.ui.training import render_training
from garmin_training.ui.setup import render_setup


WORKSPACES = ["Training", "Plan", "Profile"]

st.set_page_config(page_title="RunSage", layout="wide")
initialize()
st.title("RunSage")
if target := st.session_state.pop("workspace_target", None):
    st.session_state.workspace_section = target
    st.session_state.workspace_nav = target
st.session_state.setdefault("workspace_nav", st.session_state.workspace_section)
# Existing sessions or queued links can still point to a retired workspace.
if (st.session_state.workspace_section not in WORKSPACES
        or st.session_state.workspace_nav not in WORKSPACES):
    st.session_state.workspace_section = "Training"
    st.session_state.workspace_nav = "Training"


def select_workspace():
    st.session_state.workspace_section = st.session_state.get("workspace_nav", "Training")


section = st.segmented_control(
    "Workspace", WORKSPACES,
    key="workspace_nav", label_visibility="collapsed", on_change=select_workspace,
)
if section == "Training":
    render_training()
elif section == "Plan":
    render_plan()
else:
    render_setup()
