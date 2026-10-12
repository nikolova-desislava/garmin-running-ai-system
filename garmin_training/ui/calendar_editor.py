"""Visual calendar and contextual editors over the existing request services."""

from datetime import date, timedelta
from uuid import UUID

import streamlit as st
from streamlit_calendar import calendar

from garmin_training.calendar_component import (
    COLORS, activity_label, subtype_label, calendar_action, calendar_event, calendar_options,
)
from garmin_training.calendar_completion import complete_workout_request, undo_request_completion
from garmin_training.calendar_request_service import (
    create_workout_request, delete_workout_request, get_workout_request,
    move_workout_request, update_workout_request,
)
from garmin_training.ui.feedback import render_session_outcome_form
from garmin_training.ui.accepted_editor import render_accepted_editor
from garmin_training.manual_planning import change_accepted_workout
from garmin_training.db.models import PlannedSession
from garmin_training.training_feedback import get_session_outcome
from garmin_training.ui.state import navigate, open_editor, refresh
from garmin_training.assistant_context import load_week_context
from garmin_training.ui.assistant import render_assistant_panel
from garmin_training.weekly_targets import week_start_for


def week_events(view, visible):
    """One card per workout; merge only explicitly linked inputs/prescriptions."""
    events = []
    end = view.week_start + timedelta(days=6)
    shown = view.draft if 'Draft' in visible else view.accepted if 'Accepted' in visible else None
    linked = {s.calendar_request_id for s in shown.sessions} if shown else set()
    if "Requested" in visible:
        for item in view.requests:
            if item.id in linked:
                continue
            event = calendar_event(item)
            if item.id in view.recurring_names:
                event['title'] = view.recurring_names[item.id] + ' · ' + event['title']
            if item.id in view.completions:
                event["title"] = "Completed · " + event["title"]
                event["editable"] = False
            events.append(event)
    for label, version in (("Accepted", view.accepted), ("Draft", view.draft)):
        if version is None or label not in visible:
            continue
        for item in version.sessions:
            if not view.week_start <= item.scheduled_date <= end:
                continue
            outcome = view.outcomes.get(item.id) if label == "Accepted" else None
            status = {"completed": "Completed", "modified": "Changed", "skipped": "Skipped", "moved": "Moved"}
            title = f"Proposal · {item.name}" if label == "Draft" else item.name
            if outcome:
                title += f" · {status[outcome.status]}"
            activity = (item.workout or {}).get("activity_type") or item.session_type
            events.append({"id": str(item.id), "title": title, "start": item.scheduled_date.isoformat(),
                           "allDay": True, "editable": label == 'Accepted' and not (outcome and outcome.status in {'completed', 'modified'}),
                           "durationEditable": False,
                           "color": COLORS.get(activity, COLORS["other"]),
                           "classNames": ["proposal"] if label == "Draft" else ["accepted"]})
    return events


def apply_calendar_action(action, view, session_factory):
    """Consume an event from this displayed week; remount afterward to acknowledge it."""
    if action.kind == "add":
        if week_start_for(action.day) != view.week_start:
            raise ValueError("That date is outside the displayed week. Please choose the week first.")
        open_editor("new", day=action.day)
        return None
    request = next((r for r in view.requests if r.id == action.request_id), None)
    if action.kind == "move":
        if action.day < date.today():
            raise ValueError("Reschedule to today or a future date, not into the past.")
        if request is None:
            accepted = next((item for item in view.accepted.sessions if item.id == action.request_id), None) if view.accepted else None
            if accepted is None:
                raise ValueError("Only saved unperformed workouts can be moved. Proposals must be reviewed first.")
            with session_factory.begin() as session:
                change_accepted_workout(session, accepted.id, changes={'date': action.day}, expected_date=action.old_day)
            navigate(action.day)
            return "Workout rescheduled. Original date kept in history; targets and spacing are not automatically rebalanced."
        with session_factory.begin() as session:
            current = get_workout_request(session, request.id)
            if current is None or current.request_date != action.old_day:
                raise ValueError("This workout changed elsewhere. The calendar has been reloaded.")
            move_workout_request(session, request.id, action.day)
        navigate(action.day)
        return f"Moved workout to {action.day.isoformat()}."
    if request:
        open_editor("request", identity=str(request.id), snapshot=request.model_dump(mode="json"))
        return None
    for kind, version in (("accepted", view.accepted), ("draft", view.draft)):
        if version and any(item.id == action.request_id for item in version.sessions):
            open_editor(kind, identity=str(action.request_id))
            return None
    raise ValueError("This workout is no longer available. The calendar has been reloaded.")


