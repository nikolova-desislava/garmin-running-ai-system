"""Existing plan lifecycle controls, located below the Training calendar."""

from datetime import date, timedelta
import json

import streamlit as st

from garmin_training import planning, weekly_inputs
from garmin_training.planning_lifecycle import (
    accept_plan_version, compare_plan_versions, discard_plan_version, clear_accepted_plan,
    get_plan_version, plan_version_to_json,
    resettable_sessions,
)
from garmin_training.plan_rendering import render_plan_markdown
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
        draft_markdown = draft.rendered_markdown or render_plan_markdown(plan_version_to_json(draft))
        warning = st.session_state.get("training_export_warning")
        if warning and warning[0] == str(draft.id):
            st.warning(warning[1])
        st.subheader(f"Proposed draft · v{draft.version_number}")
        st.caption(f"Proposal dates: {draft.training_plan.start_date} to {draft.training_plan.end_date}. Accepting applies to the full proposal.")
        comparison = current if current and current.training_plan_id == draft.training_plan_id else None
        if parent_id := draft.planner_metadata.get('parent_draft_version_id'):
            from uuid import UUID
            with session_factory() as session:
                comparison = get_plan_version(session, UUID(parent_id))
            st.caption(f"Changes from previous draft v{comparison.version_number}.")
        if comparison:
            changes = compare_plan_versions(comparison, draft)
            with st.expander("Proposed changes", expanded=True):
                if changes:
                    st.dataframe(readable_changes(changes), hide_index=True, width="stretch")
                else:
                    st.info("No structured plan changes detected.")
        with st.expander("Proposal details"):
            st.markdown(draft_markdown)
            try:
                review = planning.review_plan_json(plan_version_to_json(draft))
            except (ValueError, KeyError, TypeError) as error:
                st.warning(f'This saved draft is viewable, but current planner checks cannot evaluate it: {error}. '
                           'Discard it and generate a fresh proposal to use current planning rules.')
            else:
                st.markdown(planning.format_plan_review(review))
            st.download_button("Download draft markdown", data=draft_markdown,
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
        if draft.planner_metadata.get('revision_scope'):
            st.info('Targeted session revision. Unrelated workouts remain unchanged. Accept or discard this change.')
        else:
            with st.expander('Revise whole week', expanded=True):
                st.caption('Reorganize generated workouts before accepting. Fixed inputs and recorded workouts stay protected.')
                feedback = st.text_area('Changes to draft week', key=f'draft_feedback_{draft.id}', height=100)
                if st.button('Revise whole week', key=f'revise_draft_{draft.id}'):
                    try:
                        with st.spinner('Revising draft week...'):
                            result = planning.revise_draft_plan(draft.id, feedback)
                    except Exception as error:
                        st.error(f'Could not revise draft: {error}')
                    else:
                        _proposal_created(result, session_factory)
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
        removable = resettable_sessions(current, view.outcomes, view.week_start, view.week_start + timedelta(days=6))
        if removable:
            st.caption(f'Reset {len(removable)} generated workout(s) in {view.week_start} to {view.week_start + timedelta(days=6)}. '
                       'Fixed workouts, targets, goals, completed history and other dates stay saved. '
                       'Workouts deleted individually stay excluded for that activity and date; '
                       'add a calendar workout there to allow that combination again.')
            confirmed = st.checkbox('I confirm resetting the generated workouts for this selected week',
                                    key=f'confirm_reset_{current.id}_{view.week_start}')
            if st.button('Reset generated week', key=f'reset_{current.id}_{view.week_start}', disabled=not confirmed):
                try:
                    with session_factory.begin() as session:
                        clear_accepted_plan(session, current.id, week_start=view.week_start)
                except Exception as error:
                    st.error(f'Could not reset generated week: {error}')
                else:
                    open_editor()
                    refresh('Generated week reset. Fixed workouts and factual history remain.')
        with st.expander("Current plan details"):
            current_markdown = current.rendered_markdown or render_plan_markdown(plan_version_to_json(current))
            st.markdown(current_markdown)
            st.download_button("Download plan", data=current_markdown,
                               file_name=plan_export_name(current), mime="text/markdown")
        if current.training_plan.end_date < view.week_start or current.training_plan.start_date > view.week_start + timedelta(days=6):
            st.caption("The current plan is outside the visible week.")
            if st.button("Go to current plan"):
                navigate(current.training_plan.start_date)
                refresh()
    elif not draft:
        st.caption("Your workouts are saved. Generate a proposal when you want the AI to fill the week.")

    with st.expander("Generate plan"):
        st.caption("Uses structured goals, weekly targets, fixed workouts and feedback to schedule the remaining week. You do not need to place every workout. Auto counts are proposed for review.")
        st.caption(f"Generate for the selected week: {view.week_start} to {view.week_start + timedelta(days=6)}.")
        if st.button("Generate plan", disabled=view.week_start + timedelta(days=6) < date.today() or bool(draft), type="primary"):
            try:
                with st.spinner("Generating proposal..."):
                    result = planning.generate_training_plan(week_start=view.week_start)
            except Exception as error:
                st.error(f"Could not generate plan: {error}")
            else:
                _proposal_created(result, session_factory)
        if current:
            st.caption('For a small accepted-plan change, select a workout and choose Revise this session.')
