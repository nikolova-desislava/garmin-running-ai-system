from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from uuid import UUID

import streamlit as st

from garmin_training.agent import ask_agent
from garmin_training.db import create_db_engine, create_session_factory
from garmin_training.planning import (
    PLANNING_WINDOW_OPTIONS,
    format_plan_review,
    generate_training_plan,
    planning_window_dates,
    revise_training_plan,
    review_plan_json,
)
from garmin_training.planning_lifecycle import (
    accept_plan_version,
    accepted_version,
    compare_plan_versions,
    discard_plan_version,
    get_active_plan,
    get_latest_draft,
    get_plan_version,
    plan_version_to_json,
)
from garmin_training.reports import OUTPUT as REPORT_PATH, generate_performance_report
from garmin_training.weekly_inputs import SECTION_HEADINGS, WeeklyInputs, load_weekly_inputs, save_weekly_inputs


CHAT_MODES = ["general", "performance", "planning", "evidence"]
MARKDOWN_IMAGE_PATTERN = re.compile(r"!\[(?P<alt>[^\]]*)\]\((?P<path>[^)]+)\)")


st.set_page_config(
    page_title="Garmin Training Dashboard",
    layout="wide",
)


def read_text(path: Path) -> str:
    return path.read_text() if path.exists() else ""


def plan_export_name(version) -> str:
    plan = version.training_plan
    return f"training_plan_{plan.start_date.isoformat()}_to_{plan.end_date.isoformat()}_v{version.version_number}.md"


def render_markdown_with_local_images(markdown: str, base_path: Path) -> None:
    cursor = 0
    for match in MARKDOWN_IMAGE_PATTERN.finditer(markdown):
        preceding_text = markdown[cursor : match.start()].strip()
        if preceding_text:
            st.markdown(preceding_text)

        image_path = base_path / match.group("path")
        if image_path.exists():
            st.image(str(image_path), caption=match.group("alt"), use_container_width=True)
        else:
            st.warning(f"Missing report image: {image_path}")

        cursor = match.end()

    remaining_text = markdown[cursor:].strip()
    if remaining_text:
        st.markdown(remaining_text)


def render_report_tab() -> None:
    st.header("Performance Report")
    st.caption("Generate and review the latest markdown performance report.")

    if st.button("Generate report", type="primary"):
        with st.spinner("Generating report..."):
            output = generate_performance_report()
        st.session_state["latest_report_path"] = str(output)
        st.success(f"Wrote report: {output}")

    report_path = Path(st.session_state.get("latest_report_path", REPORT_PATH))
    report_text = read_text(report_path)

    if not report_text:
        st.info("No report found yet. Click Generate report to create one.")
        return

    st.subheader("Latest report")

    st.download_button(
        "Download markdown",
        data=report_text,
        file_name=report_path.name,
        mime="text/markdown",
    )

    with st.expander("Report markdown", expanded=True):
        render_markdown_with_local_images(report_text, report_path.parent)


