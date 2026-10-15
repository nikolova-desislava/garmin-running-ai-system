from datetime import date, timedelta
from uuid import uuid4

from garmin_training.athlete_state import (
    AthleteStateSnapshot,
    DateWindow,
    ProfileState,
    SourceReference,
)
from garmin_training.hybrid_outlook import build_hybrid_outlook
from garmin_training.planning_domain import Goal
from garmin_training.training_outlook import RollingPlanningHorizon
from garmin_training.training_profile import Familiarity
from garmin_training.weekly_targets import WeeklyTargets
from garmin_training.weekly_validation import PerformedWorkout, WeekValidationInput


CUTOFF = date(2026, 10, 7)
START = date(2026, 10, 5)


def _state(*, plyometrics: str | None = "some_experience"):
    source = SourceReference(
        kind="training_profile", source_id="training_profile:1",
        revision=1, record_semantics="current_revision",
    )
    return AthleteStateSnapshot(
        cutoff_date=CUTOFF,
        history_window=DateWindow(
            start_date=CUTOFF - timedelta(days=27), end_date=CUTOFF,
            boundary="local_calendar_date",
        ),
        recovery_window=DateWindow(
            start_date=CUTOFF - timedelta(days=13), end_date=CUTOFF,
            boundary="utc_calendar_day",
        ),
        commitment_window=DateWindow(
            start_date=START, end_date=START + timedelta(days=27),
            boundary="local_calendar_date",
        ),
        profile=ProfileState(
            source=source,
            familiarity=Familiarity(plyometrics=plyometrics),
            available_weekdays=tuple(range(7)),
        ),
        goals=(Goal(title="HYROX", focus_key="hyrox.performance", intent="prepare", priority=1),),
    )


def _weeks(*, performed_first_week: bool = False, strength_days: int | None = 2):
    values = []
    for index in range(4):
        week_start = START + timedelta(days=index * 7)
        performed = ()
        if performed_first_week and index == 0:
            performed = (PerformedWorkout(
                outcome_id=uuid4(), performed_date=week_start,
                category="strength",
            ),)
        values.append(WeekValidationInput(
            targets=WeeklyTargets(
                week_start=week_start, run_days=3, strength_days=strength_days,
                dance_days=0, recovery_days=0,
            ),
            as_of=CUTOFF,
            performed=performed,
        ))
    return tuple(values)


def test_hybrid_outlook_rotates_families_and_keeps_strength_dose_reviewable():
    horizon = RollingPlanningHorizon.four_weeks(START, factual_cutoff=CUTOFF)
    outlook = build_hybrid_outlook(_state(), horizon, _weeks(), running_trajectory=None)

    assert [week.planning_status for week in outlook.weeks] == [
        "actionable", "provisional", "provisional", "provisional",
    ]
    assert [
        next(session.family for session in week.sessions if session.family.startswith("hyrox"))
        for week in outlook.weeks
    ] == [
        "hyrox_strength_endurance", "hyrox_strength_endurance",
        "hyrox_conditioning", "hyrox_strength_endurance",
    ]
    assert all("lower_body_strength" in {session.family for session in week.sessions}
               for week in outlook.weeks)
    assert all(
        session.family != "hyrox_station_support"
        for week in outlook.weeks for session in week.sessions
    )
    assert all(len(session.composition.exercise_definitions) >= 5
               for week in outlook.weeks for session in week.sessions)
    for week in outlook.weeks:
        for session in week.sessions:
            summary = session.dose.summary
            classified_sets = sum(
                amount.value or 0
                for amount in (
                    summary.hard_working_sets,
                    summary.accessory_sets,
                    summary.technical_attempts,
                )
            )
            conditioning_sets = sum(
                item.sets.value or 0
                for block in session.dose.blocks
                for item in block.items
                if item.sets is not None and item.sets.value is not None
            )
            assert max(classified_sets, conditioning_sets) >= 12
    lower_week_two = next(item for item in outlook.weeks[1].sessions
                          if item.family == "lower_body_strength")
    assert lower_week_two.intent.secondary_stimulus == "power"
    assert "plyometric" in lower_week_two.composition.candidate.modifier_keys
    lower_week_one = next(item for item in outlook.weeks[0].sessions
                          if item.family == "lower_body_strength")
    lower_week_three = next(item for item in outlook.weeks[2].sessions
                            if item.family == "lower_body_strength")
    lower_week_four = next(item for item in outlook.weeks[3].sessions
                           if item.family == "lower_body_strength")
    assert lower_week_two.composition.candidate.rotation_slots == ("lower_knee_dominant",)
    assert lower_week_three.composition.candidate.rotation_slots == ("lower_hip_extension",)
    assert lower_week_four.composition.candidate.rotation_slots == ("lower_hinge",)
    assert lower_week_one.composition.candidate.exercise_keys != lower_week_two.composition.candidate.exercise_keys
    assert lower_week_two.composition.candidate.exercise_keys != lower_week_three.composition.candidate.exercise_keys
    assert lower_week_three.composition.candidate.exercise_keys != lower_week_four.composition.candidate.exercise_keys
    strength_endurance = [
        next(session for session in week.sessions if session.family == "hyrox_strength_endurance")
        for week in (outlook.weeks[0], outlook.weeks[1], outlook.weeks[3])
    ]
    assert strength_endurance[0].composition.candidate.rotation_slots == ()
    assert all(item.composition.candidate.rotation_slots == ("hyrox_station",)
               for item in strength_endurance[1:])
    assert len({item.composition.candidate.exercise_keys for item in strength_endurance}) > 1
    conditioning = next(session for session in outlook.weeks[2].sessions
                        if session.family == "hyrox_conditioning")
    assert conditioning.composition.candidate.blueprint_key == "hyrox_conditioning"


def test_completed_strength_day_is_accounted_for_without_creating_a_fake_dose():
    horizon = RollingPlanningHorizon.four_weeks(START, factual_cutoff=CUTOFF)
    outlook = build_hybrid_outlook(
        _state(plyometrics=None), horizon, _weeks(performed_first_week=True),
        running_trajectory=None,
    )

    first = outlook.weeks[0]
    assert first.completed_strength_days == 1
    assert len(first.sessions) == 1
    assert first.requested_strength_days == 2
    assert all(session.scheduled_date != START for session in first.sessions)


def test_auto_strength_target_is_serialized_as_a_recommendation_tuple():
    horizon = RollingPlanningHorizon.four_weeks(START, factual_cutoff=CUTOFF)
    outlook = build_hybrid_outlook(
        _state(), horizon, _weeks(strength_days=None), running_trajectory=None,
    )

    first = outlook.weeks[0]
    assert first.requested_strength_days is None
    assert first.recommended_strength_days == 2
    assert all(
        decision.unknowns
        for decision in first.decisions
        if decision.dimension in {"strength_frequency", "session_family"}
    )
