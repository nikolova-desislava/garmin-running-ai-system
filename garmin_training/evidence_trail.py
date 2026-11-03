"""Server-built, frozen provenance for an explanation; never model-authored facts."""
from garmin_training.evidence_rag import corpus_hash
from garmin_training.explanation_content import CONTENT_VERSION


def build_evidence_trail(context, selected, answer, evidence) -> dict:
    subjects = (selected,) if selected else context.workouts
    facts = [{"workout": w.name, "date": w.date.isoformat(),
              "source_refs": list(w.source_refs), "prescription": {
                  "purpose": w.purpose, "run_format": w.run_format,
                  "distance_km": w.distance_km, "duration_min": w.duration_min,
                  "exercises": [{"name": e.name, "sets": e.sets, "reps": e.reps,
                                 "description": e.explanation} for e in w.exercises]},
              "outcome": w.outcome} for w in subjects]
    decisions = [{"workout": w.name, "status": w.rationale.status,
                  "intention_id": w.rationale.intention_id,
                  "reasons": list(w.rationale.reasons),
                  "decisions": list(w.rationale.decisions),
                  "original_prescription": w.rationale.original_prescription if w.rationale.status == "changed" else {},
                  "limitations": list(w.rationale.limitations)} for w in subjects]
    claims = (*context.planning_claims, *(c for w in subjects for c in w.planning_claims))
    claims = list({c.claim_id: c.model_dump(mode="json") for c in claims}.values())
    passages = {hit.passage.passage_id: hit.passage for hit in evidence}
    research = []
    for citation in answer.citations:
        passage = passages.get(citation.passage_id)
        if passage is None:
            continue  # citation validation rejects this before persistence
        research.append({
            "claim": citation.claim, "passage_id": passage.passage_id,
            "title": passage.title, "section": passage.section,
            "excerpt": citation.supporting_excerpt or " ".join(passage.text.split()[:90]),
            "excerpt_basis": "Excerpt from the project's authored evidence note or review, not a verbatim quotation from the linked primary source.",
            "source_path": passage.source_path, "source_kind": passage.source_kind,
            "access_level": passage.access_level, "urls": list(passage.urls),
            "content_hash": passage.content_hash,
            "limitations": list(passage.limitations) or [
                "This passage supports general principles only to its stated scope; it does not establish an optimal personalized dose."
            ],
        })
    return {"version": "explanation-evidence-trail-v1", "content_version": CONTENT_VERSION,
            "source_fingerprint": context.source_fingerprint,
            "corpus_hash": corpus_hash(tuple(passages.values())),
            "context_kind": context.context_kind, "as_of": context.as_of.isoformat() if context.as_of else None,
            "facts": facts, "goals": list(context.goals),
            "current_declared_baseline": list(context.athlete_baseline),
            "baseline_at_generation": context.outlook.get("baseline_at_generation", []),
            "capability_at_generation": context.outlook.get("capability_at_generation", []),
            "commitments": [c.model_dump(mode="json") for c in context.future_commitments],
            "feedback": list(context.recovery), "recorded_decisions": decisions,
            "planning_claims": claims, "research": research,
            "uncertainty": list(dict.fromkeys((*answer.limitations, *(note for w in subjects for note in w.rationale.limitations))))}
