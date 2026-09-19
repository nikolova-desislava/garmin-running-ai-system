from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from garmin_training.planning import (
    PLANNING_WINDOW_OPTIONS,
    format_plan_review,
    generate_training_plan,
    planning_window_dates,
    revise_training_plan,
    review_training_plan,
)
from garmin_training.reports import FIGURE_DIR, OUTPUT as REPORT_PATH, generate_performance_report
from garmin_training.weekly_inputs import SECTION_HEADINGS, WeeklyInputs, load_weekly_inputs, save_weekly_inputs


st.set_page_config(
    page_title="Garmin Training Dashboard",
    layout="wide",
)


def read_text(path: Path) -> str:
    return path.read_text() if path.exists() else ""


def report_figures() -> list[Path]:
    if not FIGURE_DIR.exists():
        return []
    return sorted(FIGURE_DIR.glob("*.png"))


def latest_plan_path() -> Path | None:
    plan_paths = sorted(Path("artifacts/plans").glob("training_plan_*.md"))
    return plan_paths[-1] if plan_paths else None


st.title("Garmin Training Dashboard")

st.header("Performance Report")
st.caption("Generate and review the latest markdown performance report.")

if st.button("Generate report", type="primary"):
    with st.spinner("Generating report..."):
        output = generate_performance_report()
    st.session_state["latest_report_path"] = str(output)
    st.success(f"Wrote report: {output}")

report_path = Path(st.session_state.get("latest_report_path", REPORT_PATH))
report_text = read_text(report_path)

if report_text:
    st.subheader("Latest report")

    st.download_button(
        "Download markdown",
        data=report_text,
        file_name=report_path.name,
        mime="text/markdown",
    )

    with st.expander("Report markdown", expanded=True):
        st.markdown(report_text)

    figures = report_figures()
    if figures:
        st.subheader("Report figures")
        for figure in figures:
            st.image(str(figure), caption=figure.name, use_container_width=True)
else:
    st.info("No report found yet. Click Generate report to create one.")

st.divider()

st.header("Training Plan")
st.caption("Generate and review the latest weekly training plan.")

planning_window = st.selectbox(
    "Planning window",
    options=list(PLANNING_WINDOW_OPTIONS),
    format_func=lambda option: PLANNING_WINDOW_OPTIONS[option],
)
plan_start, plan_end = planning_window_dates(planning_window)
st.caption(f"Selected range: {plan_start.isoformat()} to {plan_end.isoformat()}")

saved_weekly_inputs = load_weekly_inputs()

with st.expander("Weekly inputs", expanded=True):
    st.caption("Save the context the planner should use for the selected range.")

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

if plan_path and plan_path.exists():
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
else:
    st.info("No plan found yet. Click Generate plan to create one.")
