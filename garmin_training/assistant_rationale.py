"""Project saved planning decisions; never reconstruct rationale by fuzzy matching."""
from __future__ import annotations

from garmin_training.assistant_contracts import WorkoutRationale


PRESCRIPTION_FIELDS = ("date", "type", "template_id", "intensity", "duration_min",
                      "lower_body_load", "exercises", "run_format", "workout")


def recorded_rationale(raw: dict, outlook: dict, originals: list[dict]) -> WorkoutRationale:
    identity = raw.get("outlook_intention_id")
    if not identity:
        return WorkoutRationale(limitations=("No explicit link to the original planning decision was saved.",))
    for key in ("running_trajectory", "hybrid_outlook"):
        for week in (outlook.get(key) or {}).get("weeks", []):
            for intention in week.get("sessions", []):
                if str(intention.get("intention_id")) != str(identity):
                    continue
                original = next((x for x in originals if x.get("outlook_intention_id") == identity), None)
                unchanged = original is not None and all(raw.get(k) == original.get(k) for k in PRESCRIPTION_FIELDS)
                refs = set(intention.get("decision_refs", ()))
                composition = intention.get("composition") or {}
                return WorkoutRationale(
                    status="recorded" if unchanged else "changed", intention_id=str(identity),
                    intent=intention.get("intent", {}),
                    reasons=tuple(intention.get("change_reasons", ())) + tuple(composition.get("selection_reasons", ())),
                    decisions=tuple(d for d in week.get("decisions", ()) if d.get("decision_id") in refs),
                    composition={k: composition[k] for k in ("candidate", "policy_review", "slot_assignments") if k in composition},
                    dose=intention.get("dose") or intention.get("structure") or {},
                    original_prescription=original or {},
                    limitations=("Saved rules and catalogue demands are planning heuristics, not proof of an optimal dose.",)
                    + (() if unchanged else ("The prescription changed or its original comparison is unavailable; the recorded rationale describes the original intention.",)),
                )
    return WorkoutRationale(intention_id=str(identity), limitations=("Linked planning intention is unavailable in this version.",))


def outlook_summary(outlook: dict) -> dict:
    """Keep original strategy explicit; do not label it current completed training."""
    if not outlook:
        return {}
    result = {"basis": "Original saved strategy; subsequent calendar edits may differ.",
              "reference": outlook.get("reference"), "horizon": outlook.get("horizon")}
    for key in ("running_trajectory", "hybrid_outlook"):
        trajectory = outlook.get(key) or {}
        result[key] = {k: v for k, v in trajectory.items() if k not in {"weeks"}}
        result[key]["weeks"] = [{
            **{k: v for k, v in week.items() if k != "sessions"},
            "sessions": [{k: v for k, v in item.items() if k in {
                "intention_id", "scheduled_date", "family", "role", "intent", "structure", "dose",
                "change_reasons", "decision_refs",
            }} for item in week.get("sessions", [])],
        } for week in trajectory.get("weeks", [])]
    source = outlook.get("source_state") or {}
    result["baseline_at_generation"] = source.get("declared_baseline", [])
    result["capability_at_generation"] = source.get("capability_observations", [])
    return result


def audit_workouts(workouts) -> tuple[str, ...]:
    findings = []
    for workout in workouts:
        if workout.rationale.status != "recorded":
            findings.append(f"{workout.name}: original decision trace is {workout.rationale.status}.")
        if workout.exercises:
            findings.append(f"{workout.name}: sets and repetitions describe planned dose; actual load and proximity to failure are unknown. Total session sets are not per-muscle hard sets.")
        unmatched = [e.name for e in workout.exercises if e.exercise_key is None]
        if unmatched:
            findings.append(f"{workout.name}: no exact catalogue match for {', '.join(unmatched)}.")
        for index, first in enumerate(workout.exercises):
            for second in workout.exercises[index + 1:]:
                shared = set(first.movement_patterns) & set(second.movement_patterns)
                if shared:
                    findings.append(f"{workout.name}: {first.name} and {second.name} share catalogue patterns ({', '.join(sorted(shared))}). Overlap may be intentional; these tags alone do not establish redundancy or equivalent stimulus.")
    ordered = sorted(workouts, key=lambda w: (w.date, str(w.session_id)))
    for first, second in zip(ordered, ordered[1:]):
        if (second.date - first.date).days <= 1 and all(
            w.lower_body_load in {'high', 'medium_to_high'} for w in (first, second)
        ):
            findings.append(f"{first.name} ({first.date}) and {second.name} ({second.date}) have adjacent high planned lower-body demand. Review against dated recovery and fixed commitments; this is not measured fatigue.")
    return tuple(findings)
