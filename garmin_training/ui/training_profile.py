"""Saved setup and explicit recurring commitments; no model calls."""

from datetime import date, timedelta
from uuid import UUID, uuid4

import streamlit as st
from pydantic import ValidationError

from garmin_training.training_context import build_training_context
from garmin_training.training_profile import (
    TrainingProfile, get_training_profile, parse_finish_time, format_finish_time,
)
from garmin_training.planning_profile import legacy_personal_context
from garmin_training.recurring_calendar import save_profile_and_sync_calendar
from garmin_training.ui.state import refresh


GYMS = {None: "Not sure / not specified", "hyrox_gym": "HYROX-equipped gym",
        "standard_gym": "Standard gym", "home_limited": "Home / limited equipment"}
EXPERIENCE = {None: "Not sure / not specified", "new": "New to this",
              "some_experience": "Some experience", "experienced": "Experienced"}
EQUIPMENT = {"sled": "Sled", "ski_erg": "SkiErg", "rower": "Rower", "wall_ball": "Wall ball",
             "sandbag": "Sandbag", "free_weights": "Free weights", "machines": "Strength machines"}
DEMANDS = {"jumping": "Jumping", "lower_leg": "Lower-leg demand", "grip_upper_body": "Grip / upper body"}
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
ACTIVITIES = {"other": "Other activities (including dance)", "strength": "Strength", "run": "Run", "recovery": "Rest/Recovery", "dance": "Dance (saved category)"}


def _lines(value):
    return tuple(line.strip() for line in value.splitlines() if line.strip())


def _pace(seconds_per_km):
    minutes, seconds = divmod(seconds_per_km, 60)
    return f"{minutes}:{seconds:02d}/km"


def _close_editor():
    st.session_state.pop("profile_editor", None)


def _open_editor(saved):
    st.session_state.profile_panel_open = True
    epoch = st.session_state.get("profile_editor_epoch", 0) + 1
    st.session_state.profile_editor_epoch = epoch
    st.session_state.profile_editor = {
        "revision": saved.revision if saved else 0,
        "profile": (saved.profile if saved else TrainingProfile()).model_dump(mode="json"),
        "epoch": epoch,
    }


def _commitment_fields(item, prefix):
    """Return raw proposed values; validate only on explicit form submission."""
    identity = str(item.id) if item else "new"
    key = f"{prefix}_commitment_{identity}"
    st.markdown(f"**{item.name if item else 'Add a recurring fixed commitment (optional)'}**")
    remove = st.checkbox("Remove this template", key=f"{key}_remove") if item else False
    name = st.text_input("Commitment name", value=item.name if item else "", key=f"{key}_name")
    weekday = st.selectbox("Every", range(7), index=item.weekday if item else 0,
                           format_func=lambda day: DAYS[day], key=f"{key}_weekday")
    activities = list(ACTIVITIES) if item and item.workout.activity_type == "dance" else [key for key in ACTIVITIES if key != "dance"]
    activity = st.selectbox("Activity", activities,
        index=activities.index(item.workout.activity_type) if item else 0,
        format_func=ACTIVITIES.get, key=f"{key}_activity")
    duration = st.number_input("Duration in minutes (dance, strength or other only)",
        min_value=1.0, value=getattr(item.workout, "duration_min", None) if item else None,
        key=f"{key}_duration")
    starts = st.date_input("First eligible date", value=item.starts_on if item else date.today(), key=f"{key}_start")
    ends = st.date_input("Last eligible date (optional)", value=item.ends_on if item else None, key=f"{key}_end")
    intensities = [None, "easy", "moderate", "hard"]
    old_intensity = getattr(item.workout, "intensity", None) if item else None
    if old_intensity not in intensities:
        intensities.append(old_intensity)
    intensity = st.selectbox("Commitment intensity", intensities, index=intensities.index(old_intensity),
        format_func=lambda value: "High" if value == "hard" else value.title() if value else "Unspecified", key=f"{key}_intensity")
    if remove or (item is None and not name.strip()):
        return None
    workout = item.workout.model_dump() if item and item.workout.activity_type == activity else {"activity_type": activity}
    if activity in {"strength", "dance", "other"}:
        workout["duration_min"] = duration
    if activity == "other":
        workout["description"] = name
    if activity != "recovery":
        workout["intensity"] = intensity
    return {"id": item.id if item else uuid4(), "name": name, "weekday": weekday,
            "workout": workout, "starts_on": starts, "ends_on": ends}