def render_plan_tab() -> tuple[str, date, date]:
    st.header("Training Plan")
    st.caption("Generate, review, and revise a date-ranged training plan.")

    planning_window = st.selectbox(
        "Planning window",
        options=list(PLANNING_WINDOW_OPTIONS),
        format_func=lambda option: PLANNING_WINDOW_OPTIONS[option],
    )
    plan_start, plan_end = planning_window_dates(planning_window)
    st.caption(f"Selected range: {plan_start.isoformat()} to {plan_end.isoformat()}")

    if st.button("Generate plan", type="primary"):
        try:
            with st.spinner("Generating plan..."):
                result = generate_training_plan(planning_window=planning_window)
        except Exception as error:
            st.error(f"Could not generate plan: {error}")
        else:
            st.session_state["draft_version_id"] = str(result.version_id)
            st.rerun()

    session_factory = create_session_factory(create_db_engine())
    try:
        with session_factory() as session:
            active_plan = get_active_plan(session)
            current = accepted_version(active_plan) if active_plan else None
            draft_id = st.session_state.get("draft_version_id")
            if draft_id:
                try:
                    draft = get_plan_version(session, UUID(draft_id))
                except ValueError:
                    st.session_state.pop("draft_version_id", None)
                    draft = get_latest_draft(session)
            else:
                draft = get_latest_draft(session)
    except Exception as error:
        st.error(f"Could not load plans from PostgreSQL: {error}")
        return planning_window, plan_start, plan_end

    if draft is not None:
        st.subheader(f"Proposed draft · v{draft.version_number}")
        st.caption("This proposal is not active until you accept it.")

        if current is not None and current.training_plan_id == draft.training_plan_id:
            changes = compare_plan_versions(current, draft)
            with st.expander("Changes from accepted version", expanded=True):
                if changes:
                    st.dataframe(changes, use_container_width=True, hide_index=True)
                else:
                    st.info("No schedule-level changes detected.")

        st.download_button(
            "Download draft markdown",
            data=draft.rendered_markdown,
            file_name=plan_export_name(draft),
            mime="text/markdown",
            key=f"download_draft_{draft.id}",
        )
        with st.expander("Draft markdown", expanded=True):
            st.markdown(draft.rendered_markdown)
        with st.expander("Draft review", expanded=True):
            st.markdown(format_plan_review(review_plan_json(plan_version_to_json(draft))))
        with st.expander("Draft structured JSON"):
            st.json(plan_version_to_json(draft))

        accept_column, discard_column = st.columns(2)
        with accept_column:
            if st.button("Accept draft", type="primary", key=f"accept_{draft.id}"):
                try:
                    with session_factory.begin() as session:
                        accept_plan_version(session, draft.id)
                except Exception as error:
                    st.error(f"Could not accept draft: {error}")
                else:
                    st.session_state.pop("draft_version_id", None)
                    st.rerun()
        with discard_column:
            if st.button("Discard draft", key=f"discard_{draft.id}"):
                try:
                    with session_factory.begin() as session:
                        discard_plan_version(session, draft.id)
                except Exception as error:
                    st.error(f"Could not discard draft: {error}")
                else:
                    st.session_state.pop("draft_version_id", None)
                    st.rerun()

    if current is None:
        if draft is None:
            st.info("No active or draft plan exists. Click Generate plan to create one.")
        return planning_window, plan_start, plan_end

    st.subheader(f"Accepted plan · v{current.version_number}")
    st.download_button(
        "Download accepted markdown",
        data=current.rendered_markdown,
        file_name=plan_export_name(current),
        mime="text/markdown",
        key=f"download_accepted_{current.id}",
    )
    with st.expander("Accepted plan markdown", expanded=draft is None):
        st.markdown(current.rendered_markdown)

    if draft is None:
        with st.expander("Revise accepted plan", expanded=True):
            revision_feedback = st.text_area(
                "What should change?",
                placeholder="Example: Make Saturday easier, replace lunges, add dance Tuesday, and reduce lower-body volume.",
                height=120,
            )

            if st.button("Generate revision", type="primary"):
                if not revision_feedback.strip():
                    st.warning("Add revision notes before generating a revision.")
                else:
                    try:
                        with st.spinner("Generating revision..."):
                            result = revise_training_plan(revision_feedback)
                    except Exception as error:
                        st.error(f"Could not revise plan: {error}")
                    else:
                        st.session_state["draft_version_id"] = str(result.version_id)
                        st.rerun()

    return planning_window, plan_start, plan_end


def render_inputs_tab(plan_start: date, plan_end: date) -> None:
    st.header("Weekly Inputs")
    st.caption("Save the context the planner should use for the selected planning range.")
    st.caption(f"Current range: {plan_start.isoformat()} to {plan_end.isoformat()}")

    saved_weekly_inputs = load_weekly_inputs()

    with st.form("weekly_inputs_form"):
        status = st.text_input("Status", value=saved_weekly_inputs.status)
        section_values = {}
        for heading in SECTION_HEADINGS:
            section_values[heading] = st.text_area(
                heading,
                value=saved_weekly_inputs.sections.get(heading, ""),
                height=120,
            )

        if st.form_submit_button("Save weekly inputs"):
            output = save_weekly_inputs(
                WeeklyInputs(
                    start=plan_start,
                    end=plan_end,
                    status=status,
                    sections=section_values,
                )
            )
            st.success(f"Saved weekly inputs: {output}")


def render_chat_tab() -> None:
    st.header("Training Chat")
    st.caption("Ask questions about your report, plan, evidence, or goals.")

    mode = st.selectbox("Mode", CHAT_MODES, index=0)

    if "chat_messages" not in st.session_state:
        st.session_state["chat_messages"] = []

    if st.button("Clear chat"):
        st.session_state["chat_messages"] = []
        st.rerun()

    for message in st.session_state["chat_messages"]:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    question = st.chat_input("Ask about training, planning, performance, or evidence")
    if not question:
        return

    st.session_state["chat_messages"].append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        try:
            with st.spinner("Thinking..."):
                answer = ask_agent(question, mode=mode)
        except Exception as error:
            answer = f"Could not answer: {error}"
            st.error(answer)
        else:
            st.markdown(answer)

    st.session_state["chat_messages"].append({"role": "assistant", "content": answer})


st.title("Garmin Training Dashboard")
st.caption("Reports, weekly planning, and training context.")

report_tab, plan_tab, inputs_tab, chat_tab = st.tabs(["Report", "Plan", "Inputs", "Chat"])

with report_tab:
    render_report_tab()

with plan_tab:
    _selected_window, selected_start, selected_end = render_plan_tab()

with inputs_tab:
    render_inputs_tab(selected_start, selected_end)

with chat_tab:
    render_chat_tab()
