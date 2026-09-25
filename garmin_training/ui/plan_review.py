"""Existing plan lifecycle controls, located below the Training calendar."""

from datetime import date, timedelta
import json

import streamlit as st

from garmin_training import planning, weekly_inputs
from garmin_training.planning_lifecycle import (
    accept_plan_version, compare_plan_versions, discard_plan_version,
    get_plan_version, plan_version_to_json,
)
from garmin_training.ui.state import navigate, open_editor, refresh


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
    if getattr(result, "export_warning", None):
        st.session_state.training_export_warning = (str(result.version_id), result.export_warning)
    else:
        st.session_state.pop("training_export_warning", None)
    refresh("Proposal ready for review. It is not active until accepted.")


def readable_changes(changes):
    def describe(raw):
        if raw == "—":
            return "None"
        value = json.loads(raw)
        if isinstance(value, dict):
            return value.get("rationale") or value.get("focus", "Plan notes updated")
        return "; ".join(
            f"{item['session']} · {item['intensity'].replace('_', ' ')}"
            + (f" · {item['duration_min']:g} min" if item["duration_min"] is not None else "")
            + (f" · {item['workout']['distance_km']:g} km" if (item.get("workout") or {}).get("distance_km") is not None else "")
            for item in value)
    rows = []
    for change in changes:
        before, after = describe(change["accepted"]), describe(change["proposed"])
        if before == after:
            after += " · details updated (see proposal details)"
        rows.append({"Date": change["date"], "Current": before, "Proposed": after})
    return rows


def render_plan_review(view, session_factory):
    st.subheader("Plan review")
    current, draft = view.accepted, view.draft
    if draft:
        warning = st.session_state.get("training_export_warning")
        if warning and warning[0] == str(draft.id):
            st.warning(warning[1])
        st.subheader(f"Proposed draft · v{draft.version_number}")
        st.caption(f"Proposal dates: {draft.training_plan.start_date} to {draft.training_plan.end_date}. Accepting applies to the full proposal.")
        if current and current.training_plan_id == draft.training_plan_id:
            changes = compare_plan_versions(current, draft)
            with st.expander("Proposed changes", expanded=True):
                if changes:
                    st.dataframe(readable_changes(changes), hide_index=True, width="stretch")
                else:
                    st.info("No structured plan changes detected.")
        with st.expander("Proposal details"):
            st.markdown(draft.rendered_markdown)
            st.markdown(planning.format_plan_review(planning.review_plan_json(plan_version_to_json(draft))))
            st.download_button("Download draft markdown", data=draft.rendered_markdown,
                               file_name=plan_export_name(draft), mime="text/markdown")
            if st.button("Export plan files", key=f"export_{draft.id}"):
                try:
                    exported = planning.retry_plan_exports(draft.id)
                except Exception:
                    st.error("Could not export files. Your saved proposal is unchanged.")
                else:
                    if exported.export_warning:
                        st.warning(exported.export_warning)
                    else:
                        st.session_state.pop("training_export_warning", None)
                        refresh("Plan files exported.")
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
        st.subheader(f"Current plan · v{current.version_number}")
        st.caption(f"Original plan dates: {current.training_plan.start_date} to {current.training_plan.end_date}.")
        with st.expander("Current plan details"):
            st.markdown(current.rendered_markdown)
            st.download_button("Download plan", data=current.rendered_markdown,
                               file_name=plan_export_name(current), mime="text/markdown")
        if current.training_plan.end_date < view.week_start or current.training_plan.start_date > view.week_start + timedelta(days=6):
            st.caption("The current plan is outside the visible week.")
            if st.button("Go to current plan"):
                navigate(current.training_plan.start_date)
                refresh()
    elif not draft:
        st.caption("Your workouts are saved. Generate a proposal when you want the AI to fill the week.")

    with st.expander("Generate or revise"):
        st.caption("Uses your calendar workouts, weekly targets, notes and feedback. Your dates and details stay fixed; Auto counts are proposed for review.")
        st.caption(f"Generate for the selected week: {view.week_start} to {view.week_start + timedelta(days=6)}.")
        if st.button("Generate plan", disabled=view.week_start + timedelta(days=6) < date.today() or bool(draft), type="primary"):
            try:
                with st.spinner("Generating proposal..."):
                    result = planning.generate_training_plan(week_start=view.week_start)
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
