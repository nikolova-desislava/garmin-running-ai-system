"""Compact saved planning baseline and recurring commitments."""

from datetime import date, timedelta
from uuid import uuid4

import streamlit as st
from pydantic import ValidationError

from garmin_training.recurring_calendar import save_profile_and_sync_calendar
from garmin_training.training_profile import (
    TrainingProfile, format_finish_time, get_training_profile, parse_finish_time,
)
from garmin_training.ui.state import refresh


DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _close_editor():
    st.session_state.pop("profile_editor", None)


def _open_editor(saved):
    epoch = st.session_state.get("profile_editor_epoch", 0) + 1
    st.session_state.profile_editor_epoch = epoch
    st.session_state.profile_editor = {
        "revision": saved.revision if saved else 0,
        "profile": (saved.profile if saved else TrainingProfile()).model_dump(mode="json"),
        "epoch": epoch,
    }


def _commitment_fields(item, prefix):
    identity = str(item.id) if item else "new"
    key = f"{prefix}_commitment_{identity}"
    st.markdown(f"**{item.name if item else 'Add recurring commitment'}**")
    remove = st.checkbox("Remove commitment", key=f"{key}_remove") if item else False
    name = st.text_input("Name", value=item.name if item else "", key=f"{key}_name",
                         placeholder="Dance class, climbing, cycling…")
    weekday = st.selectbox("Every", range(7), index=item.weekday if item else 0,
                           format_func=lambda day: DAYS[day], key=f"{key}_weekday")
    original_kind = item.workout.activity_type if item else "other"
    kind = "other" if original_kind == "dance" else original_kind
    if item and kind != "other":
        st.caption("Workout type: " + ("HYROX" if getattr(item.workout, "subtype", None) == "hyrox"
                                      else kind.replace("_", " ").title()))
    duration = None
    distance = None
    subtype = None
    if kind == "run":
        subtype = st.selectbox(
            "Run type", ("easy", "long", "intervals", "tempo"),
            index=("easy", "long", "intervals", "tempo").index(item.workout.subtype or "easy"),
            format_func=lambda value: value.title(), key=f"{key}_subtype",
        )
        distance = st.number_input(
            "Distance in km (optional)", min_value=0.1,
            value=getattr(item.workout, "distance_km", None), step=0.5,
            key=f"{key}_distance",
        )
    else:
        if kind == "strength":
            subtype = st.selectbox(
                "Strength focus", ("lower_body", "upper_body", "full_body", "hyrox"),
                index=("lower_body", "upper_body", "full_body", "hyrox").index(
                    item.workout.subtype or "full_body"
                ),
                format_func=lambda value: "HYROX" if value == "hyrox" else value.replace("_", " ").title(),
                key=f"{key}_subtype",
            )
        duration = st.number_input(
            "Duration in minutes (optional)", min_value=1.0,
            value=getattr(item.workout, "duration_min", None) if item else None,
            key=f"{key}_duration",
        )
    starts = st.date_input("Starts", value=item.starts_on if item else date.today(), key=f"{key}_start")
    ends = st.date_input("Ends (optional)", value=item.ends_on if item else None, key=f"{key}_end")
    intensities = (["easy", "moderate", "hard"] if kind == "other"
                   else [None, "very_easy", "easy", "moderate", "hard", "variable"])
    old = getattr(item.workout, "intensity", None) if item else None
    intensity = st.selectbox(
        "Intensity", intensities, index=intensities.index(old) if old in intensities else 1,
        format_func=lambda value: ({"hard": "High", None: "Unspecified"}.get(
            value, value.replace("_", " ").title() if value else "Unspecified"
        )),
        key=f"{key}_intensity",
    )
    if remove or (item is None and not name.strip()):
        return None
    if kind == "run":
        workout = {"activity_type": "run", "subtype": subtype,
                   "distance_km": distance, "intensity": intensity}
    elif kind == "strength":
        workout = {"activity_type": "strength", "subtype": subtype,
                   "duration_min": duration, "intensity": intensity}
    else:
        workout = {"activity_type": "other", "description": name,
                   "duration_min": duration, "intensity": intensity}
    return {
        "id": item.id if item else uuid4(), "name": name, "weekday": weekday,
        "workout": workout,
        "starts_on": starts, "ends_on": ends,
    }


