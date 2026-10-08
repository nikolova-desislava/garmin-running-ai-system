"""Guided setup, shared rhythm, commitments, and one four-week acceptance."""
from datetime import date, timedelta
from uuid import uuid4

import streamlit as st

from garmin_training.calendar_request_service import create_workout_request, list_workout_requests
from garmin_training.goals import list_goals
from garmin_training.plan_workflow import (
    GOALS, PlanConfiguration, PlanPreview, WeeklyRhythm, WeekOverride,
    build_plan_preview, accept_plan_preview, saved_plan_configuration,
)
from garmin_training.recurring_calendar import save_profile_and_sync_calendar, sync_recurring_week
from garmin_training.training_profile import TrainingProfile, get_training_profile, save_training_profile
from garmin_training.ui.state import refresh, navigate
from garmin_training.ui.training_profile import GYMS, DAYS, render_training_profile
from garmin_training.weekly_targets import week_start_for


def _advance(step):
    st.session_state.plan_step = step
    st.rerun()


def _preview(factory, config, *, changed_week=None):
    # Materialize only explicitly saved recurring commitments, through the
    # existing idempotent ledger, before freezing the preview inputs.
    with factory.begin() as session:
        notices = []
        for offset in range(4):
            notices.extend(sync_recurring_week(session, config.start_date + timedelta(days=7 * offset), as_of=date.today()))
    for notice in dict.fromkeys(notices):
        st.info(notice)
    with factory() as session:
        preview = build_plan_preview(session, config, changed_week=changed_week)
    st.session_state.plan_preview = preview.model_dump(mode="json")
    st.session_state.plan_config = config.model_dump(mode="json")
    _advance(3)


def _setup(factory, selected_week):
    with factory() as session:
        saved = get_training_profile(session)
    frozen = st.session_state.setdefault("plan_setup_source", {
        "revision": saved.revision if saved else 0,
        "profile": (saved.profile if saved else TrainingProfile()).model_dump(mode="json"),
    })
    profile = TrainingProfile.model_validate(frozen["profile"])
    if frozen["revision"] != (saved.revision if saved else 0):
        st.warning("Your saved profile changed. Reload the summary before continuing.")
        if st.button("Reload setup summary"):
            st.session_state.pop("plan_setup_source", None)
            st.rerun()
    st.write("Confirm your starting point. Your other saved preferences and limitations are reused.")
    with st.form("plan_short_setup"):
        mileage = st.number_input("Recent average running km/week (optional)", min_value=0.0,
            value=profile.mileage.average_km_per_week if profile.mileage else None)
        frequency = st.number_input("Recent runs/week (optional)", min_value=0, max_value=7,
            value=profile.recent_run_frequency.runs_per_week if profile.recent_run_frequency else None)
        gym = st.selectbox("Equipment access", list(GYMS), index=list(GYMS).index(profile.gym_access), format_func=GYMS.get)
        st.caption("Blank running values mean unknown. Set a dated benchmark in the full profile for pace targets.")
        if profile.running_benchmark:
            st.write(f"Saved pace benchmark: {profile.running_benchmark.distance} · {profile.running_benchmark.as_of}")
        if profile.limitations:
            st.write("Saved limitations: " + "; ".join(item.description for item in profile.limitations if item.cleared_on is None))
        submitted = st.form_submit_button("Continue to weekly rhythm", type="primary")
    with st.expander("Full profile, benchmark, preferences and limitations"):
        render_training_profile(factory, selected_week)
    if submitted:
        content = profile.model_dump(mode="json")
        for field, value, quantity in (("mileage", mileage, "average_km_per_week"),
                                       ("recent_run_frequency", frequency, "runs_per_week")):
            old = content[field]
            if value is None:
                content[field] = None
            elif old is None or old[quantity] != value:
                content[field] = {quantity: value, "period_end": (date.today() - timedelta(days=1)).isoformat()}
        content["gym_access"] = gym
        with factory.begin() as session:
            save_training_profile(session, content, expected_revision=frozen["revision"])
        st.session_state.pop("plan_setup_source", None)
        _advance(1)


