"""Visible four-week running outlook and explicit creation action."""

from datetime import date, timedelta

import streamlit as st

from garmin_training.running_outlook_service import (
    create_training_outlook,
    get_current_training_outlook,
)
from garmin_training.ui.state import refresh


def _pace(seconds):
    minutes, remainder = divmod(seconds, 60)
    return f"{minutes}:{remainder:02d}/km"


def _dose(segment):
    if (segment.kind == "recovery" and segment.mode is not None
            and segment.duration_seconds is not None):
        value = f"{segment.duration_seconds} sec {segment.mode.replace('_', ' ')}"
    else:
        value = (f"{segment.distance_metres / 1000:g} km" if segment.distance_metres is not None
                 else f"{segment.duration_seconds / 60:g} min")
    return f"{segment.repetitions} × {value}" if segment.repetitions > 1 else value


def _pace_target(segment):
    if segment.intensity.pace is None:
        return "Unavailable — update benchmark"
    pace = segment.intensity.pace
    return f"{_pace(pace.fastest_seconds_per_km)}–{_pace(pace.slowest_seconds_per_km)}"


def _effort(segment):
    return f"RPE {segment.intensity.effort.minimum}–{segment.intensity.effort.maximum}"


def _recovery(segment):
    recovery = segment.recovery_between
    if recovery is None:
        return "—"
    if recovery.distance_metres is not None:
        return f"{recovery.distance_metres / 1000:g} km {recovery.mode.replace('_', ' ')}"
    return f"{recovery.duration_seconds} sec {recovery.mode.replace('_', ' ')}"


def _planned_sets(dose):
    summary = dose.summary
    values = {
        "hard": summary.hard_working_sets,
        "accessory": summary.accessory_sets,
        "technical": summary.technical_attempts,
    }
    if not any(item.status == "explicit" and item.value is not None for item in values.values()):
        circuit = summary.circuit_rounds
        if circuit.status == "explicit" and circuit.value is not None:
            exposures = sum(
                item.sets.value
                for block in dose.blocks
                for item in block.items
                if item.sets is not None and item.sets.status == "explicit" and item.sets.value is not None
            )
            return f"{circuit.value:g} circuit rounds · {exposures:g} planned exercise exposures"
        return "unknown"
    if any(item.status != "explicit" or item.value is None for item in values.values()):
        return "partially known planned exercise sets"
    return f"{sum(item.value for item in values.values()):g} planned exercise sets"


def _hybrid_exercise_rows(session):
    labels = {
        item.exercise_key: item.label
        for item in session.composition.exercise_definitions
    }
    rows = []
    for block in session.dose.blocks:
        for item in block.items:
            sets = item.sets.value if item.sets is not None and item.sets.status == "explicit" else None
            reps = item.repetitions.value if item.repetitions is not None and item.repetitions.status == "explicit" else None
            distance = item.distance.value if item.distance is not None and item.distance.status == "explicit" else None
            rows.append({
                "Exercise": labels.get(item.exercise_key, item.exercise_key),
                "Sets": int(sets) if sets is not None and float(sets).is_integer() else sets,
                "Reps": int(reps) if reps is not None and float(reps).is_integer() else reps,
                "Distance": f"{distance:g} m" if distance is not None else None,
            })
    return rows


def _render_hybrid_outlook(outlook):
    hybrid = outlook.hybrid_outlook
    if hybrid is None:
        return
    with st.expander("Four-week strength/HYROX outlook", expanded=True):
        st.caption(
            "Purposeful strength/HYROX session families are shown alongside the running outlook. "
            "This is a read-only preview: it does not create calendar requests or change the current planner."
        )
        for week in hybrid.weeks:
            status = "Actionable" if week.planning_status == "actionable" else "Provisional"
            target = "Auto" if week.requested_strength_days is None else str(week.requested_strength_days)
            recommendation = (
                f" · recommendation {week.recommended_strength_days}"
                if week.requested_strength_days is None else ""
            )
            with st.expander(
                f"Week {week.index}: {week.start_date}–{week.end_date} · {status}",
                expanded=week.index == 1,
            ):
                st.caption(
                    f"Strength/HYROX target: {target}{recommendation} · "
                    f"completed: {week.completed_strength_days} · "
                    f"preview sessions: {len(week.sessions)}"
                )
                if not week.sessions:
                    st.write("No additional Strength/HYROX session is proposed for this week.")
                for session in week.sessions:
                    names = ", ".join(item.label for item in session.composition.exercise_definitions)
                    dose_distance = session.dose.running_distance
                    distance = (
                        f" · {dose_distance.value:g} km running in template"
                        if dose_distance.status == "explicit" and dose_distance.value is not None
                        and dose_distance.value > 0 else ""
                    )
                    fixed = " · linked commitment" if session.source_commitment_ids else ""
                    st.markdown(
                        f"**{session.scheduled_date:%A %d %b} — "
                        f"{session.family.replace('_', ' ').title()}**{fixed}"
                    )
                    st.write(f"Exercises: {names or 'unknown'}")
                    rows = _hybrid_exercise_rows(session)
                    if rows:
                        st.dataframe(rows, hide_index=True, width="stretch")
                    st.write(f"Dose: {_planned_sets(session.dose)}{distance}")
                for assumption in week.assumptions:
                    st.caption(f"Assumption: {assumption}")
                for unknown in week.unknowns:
                    st.info(unknown)


