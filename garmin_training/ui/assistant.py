"""One contextual assistant panel shared by Training and Plan."""
from datetime import date
from hashlib import sha256
from types import SimpleNamespace
from uuid import UUID

import streamlit as st

from garmin_training.assistant_adjustments import accept_assistant_proposal, reject_assistant_proposal
from garmin_training.assistant_model import AssistantResponseError
from garmin_training.assistant_presentation import display_message, sentence_style
from garmin_training.evidence_rag import passage_map
from garmin_training.planning_assistant import (
    create_assistant_thread, get_assistant_thread, list_pending_proposals,
    portable_conversation_memory, run_assistant_turn,
)


def _target_widget_key(key, context):
    scope = (
        f"{context.context_kind}:{context.context_id}:{context.week_start}:"
        f"{context.source_fingerprint}"
    )
    return f"{key}_target_{sha256(scope.encode()).hexdigest()[:16]}"


def _quick_questions(context, selected):
    if selected is None:
        return (
            ("Explain this week", "Explain this week's role in the four-week progression, including its volume and pace decisions."),
            ("How it supports my goals", "How does this week support my saved primary and secondary goals? Be specific about the workouts."),
            ("How this week progresses", "What changes from this week to the surrounding weeks, and why?"),
        )
    if selected.session_type in {"strength", "hyrox"}:
        middle = (
            "Muscles trained",
            "Which muscles does each exercise train, and how does the combination support my goals?",
        )
    elif selected.session_type == "run":
        quality_run = any(
            marker in f"{selected.name} {selected.run_format or ''}".lower()
            for marker in ("interval", "tempo", "threshold")
        )
        middle = (
            (
                "Explain pace and intervals",
                "Explain the pace, effort and interval structure of this workout in practical terms.",
            )
            if quality_run else
            ("Explain pace and effort", "Explain the pace and effort of this workout in practical terms.")
        )
    else:
        middle = (
            "How it supports my goals",
            "How does this workout support my saved primary and secondary goals?",
        )
    if context.context_kind == "preview" and middle[0] == "How it supports my goals":
        final = ("How to approach it", "What should I pay attention to when doing this workout?")
    elif context.context_kind == "preview":
        final = ("How it supports my goals", "How does this workout support my saved primary and secondary goals?")
    else:
        final = (
            "Help me adjust it",
            "I may need to adjust this workout today. Ask only for information that would materially change your recommendation.",
        )
    return (
        ("Explain this workout", "Explain the purpose and combination of these exercises, or this run's structure, using the saved planning decisions."),
        middle,
        final,
    )


def _render_message(message, sources):
    message = display_message(message)
    with st.chat_message(message["role"]):
        if message.get("headline"):
            st.markdown(f"**{message['headline']}**")
        if message.get("content"):
            st.markdown(message["content"])
        for section in message.get("sections", ()):
            st.markdown(f"**{section['heading']}**")
            st.markdown(section["content"])
        for limitation in message.get("limitations", ()):
            st.caption(limitation)
        if message.get("follow_up"):
            st.caption(message["follow_up"])
        if message.get("citations"):
            with st.expander("Sources"):
                for citation in message["citations"]:
                    passage = sources.get(citation["passage_id"])
                    if passage is None:
                        st.caption("This saved source is no longer in the current evidence library.")
                        continue
                    st.markdown(f"**{passage.title} · {passage.section}**")
                    st.write(citation["claim"])
                    for url in passage.urls:
                        st.markdown(f"[Read source]({url})")
                    for limitation in passage.limitations:
                        st.caption(limitation)


def _render_proposal(factory, proposal):
    st.markdown("**Pending change**")
    st.write(sentence_style(proposal.payload.get("summary", proposal.rationale)))
    for finding in proposal.payload.get("findings", ()):
        st.caption(sentence_style(finding))
    accept, reject = st.columns(2)
    if accept.button("Accept change", type="primary", key=f"assistant_accept_{proposal.id}"):
        try:
            with factory.begin() as session:
                accepted = accept_assistant_proposal(session, proposal.id, as_of=date.today())
        except Exception:
            st.error("Could not accept this change. Reload the plan and ask for a fresh suggestion.")
        else:
            st.session_state.training_notice = (
                "Your calendar has been updated." if accepted else
                "Your plan or training details changed. Ask for a fresh suggestion."
            )
            st.session_state.training_calendar_revision = st.session_state.get("training_calendar_revision", 0) + 1
            st.rerun()
    if reject.button("Keep current plan", key=f"assistant_reject_{proposal.id}"):
        with factory.begin() as session:
            reject_assistant_proposal(session, proposal.id)
        st.rerun()


