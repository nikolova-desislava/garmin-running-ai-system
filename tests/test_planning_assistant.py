from __future__ import annotations

from datetime import date
import os

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from garmin_training.assistant_adjustments import (
    accept_assistant_proposal, session_adjustment_candidates, week_schedule_candidates,
    substitution_candidates,
)
from garmin_training.assistant_context import load_week_context
from garmin_training.assistant_contracts import (
    AssistantAnswer, AssistantDecision, AssistantSection, CandidateSelection, Citation, ConversationFact,
    ConversationMemory,
)
from garmin_training.db.base import Base
from garmin_training.db.models import AssistantProposal, AssistantRun, AssistantThread, PlanVersion
from garmin_training.planning_assistant import (
    _resolve_workout_reference, create_assistant_thread, portable_conversation_memory, run_assistant_turn,
)
from garmin_training.planning_lifecycle import accept_plan_version, create_plan_draft
from test_planning_lifecycle import sample_plan


class FakeAssistantModel:
    model_name = "synthetic-assistant"

    def __init__(self, decision: AssistantDecision, *, invalid_first_citation: bool = False):
        self.decision = decision
        self.invalid_first_citation = invalid_first_citation
        self.answer_calls = 0
        self.usage = {"input_tokens": 40, "output_tokens": 20, "total_tokens": 60}

    def decide(self, question, context, selected, history, memory):
        return self.decision

    def answer(self, question, context, selected, evidence, history, *, action, memory, correction=None):
        self.answer_calls += 1
        passage_id = "ev-invented" if self.invalid_first_citation and correction is None else (
            evidence[0].passage.passage_id if evidence else None
        )
        citations = (Citation(passage_id=passage_id, claim="Synthetic grounded claim"),) if passage_id else ()
        response_type, section_kind = {
            "explain_workout": ("workout_explanation", "reasoning"),
            "inspect_week": ("plan_audit", "plan_facts"),
            "answer_evidence": ("evidence_answer", "evidence"),
            "symptom_guidance": ("workout_adjustment", "recommendation"),
        }.get(action, ("general", "reasoning"))
        return AssistantAnswer(
            answer="A bounded synthetic answer.", response_type=response_type,
            sections=(AssistantSection(kind=section_kind, heading="Synthetic section", content="Synthetic content."),),
            citations=citations,
        )

    def select(self, question, context, candidates, evidence):
        if not candidates:
            return CandidateSelection(action="no_change", rationale="No valid candidate exists.")
        return CandidateSelection(
            action="select", candidate_id=candidates[0].candidate_id,
            rationale="This candidate matches the stated constraint.",
        )


@pytest.fixture
def assistant_factory():
    url = os.getenv("GARMIN_CALENDAR_TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:")
    parsed = make_url(url)
    if parsed.get_backend_name() == "postgresql":
        assert (parsed.database or "").startswith("calendar_requests_test_")
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    yield sessionmaker(engine, expire_on_commit=False)
    Base.metadata.drop_all(engine)
    engine.dispose()


def _strength_plan():
    payload = sample_plan("Lower-body strength")
    payload["sessions"][0].update({
        "template_id": "lower_strength_glute",
        "type": "strength",
        "intensity": "moderate",
        "lower_body_load": "high",
        "run_format": None,
        "exercises": [
            {"name": "Romanian deadlift", "sets": 3, "reps": 8},
            {"name": "Goblet squat", "sets": 3, "reps": 10},
            {"name": "Hip thrust", "sets": 3, "reps": 10},
            {"name": "Controlled step-down", "sets": 3, "reps": 10},
            {"name": "Calf raise", "sets": 3, "reps": 12},
        ],
    })
    return payload


def test_answer_run_persists_trace_usage_and_repairs_invalid_citation(assistant_factory):
    with assistant_factory.begin() as session:
        thread_id = create_assistant_thread(
            session, selected_week=date(2026, 9, 21),
        ).id
    model = FakeAssistantModel(
        AssistantDecision(action="answer_evidence", evidence_query="strength training running economy"),
        invalid_first_citation=True,
    )

    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id, question="Why strength train?",
        as_of=date(2026, 9, 20), model=model, synthetic=True,
    )

    assert result.action == "answer_evidence"
    assert result.answer.citations[0].passage_id.startswith("ev-")
    assert model.answer_calls == 2
    with assistant_factory() as session:
        run = session.get(AssistantRun, result.run_id)
        thread = session.get(AssistantThread, thread_id)
        assert run.status == "completed"
        assert run.model == "synthetic-assistant"
        assert run.usage["total_tokens"] == 60
        assert [item["step"] for item in run.trace] == [
            "load_context", "model_route", "retrieve_evidence", "model_answer",
        ]
        assert [item["role"] for item in thread.messages] == ["user", "assistant"]


def test_structured_citations_do_not_leak_raw_passage_ids_into_answer_text(assistant_factory):
    class InlineCitationModel(FakeAssistantModel):
        def answer(self, question, context, selected, evidence, history, *, action, memory, correction=None):
            result = super().answer(
                question, context, selected, evidence, history,
                action=action, memory=memory, correction=correction,
            )
            passage_id = evidence[0].passage.passage_id
            return result.model_copy(update={
                "answer": f"A supported principle [{passage_id}] [1–3]",
                "sections": (result.sections[0].model_copy(update={
                    "content": f"Structured source only [{passage_id}] [2]",
                }),),
            })

    with assistant_factory.begin() as session:
        thread_id = create_assistant_thread(session, selected_week=date(2026, 9, 21)).id
    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id, question="What evidence supports strength training?",
        as_of=date(2026, 9, 20), synthetic=True,
        model=InlineCitationModel(AssistantDecision(
            action="answer_evidence", evidence_query="strength training running economy",
        )),
    )

    assert result.answer.citations
    assert "[ev-" not in result.answer.answer
    assert "[ev-" not in result.answer.sections[0].content
    assert "[1–3]" not in result.answer.answer
    assert "[2]" not in result.answer.sections[0].content


