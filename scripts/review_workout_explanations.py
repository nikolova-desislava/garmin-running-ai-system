"""Create synthetic, model-free explanation examples and a coverage inventory.

These are review drafts, not observed live-model answers or evidence of AI quality.
No .env, private files, application database or provider credentials are used.
"""
from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from garmin_training.assistant_context import preview_context
from garmin_training.assistant_contracts import AssistantAnswer, Citation, WorkoutRationale
from garmin_training.db.base import Base
from garmin_training.evidence_rag import retrieve_evidence
from garmin_training.evidence_trail import build_evidence_trail
from garmin_training.explanation_content import coverage_inventory
from garmin_training.plan_workflow import PlanConfiguration, WeeklyRhythm, build_plan_preview
from garmin_training.training_profile import save_training_profile


def build_review_packet():
    with TemporaryDirectory(prefix="runsage-explanation-review-") as temporary:
        engine = create_engine(f"sqlite:///{Path(temporary) / 'synthetic.sqlite'}")
        Base.metadata.create_all(engine)
        factory = sessionmaker(engine)
        try:
            with factory.begin() as session:
                save_training_profile(session, {
                    "legacy_preferences_reviewed": True,
                    "mileage": {"average_km_per_week": 18.0, "period_end": "2026-10-10"},
                    "recent_run_frequency": {"runs_per_week": 3, "period_end": "2026-10-10"},
                    "longest_run": {"distance_km": 8.0, "performed_on": "2026-10-09"},
                    "running_benchmark": {"distance": "5k", "elapsed_seconds": 1800, "kind": "actual", "as_of": "2026-10-01"},
                    "gym_access": "standard_gym",
                    "familiarity": {"running": "some_experience", "strength": "experienced", "hyrox": "some_experience"},
                }, expected_revision=0, as_of=date(2026, 10, 10))
                preview = build_plan_preview(session, PlanConfiguration(
                    start_date=date(2026, 10, 19), primary_goal="hyrox.performance",
                    secondary_goal="running.performance", rhythm=WeeklyRhythm(run_days=3, strength_days=2),
                ), cutoff=date(2026, 10, 10))
                context = preview_context(preview, 0)
        finally:
            engine.dispose()
    strength = next(w for w in context.workouts if w.session_type == "strength")
    hyrox = next(w for w in context.workouts if w.session_type == "hyrox")
    quality = next(w for w in context.workouts if w.session_type == "run" and w.explanation.get("family") in {"controlled_stamina", "faster_aerobic", "mixed_intervals"})
    older = strength.model_copy(update={
        "rationale": WorkoutRationale(limitations=("The original selection reason was not recorded.",)),
        "planning_claims": (),
    })
    rows = []
    goal_titles = ", then ".join(g.get("title", "training") for g in context.goals)
    for key, selected in (("strength", strength), ("hyrox", hyrox), ("quality_run", quality),
                          ("week_progression", None), ("older_missing_reason", older)):
        # This text is intentionally assembled from inspectable saved/descriptive
        # content. It is never labelled as a production model response.
        if selected is None:
            text = f"This preview week contains {len(context.workouts)} workouts for HYROX performance with running as a secondary goal. "
            decisions = context.outlook.get("running_trajectory", {}).get("weeks", [{}])[0].get("decisions", [])
            text += " ".join(reason for decision in decisions[:2] for reason in decision.get("reasons", ())[:1])
            query = "concurrent strength endurance training"
        else:
            text = f"{selected.name} ({selected.date}): {selected.purpose} "
            text += f"The plan's saved priorities are {goal_titles}. "
            before = [w for w in context.workouts if w.date < selected.date]
            after = [w for w in context.workouts if w.date > selected.date]
            if before:
                preceding = max(before, key=lambda w: w.date)
                text += f"In the saved week it follows {preceding.name} on {preceding.date:%A}. "
            if after:
                following = min(after, key=lambda w: w.date)
                text += f"It precedes {following.name} on {following.date:%A}. "
            if selected.exercises:
                text += " ".join(f"{e.name}: {e.explanation['description']}" for e in selected.exercises[:2])
            elif selected.explanation:
                text += selected.explanation["structure_notes"]
            if selected.rationale.status == "unavailable":
                text += " The original selection reason was not recorded. These documented exercise descriptions explain general roles only."
            else:
                text += " Recorded selection reason: " + selected.rationale.reasons[0]
            query = "HYROX running station demands" if key == "hyrox" else "running interval training" if key == "quality_run" else "strength training running economy"
        evidence = retrieve_evidence(query, limit=3).hits
        # An authored draft claim repeats the supplied note, avoiding a claim of
        # independently reviewed semantic entailment.
        passage = evidence[0].passage
        excerpt = " ".join(passage.text.split()[:70])
        answer = AssistantAnswer(answer=text, citations=(Citation(
            passage_id=passage.passage_id, claim="Relevant training context from the authored evidence note; review applicability below.",
            supporting_excerpt=excerpt,
        ),))
        rows.append({"case": key, "draft": text,
                     "evidence_trail": build_evidence_trail(context, selected, answer, evidence)})
    return {"status": "Synthetic model-free drafts. Live-model quality and user review pending.",
            "coverage": coverage_inventory(), "cases": rows}


def write_review_packet(output: Path):
    packet = build_review_packet()
    output.mkdir(parents=True, exist_ok=False)
    (output / "examples.json").write_text(json.dumps(packet, indent=2) + "\n")
    lines = ["# Workout explanation review", "", packet["status"], "",
             "All inputs are synthetic. These examples show available content and provenance, not production AI output.", "",
             "Review: Is the explanation useful and concise? Are general facts separate from recorded reasons? Does the passage support the claim at its stated specificity?", ""]
    for row in packet["cases"]:
        lines.extend([f"## {row['case'].replace('_', ' ').title()}", "", row["draft"], "", "### Evidence trail preview", ""])
        for item in row["evidence_trail"]["recorded_decisions"]:
            lines.append(f"- {item['workout']}: selection reason {item['status']}.")
        for ref in row["evidence_trail"]["research"]:
            lines.extend(["", ref["claim"], "", f"Source: {ref['title']} · {ref['section']}", "",
                          ref["excerpt_basis"], "", ref["excerpt"], ""])
            lines.extend(f"- [Linked source]({url})" for url in ref["urls"])
            lines.extend(f"- Limitation: {limit}" for limit in ref["limitations"])
        lines.extend(["", "Review status: pending.", ""])
    (output / "review.md").write_text("\n".join(lines))
    return packet


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="New directory; existing paths are refused.")
    args = parser.parse_args()
    result = write_review_packet(args.output_dir)
    print(f"Prepared {len(result['cases'])} synthetic draft examples at {args.output_dir.resolve()}")
