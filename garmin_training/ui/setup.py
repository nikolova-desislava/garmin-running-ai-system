"""Longer-lived goals and profile, separate from day-to-day scheduling."""

import streamlit as st
from garmin_training import db
from garmin_training.ui.goals import render_goals
from garmin_training.ui.training_profile import render_training_profile


def render_setup():
    st.header("Training setup")
    st.caption("Your saved background and recurring commitments are reused by Create plan in Training.")
    if message := st.session_state.pop('training_notice', None):
        st.success(message)
    factory = db.create_session_factory(db.create_db_engine())
    render_goals(factory)
    render_training_profile(factory, st.session_state.training_week)