def render_running_outlook(session_factory, selected_week: date):
    try:
        with session_factory() as session:
            outlook = get_current_training_outlook(session)
    except Exception as error:
        st.error(f"Could not load four-week running outlook: {error}")
        return

    with st.expander("Four-week running outlook", expanded=bool(outlook)):
        st.caption(
            "All four weeks contain detailed running workouts. Week 1 feeds the weekly proposal; "
            "Weeks 2–4 remain visible and provisional. Creating an outlook does not accept workouts."
        )
        same_start = outlook is not None and outlook.horizon.start_date == selected_week
        label = "Refresh outlook from selected week" if same_start else "Create outlook from selected week"
        disabled = selected_week + timedelta(days=6) < date.today()
        if st.button(label, key=f"running_outlook_{selected_week}", disabled=disabled):
            try:
                with session_factory.begin() as session:
                    created = create_training_outlook(session, selected_week, cutoff=date.today())
            except Exception as error:
                st.error(f"Could not create four-week running outlook: {error}")
            else:
                refresh(
                    f"Four-week running outlook v{created.reference.revision_number} saved. "
                    "Generate the selected week to create a reviewable combined proposal."
                )
        st.caption(
            "Uses saved targets, profile baseline, recovery and commitments. It makes no model call."
        )
        if outlook is None:
            st.info("No four-week running outlook has been created yet.")
            return
        _render_hybrid_outlook(outlook)
        trajectory = outlook.running_trajectory
        if trajectory is None:
            st.info("This saved outlook has no running trajectory.")
            return
        st.write(
            f"Revision {outlook.reference.revision_number} · factual cutoff "
            f"{outlook.horizon.factual_cutoff} · {outlook.horizon.start_date} to "
            f"{outlook.horizon.end_date}"
        )
        if outlook.horizon.start_date != selected_week:
            st.info(
                f"The current outlook starts {outlook.horizon.start_date}. Select that week to generate "
                "its actionable combined proposal, or create a new outlook from the selected week."
            )
        for week in trajectory.weeks:
            status = "Actionable" if week.planning_status == "actionable" else "Provisional"
            with st.expander(
                f"Week {week.index}: {week.start_date}–{week.end_date} · {status}",
                expanded=week.index == 1,
            ):
                st.caption(
                    f"Run-day target: {week.requested_run_days if week.requested_run_days is not None else 'Auto'}"
                    + (f" · already completed: {week.completed_run_days}" if week.completed_run_days else "")
                )
                distance_summaries = [item.structure.dose_summary() for item in week.sessions]
                known_distance = bool(distance_summaries) and all(
                    item.distance_coverage != "none" for item in distance_summaries
                )
                planned_km = sum(item.explicit_distance_km for item in distance_summaries)
                distance_text = (
                    f"{planned_km:g} km" if known_distance else
                    "0 km" if not week.sessions and week.requested_run_days == 0 else
                    f"{planned_km:g} km known; total unknown" if planned_km else
                    "unknown"
                )
                stage = week.progression_stage.title() if week.progression_stage else "Unspecified"
                emphasis = (
                    week.quality_emphasis.title() if week.quality_emphasis else "No quality session"
                )
                long_variant = (
                    week.long_run_variant.title() if week.long_run_variant else "No long run"
                )
                st.write(
                    f"Progression stage: **{stage}** · Planned distance: **{distance_text}** · "
                    f"Quality emphasis: **{emphasis}** · Long run: **{long_variant}**"
                )
                if trajectory.pace_profile is not None and trajectory.pace_profile.freshness == "current":
                    st.caption(
                        "Paces are estimated from the saved benchmark. Tempo is below the estimated "
                        "lactate-threshold region; intervals are above it. RPE remains the conditions check."
                    )
                if not week.sessions:
                    st.write("No future run is planned for this week.")
                for item in week.sessions:
                    summary = item.structure.dose_summary()
                    totals = []
                    if summary.distance_coverage != "none":
                        totals.append(f"{summary.explicit_distance_km:g} km explicitly prescribed")
                    if summary.duration_coverage != "none":
                        totals.append(f"{summary.explicit_duration_min:g} min explicitly prescribed")
                    st.markdown(
                        f"**{item.scheduled_date:%A %d %b} — "
                        f"{item.structure.template_id.replace('_', ' ').title()}**"
                    )
                    st.write(
                        f"Primary role: {item.structure.primary_role} · "
                        + (" · ".join(totals) if totals else "dose unavailable")
                    )
                    st.caption(item.structure.purpose)
                    st.dataframe([
                        {
                            "Segment": segment.kind.replace("_", " ").title(),
                            "Dose": _dose(segment),
                            "Pace target": _pace_target(segment),
                            "Effort check": _effort(segment),
                            "Recovery": _recovery(segment),
                        }
                        for segment in item.structure.segments
                    ], hide_index=True, width="stretch")
                    if item.source_commitment_ids:
                        st.caption("Linked commitment: " + ", ".join(item.source_commitment_ids))
        with st.popover("Outlook assumptions and unknowns"):
            for assumption in trajectory.assumptions:
                st.write(f"Assumption: {assumption}")
            for unknown in trajectory.unknowns:
                st.info(unknown)


__all__ = ["render_running_outlook"]