def test_workout_answer_repairs_when_model_substitutes_another_saved_workout(assistant_factory):
    class WrongWorkoutModel(FakeAssistantModel):
        def answer(self, question, context, selected, evidence, history, *, action, memory, correction=None):
            self.answer_calls += 1
            if correction is None:
                return AssistantAnswer(
                    answer="Hyrox Strength Endurance on 24 September combines station work [1–3].",
                    response_type="workout_explanation",
                    sections=(AssistantSection(
                        kind="reasoning", heading="Wrong workout",
                        content="Sled push, wall balls, reverse lunges, push-ups and dead bugs work together.",
                    ),),
                )
            assert "selected workout Lower-body strength" in correction
            return AssistantAnswer(
                answer="Lower-body strength on 21 September is the selected workout.",
                response_type="workout_explanation",
                sections=(AssistantSection(
                    kind="reasoning", heading="Selected workout",
                    content="Romanian deadlift, goblet squat and hip thrust are part of this prescription.",
                ),),
            )

    payload = _strength_plan()
    payload["sessions"].append({
        **sample_plan("Hyrox Strength Endurance")["sessions"][0],
        "day": "Thursday", "date": "2026-09-24", "session": "Hyrox Strength Endurance",
        "template_id": "hyrox_strength_endurance", "type": "hyrox", "intensity": "hard",
        "exercises": [
            {"name": "Sled push", "sets": 3, "distance": "20 m"},
            {"name": "Wall balls", "sets": 3, "reps": 8},
            {"name": "Reverse lunges", "sets": 3, "reps": 6},
            {"name": "Push-ups", "sets": 3, "reps": 8},
            {"name": "Dead bugs", "sets": 3, "reps": 8},
        ],
    })
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, payload, rendered_markdown="# Week")
        accept_plan_version(session, version.id)
        selected_id = version.sessions[0].id
        thread_id = create_assistant_thread(
            session, selected_week=date(2026, 9, 21), selected_session_id=selected_id,
        ).id
    model = WrongWorkoutModel(AssistantDecision(action="explain_workout"))

    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id,
        question="Explain why these exercises are combined.",
        as_of=date(2026, 9, 20), synthetic=True, model=model,
    )

    assert model.answer_calls == 2
    assert "Lower-body strength" in result.answer.answer
    assert "Sled push" not in result.answer.sections[0].content
    assert "[1–3]" not in result.answer.answer


@pytest.mark.parametrize('response_type', ['evidence_answer', 'progression_explanation'])
def test_unknown_actuals_conclusion_is_not_rejected_for_label_or_negative_headline(assistant_factory, response_type):
    class UnknownActualsModel(FakeAssistantModel):
        def answer(self, *args, **kwargs):
            self.answer_calls += 1
            assert kwargs.get('correction') is None
            return AssistantAnswer(
                answer="Actual distance is unknown. The 6 km was prescribed, not recorded as completed distance.",
                response_type=response_type,
                headline="Actual distance unknown. Fitness change not established",
                sections=(AssistantSection(kind="plan_facts", heading="Saved facts",
                    content="Completion and harder effort are recorded. Actual distance and pace are missing."),),
            )
    with assistant_factory.begin() as session:
        thread_id = create_assistant_thread(session, selected_week=date(2026, 9, 21)).id
    model = UnknownActualsModel(AssistantDecision(action="inspect_week"))
    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id, question="How far did I actually run and has my fitness improved?",
        as_of=date(2026, 9, 20), synthetic=True, model=model,
    )
    assert model.answer_calls == 1
    assert result.answer.response_type in {"plan_audit", "progression_explanation"}
    assert "unknown" in result.answer.answer
    assert "not established" in result.answer.headline


def test_absent_research_support_can_be_an_evidence_conclusion():
    from garmin_training.planning_assistant import _validate_answer_style
    answer = AssistantAnswer(answer="No evidence establishes this exact dose as optimal.",
                             response_type="evidence_answer")
    assert _validate_answer_style(answer, "answer_evidence") is None


def test_workout_answer_repairs_limitation_led_headline_and_removes_semicolons(assistant_factory):
    class ToneModel(FakeAssistantModel):
        def answer(self, question, context, selected, evidence, history, *, action, memory, correction=None):
            self.answer_calls += 1
            if correction is None:
                return AssistantAnswer(
                    headline="Coherent intent. Exact dose is not established as optimal",
                    answer="The workout has a clear purpose.",
                    response_type="workout_explanation",
                    sections=(AssistantSection(
                        kind="reasoning", heading="Purpose",
                        content="Romanian deadlifts build the hinge; goblet squats add knee-dominant strength.",
                    ),),
                )
            assert "Lead with the workout purpose" in correction
            return AssistantAnswer(
                headline="This workout develops balanced lower-body strength",
                answer="Lower-body strength on 21 September combines complementary patterns.",
                response_type="workout_explanation",
                sections=(AssistantSection(
                    kind="reasoning", heading="How it works",
                    content="Romanian deadlifts develop the hinge; goblet squats add knee-dominant strength.",
                ),),
            )

    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown="# Strength")
        accept_plan_version(session, version.id)
        thread_id = create_assistant_thread(
            session, selected_week=date(2026, 9, 21),
            selected_session_id=version.sessions[0].id,
        ).id
    model = ToneModel(AssistantDecision(action="explain_workout"))

    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id,
        question="Explain why these exercises are combined.",
        as_of=date(2026, 9, 20), synthetic=True, model=model,
    )

    assert model.answer_calls == 2
    assert result.answer.headline == "This workout develops balanced lower-body strength"
    assert ";" not in result.answer.sections[0].content
    assert ". Goblet" in result.answer.sections[0].content


def test_substitution_is_a_pending_validated_proposal_until_acceptance(assistant_factory):
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown="# Strength")
        accept_plan_version(session, version.id)
        selected_id = version.sessions[0].id
        thread_id = create_assistant_thread(
            session, selected_week=date(2026, 9, 21), selected_session_id=selected_id,
        ).id
        source_version_id = version.id
    model = FakeAssistantModel(AssistantDecision(
        action="propose_substitution", target_exercise="Romanian deadlift",
        adjustment_reason="equipment", evidence_query="strength exercise substitution",
    ))

    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id,
        question="Replace Romanian deadlift with another hinge.",
        as_of=date(2026, 9, 20), model=model, synthetic=True,
    )

    assert result.proposal_id is not None
    with assistant_factory() as session:
        proposal = session.get(AssistantProposal, result.proposal_id)
        source = session.get(AssistantRun, result.run_id)
        assert proposal.status == "pending"
        assert proposal.source_version_id == source_version_id
        assert source.status == "awaiting_approval"
        original = session.get(PlanVersion, source_version_id)
        assert original.status == "accepted"

    with assistant_factory.begin() as session:
        accepted = accept_assistant_proposal(session, result.proposal_id, as_of=date(2026, 9, 20))
        replacement = accepted.sessions[0].exercises[0]["name"]
        accepted_id = accepted.id
    assert replacement != "Romanian deadlift"

    with assistant_factory.begin() as session:
        repeated = accept_assistant_proposal(session, result.proposal_id, as_of=date(2026, 9, 20))
        assert repeated.id == accepted_id
        assert session.scalar(select(AssistantProposal).where(
            AssistantProposal.id == result.proposal_id)).status == "accepted"