def _rhythm(factory, selected_week):
    saved_config = st.session_state.get("plan_config")
    with factory() as session:
        active_goals = [g for g in list_goals(session) if g.status == "active" and g.focus_key in GOALS]
    config = PlanConfiguration.model_validate(saved_config) if saved_config else PlanConfiguration(
        start_date=max(selected_week, week_start_for(date.today())),
        primary_goal=active_goals[0].focus_key if active_goals else "running.performance")
    with st.form("plan_rhythm"):
        start = st.date_input("Start week", value=config.start_date)
        st.caption("Four weeks, with detailed workouts throughout. Start dates use the containing Monday.")
        goal = st.selectbox("Primary goal", list(GOALS), index=list(GOALS).index(config.primary_goal), format_func=GOALS.get)
        secondary = st.selectbox("Secondary goal (optional)", [None, *GOALS],
            index=[None, *GOALS].index(config.secondary_goal), format_func=lambda key: GOALS.get(key, "None"))
        counts = {}
        for field, label in (("run_days", "Runs per week"), ("strength_days", "Strength / HYROX per week")):
            options = ["Auto", *range(8)]
            value = getattr(config.rhythm, field)
            choice = st.selectbox(label, options, index=options.index("Auto" if value is None else value))
            counts[field] = None if choice == "Auto" else choice
        st.caption("These defaults apply to all four weeks. Auto starts at two of each and accounts for commitments and capacity; 0 means none.")
        submitted = st.form_submit_button("Continue to commitments", type="primary")
    if submitted:
        config = PlanConfiguration(start_date=week_start_for(start), primary_goal=goal, secondary_goal=secondary,
                                   rhythm=WeeklyRhythm(**counts))
        st.session_state.plan_config = config.model_dump(mode="json")
        _advance(2)


def _commitments(factory):
    config = PlanConfiguration.model_validate(st.session_state.plan_config)
    with factory() as session:
        saved = get_training_profile(session)
        requests = [r for i in range(4) for r in list_workout_requests(session, config.start_date + timedelta(days=7 * i))]
    st.write("Your saved commitments are included. Add dance, classes or other activities here; the planner will not invent them.")
    if saved:
        for item in saved.profile.commitments:
            intensity = getattr(item.workout, "intensity", None)
            st.write(f"{item.name} · {DAYS[item.weekday]} · { {'hard': 'High'}.get(intensity, intensity or 'Intensity unspecified') }")
    if requests:
        st.dataframe([{"Date": r.request_date, "Activity": getattr(r.workout, "description", None) or r.workout.activity_type,
                       "Intensity": getattr(r.workout, "intensity", None)} for r in requests], hide_index=True)
    with st.form("plan_other_commitment", clear_on_submit=True):
        name = st.text_input("Other activity name", placeholder="Dance class, climbing, cycling…")
        day = st.date_input("Activity date", value=max(date.today(), config.start_date),
                            min_value=config.start_date, max_value=config.end_date)
        repeat = st.checkbox("Repeat weekly during this plan")
        intensity = st.selectbox("Activity intensity", ["easy", "moderate", "hard"],
                                 format_func=lambda value: {"easy": "Easy", "moderate": "Moderate", "hard": "High"}[value])
        duration = st.number_input("Duration in minutes (optional)", min_value=1.0, value=None)
        add = st.form_submit_button("Save commitment")
    if add:
        workout = {"activity_type": "other", "description": name, "intensity": intensity, "duration_min": duration}
        with factory.begin() as session:
            if repeat:
                current = get_training_profile(session)
                profile = current.profile if current else TrainingProfile()
                content = profile.model_dump(mode="json")
                content["commitments"].append(dict(id=str(uuid4()), name=name, weekday=day.weekday(),
                    workout=workout, starts_on=day.isoformat(), ends_on=config.end_date.isoformat()))
                save_profile_and_sync_calendar(session, content, expected_revision=current.revision if current else 0,
                                               week_start=week_start_for(day), as_of=date.today())
            else:
                create_workout_request(session, {"week_start": week_start_for(day), "request_date": day, "workout": workout})
        st.rerun()
    st.caption("Existing commitments can also be edited or removed from the calendar; recurring series are in Training setup.")
    if st.button("Build plan preview", type="primary"):
        _preview(factory, config)