def render_calendar(view, session_factory, visible):
    st.markdown(
        "<div style='display:flex;gap:.8rem;flex-wrap:wrap;font-size:.78rem;margin:.1rem 0 .5rem'>"
        + "".join(
            f"<span><b style='display:inline-block;width:.7rem;height:.7rem;border-radius:3px;"
            f"background:{COLORS[kind]};margin-right:.3rem'></b>{label}</span>"
            for kind, label in (("run", "Run"), ("strength", "Strength"), ("hyrox", "HYROX"),
                                ("other", "Other"), ("recovery", "Recovery"))
        ) + "</div>", unsafe_allow_html=True,
    )
    payload = calendar(
        events=week_events(view, visible), options=calendar_options(view.week_start),
        callbacks=["eventClick"] if 'Draft' in visible else ["dateClick", "eventClick", "eventChange"],
        key=f"training_calendar_{view.week_start}_{st.session_state.training_calendar_revision}",
        custom_css=".fc-event { padding: 6px 4px; border-radius: 5px; cursor: pointer; } "
                   ".fc-event.proposal { opacity: .72; border-style: dashed; } "
                   ".fc-event-title { white-space: normal; } .fc-daygrid-day { cursor: pointer; }",
    )
    if payload:
        try:
            action = calendar_action(payload)
            if action is None:
                return
            if 'Draft' in visible and action.kind in {'add', 'move'}:
                raise ValueError("Switch to Current week to change saved workouts.")
            notice = apply_calendar_action(action, view, session_factory)
        except Exception as error:
            # A new key replaces an optimistic drag with the committed DB events.
            st.session_state.training_error = f"Could not apply calendar action: {error}"
            refresh()
        else:
            refresh(notice)


