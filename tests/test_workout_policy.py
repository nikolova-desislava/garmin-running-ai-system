from __future__ import annotations

from garmin_training.planning_domain import SessionIntent
from garmin_training.workout_architecture import ExplicitDose, WorkoutCandidate
from garmin_training.workout_policy import (
    ARCHETYPE_DEMAND_POLICIES,
    GOAL_STIMULUS_MAPPINGS,
    MODIFIER_DEMAND_POLICIES,
    WORKOUT_POLICY_ID,
    goal_stimulus_mapping,
    review_workout_candidate,
)


def candidate(**updates) -> WorkoutCandidate:
    values = {
        "intent": SessionIntent(
            purpose="Build lower-body strength",
            primary_quality="strength",
            primary_stimulus="strength",
            body_focus="lower_body",
        ),
        "archetype_key": "lower_body",
        "modifier_keys": ("unilateral",),
        "exercise_keys": ("romanian_deadlift",),
        "running_distance": ExplicitDose(status="explicit", value=0.0),
    }
    values.update(updates)
    return WorkoutCandidate(**values)


def test_policy_catalogue_covers_architecture_and_keeps_evidence_boundary():
    assert set(ARCHETYPE_DEMAND_POLICIES) == {
        "lower_body", "upper_body", "full_body", "hyrox",
        "running_quality", "running_endurance", "mobility_recovery",
    }
    assert set(MODIFIER_DEMAND_POLICIES) == {
        "plyometric", "unilateral", "heavy_strength", "technical",
        "compromised_running", "low_leg_fatigue",
    }
    for policy in ARCHETYPE_DEMAND_POLICIES.values():
        assert policy.policy_id == WORKOUT_POLICY_ID
        assert policy.evidence.evidence_refs
        assert policy.evidence.limitations
        assert "calibrated fatigue" in " ".join(policy.evidence.limitations)


def test_review_uses_policy_overlay_and_retains_explicit_zero_distance():
    review = review_workout_candidate(candidate(), goal_focus="glute.hypertrophy")

    assert review.demand_profile.demand.lower_body_load == "high"
    assert review.demand_profile.running_distance.value == 0.0
    assert WORKOUT_POLICY_ID in review.policy_refs
    assert any("general-resistance-training" in ref for ref in review.policy_refs)
    assert review.goal_mapping is not None
    assert not any(finding.severity == "blocking" for finding in review.findings)


def test_goal_mapping_is_guidance_and_reports_misaligned_stimulus_advisory():
    value = goal_stimulus_mapping("hyrox.performance")
    assert value is not None
    assert value.primary_stimuli == ("hyrox_conditioning",)
    assert "event division" in value.unknowns[0]

    review = review_workout_candidate(
        candidate(
            intent=SessionIntent(
                purpose="General strength",
                primary_quality="strength",
                primary_stimulus="strength",
                body_focus="lower_body",
            )
        ),
        goal_focus="hyrox.performance",
    )
    assert any(finding.code == "goal_stimulus_review" for finding in review.findings)
    assert any(finding.code == "goal_archetype_review" for finding in review.findings)
    assert not any(finding.severity == "blocking" for finding in review.findings)


def test_unknown_goal_focus_stays_advisory_and_does_not_create_policy():
    review = review_workout_candidate(candidate(), goal_focus="future.unknown_goal")

    assert any(finding.code == "goal_mapping_unavailable" for finding in review.findings)
    assert review.goal_mapping is None
