"""Read-only, evidence-qualified claims about saved planning decisions.

These claims explain existing prescriptions.  They do not select exercises,
change a dose, or validate an exact workout as physiologically optimal.
"""

from __future__ import annotations

from hashlib import sha256

from garmin_training.assistant_contracts import PlanningClaim, WorkoutView
from garmin_training.evidence_rag import passages_for_source_refs


STRENGTH_REFS = (
    "docs/workout_composition_evidence.md#w03--general-resistance-training",
    "docs/training_policy_evidence.md#e10--strength-and-plyometrics-supporting-running",
)
RUNNING_REFS = (
    "docs/workout_composition_evidence.md#w01--running-interval-training",
    "docs/training_policy_evidence.md#e01--running-intensity-distribution",
)
HYROX_REFS = (
    "docs/workout_composition_evidence.md#w04--hyrox-rules-are-not-training-doses",
    "docs/workout_composition_evidence.md#w05--hyrox-race-demands-newer-observational-evidence",
)
CONCURRENT_REFS = (
    "docs/training_policy_evidence.md#e08--concurrent-strength-and-endurance-training",
)


def _claim(
    statement: str, basis: str, *, refs=(), limitations=(), scope="workout", support_terms=(),
) -> PlanningClaim:
    if basis in {"evidence_supported_principle", "evidence_informed_application"}:
        if not refs:
            raise ValueError("Evidence-qualified planning claims require explicit source references")
        passages = passages_for_source_refs(tuple(refs))
        if len(passages) != len(set(refs)):
            raise ValueError("Every evidence-qualified planning claim must resolve all source references")
        text = " ".join(f"{item.section} {item.text}" for item in passages).lower()
        if any(term.lower() not in text for term in support_terms):
            raise ValueError("The linked passages do not contain the claim's required support terms")
    identity = sha256(f"{basis}:{scope}:{statement}:{'|'.join(refs)}".encode()).hexdigest()[:16]
    return PlanningClaim(
        claim_id=f"claim-{identity}", statement=statement, basis=basis,
        evidence_refs=tuple(refs), limitations=tuple(limitations), scope=scope,
    )


def workout_planning_claims(workout: WorkoutView) -> tuple[PlanningClaim, ...]:
    """Describe support boundaries for one already-created workout."""
    claims: list[PlanningClaim] = []
    if workout.session_type in {"strength", "mixed", "prehab"}:
        claims.append(_claim(
            "Resistance-training methods can support strength, hypertrophy, power, or running-economy aims when the programme and loading match those aims.",
            "evidence_supported_principle", refs=STRENGTH_REFS,
            support_terms=("strength",), limitations=(
                "The evidence does not establish that this exact exercise combination, repetition prescription, or unknown load is optimal.",
            ),
        ))
    elif workout.session_type == "hyrox":
        claims.append(_claim(
            "HYROX performance combines repeated running with station demands, so event-specific exposure and general strength can have distinct planning roles.",
            "evidence_informed_application", refs=HYROX_REFS,
            support_terms=("hyrox",), limitations=(
                "Available HYROX evidence is mainly descriptive and does not establish an optimal weekly workout structure.",
            ),
        ))
    elif workout.session_type == "run":
        claims.append(_claim(
            "Endurance and interval session families are established training methods, while their exact rotation and dose remain contextual.",
            "evidence_informed_application", refs=RUNNING_REFS,
            support_terms=("interval",), limitations=(
                "The sources do not validate this exact distance, pace, interval count, or four-week sequence for this athlete.",
            ),
        ))

    if workout.session_type == "run" and any(
        any(ref in {"running-allocation-v1", "running-allocation-v2", "running-allocation-v3"}
            for ref in decision.get("policy_refs", ()))
        for decision in workout.rationale.decisions
    ):
        claims.append(_claim(
            "Weekly percentage rules do not establish a proven injury-prevention threshold; research also motivates reviewing individual-session distance changes.",
            "evidence_informed_application", refs=(
                "docs/running_policy_research_2026_10.md#r01--weekly-progression-the-10-rule-is-not-a-proven-protection",
                "docs/running_policy_research_2026_10.md#r02--check-each-session-as-well-as-the-week",
            ), support_terms=("injury", "session"), limitations=(
                "The trial concerns novices and the session-distance study is observational; neither validates this athlete's exact build rate or guarantees safety.",
            ),
        ))
        claims.append(_claim(
            "Frequency-specific shares, build percentages, recovery timing and workout rotation are reviewed application heuristics, not experimentally established optimal prescriptions.",
            "application_heuristic", limitations=(
                "Use the saved decision trace to explain the actual baseline, allocation and any deviation; do not infer actual distance or recovery from these prescriptions.",
            ),
        ))

    if workout.rationale.status in {"recorded", "changed"}:
        claims.append(_claim(
            "The saved intent, blueprint, exercise rotation, and exact dose record the application's planning choice for this prescription.",
            "application_heuristic",
            limitations=(
                "A saved rationale makes the choice traceable; it does not turn the choice into a research finding.",
            ),
        ))
    if workout.rationale.dose:
        claims.append(_claim(
            "Displayed distances, proportions, repetitions, and pace ranges are deterministic prescriptions calculated from frozen planning inputs.",
            "deterministic_calculation",
            limitations=(
                "A prescribed calculation is not an observed exposure or evidence of adaptation.",
            ),
        ))
    if workout.fixed:
        claims.append(_claim(
            "This workout is fixed by a saved commitment or explicit edit and is preserved as a planning constraint.",
            "constraint",
            limitations=("Constraint preservation does not establish physiological suitability.",),
        ))
    return tuple(claims)


def week_planning_claims(workouts: tuple[WorkoutView, ...]) -> tuple[PlanningClaim, ...]:
    if len(workouts) < 2:
        return ()
    return (_claim(
        "The weekly review considers overlap between planned endurance and strength demands instead of assuming that every combined session is either harmful or consequence-free.",
        "evidence_informed_application", refs=CONCURRENT_REFS, scope="week", support_terms=("concurrent",),
        limitations=(
            "Calendar dates and planned demand labels do not measure recovery, hourly separation, or the athlete's actual exposure.",
        ),
    ),)


__all__ = ["week_planning_claims", "workout_planning_claims"]
