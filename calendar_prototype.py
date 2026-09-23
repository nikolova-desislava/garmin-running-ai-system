"""Synthetic visual evaluation only: run with streamlit run calendar_prototype.py."""

from datetime import date, timedelta

import streamlit as st
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from streamlit_calendar import calendar

from garmin_training.calendar_component import calendar_action, calendar_event, calendar_options
from garmin_training.calendar_request_service import (
    create_workout_request, delete_workout_request, get_workout_request,
    list_workout_requests, move_workout_request, update_workout_request,
)
from garmin_training.db.models import CalendarWorkoutRequest as RequestRow


st.set_page_config(page_title="Workout calendar prototype", layout="wide")
EXAMPLE_WEEKS = {
    "Training week": date(2026, 9, 21),
    "Spring clock change": date(2026, 3, 23),
    "Autumn clock change": date(2026, 10, 19),
    "Year boundary": date(2026, 12, 28),
}


def monday(day):
    return day - timedelta(days=day.weekday())


def initialize():
    if "prototype_engine" in st.session_state:
        return
    engine = create_engine("sqlite:///:memory:", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    # Deliberately no application engine, .env, PostgreSQL, plan tables, or LLM.
    RequestRow.__table__.create(engine)
    with Session(engine) as session:
        for start in EXAMPLE_WEEKS.values():
            for offset, workout in [
                (1, {"activity_type": "strength", "subtype": "upper_body", "duration_min": 45}),
                (3, {"activity_type": "run", "subtype": "easy", "distance_km": 6}),
                (3, {"activity_type": "dance", "duration_min": 60}),
                (6, {"activity_type": "run", "subtype": "long", "distance_km": 12}),
            ]:
                create_workout_request(session, {"week_start": start, "request_date": start + timedelta(days=offset),
                                                  "workout": workout})
        session.commit()
    st.session_state.update(prototype_engine=engine, prototype_week=EXAMPLE_WEEKS["Training week"],
                            prototype_revision=0, editor_revision=0, editor_id=None,
                            editor_date=None, action_log=[])


def refresh_calendar():
    # Invalidate only after an action/navigation, not every Streamlit rerun.
    # This acknowledges the callback once and restores authoritative DB events.
    st.session_state.prototype_revision += 1
    st.rerun()


def open_editor(request_id=None, day=None):
    st.session_state.editor_id = request_id
    st.session_state.editor_date = day
    st.session_state.editor_revision += 1


def navigate(day):
    st.session_state.prototype_week = monday(day)
    open_editor()
    refresh_calendar()


def editor():
    if st.session_state.editor_date is None and st.session_state.editor_id is None:
        st.subheader("Workout details")
        st.write("Click a day to add a workout, or click a card to edit it.")
        return
    with Session(st.session_state.prototype_engine) as session:
        existing = get_workout_request(session, st.session_state.editor_id) if st.session_state.editor_id else None
    fields = existing.workout.model_dump() if existing else {}
    prefix = f"editor_{st.session_state.editor_revision}"
    st.subheader("Edit workout" if existing else "Add workout")
    st.caption(f"Selected date: {(existing.request_date if existing else st.session_state.editor_date).isoformat()}")
    kinds = ["run", "strength", "dance", "other"]
    kind = st.selectbox("Workout type", kinds, index=kinds.index(fields.get("activity_type", "run")),
                        format_func=str.title, key=f"{prefix}_type")
    if kind != fields.get("activity_type"):
        fields = {}
    with st.form(f"{prefix}_{kind}"):
        day = st.date_input("Workout date", value=existing.request_date if existing else st.session_state.editor_date,
                            format="YYYY-MM-DD")
        workout = {"activity_type": kind}
        if kind in {"run", "strength"}:
            subtypes = [None] + (["easy", "long", "intervals", "tempo"] if kind == "run" else
                                 ["upper_body", "lower_body", "hyrox", "full_body"])
            workout["subtype"] = st.selectbox("Workout style (optional)", subtypes,
                index=subtypes.index(fields.get("subtype")),
                format_func=lambda value: value.replace("_", " ").title() if value else "Let the planner decide")
        if kind == "run":
            workout["distance_km"] = st.number_input("Distance in km (optional)", min_value=0.1,
                value=fields.get("distance_km"), step=0.5)
        else:
            workout["duration_min"] = st.number_input("Duration in minutes (optional)", min_value=1.0,
                value=fields.get("duration_min"), step=5.0)
        if kind == "other":
            workout["description"] = st.text_input("Short description", value=fields.get("description", ""), max_chars=200)
        intensities = [None, "very_easy", "easy", "moderate", "hard", "variable"]
        workout["intensity"] = st.selectbox("Intensity (optional)", intensities,
            index=intensities.index(fields.get("intensity")),
            format_func=lambda value: value.replace("_", " ").title() if value else "Let the planner decide")
        save = st.form_submit_button("Save workout", type="primary")
    if save:
        try:
            with Session(st.session_state.prototype_engine) as session, session.begin():
                if existing:
                    update_workout_request(session, existing.id, workout)
                    move_workout_request(session, existing.id, day)
                else:
                    create_workout_request(session, {"week_start": monday(day), "request_date": day, "workout": workout})
            st.session_state.notice = f"Saved workout for {day.isoformat()}."
            navigate(day)
        except (ValueError, ValidationError) as error:
            st.error(str(error))
    if existing and st.button("Delete workout"):
        with Session(st.session_state.prototype_engine) as session, session.begin():
            delete_workout_request(session, existing.id)
        st.session_state.notice = "Deleted workout."
        open_editor()
        refresh_calendar()
    if st.button("Cancel"):
        open_editor()
        refresh_calendar()


def render_calendar():
    week = st.session_state.prototype_week
    previous, heading, following = st.columns([1, 4, 1])
    if previous.button("Previous week"):
        navigate(week - timedelta(days=7))
    heading.subheader(f"{week:%d %b} – {week + timedelta(days=6):%d %b %Y}")
    if following.button("Next week"):
        navigate(week + timedelta(days=7))
    if "notice" in st.session_state:
        st.info(st.session_state.notice)
    grid, detail = st.columns([3, 1])
    with grid:
        with Session(st.session_state.prototype_engine) as session:
            requests = list_workout_requests(session, week)
        payload = calendar(events=[calendar_event(item) for item in requests],
            options=calendar_options(week), callbacks=["dateClick", "eventClick", "eventChange"],
            license_key="", key=f"calendar_{week}_{st.session_state.prototype_revision}",
            custom_css=".fc-event { padding: 7px 5px; border-radius: 6px; cursor: pointer; } "
                       ".fc-event-title { white-space: normal; } .fc-daygrid-day { cursor: pointer; }")
        if payload:
            try:
                action = calendar_action(payload)
                if action:
                    st.session_state.action_log.append(payload)
                    if action.kind == "add":
                        open_editor(day=action.day)
                    elif action.kind == "edit":
                        open_editor(request_id=action.request_id)
                    else:
                        with Session(st.session_state.prototype_engine) as session, session.begin():
                            current = get_workout_request(session, action.request_id)
                            if current is None or current.request_date != action.old_day:
                                raise ValueError("The workout changed; the calendar has been reloaded.")
                            move_workout_request(session, action.request_id, action.day)
                            if st.session_state.get("prototype_fail_move", False):
                                raise ValueError("Simulated save failure: move rolled back.")
                        st.session_state.notice = f"Moved workout to {action.day.isoformat()}."
                        open_editor()
                    refresh_calendar()
            except (ValueError, KeyError, TypeError) as error:
                st.session_state.notice = str(error)
                refresh_calendar()
    with detail:
        editor()


initialize()
st.title("Workout calendar · prototype")
st.caption("Synthetic workouts only. Changes last for this browser session; refreshing the page resets the demo. No real plans or AI calls.")
planner, overview, diagnostics = st.tabs(["Calendar", "Overview", "Diagnostics"], key="prototype_tab", on_change="rerun")
if overview.open:
    with overview:
        st.subheader("Try planning a week")
        st.write("Open Calendar to add a workout by clicking a day, edit a card, or drag it to another date.")
        scenario = st.selectbox("Example week", list(EXAMPLE_WEEKS))
        if st.button("Load example week"):
            navigate(EXAMPLE_WEEKS[scenario])
        st.write("Green: running · Purple: strength · Orange: dance · Blue-grey: other")
if planner.open:
    with planner:
        render_calendar()
if diagnostics.open:
    with diagnostics:
        st.session_state.prototype_fail_move = st.checkbox("Simulate move failure",
            value=st.session_state.get("prototype_fail_move", False), key="fail_move")
        st.caption("Evaluation controls and callback payloads; not part of the eventual planner UI.")
        st.write(f"Processed calendar actions: {len(st.session_state.action_log)}")
        st.json(st.session_state.action_log[-5:])
        with Session(st.session_state.prototype_engine) as session:
            rows = list_workout_requests(session, st.session_state.prototype_week)
        st.json([item.model_dump(mode="json") for item in rows])
