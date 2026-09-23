"""Existing plan lifecycle controls, located below the Training calendar."""

from datetime import date, timedelta

import streamlit as st

from garmin_training import planning, weekly_inputs
from garmin_training.planning_lifecycle import (
    accept_plan_version, compare_plan_versions, discard_plan_version,
    get_plan_version, plan_version_to_json,
)
from garmin_training.ui.state import navigate, open_editor, refresh
from garmin_training.weekly_targets import week_start_for


def plan_export_name(version):
    plan = version.training_plan
    return f"training_plan_{plan.start_date}_to_{plan.end_date}_v{version.version_number}.md"


def render_notes():
    """Preserve the legacy single-document notes and their original date range."""
    with st.expander("Weekly notes · current planner"):
        saved = weekly_inputs.load_weekly_inputs()
        st.caption(f"Saved notes cover {saved.start} to {saved.end}. This is the current planner's single notes document; switching weeks does not replace it.")
        with st.form("weekly_inputs_form"):
            status = st.text_input("Status", value=saved.status)
            sections = {}
            for heading in ("Current Goal Focus", "Current Recovery Notes", "Flexible Preferences For This Week"):
                sections[heading] = st.text_area(heading, value=saved.sections.get(heading, ""), height=80)
            with st.expander("Additional saved context"):
                for heading in weekly_inputs.SECTION_HEADINGS:
                    if heading not in sections:
                        sections[heading] = st.text_area(heading, value=saved.sections.get(heading, ""), height=80)
            submitted = st.form_submit_button("Save weekly notes")
        if submitted:
            try:
                weekly_inputs.save_weekly_inputs(weekly_inputs.WeeklyInputs(
                    start=saved.start, end=saved.end, status=status, sections=sections))
            except Exception as error:
                st.error(f"Could not save notes: {error}")
            else:
                st.success("Weekly notes saved for their displayed date range.")


def _proposal_created(result, session_factory):
    with session_factory() as session:
        version = get_plan_version(session, result.version_id)
        navigate(version.training_plan.start_date)
    st.session_state.training_open_draft = True
    refresh("Proposal ready for review. It is not active until accepted.")


def render_plan_review(view, session_factory):
    st.subheader("Plan review")
    current, draft = view.accepted, view.draft
    if draft:
        st.subheader(f"Proposed draft · v{draft.version_number}")
        st.caption(f"Proposal dates: {draft.training_plan.start_date} to {draft.training_plan.end_date}. Accepting applies to the full proposal.")
        if current and current.training_plan_id == draft.training_plan_id:
            changes = compare_plan_versions(current, draft)
            with st.expander("Changes from accepted version", expanded=True):
                if changes:
                    st.dataframe(changes, hide_index=True, width="stretch")
                else:
                    st.info("No structured plan changes detected.")
        with st.expander("Proposal details"):
            st.markdown(draft.rendered_markdown)
            st.markdown(planning.format_plan_review(planning.review_plan_json(plan_version_to_json(draft))))
            st.download_button("Download draft markdown", data=draft.rendered_markdown,
                               file_name=plan_export_name(draft), mime="text/markdown")
        accept, discard = st.columns(2)
        action = None
        if accept.button("Accept draft", type="primary", key=f"accept_{draft.id}"):
            action = accept_plan_version
        if discard.button("Discard draft", key=f"discard_{draft.id}"):
            action = discard_plan_version
        if action:
            try:
                with session_factory.begin() as session:
                    action(session, draft.id)
            except Exception as error:
                st.error(f"Could not update proposal: {error}")
            else:
                open_editor()
                refresh("Plan accepted." if action is accept_plan_version else "Proposal discarded.")

    if current:
        st.subheader(f"Accepted plan · v{current.version_number}")
        st.caption(f"Original plan dates: {current.training_plan.start_date} to {current.training_plan.end_date}.")
        with st.expander("Accepted plan details"):
            st.markdown(current.rendered_markdown)
            st.download_button("Download accepted markdown", data=current.rendered_markdown,
                               file_name=plan_export_name(current), mime="text/markdown")
        if current.training_plan.end_date < view.week_start or current.training_plan.start_date > view.week_start + timedelta(days=6):
            st.caption("The accepted plan is outside the visible week.")
            if st.button("Go to accepted plan"):
                navigate(current.training_plan.start_date)
                refresh()
    elif not draft:
        st.caption("No accepted plan yet. Requested workouts are saved as inputs.")

    with st.expander("Current planner · generate or revise"):
        st.info("This planner uses your saved notes and feedback. Calendar requests and weekly targets are not used by generation or revision yet.")
        today_week = week_start_for(date.today())
        window = "current_week" if view.week_start == today_week else "next_calendar_week" if view.week_start == today_week + timedelta(days=7) else None
        st.caption(f"Generate for the selected week: {view.week_start} to {view.week_start + timedelta(days=6)}.")
        if window is None:
            st.caption("The current generator supports this week and next week. Navigate to either to generate a proposal.")
        if st.button("Generate plan", disabled=window is None, type="primary"):
            try:
                with st.spinner("Generating proposal..."):
                    result = planning.generate_training_plan(planning_window=window)
            except Exception as error:
                st.error(f"Could not generate plan: {error}")
            else:
                _proposal_created(result, session_factory)
        if current and not draft:
            st.caption(f"Revision applies to the accepted plan's original dates: {current.training_plan.start_date} to {current.training_plan.end_date}.")
            feedback = st.text_area("What should change?", height=100)
            if st.button("Generate revision"):
                if not feedback.strip():
                    st.warning("Add revision notes before generating a revision.")
                else:
                    try:
                        with st.spinner("Generating revision..."):
                            result = planning.revise_training_plan(feedback)
                    except Exception as error:
                        st.error(f"Could not revise plan: {error}")
                    else:
                        _proposal_created(result, session_factory)
