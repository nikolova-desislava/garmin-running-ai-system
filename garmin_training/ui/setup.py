"""Longer-lived goals and profile, with one clear editing home."""

import streamlit as st
from garmin_training import db
from garmin_training.ui.training_profile import render_training_profile


def render_setup():
    st.header("Profile")
    st.caption("Keep the small baseline used by planning and your recurring external commitments up to date.")
    if message := st.session_state.pop('training_notice', None):
        st.success(message)
    factory = db.create_session_factory(db.create_db_engine())
    render_training_profile(factory, st.session_state.training_week)
