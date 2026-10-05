"""Proposal actions above the calendar; readable plan and advanced options below."""
from datetime import date, timedelta
import json

import streamlit as st
from garmin_training import planning
from garmin_training.planning_lifecycle import (
    accept_plan_version, compare_plan_versions, discard_plan_version, clear_accepted_plan,
    get_plan_version, plan_version_to_json, resettable_sessions,
)
from garmin_training.plan_rendering import render_plan_markdown
from garmin_training.ui.state import navigate, open_editor, refresh


def plan_export_name(version):
    plan = version.training_plan
    return f"training_plan_{plan.start_date}_to_{plan.end_date}_v{version.version_number}.md"


def _proposal_created(result, session_factory):
    with session_factory() as session:
        version = get_plan_version(session, result.version_id)
        navigate(version.training_plan.start_date)
    st.session_state[f"plan_view_{version.id}"] = "Review proposal"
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
            after += " · details updated (see full proposal)"
        rows.append({"Date": change["date"], "Current": before, "Proposed": after})
    return rows


def render_plan_toolbar(view, session_factory):
    draft = view.draft
    if not draft:
        if st.button("Generate week proposal", type="primary",
                     disabled=view.week_start + timedelta(days=6) < date.today()):
            try:
                with st.spinner("Generating proposal..."):
                    result = planning.generate_training_plan(week_start=view.week_start)
            except Exception as error:
                st.error(f"Could not generate plan: {error}")
            else:
                _proposal_created(result, session_factory)
        st.caption(
            "Uses AI. If a four-week outlook starts here, its Week 1 runs are copied unchanged while "
            "the remaining week is composed. Saved workouts change only when you accept."
        )
        return False

    show = st.radio("Calendar view", ["Current week", "Review proposal"], index=1,
                    horizontal=True, key=f"plan_view_{draft.id}", on_change=open_editor) == "Review proposal"
    if not show:
        st.caption("A proposal is waiting. Choose Review proposal to accept, discard or request changes.")
        return False
    st.subheader(f"Proposed draft · v{draft.version_number}")
    st.caption(f"Proposal dates: {draft.training_plan.start_date} to {draft.training_plan.end_date}. Accepting applies to the full proposal.")
    accept, discard, revise = st.columns(3)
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
    if draft.planner_metadata.get('revision_scope'):
        st.info('Targeted session revision. Unrelated workouts remain unchanged.')
    else:
        with revise.popover("Request changes"):
            st.caption("Uses AI to revise this draft. Fixed inputs and recorded workouts stay protected.")
            feedback = st.text_area('Changes to draft week', key=f'draft_feedback_{draft.id}', height=100)
            if st.button('Revise whole week', key=f'revise_draft_{draft.id}'):
                try:
                    with st.spinner('Revising draft week...'):
                        result = planning.revise_draft_plan(draft.id, feedback)
                except Exception as error:
                    st.error(f'Could not revise draft: {error}')
                else:
                    _proposal_created(result, session_factory)
    return True


def render_plan_review(view, session_factory, *, show_draft=False):
    current, draft = view.accepted, view.draft
    if current:
        removable = resettable_sessions(current, view.outcomes, view.week_start, view.week_start + timedelta(days=6))
        if removable:
            st.caption(f"Reset {len(removable)} generated workout(s) in this week. Fixed workouts, completed history, goals and targets stay saved. Individual deletions remain excluded.")
            confirmed = st.checkbox('I confirm resetting the generated workouts for this selected week',
                                    key=f'confirm_reset_{current.id}_{view.week_start}')
            if st.button('Reset generated week', key=f'reset_{current.id}_{view.week_start}', disabled=not confirmed):
                try:
                    with session_factory.begin() as session:
                        clear_accepted_plan(session, current.id, week_start=view.week_start)
                except Exception as error:
                    st.error(f'Could not reset week: {error}')
                else:
                    open_editor()
                    refresh('Generated week reset. Fixed workouts and factual history remain.')
    displayed = draft if show_draft else current
    if displayed:
        markdown = displayed.rendered_markdown or render_plan_markdown(plan_version_to_json(displayed))
        st.subheader("Full proposal" if show_draft else f"Current plan · v{current.version_number}")
        st.caption(f"Saved plan dates: {displayed.training_plan.start_date} to {displayed.training_plan.end_date}.")
        if show_draft:
            comparison = current if current and current.training_plan_id == draft.training_plan_id else None
            if parent_id := draft.planner_metadata.get('parent_draft_version_id'):
                from uuid import UUID
                with session_factory() as session:
                    comparison = get_plan_version(session, UUID(parent_id))
                st.caption(f"Changes from previous draft v{comparison.version_number}.")
            if comparison:
                changes = compare_plan_versions(comparison, draft)
                if changes:
                    st.dataframe(readable_changes(changes), hide_index=True, width="stretch")
            warning = st.session_state.get("training_export_warning")
            if warning and warning[0] == str(draft.id):
                st.warning(warning[1])
        st.markdown(markdown)
    else:
        st.caption("Add fixed commitments or generate a proposal to fill this week.")

    with st.popover("Week options"):
        if displayed:
            st.download_button("Download plan", data=markdown, file_name=plan_export_name(displayed), mime="text/markdown")
        if draft:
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
            try:
                review = planning.review_plan_json(plan_version_to_json(draft))
            except (ValueError, KeyError, TypeError):
                st.warning("This saved draft is viewable, but current planner checks cannot evaluate it. Discard it and generate a fresh proposal.")
            else:
                st.markdown(planning.format_plan_review(review))
    if current and (current.training_plan.end_date < view.week_start or current.training_plan.start_date > view.week_start + timedelta(days=6)):
        st.caption("The current plan is outside the visible week.")
        if st.button("Go to current plan"):
            navigate(current.training_plan.start_date)
            refresh()
