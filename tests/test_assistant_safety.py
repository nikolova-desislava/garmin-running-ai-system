from garmin_training.assistant_contracts import ConversationFact, ConversationMemory
from garmin_training.assistant_safety import symptom_disposition


def memory(**facts):
    return ConversationMemory(
        facts=tuple(ConversationFact(key=key, value=value) for key, value in facts.items()),
    )


def test_symptom_gate_requires_one_compact_safety_context():
    disposition, missing = symptom_disposition(memory(symptom_location="ankle"))
    assert disposition == "needs_safety_context"
    assert missing == ("can_walk_normally", "swelling", "sudden_injury")


def test_symptom_gate_allows_bounded_workout_guidance_without_red_flags():
    disposition, missing = symptom_disposition(memory(
        can_walk_normally=True, swelling=False, sudden_injury=False,
        triggering_movement="sharp single-leg balance",
    ))
    assert disposition == "bounded_workout_guidance" and not missing


def test_symptom_gate_puts_assessment_first_for_recorded_red_flag():
    disposition, missing = symptom_disposition(memory(
        can_walk_normally=False, swelling=False, sudden_injury=False,
    ))
    assert disposition == "assessment_first" and not missing
