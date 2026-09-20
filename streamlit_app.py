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
from garmin_training.training_feedback import create_recovery_checkin, get_session_outcome, record_session_outcome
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


def render_session_outcome_form(current, session_factory, outcomes) -> None:
    st.markdown("#### Record session outcome")
    sessions = sorted(current.sessions, key=lambda item: (item.scheduled_date, item.name))
    labels = {
        f"{index + 1}. {item.scheduled_date.isoformat()} — {item.name}": item
        for index, item in enumerate(sessions)
    }
    selected_label = st.selectbox("Planned session", list(labels), key="outcome_session")
    planned_session = labels[selected_label]
    existing = outcomes.get(planned_session.id)
    statuses = ["completed", "modified", "skipped", "moved"]
    intensities = [None, "very_easy", "easy", "moderate", "hard", "variable"]
    status = st.selectbox(
        "Outcome", statuses, index=statuses.index(existing.status) if existing else 0,
        key=f"outcome_status_{planned_session.id}",
    )
    performed = status in {"completed", "modified"}
    if status == "moved":
        st.caption("Creates and accepts a new schedule version, replacing pending drafts. Review recovery spacing yourself; no LLM is called.")

    with st.form(f"session_outcome_{planned_session.id}"):
        actual_date = duration = perceived_intensity = perceived_exertion = moved_to_date = None
        if performed:
            actual_date = st.date_input(
                "Actual date", value=existing.actual_date if existing and existing.actual_date else planned_session.scheduled_date,
            )
            duration = st.number_input(
                "Actual duration (minutes)", min_value=0,
                value=existing.actual_duration_min if existing else None,
                placeholder="Leave blank if unknown",
            )
            perceived_intensity = st.selectbox(
                "Perceived intensity", intensities,
                index=intensities.index(existing.perceived_intensity) if existing else 0,
                format_func=lambda value: value or "Not recorded",
            )
            exertions = [None, *range(1, 11)]
            perceived_exertion = st.selectbox(
                "Perceived exertion (RPE)", exertions,
                index=exertions.index(existing.perceived_exertion) if existing and existing.perceived_exertion in exertions else 0,
                format_func=lambda value: str(value) if value is not None else "Not recorded",
            )
        elif status == "moved":
            moved_to_date = st.date_input(
                "Move to date", value=planned_session.scheduled_date,
                min_value=current.training_plan.start_date, max_value=current.training_plan.end_date,
            )
        change_reason = st.text_input(
            "Reason for changing, moving, or skipping",
            value=existing.change_reason if existing and existing.change_reason else "",
        )
        replacement = st.text_input(
            "Replacement session",
            value=existing.replacement_description if existing and existing.replacement_description else "",
        )
        notes = st.text_area(
            "Outcome notes",
            value=existing.notes if existing and existing.notes else "",
        )
        submitted = st.form_submit_button("Move session and accept schedule" if status == "moved" else "Save session outcome")

    if submitted:
        try:
            with session_factory.begin() as session:
                record_session_outcome(
                    session,
                    planned_session.id,
                    status=status,
                    actual_date=actual_date,
                    moved_to_date=moved_to_date,
                    actual_duration_min=int(duration) if duration is not None else None,
                    perceived_intensity=perceived_intensity,
                    perceived_exertion=float(perceived_exertion) if perceived_exertion is not None else None,
                    change_reason=change_reason,
                    replacement_description=replacement,
                    notes=notes,
                )
        except Exception as error:
            st.error(f"Could not save session outcome: {error}")
        else:
            st.success("Session outcome saved.")
            st.rerun()


def render_recovery_checkin_form(session_factory) -> None:
    st.markdown("#### Recovery check-in")
    with st.form("recovery_checkin"):
        energy = st.slider("Energy", 1, 5, 3)
        leg_freshness = st.slider("Leg freshness", 1, 5, 3)
        sleep_quality = st.slider("Sleep quality", 1, 5, 3)
        motivation = st.slider("Motivation", 1, 5, 3)
        available_time = st.number_input("Available training time (minutes)", min_value=0, value=60)
        pain_warning = st.text_input("Pain or warning note")
        notes = st.text_area("Recovery notes")
        submitted = st.form_submit_button("Save recovery check-in")

    if submitted:
        try:
            with session_factory.begin() as session:
                create_recovery_checkin(
                    session,
                    energy=energy,
                    leg_freshness=leg_freshness,
                    sleep_quality=sleep_quality,
                    motivation=motivation,
                    pain_warning=pain_warning,
                    available_time_min=int(available_time),
                    notes=notes,
                )
        except Exception as error:
            st.error(f"Could not save recovery check-in: {error}")
        else:
            st.success("Recovery check-in saved.")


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
            outcomes = {item.id: get_session_outcome(session, item) for item in current.sessions} if current else {}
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
                    st.info("No structured plan changes detected.")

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

    with st.expander("Daily feedback", expanded=True):
        render_session_outcome_form(current, session_factory, outcomes)
        render_recovery_checkin_form(session_factory)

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
