"""LangGraph orchestration for the evidence-grounded planning assistant."""

from __future__ import annotations

from datetime import date, datetime
from garmin_training.assistant_presentation import sentence_style
import re
from typing import Any, TypedDict
from uuid import UUID
from types import SimpleNamespace

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from garmin_training.assistant_context import load_week_context
from garmin_training.assistant_contracts import (
    AssistantAnswer, AssistantDecision, AssistantSection, AssistantTurnResult,
    ConversationMemory, ConversationFact, WeekView, WorkoutView,
)
from garmin_training.assistant_model import AssistantModel, OpenAIAssistantModel, PROMPT_VERSION
from garmin_training.assistant_observability import assistant_trace
from garmin_training.explanation_content import scope_boundary
from garmin_training.evidence_trail import build_evidence_trail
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
    answer: AssistantAnswer
    proposal_id: UUID | None
    trace: tuple[dict, ...]
    context_override: WeekView | None
    accepted_plan_id: UUID | None
    expected_fingerprint: str | None
    memory: ConversationMemory
    seed_memory: ConversationMemory | None


_WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}
_INLINE_CITATION = re.compile(r"\s*\[(?:ev-[a-z0-9]+)(?:\s*,\s*ev-[a-z0-9]+)*\]", re.I)
_INLINE_NUMERIC_CITATION = re.compile(r"\s*\[(?:\d+\s*(?:[-–,]\s*\d+)*)\]")
_LIMITATION_LED_HEADLINE = re.compile(
    r"\b(?:not (?:optimal|proven|validated|established)|no evidence|unsupported|limitations?)\b",
    re.I,
)


def _normal_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _memory_with_target(memory: ConversationMemory, workout: WorkoutView) -> ConversationMemory:
    facts = memory.fact_map()
    facts["target_workout"] = str(workout.session_id)
    return memory.model_copy(update={
        "facts": tuple(ConversationFact(key=key, value=value) for key, value in facts.items()),
    })


def _portable_memory(memory: ConversationMemory) -> ConversationMemory:
    """No symptom or workout state is carried into a new context."""
    return ConversationMemory()


def portable_conversation_memory(session, thread_id: UUID) -> ConversationMemory:
    """Load the narrow set of facts that may follow a user to another week."""
    thread = get_assistant_thread(session, thread_id)
    previous = session.scalar(select(AssistantRun).where(
        AssistantRun.thread_id == thread.id,
        AssistantRun.status.in_(("completed", "awaiting_approval")),
    ).order_by(AssistantRun.created_at.desc(), AssistantRun.id.desc()).limit(1))
    if previous is None:
        return ConversationMemory()
    return _portable_memory(ConversationMemory.model_validate(
        previous.state.get("conversation_memory", {})
    ))


def _date_mentions(text: str, context: WeekView) -> tuple[date, ...]:
    values = []
    for raw in re.findall(r"\b\d{4}-\d{2}-\d{2}\b", text):
        try:
            values.append(date.fromisoformat(raw))
        except ValueError:
            pass
    for raw in re.findall(r"\b\d{1,2}\.\d{1,2}(?:\.\d{2,4})?\b", text):
        parts = raw.split(".")
        year = int(parts[2]) if len(parts) == 3 and parts[2] else context.week_start.year
        year = year + 2000 if year < 100 else year
        try:
            values.append(date(year, int(parts[1]), int(parts[0])))
        except ValueError:
            pass
    month_pattern = (
        r"\b(\d{1,2})\s+(january|february|march|april|may|june|july|august|"
        r"september|october|november|december)(?:\s+(\d{4}))?\b"
    )
    for day, month, year in re.findall(month_pattern, text.lower()):
        try:
            values.append(datetime.strptime(
                f"{day} {month} {year or context.week_start.year}", "%d %B %Y",
            ).date())
        except ValueError:
            pass
    return tuple(dict.fromkeys(values))


def _source_weekday(text: str) -> int | None:
    lowered = text.lower()
    for name, index in _WEEKDAYS.items():
        if (re.search(rf"\b(?:from|scheduled\s+(?:for|on))\s+(?:the\s+)?{name}\b", lowered)
                or re.search(rf"\b{name}(?:'s)?\s+workout\b", lowered)):
            return index
    if not re.search(r"\b(?:to|onto)\s+(?:the\s+)?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", lowered):
        found = [index for name, index in _WEEKDAYS.items() if re.search(rf"\b{name}(?:'s)?\b", lowered)]
        if len(found) == 1:
            return found[0]
    return None