def _render_editor(session_factory, saved, week_start):
    editor = st.session_state.profile_editor
    original = TrainingProfile.model_validate(editor["profile"])
    prefix = f"profile_{editor['epoch']}"
    if (saved.revision if saved else 0) != editor["revision"]:
        st.warning("Profile changed elsewhere. Reload to review the new values; this form cannot overwrite them.")
    if st.button("Reload saved profile", key=f"{prefix}_reload"):
        _open_editor(saved)
        st.rerun()
    if st.button("Cancel profile editing", key=f"{prefix}_cancel"):
        _close_editor()
        st.rerun()

    with st.form(f"{prefix}_form"):
        st.caption("Optional fields may remain unknown. Goals and weekly targets stay in their existing editors.")
        average = st.number_input("Average weekly running distance over the last four weeks (km/week)",
            min_value=0.0, value=original.mileage.average_km_per_week if original.mileage else None,
            placeholder="Not sure — leave blank", key=f"{prefix}_mileage")
        clear_mileage = st.checkbox("Not sure / clear saved running estimate", key=f"{prefix}_clear_mileage")
        period_end = st.date_input("Four-week period ending", max_value=date.today(),
            value=original.mileage.period_end if original.mileage else date.today() - timedelta(days=1),
            key=f"{prefix}_mileage_end")
        st.caption("An estimate is self-reported, not measured. 0 means no running; blank means not sure. Automatic history calculation comes later.")
        frequency = st.number_input("Usual recent runs per week (optional)", min_value=0, max_value=7,
            value=original.recent_run_frequency.runs_per_week if original.recent_run_frequency else None,
            key=f"{prefix}_run_frequency")
        clear_frequency = st.checkbox("Clear saved running frequency", key=f"{prefix}_clear_frequency")
        frequency_end = st.date_input("Recent running frequency: four-week period ending", max_value=date.today(),
            value=original.recent_run_frequency.period_end if original.recent_run_frequency else date.today() - timedelta(days=1),
            key=f"{prefix}_frequency_end")
        longest = st.number_input("Longest recent run in km (optional)", min_value=0.1,
            value=original.longest_run.distance_km if original.longest_run else None, key=f"{prefix}_longest")
        clear_longest = st.checkbox("Clear saved longest run", key=f"{prefix}_clear_longest")
        longest_date = st.date_input("Longest run date", max_value=date.today(),
            value=original.longest_run.performed_on if original.longest_run else date.today() - timedelta(days=1),
            key=f"{prefix}_longest_date")
        benchmark = original.running_benchmark
        distances = {None: "Not sure / no benchmark", "5k": "5K", "10k": "10K",
                     "half_marathon": "Half marathon", "marathon": "Marathon"}
        benchmark_distance = st.selectbox("Current performance benchmark (optional)", list(distances),
            index=list(distances).index(benchmark.distance if benchmark else None),
            format_func=distances.get, key=f"{prefix}_benchmark_distance")
        benchmark_time = st.text_input("Benchmark finish time (MM:SS or HH:MM:SS)",
            value=format_finish_time(benchmark.elapsed_seconds) if benchmark else "", key=f"{prefix}_benchmark_time")
        clear_benchmark = st.checkbox("Clear saved performance benchmark", key=f"{prefix}_clear_benchmark")
        benchmark_kind = st.selectbox("Benchmark source", ["actual", "estimate"],
            index=int(benchmark is not None and benchmark.kind == 'estimate'),
            format_func=lambda kind: "Actual result" if kind == 'actual' else "Current estimate",
            key=f"{prefix}_benchmark_kind")
        benchmark_date = st.date_input("Benchmark result / estimate date", max_value=date.today(),
            value=benchmark.as_of if benchmark else date.today(), key=f"{prefix}_benchmark_date")
        st.caption("These describe your starting point, not next week's targets or a goal race time. Leave unknown values blank. Numerical training-pace conversion is not enabled yet.")
        gym = st.selectbox("Equipment access", list(GYMS), index=list(GYMS).index(original.gym_access),
                           format_func=GYMS.get, key=f"{prefix}_gym")
        unavailable = st.multiselect("Equipment exceptions: unavailable (optional)", list(EQUIPMENT),
            default=list(original.unavailable_equipment), format_func=EQUIPMENT.get, key=f"{prefix}_equipment")
        st.caption("A gym type is a broad declaration, not a verified inventory. No weights or maximum lifts are assumed.")
        familiarity = {}
        for kind in ("running", "strength", "hyrox", "plyometrics"):
            familiarity[kind] = st.selectbox(f"{kind.title()} experience", list(EXPERIENCE),
                index=list(EXPERIENCE).index(getattr(original.familiarity, kind)),
                format_func=EXPERIENCE.get, key=f"{prefix}_{kind}")
        choices = {}
        for field, label in (("preferred_exercises", "Exercises you prefer"),
                             ("avoided_exercises", "Exercises you dislike / prefer to avoid"),
                             ("excluded_movements", "Movements that must be excluded"),
                             ("dance_styles", "Dance styles")):
            choices[field] = _lines(st.text_area(f"{label} (one per line, optional)",
                value="\n".join(getattr(original, field)), key=f"{prefix}_{field}"))
        known_demand = st.selectbox("Are your dance demands known?", ["Not sure", "Specify below"],
            index=int(original.dance_demands is not None), key=f"{prefix}_known_demand")
        demands = st.multiselect("Dance demands (select none if none apply)", list(DEMANDS),
            default=list(original.dance_demands or ()), format_func=DEMANDS.get, key=f"{prefix}_demands")
        known_days = st.selectbox("Usual training availability", ["Not specified", "Specify days below"],
            index=int(original.available_weekdays is not None), key=f"{prefix}_known_days")
        days = st.multiselect("Usually available days", range(7), default=list(original.available_weekdays or ()),
                              format_func=lambda day: DAYS[day], key=f"{prefix}_days")
        duration = st.number_input("Preferred session length in minutes (optional)", min_value=1, max_value=1440,
            value=original.preferred_session_minutes, key=f"{prefix}_duration")
        st.caption("Usual availability and duration are preferences, not automatic calendar locks.")
        additional = st.text_area("Additional preferences and constraints (optional)",
            value=original.additional_preferences, max_chars=20000, key=f"{prefix}_additional", height=150)
        with st.expander("Review legacy preferences before switching sources"):
            st.caption("Keep useful details here or in the structured fields above before switching. Saved answers take precedence. Legacy weekly counts and rest definitions never override the current calendar rules.")
            for source in legacy_personal_context():
                st.caption(source['source'])
                st.code(source['text'], language=None)
            reviewed = st.checkbox("Use saved profile only — I have preserved the relevant legacy preferences",
                value=original.legacy_preferences_reviewed, key=f"{prefix}_legacy_reviewed")
            st.caption("Until selected and saved, legacy preferences remain available as fallback. The files are never deleted.")
        st.markdown("**Recurring fixed commitments**")
        st.caption("Saving adds classes to the selected current/future week. Other weeks get their classes when opened. Changes update upcoming untouched calendar entries; accepted, completed, past or individually edited workouts stay as saved. Delete a calendar occurrence to skip it; remove the template to stop the series.")
        commitments = [_commitment_fields(item, prefix) for item in (*original.commitments, None)]
        st.markdown("**Current limitations**")
        limitations = []
        for item in original.limitations:
            st.write(f"{item.description} · reported {item.reported_on}" +
                     (f" · cleared {item.cleared_on}" if item.cleared_on else ""))
            value = item.model_dump()
            if item.cleared_on is None:
                if item.review_on:
                    st.caption(f"Review date: {item.review_on}. It does not automatically clear this limitation.")
                if st.checkbox("Explicitly clear this limitation", key=f"{prefix}_clear_{item.id}"):
                    value["cleared_on"] = date.today()
            limitations.append(value)
        new_limitation = st.text_input("Add a limitation (optional; not a diagnosis)", key=f"{prefix}_limitation")
        review_on = st.date_input("Review new limitation on (optional)", value=None, min_value=date.today(),
                                  key=f"{prefix}_review_on")
        submitted = st.form_submit_button("Save training profile")

    if submitted:
        try:
            if new_limitation.strip():
                limitations.append({"description": new_limitation, "reported_on": date.today(), "review_on": review_on})
            profile = TrainingProfile(
                mileage=None if clear_mileage or average is None else {"average_km_per_week": average, "period_end": period_end},
                recent_run_frequency=None if clear_frequency or frequency is None else {"runs_per_week": frequency, "period_end": frequency_end},
                longest_run=None if clear_longest or longest is None else {"distance_km": longest, "performed_on": longest_date},
                running_benchmark=None if clear_benchmark or benchmark_distance is None else {
                    "distance": benchmark_distance, "elapsed_seconds": parse_finish_time(benchmark_time),
                    "kind": benchmark_kind, "as_of": benchmark_date},
                additional_preferences=additional, legacy_preferences_reviewed=reviewed,
                gym_access=gym, unavailable_equipment=tuple(unavailable), familiarity=familiarity, **choices,
                dance_demands=tuple(demands) if known_demand == "Specify below" else None,
                available_weekdays=tuple(sorted(days)) if known_days == "Specify days below" else None,
                preferred_session_minutes=duration, commitments=tuple(c for c in commitments if c),
                limitations=tuple(limitations))
            with session_factory.begin() as session:
                _, notices = save_profile_and_sync_calendar(session, profile,
                    expected_revision=editor["revision"], week_start=week_start, as_of=date.today())
        except ValidationError as error:
            for detail in error.errors():
                st.error(detail["msg"].removeprefix("Value error, "))
        except Exception as error:
            st.error(f"Could not save training profile: {error}")
        else:
            _close_editor()
            refresh("Training profile saved; recurring classes applied to the calendar. Older drafts may need regeneration. " + ' '.join(notices))


