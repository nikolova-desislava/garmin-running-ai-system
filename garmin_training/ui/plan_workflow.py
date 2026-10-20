"""Focused guided setup, commitment management, review, and acceptance."""
from datetime import date, time, timedelta
from html import escape
from uuid import uuid4

import streamlit as st

from garmin_training.calendar_request_service import create_workout_request, list_workout_requests
from garmin_training.calendar_completion import complete_workout_request, request_completion_dates
from garmin_training.calendar_component import COLORS
from garmin_training.goals import list_goals
from garmin_training.plan_workflow import (
    AUTO_RHYTHMS, GOALS, PlanConfiguration, PlanPreview, WeeklyRhythm, WeekOverride,
    accept_plan_preview, build_plan_preview, remove_fixed_commitment,
    saved_plan_configuration,
)
from garmin_training.joint_schedule import OpenAIScheduleSelector
from garmin_training.planning_lifecycle import plan_version_to_json
from garmin_training.recurring_calendar import (
    recurring_occurrences, save_profile_and_sync_calendar, sync_recurring_week,
)
from garmin_training.training_outlook import TrainingOutlookRevision
from garmin_training.training_profile import TrainingProfile, get_training_profile
from garmin_training.training_workspace import load_training_week
from garmin_training.ui.state import navigate, open_workspace, refresh
from garmin_training.ui.training_profile import DAYS
from garmin_training.weekly_targets import week_start_for
from garmin_training.assistant_context import load_week_context, preview_context
from garmin_training.ui.assistant import render_assistant_panel


STEPS = ("Starting point", "Weekly schedule", "Commitments", "Review")