def render_request_editor(view, session_factory, editor):
    existing = next((r for r in view.requests if str(r.id) == editor["id"]), None)
    if editor["kind"] == "request" and existing is None:
        st.warning("This request no longer exists in this week. Select another date or card.")
        return
    if existing:
        if existing.id in view.recurring_names:
            st.write(view.recurring_names[existing.id])
            st.caption("Recurring class. Edits affect this occurrence only. Delete workout skips it without bringing it back; edit the series in Training setup.")
        if existing.id in view.completions:
            st.subheader("Completed workout")
            st.write(f"{activity_label(existing.workout.activity_type)} · {view.completions[existing.id]}")
            st.caption("Recorded as completed. It counts toward your week and will not be scheduled again.")
            if st.button("Undo completion", key=f"undo_{existing.id}"):
                try:
                    with session_factory.begin() as session:
                        undo_request_completion(session, existing.id)
                except Exception as error:
                    st.error(str(error))
                else:
                    refresh("Completion undone.")
            return
        if st.button("Mark completed", disabled=existing.request_date > date.today(),
                     key=f"complete_simple_{existing.id}"):
            try:
                with session_factory.begin() as session:
                    complete_workout_request(session, existing.id, expected=editor["snapshot"])
            except Exception as error:
                st.error(f"Could not record completion: {error}")
            else:
                refresh("Workout marked completed.")
        with st.popover("Complete with details", disabled=existing.request_date > date.today()):
            st.caption("Optional actual details stay separate from the prescribed workout.")
            with st.form(f"complete_request_{existing.id}"):
                actual_duration = st.number_input("Elapsed duration (minutes, optional)", min_value=0, value=None, step=1)
                actual_distance = None
                interval_details = None
                if existing.workout.activity_type == "run":
                    actual_distance = st.number_input("Actual distance (km, optional)", min_value=0.01, value=None, step=0.1)
                    interval_details = st.text_area("Intervals or pace details (optional)", max_chars=2000)
                difficulty = st.segmented_control(
                    "Compared with the plan (optional)", ["easier", "as_expected", "harder"],
                    format_func=lambda value: value.replace("_", " ").title(), default=None,
                )
                completed = st.form_submit_button("Save completion with details", type="primary")
            if completed:
                try:
                    with session_factory.begin() as session:
                        complete_workout_request(
                            session, existing.id, expected=editor["snapshot"],
                            actual_duration_min=actual_duration, actual_distance_km=actual_distance,
                            actual_difficulty=difficulty, actual_interval_details=interval_details,
                        )
                except Exception as error:
                    st.error(f"Could not record completion: {error}")
                else:
                    refresh("Workout marked completed.")
    fields = existing.workout.model_dump() if existing else {}
    prefix = f"request_editor_{st.session_state.training_editor_revision}"
    st.subheader("Edit workout" if existing else "Add workout")
    day = existing.request_date if existing else editor["day"]
    st.caption(f"Selected date: {day.isoformat()}")
    kinds = ["run", "strength", "other", "recovery"]
    if fields.get("activity_type") == "dance":
        kinds.append("dance")  # Preserve the category of historical records.
    # Outside the form: choosing a type immediately replaces the relevant fields.
    kind = st.selectbox("Workout type", kinds, index=kinds.index(fields.get("activity_type", "run")),
                        format_func=activity_label, key=f"{prefix}_type")
    if kind != fields.get("activity_type"):
        fields = {}
    # Keep the widget's fallback None so clearing a saved amount stays empty.
    # A non-null default would be restored by Streamlit when the user clears it.
    amount_field = "distance_km" if kind == "run" else "duration_min"
    amount_key = f"{prefix}_{kind}_{amount_field}"
    st.session_state.setdefault(amount_key, fields.get(amount_field))
    with st.form(f"{prefix}_{kind}"):
        destination = st.date_input("Workout date", value=day, format="YYYY-MM-DD")
        workout = {"activity_type": kind}
        if kind in {"run", "strength"}:
            subtypes = [None] + (["easy", "long", "intervals", "tempo"] if kind == "run" else
                                 ["upper_body", "lower_body", "full_body", "hyrox"])
            workout["subtype"] = st.selectbox(
                "Workout style (optional)", subtypes, index=subtypes.index(fields.get("subtype")),
                format_func=subtype_label)
        if kind == "run":
            workout["distance_km"] = st.number_input("Distance in km (optional)", min_value=0.01,
                                                     value=None, step=0.5, key=amount_key)
        elif kind != "recovery":
            workout["duration_min"] = st.number_input("Duration in minutes (optional)", min_value=0.01,
                                                      value=None, step=5.0, key=amount_key)
        else:
            st.caption("Counts as a Rest/Recovery day. Gentle walking or mobility is optional and does not count as another workout.")
        if kind == "other":
            workout["description"] = st.text_input("Short description", value=fields.get("description", ""), max_chars=200)
        if kind != "recovery":
            intensities = [None, "easy", "moderate", "hard"] if kind == "other" else [None, "very_easy", "easy", "moderate", "hard", "variable"]
            if fields.get("intensity") not in intensities:
                intensities.append(fields["intensity"])
            workout["intensity"] = st.selectbox(
                "Intensity (optional)", intensities, index=intensities.index(fields.get("intensity")),
                format_func=lambda value: "High" if kind == "other" and value == "hard" else value.replace("_", " ").title() if value else "Unspecified")
        save = st.form_submit_button("Save workout", type="primary")
    if save:
        try:
            with session_factory.begin() as session:
                if existing:
                    current = get_workout_request(session, existing.id)
                    if current is None or current.model_dump(mode="json") != editor["snapshot"]:
                        raise ValueError("This request changed elsewhere. Close and reopen its card before saving.")
                    update_workout_request(session, existing.id, workout)
                    move_workout_request(session, existing.id, destination)
                else:
                    created = create_workout_request(session, {"week_start": week_start_for(destination),
                                                                "request_date": destination, "workout": workout})
                    if destination < date.today():
                        complete_workout_request(session, created.id, expected=created.model_dump(mode="json"))
        except Exception as error:
            st.error(f"Could not save workout: {error}")
        else:
            navigate(destination)
            refresh(
                f"Saved workout for {destination.isoformat()}."
                + (" Added as completed because the date is in the past."
                   if not existing and destination < date.today() else "")
            )
    if existing and st.button("Delete workout", key=f"delete_{existing.id}"):
        try:
            with session_factory.begin() as session:
                current = get_workout_request(session, existing.id)
                if current is None or current.model_dump(mode="json") != editor["snapshot"]:
                    raise ValueError("This request changed elsewhere. Close and reopen its card before deleting.")
                delete_workout_request(session, existing.id)
        except Exception as error:
            st.error(f"Could not delete workout: {error}")
        else:
            open_editor()
            refresh("Workout deleted.")