def test_compatible_equipment_keeps_exercise_without_creating_proposal(assistant_factory):
    class NoSelectionModel(FakeAssistantModel):
        def select(self, *args, **kwargs):
            raise AssertionError("Compatible equipment must not spend a candidate-selection call")

    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown="# Strength")
        accept_plan_version(session, version.id)
        thread_id = create_assistant_thread(
            session, selected_week=date(2026, 9, 21), selected_session_id=version.sessions[0].id,
        ).id
    model = NoSelectionModel(AssistantDecision(
        action="propose_substitution", target_exercise="Romanian deadlift",
        requested_equipment=("dumbbell",), adjustment_reason="equipment",
        evidence_query="strength exercise equipment",
    ))

    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id,
        question="I cannot use a barbell, but I have dumbbells.",
        as_of=date(2026, 9, 20), model=model, synthetic=True,
    )

    assert result.proposal_id is None
    assert result.action == "propose_substitution"
    assert result.answer.response_type == "workout_adjustment"
    assert result.answer.headline is None
    assert "You can use dumbbells" in result.answer.answer
    assert not result.answer.sections
    assert "no need to replace" in result.answer.answer
    with assistant_factory() as session:
        assert session.scalar(select(AssistantProposal)) is None
        accepted = session.scalar(select(PlanVersion).where(PlanVersion.status == "accepted"))
        assert accepted.sessions[0].exercises[0]["name"] == "Romanian deadlift"


def test_workout_question_without_selected_workout_requests_clarification(assistant_factory):
    with assistant_factory.begin() as session:
        thread_id = create_assistant_thread(session, selected_week=date(2026, 9, 21)).id
    model = FakeAssistantModel(AssistantDecision(action="explain_workout"))
    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id, question="Explain this workout",
        as_of=date(2026, 9, 20), model=model, synthetic=True,
    )
    assert result.action == "clarify"
    assert "no saved workout" in result.answer.answer


def test_candidate_builders_keep_changes_inside_reviewed_python_policies(assistant_factory):
    payload = _strength_plan()
    payload["sessions"].append({
        **sample_plan("Easy run")["sessions"][0],
        "day": "Wednesday", "date": "2026-09-23", "session": "Easy run",
    })
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, payload, rendered_markdown="# Week")
        accept_plan_version(session, version.id)
        context, selected = load_week_context(
            session, date(2026, 9, 21), as_of=date(2026, 9, 20),
            selected_session_id=version.sessions[0].id,
        )
        shorter = session_adjustment_candidates(
            session, context, selected, reason="limited_time",
        )
        schedules = week_schedule_candidates(
            session, context, as_of=date(2026, 9, 20),
        )
    assert shorter
    assert shorter[0].features["remaining_known_sets"] >= 12
    assert len(shorter[0].changes["exercises"]) == 4
    assert schedules
    assert set(schedules[0].changes["date_swaps"].values()) == {"2026-09-21", "2026-09-23"}


def test_week_level_question_resolves_workout_by_day_without_repeating_clarification(assistant_factory):
    payload = _strength_plan()
    payload["sessions"][0].update(day="Wednesday", date="2026-09-23")
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, payload, rendered_markdown="# Strength")
        accept_plan_version(session, version.id)
        thread_id = create_assistant_thread(session, selected_week=date(2026, 9, 21)).id

    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id,
        question="Give me a concrete way to handle Wednesday's workout.",
        as_of=date(2026, 9, 20), synthetic=True,
        model=FakeAssistantModel(AssistantDecision(action="explain_workout")),
    )

    assert result.action == "explain_workout"
    assert result.answer.response_type == "workout_explanation"
    assert "Which saved workout" not in result.answer.answer
    with assistant_factory() as session:
        run = session.get(AssistantRun, result.run_id)
        assert run.state["conversation_memory"]["facts"] == [
            {"key": "target_workout", "value": str(version.sessions[0].id)},
        ]


def test_visible_workout_selection_overrides_remembered_target_but_not_explicit_day(assistant_factory):
    payload = _strength_plan()
    payload["sessions"].append({
        **sample_plan("Easy run")["sessions"][0],
        "day": "Thursday", "date": "2026-09-24", "session": "Easy run",
    })
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, payload, rendered_markdown="# Week")
        accept_plan_version(session, version.id)
        context, _ = load_week_context(session, date(2026, 9, 21), as_of=date(2026, 9, 20))
    first, selected = context.workouts
    memory = ConversationMemory(facts=(ConversationFact(key="target_workout", value=str(first.session_id)),))

    assert _resolve_workout_reference("Why does this help my goals?", context, memory, selected) == selected
    assert _resolve_workout_reference("Explain Monday's workout", context, memory, selected) == first


def test_corrected_workout_day_resolves_after_one_clarification(assistant_factory):
    payload = _strength_plan()
    payload["sessions"][0].update(day="Wednesday", date="2026-09-23")
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, payload, rendered_markdown="# Strength")
        accept_plan_version(session, version.id)
        thread_id = create_assistant_thread(session, selected_week=date(2026, 9, 21)).id
    model = FakeAssistantModel(AssistantDecision(
        action="symptom_guidance",
        fact_updates=(
            ConversationFact(key="can_walk_normally", value=True),
            ConversationFact(key="swelling", value=False),
            ConversationFact(key="sudden_injury", value=False),
            ConversationFact(key="pain_at_rest", value=False),
            ConversationFact(key="pain_during_daily_activity", value=False),
            ConversationFact(key="symptom_location", value="behind one ankle"),
            ConversationFact(key="triggering_movement", value="sharp single-leg balance"),
        ),
    ))

    first = run_assistant_turn(
        assistant_factory, thread_id=thread_id,
        question="I can walk normally and have no swelling; how should I handle Monday's lower-body workout?",
        as_of=date(2026, 9, 20), synthetic=True, model=model,
    )
    assert first.action == "clarify"
    assert "Wednesday 23 Sep: Lower-body strength" in first.answer.answer

    second = run_assistant_turn(
        assistant_factory, thread_id=thread_id, question="I mean Wednesday's workout.",
        as_of=date(2026, 9, 20), synthetic=True, model=model,
    )
    assert second.action == "symptom_guidance"
    assert second.answer.response_type == "workout_adjustment"
    assert "Which saved workout" not in second.answer.answer


def test_explicit_date_conflict_does_not_fall_through_to_same_weekday_workout(assistant_factory):
    payload = _strength_plan()
    payload["sessions"][0].update(day="Wednesday", date="2026-09-23")
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, payload, rendered_markdown="# Strength")
        accept_plan_version(session, version.id)
        thread_id = create_assistant_thread(
            session, selected_week=date(2026, 9, 21),
            selected_session_id=version.sessions[0].id,
        ).id

    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id,
        question="How should I adapt the lower-body workout on Wednesday, 30 September 2026?",
        as_of=date(2026, 9, 20), synthetic=True,
        model=FakeAssistantModel(AssistantDecision(
            action="symptom_guidance",
            fact_updates=(
                ConversationFact(key="can_walk_normally", value=True),
                ConversationFact(key="swelling", value=False),
                ConversationFact(key="sudden_injury", value=False),
            ),
        )),
    )

    assert result.action == "clarify"
    assert "Wednesday 23 Sep: Lower-body strength" in result.answer.answer
    assert result.proposal_id is None


