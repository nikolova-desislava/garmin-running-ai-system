"""Conversation UI with the Training workspace's selected-week context."""

from datetime import timedelta
import streamlit as st

from garmin_training import agent, db
from garmin_training.training_workspace import load_training_week


def render_assistant():
    week = st.session_state.training_week
    st.header("Assistant")
    st.caption(f"Training week in focus: {week} to {week + timedelta(days=6)}.")
    mode = st.selectbox("Mode", ["general", "performance", "planning", "evidence"])
    st.session_state.setdefault("chat_messages", [])
    if st.button("Clear chat"):
        st.session_state.chat_messages = []
        st.rerun()
    for message in st.session_state.chat_messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
    question = st.chat_input("Ask about training, performance, or evidence")
    if not question:
        return
    st.session_state.chat_messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        try:
            from datetime import date
            factory = db.create_session_factory(db.create_db_engine())
            with factory() as session:
                view = load_training_week(session, week, as_of=date.today())
            context = {"selected_week": str(week), "targets": view.targets.model_dump(mode="json"),
                       "requests": [r.model_dump(mode="json") for r in view.requests],
                       "validation": view.validation.model_dump(mode="json")}
            with st.spinner("Thinking..."):
                answer = agent.ask_agent(
                    question + f"\n\nApplication context for the selected week (requests are not performed workouts):\n{context}",
                    mode=mode)
        except Exception as error:
            answer = f"Could not answer: {error}"
            st.error(answer)
        else:
            st.markdown(answer)
    st.session_state.chat_messages.append({"role": "assistant", "content": answer})
