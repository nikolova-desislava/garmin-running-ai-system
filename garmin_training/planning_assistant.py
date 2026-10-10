"""LangGraph orchestration for the evidence-grounded planning assistant."""

from __future__ import annotations

from datetime import date
from typing import Any, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from garmin_training.assistant_adjustments import (
    session_adjustment_candidates, substitution_candidates, week_schedule_candidates,
)
from garmin_training.assistant_context import load_week_context
from garmin_training.assistant_contracts import (
    AdjustmentCandidate, AssistantAnswer, AssistantDecision, AssistantTurnResult,
    CandidateSelection, Citation, WeekView, WorkoutView,
)
from garmin_training.assistant_model import AssistantModel, OpenAIAssistantModel, PROMPT_VERSION
from garmin_training.assistant_observability import assistant_trace
from garmin_training.db.models import AssistantProposal, AssistantRun, AssistantThread
from garmin_training.evidence_rag import EvidenceHit, retrieve_evidence, load_evidence_corpus, OUT_OF_SCOPE_RE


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


def _event(state: GraphState, name: str, **values) -> tuple[dict, ...]:
    return (*state.get("trace", ()), {"step": name, **values})


def _selected_payload(selected: WorkoutView | None):
    return selected.model_dump(mode="json") if selected else None


def _validate_citations(answer: AssistantAnswer, evidence: tuple[EvidenceHit, ...]) -> str | None:
    available = {item.passage.passage_id for item in evidence}
    invalid = sorted({citation.passage_id for citation in answer.citations} - available)
    return f"Citations reference unavailable passages: {', '.join(invalid)}" if invalid else None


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
            previous = session.scalar(select(AssistantRun).where(
                AssistantRun.thread_id == state["thread_id"], AssistantRun.id != state["run_id"],
                AssistantRun.status.in_(("completed", "awaiting_approval")),
            ).order_by(AssistantRun.created_at.desc()).limit(1))
            history = state["history"] if not previous or previous.state.get("source_fingerprint") == context.source_fingerprint else ()
        return {"context": context, "selected": selected,
                "history": history,
                "trace": _event(state, "load_context", workouts=len(context.workouts),
                                selected=bool(selected), fingerprint=context.source_fingerprint[:12])}

    def decide(state):
        decision = model.decide(
            state["question"], state["context"], _selected_payload(state.get("selected")), state["history"])
        if state["context"].context_kind == "preview" and decision.action.startswith("propose_"):
            decision = AssistantDecision(action="clarify", clarification="This is an unaccepted preview. Use Edit schedule or Rebuild preview to change it; I can explain its workouts here. Workout adjustments become available after acceptance.")
        if decision.action in {"explain_workout", "propose_substitution", "propose_session_adjustment"} and not state.get("selected"):
            decision = AssistantDecision(action="clarify", clarification="Which saved workout should I use?")
        return {"decision": decision,
                "trace": _event(state, "model_route", action=decision.action)}

    def route(state):
        if state["decision"].action == "clarify":
            return "clarify"
        if state["decision"].action.startswith("propose_"):
            return "retrieve_for_proposal"
        return "retrieve_for_answer"

    def clarify(state):
        answer = AssistantAnswer(answer=state["decision"].clarification or "Please clarify your request.")
        return {"answer": answer, "trace": _event(state, "clarification")}

    def retrieve(state):
        query = state["decision"].evidence_query or state["question"]
        result = retrieve_evidence(query, limit=6)
        # Reviewed contextual source links supplement lexical search; they do
        # not turn general training evidence into proof of an exact dose.
        linked = []
        selected = state.get("selected")
        topics = {"Running progression and exercise rotation are product policies"}
        if selected and selected.exercises:
            topics.update({"Strength and hypertrophy support", "Running economy support", "HYROX transfer support"})
        if not OUT_OF_SCOPE_RE.search(state["question"]):
            for passage in load_evidence_corpus():
                if passage.source_path.endswith("workout_rationale_review.md") and passage.section.split(" / ")[-1] in topics:
                    linked.append(EvidenceHit(passage=passage, score=0, lexical_score=0, character_score=0, matched_terms=()))
        hits = tuple({hit.passage.passage_id: hit for hit in (*linked, *result.hits)}.values())[:8]
        return {"evidence": hits,
                "trace": _event(state, "retrieve_evidence", hits=len(hits), linked_sources=len(linked),
                                unsupported=not hits, corpus_hash=result.corpus_hash[:12])}

    def answer(state):
        result = model.answer(
            state["question"], state["context"], _selected_payload(state.get("selected")),
            state.get("evidence", ()), state["history"],
        )
        issue = _validate_citations(result, state.get("evidence", ()))
        if issue:
            result = model.answer(
                state["question"], state["context"], _selected_payload(state.get("selected")),
                state.get("evidence", ()), state["history"], correction=issue,
            )
            issue = _validate_citations(result, state.get("evidence", ()))
            if issue:
                raise ValueError(issue)
        return {"answer": result,
                "trace": _event(state, "model_answer", citations=len(result.citations))}

    def candidates(state):
        decision, selected = state["decision"], state.get("selected")
        with session_factory() as session:
            if decision.action == "propose_substitution":
                values = substitution_candidates(
                    session, state["context"], selected,
                    target_exercise=decision.target_exercise or "",
                    requested_equipment=decision.requested_equipment,
                )
            elif decision.action == "propose_session_adjustment":
                values = session_adjustment_candidates(
                    session, state["context"], selected,
                    reason=decision.adjustment_reason or "",
                )
            else:
                values = week_schedule_candidates(session, state["context"], as_of=as_of)
        return {"candidates": values,
                "trace": _event(state, "build_candidates", count=len(values),
                                kind=decision.action)}

    def select_candidate(state):
        values = state.get("candidates", ())
        if not values:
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
            return {"answer": AssistantAnswer(answer=selection.rationale),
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
                         "provider_attempts": list(getattr(resolved_model, "attempts", ()))}
            run.trace = list(trace)
            run.usage = dict(resolved_model.usage)
            thread.messages = [*thread.messages,
                               {"role": "user", "content": question},
                               {"role": "assistant", "content": answer.answer,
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