def test_direct_schedule_move_uses_resolved_target_requires_approval_and_preserves_others(assistant_factory):
    payload = _strength_plan()
    payload["sessions"].append({
        **sample_plan("Easy run")["sessions"][0],
        "day": "Wednesday", "date": "2026-09-23", "session": "Easy run",
    })
    with assistant_factory.begin() as session:
        original = create_plan_draft(session, payload, rendered_markdown="# Week")
        accept_plan_version(session, original.id)
        lower_id = original.sessions[0].id
        thread_id = create_assistant_thread(session, selected_week=date(2026, 9, 21)).id

    first = run_assistant_turn(
        assistant_factory, thread_id=thread_id,
        question="Move Lower-body strength from Monday to Sunday.",
        as_of=date(2026, 9, 20), synthetic=True,
        model=FakeAssistantModel(AssistantDecision(action="propose_week_schedule")),
    )
    assert first.proposal_id is not None
    with assistant_factory() as session:
        proposal = session.get(AssistantProposal, first.proposal_id)
        assert proposal.source_session_id == lower_id
        assert proposal.payload["changes"] == {
            "date_moves": {str(lower_id): "2026-09-27"},
        }
        assert session.get(PlanVersion, original.id).status == "accepted"

    second = run_assistant_turn(
        assistant_factory, thread_id=thread_id,
        question="Move it to Friday instead.",
        as_of=date(2026, 9, 20), synthetic=True,
        model=FakeAssistantModel(AssistantDecision(action="propose_week_schedule")),
    )
    with assistant_factory() as session:
        proposal = session.get(AssistantProposal, second.proposal_id)
        assert proposal.source_session_id == lower_id
        assert proposal.payload["changes"] == {
            "date_moves": {str(lower_id): "2026-09-25"},
        }

    with assistant_factory.begin() as session:
        accepted = accept_assistant_proposal(session, second.proposal_id, as_of=date(2026, 9, 20))
        assert {item.name: item.scheduled_date for item in accepted.sessions} == {
            "Lower-body strength": date(2026, 9, 25),
            "Easy run": date(2026, 9, 23),
        }
        assert session.get(PlanVersion, original.id).sessions[0].scheduled_date == date(2026, 9, 21)


def test_direct_move_rejects_lower_strength_stacked_with_hyrox(assistant_factory):
    payload = _strength_plan()
    payload["sessions"][0].update(day="Wednesday", date="2026-09-23")
    hyrox = {**sample_plan("HYROX Strength Endurance")["sessions"][0]}
    hyrox.update({
        "day": "Thursday", "date": "2026-09-24", "session": "HYROX Strength Endurance",
        "template_id": "hyrox_strength_endurance", "type": "hyrox", "intensity": "hard",
        "lower_body_load": "high", "run_format": None,
        "exercises": [{"name": "Wall balls", "sets": 3, "reps": 15}],
    })
    payload["sessions"].append(hyrox)
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, payload, rendered_markdown="# Week")
        accept_plan_version(session, version.id)
        thread_id = create_assistant_thread(session, selected_week=date(2026, 9, 21)).id

    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id,
        question="Move Lower-body strength from Wednesday to Thursday.",
        as_of=date(2026, 9, 20), synthetic=True,
        model=FakeAssistantModel(AssistantDecision(action="propose_week_schedule")),
    )

    assert result.proposal_id is None
    assert result.answer.headline is None
    assert "HYROX Strength Endurance" in result.answer.answer
    with assistant_factory() as session:
        assert len(session.scalars(select(PlanVersion)).all()) == 1


def test_stale_proposal_expires_without_writing_an_adjustment(assistant_factory):
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown="# Strength")
        accept_plan_version(session, version.id)
        thread_id = create_assistant_thread(
            session, selected_week=date(2026, 9, 21), selected_session_id=version.sessions[0].id,
        ).id
    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id, question="Replace Romanian deadlift.",
        as_of=date(2026, 9, 20), synthetic=True,
        model=FakeAssistantModel(AssistantDecision(
            action="propose_substitution", target_exercise="Romanian deadlift",
            adjustment_reason="preference", evidence_query="strength substitution",
        )),
    )
    with assistant_factory.begin() as session:
        replacement = create_plan_draft(session, _strength_plan(), rendered_markdown="# New accepted plan")
        accept_plan_version(session, replacement.id)
    with assistant_factory.begin() as session:
        assert accept_assistant_proposal(session, result.proposal_id, as_of=date(2026, 9, 20)) is None
    with assistant_factory() as session:
        assert session.get(AssistantProposal, result.proposal_id).status == "expired"


def test_model_initialization_failure_is_recorded_for_retry(assistant_factory, monkeypatch):
    with assistant_factory.begin() as session:
        thread_id = create_assistant_thread(session, selected_week=date(2026, 9, 21)).id

    def fail_model():
        raise RuntimeError("synthetic provider outage")

    monkeypatch.setattr("garmin_training.planning_assistant.OpenAIAssistantModel", fail_model)
    with pytest.raises(RuntimeError, match="provider outage"):
        run_assistant_turn(
            assistant_factory, thread_id=thread_id, question="Explain this week",
            as_of=date(2026, 9, 20), synthetic=True,
        )
    with assistant_factory() as session:
        run = session.scalar(select(AssistantRun))
        assert run.status == "failed"
        assert "provider outage" in run.error


def test_preview_explains_saved_decisions_but_cannot_propose_calendar_changes(assistant_factory):
    from garmin_training.plan_workflow import build_plan_preview, PlanConfiguration
    from garmin_training.assistant_context import preview_context
    with assistant_factory.begin() as session:
        preview = build_plan_preview(session, PlanConfiguration(start_date=date(2026, 10, 19)), cutoff=date(2026, 10, 10))
        context = preview_context(preview, 0)
        selected = next(w for w in context.workouts if w.exercises)
        thread_id = create_assistant_thread(session, selected_week=context.week_start,
                                            selected_session_id=selected.session_id).id
    assert selected.rationale.status == 'recorded'
    assert selected.rationale.composition['candidate']['blueprint_key']
    assert selected.rationale.composition['slot_assignments']
    assert any('slot ' in r for r in selected.rationale.reasons)
    assert any(e.muscle_tags for e in selected.exercises)
    assert {claim.basis for claim in selected.planning_claims} >= {
        "evidence_supported_principle", "application_heuristic", "deterministic_calculation",
    }
    assert all(claim.limitations for claim in selected.planning_claims)
    assert len(context.outlook['running_trajectory']['weeks']) == 4
    assert any(s.get('structure') for w in context.outlook['running_trajectory']['weeks'] for s in w['sessions'])
    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id, question='Replace Romanian deadlift',
        as_of=date(2026, 10, 10), context_override=context, expected_fingerprint=context.source_fingerprint,
        model=FakeAssistantModel(AssistantDecision(action='propose_substitution', target_exercise='Romanian deadlift')),
        synthetic=True,
    )
    assert result.proposal_id is None and result.action == 'boundary'
    assert 'unaccepted preview' in result.answer.answer
    with assistant_factory() as session:
        assert session.scalar(select(PlanVersion)) is None
        assert session.scalar(select(AssistantProposal)) is None