def _review(factory):
    preview = PlanPreview.model_validate(st.session_state.plan_preview)
    st.write(f"{GOALS[preview.configuration.primary_goal]} · {preview.configuration.start_date}–{preview.configuration.end_date}")
    for note in preview.notes:
        st.caption(note)
    for index, (plan, target) in enumerate(zip(preview.plans, preview.resolved_targets)):
        with st.expander(f"Week {index + 1} · {plan['week_start']} · {target.run_days} runs / {target.strength_days} strength", expanded=index == 0):
            running = preview.outlook.running_trajectory.weeks[index]
            st.caption(f"Running stage: {running.progression_stage}")
            for item in plan["sessions"]:
                st.markdown(f"**{item['date']} · {item['session']}**")
                distance = (item.get("workout") or {}).get("distance_km")
                if distance is not None:
                    st.write(f"{distance:g} km")
                if item.get("run_format"):
                    st.write(item["run_format"])
                if item["exercises"]:
                    st.dataframe(item["exercises"], hide_index=True)
                if item.get("calendar_request_id"):
                    st.caption("Your saved commitment")
    st.caption("Accept once to put all four weeks in your calendar. Future workouts can be revised; completed work stays protected.")
    if st.button("Accept plan and add to calendar", type="primary"):
        with factory.begin() as session:
            accept_plan_preview(session, preview)
        st.session_state.pop("plan_step", None)
        st.session_state.pop("plan_preview", None)
        if preview.changed_week is None:
            navigate(preview.configuration.start_date)
        refresh("Week updated. Other weeks were preserved." if preview.changed_week else
                "Plan accepted. All four weeks are in the calendar.")


def render_plan_workflow(factory, selected_week):
    with factory() as session:
        config = saved_plan_configuration(session, selected_week)
    if config:
        st.caption(f"Plan: {GOALS[config.primary_goal]} · {config.start_date}–{config.end_date}")
        with st.expander("Change this week"):
            st.caption("Preview changes to this week's counts. Other weeks keep their accepted workouts.")
            with st.form(f"plan_override_{selected_week}"):
                values = {}
                for field, label in (("run_days", "Runs this week"), ("strength_days", "Strength / HYROX this week")):
                    value = getattr(config.rhythm_for(selected_week), field)
                    options = ["Auto", *range(8)]
                    chosen = st.selectbox(label, options, index=options.index(value if value is not None else "Auto"))
                    values[field] = None if chosen == "Auto" else chosen
                change = st.form_submit_button("Preview week changes")
            if change:
                try:
                    updated = config.model_copy(update={"overrides": (*[x for x in config.overrides if x.week_start != selected_week],
                                                                      WeekOverride(week_start=selected_week, **values))})
                    _preview(factory, updated, changed_week=selected_week)
                except Exception as error:
                    st.error(f"Could not preview changes: {error}")
    if "plan_step" not in st.session_state:
        if st.button("Create plan", type="primary"):
            st.session_state.pop("plan_config", None)
            st.session_state.pop("plan_setup_source", None)
            _advance(0)
        return
    step = st.session_state.plan_step
    st.subheader(f"Create plan · {['Training setup', 'Weekly rhythm', 'Commitments', 'Review'][step]}")
    if st.button("Close plan setup"):
        st.session_state.pop("plan_step", None)
        st.rerun()
    if step > 0 and st.button("Back"):
        _advance(step - 1)
    try:
        if step == 0:
            _setup(factory, selected_week)
        elif step == 1:
            _rhythm(factory, selected_week)
        elif step == 2:
            _commitments(factory)
        else:
            _review(factory)
    except Exception as error:
        st.error(f"Could not create plan: {error}")
