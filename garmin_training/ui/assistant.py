"""One contextual assistant panel shared by Training and Plan."""
from datetime import date
from hashlib import sha256
from uuid import UUID

import streamlit as st

from garmin_training.assistant_model import AssistantResponseError
from garmin_training.assistant_presentation import display_message
from garmin_training.evidence_rag import passage_map
from garmin_training.planning_assistant import (
    create_assistant_thread, get_assistant_thread,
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
        questions = [("Explain this week", "Explain this week's purpose and how its saved workouts support my goals.")]
        if context.outlook:
            questions.append(("How this week progresses", "Explain the recorded progression decisions for this week and surrounding weeks."))
        return tuple(questions)
    questions = [("Explain this workout", "Explain this workout's purpose, connection to my goals and place in the week. Use only recorded reasons for why choices were made.")]
    if selected.exercises and all(e.explanation for e in selected.exercises):
        questions.append(("Muscles and movement roles", "Explain the documented muscle and movement roles of these exercises, without repeating sets and reps."))
    if selected.session_type == "run" and selected.explanation:
        questions.append(("Explain the run structure", "Explain what this run's saved segments and recoveries contribute beyond the displayed paces and quantities."))
    if selected.rationale.status == "recorded" and selected.rationale.reasons:
        questions.append(("Why these choices?", "Explain the recorded reasons behind the choices in this workout. Distinguish application rules from research support."))
    return tuple(questions)


def _render_evidence_trail(trail, sources):
    with st.expander("Why this plan?"):
        st.markdown("**Saved facts**")
        for fact in trail.get("facts", ()):
            st.markdown(f"**{fact['workout']} · {fact['date']}**")
            prescription = fact["prescription"]
            st.write(prescription["purpose"])
            quantities = [f"{prescription[key]:g} {unit}" for key, unit in (
                ("distance_km", "km"), ("duration_min", "minutes")
            ) if prescription.get(key) is not None]
            if quantities:
                st.caption("Prescribed: " + " · ".join(quantities))
            if prescription.get("run_format"):
                st.write(prescription["run_format"])
            for exercise in prescription.get("exercises", ()):
                detail = exercise.get("description") or {}
                st.write(f"{exercise['name']}: {detail.get('description', 'No documented exercise description is available.')}")
                if exercise.get("sets") is not None or exercise.get("reps") is not None:
                    st.caption(f"Prescribed sets: {exercise.get('sets') if exercise.get('sets') is not None else 'unknown'} · Reps: {exercise.get('reps') if exercise.get('reps') is not None else 'unknown'}")
                if detail.get("primary_muscles"):
                    st.caption("Main intended targets: " + ", ".join(detail["primary_muscles"]).replace("_", " "))
                for url in detail.get("source_urls", ()):
                    st.markdown(f"[Exercise description source]({url})")
            if fact.get("outcome"):
                outcome = fact["outcome"]
                st.caption(f"Recorded outcome: {outcome.get('status', 'unknown')}. Only explicitly recorded actual quantities are known.")
                for key, label in (("actual_distance_km", "Recorded actual distance (km)"),
                                   ("actual_duration_min", "Recorded actual duration (minutes)")):
                    if outcome.get(key) is not None:
                        st.caption(f"{label}: {outcome[key]}")
        for goal in trail.get("goals", ()):
            st.caption(f"Saved goal: {goal.get('goal_key') or goal.get('title') or goal.get('domain', 'training')} · {goal.get('priority', '')}")
        for heading, key in (("Self-reported baseline at plan creation", "baseline_at_generation"),
                             ("Current self-reported baseline", "current_declared_baseline")):
            if trail.get(key):
                st.markdown(f"**{heading}**")
                for item in trail[key]:
                    period = item.get("period") or {}
                    dated = item.get("observed_on") or (
                        f"{period.get('start_date', 'Unknown start')} to {period.get('end_date', 'unknown end')}"
                        if period else "Date unknown"
                    )
                    st.caption(f"{item['metric'].replace('_', ' ')}: {item['value']} {item['unit'].replace('_', ' ')} · {dated}")
        for item in trail.get("capability_at_generation", ()):
            st.caption(f"Self-reported benchmark at plan creation: {item['distance']} in {item['elapsed_seconds']} seconds · {item['observed_on']} ({item['kind'].replace('_', ' ')})")
        for item in trail.get("feedback", ()):
            details = [f"{key.replace('_', ' ')}: {item[key]}" for key in (
                "feeling", "energy", "leg_freshness", "sleep_quality", "motivation", "notes"
            ) if item.get(key) is not None]
            st.caption(f"Dated recovery feedback: {item.get('checked_in_at', '')} · " + " · ".join(details))
        for item in trail.get("commitments", ()):
            st.caption(f"Saved commitment: {item['scheduled_date']} · {item.get('name') or item['activity_type']} ({item['status']})")
        st.markdown("**Recorded decisions and application rules**")
        for decision in trail.get("recorded_decisions", ()):
            st.markdown(f"**{decision['workout']}**")
            if decision["status"] == "unavailable":
                st.write("The original selection reason was not recorded. Exercise descriptions explain general roles only.")
            elif decision["status"] == "changed":
                st.write("These reasons describe the original intention. They do not establish why the edited prescription was chosen.")
            for reason in decision.get("reasons", ()):
                st.write(reason)
            for record in decision.get("decisions", ()):
                for reason in record.get("reasons", ()):
                    st.write(reason)
                if record.get("policy_refs"):
                    st.caption("Application policy: " + ", ".join(record["policy_refs"]))
        for claim in trail.get("planning_claims", ()):
            if claim["basis"] not in {"evidence_supported_principle", "evidence_informed_application"}:
                st.caption(f"{claim['basis'].replace('_', ' ').capitalize()}: {claim['statement']}")
                for limitation in claim.get("limitations", ()):
                    st.caption(limitation)
        st.markdown("**Research supporting this answer**")
        if not trail.get("research"):
            st.caption("No research passage was cited in this answer. Saved planning rules are not research proof.")
        for reference in trail.get("research", ()):
            st.write(reference["claim"])
            st.markdown(f"**{reference['title']} · {reference['section']}**")
            current = sources.get(reference["passage_id"])
            if current is None or current.content_hash != reference["content_hash"]:
                st.caption("This source is unavailable or changed in the current library. The saved excerpt below is retained from this answer.")
            st.caption(reference["excerpt_basis"])
            st.write(reference["excerpt"])
            st.caption(f"Source type: {reference['source_kind'].replace('_', ' ')} · Access: {reference['access_level'].replace('_', ' ')}")
            for url in reference.get("urls", ()):
                st.markdown(f"[Read linked source]({url})")
            for limitation in reference.get("limitations", ()):
                st.caption(limitation)
        if trail.get("uncertainty"):
            st.markdown("**Uncertainty**")
            for item in trail["uncertainty"]:
                st.caption(item)


def _render_message(message, sources):
    message = display_message(message)
    with st.chat_message(message["role"]):
        if message.get("proposal_id") or message.get("response_type") == "workout_adjustment":
            st.caption("Historical assistant response. Adjustments and symptom guidance are no longer supported here.")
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
        if message.get("evidence_trail"):
            _render_evidence_trail(message["evidence_trail"], sources)
        elif message.get("citations"):
            with st.expander("Sources"):
                for citation in message["citations"]:
                    passage = sources.get(citation["passage_id"])
                    if passage is None:
                        st.caption("This saved source is no longer in the current evidence library.")
                        continue
                    st.markdown(f"**{passage.title} · {passage.section}**")
                    st.write(citation["claim"])
                    st.caption("Historical citation: no frozen supporting excerpt was saved with this message.")
                    for url in passage.urls:
                        st.markdown(f"[Read source]({url})")
                    for limitation in passage.limitations:
                        st.caption(limitation)


def render_assistant_panel(
    factory, context, *, key, selected_session_id=None, accepted_plan_id=None, visible=False,
):
    """Reading/opening the panel makes no model call and writes no conversation."""
    surface = st.container(border=True) if visible else st.expander("Workout assistant · Explain your plan")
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
        question = None
        st.caption(
            f"Questions will use · {selected.date:%a %d %b} · {selected.name}"
            if selected else f"Questions will use · Week of {context.week_start:%d %b}"
        )
        questions = _quick_questions(context, selected)
        columns = st.columns(len(questions))
        for index, (column, (button_label, prompt)) in enumerate(zip(columns, questions)):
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
