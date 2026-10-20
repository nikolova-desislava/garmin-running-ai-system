"""Produce synthetic workout review examples offline, using only temporary SQLite."""
from __future__ import annotations

import argparse
from datetime import date, timedelta
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from garmin_training.assistant_adjustments import session_adjustment_candidates
from garmin_training.assistant_context import load_week_context
from garmin_training.calendar_request_service import create_workout_request
from garmin_training.db.base import Base
from garmin_training.plan_workflow import (
    PlanConfiguration, WeeklyRhythm, build_plan_preview, accept_plan_preview,
)
from garmin_training.planning_lifecycle import get_plan_version, plan_version_to_json
from garmin_training.training_profile import save_training_profile
from garmin_training.workout_architecture import default_exercise_catalog

CUTOFF = date(2026, 10, 20)
START = date(2026, 10, 26)


def build_examples():
    examples = {}
    for name, strength_days in (("normal", 3), ("crowded", 2)):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        try:
            with Session(engine) as session:
                save_training_profile(session, {
                    "legacy_preferences_reviewed": True,
                    "mileage": {"average_km_per_week": 18.0, "period_end": CUTOFF.isoformat()},
                    "recent_run_frequency": {"runs_per_week": 3, "period_end": CUTOFF.isoformat()},
                    "longest_run": {"distance_km": 8.0, "performed_on": CUTOFF.isoformat()},
                    "gym_access": "standard_gym",
                    "familiarity": {"strength": "experienced", "plyometrics": "some_experience"},
                }, expected_revision=0, as_of=CUTOFF)
                if name == "crowded":
                    for offset, label, intensity in (
                        (1, "Dance class", "hard"), (5, "Social climbing", "moderate"),
                    ):
                        create_workout_request(session, {
                            "week_start": START, "request_date": START + timedelta(days=offset),
                            "workout": {"activity_type": "other", "description": label, "intensity": intensity},
                        })
                preview = build_plan_preview(session, PlanConfiguration(
                    start_date=START, primary_goal="hyrox.performance",
                    secondary_goal="running.performance",
                    rhythm=WeeklyRhythm(run_days=3, strength_days=strength_days),
                ), cutoff=CUTOFF)
                examples[name] = {
                    "synthetic": True, "configuration": preview.configuration.model_dump(mode="json"),
                    "plans": preview.plans, "outlook": preview.outlook.model_dump(mode="json"),
                }
                for week in preview.outlook.hybrid_outlook.weeks:
                    for workout in week.sessions:
                        items = [item for block in workout.dose.blocks for item in block.items]
                        assert all(item.classification != "unknown" for item in items)
                        for item in items:
                            assert any(getattr(item, field) is not None for field in
                                       ("repetitions", "duration", "distance")), (
                                name, str(workout.scheduled_date), item.model_dump(),
                            )
                if name == "normal":
                    ids = accept_plan_preview(session, preview, as_of=CUTOFF)
                    session.flush()
                    before = plan_version_to_json(get_plan_version(session, ids[0]))
                    week, _ = load_week_context(session, START, as_of=CUTOFF)
                    workout = next(w for w in week.workouts if w.name == "Lower Body Strength")
                    candidates = session_adjustment_candidates(
                        session, week, workout, reason="ordinary_fatigue",
                    )
                    after = plan_version_to_json(get_plan_version(session, ids[0]))
                    assert before == after and candidates
                    examples["fatigue"] = {
                        "synthetic": True,
                        "request": "My quads are tired today, without pain.",
                        "original": workout.model_dump(mode="json"),
                        "candidates": [c.model_dump(mode="json") for c in candidates],
                        "plan_unchanged": True,
                        "limitation": "General fatigue adjustment only. Main quad work remains. No targeted relief claim.",
                    }
        finally:
            engine.dispose()
    return examples


def render(examples):
    lines = [
        "# Synthetic v1 workout review", "",
        "No model calls. No personal data. All names, dates and baseline values are test fixtures.",
        "Review usefulness and practicality, not proven physiological outcomes.", "",
    ]
    for name in ("normal", "crowded"):
        lines += [f"## {name.title()} week", ""]
        # Also show the second normal week, where the primer defect occurred.
        for plan in examples[name]["plans"][:2 if name == "normal" else 1]:
            for workout in plan["sessions"]:
                lines += [f"### {workout['date']} — {workout['session']}", ""]
                if workout.get("run_format"):
                    lines += [str(workout["run_format"]), ""]
                for exercise in workout.get("exercises") or []:
                    dose = ", ".join(f"{k}: {exercise[k]}" for k in
                                     ("sets", "reps", "duration", "distance", "rest", "notes")
                                     if exercise.get(k) is not None)
                    lines.append(f"- {exercise['name']} — {dose}")
                lines += [""]
    fatigue = examples["fatigue"]
    lines += ["## Fatigue adjustment", "", fatigue["request"], "", fatigue["limitation"], "",
              "Original prescription remains unchanged. Candidate is not accepted.", ""]
    for candidate in fatigue["candidates"]:
        lines += [candidate["summary"], ""]
        for exercise in candidate["changes"].get("exercises", []):
            lines.append(f"- {exercise['name']}: {exercise.get('sets', 'unknown')} sets")
        lines += [""]
    lines += ["## Scheduling observations for review", ""]
    for name in ("normal", "crowded"):
        sessions = [s for plan in examples[name]["plans"][:2] for s in plan["sessions"]]
        for strength in sessions:
            if strength.get("type") not in {"strength", "hyrox"} or strength.get("lower_body_load") != "high":
                continue
            next_date = date.fromisoformat(strength["date"]) + timedelta(days=1)
            for run in sessions:
                if (run["date"] == next_date.isoformat() and run.get("type") == "run"
                        and run.get("intensity") in {"moderate", "hard"}):
                    lines.append(
                        f"- {name.title()}: {strength['session']} on {strength['date']} "
                        f"precedes {run['session']} on {run['date']}."
                    )
        occupied = {s["date"] for s in examples[name]["plans"][0]["sessions"]}
        if len(occupied) == 7:
            lines.append(f"- {name.title()}: all seven days contain training or a commitment.")
    lines += ["", "These are remaining scheduling trade-offs, not evidence of ideal recovery. "
              "Cross-week running/gym spacing was not changed in this pass.", "",
              "## Owner review", "",
              "- Are the exercise choices and order practical?",
              "- Are the normal and crowded weeks practical given these adjacent demanding sessions?",
              "- Is the fatigue limitation clear enough to avoid a misleading promise?", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    examples = build_examples()
    (args.output_dir / "examples.json").write_text(json.dumps(examples, indent=2, default=str) + "\n")
    (args.output_dir / "review.md").write_text(render(examples))
    catalogue = [item.model_dump(mode="json") for item in default_exercise_catalog().values()]
    (args.output_dir / "catalogue.json").write_text(json.dumps(catalogue, indent=2) + "\n")
    print(f"Saved normal, crowded and fatigue examples to {args.output_dir}")


if __name__ == "__main__":
    main()