def _source_dates(text: str, context: WeekView) -> tuple[date, ...]:
    """Return dates that identify the source workout, excluding an explicit move destination."""
    dates = _date_mentions(text, context)
    if re.search(r"\b(?:to|onto)\b", text.lower()):
        return dates[:-1] if len(dates) > 1 else ()
    return dates


def _resolve_workout_reference(
    question: str,
    context: WeekView,
    memory: ConversationMemory,
    selected: WorkoutView | None,
) -> WorkoutView | None:
    """Resolve a saved workout deterministically; never fuzzy-link external activity history."""
    normalized = _normal_text(question)
    weekday = _source_weekday(question)
    source_dates = _source_dates(question, context)

    def matches_source(workout: WorkoutView) -> bool:
        return (
            (weekday is None or workout.date.weekday() == weekday)
            and (not source_dates or workout.date in source_dates)
        )

    name_matches = [
        workout for workout in context.workouts
        if _normal_text(workout.name) and _normal_text(workout.name) in normalized
    ]
    if len(name_matches) == 1:
        if not matches_source(name_matches[0]):
            return None
        return name_matches[0]
    descriptive = []
    for workout in context.workouts:
        tokens = set(_normal_text(workout.name).split())
        if {"lower", "body"}.issubset(tokens) and "lower body" in normalized:
            descriptive.append(workout)
        elif {"upper", "body"}.issubset(tokens) and "upper body" in normalized:
            descriptive.append(workout)
        elif "hyrox" in tokens and "hyrox" in normalized:
            descriptive.append(workout)
    if len(descriptive) == 1:
        if not matches_source(descriptive[0]):
            return None
        return descriptive[0]
    if source_dates:
        matches = [workout for workout in context.workouts if workout.date in source_dates]
        if len(matches) == 1 and (weekday is None or matches[0].date.weekday() == weekday):
            return matches[0]
        # An explicit source date must never fall through to a remembered or UI-selected workout.
        return None
    if weekday is not None:
        matches = [workout for workout in context.workouts if workout.date.weekday() == weekday]
        if len(matches) == 1:
            return matches[0]
    # The visible selector is the current UI state. Keep it authoritative for
    # generic follow-ups such as "this workout" while still allowing an
    # explicit name, date or weekday in the question to override it above.
    if selected is not None:
        return selected
    remembered = memory.fact_map().get("target_workout")
    if remembered:
        remembered = next((workout for workout in context.workouts
                           if str(workout.session_id) == str(remembered)), None)
        if remembered is not None:
            return remembered
    return None


def _target_clarification(context: WeekView) -> str:
    if not context.workouts:
        return "There is no saved workout in this week to use."
    choices = "; ".join(f"{item.date:%A %d %b}: {item.name}" for item in context.workouts)
    return f"Which saved workout should I use? Available workouts: {choices}."


def _clean_inline_citations(answer: AssistantAnswer) -> AssistantAnswer:
    """Structured citations render in the Sources panel; raw passage IDs do not belong in prose."""
    def clean(value: str | None) -> str | None:
        if value is None:
            return None
        return _INLINE_NUMERIC_CITATION.sub("", _INLINE_CITATION.sub("", value))

    sections = tuple(item.model_copy(update={"content": clean(item.content)}) for item in answer.sections)
    return answer.model_copy(update={
        "answer": clean(answer.answer),
        "headline": clean(answer.headline),
        "sections": sections,
        "limitations": tuple(clean(item) for item in answer.limitations),
        "follow_up": clean(answer.follow_up),
    })


def _clean_semicolons(answer: AssistantAnswer) -> AssistantAnswer:
    """Honor the product's sentence style without changing substantive content."""
    def clean(value: str | None) -> str | None:
        return sentence_style(value)

    return answer.model_copy(update={
        "answer": clean(answer.answer),
        "headline": clean(answer.headline),
        "sections": tuple(item.model_copy(update={"heading": clean(item.heading), "content": clean(item.content)})
                          for item in answer.sections),
        "limitations": tuple(clean(item) for item in answer.limitations),
        "follow_up": clean(answer.follow_up),
    })


