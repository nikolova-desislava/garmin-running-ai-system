"""Small deterministic boundary for symptom-aware workout conversations.

This does not diagnose an injury. It decides only whether the assistant may
discuss a conservative workout modification or should put assessment first.
"""

from __future__ import annotations

from typing import Literal

from garmin_training.assistant_contracts import ConversationMemory


SymptomDisposition = Literal[
    "needs_safety_context", "bounded_workout_guidance", "uncertain_conservative_guidance",
    "assessment_first",
]
CORE_SAFETY_FACTS = ("can_walk_normally", "swelling", "sudden_injury")


def symptom_disposition(memory: ConversationMemory) -> tuple[SymptomDisposition, tuple[str, ...]]:
    facts = memory.fact_map()
    if (
        facts.get("can_walk_normally") is False
        or facts.get("swelling") is True
        or facts.get("sudden_injury") is True
        or facts.get("pain_at_rest") is True
        or facts.get("pain_during_daily_activity") is True
    ):
        return "assessment_first", ()
    missing = tuple(key for key in CORE_SAFETY_FACTS if key not in facts)
    if not missing:
        return "bounded_workout_guidance", ()
    if memory.clarification_rounds:
        return "uncertain_conservative_guidance", missing
    return "needs_safety_context", missing


__all__ = ["CORE_SAFETY_FACTS", "SymptomDisposition", "symptom_disposition"]
