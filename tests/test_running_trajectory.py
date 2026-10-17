"""Synthetic checks for the approved Stage 2 running representation."""

from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from garmin_training.athlete_state import (
    AthleteStateSnapshot,
    CapabilityObservation,
    DateWindow,
    SourceReference,
)
from garmin_training.planning_domain import SessionIntent
from garmin_training.running_pace import (
    BenchmarkPaceProfile,
    PaceRange,
    RPEGuidance,
    build_benchmark_pace_profile,
    pace_profile_from_state,
)
from garmin_training.running_trajectory import (
    PlannedRunIntensity,
    RUNNING_TEMPLATE_CATALOG,
    RunSegment,
    RunWorkoutStructure,
    RunningProgressionTrajectory,
    RunningSessionIntention,
    RunningWeekTrajectory,
    SegmentRecovery,
    TrajectoryBasisReference,
    TrajectoryDecision,
    TrajectoryTarget,
)
from garmin_training.training_outlook import (
    OutlookRevisionReference,
    RollingPlanningHorizon,
    TrainingOutlookRevision,
)


CUTOFF = date(2026, 10, 4)
START = date(2026, 10, 5)


def source() -> SourceReference:
    return SourceReference(
        kind="training_profile",
        source_id="training_profile:1",
        revision=3,
        record_semantics="current_revision",
    )


def benchmark(*, kind="actual_benchmark", observed_on=date(2026, 10, 1)):
    return CapabilityObservation(
        kind=kind,
        distance="5k",
        elapsed_seconds=1500,
        observed_on=observed_on,
        source=source(),
    )


def empty_state(*observations: CapabilityObservation) -> AthleteStateSnapshot:
    return AthleteStateSnapshot(
        cutoff_date=CUTOFF,
        history_window=DateWindow(
            start_date=CUTOFF - timedelta(days=27),
            end_date=CUTOFF,
            boundary="local_calendar_date",
        ),
        recovery_window=DateWindow(
            start_date=CUTOFF - timedelta(days=13),
            end_date=CUTOFF,
            boundary="utc_calendar_day",
        ),
        commitment_window=DateWindow(
            start_date=START,
            end_date=START + timedelta(days=27),
            boundary="local_calendar_date",
        ),
        capability_observations=observations,
    )


def effort(minimum=2, maximum=4, *, talk_test="conversational") -> RPEGuidance:
    return RPEGuidance(
        minimum=minimum,
        maximum=maximum,
        description="Synthetic effort guidance.",
        talk_test=talk_test,
    )


def test_daniels_gilbert_profile_is_versioned_practical_and_serializable():
    profile = build_benchmark_pace_profile(benchmark(), cutoff=CUTOFF)

    assert profile.policy_id == "benchmark-pace-daniels-gilbert-v2"
    assert profile.performance_index == pytest.approx(38.3093629)
    assert {
        band.key: (band.pace.fastest_seconds_per_km, band.pace.slowest_seconds_per_km)
        for band in profile.bands
    } == {
        "easy": (365, 435),
        "controlled_moderate": (320, 340),
        "threshold": (315, 330),
        "interval": (285, 295),
        "repetition": (275, 275),
    }
    assert next(band for band in profile.bands if band.key == "controlled_moderate").effort.maximum == 5
    assert BenchmarkPaceProfile.model_validate_json(profile.model_dump_json()) == profile


def test_five_k_benchmark_keeps_long_sections_controlled_and_intervals_faster():
    profile = build_benchmark_pace_profile(
        benchmark().model_copy(update={"elapsed_seconds": 5 * 327}),
        cutoff=CUTOFF,
    )
    bands = {band.key: band.pace for band in profile.bands}

    assert (bands["controlled_moderate"].fastest_seconds_per_km,
            bands["controlled_moderate"].slowest_seconds_per_km) == (350, 370)
    assert (bands["interval"].fastest_seconds_per_km,
            bands["interval"].slowest_seconds_per_km) == (310, 320)
    assert bands["interval"].slowest_seconds_per_km < 327