def render_training_profile(session_factory, week_start):
    with st.expander("Training profile and context", expanded=bool(st.session_state.get("profile_panel_open"))):
        st.caption("Saved answers inform AI proposals. Saving never changes accepted workouts or weekly targets.")
        try:
            with session_factory() as session:
                saved = get_training_profile(session)
        except Exception:
            st.warning("Profile storage is unavailable. Check the database connection and apply the latest Alembic migration.")
            return
        if saved:
            st.caption(f"Saved profile · revision {saved.revision} · updated {saved.updated_at.date()}")
            if saved.profile.mileage:
                report = saved.profile.mileage
                st.write(f"Self-reported running: {report.average_km_per_week:g} km/week, {report.period_start} to {report.period_end}.")
            else:
                st.write("Average weekly running distance: not sure / not supplied.")
            st.write(f"Equipment: {GYMS[saved.profile.gym_access]}")
            st.caption("Personal context: saved profile only." if saved.profile.legacy_preferences_reviewed else
                       "Personal context: saved profile plus legacy fallback until reviewed.")
            if saved.profile.running_benchmark:
                benchmark = saved.profile.running_benchmark
                st.write(f"Self-reported benchmark: {benchmark.distance} in {format_finish_time(benchmark.elapsed_seconds)} · {benchmark.kind} · {benchmark.as_of}.")
            st.caption(f"{len(saved.profile.commitments)} recurring class(es); applied when saving or opening a current/future training week.")
        if st.button("Edit training profile"):
            _open_editor(saved)
            st.rerun()
        if st.session_state.get("profile_editor"):
            _render_editor(session_factory, saved, week_start)
        if st.button("Show saved planning context"):
            st.session_state.profile_panel_open = True
            st.session_state.profile_show_context = True
        if st.session_state.get("profile_show_context"):
            if st.button("Hide saved planning context"):
                st.session_state.profile_show_context = False
                st.rerun()
            try:
                selected = st.session_state.get(f"training_accepted_plan_{week_start}")
                with session_factory() as session:
                    context = build_training_context(session, week_start, as_of=date.today(),
                        accepted_plan_id=UUID(selected) if selected else None)
                st.info(
                    "Shared athlete-state and running-policy preview. This is not the current "
                    "weekly planner snapshot. Creating a four-week outlook separately freezes "
                    "the facts used by its running plan."
                )
                st.write(
                    f"Factual cutoff: {context.factual_cutoff} · "
                    f"rolling outlook: {context.outlook_horizon.start_date} to "
                    f"{context.outlook_horizon.end_date}. All weeks are detailed; Week 1 is "
                    "actionable and Weeks 2–4 are provisional."
                )
                state = context.athlete_state
                st.write(
                    f"Known facts: {len(state.declared_baseline)} self-reported baseline observation(s), "
                    f"{len(state.capability_observations)} capability observation(s), "
                    f"{len(state.actual_exposures)} completed training record(s), "
                    f"{len(state.recovery_observations)} recovery check-in(s), and "
                    f"{len(state.future_commitments)} separate future commitment(s)."
                )
                for finding in state.missing_data:
                    st.info(f"{finding.message} [{finding.code}]")
                policy = context.running_policy_preview
                pace_profile = policy.pace_profile
                if pace_profile is not None:
                    st.write(
                        f"Running pace model: {pace_profile.policy_id} · "
                        f"self-reported {pace_profile.benchmark_kind.replace('_', ' ')} "
                        f"{pace_profile.benchmark_distance} from {pace_profile.benchmark_observed_on} · "
                        f"{pace_profile.freshness}."
                    )
                    for band in pace_profile.bands:
                        st.write(
                            f"{band.key.replace('_', ' ').title()}: "
                            f"{_pace(band.pace.fastest_seconds_per_km)}–"
                            f"{_pace(band.pace.slowest_seconds_per_km)} · "
                            f"RPE {band.effort.minimum}–{band.effort.maximum}"
                        )
                for unknown in policy.unknowns:
                    st.info(unknown)
                st.caption(
                    f"Purposeful running template catalog: {len(policy.templates)} reviewed options. "
                    "The saved outlook applies a conservative subset and records why it selected each structure."
                )
                st.json({
                    "athlete_state": state.model_dump(mode="json"),
                    "outlook_horizon": context.outlook_horizon.model_dump(mode="json"),
                    "running_policy_preview": policy.model_dump(mode="json"),
                }, expanded=False)
                st.caption(
                    "Prescribed intensity and quantities appear only inside commitment/prescription context. "
                    "Actual exposure contains only explicitly recorded actual or perceived fields."
                )
                st.caption("Current production planner context (shown separately below):")
                for finding in context.missing:
                    st.info(finding)
                for finding in context.planning_profile['findings']:
                    if finding not in context.missing:
                        st.info(finding)
                constraints = context.planning_profile['constraints']
                if constraints['unresolved_exclusions']:
                    st.warning("Clarify excluded movements using catalog exercise names or patterns: "
                               + ', '.join(constraints['unresolved_exclusions']))
                st.json(context.planning_profile, expanded=False)
                st.write("Active goals: " + (", ".join(g.title for g in context.goals if g.status == "active") or "none"))
                st.write(f"Selected week: {week_start} · {len(context.week.requests)} dated calendar input(s). These are not actual metrics.")
                st.json(context.week.targets.model_dump(mode="json"), expanded=False)
                st.markdown(context.feedback)
            except Exception as error:
                st.error(f"Could not load saved context: {error}")
