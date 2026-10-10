from datetime import date
import streamlit as st
from garmin_training.training_feedback import (
    WEAK_REASONS, WORKOUT_DIFFICULTIES, WORKOUT_FEELINGS, create_recovery_checkin, record_session_outcome,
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
    feeling, weak_reasons, difficulty = None, [], None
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
        difficulty = st.segmented_control(
            "Compared with the plan", list(WORKOUT_DIFFICULTIES),
            format_func=WORKOUT_DIFFICULTIES.get,
            default=existing.difficulty if existing else None,
            key=f"outcome_difficulty_{planned_session.id}",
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
    actual_duration = existing.actual_duration_min if existing else None
    actual_distance = existing.actual_distance_km if existing else None
    interval_details = existing.actual_interval_details if existing else None
    with st.expander("Optional actual details"):
        notes = st.text_area(
            "Workout note (optional)", value=(existing.notes or "") if existing else "",
            key=f"outcome_notes_{planned_session.id}",
        )
        if performed:
            actual_date = st.date_input(
                "Actual date", value=actual_date, key=f"outcome_date_{planned_session.id}",
            )
            actual_duration = st.number_input(
                "Elapsed duration (minutes)", min_value=0, value=actual_duration, step=1,
                key=f"outcome_duration_{planned_session.id}",
            )
            if planned_session.session_type == "run":
                actual_distance = st.number_input(
                    "Actual distance (km)", min_value=0.01, value=actual_distance, step=0.1,
                    key=f"outcome_distance_{planned_session.id}",
                )
                interval_details = st.text_area(
                    "Intervals or pace details (optional)", value=interval_details or "", max_chars=2000,
                    key=f"outcome_intervals_{planned_session.id}",
                )
                st.caption("Whole-session elapsed pace is calculated only when both actual distance and elapsed duration are provided.")
    if st.button("Save feedback", type="primary", disabled=status is None, key=f"save_outcome_{planned_session.id}"):
        try:
            with session_factory.begin() as session:
                record_session_outcome(
                    session, planned_session.id, status=status,
                    actual_date=actual_date if performed else None,
                    actual_duration_min=actual_duration if performed else None,
                    actual_distance_km=actual_distance if performed else None,
                    actual_interval_details=interval_details if performed else None,
                    difficulty=difficulty,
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
    st.caption("Feedback is saved without changing the schedule. Request an AI revision separately if needed.")


def render_move_workout(current, planned_session, outcome, session_factory):
    if outcome and outcome.status in {'completed', 'modified'}:
        return
    with st.popover("Move workout"):
        if current.training_plan.end_date < date.today():
            st.caption("This saved plan has ended. Transfers to another week's plan are not supported yet.")
            return
        st.caption("Saves a new schedule version and replaces pending drafts. Original dates stay in history. No AI or automatic load rebalancing.")
        with st.form(f"move_workout_{planned_session.id}"):
            moved_to_date = st.date_input("Move to date", value=max(planned_session.scheduled_date, date.today()),
                min_value=max(current.training_plan.start_date, date.today()), max_value=current.training_plan.end_date)
            reason = st.text_input("Reason for moving (optional)")
            submitted = st.form_submit_button("Move workout")
        if submitted:
            try:
                from garmin_training.manual_planning import change_accepted_workout
                with session_factory.begin() as session:
                    change_accepted_workout(session, planned_session.id, changes={'date': moved_to_date}, move_reason=reason)
            except Exception as error:
                st.error(f"Could not move workout: {error}")
            else:
                from garmin_training.ui.state import open_editor, refresh
                open_editor()
                refresh("Workout rescheduled. Original date kept in history.")


def render_recovery_checkin_form(session_factory) -> None:
    from garmin_training.training_feedback import RECOVERY_FEELINGS, RECOVERY_REASONS
    st.markdown("#### How are you feeling today?")
    feeling = st.segmented_control("Recovery", list(RECOVERY_FEELINGS), format_func=RECOVERY_FEELINGS.get,
                                   default=None, key="recovery_feeling")
    reasons = []
    if feeling == 'low':
        reasons = st.pills("Why low? (optional)", [r for r in RECOVERY_REASONS if r != 'injury'],
                           format_func=RECOVERY_REASONS.get, selection_mode="multi", key="recovery_reasons") or []
    concern = st.checkbox("Pain / injury concern", key="recovery_concern")
    if concern:
        reasons.append('injury')
    notes = st.text_area("Recovery note (optional)", key="recovery_note")
    if st.button("Save recovery check-in", disabled=feeling is None):
        try:
            with session_factory.begin() as session:
                create_recovery_checkin(session, feeling=feeling, reasons=reasons, notes=notes)
        except Exception as error:
            st.error(f"Could not save recovery check-in: {error}")
        else:
            st.success("Recovery saved. It informs the next AI proposal; your current plan is unchanged.")
    st.caption("Optional, self-reported context for planning—not a measured readiness score.")
