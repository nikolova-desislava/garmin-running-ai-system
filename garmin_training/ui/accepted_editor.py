"""Direct, versioned edits alongside the separate workout-feedback controls."""

from datetime import date

import streamlit as st

from garmin_training.manual_planning import change_accepted_workout
from garmin_training.calendar_requests import STRENGTH_TEMPLATES
from garmin_training.calendar_component import subtype_label
from garmin_training.training_feedback import record_session_outcome
from garmin_training.ui.feedback import render_move_workout
from garmin_training.ui.state import open_editor, refresh


def _save_change(session_factory, item, *, delete=False, changes=None):
    try:
        with session_factory.begin() as session:
            change_accepted_workout(session, item.id, delete=delete, changes=changes)
    except Exception as error:
        st.error(f"Could not change workout: {error}")
    else:
        open_editor()
        refresh("Workout deleted. Previous version kept." if delete else
                "Workout updated. Previous version kept.")


def render_accepted_editor(version, item, outcome, session_factory):
    recorded = bool(outcome and outcome.status in {"completed", "modified"})
    if not recorded and st.button("Mark completed", type='primary', key=f"complete_{item.id}", disabled=item.scheduled_date > date.today()):
        try:
            with session_factory.begin() as session:
                record_session_outcome(session, item.id, status="completed", actual_date=item.scheduled_date,
                                       notes=outcome.notes if outcome else None)
        except Exception as error:
            st.error(f"Could not record completion: {error}")
        else:
            refresh("Workout marked completed.")
    if st.button("Delete workout", key=f"remove_{item.id}", disabled=recorded):
        _save_change(session_factory, item, delete=True)
    if recorded:
        st.caption("Delete is unavailable because this workout is marked Completed or Changed. Correct its feedback below.")
        return
    if item.calendar_request_id:
        st.caption("Previous versions stay in history.")
    render_move_workout(version, item, outcome, session_factory)
    if item.scheduled_date < date.today():
        st.caption("This date has passed. Reschedule it, record what happened, or delete it; its original prescription stays in history.")
        return
    with st.popover('Revise this session with AI'):
        st.caption('Creates a draft change for this workout on its current date. Other workouts stay unchanged. Fixed input fields stay fixed; use the manual editor to change them.')
        feedback = st.text_area('Session change', key=f'session_feedback_{item.id}', height=80)
        if st.button('Revise this session', key=f'revise_session_{item.id}', disabled=item.is_fixed):
            from garmin_training.planning import revise_accepted_session
            from garmin_training.ui.plan_review import _proposal_created
            try:
                with st.spinner('Revising selected session...'):
                    result = revise_accepted_session(item.id, feedback)
            except Exception as error:
                st.error(f'Could not revise session: {error}')
            else:
                _proposal_created(result, session_factory)
        if item.is_fixed:
            st.caption('This prescription was manually fixed. Use Edit workout to change it.')
    with st.popover("Edit workout"):
        st.caption("Saves immediately. Previous versions stay in history.")
        if item.calendar_request_id:
            st.caption("Your saved workout details update with this change.")
        prefix = f"accepted_edit_{item.id}"
        with st.form(prefix):
            destination = st.date_input("Scheduled date", value=item.scheduled_date,
                                        min_value=max(date.today(), version.training_plan.start_date),
                                        max_value=version.training_plan.end_date)
            name = st.text_input("Workout name", value=item.name, max_chars=200)
            intensities = ["very_easy", "easy", "moderate", "hard", "variable", "not_reported"]
            intensity = st.selectbox("Planned intensity", intensities, index=intensities.index(item.intensity),
                                      format_func=lambda s: s.replace("_", " ").title())
            amount_key = f"{prefix}_duration"
            st.session_state.setdefault(amount_key, float(item.planned_duration_min) if item.planned_duration_min is not None else None)
            duration = st.number_input("Planned duration (minutes)", min_value=0.0, value=None, step=5.0, key=amount_key)
            details = dict(item.workout) if item.workout else None
            if item.session_type in {"strength", "hyrox"}:
                inferred = "hyrox" if item.session_type == "hyrox" else next(
                    (kind for kind, templates in STRENGTH_TEMPLATES.items() if item.template_id in templates), None)
                current_subtype = details.get("subtype") if details is not None else inferred
                styles = [None, *STRENGTH_TEMPLATES]
                subtype = st.selectbox("Workout style (optional)", styles,
                                       index=styles.index(current_subtype), format_func=subtype_label)
                details = {**(details or {"activity_type": "strength"}), "subtype": subtype}
                st.caption("Changing the style keeps the listed exercises. Review and edit them below to match.")
            if item.session_type == "run":
                distance_key = f"{prefix}_distance"
                st.session_state.setdefault(distance_key, (details or {}).get("distance_km"))
                distance = st.number_input("Total distance (km)", min_value=0.01, value=None, step=0.5, key=distance_key)
                if details is not None or distance is not None:
                    details = {**(details or {"activity_type": "run"}), "distance_km": distance}
                run_format = st.text_area("Run details", value=item.run_format or "") or None
            else:
                run_format = item.run_format
            exercises = item.exercises
            if item.session_type in {"strength", "hyrox", "mixed", "prehab"}:
                exercises = st.data_editor(item.exercises or [{"name": "", "sets": None, "reps": ""}],
                                            num_rows="dynamic", hide_index=True, key=f"{prefix}_exercises")
                exercises = [row for row in exercises if row.get("name")]
            save = st.form_submit_button("Save workout", type="primary")
        if save:
            _save_change(session_factory, item, changes={
                "date": destination, "session": name, "intensity": intensity,
                "duration_min": duration, "run_format": run_format, "exercises": exercises,
                "workout": details})
