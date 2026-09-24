import streamlit as st
from garmin_training.training_feedback import (
    WEAK_REASONS, WORKOUT_FEELINGS, create_recovery_checkin, record_session_outcome,
)

def render_session_outcome_form(current, session_factory, outcomes, planned_session) -> None:
    st.markdown("#### Workout feedback")
    if message := st.session_state.pop("workout_feedback_saved", None):
        st.success(message)
    st.write(f"{planned_session.scheduled_date.isoformat()} · {planned_session.name}")
    existing = outcomes.get(planned_session.id)
    statuses = {"completed": "Completed", "modified": "Changed", "skipped": "Skipped"}
    if existing:
        saved_status = statuses.get(existing.status, "Moved")
        saved_feeling = f" · {WORKOUT_FEELINGS[existing.feeling]}" if existing.feeling else ""
        st.caption(f"Saved: {saved_status}{saved_feeling}")
    status = st.segmented_control(
        "Outcome", list(statuses), format_func=statuses.get,
        default=existing.status if existing and existing.status in statuses else "completed",
        key=f"outcome_status_{planned_session.id}",
    )
    performed = status in {"completed", "modified"}
    feeling, weak_reasons = None, []
    if performed:
        feeling = st.segmented_control(
            "How did it feel?", list(WORKOUT_FEELINGS), format_func=WORKOUT_FEELINGS.get,
            default=existing.feeling if existing else None,
            key=f"outcome_feeling_{planned_session.id}",
        )
        if feeling == "weak":
            weak_reasons = st.pills(
                "Why did it feel weak? (optional)", list(WEAK_REASONS),
                selection_mode="multi", format_func=WEAK_REASONS.get,
                default=(existing.weak_reasons or []) if existing and existing.feeling == "weak" else [],
                key=f"outcome_weak_reasons_{planned_session.id}",
            )

    # Keep the old factual fields when editing feedback; never fill them from the prescription.
    actual_date = existing.actual_date if existing and existing.actual_date else planned_session.scheduled_date
    change_reason = existing.change_reason if existing and existing.status == status else None
    replacement = existing.replacement_description if existing and existing.status == status else None
    if status == "modified":
        replacement = st.text_input(
            "What changed? (optional)", value=replacement or "",
            key=f"outcome_replacement_{planned_session.id}",
        )
    elif status == "skipped":
        change_reason = st.text_input(
            "Why did you skip it? (optional)", value=change_reason or "",
            key=f"outcome_skip_reason_{planned_session.id}",
        )
    with st.expander("Optional note and date"):
        notes = st.text_area(
            "Workout note (optional)", value=(existing.notes or "") if existing else "",
            key=f"outcome_notes_{planned_session.id}",
        )
        if performed:
            actual_date = st.date_input(
                "Actual date", value=actual_date, key=f"outcome_date_{planned_session.id}",
            )
    if st.button("Save feedback", type="primary", disabled=status is None, key=f"save_outcome_{planned_session.id}"):
        try:
            with session_factory.begin() as session:
                record_session_outcome(
                    session, planned_session.id, status=status,
                    actual_date=actual_date if performed else None,
                    actual_duration_min=existing.actual_duration_min if existing else None,
                    perceived_intensity=existing.perceived_intensity if existing else None,
                    perceived_exertion=existing.perceived_exertion if existing else None,
                    feeling=feeling, weak_reasons=weak_reasons,
                    change_reason=change_reason, replacement_description=replacement, notes=notes,
                )
        except Exception as error:
            st.error(f"Could not save workout feedback: {error}")
        else:
            st.session_state["training_notice"] = "Feedback saved. Your plan has not changed."
            st.session_state["training_calendar_revision"] += 1
            st.rerun()
    st.caption("Save feedback here; use Revise accepted plan separately when you want a proposal.")

    with st.expander("Move workout"):
        if planned_session.is_fixed:
            st.caption("Use Edit workout above to change a fixed upcoming workout's date.")
        elif existing and existing.status in {"completed", "modified"}:
            st.caption("A completed or changed workout cannot be moved.")
        else:
            st.caption("Creates and accepts a new schedule version, replacing pending drafts. Review recovery spacing yourself; no LLM is called.")
            with st.form(f"move_workout_{planned_session.id}"):
                moved_to_date = st.date_input(
                    "Move to date", value=planned_session.scheduled_date,
                    min_value=current.training_plan.start_date, max_value=current.training_plan.end_date,
                )
                move_reason = st.text_input("Reason for moving (optional)")
                move_submitted = st.form_submit_button("Move workout and accept schedule")
            if move_submitted:
                try:
                    with session_factory.begin() as session:
                        record_session_outcome(
                            session, planned_session.id, status="moved",
                            moved_to_date=moved_to_date, change_reason=move_reason,
                            notes=existing.notes if existing else None,
                        )
                except Exception as error:
                    st.error(f"Could not move workout: {error}")
                else:
                    st.session_state.pop("draft_version_id", None)
                    st.session_state["training_notice"] = "Workout moved and schedule accepted."
                    st.session_state["training_editor"] = None
                    st.session_state["training_calendar_revision"] += 1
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