def test_accepted_trace_uses_explicit_link_and_detects_changed_prescription(assistant_factory, monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return date(2026, 10, 10)

    monkeypatch.setattr("garmin_training.planning_inputs.date", FixedDate)
    from garmin_training.plan_workflow import build_plan_preview, PlanConfiguration, accept_plan_preview
    with assistant_factory.begin() as session:
        preview = build_plan_preview(session, PlanConfiguration(start_date=date(2026, 10, 19),
                                     secondary_goal='hyrox.performance'), cutoff=date(2026, 10, 10))
        ids = accept_plan_preview(session, preview, as_of=date(2026, 10, 10))
        context, _ = load_week_context(session, date(2026, 10, 19), as_of=date(2026, 10, 10))
        from garmin_training.assistant_context import preview_context
        frozen = preview_context(preview, 0)
        assert [goal['focus_key'] for goal in context.goals] == ['running.performance', 'hyrox.performance']
        assert context.goals == frozen.goals
        assert context.saved_goals == ()
        assert context.weekly_targets == frozen.weekly_targets
        selected = next(w for w in context.workouts if w.exercises)
        assert selected.rationale.status == 'recorded'
        version = session.get(PlanVersion, ids[0])
        stored = next(w for w in version.sessions if w.id == selected.session_id)
        stored.exercises = [{**e, 'reps': 99} for e in stored.exercises]
        session.flush()
        changed, _ = load_week_context(session, context.week_start, as_of=date(2026, 10, 10))
        assert next(w for w in changed.workouts if w.session_id == selected.session_id).rationale.status == 'changed'
        assert changed.source_fingerprint != context.source_fingerprint


def test_symptom_conversation_does_not_repeat_resolved_safety_questions(assistant_factory):
    class SymptomModel:
        model_name = "synthetic-symptom-assistant"
        usage = {}

        def __init__(self):
            self.turn = 0
            self.answer_memory = None

        def decide(self, question, context, selected, history, memory):
            self.turn += 1
            if self.turn == 1:
                return AssistantDecision(
                    action="clarify",
                    clarification=("Can you walk normally, and was there swelling or a sudden injury?"),
                    clarification_for="symptom_guidance",
                    clarification_slots=("can_walk_normally", "swelling", "sudden_injury"),
                    fact_updates=(
                        ConversationFact(key="symptom_location", value="back of ankle"),
                        ConversationFact(key="triggering_movement", value="sharp single-leg balance"),
                    ),
                )
            # Simulate a router that tries to clarify again even though this
            # turn supplies every requested fact. The orchestration must resume.
            return AssistantDecision(
                action="clarify",
                clarification="Just to confirm the same safety questions?",
                clarification_for="symptom_guidance",
                clarification_slots=("can_walk_normally", "swelling", "sudden_injury"),
                fact_updates=(
                    ConversationFact(key="can_walk_normally", value=True),
                    ConversationFact(key="swelling", value=False),
                    ConversationFact(key="sudden_injury", value=False),
                    ConversationFact(key="request_goal", value="handle Monday workout"),
                ),
            )

        def answer(self, question, context, selected, evidence, history, *, action, memory, correction=None):
            self.answer_memory = memory
            assert action == "symptom_guidance"
            return AssistantAnswer(
                answer="Modify the workout around movements that reproduce the symptom.",
                response_type="workout_adjustment",
                sections=(AssistantSection(
                    kind="recommendation", heading="Workout handling",
                    content="Use only movements that do not reproduce the symptom.",
                ),),
            )

        def select(self, *args, **kwargs):
            raise AssertionError("Symptom guidance must not create an unreviewed plan mutation")

    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown="# Strength")
        accept_plan_version(session, version.id)
        selected_id = version.sessions[0].id
        thread_id = create_assistant_thread(
            session, selected_week=date(2026, 9, 21), selected_session_id=selected_id,
        ).id
    model = SymptomModel()
    first = run_assistant_turn(
        assistant_factory, thread_id=thread_id,
        question="My ankle hurts a little in a sharp one-leg balance position. How should I handle this workout?",
        as_of=date(2026, 9, 20), model=model, synthetic=True,
    )
    assert first.action == "clarify"
    second = run_assistant_turn(
        assistant_factory, thread_id=thread_id,
        question="I can walk normally. There is no swelling and there was no sudden injury.",
        as_of=date(2026, 9, 20), model=model, synthetic=True,
    )
    assert second.action == "symptom_guidance"
    assert second.answer.response_type == "workout_adjustment"
    assert model.answer_memory.fact_map()["can_walk_normally"] is True
    with assistant_factory() as session:
        runs = session.scalars(select(AssistantRun).order_by(AssistantRun.created_at)).all()
        assert runs[-1].state["conversation_memory"]["clarification_rounds"] == 1
        assert session.scalar(select(AssistantProposal)) is None


def test_symptom_safety_facts_follow_user_to_new_context_without_plan_state(assistant_factory):
    facts = (
        ConversationFact(key="can_walk_normally", value=True),
        ConversationFact(key="swelling", value=False),
        ConversationFact(key="sudden_injury", value=False),
        ConversationFact(key="pain_at_rest", value=False),
        ConversationFact(key="pain_during_daily_activity", value=False),
        ConversationFact(key="symptom_location", value="behind one ankle"),
        ConversationFact(key="triggering_movement", value="sharp single-leg balance"),
        ConversationFact(key="request_goal", value="adapt the workout"),
    )
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown="# Strength")
        accept_plan_version(session, version.id)
        selected_id = version.sessions[0].id
        first_thread = create_assistant_thread(
            session, selected_week=date(2026, 9, 21), selected_session_id=selected_id,
        ).id
    run_assistant_turn(
        assistant_factory, thread_id=first_thread,
        question="I can walk normally and have no swelling or sudden injury. How should I adapt this workout?",
        as_of=date(2026, 9, 20), synthetic=True,
        model=FakeAssistantModel(AssistantDecision(action="symptom_guidance", fact_updates=facts)),
    )
    with assistant_factory.begin() as session:
        seed = portable_conversation_memory(session, first_thread)
        second_thread = create_assistant_thread(
            session, selected_week=date(2026, 9, 21), selected_session_id=selected_id,
        ).id

    assert seed.fact_map() == {
        "can_walk_normally": True,
        "swelling": False,
        "sudden_injury": False,
        "pain_at_rest": False,
        "pain_during_daily_activity": False,
        "symptom_location": "behind one ankle",
        "triggering_movement": "sharp single-leg balance",
    }
    resumed = run_assistant_turn(
        assistant_factory, thread_id=second_thread,
        question="Use the selected lower-body workout.",
        as_of=date(2026, 9, 20), synthetic=True, seed_memory=seed,
        model=FakeAssistantModel(AssistantDecision(
            action="clarify",
            clarification="Can you repeat the safety details?",
            clarification_for="symptom_guidance",
            clarification_slots=("can_walk_normally", "swelling", "sudden_injury"),
        )),
    )

    assert resumed.action == "symptom_guidance"
    assert resumed.answer.response_type == "workout_adjustment"
    assert "repeat" not in resumed.answer.answer.lower()
    with assistant_factory() as session:
        memory = session.get(AssistantRun, resumed.run_id).state["conversation_memory"]
    keys = {item["key"] for item in memory["facts"]}
    assert "target_workout" in keys
    assert "request_goal" not in keys


