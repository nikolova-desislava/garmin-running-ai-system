"""Small, shared workspace navigation state. No domain writes."""

from datetime import date
import streamlit as st
from garmin_training.weekly_targets import week_start_for


def initialize():
    defaults = {"training_week": week_start_for(date.today()), "training_calendar_revision": 0,
                "training_editor_revision": 0, "training_editor": None}
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def open_editor(kind=None, *, identity=None, day=None, snapshot=None):
    st.session_state.training_editor = None if kind is None else {
        "kind": kind, "id": identity, "day": day, "snapshot": snapshot,
    }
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
