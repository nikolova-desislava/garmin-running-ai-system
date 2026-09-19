from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import streamlit as st

from garmin_training.agent import ask_agent
from garmin_training.planning import (
    PLANNING_WINDOW_OPTIONS,
    format_plan_review,
    generate_training_plan,
    planning_window_dates,
    revise_training_plan,
    review_training_plan,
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


def latest_plan_path() -> Path | None:
    plan_paths = sorted(Path("artifacts/plans").glob("training_plan_*.md"))
    return plan_paths[-1] if plan_paths else None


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
                output = generate_training_plan(planning_window=planning_window)
        except Exception as error:
            st.error(f"Could not generate plan: {error}")
        else:
            st.session_state["latest_plan_path"] = str(output)
            st.success(f"Wrote plan: {output}")

    stored_plan_path = st.session_state.get("latest_plan_path")
    plan_path = Path(stored_plan_path) if stored_plan_path else latest_plan_path()

    if not plan_path or not plan_path.exists():
        st.info("No plan found yet. Click Generate plan to create one.")
        return planning_window, plan_start, plan_end

    plan_text = read_text(plan_path)
    json_path = plan_path.with_suffix(".json")

    st.subheader("Latest plan")

    st.download_button(
        "Download markdown plan",
        data=plan_text,
        file_name=plan_path.name,
        mime="text/markdown",
    )

    with st.expander("Plan markdown", expanded=True):
        st.markdown(plan_text)

    with st.expander("Revise plan", expanded=True):
        revision_feedback = st.text_area(
            "What should change?",
            placeholder="Example: Make Saturday easier, replace lunges, add dance Tuesday, and reduce lower-body volume.",
            height=120,
        )

        if st.button("Revise plan", type="primary"):
            if not revision_feedback.strip():
                st.warning("Add revision notes before revising the plan.")
            else:
                try:
                    with st.spinner("Revising plan..."):
                        output = revise_training_plan(revision_feedback)
                except Exception as error:
                    st.error(f"Could not revise plan: {error}")
                else:
                    st.session_state["latest_plan_path"] = str(output)
                    st.success(f"Wrote revised plan: {output}")
                    st.rerun()

    if json_path.exists():
        with st.expander("Plan review", expanded=True):
            try:
                st.markdown(format_plan_review(review_training_plan(json_path)))
            except Exception as error:
                st.error(f"Could not review plan JSON: {error}")

        with st.expander("Structured plan JSON"):
            st.json(json.loads(json_path.read_text()))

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