def _styles():
    st.markdown(
        """
        <style>
        .gt-plan-hero {padding:1.15rem 1.3rem;border:1px solid rgba(92,118,255,.24);
          border-radius:18px;margin:.35rem 0 1rem;background:linear-gradient(135deg,rgba(94,92,230,.13),rgba(25,174,160,.08));}
        .gt-plan-kicker {font-size:.76rem;font-weight:750;letter-spacing:.09em;text-transform:uppercase;color:#6f77d8;margin-bottom:.35rem;}
        .gt-plan-hero h3 {margin:0 0 .3rem;font-size:1.25rem}.gt-plan-hero p{margin:0;opacity:.76}
        .gt-stepper {display:grid;grid-template-columns:repeat(4,1fr);gap:.45rem;margin:.4rem 0 1.2rem;}
        .gt-step {padding:.7rem .55rem;border-radius:12px;text-align:center;font-size:.82rem;border:1px solid rgba(128,128,128,.22);opacity:.62;}
        .gt-step.done {opacity:.82;background:rgba(25,174,160,.08)}
        .gt-step.active {opacity:1;color:white;border-color:transparent;background:linear-gradient(120deg,#655fd6,#3b83c4);box-shadow:0 7px 20px rgba(71,90,190,.2)}
        .gt-pill {display:inline-block;padding:.22rem .55rem;margin:.1rem .25rem .1rem 0;border-radius:999px;font-size:.76rem;font-weight:650;background:rgba(101,95,214,.12);color:#6863c5;}
        .gt-pill.fixed {background:rgba(210,139,52,.13);color:#a36518}.gt-pill.done{background:rgba(40,150,104,.13);color:#26865e}
        .gt-session-chip {padding:.38rem .45rem;border-radius:8px;margin:.25rem 0;font-size:.74rem;line-height:1.2;border-left:4px solid;}
        .gt-grid-day {font-size:.72rem;opacity:.65;text-transform:uppercase;letter-spacing:.04em;margin-bottom:.25rem}
        @media (max-width:700px){.gt-stepper{grid-template-columns:repeat(2,1fr)}}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _advance(step):
    st.session_state.plan_step = step
    st.rerun()


def _close():
    for key in ("plan_step", "plan_preview", "plan_config", "plan_setup_source", "plan_start_on"):
        st.session_state.pop(key, None)
    st.rerun()


def _stepper(step):
    cells = []
    for index, label in enumerate(STEPS):
        state = "active" if index == step else "done" if index < step else ""
        marker = "✓" if index < step else str(index + 1)
        cells.append(f'<div class="gt-step {state}">{marker}&nbsp;&nbsp;{escape(label)}</div>')
    st.markdown('<div class="gt-stepper">' + "".join(cells) + "</div>", unsafe_allow_html=True)


def _rhythm_text(value):
    return "Auto" if value is None else str(value)


def _intensity_text(value):
    return {"hard": "High", "very_easy": "Very easy", None: "Unspecified"}.get(
        value, str(value).replace("_", " ").title()
    )


def _commitment_name(workout, recurring_name=None):
    if recurring_name:
        return recurring_name
    if workout.activity_type == "run":
        return f"{workout.subtype.replace('_', ' ').title()} run" if workout.subtype else "Run"
    if workout.activity_type == "strength":
        if workout.subtype == "hyrox":
            return "HYROX"
        return (f"{workout.subtype.replace('_', ' ').title()} strength"
                if workout.subtype else "Strength")
    return (getattr(workout, "description", None)
            or workout.activity_type.replace("_", " ").title())


def _configuration_summary(config):
    secondary = f" + {GOALS[config.secondary_goal]}" if config.secondary_goal else ""
    st.markdown(
        f'<span class="gt-pill">{escape(GOALS[config.primary_goal] + secondary)}</span>'
        f'<span class="gt-pill">starts {config.actionable_from:%d %b}</span>'
        f'<span class="gt-pill">{config.start_date:%d %b}–{config.end_date:%d %b %Y}</span>'
        f'<span class="gt-pill">{_rhythm_text(config.rhythm.run_days)} runs</span>'
        f'<span class="gt-pill">{_rhythm_text(config.rhythm.strength_days)} strength / HYROX</span>',
        unsafe_allow_html=True,
    )


def _preview(factory, config, *, changed_week=None):
    with factory.begin() as session:
        notices = []
        for offset in range(4):
            notices.extend(sync_recurring_week(
                session, config.start_date + timedelta(days=7 * offset), as_of=date.today()
            ))
    for notice in dict.fromkeys(notices):
        st.info(notice)
    try:
        schedule_selector = OpenAIScheduleSelector()
    except RuntimeError:
        schedule_selector = None
    with factory() as session:
        preview = build_plan_preview(
            session, config, changed_week=changed_week, schedule_selector=schedule_selector,
        )
    st.session_state.plan_preview = preview.model_dump(mode="json")
    st.session_state.plan_config = config.model_dump(mode="json")
    _advance(3)


def _next_monday(value):
    return value + timedelta(days=(-value.weekday()) % 7)


def _setup(factory, selected_week):
    with factory() as session:
        saved = get_training_profile(session)
    profile = saved.profile if saved else TrainingProfile()
    st.subheader("Confirm your starting point")
    st.caption("This is a read-only summary. Profile is the single place for editing saved personal context.")
    saved_config = st.session_state.get("plan_config")
    config = PlanConfiguration.model_validate(saved_config) if saved_config else None
    requested_start = st.session_state.get(
        "plan_start_on",
        max(date.today(), config.actionable_from) if config else max(date.today(), selected_week),
    )
    initial_start = _next_monday(max(date.today(), requested_start))
    start_on = st.date_input(
        "Plan starts on", value=initial_start, min_value=date.today(), format="YYYY-MM-DD",
        help="Four-week plans use complete Monday-Sunday weeks. Manage the current partial week in Training.",
    )
    st.session_state.plan_start_on = start_on
    monday_start = start_on.weekday() == 0
    if not monday_start:
        st.warning(f"Choose a Monday. The next available plan start is {_next_monday(start_on):%A %d %b}.")
    mileage_col, longest_col, benchmark_col = st.columns(3)
    mileage_col.metric(
        "Recent running",
        f"{profile.mileage.average_km_per_week:g} km/week" if profile.mileage else "Unknown",
    )
    longest_col.metric(
        "Longest recent run",
        f"{profile.longest_run.distance_km:g} km" if profile.longest_run else "Unknown",
    )
    benchmark_col.metric(
        "Running PR", profile.running_benchmark.distance.upper() if profile.running_benchmark else "Unknown",
    )
    with st.container(border=True):
        if profile.running_benchmark:
            benchmark = profile.running_benchmark
            st.markdown(f"**Saved benchmark:** {benchmark.distance} · {benchmark.as_of} · {benchmark.kind.title()}")
        else:
            st.markdown("**Saved benchmark:** Unknown")
        st.caption(f"{len(profile.commitments)} recurring commitment(s) saved. Unknown values remain unknown, never zero.")
    edit, _, onward = st.columns([1.2, 4, 1.8])
    edit.button(
        "Edit profile", width="stretch", on_click=open_workspace,
        args=("Profile",), kwargs={"open_profile": True},
    )
    if onward.button(
        "Continue to weekly schedule", type="primary", width="stretch", disabled=not monday_start,
    ):
        _advance(1)


def _rhythm(factory, selected_week):
    saved_config = st.session_state.get("plan_config")
    with factory() as session:
        active_goals = [g for g in list_goals(session) if g.status == "active" and g.focus_key in GOALS]
    selected_start = st.session_state.get("plan_start_on", max(date.today(), selected_week))
    config = PlanConfiguration.model_validate(saved_config) if saved_config else PlanConfiguration(
        start_date=week_start_for(selected_start), start_on=selected_start,
        primary_goal=active_goals[0].focus_key if active_goals else "running.performance",
    )
    st.subheader("Set one rhythm for the whole plan")
    st.caption("Individual weeks can be adjusted later without rebuilding the other three.")
    with st.form("plan_rhythm"):
        goal_col, secondary_col = st.columns(2)
        goal = goal_col.selectbox(
            "Primary goal", list(GOALS), index=list(GOALS).index(config.primary_goal), format_func=GOALS.get,
        )
        secondary = secondary_col.selectbox(
            "Secondary goal (optional)", [None, *GOALS], index=[None, *GOALS].index(config.secondary_goal),
            format_func=lambda key: GOALS.get(key, "None"),
        )
        run_col, strength_col = st.columns(2)
        counts = {}
        for column, field, label in (
            (run_col, "run_days", "Runs per week"),
            (strength_col, "strength_days", "Strength / HYROX per week"),
        ):
            options = ["Auto", *range(8)]
            value = getattr(config.rhythm, field)
            choice = column.selectbox(label, options, index=options.index("Auto" if value is None else value))
            counts[field] = None if choice == "Auto" else choice
        defaults = AUTO_RHYTHMS[goal]
        st.caption(
            f"Auto starts from {defaults['run']} run(s) and {defaults['strength']} Strength/HYROX "
            "session(s) for the primary goal, then preserves fixed commitments and adapts to remaining capacity. "
            "Exact 0 means none."
        )
        if counts["run_days"] == 1:
            st.warning(
                "One run cannot cover the usual endurance and quality structure. RunSage recommends "
                "at least two runs when running improvement matters; a one-run plan uses one familiar "
                "aerobic/endurance session instead of squeezing the full weekly mileage into it."
            )
        submitted = st.form_submit_button("Continue to commitments", type="primary")
    if submitted:
        config = PlanConfiguration(
            start_date=week_start_for(selected_start), start_on=selected_start,
            primary_goal=goal, secondary_goal=secondary,
            rhythm=WeeklyRhythm(**counts),
        )
        st.session_state.plan_config = config.model_dump(mode="json")
        _advance(2)


def _remove_series(factory, template_id, config):
    with factory.begin() as session:
        current = get_training_profile(session)
        if current is None:
            raise ValueError("The recurring commitment no longer exists.")
        content = current.profile.model_dump(mode="json")
        before = len(content["commitments"])
        content["commitments"] = [
            item for item in content["commitments"] if str(item["id"]) != str(template_id)
        ]
        if len(content["commitments"]) == before:
            raise ValueError("The recurring commitment changed elsewhere. Reload this step.")
        _, notices = save_profile_and_sync_calendar(
            session, content, expected_revision=current.revision,
            week_start=config.start_date, as_of=date.today(),
        )
    return notices


def _commitments(factory):
    config = PlanConfiguration.model_validate(st.session_state.plan_config)
    with factory() as session:
        saved = get_training_profile(session)
        requests = [
            request for index in range(4)
            for request in list_workout_requests(session, config.start_date + timedelta(days=7 * index))
        ]
        completion_dates = request_completion_dates(session, [item.id for item in requests], as_of=date.today())
        occurrence_refs = recurring_occurrences(session, [item.id for item in requests])

    unresolved = [item for item in requests if item.request_date < date.today() and item.id not in completion_dates]
    requests = [item for item in requests
                if item.request_date >= date.today()
                and item.id not in completion_dates
                and item.request_date >= config.actionable_from]

    st.subheader("Plan around real-life commitments")
    st.caption("Only activities you save here are included. The planner never invents classes or dance sessions.")
    if unresolved:
        st.markdown("#### This week so far")
        st.warning("Confirm older calendar entries before building the plan. They will never be assumed completed.")
        for request in unresolved:
            with st.container(border=True):
                details, completed, remove = st.columns([4, 1.2, 1], vertical_alignment="center")
                details.markdown(
                    f"**{request.workout.activity_type.replace('_', ' ').title()} · "
                    f"{request.request_date:%a, %d %b}**"
                )
                if completed.button("Completed", key=f"reconcile_complete_{request.id}", width="stretch"):
                    with factory.begin() as session:
                        complete_workout_request(session, request.id, expected=request.model_dump(mode="json"))
                    st.rerun()
                if remove.button("Remove", key=f"reconcile_remove_{request.id}", width="stretch"):
                    with factory.begin() as session:
                        remove_fixed_commitment(session, request.id, as_of=date.today())
                    st.rerun()
    series = list(saved.profile.commitments) if saved else []
    if series:
        st.markdown("#### Recurring commitments")
        for item in series:
            with st.container(border=True):
                details, action = st.columns([5, 1.25], vertical_alignment="center")
                intensity = _intensity_text(getattr(item.workout, "intensity", None))
                duration = getattr(item.workout, "duration_min", None)
                schedule = f"Every {DAYS[item.weekday]} · {intensity}"
                if duration is not None:
                    schedule += f" · {duration:g} min"
                details.markdown(f"**{item.name}**")
                details.caption(schedule)
                if action.button("Remove series", key=f"remove_series_{item.id}", width="stretch"):
                    try:
                        notices = _remove_series(factory, item.id, config)
                    except Exception as error:
                        st.error(f"Could not remove series: {error}")
                    else:
                        for notice in notices:
                            st.info(notice)
                        st.session_state.pop("plan_preview", None)
                        st.rerun()

    st.markdown("#### Dated commitments in this plan")
    if not requests:
        st.info("No dated commitments yet. Add one below, or continue with an open schedule.")
    for request in requests:
        reference = occurrence_refs.get(request.id)
        name = _commitment_name(request.workout, reference.name if reference else None)
        intensity = _intensity_text(getattr(request.workout, "intensity", None))
        duration = getattr(request.workout, "duration_min", None)
        distance = getattr(request.workout, "distance_km", None)
        with st.container(border=True):
            details, action = st.columns([5, 1.25], vertical_alignment="center")
            details.markdown(f"**{name}**")
            line = f"{request.request_date:%a, %d %b} · {intensity}"
            if duration is not None:
                line += f" · {duration:g} min"
            if distance is not None:
                line += f" · {distance:g} km"
            details.caption(line)
            tag = "Recurring occurrence" if reference else "Fixed commitment"
            details.markdown(f'<span class="gt-pill fixed">{tag}</span>', unsafe_allow_html=True)
            label = "Skip this date" if reference else "Remove"
            if action.button(label, key=f"remove_commitment_{request.id}", width="stretch"):
                try:
                    with factory.begin() as session:
                        remove_fixed_commitment(session, request.id, as_of=date.today())
                except Exception as error:
                    st.error(f"Could not remove commitment: {error}")
                else:
                    st.session_state.pop("plan_preview", None)
                    st.rerun()

    with st.container(border=True):
        st.markdown("#### Add a commitment")
        st.caption("Choose a planned workout or add another activity. It can be one-off or weekly for this plan.")
        commitment_type = st.selectbox(
            "Commitment type",
            ("other", "run", "strength", "hyrox"),
            format_func=lambda value: {
                "other": "Other activity", "run": "Run", "strength": "Strength", "hyrox": "HYROX",
            }[value],
            key="plan_commitment_type",
        )
        with st.form("plan_commitment", clear_on_submit=True):
            name = (st.text_input("Other activity name", placeholder="Dance class, climbing, cycling…")
                    if commitment_type == "other" else "")
            run_subtype = None
            strength_subtype = None
            distance = None
            if commitment_type == "run":
                run_subtype = st.selectbox(
                    "Run type", ("easy", "long", "intervals", "tempo"),
                    format_func=lambda value: value.title(),
                )
                distance = st.number_input(
                    "Distance in km (optional)", min_value=0.1, value=None, step=0.5,
                )
            elif commitment_type == "strength":
                strength_subtype = st.selectbox(
                    "Strength focus", ("lower_body", "upper_body", "full_body"),
                    format_func=lambda value: value.replace("_", " ").title(),
                )
            date_col, intensity_col, duration_col = st.columns(3)
            day = date_col.date_input(
                "Activity date", value=max(date.today(), config.start_date),
                min_value=config.start_date, max_value=config.end_date,
            )
            intensity = intensity_col.selectbox(
                "Activity intensity", (["easy", "moderate", "hard"] if commitment_type == "other"
                                       else [None, "very_easy", "easy", "moderate", "hard", "variable"]),
                format_func=lambda value: _intensity_text(value),
            )
            duration = (duration_col.number_input("Duration in minutes (optional)", min_value=1.0, value=None)
                        if commitment_type != "run" else None)
            repeat = st.checkbox("Repeat weekly during this plan")
            add = st.form_submit_button("Save commitment")
        if add:
            if commitment_type == "other" and not name.strip():
                st.error("Add a short name for this commitment.")
                return
            if commitment_type == "run":
                workout = {"activity_type": "run", "subtype": run_subtype,
                           "distance_km": distance, "intensity": intensity}
                commitment_name = f"{run_subtype.title()} run"
            elif commitment_type in {"strength", "hyrox"}:
                subtype = "hyrox" if commitment_type == "hyrox" else strength_subtype
                workout = {"activity_type": "strength", "subtype": subtype,
                           "duration_min": duration, "intensity": intensity}
                commitment_name = ("HYROX" if subtype == "hyrox" else
                                   f"{subtype.replace('_', ' ').title()} strength")
            else:
                workout = {"activity_type": "other", "description": name.strip(),
                           "intensity": intensity, "duration_min": duration}
                commitment_name = name.strip()
            with factory.begin() as session:
                if repeat:
                    current = get_training_profile(session)
                    profile = current.profile if current else TrainingProfile()
                    content = profile.model_dump(mode="json")
                    content["commitments"].append({
                        "id": str(uuid4()), "name": commitment_name, "weekday": day.weekday(),
                        "workout": workout, "starts_on": day.isoformat(), "ends_on": config.end_date.isoformat(),
                    })
                    save_profile_and_sync_calendar(
                        session, content, expected_revision=current.revision if current else 0,
                        week_start=week_start_for(day), as_of=date.today(),
                    )
                else:
                    create_workout_request(session, {
                        "week_start": week_start_for(day), "request_date": day, "workout": workout,
                    })
            st.rerun()

    st.caption("Removing an accepted commitment creates a new calendar version. Completed work remains protected.")
    left, right = st.columns([4, 1.4], vertical_alignment="center")
    left.caption("The preview will coordinate generated workouts around the commitments shown above.")
    if right.button("Build plan preview", type="primary", width="stretch", disabled=bool(unresolved)):
        _preview(factory, config)


def _exercise_text(item):
    dose = []
    if item.get("sets") is not None:
        dose.append(str(item["sets"]))
    if item.get("reps") is not None:
        dose.append(str(item["reps"]))
    amount = " × ".join(dose)
    extras = [item.get(key) for key in ("duration", "distance", "rest", "notes") if item.get(key)]
    suffix = " · ".join([amount, *extras]) if amount or extras else ""
    return f"**{item.get('name', 'Exercise')}**" + (f" — {suffix}" if suffix else "")


def _distance_label(plan):
    distances = [
        (item.get("workout") or {}).get("distance_km")
        for item in plan["sessions"]
        if (item.get("workout") or {}).get("activity_type") == "run"
    ]
    known = [value for value in distances if value is not None]
    if distances and len(known) == len(distances):
        return f"{sum(known):g} km"
    if known:
        return f"{sum(known):g} known km + unknown"
    return "distance unknown"


def _week_label(index, plan):
    runs = sum(item["type"] == "run" for item in plan["sessions"])
    strength = sum(item["type"] in {"strength", "hyrox"} for item in plan["sessions"])
    return (
        f"Week {index + 1} · {date.fromisoformat(plan['week_start']):%d %b} · "
        f"{_distance_label(plan)} · {runs} runs · {strength} strength"
    )


def _session_category(item):
    workout = item.get("workout") or {}
    return workout.get("activity_type") or item.get("type") or "other"


def _session_chip(item):
    category = _session_category(item)
    color = COLORS.get(category, COLORS["other"])
    workout = item.get("workout") or {}
    amount = None
    if workout.get("distance_km") is not None:
        amount = f"{workout['distance_km']:g} km"
    elif item.get("duration_min") is not None:
        amount = f"{item['duration_min']:g} min"
    label = escape(item.get("session") or category.title())
    if amount:
        label += f"<br><span style='opacity:.68'>{escape(amount)}</span>"
    return (
        f"<div class='gt-session-chip' style='border-color:{color};background:{color}18'>"
        f"{label}</div>"
    )


def _render_plan_grid(plans):
    st.markdown("#### Four-week schedule")
    for index, plan in enumerate(plans):
        start = date.fromisoformat(plan["week_start"])
        columns = st.columns([1.15, *([1] * 7)])
        with columns[0].container(border=True):
            st.markdown(f"**Week {index + 1}**")
            st.caption(f"{start:%d %b} · {_distance_label(plan)}")
        sessions_by_day = {start + timedelta(days=offset): [] for offset in range(7)}
        for item in plan["sessions"]:
            day = date.fromisoformat(item["date"])
            if day in sessions_by_day:
                sessions_by_day[day].append(item)
        for offset, column in enumerate(columns[1:]):
            day = start + timedelta(days=offset)
            with column.container(border=True):
                st.markdown(f"<div class='gt-grid-day'>{day:%a %d}</div>", unsafe_allow_html=True)
                if sessions_by_day[day]:
                    for item in sessions_by_day[day]:
                        st.markdown(_session_chip(item), unsafe_allow_html=True)
                else:
                    st.caption("—")


def _render_session_card(item, outcome=None):
    with st.container(border=True):
        heading, badge = st.columns([5, 1], vertical_alignment="center")
        heading.markdown(f"**{date.fromisoformat(item['date']):%a, %d %b} · {item['session']}**")
        fixed_item = bool(item.get("calendar_request_id"))
        status = getattr(outcome, "status", None)
        label = {
            "completed": "COMPLETED", "modified": "CHANGED",
            "skipped": "SKIPPED", "moved": "MOVED",
        }.get(status, "FIXED" if fixed_item else "PLANNED")
        style = "done" if status in {"completed", "modified"} else "fixed" if fixed_item else ""
        badge.markdown(f'<span class="gt-pill {style}">{label}</span>', unsafe_allow_html=True)
        workout = item.get("workout") or {}
        facts = []
        if workout.get("distance_km") is not None:
            facts.append(f"{workout['distance_km']:g} km")
        if item.get("duration_min") is not None:
            facts.append(f"{item['duration_min']:g} min")
        if item.get("intensity") and item["intensity"] != "not_reported":
            facts.append(_intensity_text(item["intensity"]))
        if facts:
            st.caption(" · ".join(facts))
        if item.get("run_format"):
            parts = _run_format_parts(item["run_format"])
            if len(parts) == 1:
                st.write(parts[0])
            else:
                st.markdown("**Structure**")
                st.markdown("\n".join(f"- {part}" for part in parts))
        for exercise in item.get("exercises", []):
            st.markdown(_exercise_text(exercise))
        if fixed_item:
            st.caption("Saved commitment — generated training was arranged around it.")


def _run_format_parts(value):
    """Split saved run phases for display without changing their meaning."""
    return tuple(part.strip() for part in value.split("→") if part.strip())


def _render_week_details(index, plan, *, stage=None, outcomes=()):
    st.subheader(_week_label(index, plan))
    fixed = sum(bool(item.get("calendar_request_id")) for item in plan["sessions"])
    tags = (
        (f'<span class="gt-pill">{escape(stage.replace("_", " ").title())}</span>' if stage else "")
        + f'<span class="gt-pill">{len(plan["sessions"])} total sessions</span>'
        + (f'<span class="gt-pill fixed">{fixed} fixed</span>' if fixed else "")
    )
    st.markdown(tags, unsafe_allow_html=True)
    if not plan["sessions"]:
        st.info("No workouts are scheduled in this week.")
    for position, item in enumerate(plan["sessions"]):
        _render_session_card(item, outcomes[position] if position < len(outcomes) else None)


def _review(factory):
    preview = PlanPreview.model_validate(st.session_state.plan_preview)
    st.subheader("Review the complete four-week plan")
    _configuration_summary(preview.configuration)
    if preview.schedule_selection_source.startswith("llm:"):
        st.caption(
            "AI chose among schedules that already passed the deterministic constraints; "
            "it could not change workout content, counts, or fixed commitments."
        )
    else:
        st.caption("The lowest-penalty schedule that passed the deterministic constraints was used.")
    if preview.notes:
        st.caption("Auto counts were resolved separately for each week from completed work, commitments and remaining capacity.")
    if preview.configuration.actionable_from > preview.configuration.start_date:
        st.info(
            f"Week 1 is a partial bridge beginning {preview.configuration.actionable_from:%A %d %b}. "
            "Earlier workouts shown in that week are existing calendar records; newly generated running "
            "uses only the remaining dates and stays easy."
        )
    if any(target.run_days == 1 for target in preview.resolved_targets):
        st.warning(
            "A one-run week cannot preserve the normal endurance and quality structure. At least two runs "
            "are recommended when possible; the single session is capped by recent single-run experience."
        )

    edit_setup, edit_schedule, edit_commitments, _ = st.columns([1, 1, 1.15, 3])
    if edit_setup.button("Starting point", width="stretch"):
        _advance(0)
    if edit_schedule.button("Edit schedule", width="stretch"):
        _advance(1)
    if edit_commitments.button("Edit commitments", width="stretch"):
        _advance(2)

    _render_plan_grid(preview.plans)
    selected = st.radio(
        "Plan week", range(4), horizontal=True, label_visibility="collapsed",
        format_func=lambda index: f"Week {index + 1}", key="plan_preview_week",
    )
    stage = preview.outlook.running_trajectory.weeks[selected].progression_stage
    _render_week_details(selected, preview.plans[selected], stage=stage)
    render_assistant_panel(
        factory, preview_context(preview, selected), key="plan_preview_assistant", visible=True,
    )

    st.info("Accepting adds all four detailed weeks to the existing calendar. It does not mark any workout as completed.")
    back, rebuild, accept = st.columns([1.4, 1.4, 2.2])
    if back.button("Back to commitments", width="stretch"):
        _advance(2)
    if rebuild.button("Rebuild preview", width="stretch"):
        _preview(factory, preview.configuration, changed_week=preview.changed_week)
    if accept.button("Accept plan and add to calendar", type="primary", width="stretch"):
        with factory.begin() as session:
            accept_plan_preview(session, preview)
        st.session_state.pop("plan_step", None)
        st.session_state.pop("plan_preview", None)
        if preview.changed_week is None:
            navigate(preview.configuration.start_date)
        refresh(
            "Week updated. Other weeks were preserved." if preview.changed_week
            else "Plan accepted. All four weeks are in the calendar."
        )


def _adjust_week(factory, config, selected_week):
    with st.container(border=True):
        st.subheader(f"Adjust week of {selected_week:%d %b}")
        st.caption("Completed and fixed work will be preserved. Other weeks will not change.")
        with st.form(f"plan_override_{selected_week}"):
            run_col, strength_col = st.columns(2)
            values = {}
            for column, field, label in (
                (run_col, "run_days", "Runs this week"),
                (strength_col, "strength_days", "Strength / HYROX this week"),
            ):
                value = getattr(config.rhythm_for(selected_week), field)
                options = ["Auto", *range(8)]
                chosen = column.selectbox(label, options, index=options.index(value if value is not None else "Auto"))
                values[field] = None if chosen == "Auto" else chosen
            change = st.form_submit_button("Preview week changes", type="primary")
        if st.button("Cancel adjustment"):
            st.session_state.pop("plan_adjust_week", None)
            st.rerun()
        if change:
            updated = config.model_copy(update={
                "overrides": (
                    *[item for item in config.overrides if item.week_start != selected_week],
                    WeekOverride(week_start=selected_week, **values),
                )
            })
            _preview(factory, updated, changed_week=selected_week)


def _accepted_plan_overview(factory, config, selected_week):
    starts = [config.start_date + timedelta(days=7 * index) for index in range(4)]
    chosen_default = st.session_state.get("plan_view_week", selected_week)
    if chosen_default not in starts:
        chosen_default = config.start_date
    with factory() as session:
        views = [load_training_week(session, start, as_of=date.today()) for start in starts]
    plans = [plan_version_to_json(view.accepted) if view.accepted else {
        "week_start": view.week_start.isoformat(), "sessions": [],
    } for view in views]

    title, badge = st.columns([5, 1], vertical_alignment="center")
    title.subheader(GOALS[config.primary_goal])
    title.caption(f"{config.start_date:%d %b}–{config.end_date:%d %b %Y} · accepted four-week plan")
    badge.markdown('<span class="gt-pill done">ACTIVE PLAN</span>', unsafe_allow_html=True)
    back, adjust, create = st.columns([1.2, 1.4, 1.4])
    back.button("Back to calendar", width="stretch", on_click=open_workspace, args=("Training",))
    if adjust.button("Adjust selected week", width="stretch"):
        st.session_state.plan_adjust_week = chosen_default
        st.rerun()
    if create.button("Create a new plan", width="stretch"):
        st.session_state.plan_step = 0
        st.session_state.pop("plan_config", None)
        st.session_state.pop("plan_start_on", None)
        st.rerun()

    _render_plan_grid(plans)
    selected = st.radio(
        "Plan week", starts, horizontal=True, index=starts.index(chosen_default),
        format_func=lambda start: f"Week {starts.index(start) + 1}", key="accepted_plan_week",
    )
    st.session_state.plan_view_week = selected
    index = starts.index(selected)
    if st.session_state.get("plan_adjust_week") in starts:
        _adjust_week(factory, config, st.session_state.plan_adjust_week)
    stage = None
    accepted = views[index].accepted
    if accepted:
        raw = accepted.planner_metadata.get("guided_plan", {}).get("outlook")
        if raw:
            outlook = TrainingOutlookRevision.model_validate(raw)
            stage = outlook.running_trajectory.weeks[index].progression_stage
    sessions = sorted(
        accepted.sessions,
        key=lambda item: (item.scheduled_date, item.scheduled_time or time.min),
    ) if accepted else []
    outcomes = tuple(views[index].outcomes.get(item.id) for item in sessions)
    _render_week_details(index, plans[index], stage=stage, outcomes=outcomes)
    with factory() as session:
        context, _ = load_week_context(session, selected, as_of=date.today(),
                                      accepted_plan_id=accepted.training_plan_id if accepted else None)
    render_assistant_panel(
        factory, context, key="plan_accepted_assistant",
        accepted_plan_id=accepted.training_plan_id if accepted else None, visible=True,
    )


def render_training_plan_summary(factory, view):
    """Compact calendar companion; full plan content belongs in Plan."""
    _styles()
    with factory() as session:
        config = saved_plan_configuration(session, view.week_start)
    with st.container(border=True):
        summary, actions = st.columns([4, 2], vertical_alignment="center")
        if config is None:
            summary.markdown("**No four-week plan for this week**")
            summary.caption("Create one in Plan; individual calendar workouts remain available here.")
            actions.button(
                "Create plan", type="primary", width="stretch", on_click=open_workspace,
                args=("Plan",), kwargs={"start_plan": True},
            )
            return
        week_number = ((view.week_start - config.start_date).days // 7) + 1
        summary.markdown(f"**{GOALS[config.primary_goal]} · Week {week_number} of 4**")
        summary.caption(
            f"{view.targets.run_days} runs · {view.targets.strength_days} strength / HYROX"
            f" · {config.start_date:%d %b}–{config.end_date:%d %b}"
        )
        view_button, adjust_button = actions.columns(2)
        view_button.button("View plan", width="stretch", on_click=open_workspace, args=("Plan",))
        adjust_button.button(
            "Adjust week", width="stretch", on_click=open_workspace,
            args=("Plan",), kwargs={"adjust_week": view.week_start},
        )


def render_plan_workflow(factory, selected_week):
    _styles()
    with factory() as session:
        # The Plan workspace creates/reviews the plan covering the selected
        # week. Do not pull an unrelated older window into the wizard; the
        # calendar summary may use the compatibility fallback separately.
        config = saved_plan_configuration(session, selected_week)

    if "plan_step" not in st.session_state:
        if config:
            _accepted_plan_overview(factory, config, selected_week)
            return
        st.markdown(
            '<div class="gt-plan-hero"><div class="gt-plan-kicker">Four-week outlook</div>'
            '<h3>Build a plan around your real schedule</h3>'
            '<p>Confirm your saved starting point, choose one weekly rhythm, add commitments, then review every workout before it reaches the calendar.</p></div>',
            unsafe_allow_html=True,
        )
        if st.button("Create plan", type="primary"):
            st.session_state.pop("plan_config", None)
            st.session_state.pop("plan_setup_source", None)
            st.session_state.pop("plan_start_on", None)
            _advance(0)
        return

    step = st.session_state.plan_step
    if step not in range(len(STEPS)):
        _close()
        return
    st.markdown(
        '<div class="gt-plan-hero"><div class="gt-plan-kicker">Create plan</div>'
        f'<h3>{escape(STEPS[step])}</h3><p>Four detailed weeks, built with your saved context and existing workout policies.</p></div>',
        unsafe_allow_html=True,
    )
    _stepper(step)
    if step > 0 and "plan_config" in st.session_state:
        _configuration_summary(PlanConfiguration.model_validate(st.session_state.plan_config))
    nav_back, _, nav_close = st.columns([1, 5, 1.2])
    if step > 0 and nav_back.button("Back", key="plan_top_back", width="stretch"):
        _advance(step - 1)
    if nav_close.button("Cancel", key="plan_cancel", width="stretch"):
        _close()
    st.divider()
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