def render_assistant_panel(
    factory, context, *, key, selected_session_id=None, accepted_plan_id=None, visible=False,
):
    """Reading/opening the panel makes no model call and writes no conversation."""
    surface = st.container(border=True) if visible else st.expander("Workout assistant · Explain, ask or adjust")
    with surface:
        if visible:
            st.markdown("### Training assistant")
            st.caption("Ask how a workout fits your goals, what it trains, or how to approach it.")
        if selected_session_id is None:
            options = {"": None, **{str(w.session_id): w for w in context.workouts}}
            identity = st.selectbox(
                "Ask about", list(options), key=_target_widget_key(key, context),
                format_func=lambda value: "This week and four-week strategy" if not value else
                f"{options[value].date:%a %d %b} · {options[value].name}",
            )
            selected_session_id = UUID(identity) if identity else None
        selected = next((w for w in context.workouts if w.session_id == selected_session_id), None)
        label = f"{selected.date:%a %d %b} · {selected.name}" if selected else f"Week of {context.week_start:%d %b}"
        st.caption(f"{'Unaccepted preview' if context.context_kind == 'preview' else 'Accepted plan'} · {label}")
        if context.context_kind == "preview":
            st.caption("Ask about the proposed plan here. Use the plan controls to make changes before acceptance.")
        if selected:
            st.markdown(f"**{selected.purpose or selected.name}**")
        binding = sha256(f"{context.context_kind}:{context.source_fingerprint}:{context.week_start}:{selected_session_id}".encode()).hexdigest()
        threads = st.session_state.setdefault("assistant_context_threads", {})
        recent_threads = st.session_state.setdefault("assistant_recent_threads", {})
        thread_id = threads.get(binding)
        messages = []
        if thread_id:
            with factory() as session:
                try:
                    messages = list(get_assistant_thread(session, UUID(thread_id)).messages)
                except ValueError:
                    threads.pop(binding, None)
                    thread_id = None
        if thread_id:
            recent_threads[key] = thread_id
        if st.button("New conversation", key=f"{key}_new"):
            threads.pop(binding, None)
            recent_threads.pop(key, None)
            st.rerun()
        sources = passage_map()
        with st.container(height=420 if messages else "content"):
            for message in messages:
                _render_message(message, sources)
        if thread_id:
            with factory() as session:
                proposals = [SimpleNamespace(id=p.id, payload=dict(p.payload), rationale=p.rationale)
                             for p in list_pending_proposals(session, UUID(thread_id))]
            for proposal in proposals:
                _render_proposal(factory, proposal)
        question = None
        st.caption(
            f"Questions will use · {selected.date:%a %d %b} · {selected.name}"
            if selected else f"Questions will use · Week of {context.week_start:%d %b}"
        )
        columns = st.columns(3)
        for index, (column, (button_label, prompt)) in enumerate(zip(columns, _quick_questions(context, selected))):
            if column.button(button_label, key=f"{key}_quick_{index}"):
                question = prompt
        typed = st.chat_input("Ask about this workout or week", key=f"{key}_chat_{binding[:12]}")
        question = typed or question
        if not question:
            return
        seed_memory = None
        if not thread_id:
            with factory.begin() as session:
                recent_thread_id = recent_threads.get(key)
                if recent_thread_id:
                    try:
                        seed_memory = portable_conversation_memory(session, UUID(recent_thread_id))
                    except (ValueError, TypeError):
                        seed_memory = None
                thread = create_assistant_thread(session, selected_week=context.week_start,
                                                 selected_session_id=selected_session_id)
                thread_id = str(thread.id)
            threads[binding] = thread_id
        try:
            with st.spinner("Reviewing your plan…"):
                run_assistant_turn(
                    factory, thread_id=UUID(thread_id), question=question, as_of=date.today(),
                    context_override=context if context.context_kind == "preview" else None,
                    accepted_plan_id=accepted_plan_id, expected_fingerprint=context.source_fingerprint,
                    seed_memory=seed_memory,
                )
        except AssistantResponseError as error:
            st.warning(str(error))
            st.caption("Your workout is unchanged.")
        except Exception:
            st.error("Could not answer right now. Reopen this workout and try again. If it persists, check the assistant run log and API configuration.")
        else:
            recent_threads[key] = thread_id
            st.rerun()