def test_benchmark_freshness_and_authority_are_explicit():
    current_estimate = benchmark(kind="estimated_benchmark", observed_on=CUTOFF - timedelta(days=42))
    current_actual = benchmark(kind="actual_benchmark", observed_on=CUTOFF - timedelta(days=84))
    selected = pace_profile_from_state(empty_state(current_estimate, current_actual))
    assert selected.benchmark_kind == "actual_benchmark"
    assert selected.freshness == "current" and selected.bands

    stale = build_benchmark_pace_profile(
        benchmark(kind="estimated_benchmark", observed_on=CUTOFF - timedelta(days=43)),
        cutoff=CUTOFF,
    )
    assert stale.freshness == "stale" and stale.bands == ()
    assert pace_profile_from_state(empty_state()) is None
    with pytest.raises(ValueError, match="future benchmark"):
        build_benchmark_pace_profile(
            benchmark(observed_on=CUTOFF + timedelta(days=1)),
            cutoff=CUTOFF,
        )


def test_segment_arithmetic_never_derives_duration_from_pace():
    work = PlannedRunIntensity(effort=effort(8, 8, talk_test="few_words"))
    easy = PlannedRunIntensity(effort=effort())
    structure = RunWorkoutStructure(
        template_id="faster_aerobic_intervals",
        family="faster_aerobic",
        primary_role="quality",
        purpose="Accumulate controlled hard aerobic work.",
        variation_reasons=("preserve_stimulus",),
        segments=(
            RunSegment(
                segment_id="warm-up", sequence=1, kind="warm_up", duration_seconds=900,
                intensity=easy,
            ),
            RunSegment(
                segment_id="work", sequence=2, kind="work", repetitions=5,
                distance_metres=800.0, intensity=work,
                recovery_between=SegmentRecovery(duration_seconds=90, effort=easy.effort),
            ),
            RunSegment(
                segment_id="cool-down", sequence=3, kind="cool_down", duration_seconds=600,
                intensity=easy,
            ),
        ),
    )

    assert structure.dose_summary().model_dump() == {
        "explicit_distance_km": 4.0,
        "explicit_duration_min": 31.0,
        "distance_coverage": "partial",
        "duration_coverage": "partial",
    }


def test_walking_recovery_is_timed_and_never_counted_as_distance():
    recovery = SegmentRecovery(
        duration_seconds=60,
        effort=effort(),
        mode="walk",
    )
    assert recovery.distance_metres is None
    with pytest.raises(ValidationError, match="Walking recovery must use a timed dose"):
        SegmentRecovery(distance_metres=400, effort=effort(), mode="walk")


def test_hotspot_keeps_long_role_and_records_segment_level_exposure():
    structure = RunWorkoutStructure(
        template_id="hotspot_long",
        family="long_run",
        primary_role="long",
        purpose="Long endurance with one controlled middle section.",
        variation_reasons=("complement_current_emphasis",),
        segments=(
            RunSegment(segment_id="easy-before", sequence=1, kind="easy", duration_seconds=1500,
                       intensity=PlannedRunIntensity(effort=effort())),
            RunSegment(segment_id="hotspot", sequence=2, kind="work", duration_seconds=900,
                       intensity=PlannedRunIntensity(
                           effort=effort(4, 5, talk_test="short_sentences"))),
            RunSegment(segment_id="easy-after", sequence=3, kind="easy", duration_seconds=900,
                       intensity=PlannedRunIntensity(effort=effort())),
        ),
    )

    assert structure.primary_role == "long"
    assert [segment.intensity.effort.minimum for segment in structure.segments] == [2, 4, 2]
    assert structure.dose_summary().explicit_duration_min == 55


