"""LangGraph orchestration for the evidence-grounded planning assistant."""

from __future__ import annotations

from datetime import date
from typing import Any, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from garmin_training.assistant_adjustments import (
    compatible_equipment_message, session_adjustment_candidates, substitution_candidates, week_schedule_candidates,
    workout_adjustment_blocker,
)
from garmin_training.assistant_context import load_week_context
from garmin_training.assistant_contracts import (
    AdjustmentCandidate, AssistantAnswer, AssistantDecision, AssistantSection, AssistantTurnResult,
    CandidateSelection, Citation, ConversationMemory, ConversationFact, WeekView, WorkoutView,
)
from garmin_training.assistant_model import AssistantModel, OpenAIAssistantModel, PROMPT_VERSION
from garmin_training.assistant_observability import assistant_trace
from garmin_training.assistant_safety import symptom_disposition
from garmin_training.db.models import AssistantProposal, AssistantRun, AssistantThread
from garmin_training.evidence_rag import EvidenceHit, retrieve_evidence, passages_for_source_refs


class GraphState(TypedDict, total=False):
    question: str
    thread_id: UUID
    run_id: UUID
    selected_week: date
    selected_session_id: UUID | None
    history: tuple[dict, ...]
    context: WeekView
    selected: WorkoutView | None
    decision: AssistantDecision
    evidence: tuple[EvidenceHit, ...]
    candidates: tuple[AdjustmentCandidate, ...]
    selection: CandidateSelection | None
    answer: AssistantAnswer
    proposal_id: UUID | None
    trace: tuple[dict, ...]
    context_override: WeekView | None
    accepted_plan_id: UUID | None
    expected_fingerprint: str | None
    memory: ConversationMemory
    candidate_message: str | None


def _event(state: GraphState, name: str, **values) -> tuple[dict, ...]:
    return (*state.get("trace", ()), {"step": name, **values})


def _selected_payload(selected: WorkoutView | None):
    return selected.model_dump(mode="json") if selected else None


def _validate_citations(answer: AssistantAnswer, evidence: tuple[EvidenceHit, ...]) -> str | None:
    available = {item.passage.passage_id for item in evidence}
    invalid = sorted({citation.passage_id for citation in answer.citations} - available)
    return f"Citations reference unavailable passages: {', '.join(invalid)}" if invalid else None


def _validate_answer_shape(answer: AssistantAnswer, action: str) -> str | None:
    expected = {
        "explain_workout": {"workout_explanation"},
        "inspect_week": {"progression_explanation", "plan_audit"},
        "answer_evidence": {"evidence_answer"},
        "symptom_guidance": {"workout_adjustment"},
    }.get(action)
    if expected and answer.response_type not in expected:
        return f"Response type must be one of {sorted(expected)} for action {action}."
    required_section = {
        "explain_workout": {"reasoning", "plan_facts"},
        "inspect_week": {"reasoning", "plan_facts"},
        "answer_evidence": {"evidence"},
        "symptom_guidance": {"recommendation"},
    }.get(action)
    if required_section and not (required_section & {item.kind for item in answer.sections}):
        return f"Response for {action} requires one of these sections: {sorted(required_section)}."
    return None


def _normalize_answer_shape(answer: AssistantAnswer, action: str) -> AssistantAnswer:
    """Normalize semantically valid symptom guidance before spending a repair call."""
    if action != "symptom_guidance":
        return answer
    sections = answer.sections
    if not any(item.kind == "recommendation" for item in sections):
        sections = (AssistantSection(
            kind="recommendation", heading="Workout handling", content=answer.answer,
        ), *sections)
    return answer.model_copy(update={"response_type": "workout_adjustment", "sections": sections})


