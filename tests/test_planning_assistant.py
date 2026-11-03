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
        citations = (Citation(passage_id=passage_id, claim="Synthetic grounded claim",
                              supporting_excerpt=" ".join(evidence[0].passage.text.split()[:40])),) if passage_id else ()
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
        question="Explain these exercises' documented movement roles.",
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
        question="Explain these exercises' documented movement roles.",
        as_of=date(2026, 9, 20), synthetic=True, model=model,
    )

    assert model.answer_calls == 2
    assert result.answer.headline == "This workout develops balanced lower-body strength"
    assert ";" not in result.answer.sections[0].content
    assert ". Goblet" in result.answer.sections[0].content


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
            action="explain_workout",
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
    assert 'plan controls' in result.answer.answer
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