def _trajectory(profile: BenchmarkPaceProfile) -> RunningProgressionTrajectory:
    easy_band = next(band for band in profile.bands if band.key == "easy")
    previous_id = None
    weeks = []
    for index in range(1, 5):
        decision = TrajectoryDecision(
            dimension="weekly_volume",
            action="maintain" if index > 1 else "introduce",
            comparison_basis=(TrajectoryBasisReference(
                kind="declared_baseline",
                reference_id="profile:weekly-distance",
                note="Self-reported baseline; actual recent dose remains unknown.",
            ),),
            target=TrajectoryTarget(minimum=30.0, maximum=30.0, unit="minutes"),
            reasons=("Keep the first synthetic outlook stable.",),
            policy_refs=("general-running-outlook-v1",),
        )
        session = RunningSessionIntention(
            scheduled_date=START + timedelta(days=(index - 1) * 7),
            action=decision.action,
            intent=SessionIntent(
                purpose="Relaxed aerobic continuity.",
                domains=("running",),
                primary_quality="aerobic_endurance",
            ),
            structure=RunWorkoutStructure(
                template_id="comfortable_easy",
                family="easy_endurance",
                primary_role="easy",
                purpose="Accumulate relaxed conversational running.",
                variation_reasons=("preserve_stimulus",),
                segments=(RunSegment(
                    segment_id="continuous",
                    sequence=1,
                    kind="easy",
                    duration_seconds=1800,
                    intensity=PlannedRunIntensity(
                        effort=easy_band.effort,
                        pace_band=easy_band.key,
                        pace=easy_band.pace,
                        pace_policy_id=profile.policy_id,
                    ),
                ),),
            ),
            decision_refs=(decision.decision_id,),
            prior_intention_refs=(() if previous_id is None else (previous_id,)),
            change_reasons=("Preserve the shown future intention unless facts change.",),
        )
        weeks.append(RunningWeekTrajectory(
            index=index,
            start_date=START + timedelta(days=(index - 1) * 7),
            end_date=START + timedelta(days=index * 7 - 1),
            planning_status="actionable" if index == 1 else "provisional",
            requested_run_days=1,
            decisions=(decision,),
            sessions=(session,),
        ))
        previous_id = session.intention_id
    return RunningProgressionTrajectory(
        factual_cutoff=CUTOFF,
        start_date=START,
        end_date=START + timedelta(days=27),
        pace_profile=profile,
        weeks=tuple(weeks),
        unknowns=("Observed completed running distance is unavailable.",),
    )


def test_four_week_trajectory_is_detailed_traceable_and_outlook_compatible():
    state = empty_state(benchmark())
    profile = pace_profile_from_state(state)
    trajectory = _trajectory(profile)

    assert [week.content_detail for week in trajectory.weeks] == ["detailed"] * 4
    assert [week.planning_status for week in trajectory.weeks] == [
        "actionable", "provisional", "provisional", "provisional",
    ]
    assert RunningProgressionTrajectory.model_validate_json(
        trajectory.model_dump_json()
    ) == trajectory

    horizon = RollingPlanningHorizon.four_weeks(START, factual_cutoff=CUTOFF)
    revision = TrainingOutlookRevision(
        reference=OutlookRevisionReference(),
        horizon=horizon,
        source_state=state,
        running_trajectory=trajectory,
    )
    assert TrainingOutlookRevision.model_validate_json(revision.model_dump_json()) == revision

    unrelated_state = empty_state(benchmark(observed_on=date(2026, 9, 30)))
    with pytest.raises(ValidationError, match="derive from the outlook source athlete state"):
        TrainingOutlookRevision(
            reference=OutlookRevisionReference(),
            horizon=horizon,
            source_state=unrelated_state,
            running_trajectory=trajectory,
        )


def test_trajectory_rejects_unfrozen_or_inconsistent_pace_guidance():
    profile = build_benchmark_pace_profile(benchmark(), cutoff=CUTOFF)
    trajectory = _trajectory(profile)
    changed = trajectory.weeks[0].sessions[0].structure.segments[0].intensity.model_copy(
        update={"pace": PaceRange(fastest_seconds_per_km=300, slowest_seconds_per_km=310)}
    )
    segment = trajectory.weeks[0].sessions[0].structure.segments[0].model_copy(
        update={"intensity": changed}
    )
    structure = trajectory.weeks[0].sessions[0].structure.model_copy(
        update={"segments": (segment,)}
    )
    session = trajectory.weeks[0].sessions[0].model_copy(update={"structure": structure})
    week = trajectory.weeks[0].model_copy(update={"sessions": (session,)})

    with pytest.raises(ValidationError, match="must match their frozen benchmark"):
        RunningProgressionTrajectory.model_validate({
            **trajectory.model_dump(),
            "weeks": (week, *trajectory.weeks[1:]),
        })

    with pytest.raises(ValidationError, match="requires its band"):
        PlannedRunIntensity(effort=effort(), pace=PaceRange(
            fastest_seconds_per_km=365,
            slowest_seconds_per_km=435,
        ))


def test_template_catalog_is_small_unique_and_purposeful():
    ids = [template.template_id for template in RUNNING_TEMPLATE_CATALOG]
    assert len(ids) == len(set(ids))
    assert set(ids) >= {
        "comfortable_easy", "short_easy_recovery", "comfortable_long",
        "progressive_long", "hotspot_long", "continuous_tempo", "cruise_intervals",
        "faster_aerobic_intervals", "mixed_length_intervals", "controlled_fartlek",
        "controlled_benchmark",
    }
    assert all(template.purpose and template.evidence_refs
               and template.permitted_variation_reasons
               for template in RUNNING_TEMPLATE_CATALOG)