def _merge_memory(memory: ConversationMemory, decision: AssistantDecision) -> tuple[ConversationMemory, AssistantDecision]:
    facts = memory.fact_map()
    for item in decision.fact_updates:
        facts[item.key] = item.value
    incoming_intent = decision.clarification_for if decision.action == "clarify" else decision.action
    same_intent = memory.intent == incoming_intent
    rounds = memory.clarification_rounds if same_intent else 0
    prior_asked = memory.asked_slots if same_intent else ()
    unresolved = tuple(slot for slot in decision.clarification_slots if slot not in facts)
    asked = tuple(dict.fromkeys((*prior_asked, *unresolved)))
    effective = decision
    if decision.action == "clarify":
        if not unresolved or rounds >= 1:
            effective = decision.model_copy(update={
                "action": decision.clarification_for,
                "clarification": None,
                "clarification_for": None,
                "clarification_slots": (),
            })
        else:
            rounds += 1
    intent = incoming_intent
    merged = ConversationMemory(
        intent=intent,
        facts=tuple(ConversationFact(key=key, value=value) for key, value in facts.items()),
        asked_slots=asked,
        clarification_rounds=rounds,
    )
    return merged, effective


def _build_graph(session_factory, model: AssistantModel, *, as_of: date):
    graph = StateGraph(GraphState)

    def load_context(state):
        with session_factory() as session:
            context = state.get("context_override")
            if context is not None:
                if context.context_kind != "preview" or context.week_start != state["selected_week"]:
                    raise ValueError("Preview context does not match the conversation.")
                selected = next((w for w in context.workouts if w.session_id == state.get("selected_session_id")), None)
            else:
                context, selected = load_week_context(
                    session, state["selected_week"], as_of=as_of,
                    selected_session_id=state.get("selected_session_id"),
                    accepted_plan_id=state.get("accepted_plan_id"),
                )
            if state.get("expected_fingerprint") and state["expected_fingerprint"] != context.source_fingerprint:
                raise ValueError("Training context changed. Reopen the assistant and ask again.")
            # Use the persisted message/run link: database timestamps can tie
            # for successive turns, especially in the synthetic SQLite demo.
            previous_id = next((item["run_id"] for item in reversed(state["history"])
                                if item.get("role") == "assistant" and item.get("run_id")), None)
            previous = session.get(AssistantRun, UUID(previous_id)) if previous_id else None
            if previous is None:
                previous = session.scalar(select(AssistantRun).where(
                    AssistantRun.thread_id == state["thread_id"], AssistantRun.id != state["run_id"],
                    AssistantRun.status.in_(("completed", "awaiting_approval")),
                ).order_by(AssistantRun.created_at.desc(), AssistantRun.id.desc()).limit(1))
            same_context = not previous or previous.state.get("source_fingerprint") == context.source_fingerprint
            history = state["history"] if same_context else ()
            memory = ConversationMemory.model_validate(
                previous.state.get("conversation_memory", {}) if previous and same_context else {}
            )
        return {"context": context, "selected": selected,
                "history": history, "memory": memory,
                "trace": _event(state, "load_context", workouts=len(context.workouts),
                                selected=bool(selected), fingerprint=context.source_fingerprint[:12])}

    def decide(state):
        decision = model.decide(
            state["question"], state["context"], _selected_payload(state.get("selected")),
            state["history"], state["memory"])
        memory, decision = _merge_memory(state["memory"], decision)
        if state["context"].context_kind == "preview" and decision.action.startswith("propose_"):
            decision = AssistantDecision(
                action="boundary",
                clarification=("This is an unaccepted preview. Use Edit schedule or Rebuild preview to change it; "
                               "I can explain its workouts here. Workout adjustments become available after acceptance."),
                fact_updates=decision.fact_updates,
            )
        if decision.action == "symptom_guidance":
            disposition, missing = symptom_disposition(memory)
            if disposition == "needs_safety_context":
                decision = AssistantDecision(
                    action="clarify",
                    clarification=("Before changing the workout: can you walk normally, and was there any swelling "
                                   "or sudden injury?"),
                    clarification_for="symptom_guidance",
                    clarification_slots=missing,
                )
                memory, decision = _merge_memory(memory, decision)
            else:
                facts = tuple(item for item in memory.facts if item.key != "symptom_disposition")
                memory = memory.model_copy(update={
                    "facts": (*facts, ConversationFact(key="symptom_disposition", value=disposition)),
                })
        if decision.action in {"explain_workout", "propose_substitution", "propose_session_adjustment", "symptom_guidance"} and not state.get("selected"):
            decision = AssistantDecision(
                action="clarify", clarification="Which saved workout should I use?",
                clarification_for=decision.action, clarification_slots=("target_workout",),
            )
            memory = memory.model_copy(update={
                "asked_slots": tuple(dict.fromkeys((*memory.asked_slots, "target_workout"))),
                "clarification_rounds": memory.clarification_rounds + 1,
            })
        if decision.action in {"propose_substitution", "propose_session_adjustment"} and state.get("selected"):
            blocked = workout_adjustment_blocker(state["selected"], as_of=as_of)
            if blocked:
                decision = AssistantDecision(action="boundary", clarification=blocked)
        if (decision.action == "propose_session_adjustment"
                and decision.adjustment_reason not in {"limited_time", "ordinary_fatigue"}):
            decision = AssistantDecision(action="boundary", clarification=(
                "Whole-workout adjustments currently support limited time or ordinary fatigue. "
                "For an equipment issue or preference, name the exercise you want to replace."
            ))
        return {"decision": decision, "memory": memory,
                "trace": _event(state, "model_route", action=decision.action)}

    def route(state):
        if state["decision"].action in {"clarify", "boundary"}:
            return "clarify"
        if state["decision"].action.startswith("propose_"):
            return "retrieve_for_proposal"
        return "retrieve_for_answer"

    def clarify(state):
        boundary = state["decision"].action == "boundary"
        answer = AssistantAnswer(
            answer=state["decision"].clarification or "Please clarify your request.",
            response_type="general" if boundary else "clarification",
            headline=("Preview is read-only" if state["context"].context_kind == "preview"
                      else "Change unavailable") if boundary else "One detail needed",
        )
        return {"answer": answer, "trace": _event(state, "clarification")}

    def retrieve(state):
        query = state["decision"].evidence_query or state["question"]
        result = retrieve_evidence(query, limit=6)
        # Explicit saved-policy lineage outranks a fuzzy match. It still does
        # not turn a broad principle into proof of an exact dose.
        selected = state.get("selected")
        claims = (*state["context"].planning_claims, *((selected.planning_claims) if selected else ()))
        refs = tuple(dict.fromkeys(ref for claim in claims for ref in claim.evidence_refs))
        linked = [EvidenceHit(passage=passage, score=1, lexical_score=1, character_score=1,
                              matched_terms=("explicit_policy_lineage",))
                  for passage in passages_for_source_refs(refs)]
        hits = tuple({hit.passage.passage_id: hit for hit in (*linked, *result.hits)}.values())[:8]
        return {"evidence": hits,
                "trace": _event(state, "retrieve_evidence", hits=len(hits), linked_sources=len(linked),
                                unsupported=not hits, corpus_hash=result.corpus_hash[:12])}

    def answer(state):
        result = model.answer(
            state["question"], state["context"], _selected_payload(state.get("selected")),
            state.get("evidence", ()), state["history"], action=state["decision"].action,
            memory=state["memory"],
        )
        result = _normalize_answer_shape(result, state["decision"].action)
        issue = _validate_citations(result, state.get("evidence", ())) or _validate_answer_shape(
            result, state["decision"].action,
        )
        if issue:
            result = model.answer(
                state["question"], state["context"], _selected_payload(state.get("selected")),
                state.get("evidence", ()), state["history"], action=state["decision"].action,
                memory=state["memory"], correction=issue,
            )
            result = _normalize_answer_shape(result, state["decision"].action)
            issue = _validate_citations(result, state.get("evidence", ())) or _validate_answer_shape(
                result, state["decision"].action,
            )
            if issue:
                raise ValueError(issue)
        return {"answer": result,
                "trace": _event(state, "model_answer", citations=len(result.citations))}

    def candidates(state):
        decision, selected = state["decision"], state.get("selected")
        candidate_message = None
        with session_factory() as session:
            if decision.action == "propose_substitution":
                candidate_message = compatible_equipment_message(
                    session, state["context"], selected,
                    target_exercise=decision.target_exercise or "",
                    requested_equipment=decision.requested_equipment,
                )
                values = () if candidate_message else substitution_candidates(
                    session, state["context"], selected, target_exercise=decision.target_exercise or "",
                    requested_equipment=decision.requested_equipment)
            elif decision.action == "propose_session_adjustment":
                values = session_adjustment_candidates(
                    session, state["context"], selected,
                    reason=decision.adjustment_reason or "",
                )
            else:
                values = week_schedule_candidates(session, state["context"], as_of=as_of)
        return {"candidates": values, "candidate_message": candidate_message,
                "trace": _event(state, "build_candidates", count=len(values),
                                kind=decision.action)}

    def select_candidate(state):
        values = state.get("candidates", ())
        if state.get("candidate_message"):
            selection = CandidateSelection(action="no_change", rationale=state["candidate_message"])
        elif not values:
            selection = CandidateSelection(
                action="no_change", rationale="No supported valid alternative is available for this request."
            )
        else:
            selection = model.select(
                state["question"], state["context"], values, state.get("evidence", ()))
            if selection.action == "select" and selection.candidate_id not in {item.candidate_id for item in values}:
                raise ValueError("The model selected a candidate outside the validated pool")
        return {"selection": selection,
                "trace": _event(state, "select_candidate", action=selection.action,
                                candidate_id=selection.candidate_id)}

    def persist_proposal(state):
        selection = state["selection"]
        if selection.action == "clarify":
            return {"answer": AssistantAnswer(answer=selection.clarification or selection.rationale),
                    "trace": _event(state, "proposal_clarification")}
        if selection.action == "no_change":
            compatible = bool(state.get("candidate_message"))
            answer = AssistantAnswer(
                answer=selection.rationale,
                response_type="workout_adjustment" if compatible else "general",
                headline="No plan change needed" if compatible else None,
                sections=(AssistantSection(
                    kind="recommendation", heading="Use the current exercise",
                    content=selection.rationale,
                ),) if compatible else (),
            )
            return {"answer": answer,
                    "trace": _event(state, "no_change")}
        candidate = next(item for item in state["candidates"] if item.candidate_id == selection.candidate_id)
        evidence_refs = [item.passage.passage_id for item in state.get("evidence", ())]
        with session_factory.begin() as session:
            proposal = AssistantProposal(
                thread_id=state["thread_id"], run_id=state["run_id"], kind=candidate.kind,
                source_version_id=candidate.source_version_id,
                source_session_id=candidate.source_session_id,
                source_fingerprint=candidate.source_fingerprint, candidate_id=candidate.candidate_id,
                payload={"changes": candidate.changes, "features": candidate.features,
                         "findings": list(candidate.findings), "label": candidate.label,
                         "summary": candidate.summary},
                rationale=selection.rationale, evidence_refs=evidence_refs,
            )
            session.add(proposal)
            session.flush()
            proposal_id = proposal.id
        answer = AssistantAnswer(
            answer=f"{selection.rationale}\n\nProposed change: {candidate.label}. {candidate.summary}",
            limitations=candidate.findings,
        )
        return {"proposal_id": proposal_id, "answer": answer,
                "trace": _event(state, "persist_proposal", proposal_id=str(proposal_id))}

    graph.add_node("load_context", load_context)
    graph.add_node("decide", decide)
    graph.add_node("clarify", clarify)
    graph.add_node("retrieve_for_answer", retrieve)
    graph.add_node("retrieve_for_proposal", retrieve)
    graph.add_node("answer", answer)
    graph.add_node("candidates", candidates)
    graph.add_node("select_candidate", select_candidate)
    graph.add_node("persist_proposal", persist_proposal)
    graph.add_edge(START, "load_context")
    graph.add_edge("load_context", "decide")
    graph.add_conditional_edges("decide", route, {
        "clarify": "clarify", "retrieve_for_answer": "retrieve_for_answer",
        "retrieve_for_proposal": "retrieve_for_proposal",
    })
    graph.add_edge("clarify", END)
    graph.add_edge("retrieve_for_answer", "answer")
    graph.add_edge("answer", END)
    graph.add_edge("retrieve_for_proposal", "candidates")
    graph.add_edge("candidates", "select_candidate")
    graph.add_edge("select_candidate", "persist_proposal")
    graph.add_edge("persist_proposal", END)
    return graph.compile()


