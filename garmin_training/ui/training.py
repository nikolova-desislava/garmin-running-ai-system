"""One week, one visual calendar, and contextual training actions."""

from datetime import date, timedelta

import streamlit as st
from pydantic import ValidationError

from garmin_training import db
from garmin_training.training_workspace import load_training_week
from garmin_training.ui.calendar_editor import render_calendar, render_details
from garmin_training.ui.feedback import render_recovery_checkin_form
from garmin_training.ui.plan_review import render_notes, render_plan_review
from garmin_training.ui.state import initialize, navigate, refresh
from garmin_training.weekly_targets import TARGET_LABELS, WeeklyTargets, save_weekly_targets


def render_navigation():
    week = st.session_state.training_week
    previous, picker, today, following = st.columns([1, 3, 1, 1])
    previous.button("Previous week", on_click=navigate, args=(week - timedelta(days=7),))
    key = f"training_week_picker_{week}"
    picker.date_input("Week", value=week, format="YYYY-MM-DD", key=key,
                      on_change=lambda: navigate(st.session_state[key]))
    today.button("Today", on_click=navigate, args=(date.today(),))
    following.button("Next week", on_click=navigate, args=(week + timedelta(days=7),))
    st.subheader(f"{week:%d %b} – {week + timedelta(days=6):%d %b %Y}")


def render_targets(view, session_factory):
    saved = view.targets
    summary = []
    for field, label in TARGET_LABELS.items():
        value = getattr(saved, field)
        summary.append(f"{label}: {'Auto' if value is None else value}")
    st.write(" · ".join(summary))
    with st.expander("Edit weekly targets"):
        st.caption("Count distinct activity days. Auto leaves a target open; 0 means none.")
        with st.form(f"weekly_targets_{view.week_start}"):
            values = {}
            for column, (field, label) in zip(st.columns(4), TARGET_LABELS.items()):
                value = getattr(saved, field)
                options = ["Auto", *range(8)]
                selected = column.selectbox(label, options, index=options.index("Auto" if value is None else value),
                                            key=f"target_{view.week_start}_{field}")
                values[field] = None if selected == "Auto" else selected
            submitted = st.form_submit_button("Save weekly targets")
        if submitted:
            try:
                targets = WeeklyTargets(week_start=view.week_start, **values)
                with session_factory.begin() as session:
                    save_weekly_targets(session, targets)
            except ValidationError as error:
                for detail in error.errors():
                    st.error(detail["msg"].removeprefix("Value error, "))
            except Exception as error:
                st.error(f"Could not save weekly targets: {error}")
            else:
                refresh(f"Weekly targets saved for {view.week_start}.")


def render_validation(result):
    parts = []
    for kind, progress in result.progress.items():
        label = "Strength/HYROX" if kind == "strength" else kind.title()
        target = "Auto" if progress.target is None else progress.target
        parts.append(f"{label}: {progress.accounted_days}/{target}")
    st.write(" · ".join(parts))
    if result.feasible:
        st.caption("The saved requests and targets fit the available dates under the current counting rules.")
    else:
        st.warning(f"{len(result.conflicts)} issue(s) to review in this week.")
    with st.expander("Weekly progress and conflicts", expanded=not result.feasible):
        st.caption("Counts combine requested and performed dates. Accepted prescriptions without an outcome are not counted as performed. New capacity starts today; adding categories to occupied dates is not assumed.")
        rows = []
        for kind, p in result.progress.items():
            rows.append({"Activity": "Strength/HYROX" if kind == "strength" else kind.title(),
                         "Target": "Auto" if p.target is None else str(p.target),
                         "Requested days": len(p.requested_dates), "Performed days": len(p.performed_dates),
                         "Accounted days": p.accounted_days,
                         "Remaining": "Undecided" if p.remaining_days is None else str(p.remaining_days),
                         "Feasible range": "Resolve conflicts first" if p.feasible_min is None else f"{p.feasible_min}–{p.feasible_max}"})
        st.dataframe(rows, hide_index=True, width="stretch")
        for conflict in result.conflicts:
            dates = ", ".join(day.strftime("%a %d %b") for day in conflict.dates)
            st.warning(conflict.message + (f" Dates: {dates}." if dates else ""))
        if any(p.target is None for p in result.progress.values()):
            st.caption("Auto ranges describe what can fit; they do not choose a training target.")


def render_training():
    initialize()
    st.header("Training")
    render_navigation()
    if message := st.session_state.pop("training_notice", None):
        st.success(message)
    if error := st.session_state.pop("training_error", None):
        st.error(error)
    try:
        session_factory = db.create_session_factory(db.create_db_engine())
        with session_factory() as session:
            view = load_training_week(session, st.session_state.training_week, as_of=date.today())
    except Exception as error:
        st.error(f"Could not load training: {error}")
        return
    render_targets(view, session_factory)
    render_notes()
    if st.session_state.pop("training_open_draft", False):
        st.session_state.training_show_draft = True
    first, second, third = st.columns(3)
    visible = []
    if first.checkbox("Requested", value=True, key="training_show_requested"):
        visible.append("Requested")
    if second.checkbox("Accepted", value=True, key="training_show_accepted"):
        visible.append("Accepted")
    if third.checkbox("Draft preview", value=view.draft is not None, key="training_show_draft"):
        visible.append("Draft")
    st.caption("Requested, accepted, and draft cards are separate entries. Click an empty date to add a request.")
    grid, details = st.columns([3, 1.4])
    with grid:
        render_calendar(view, session_factory, visible)
    with details:
        render_details(view, session_factory)
    render_validation(view.validation)
    with st.expander("Recovery check-in (optional)"):
        render_recovery_checkin_form(session_factory)
    render_plan_review(view, session_factory)
