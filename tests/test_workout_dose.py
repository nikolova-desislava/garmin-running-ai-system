from __future__ import annotations

import pytest
from pydantic import ValidationError

from garmin_training.planning_domain import SessionIntent
from garmin_training.workout_architecture import ExplicitDose
from garmin_training.workout_composer import WorkoutCompositionRequest, compose_workout
from garmin_training.workout_dose import (
    DoseAmount,
    EffortTarget,
    ExercisePrescription,
    SessionBlock,
    SessionDose,
    build_dose_preview,
    summarize_session_dose,
    validate_session_dose,
)


def composition():
    return compose_workout(
        WorkoutCompositionRequest(
            intent=SessionIntent(
                purpose="Build lower-body strength",
                primary_quality="strength",
                primary_stimulus="strength",
                body_focus="lower_body",
            ),
            preferred_archetype_key="lower_body",
            include_optional_slots=False,
        )
    )


def explicit(unit: str, value: float) -> DoseAmount:
    return DoseAmount(unit=unit, status="explicit", value=value)


def test_default_preview_keeps_planned_quantities_unknown():
    dose = build_dose_preview(composition())
    findings = validate_session_dose(dose, composition=composition())

    assert dose.summary.hard_working_sets.status == "unknown"
    assert dose.running_distance.status == "unknown"
    assert any(finding.code == "dose_classification_unknown" for finding in findings)
    assert any(finding.code == "dose_running_distance_unknown" for finding in findings)
    assert not any(finding.severity == "blocking" for finding in findings)


def test_summary_separates_hard_sets_technical_attempts_and_circuit_rounds():
    hard = ExercisePrescription(
        exercise_key="romanian_deadlift",
        role="main",
        classification="hard_working_set",
        sets=explicit("sets", 3.0),
        repetitions=explicit("repetitions", 6.0),
    )
    technical = ExercisePrescription(
        exercise_key="sled_push_pull",
        role="technical",
        classification="technical_attempt",
        sets=explicit("sets", 2.0),
    )
    circuit_item = ExercisePrescription(
        exercise_key="farmer_carry",
        role="station",
        classification="circuit_round",
    )
    blocks = (
        SessionBlock(block_key="strength", kind="main_strength", items=(hard,)),
        SessionBlock(
            block_key="conditioning",
            kind="conditioning",
            items=(technical, circuit_item),
            rounds=explicit("rounds", 4.0),
        ),
    )
    running_distance = explicit("kilometers", 0.0)
    summary = summarize_session_dose(blocks, running_distance=running_distance)

    assert summary.hard_working_sets.value == 3.0
    assert summary.accessory_sets.value == 0.0
    assert summary.technical_attempts.value == 2.0
    assert summary.circuit_rounds.value == 4.0
    assert summary.running_distance.value == 0.0

    dose = SessionDose(
        archetype_key="hyrox",
        exercise_keys=("romanian_deadlift", "sled_push_pull", "farmer_carry"),
        blocks=blocks,
        running_distance=running_distance,
        summary=summary,
    )
    findings = validate_session_dose(dose)
    assert not any(finding.severity == "blocking" for finding in findings)
    assert not any(finding.code == "dose_summary_mismatch" for finding in findings)


def test_summary_mismatch_is_blocking_and_does_not_hide_arithmetic_error():
    item = ExercisePrescription(
        exercise_key="romanian_deadlift",
        role="main",
        classification="hard_working_set",
        sets=explicit("sets", 3.0),
    )
    blocks = (SessionBlock(block_key="strength", kind="main_strength", items=(item,)),)
    running_distance = explicit("kilometers", 0.0)
    summary = summarize_session_dose(blocks, running_distance=running_distance).model_copy(
        update={"hard_working_sets": explicit("sets", 4.0)}
    )
    dose = SessionDose(
        archetype_key="lower_body",
        exercise_keys=("romanian_deadlift",),
        blocks=blocks,
        running_distance=running_distance,
        summary=summary,
    )

    findings = validate_session_dose(dose)
    assert any(finding.code == "dose_summary_mismatch" and finding.severity == "blocking" for finding in findings)


def test_effort_and_unknown_zero_contracts_are_typed():
    effort = EffortTarget(rpe=explicit("rpe", 7.0), rir=explicit("rir", 2.0))
    assert effort.rpe is not None and effort.rpe.value == 7.0
    assert ExplicitDose(status="explicit", value=0.0).value == 0.0
    with pytest.raises(ValidationError, match="RPE must use the rpe unit"):
        EffortTarget(rpe=explicit("repetitions", 7.0))
    with pytest.raises(ValidationError, match="between 0 and 10"):
        EffortTarget(rpe=explicit("rpe", 11.0))


def test_preview_marks_missing_custom_block_items_without_fabricating_dose():
    comp = composition()
    dose = build_dose_preview(
        comp,
        blocks=(SessionBlock(block_key="main", kind="main_strength", items=()),),
        running_distance=explicit("kilometers", 0.0),
    )

    selected_key = comp.candidate.exercise_keys[0]
    assert f"missing dose item: {selected_key}" in dose.unknowns
    assert any(item.exercise_key == selected_key for block in dose.blocks for item in block.items)
    assert dose.summary.running_distance.value == 0.0
