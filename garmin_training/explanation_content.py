"""Descriptive content only. Never imported by workout selection or dose policy.

Exercise descriptions reuse the reviewed catalogue rather than maintaining a second
anatomy database. Running notes describe the structure, not a personalized rationale.
"""
from functools import lru_cache
from pathlib import Path
import re

import yaml

from garmin_training.running_trajectory import RUNNING_TEMPLATE_CATALOG


ROOT = Path(__file__).resolve().parents[1]
CONTENT_VERSION = "workout-explanation-content-v1"
MEDICAL_BOUNDARY = (
    "I can explain the saved workout and training evidence, but I cannot assess symptoms, "
    "advise on exercising with pain or disease, or provide treatment guidance. "
    "Please discuss those questions with a qualified healthcare professional."
)
CHANGE_BOUNDARY = (
    "I can explain your workouts, but I cannot replace exercises, change doses or rearrange your plan. "
    "Use the existing plan controls for supported manual edits."
)


def scope_boundary(question: str) -> str | None:
    """Conservative request guard, backed by a read-only graph and router schema.

    This is not a symptom classifier or a guarantee about every possible phrasing.
    General training explanations are still routed by the model.
    """
    if re.search(r"\b(pain|painful|hurts?|swelling|symptoms?|disease|diagnos\w*|treat\w*|"
                 r"rehab\w*|medication|illness|injured|injury|diabetes|pregnan\w*)\b", question, re.I):
        return MEDICAL_BOUNDARY
    if re.search(r"\b(replace|substitute|swap|reschedule|move|change|reduce|increase|add|remove|accept|approve|apply)\b", question, re.I) and re.search(
        r"\b(my|this|today|tomorrow|workout|exercise|session|run|sets?|reps?|dose|plan|schedule|pending|changes?)\b", question, re.I
    ) and not re.search(r"\b(why|explain|what changes|what changed|how .*progress|how .*change)\b", question, re.I):
        return CHANGE_BOUNDARY
    return None


@lru_cache(maxsize=1)
def exercise_explanations() -> dict[str, dict]:
    path = ROOT / "knowledge/workout_library/exercise_catalog.yaml"
    catalogue = yaml.safe_load(path.read_text())
    return {
        item["id"]: {
            "version": CONTENT_VERSION,
            "basis": "Documented catalogue description; not a recorded selection reason.",
            "description": item["muscle_notes"],
            "primary_muscles": item["muscles"],
            "supporting_muscles": item.get("supporting_muscles", []),
            "source_ref": f"knowledge/workout_library/exercise_catalog.yaml#{item['id']}",
            "source_urls": item.get("muscle_sources", []),
            "execution_notes": item["muscle_notes"],
            "limitations": "Technique, loading and variant affect involvement; these are descriptive roles, not measured muscle activation.",
        }
        for item in catalogue["exercises"]
    }


@lru_cache(maxsize=1)
def running_explanations() -> dict[str, dict]:
    content = yaml.safe_load((ROOT / "knowledge/workout_library/run_explanations.yaml").read_text())
    return {
        template.template_id: {
            "version": CONTENT_VERSION,
            "basis": "Documented template purpose and authored structural explanation; not an inferred selection reason.",
            "template_id": template.template_id,
            "family": template.family,
            "purpose": template.purpose,
            "structure_notes": content["families"][template.family],
            "segment_notes": content["segments"],
            "source_refs": ["garmin_training/running_trajectory.py#" + template.template_id,
                            "knowledge/workout_library/run_explanations.yaml"],
        }
        for template in RUNNING_TEMPLATE_CATALOG
    }


def enrich_workout(workout):
    """Attach descriptions through exact identities, never fuzzy names."""
    exercises = tuple(item.model_copy(update={
        "explanation": exercise_explanations().get(item.exercise_key, {}),
    }) for item in workout.exercises)
    structure = workout.rationale.dose
    # Changed prescriptions may not retain the original run structure.
    template_id = structure.get("template_id") if workout.rationale.status == "recorded" else None
    explanation = running_explanations().get(template_id, {}) if workout.session_type == "run" else {}
    if explanation:
        kinds = {segment.get("kind") for segment in structure.get("segments", ())}
        if any(segment.get("recovery_between") for segment in structure.get("segments", ())):
            kinds.add("recovery")
        explanation = {**explanation, "segment_notes": {
            key: value for key, value in explanation["segment_notes"].items() if key in kinds
        }}
    return workout.model_copy(update={"exercises": exercises, "explanation": explanation})


def coverage_inventory() -> dict:
    exercises = exercise_explanations()
    runs = running_explanations()
    return {"version": CONTENT_VERSION,
            "exercises": {key: {"description": bool(value["description"]),
                                "source": bool(value["source_urls"]),
                                "muscles": bool(value["primary_muscles"])} for key, value in exercises.items()},
            "running_templates": {key: bool(value["purpose"] and value["structure_notes"] and value["segment_notes"])
                                  for key, value in runs.items()}}
