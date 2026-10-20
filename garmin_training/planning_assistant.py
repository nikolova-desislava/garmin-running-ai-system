"""LangGraph orchestration for the evidence-grounded planning assistant."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from garmin_training.assistant_presentation import sentence_style
import re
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
    seed_memory: ConversationMemory | None
    candidate_message: str | None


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
_PORTABLE_FACT_KEYS = frozenset({
    "can_walk_normally", "swelling", "sudden_injury", "pain_at_rest",
    "pain_during_daily_activity", "symptom_location", "triggering_movement",
    "severity_description",
})
_ADAPTATION_WORDS = re.compile(r"\b(?:adapt|adjust|modify|handle|change)\b", re.I)
_OTHER_ADAPTATION_REASON = re.compile(
    r"\b(?:time|minute|minutes|equipment|barbell|dumbbell|kettlebell|machine|preference|"
    r"prefer|fatigue|fatigued|tired|exhausted)\b",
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
    """Carry user-reported symptom context without carrying plan-specific state."""
    return ConversationMemory(facts=tuple(
        item for item in memory.facts if item.key in _PORTABLE_FACT_KEYS
    ))


def _continues_symptom_guidance(
    question: str, memory: ConversationMemory, decision: AssistantDecision,
) -> bool:
    """Keep a generic adaptation follow-up attached to carried symptom context."""
    if decision.action not in {"propose_session_adjustment", "propose_substitution"}:
        return False
    facts = memory.fact_map()
    has_symptom_context = "symptom_location" in facts or "triggering_movement" in facts
    if not has_symptom_context or not _ADAPTATION_WORDS.search(question):
        return False
    explicitly_symptom_related = re.search(
        r"\b(?:pain|painful|hurt|hurts|discomfort|symptom|ankle|injury)\b", question, re.I,
    )
    return bool(explicitly_symptom_related or not _OTHER_ADAPTATION_REASON.search(question))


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


def _requested_destination(question: str, context: WeekView) -> date | None:
    lowered = question.lower()
    dates = _date_mentions(question, context)
    if dates and re.search(r"\b(?:to|onto)\b", lowered):
        return dates[-1]
    for name, index in _WEEKDAYS.items():
        if re.search(rf"\b(?:to|onto)\s+(?:the\s+)?{name}\b|\b{name}\s+instead\b", lowered):
            return context.week_start + timedelta(days=index)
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
    if selected is None or action not in {"explain_workout", "symptom_guidance"}:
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
    if action != "symptom_guidance":
        return answer
    sections = answer.sections
    if not any(item.kind == "recommendation" for item in sections):
        actionable = next((i for i, item in enumerate(sections)
                           if item.kind in {"steps", "execution_guidance"}), None)
        if actionable is not None:
            sections = tuple(item.model_copy(update={"kind": "recommendation"}) if i == actionable else item
                             for i, item in enumerate(sections))
        else:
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
        decision = model.decide(
            state["question"], state["context"], _selected_payload(state.get("selected")),
            state["history"], state["memory"])
        memory, decision = _merge_memory(state["memory"], decision)
        if state.get("selected") is not None:
            memory = _memory_with_target(memory, state["selected"])
        if _continues_symptom_guidance(state["question"], memory, decision):
            decision = AssistantDecision(
                action="symptom_guidance",
                evidence_query=decision.evidence_query or "symptom-aware workout modification",
                fact_updates=decision.fact_updates,
            )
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
                    clarification=("Can you walk normally? Have you noticed swelling, or did this start with a sudden injury?"),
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
                action="clarify", clarification=_target_clarification(state["context"]),
                clarification_for=decision.action, clarification_slots=("target_workout",),
            )
            memory = memory.model_copy(update={
                "asked_slots": tuple(dict.fromkeys((*memory.asked_slots, "target_workout"))),
                "clarification_rounds": memory.clarification_rounds + 1,
            })
        if decision.action == "propose_session_adjustment" and decision.adjustment_reason == "preference":
            # Unsupported whole-session preferences can still receive a useful
            # explanation. This path cannot build or persist an adjustment.
            decision = AssistantDecision(
                action="explain_workout", evidence_query=decision.evidence_query,
                fact_updates=decision.fact_updates,
            )
            memory = memory.model_copy(update={"intent": "explain_workout"})
        if decision.action in {"propose_substitution", "propose_session_adjustment"} and state.get("selected"):
            blocked = workout_adjustment_blocker(state["selected"], as_of=as_of)
            if blocked:
                decision = AssistantDecision(action="boundary", clarification=blocked)
        if (decision.action == "propose_session_adjustment"
                and decision.adjustment_reason not in {"limited_time", "ordinary_fatigue"}):
            decision = AssistantDecision(action="boundary", clarification=(
                "I can suggest an exercise swap, but I can’t add sets or redesign the whole workout here. "
                "Please name the exercise you’d like to replace."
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
                destination = _requested_destination(state["question"], state["context"])
                if destination is not None and selected is not None:
                    values = week_schedule_candidates(
                        session, state["context"], as_of=as_of,
                        target_session_id=selected.session_id,
                        destination_date=destination,
                    )
                    if not values:
                        occupants = [item.name for item in state["context"].workouts
                                     if item.date == destination and item.session_id != selected.session_id]
                        occupied = f" You already have {', '.join(occupants)} that day." if occupants else ""
                        candidate_message = (
                            f"I can’t move {selected.name} to {destination:%A %d %b} within the current schedule rules."
                            f"{occupied} Try another day."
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
                action="no_change", rationale="I can’t offer a suitable change with the current workout options."
            )
        else:
            selection = model.select(
                state["question"] + (
                    f"\nResolved target workout: {state['selected'].name} on "
                    f"{state['selected'].date.isoformat()}." if state.get("selected") else ""
                ), state["context"], values, state.get("evidence", ()))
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
            explained = bool(state.get("candidate_message"))
            answer = AssistantAnswer(
                answer=selection.rationale,
                response_type="workout_adjustment" if explained else "general",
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
            answer=selection.rationale,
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
        resolved_model = resolved_model or OpenAIAssistantModel()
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
    "portable_conversation_memory", "run_assistant_turn",
]
