"""Dedicated four-week planning workspace, separate from the calendar."""
import streamlit as st

from garmin_training import db
from garmin_training.ui.plan_workflow import render_plan_workflow
from garmin_training.ui.state import initialize


def render_plan():
    initialize()
    st.header("Plan")
    st.caption("Create, review and adjust your four-week training plan. Calendar work stays in Training.")
    if message := st.session_state.pop("training_notice", None):
        st.success(message)
    if error := st.session_state.pop("training_error", None):
        st.error(error)
    try:
        factory = db.create_session_factory(db.create_db_engine())
        render_plan_workflow(factory, st.session_state.training_week)
    except Exception as error:
        st.error(f"Could not load plan: {error}")