def _event(state: GraphState, name: str, **values) -> tuple[dict, ...]:
    return (*state.get("trace", ()), {"step": name, **values})


def _selected_payload(selected: WorkoutView | None):
    return selected.model_dump(mode="json") if selected else None


def _validate_citations(answer: AssistantAnswer, evidence: tuple[EvidenceHit, ...]) -> str | None:
    available = {item.passage.passage_id for item in evidence}
    invalid = sorted({citation.passage_id for citation in answer.citations} - available)
    if invalid:
        return f"Citations reference unavailable passages: {', '.join(invalid)}"
    passages = {item.passage.passage_id: item.passage for item in evidence}
    for citation in answer.citations:
        if not citation.supporting_excerpt or (
            " ".join(citation.supporting_excerpt.split()) not in " ".join(passages[citation.passage_id].text.split())
            or len(citation.supporting_excerpt.split()) > 120
        ):
            return "Every citation requires a supporting excerpt: exact text from its supplied passage, at most 120 words."
    return None


def _validate_answer_shape(answer: AssistantAnswer, action: str) -> str | None:
    expected = {
        "explain_workout": {"workout_explanation", "execution_guidance"},
        "inspect_week": {"progression_explanation", "plan_audit"},
        "answer_evidence": {"evidence_answer"},
    }.get(action)
    if expected and answer.response_type not in expected:
        return f"Response type must be one of {sorted(expected)} for action {action}."
    return None


def _validate_answer_style(answer: AssistantAnswer, action: str) -> str | None:
    # Unknown performance or absent evidence can be the correct requested conclusion.
    # The benefit-led style rule applies only to explanations of a workout's purpose.
    if action == "explain_workout":
        headline = answer.headline or answer.answer.splitlines()[0]
        if _LIMITATION_LED_HEADLINE.search(headline):
            return (
                "Lead with the workout purpose, athlete benefit or requested conclusion. "
                "Move the evidence limitation to one concise statement near the end."
            )
    return None


def _validate_selected_subject(
    answer: AssistantAnswer, context: WeekView, selected: WorkoutView | None, action: str,
) -> str | None:
    """Reject answers that clearly substitute another saved workout for the selected one."""
    if selected is None or action != "explain_workout":
        return None
    text = " ".join(filter(None, (
        answer.headline, answer.answer, *(item.content for item in answer.sections),
    )))
    normalized = _normal_text(text)
    selected_name = _normal_text(selected.name)
    selected_named = bool(selected_name and selected_name in normalized)
    selected_exercises = {
        _normal_text(item.name) for item in selected.exercises if _normal_text(item.name)
    }
    selected_exercise_mentions = sum(name in normalized for name in selected_exercises)
    for workout in context.workouts:
        if workout.session_id == selected.session_id:
            continue
        other_name = _normal_text(workout.name)
        other_named = bool(other_name and other_name in normalized)
        exclusive_exercises = {
            _normal_text(item.name) for item in workout.exercises
            if _normal_text(item.name) and _normal_text(item.name) not in selected_exercises
        }
        other_exercise_mentions = sum(name in normalized for name in exclusive_exercises)
        if other_named and not selected_named and selected_exercise_mentions == 0:
            return (
                f"The answer discusses {workout.name} instead of the selected workout "
                f"{selected.name} on {selected.date.isoformat()}."
            )
        if other_exercise_mentions >= 2 and selected_exercise_mentions == 0:
            return (
                f"The answer uses exercises from {workout.name} instead of the selected workout "
                f"{selected.name} on {selected.date.isoformat()}."
            )
    leading_dates = _date_mentions(answer.answer, context)
    saved_other_dates = {item.date for item in context.workouts if item.session_id != selected.session_id}
    if leading_dates and selected.date not in leading_dates and any(
        item in saved_other_dates for item in leading_dates
    ):
        return (
            f"The answer identifies another saved workout date instead of the selected workout "
            f"{selected.name} on {selected.date.isoformat()}."
        )
    return None