def test_carried_symptom_context_routes_generic_adaptation_around_linked_mutation_guard(assistant_factory):
    from garmin_training.calendar_request_service import create_workout_request

    with assistant_factory.begin() as session:
        request = create_workout_request(session, {
            "week_start": "2026-09-21", "request_date": "2026-09-21",
            "workout": {"activity_type": "strength"},
        })
        payload = _strength_plan()
        payload["sessions"][0].update(
            calendar_request_id=str(request.id), workout=request.workout.model_dump(mode="json"),
        )
        version = create_plan_draft(session, payload, rendered_markdown="# Strength")
        accept_plan_version(session, version.id)
        thread_id = create_assistant_thread(
            session, selected_week=date(2026, 9, 21),
            selected_session_id=version.sessions[0].id,
        ).id
    seed = ConversationMemory(facts=(
        ConversationFact(key="can_walk_normally", value=True),
        ConversationFact(key="swelling", value=False),
        ConversationFact(key="sudden_injury", value=False),
        ConversationFact(key="symptom_location", value="behind one ankle"),
        ConversationFact(key="triggering_movement", value="sharp single-leg balance"),
    ))

    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id,
        question="How should I adapt the selected lower-body workout?",
        as_of=date(2026, 9, 20), synthetic=True, seed_memory=seed,
        model=FakeAssistantModel(AssistantDecision(
            action="propose_session_adjustment", adjustment_reason="ordinary_fatigue",
        )),
    )

    assert result.action == "symptom_guidance"
    assert result.answer.response_type == "workout_adjustment"
    assert "fixed or linked" not in result.answer.answer.lower()
    assert result.proposal_id is None


def test_symptom_answer_shape_is_normalized_without_extra_model_call(assistant_factory):
    class ShapeModel(FakeAssistantModel):
        def answer(self, question, context, selected, evidence, history, *, action, memory, correction=None):
            self.answer_calls += 1
            assert action == "symptom_guidance"
            assert correction is None
            return AssistantAnswer(
                answer="Do not perform movements that reproduce the symptom; stop if it worsens.",
                response_type="execution_guidance",
                sections=(AssistantSection(
                    kind="steps", heading="For this session",
                    content="Keep only symptom-free movements and do not increase the planned load.",
                ),),
            )

    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown="# Strength")
        accept_plan_version(session, version.id)
        thread_id = create_assistant_thread(
            session, selected_week=date(2026, 9, 21), selected_session_id=version.sessions[0].id,
        ).id
    model = ShapeModel(AssistantDecision(
        action="symptom_guidance", evidence_query="exercise pain workout modification",
        fact_updates=(
            ConversationFact(key="can_walk_normally", value=True),
            ConversationFact(key="swelling", value=False),
            ConversationFact(key="sudden_injury", value=False),
            ConversationFact(key="symptom_location", value="back of ankle"),
            ConversationFact(key="triggering_movement", value="sharp single-leg balance"),
            ConversationFact(key="request_goal", value="handle selected workout"),
        ),
    ))

    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id,
        question="How should I handle this workout?",
        as_of=date(2026, 9, 20), model=model, synthetic=True,
    )

    assert model.answer_calls == 1
    assert result.answer.response_type == "workout_adjustment"
    assert result.answer.sections[0].kind == "recommendation"
    assert result.proposal_id is None


def test_context_change_clears_model_history_and_stale_ui_fails_before_model(assistant_factory):
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown='# Strength')
        accept_plan_version(session, version.id)
        context, _ = load_week_context(session, date(2026, 9, 21), as_of=date(2026, 9, 20))
        thread_id = create_assistant_thread(session, selected_week=context.week_start).id
    model = FakeAssistantModel(AssistantDecision(action='inspect_week'))
    run_assistant_turn(assistant_factory, thread_id=thread_id, question='Explain the week',
                       as_of=date(2026, 9, 20), model=model, synthetic=True)
    with assistant_factory.begin() as session:
        version = session.get(PlanVersion, context.plan_version_id)
        version.sessions[0].purpose = 'Changed purpose'
    with pytest.raises(ValueError, match='context changed'):
        run_assistant_turn(assistant_factory, thread_id=thread_id, question='And now?',
                           as_of=date(2026, 9, 20), model=model, synthetic=True,
                           expected_fingerprint=context.source_fingerprint)
    histories = []
    original_decide = model.decide
    def decide(question, context, selected, history, memory):
        histories.append(history)
        return original_decide(question, context, selected, history, memory)
    model.decide = decide
    run_assistant_turn(assistant_factory, thread_id=thread_id, question='Explain current week',
                       as_of=date(2026, 9, 20), model=model, synthetic=True)
    assert histories == [()]
    run_assistant_turn(assistant_factory, thread_id=thread_id, question='Continue with current week',
                       as_of=date(2026, 9, 20), model=model, synthetic=True)
    assert [item['content'] for item in histories[1] if item['role'] == 'user'] == ['Explain current week']
    with assistant_factory() as session:
        assert 'Explain the week' not in [item['content'] for item in session.get(AssistantThread, thread_id).messages]


