"""Small saved-setup editor. No prompt, model call or implicit calendar writes."""

from datetime import date, timedelta
from uuid import UUID, uuid4

import streamlit as st
from pydantic import ValidationError

from garmin_training.training_context import build_training_context
from garmin_training.training_profile import (
    TrainingProfile, get_training_profile, save_training_profile,
)
from garmin_training.ui.state import refresh


GYMS = {None: "Not sure / not specified", "hyrox_gym": "HYROX-equipped gym",
        "standard_gym": "Standard gym", "home_limited": "Home / limited equipment"}
EXPERIENCE = {None: "Not sure / not specified", "new": "New to this",
              "some_experience": "Some experience", "experienced": "Experienced"}
EQUIPMENT = {"sled": "Sled", "ski_erg": "SkiErg", "rower": "Rower", "wall_ball": "Wall ball",
             "sandbag": "Sandbag", "free_weights": "Free weights", "machines": "Strength machines"}
DEMANDS = {"jumping": "Jumping", "lower_leg": "Lower-leg demand", "grip_upper_body": "Grip / upper body"}
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
ACTIVITIES = {"dance": "Dance", "strength": "Strength", "run": "Run", "other": "Other", "recovery": "Rest/Recovery"}


def _lines(value):
    return tuple(line.strip() for line in value.splitlines() if line.strip())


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
    activity = st.selectbox("Activity", list(ACTIVITIES),
        index=list(ACTIVITIES).index(item.workout.activity_type) if item else 0,
        format_func=ACTIVITIES.get, key=f"{key}_activity")
    duration = st.number_input("Duration in minutes (dance, strength or other only)",
        min_value=1.0, value=getattr(item.workout, "duration_min", None) if item else None,
        key=f"{key}_duration")
    starts = st.date_input("First eligible date", value=item.starts_on if item else date.today(), key=f"{key}_start")
    ends = st.date_input("Last eligible date (optional)", value=item.ends_on if item else None, key=f"{key}_end")
    if remove or (item is None and not name.strip()):
        return None
    workout = item.workout.model_dump() if item and item.workout.activity_type == activity else {"activity_type": activity}
    if activity in {"strength", "dance", "other"}:
        workout["duration_min"] = duration
    if activity == "other":
        workout["description"] = name
    return {"id": item.id if item else uuid4(), "name": name, "weekday": weekday,
            "workout": workout, "starts_on": starts, "ends_on": ends}


def _render_editor(session_factory, saved):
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
        st.markdown("**Recurring fixed commitments**")
        st.caption("For example, a regular Wednesday dance class—not a preference to run on Sundays. Templates are saved only; calendar application is not enabled yet.")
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
                gym_access=gym, unavailable_equipment=tuple(unavailable), familiarity=familiarity, **choices,
                dance_demands=tuple(demands) if known_demand == "Specify below" else None,
                available_weekdays=tuple(sorted(days)) if known_days == "Specify days below" else None,
                preferred_session_minutes=duration, commitments=tuple(c for c in commitments if c),
                limitations=tuple(limitations))
            with session_factory.begin() as session:
                save_training_profile(session, profile, expected_revision=editor["revision"])
        except ValidationError as error:
            for detail in error.errors():
                st.error(detail["msg"].removeprefix("Value error, "))
        except Exception as error:
            st.error(f"Could not save training profile: {error}")
        else:
            _close_editor()
            refresh("Training profile saved. Planner integration is a later step; existing workouts are unchanged.")


def render_training_profile(session_factory, week_start):
    with st.expander("Training profile and context", expanded=bool(st.session_state.get("profile_panel_open"))):
        st.caption("Saved setup preview only: not yet used by AI proposals. No workouts or targets change when you save.")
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
            st.caption(f"{len(saved.profile.commitments)} recurring template(s); not added to the calendar.")
        if st.button("Edit training profile"):
            _open_editor(saved)
            st.rerun()
        if st.session_state.get("profile_editor"):
            _render_editor(session_factory, saved)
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
                for finding in context.missing:
                    st.info(finding)
                st.write("Active goals: " + (", ".join(g.title for g in context.goals if g.status == "active") or "none"))
                st.write(f"Selected week: {week_start} · {len(context.week.requests)} dated calendar input(s). These are not actual metrics.")
                st.json(context.week.targets.model_dump(mode="json"), expanded=False)
                st.markdown(context.feedback)
            except Exception as error:
                st.error(f"Could not load saved context: {error}")