def _render_editor(session_factory, saved, week_start):
    editor = st.session_state.profile_editor
    original = TrainingProfile.model_validate(editor["profile"])
    prefix = f"profile_{editor['epoch']}"
    if (saved.revision if saved else 0) != editor["revision"]:
        st.warning("Profile changed elsewhere. Reload before saving.")
    controls = st.columns([1, 1, 4])
    if controls[0].button("Reload", key=f"{prefix}_reload"):
        _open_editor(saved)
        st.rerun()
    if controls[1].button("Cancel", key=f"{prefix}_cancel"):
        _close_editor()
        st.rerun()

    with st.form(f"{prefix}_form"):
        st.markdown("### Running baseline")
        mileage_col, longest_col = st.columns(2)
        average = mileage_col.number_input(
            "Average weekly mileage · last 3 weeks", min_value=0.0,
            value=original.mileage.average_km_per_week if original.mileage else None,
            placeholder="Unknown", key=f"{prefix}_mileage",
        )
        period_end = mileage_col.date_input(
            "Mileage period ending", max_value=date.today(),
            value=original.mileage.period_end if original.mileage else date.today(),
            key=f"{prefix}_mileage_end",
        )
        longest = longest_col.number_input(
            "Longest run · last 4 weeks (km)", min_value=0.1,
            value=original.longest_run.distance_km if original.longest_run else None,
            placeholder="Unknown", key=f"{prefix}_longest",
        )
        longest_date = longest_col.date_input(
            "Longest run date", min_value=date.today() - timedelta(days=27), max_value=date.today(),
            value=(original.longest_run.performed_on if original.longest_run and
                   original.longest_run.performed_on >= date.today() - timedelta(days=27)
                   else date.today()), key=f"{prefix}_longest_date",
        )

        st.markdown("### Running PR")
        benchmark = original.running_benchmark
        distances = {None: "No PR saved", "5k": "5K", "10k": "10K",
                     "half_marathon": "Half marathon", "marathon": "Marathon"}
        pr_cols = st.columns(3)
        benchmark_distance = pr_cols[0].selectbox(
            "Distance", list(distances), index=list(distances).index(benchmark.distance if benchmark else None),
            format_func=distances.get, key=f"{prefix}_benchmark_distance",
        )
        benchmark_time = pr_cols[1].text_input(
            "Finish time", value=format_finish_time(benchmark.elapsed_seconds) if benchmark else "",
            placeholder="MM:SS or HH:MM:SS", key=f"{prefix}_benchmark_time",
        )
        benchmark_date = pr_cols[2].date_input(
            "PR date", max_value=date.today(), value=benchmark.as_of if benchmark else date.today(),
            key=f"{prefix}_benchmark_date",
        )

        st.markdown("### Recurring commitments")
        st.caption("Runs and Strength/HYROX commitments keep their workout details. Other activities use one shared category and an intensity estimate.")
        commitments = []
        for item in (*original.commitments, None):
            with st.container(border=True):
                value = _commitment_fields(item, prefix)
                if value:
                    commitments.append(value)
        submitted = st.form_submit_button("Save profile", type="primary")

    if not submitted:
        return
    try:
        updates = {
            "mileage": None if average is None else {
                "average_km_per_week": average, "period_end": period_end,
            },
            "longest_run": None if longest is None else {
                "distance_km": longest, "performed_on": longest_date,
            },
            "running_benchmark": None if benchmark_distance is None else {
                "distance": benchmark_distance, "elapsed_seconds": parse_finish_time(benchmark_time),
                "kind": "actual", "as_of": benchmark_date,
            },
            "commitments": tuple(commitments),
        }
        profile_data = original.model_dump(mode="json")
        profile_data.update(updates)
        profile = TrainingProfile.model_validate(profile_data)
        with session_factory.begin() as session:
            _, notices = save_profile_and_sync_calendar(
                session, profile, expected_revision=editor["revision"],
                week_start=week_start, as_of=date.today(),
            )
    except ValidationError as error:
        for detail in error.errors():
            st.error(detail["msg"].removeprefix("Value error, "))
    except Exception as error:
        st.error(f"Could not save profile: {error}")
    else:
        _close_editor()
        refresh("Profile saved. " + " ".join(notices))


def render_training_profile(session_factory, week_start):
    try:
        with session_factory() as session:
            saved = get_training_profile(session)
    except Exception:
        st.warning("Profile storage is unavailable. Check the database connection and migrations.")
        return
    profile = saved.profile if saved else TrainingProfile()
    mileage, longest, benchmark, commitments = st.columns(4)
    with mileage.container(border=True):
        st.caption("LAST 3 WEEKS")
        st.metric("Weekly mileage", f"{profile.mileage.average_km_per_week:g} km" if profile.mileage else "Unknown")
    with longest.container(border=True):
        st.caption("LAST 4 WEEKS")
        st.metric("Longest run", f"{profile.longest_run.distance_km:g} km" if profile.longest_run else "Unknown")
    with benchmark.container(border=True):
        st.caption("RUNNING PR")
        st.metric("Best result", (
            f"{profile.running_benchmark.distance.upper()} · {format_finish_time(profile.running_benchmark.elapsed_seconds)}"
            if profile.running_benchmark else "Unknown"
        ))
    with commitments.container(border=True):
        st.caption("FIXED SCHEDULE")
        st.metric("Commitments", len(profile.commitments))
    st.caption("Unknown values remain unknown. Saved figures describe your baseline; they are not weekly targets.")
    if st.button("Edit baseline and commitments", type="primary"):
        _open_editor(saved)
        st.rerun()
    if st.session_state.get("profile_editor"):
        _render_editor(session_factory, saved, week_start)