def test_guided_plan_adjustment_accepts_without_reusing_stale_generation_snapshot(assistant_factory, monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return date(2026, 10, 10)

    monkeypatch.setattr("garmin_training.planning_inputs.date", FixedDate)
    from garmin_training.plan_workflow import build_plan_preview, PlanConfiguration, accept_plan_preview
    with assistant_factory.begin() as session:
        preview = build_plan_preview(session, PlanConfiguration(start_date=date(2026, 10, 19)), cutoff=date(2026, 10, 10))
        accept_plan_preview(session, preview, as_of=date(2026, 10, 10))
        context, _ = load_week_context(session, date(2026, 10, 19), as_of=date(2026, 10, 10))
        selected = next(w for w in context.workouts if any(e.name == 'Romanian deadlift' for e in w.exercises))
        thread = create_assistant_thread(session, selected_week=context.week_start, selected_session_id=selected.session_id)
        thread_id = thread.id
    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id, question='Replace Romanian deadlift',
        as_of=date(2026, 10, 10), synthetic=True,
        model=FakeAssistantModel(AssistantDecision(action='propose_substitution', target_exercise='Romanian deadlift')),
    )
    assert result.proposal_id
    with assistant_factory.begin() as session:
        accepted = accept_assistant_proposal(session, result.proposal_id, as_of=date(2026, 10, 10))
        assert accepted is not None and accepted.planner_metadata['guided_plan']
        current, _ = load_week_context(session, context.week_start, as_of=date(2026, 10, 10))
        assert any(w.rationale.status == 'changed' for w in current.workouts)
        assert any(w.rationale.status == 'recorded' for w in current.workouts)


def test_preview_retains_explicit_completion_without_inventing_actual_quantities(assistant_factory):
    from garmin_training.plan_workflow import build_plan_preview, PlanConfiguration
    from garmin_training.assistant_context import preview_context
    from garmin_training.training_feedback import record_session_outcome
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown='# Strength')
        accept_plan_version(session, version.id)
        record_session_outcome(session, version.sessions[0].id, status='completed', actual_date=date(2026, 9, 21))
        preview = build_plan_preview(session, PlanConfiguration(start_date=date(2026, 9, 21)), cutoff=date(2026, 9, 22))
        context = preview_context(preview, 0)
    done = [w for w in context.workouts if w.completed]
    assert len(done) == 1
    assert done[0].outcome['actual']['duration_min'] is None
    assert done[0].outcome['actual']['distance_km'] is None
    assert context.actual_history


def test_context_includes_calendar_targets_cutoff_and_separate_actuals(assistant_factory):
    from garmin_training.calendar_request_service import create_workout_request
    from garmin_training.calendar_completion import complete_workout_request
    from garmin_training.weekly_targets import WeeklyTargets, save_weekly_targets
    with assistant_factory.begin() as session:
        done = create_workout_request(session, {
            'week_start': '2026-09-21', 'request_date': '2026-09-21',
            'workout': {'activity_type': 'run', 'distance_km': 6},
        })
        complete_workout_request(session, done.id, as_of=date(2026, 9, 21))
        future = create_workout_request(session, {
            'week_start': '2026-09-21', 'request_date': '2026-09-23',
            'workout': {'activity_type': 'other', 'description': 'Climbing', 'intensity': 'hard'},
        })
        save_weekly_targets(session, WeeklyTargets(week_start=date(2026, 9, 21), run_days=2, strength_days=0))
        context, _ = load_week_context(session, date(2026, 9, 21), as_of=date(2026, 9, 21))
    assert context.as_of == date(2026, 9, 21)
    assert context.weekly_targets.run_days == 2
    assert context.weekly_targets.strength_days == 0
    assert context.weekly_targets.recovery_days is None
    assert context.calendar_validation.progress['run'].performed_dates == (date(2026, 9, 21),)
    assert len(context.future_commitments) == 1
    assert context.future_commitments[0].commitment_id == f'calendar_request:{future.id}'
    assert context.future_commitments[0].name == 'Climbing'
    assert context.future_commitments[0].prescribed.intensity == 'hard'
    assert len(context.actual_history) == 1
    assert context.actual_history[0]['actual']['distance_km'] is None
    assert context.actual_history[0]['prescribed_context']['distance_km'] == 6
    assert context.model_validate_json(context.model_dump_json()) == context


@pytest.mark.parametrize('change', ['calendar', 'targets', 'day', 'completion'])
def test_pending_proposal_expires_when_training_inputs_change(assistant_factory, change):
    from garmin_training.calendar_request_service import create_workout_request
    from garmin_training.weekly_targets import WeeklyTargets, save_weekly_targets
    from garmin_training.training_feedback import record_session_outcome
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown='')
        accept_plan_version(session, version.id)
        workout_id = version.sessions[0].id
        thread_id = create_assistant_thread(session, selected_week=date(2026, 9, 21), selected_session_id=workout_id).id
    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id, question='Replace the hinge', as_of=date(2026, 9, 21), synthetic=True,
        model=FakeAssistantModel(AssistantDecision(action='propose_substitution', target_exercise='Romanian deadlift')),
    )
    with assistant_factory.begin() as session:
        if change == 'calendar':
            create_workout_request(session, {'week_start': '2026-09-21', 'request_date': '2026-09-23',
                                            'workout': {'activity_type': 'recovery'}})
        elif change == 'targets':
            save_weekly_targets(session, WeeklyTargets(week_start=date(2026, 9, 21), run_days=3))
        elif change == 'completion':
            record_session_outcome(session, workout_id, status='completed', actual_date=date(2026, 9, 21))
    with assistant_factory.begin() as session:
        assert accept_assistant_proposal(session, result.proposal_id,
            as_of=date(2026, 9, 22) if change == 'day' else date(2026, 9, 21)) is None
        assert session.get(AssistantProposal, result.proposal_id).status == 'expired'
        assert session.get(PlanVersion, version.id).status == 'accepted'
        assert len(session.scalars(select(PlanVersion)).all()) == 1


@pytest.mark.parametrize('protection', ['past', 'linked', 'completed', 'modified', 'skipped'])
def test_protected_workout_returns_boundary_without_proposal(assistant_factory, protection):
    from garmin_training.calendar_request_service import create_workout_request
    from garmin_training.training_feedback import record_session_outcome
    with assistant_factory.begin() as session:
        payload = _strength_plan()
        if protection == 'linked':
            request = create_workout_request(session, {'week_start': '2026-09-21', 'request_date': '2026-09-21',
                                                      'workout': {'activity_type': 'strength'}})
            payload['sessions'][0].update(calendar_request_id=str(request.id), workout=request.workout.model_dump(mode='json'))
        version = create_plan_draft(session, payload, rendered_markdown='')
        accept_plan_version(session, version.id)
        if protection in {'completed', 'modified', 'skipped'}:
            record_session_outcome(session, version.sessions[0].id, status=protection, actual_date=date(2026, 9, 21))
        thread_id = create_assistant_thread(session, selected_week=date(2026, 9, 21),
                                           selected_session_id=version.sessions[0].id).id
    result = run_assistant_turn(
        assistant_factory, thread_id=thread_id, question='Replace the hinge',
        as_of=date(2026, 9, 22) if protection == 'past' else date(2026, 9, 21), synthetic=True,
        model=FakeAssistantModel(AssistantDecision(action='propose_substitution', target_exercise='Romanian deadlift')),
    )
    assert result.action == 'boundary'
    assert result.proposal_id is None
    assert all(event['step'] != 'build_candidates' for event in result.trace)
    with assistant_factory() as session:
        assert session.scalars(select(AssistantProposal)).all() == []
        assert len(session.scalars(select(PlanVersion)).all()) == 1


