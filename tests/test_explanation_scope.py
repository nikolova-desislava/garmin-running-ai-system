from datetime import date
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from streamlit.testing.v1 import AppTest

from garmin_training.assistant_adjustments import accept_assistant_proposal
from garmin_training.assistant_context import load_week_context, preview_context
from garmin_training.assistant_contracts import (
    AssistantDecision, Citation, ConversationFact, ConversationMemory, ExplanationDecision,
)
from garmin_training.db.models import AssistantProposal, AssistantRun, AssistantThread, PlanVersion
from garmin_training.evidence_rag import passage_map
from garmin_training.explanation_content import coverage_inventory, enrich_workout
from garmin_training.plan_workflow import PlanConfiguration, build_plan_preview
from garmin_training.planning_assistant import create_assistant_thread, run_assistant_turn, _validate_citations
from garmin_training.planning_lifecycle import accept_plan_version, create_plan_draft
from garmin_training.ui.assistant import _quick_questions, _render_message
from garmin_training.workout_architecture import default_exercise_catalog
from garmin_training.running_trajectory import RUNNING_TEMPLATE_CATALOG
from test_planning_assistant import assistant_factory, FakeAssistantModel, _strength_plan  # noqa: F401


@pytest.mark.parametrize("decision", [
    AssistantDecision(action="propose_substitution", target_exercise="Romanian deadlift"),
    AssistantDecision(action="propose_session_adjustment", adjustment_reason="ordinary_fatigue"),
    AssistantDecision(action="propose_week_schedule"),
    AssistantDecision(action="symptom_guidance"),
    AssistantDecision(action="clarify", clarification="Can you walk normally?",
                      clarification_for="symptom_guidance", clarification_slots=("can_walk_normally",)),
])
def test_legacy_or_injected_routes_cannot_reach_mutations_or_assessment(assistant_factory, decision):
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown="# Strength")
        accept_plan_version(session, version.id)
        thread = create_assistant_thread(session, selected_week=date(2026, 9, 21),
                                         selected_session_id=version.sessions[0].id)
        thread_id = thread.id
        original = [(str(w.id), list(w.exercises)) for w in version.sessions]
    model = FakeAssistantModel(decision)
    result = run_assistant_turn(assistant_factory, thread_id=thread_id, question="Help me with this workout",
                                as_of=date(2026, 9, 20), model=model, synthetic=True)
    assert result.action == "boundary" and result.proposal_id is None
    assert model.answer_calls == 0
    assert not any(e["step"] in {"build_candidates", "select_candidate", "persist_proposal"} for e in result.trace)
    with assistant_factory() as session:
        assert session.scalar(select(func.count()).select_from(AssistantProposal)) == 0
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 1
        saved = session.get(PlanVersion, version.id)
        assert [(str(w.id), list(w.exercises)) for w in saved.sessions] == original
        assert not session.get(AssistantRun, result.run_id).state["conversation_memory"]["facts"] == [
            {"key": "can_walk_normally", "value": True}]


@pytest.mark.parametrize("question", [
    "My ankle hurts. What should I do?", "Can I train with diabetes?", "Replace this exercise",
    "Move my run to Friday", "Reduce my sets", "Treat my knee pain", "Diagnose my injury",
])
def test_explicit_scope_boundary_does_not_call_model(assistant_factory, question):
    class NeverCalled(FakeAssistantModel):
        def decide(self, *args):
            raise AssertionError("Explicit boundary should not require provider routing")
    with assistant_factory.begin() as session:
        identity = create_assistant_thread(session, selected_week=date(2026, 9, 21)).id
    result = run_assistant_turn(assistant_factory, thread_id=identity, question=question,
                                as_of=date(2026, 9, 20), model=NeverCalled(AssistantDecision(action="inspect_week")))
    assert result.action == "boundary" and not result.evidence_trail
    assert "Can you walk" not in result.answer.answer


def test_router_provider_contract_does_not_expose_legacy_actions():
    for action in ("propose_substitution", "propose_session_adjustment", "propose_week_schedule", "symptom_guidance"):
        with pytest.raises(ValidationError):
            ExplanationDecision(action=action)


def test_coverage_includes_every_catalogue_exercise_and_run_template():
    coverage = coverage_inventory()
    assert set(coverage["exercises"]) == set(default_exercise_catalog())
    assert len(coverage["exercises"]) == 34
    assert all(all(fields.values()) for fields in coverage["exercises"].values())
    assert set(coverage["running_templates"]) == {t.template_id for t in RUNNING_TEMPLATE_CATALOG}
    assert all(coverage["running_templates"].values())


def test_generated_workouts_have_descriptions_and_true_saved_reasons_without_mutation(assistant_factory):
    with assistant_factory() as session:
        preview = build_plan_preview(session, PlanConfiguration(start_date=date(2026, 10, 19)), cutoff=date(2026, 10, 10))
        original = preview.model_dump_json()
        for week in range(4):
            context = preview_context(preview, week)
            for workout in context.workouts:
                assert workout.rationale.status == "recorded"
                assert workout.rationale.reasons
                assert all(e.explanation for e in workout.exercises)
                if workout.session_type == "run":
                    assert workout.explanation["template_id"]
                    assert any(label == "Explain the run structure" for label, _ in _quick_questions(context, workout))
        assert preview.model_dump_json() == original


