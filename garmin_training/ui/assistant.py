"""One contextual assistant panel shared by Training and Plan."""
from datetime import date
from hashlib import sha256
from types import SimpleNamespace
from uuid import UUID

import streamlit as st

from garmin_training.assistant_adjustments import accept_assistant_proposal, reject_assistant_proposal
from garmin_training.assistant_model import AssistantResponseError
from garmin_training.evidence_rag import passage_map
from garmin_training.planning_assistant import (
    create_assistant_thread, get_assistant_thread, list_pending_proposals, run_assistant_turn,
)


def _render_message(message, sources):
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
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
    st.markdown(f"**Pending change · {proposal.payload.get('label', 'Workout adjustment')}**")
    st.write(proposal.payload.get("summary", proposal.rationale))
    for finding in proposal.payload.get("findings", ()):
        st.caption(finding)
    accept, reject = st.columns(2)
    if accept.button("Accept change", type="primary", key=f"assistant_accept_{proposal.id}"):
        try:
            with factory.begin() as session:
                accepted = accept_assistant_proposal(session, proposal.id, as_of=date.today())
        except Exception:
            st.error("Could not accept this change. Reload the plan and ask for a fresh suggestion.")
        else:
            st.session_state.training_notice = (
                f"Assistant change accepted as plan version {accepted.version_number}." if accepted else
                "The plan or training facts changed. This suggestion expired; ask for a fresh option."
            )
            st.session_state.training_calendar_revision = st.session_state.get("training_calendar_revision", 0) + 1
            st.rerun()
    if reject.button("Keep current plan", key=f"assistant_reject_{proposal.id}"):
        with factory.begin() as session:
            reject_assistant_proposal(session, proposal.id)
        st.rerun()


def render_assistant_panel(factory, context, *, key, selected_session_id=None, accepted_plan_id=None):
    """Reading/opening the panel makes no model call and writes no conversation."""
    with st.expander("Workout assistant · Explain, ask or adjust"):
        if selected_session_id is None:
            options = {"": None, **{str(w.session_id): w for w in context.workouts}}
            identity = st.selectbox(
                "Discuss", list(options), key=f"{key}_target_{context.source_fingerprint[:12]}",
                format_func=lambda value: "This week and four-week strategy" if not value else
                f"{options[value].date:%a %d %b} · {options[value].name}",
            )
            selected_session_id = UUID(identity) if identity else None
        selected = next((w for w in context.workouts if w.session_id == selected_session_id), None)
        label = selected.name if selected else f"Week of {context.week_start:%d %b}"
        st.caption(f"{'Unaccepted preview' if context.context_kind == 'preview' else 'Accepted plan'} · {label}")
        if context.context_kind == "preview":
            st.caption("Ask about the proposed plan here. Use the plan controls to make changes before acceptance.")
        if selected:
            st.markdown(f"**{selected.purpose or selected.name}**")
            with st.expander("Saved planning reasons"):
                if selected.rationale.status == "unavailable":
                    st.caption("The original selection reasons were not saved for this workout.")
                else:
                    if selected.rationale.status == "changed":
                        st.caption("These reasons describe the original prescription; the workout has changed or cannot be compared.")
                    for reason in selected.rationale.reasons:
                        st.write(reason)
                for exercise in selected.exercises:
                    if exercise.muscle_tags or exercise.movement_patterns:
                        st.caption(f"{exercise.name}: {', '.join((*exercise.movement_patterns, *exercise.muscle_tags))}")
        binding = sha256(f"{context.context_kind}:{context.source_fingerprint}:{context.week_start}:{selected_session_id}".encode()).hexdigest()
        threads = st.session_state.setdefault("assistant_context_threads", {})
        thread_id = threads.get(binding)
        messages = []
        if thread_id:
            with factory() as session:
                try:
                    messages = list(get_assistant_thread(session, UUID(thread_id)).messages)
                except ValueError:
                    threads.pop(binding, None)
                    thread_id = None
        if st.button("New conversation", key=f"{key}_new"):
            threads.pop(binding, None)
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
        explain, evidence = st.columns(2)
        if explain.button("Explain workout" if selected else "Explain progression", key=f"{key}_explain"):
            question = "Explain the purpose and combination of these exercises, or this run's structure, using the saved planning decisions." if selected else "Explain this week's role in the four-week progression, including the volume and pace calculations."
        if evidence.button("Show evidence", key=f"{key}_evidence"):
            question = "What scientific evidence supports this workout or week for my goals, and what is an app planning choice?"
        typed = st.chat_input("Ask about this workout or week", key=f"{key}_chat_{binding[:12]}")
        question = typed or question
        if not question:
            return
        if not thread_id:
            with factory.begin() as session:
                thread = create_assistant_thread(session, selected_week=context.week_start,
                                                 selected_session_id=selected_session_id)
                thread_id = str(thread.id)
            threads[binding] = thread_id
        try:
            with st.spinner("Checking the plan and evidence…"):
                run_assistant_turn(
                    factory, thread_id=UUID(thread_id), question=question, as_of=date.today(),
                    context_override=context if context.context_kind == "preview" else None,
                    accepted_plan_id=accepted_plan_id, expected_fingerprint=context.source_fingerprint,
                )
        except AssistantResponseError as error:
            st.warning(str(error))
            st.caption("Your workout is unchanged. The saved prescription and planning reasons remain available above.")
        except Exception:
            st.error("Could not answer right now. Reopen this workout and try again. If it persists, check the assistant run log and API configuration.")
        else:
            st.rerun()