def test_candidate_builder_rechecks_feedback_after_context_loaded(assistant_factory):
    from garmin_training.training_feedback import record_session_outcome
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown='')
        accept_plan_version(session, version.id)
        context, workout = load_week_context(session, date(2026, 9, 21), as_of=date(2026, 9, 21),
                                            selected_session_id=version.sessions[0].id)
        record_session_outcome(session, workout.session_id, status='completed', actual_date=date(2026, 9, 21))
        with pytest.raises(ValueError, match='recorded feedback'):
            substitution_candidates(session, context, workout, target_exercise='Romanian deadlift')


@pytest.mark.parametrize('reason', ['equipment', 'preference'])
def test_unsupported_whole_session_change_explains_supported_alternative(assistant_factory, reason):
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, _strength_plan(), rendered_markdown='')
        accept_plan_version(session, version.id)
        thread_id = create_assistant_thread(session, selected_week=date(2026, 9, 21),
                                           selected_session_id=version.sessions[0].id).id
    result = run_assistant_turn(assistant_factory, thread_id=thread_id, question='Change the whole session',
        as_of=date(2026, 9, 20), synthetic=True, model=FakeAssistantModel(AssistantDecision(
            action='propose_session_adjustment', adjustment_reason=reason)))
    assert result.action == ('explain_workout' if reason == 'preference' else 'boundary')
    if reason == 'equipment':
        assert 'name the exercise' in result.answer.answer
    else:
        assert result.answer.response_type == 'workout_explanation'
    assert result.proposal_id is None
    assert all(event['step'] != 'build_candidates' for event in result.trace)


@pytest.mark.parametrize('activity', ['strength', 'recovery'])
def test_schedule_candidates_respect_unlinked_calendar_commitments(assistant_factory, activity):
    from garmin_training.calendar_request_service import create_workout_request
    payload = _strength_plan()
    payload['sessions'].append({**sample_plan()['sessions'][0], 'day': 'Wednesday', 'date': '2026-09-23'})
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, payload, rendered_markdown='')
        accept_plan_version(session, version.id)
        context, _ = load_week_context(session, date(2026, 9, 21), as_of=date(2026, 9, 20))
        assert week_schedule_candidates(session, context, as_of=date(2026, 9, 20))
        create_workout_request(session, {'week_start': '2026-09-21', 'request_date': '2026-09-23',
                                        'workout': {'activity_type': activity}})
        current, _ = load_week_context(session, date(2026, 9, 21), as_of=date(2026, 9, 20))
        assert week_schedule_candidates(session, current, as_of=date(2026, 9, 20)) == ()


def test_schedule_candidates_protect_outcomes_inherited_from_previous_version(assistant_factory):
    from garmin_training.training_feedback import record_session_outcome
    from garmin_training.planning_lifecycle import plan_version_to_json
    payload = _strength_plan()
    payload['sessions'].append({**sample_plan()['sessions'][0], 'day': 'Wednesday', 'date': '2026-09-23'})
    with assistant_factory.begin() as session:
        first = create_plan_draft(session, payload, rendered_markdown='')
        accept_plan_version(session, first.id)
        record_session_outcome(session, first.sessions[0].id, status='completed', actual_date=date(2026, 9, 21))
        successor = create_plan_draft(session, plan_version_to_json(first), rendered_markdown='')
        accept_plan_version(session, successor.id)
        assert all(item.outcome is None for item in successor.sessions)
        context, _ = load_week_context(session, date(2026, 9, 21), as_of=date(2026, 9, 21))
        assert week_schedule_candidates(session, context, as_of=date(2026, 9, 21)) == ()


def test_schedule_swap_deduplicates_linked_commitments_and_requires_acceptance(assistant_factory):
    from garmin_training.calendar_request_service import create_workout_request
    with assistant_factory.begin() as session:
        request = create_workout_request(session, {'week_start': '2026-09-21', 'request_date': '2026-09-23',
            'workout': {'activity_type': 'other', 'description': 'Climbing', 'intensity': 'easy'}})
        payload = _strength_plan()
        payload['sessions'].extend([
            {**sample_plan()['sessions'][0], 'day': 'Wednesday', 'date': '2026-09-23'},
            {**sample_plan()['sessions'][0], 'day': 'Wednesday', 'date': '2026-09-23',
             'session': 'Climbing', 'template_id': 'custom', 'type': 'mixed', 'is_fixed': True,
             'workout': request.workout.model_dump(mode='json'), 'calendar_request_id': str(request.id)},
        ])
        original = create_plan_draft(session, payload, rendered_markdown='')
        accept_plan_version(session, original.id)
        thread_id = create_assistant_thread(session, selected_week=date(2026, 9, 21)).id
    result = run_assistant_turn(assistant_factory, thread_id=thread_id, question='Swap the two generated workouts',
        as_of=date(2026, 9, 20), synthetic=True,
        model=FakeAssistantModel(AssistantDecision(action='propose_week_schedule')))
    assert result.proposal_id is not None
    with assistant_factory.begin() as session:
        assert session.get(PlanVersion, original.id).status == 'accepted'
        accepted = accept_assistant_proposal(session, result.proposal_id, as_of=date(2026, 9, 20))
        assert {item.name: item.scheduled_date for item in accepted.sessions} == {
            'Lower-body strength': date(2026, 9, 23), 'Easy run': date(2026, 9, 21), 'Climbing': date(2026, 9, 23),
        }
        assert sum(item.calendar_request_id == request.id for item in accepted.sessions) == 1
        assert session.get(PlanVersion, original.id).sessions[0].scheduled_date == date(2026, 9, 21)


def test_adjustment_acceptance_uses_selected_week_in_legacy_multweek_plan(assistant_factory):
    payload = _strength_plan()
    payload['week_end'] = '2026-10-04'
    payload['sessions'][0]['date'] = '2026-09-28'
    with assistant_factory.begin() as session:
        version = create_plan_draft(session, payload, rendered_markdown='')
        accept_plan_version(session, version.id)
        thread_id = create_assistant_thread(session, selected_week=date(2026, 9, 28),
                                           selected_session_id=version.sessions[0].id).id
    result = run_assistant_turn(assistant_factory, thread_id=thread_id, question='Replace the hinge',
        as_of=date(2026, 9, 20), synthetic=True,
        model=FakeAssistantModel(AssistantDecision(action='propose_substitution', target_exercise='Romanian deadlift')))
    assert result.proposal_id is not None
    with assistant_factory.begin() as session:
        accepted = accept_assistant_proposal(session, result.proposal_id, as_of=date(2026, 9, 20))
        assert accepted is not None
        assert accepted.sessions[0].scheduled_date == date(2026, 9, 28)
        assert accepted.sessions[0].exercises[0]['name'] != 'Romanian deadlift'
