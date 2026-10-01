"""One week, one visual calendar, and contextual training actions."""

from datetime import date, timedelta
from uuid import UUID

import streamlit as st
from pydantic import ValidationError

from garmin_training import db
from garmin_training.training_workspace import load_training_week
from garmin_training.ui.calendar_editor import render_calendar, render_details
from garmin_training.ui.feedback import render_recovery_checkin_form
from garmin_training.ui.goals import render_goals
from garmin_training.ui.training_profile import render_training_profile
from garmin_training.ui.plan_review import render_notes, render_plan_review
from garmin_training.ui.state import initialize, navigate, refresh
from garmin_training.weekly_targets import TARGET_LABELS, WeeklyTargets, save_weekly_targets
from garmin_training.weekly_validation import LABELS, describe_conflict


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
        label = LABELS[kind]
        target = "Auto" if progress.target is None else progress.target
        parts.append(f"{label}: {progress.accounted_days}/{target}")
    st.write(" · ".join(parts))
    if result.feasible:
        st.caption("The saved requests and targets fit the available dates under the current counting rules.")
    else:
        st.warning(f"{len(result.conflicts)} issue(s) to review in this week.")
    with st.expander("Weekly progress and conflicts", expanded=not result.feasible):
        st.caption("Counts combine fixed workout dates and completed dates. Workouts without recorded completion are not counted as performed. New capacity starts today.")
        rows = []
        for kind, p in result.progress.items():
            rows.append({"Activity": LABELS[kind],
                         "Target": "Auto" if p.target is None else str(p.target),
                         "Fixed days": len(p.requested_dates), "Performed days": len(p.performed_dates),
                         "Accounted days": p.accounted_days,
                         "Remaining": "Undecided" if p.remaining_days is None else str(p.remaining_days),
                         "Feasible range": "Resolve conflicts first" if p.feasible_min is None else f"{p.feasible_min}–{p.feasible_max}"})
        st.dataframe(rows, hide_index=True, width="stretch")
        for conflict in result.conflicts:
            st.warning(describe_conflict(conflict))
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
        selection_key = f'training_accepted_plan_{st.session_state.training_week}'
        selected = st.session_state.get(selection_key)
        with session_factory() as session:
            view = load_training_week(session, st.session_state.training_week, as_of=date.today(),
                                      accepted_plan_id=UUID(selected) if selected else None)
    except Exception as error:
        st.error(f"Could not load training: {error}")
        return
    if len(view.accepted_choices) > 1:
        choices = {str(v.training_plan_id): v for v in view.accepted_choices}
        if selected not in choices:
            st.session_state[selection_key] = str(view.accepted.training_plan_id)
        st.selectbox('Accepted plan for this week', list(choices), key=selection_key,
                     format_func=lambda identity: (
                         f'{choices[identity].training_plan.start_date} to {choices[identity].training_plan.end_date}'
                         f' · v{choices[identity].version_number}'))
        st.caption('Older rolling plans may overlap a calendar week. Select the saved plan to inspect or reset.')
    render_goals(session_factory)
    render_training_profile(session_factory, view.week_start)
    render_targets(view, session_factory)
    render_notes()
    if st.session_state.pop("training_open_draft", False):
        st.session_state.training_show_draft = True
    visible = ["Requested", "Accepted"]
    if st.checkbox("Preview AI proposal", value=view.draft is not None, key="training_show_draft"):
        visible.append("Draft")
    st.caption("Add workouts by clicking a date. Your changes save immediately; only AI proposals need acceptance.")
    grid, details = st.columns([3, 1.4])
    with grid:
        render_calendar(view, session_factory, visible)
    with details:
        render_details(view, session_factory)
    render_validation(view.validation)
    with st.expander("Recovery check-in (optional)"):
        render_recovery_checkin_form(session_factory)
    render_plan_review(view, session_factory)