def _render_prescription(item):
    st.markdown("### Prescription")
    st.caption(f"{item.scheduled_date:%A, %d %b} · {item.session_type.replace('_', ' ').title()} · {item.intensity.replace('_', ' ').title()}")
    metrics = []
    if item.planned_duration_min is not None:
        metrics.append(f"{item.planned_duration_min:g} min")
    if item.workout and item.workout.get("distance_km") is not None:
        metrics.append(f"{item.workout['distance_km']:g} km")
    if metrics:
        st.markdown(" · ".join(f"**{value}**" for value in metrics))
    if item.run_format:
        st.write(item.run_format)
    if item.exercises:
        st.dataframe(item.exercises, hide_index=True, width="stretch")
    if item.purpose:
        st.markdown("**Purpose**")
        st.write(item.purpose)
    if item.fallback:
        with st.expander("Fallback option"):
            st.write(item.fallback)


def render_details(view, session_factory):
    editor = st.session_state.training_editor
    if not editor:
        st.subheader("Workout details")
        st.write("Click a date to add a workout. Click a card to edit, delete or mark it completed.")
        return
    if editor["kind"] in {"new", "request"}:
        render_request_editor(view, session_factory, editor)
    else:
        version = view.accepted if editor["kind"] == "accepted" else view.draft
        item = next((s for s in version.sessions if s.id == UUID(editor["id"])), None) if version else None
        if item is None:
            st.warning("This plan has changed. Select a current card.")
        else:
            st.subheader(item.name)
            if editor["kind"] == "draft":
                st.caption("Proposed workout · not yet accepted")
            if item.calendar_request_id in view.recurring_names:
                st.caption("Recurring class. Changes affect this occurrence only; deleting it skips it. Edit future classes in Training setup.")
            if editor["kind"] == "accepted":
                with session_factory() as session:
                    context, _ = load_week_context(session, view.week_start, as_of=date.today(),
                                                  accepted_plan_id=version.training_plan_id)
                prescription, coach = st.columns([1.08, 1], gap="large")
                with prescription:
                    _render_prescription(item)
                with coach:
                    render_assistant_panel(
                        session_factory, context, key="training_assistant",
                        selected_session_id=item.id, accepted_plan_id=version.training_plan_id,
                        visible=True,
                    )
                st.divider()
                result, edit = st.columns([1, 1])
                with result:
                    # A moved session can retain a historical outcome while its
                    # new date is still ahead of the fixed feedback clock; keep
                    # the correction path available. Untouched future sessions
                    # remain protected from premature completion.
                    moved_replacement = False
                    if item.supersedes_session_id and str(item.supersedes_session_id) in version.planner_metadata.get(
                        "rescheduled_session_ids", []
                    ):
                        with session_factory() as session:
                            previous = session.get(PlannedSession, item.supersedes_session_id)
                            previous_outcome = get_session_outcome(session, previous) if previous else None
                        moved_replacement = bool(previous_outcome and previous_outcome.status == "moved")
                    outcome_disabled = item.scheduled_date > date.today() and not moved_replacement
                    st.button(
                        "Complete or update result", width="stretch",
                        disabled=outcome_disabled, key=f"open_outcome_{item.id}",
                    )
                    if not outcome_disabled:
                        render_session_outcome_form(version, session_factory, view.outcomes, item)
                with edit:
                    render_accepted_editor(version, item, view.outcomes.get(item.id), session_factory)
            else:
                _render_prescription(item)
                st.caption("Accept, discard or request changes using the controls above the calendar.")