def _normalize_answer_shape(answer: AssistantAnswer, action: str) -> AssistantAnswer:
    """Normalize compatible answer labels without rewriting facts or bypassing citations."""
    if (action == "inspect_week" and answer.response_type == "evidence_answer"
            and any(item.kind in {"plan_facts", "reasoning"} for item in answer.sections)):
        return answer.model_copy(update={"response_type": "plan_audit"})
    return answer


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
            same_context = not previous or (previous.state.get("source_fingerprint") == context.source_fingerprint
                                            and previous.prompt_version == PROMPT_VERSION)
            history = state["history"] if same_context else ()
            if previous and same_context:
                memory = ConversationMemory.model_validate(
                    previous.state.get("conversation_memory", {})
                )
            elif previous:
                memory = _portable_memory(ConversationMemory.model_validate(
                    previous.state.get("conversation_memory", {})
                ))
            else:
                memory = state.get("seed_memory") or ConversationMemory()
            selected = _resolve_workout_reference(
                state["question"], context, memory, selected,
            )
            if selected is not None:
                memory = _memory_with_target(memory, selected)
        return {"context": context, "selected": selected,
                "history": history, "memory": memory,
                "trace": _event(state, "load_context", workouts=len(context.workouts),
                                selected=bool(selected), fingerprint=context.source_fingerprint[:12])}

    def decide(state):
        # Deterministic boundaries precede routing. Model routing can never grant
        # mutation authority, including legacy or injected action names.
        boundary = scope_boundary(state["question"])
        decision = AssistantDecision(action="boundary", clarification=boundary) if boundary else model.decide(
            state["question"], state["context"], _selected_payload(state.get("selected")),
            state["history"], state["memory"])
        intent = decision.clarification_for if decision.action == "clarify" else decision.action
        if intent == "symptom_guidance":
            decision = AssistantDecision(action="boundary", clarification=scope_boundary("my pain"))
        elif intent and intent.startswith("propose_"):
            decision = AssistantDecision(action="boundary", clarification=(
                "I can explain your workouts, but I cannot replace exercises, change doses or rearrange your plan. "
                "Use the existing plan controls for supported manual edits."
            ))
        memory = state["memory"].model_copy(update={
            "facts": tuple(f for f in state["memory"].facts if f.key in {"target_workout", "request_goal"}),
        })
        # Do not let old symptom slots or model-extracted medical facts resume
        # an assessment workflow.
        decision = decision.model_copy(update={
            "fact_updates": tuple(f for f in decision.fact_updates if f.key in {"target_workout", "request_goal"}),
        })
        if decision.action == "clarify" and any(
            slot not in {"target_workout", "request_goal"} for slot in decision.clarification_slots
        ):
            decision = AssistantDecision(action="boundary", clarification="I can explain the saved workout, its goals and evidence. Please ask about one of those.")
        memory, decision = _merge_memory(memory, decision)
        if state.get("selected") is not None:
            memory = _memory_with_target(memory, state["selected"])
        if decision.action == "explain_workout" and not state.get("selected"):
            decision = AssistantDecision(
                action="clarify", clarification=_target_clarification(state["context"]),
                clarification_for="explain_workout", clarification_slots=("target_workout",),
            )
        return {"decision": decision, "memory": memory,
                "trace": _event(state, "model_route", action=decision.action)}

    def route(state):
        return "clarify" if state["decision"].action in {"clarify", "boundary"} else "retrieve_for_answer"

    def clarify(state):
        boundary = state["decision"].action == "boundary"
        answer = AssistantAnswer(
            answer=state["decision"].clarification or "Please clarify your request.",
            response_type="general" if boundary else "clarification",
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
        selected = state.get("selected")
        if (state["decision"].action == "explain_workout"
                and selected is not None and selected.rationale.status != "recorded"
                and re.search(r"\b(why|reason|selected|chosen)\b", state["question"], re.I)):
            # A model cannot recover an unrecorded historical decision. Provide
            # documented facts instead of asking it to rationalize the choice.
            notice = (
                "The original selection reason was not recorded."
                if selected.rationale.status == "unavailable" else
                "The saved reasons describe the original intention, not why the edited prescription was chosen."
            )
            facts = " ".join(
                f"{exercise.name}: {exercise.explanation['description']}"
                for exercise in selected.exercises if exercise.explanation
            )
            return {"answer": AssistantAnswer(
                answer=f"{selected.name} ({selected.date.isoformat()}): {notice}",
                response_type="workout_explanation",
                sections=(AssistantSection(kind="plan_facts", heading="Documented facts", content=facts or selected.purpose or "No further descriptive facts were recorded."),),
            ), "trace": _event(state, "recorded_reason_unavailable", status=selected.rationale.status)}
        result = model.answer(
            state["question"], state["context"], _selected_payload(state.get("selected")),
            state.get("evidence", ()), state["history"], action=state["decision"].action,
            memory=state["memory"],
        )
        result = _normalize_answer_shape(result, state["decision"].action)
        result = _clean_inline_citations(result)
        result = _clean_semicolons(result)
        issue = (
            _validate_citations(result, state.get("evidence", ()))
            or _validate_answer_shape(result, state["decision"].action)
            or _validate_answer_style(result, state["decision"].action)
            or _validate_selected_subject(
                result, state["context"], state.get("selected"), state["decision"].action,
            )
        )
        if issue:
            result = model.answer(
                state["question"], state["context"], _selected_payload(state.get("selected")),
                state.get("evidence", ()), state["history"], action=state["decision"].action,
                memory=state["memory"], correction=issue,
            )
            result = _normalize_answer_shape(result, state["decision"].action)
            result = _clean_inline_citations(result)
            result = _clean_semicolons(result)
            issue = (
                _validate_citations(result, state.get("evidence", ()))
                or _validate_answer_shape(result, state["decision"].action)
                or _validate_answer_style(result, state["decision"].action)
                or _validate_selected_subject(
                    result, state["context"], state.get("selected"), state["decision"].action,
                )
            )
            if issue:
                raise ValueError(issue)
        return {"answer": result,
                "trace": _event(state, "model_answer", citations=len(result.citations))}

    graph.add_node("load_context", load_context)
    graph.add_node("decide", decide)
    graph.add_node("clarify", clarify)
    graph.add_node("retrieve_for_answer", retrieve)
    graph.add_node("answer", answer)
    graph.add_edge(START, "load_context")
    graph.add_edge("load_context", "decide")
    graph.add_conditional_edges("decide", route, {
        "clarify": "clarify", "retrieve_for_answer": "retrieve_for_answer",
    })
    graph.add_edge("clarify", END)
    graph.add_edge("retrieve_for_answer", "answer")
    graph.add_edge("answer", END)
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
    seed_memory: ConversationMemory | None = None,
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
        resolved_model = resolved_model or (
            SimpleNamespace(model_name="deterministic-scope-boundary", usage={})
            if scope_boundary(question) else OpenAIAssistantModel()
        )
        with assistant_trace(run_id, synthetic=synthetic):
            result = _build_graph(session_factory, resolved_model, as_of=as_of).invoke({
                "question": question, "thread_id": thread_id, "run_id": run_id,
                "selected_week": selected_week, "selected_session_id": selected_session_id,
                "history": history, "trace": (),
                "context_override": context_override, "accepted_plan_id": accepted_plan_id,
                "expected_fingerprint": expected_fingerprint,
                "seed_memory": seed_memory,
            })
        answer = _clean_semicolons(AssistantAnswer.model_validate(result["answer"]))
        action = AssistantDecision.model_validate(result["decision"]).action
        proposal_id = None
        trail = build_evidence_trail(result["context"], result.get("selected"), answer, result.get("evidence", ())) if action not in {"boundary", "clarify"} else {}
        trace = tuple(result.get("trace", ()))
        with session_factory.begin() as session:
            run = session.get(AssistantRun, run_id)
            thread = get_assistant_thread(session, thread_id)
            run.status = "awaiting_approval" if proposal_id else "completed"
            run.model = resolved_model.model_name
            run.state = {"action": action, "proposal_id": str(proposal_id) if proposal_id else None,
                         "source_fingerprint": result["context"].source_fingerprint,
                         "evidence_trail": trail,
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
                                "evidence_trail": trail,
                                "headline": answer.headline,
                                "sections": [item.model_dump(mode="json") for item in answer.sections],
                                "citations": [item.model_dump(mode="json") for item in answer.citations],
                                "limitations": list(answer.limitations), "follow_up": answer.follow_up,
                                "proposal_id": str(proposal_id) if proposal_id else None}][-24:]
        return AssistantTurnResult(
            thread_id=thread_id, run_id=run_id, answer=answer, proposal_id=proposal_id,
            action=action, trace=trace, usage=dict(resolved_model.usage), evidence_trail=trail,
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
    "portable_conversation_memory", "run_assistant_turn",
]
