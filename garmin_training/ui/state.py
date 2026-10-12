"""Small, shared workspace navigation state. No domain writes."""

from datetime import date
import streamlit as st
from garmin_training.weekly_targets import week_start_for


def initialize():
    defaults = {"training_week": week_start_for(date.today()), "training_calendar_revision": 0,
                "training_editor_revision": 0, "training_editor": None,
                "workspace_section": "Training"}
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def open_workspace(section, *, adjust_week=None, open_profile=False, start_plan=False):
    """Switch top-level workspace from a widget callback."""
    st.session_state.workspace_target = section
    if adjust_week is not None:
        st.session_state.plan_adjust_week = adjust_week
    if open_profile:
        st.session_state.profile_panel_open = True
    if start_plan:
        st.session_state.plan_step = 0
        st.session_state.pop("plan_preview", None)
        st.session_state.pop("plan_config", None)
        st.session_state.pop("plan_setup_source", None)


def open_editor(kind=None, *, identity=None, day=None, snapshot=None):
    st.session_state.training_editor = None if kind is None else {
        "kind": kind, "id": identity, "day": day, "snapshot": snapshot,
    }
    # Outcome details belong to the selected workout. Clear the reveal state
    # whenever selection changes or the dialog closes.
    st.session_state.pop("training_outcome_open", None)
    # A browser reset can fire a queued widget callback before the next script
    # run has restored defaults. Keep navigation safe in that narrow window.
    st.session_state.training_editor_revision = st.session_state.get("training_editor_revision", 0) + 1


def refresh(notice=None):
    if notice:
        st.session_state.training_notice = notice
    st.session_state.training_calendar_revision = st.session_state.get("training_calendar_revision", 0) + 1
    st.rerun()


def navigate(day):
    st.session_state.training_week = week_start_for(day)
    open_editor()
    st.session_state.training_calendar_revision = st.session_state.get("training_calendar_revision", 0) + 1