def test_old_workout_has_facts_but_no_invented_selection_reason(assistant_factory):
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown="# Strength")
        accept_plan_version(session, version.id)
        context, selected = load_week_context(session, date(2026, 9, 21), as_of=date(2026, 9, 20),
                                               selected_session_id=version.sessions[0].id)
    assert selected.rationale.status == "unavailable"
    assert not selected.rationale.reasons
    assert selected.exercises[0].explanation["description"]
    assert not any(label == "Why these choices?" for label, _ in _quick_questions(context, selected))
    unknown = selected.exercises[0].model_copy(update={"exercise_key": None, "name": "Custom exercise"})
    unmatched = enrich_workout(selected.model_copy(update={"exercises": (unknown,)}))
    assert not unmatched.exercises[0].explanation
    assert not any(label == "Muscles and movement roles" for label, _ in _quick_questions(context, unmatched))


def test_evidence_snapshot_is_saved_with_resolved_target_and_persists_source_text(assistant_factory):
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown="# Strength")
        accept_plan_version(session, version.id)
        thread = create_assistant_thread(session, selected_week=date(2026, 9, 21), selected_session_id=version.sessions[0].id)
        identity = thread.id
    result = run_assistant_turn(assistant_factory, thread_id=identity, question="Explain this workout",
                                as_of=date(2026, 9, 20), model=FakeAssistantModel(AssistantDecision(action="explain_workout")))
    trail = result.evidence_trail
    assert trail["facts"][0]["workout"] == "Lower-body strength"
    assert trail["recorded_decisions"][0]["status"] == "unavailable"
    assert trail["research"][0]["excerpt"]
    assert "authored" in trail["research"][0]["excerpt_basis"]
    with assistant_factory() as session:
        assert session.get(AssistantThread, identity).messages[-1]["evidence_trail"] == trail
        assert session.get(AssistantRun, result.run_id).state["evidence_trail"] == trail
    # Rendering with a missing current library must preserve the original excerpt.
    message = {"role": "assistant", "content": result.answer.answer, "evidence_trail": trail}
    def render_fixture(message):
        from garmin_training.ui.assistant import _render_message
        _render_message(message, {})
    app = AppTest.from_function(render_fixture, args=(message,)).run()
    assert not app.exception
    assert any(e.label == "Why this plan?" for e in app.expander)
    assert any("unavailable or changed" in c.value for c in app.caption)
    assert any(trail["research"][0]["excerpt"] == item.value for item in app.markdown)
    assert not any(b.label == "Accept change" for b in app.button)


def test_fabricated_supporting_excerpt_is_rejected():
    from garmin_training.assistant_contracts import AssistantAnswer
    from garmin_training.evidence_rag import retrieve_evidence
    evidence = retrieve_evidence("strength training running economy").hits
    citation = Citation(passage_id=evidence[0].passage.passage_id, claim="Claim", supporting_excerpt="a fabricated quotation")
    assert "exact text" in _validate_citations(AssistantAnswer(answer="Answer", citations=(citation,)), evidence)


def test_pending_legacy_proposal_cannot_be_accepted_and_is_not_deleted(assistant_factory):
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown="# Strength")
        accept_plan_version(session, version.id)
        thread = create_assistant_thread(session, selected_week=date(2026, 9, 21))
        run = AssistantRun(thread_id=thread.id, status="awaiting_approval", request="Old request",
                           prompt_version="legacy", state={}, trace=[], usage={})
        session.add(run)
        session.flush()
        proposal = AssistantProposal(thread_id=thread.id, run_id=run.id, kind="exercise_substitution",
                                     source_version_id=version.id, source_session_id=version.sessions[0].id,
                                     source_fingerprint="legacy", candidate_id="legacy", payload={}, rationale="Old reason", evidence_refs=[])
        session.add(proposal)
        session.flush()
        identity = proposal.id
    with assistant_factory.begin() as session:
        with pytest.raises(ValueError, match="disabled"):
            accept_assistant_proposal(session, identity, as_of=date(2026, 9, 20))
        assert session.get(AssistantProposal, identity).status == "pending"
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 1


def test_symptom_facts_are_not_portable_to_a_new_context():
    from garmin_training.planning_assistant import _portable_memory
    memory = ConversationMemory(intent="symptom_guidance", facts=(ConversationFact(key="swelling", value=True),))
    assert _portable_memory(memory) == ConversationMemory()


def test_missing_selection_reason_is_not_sent_to_model_for_rationalization(assistant_factory):
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown="# Strength")
        accept_plan_version(session, version.id)
        identity = create_assistant_thread(session, selected_week=date(2026, 9, 21), selected_session_id=version.sessions[0].id).id
    model = FakeAssistantModel(AssistantDecision(action="explain_workout"))
    result = run_assistant_turn(assistant_factory, thread_id=identity, question="Why were these exercises chosen?",
                                as_of=date(2026, 9, 20), model=model)
    assert model.answer_calls == 0
    assert "not recorded" in result.answer.answer
    assert "Hip hinge" in result.answer.sections[0].content
    assert not result.answer.citations


def test_explicit_boundary_works_without_api_credentials(assistant_factory, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with assistant_factory.begin() as session:
        identity = create_assistant_thread(session, selected_week=date(2026, 9, 21)).id
    result = run_assistant_turn(assistant_factory, thread_id=identity, question="Treat my knee pain", as_of=date(2026, 9, 20))
    assert result.action == "boundary" and result.usage == {}


def test_review_packet_contains_five_synthetic_cases_and_refuses_overwrite(tmp_path):
    from scripts.review_workout_explanations import write_review_packet
    packet = write_review_packet(tmp_path / "review")
    assert {row["case"] for row in packet["cases"]} == {
        "strength", "hyrox", "quality_run", "week_progression", "older_missing_reason",
    }
    older = next(row for row in packet["cases"] if row["case"] == "older_missing_reason")
    assert "not recorded" in older["draft"]
    assert "model-free" in packet["status"]
    with pytest.raises(FileExistsError):
        write_review_packet(tmp_path / "review")