def create_assistant_thread(session, *, selected_week: date, selected_session_id: UUID | None = None) -> AssistantThread:
    thread = AssistantThread(
        selected_week=selected_week, selected_session_id=selected_session_id,
        messages=[], status="active",
    )
    session.add(thread)
    session.flush()
    return thread


def get_assistant_thread(session, thread_id: UUID) -> AssistantThread:
    thread = session.get(AssistantThread, thread_id)
    if thread is None or thread.status != "active":
        raise ValueError("Assistant conversation no longer exists")
    return thread


def run_assistant_turn(
    session_factory,
    *,
    thread_id: UUID,
    question: str,
    as_of: date | None = None,
    model: AssistantModel | None = None,
    synthetic: bool = False,
    context_override: WeekView | None = None,
    accepted_plan_id: UUID | None = None,
    expected_fingerprint: str | None = None,
) -> AssistantTurnResult:
    question = question.strip()
    if not question:
        raise ValueError("Assistant question cannot be empty")
    if len(question) > 4000:
        raise ValueError("Assistant question must be at most 4000 characters")
    as_of = as_of or date.today()
    with session_factory.begin() as session:
        thread = get_assistant_thread(session, thread_id)
        history = tuple(thread.messages[-12:])
        run = AssistantRun(
            thread_id=thread.id, status="running", request=question,
            prompt_version=PROMPT_VERSION, model=None, state={}, trace=[], usage={},
        )
        session.add(run)
        session.flush()
        run_id, selected_week, selected_session_id = run.id, thread.selected_week, thread.selected_session_id
    resolved_model = model
    try:
        resolved_model = resolved_model or OpenAIAssistantModel()
        with assistant_trace(run_id, synthetic=synthetic):
            result = _build_graph(session_factory, resolved_model, as_of=as_of).invoke({
                "question": question, "thread_id": thread_id, "run_id": run_id,
                "selected_week": selected_week, "selected_session_id": selected_session_id,
                "history": history, "trace": (),
                "context_override": context_override, "accepted_plan_id": accepted_plan_id,
                "expected_fingerprint": expected_fingerprint,
            })
        answer = AssistantAnswer.model_validate(result["answer"])
        action = AssistantDecision.model_validate(result["decision"]).action
        proposal_id = result.get("proposal_id")
        trace = tuple(result.get("trace", ()))
        with session_factory.begin() as session:
            run = session.get(AssistantRun, run_id)
            thread = get_assistant_thread(session, thread_id)
            run.status = "awaiting_approval" if proposal_id else "completed"
            run.model = resolved_model.model_name
            run.state = {"action": action, "proposal_id": str(proposal_id) if proposal_id else None,
                         "source_fingerprint": result["context"].source_fingerprint,
                         "context_kind": result["context"].context_kind,
                         "context_id": result["context"].context_id,
                         "conversation_memory": result["memory"].model_dump(mode="json"),
                         "provider_attempts": list(getattr(resolved_model, "attempts", ()))}
            run.trace = list(trace)
            run.usage = dict(resolved_model.usage)
            # Persist only the history admitted for this context. Otherwise old
            # context reappears on the second turn after a fingerprint change.
            thread.messages = [*result["history"],
                               {"role": "user", "content": question},
                               {"role": "assistant", "content": answer.answer,
                                "run_id": str(run_id),
                                "response_type": answer.response_type,
                                "headline": answer.headline,
                                "sections": [item.model_dump(mode="json") for item in answer.sections],
                                "citations": [item.model_dump(mode="json") for item in answer.citations],
                                "limitations": list(answer.limitations), "follow_up": answer.follow_up,
                                "proposal_id": str(proposal_id) if proposal_id else None}][-24:]
        return AssistantTurnResult(
            thread_id=thread_id, run_id=run_id, answer=answer, proposal_id=proposal_id,
            action=action, trace=trace, usage=dict(resolved_model.usage),
        )
    except Exception as error:
        with session_factory.begin() as session:
            run = session.get(AssistantRun, run_id)
            if run is not None:
                run.status = "failed"
                run.model = getattr(resolved_model, "model_name", None)
                run.usage = dict(getattr(resolved_model, "usage", {}))
                run.error = str(error)[:4000]
                run.state = {"provider_attempts": list(getattr(resolved_model, "attempts", ()))}
        raise


def list_pending_proposals(session, thread_id: UUID) -> tuple[AssistantProposal, ...]:
    return tuple(session.scalars(select(AssistantProposal).where(
        AssistantProposal.thread_id == thread_id,
        AssistantProposal.status == "pending",
    ).order_by(AssistantProposal.created_at, AssistantProposal.id)).all())


__all__ = [
    "create_assistant_thread", "get_assistant_thread", "list_pending_proposals",
    "run_assistant_turn",
]
