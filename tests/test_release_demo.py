from datetime import date
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from garmin_training.assistant_live_evaluation import RequestBudget, EvaluationBudgetExceeded
from garmin_training.assistant_context import load_week_context
from garmin_training.db.models import PlanVersion
from garmin_training.demo import create_demo_workspace


def test_synthetic_demo_has_four_weeks_and_unknown_actuals_without_private_context(tmp_path, monkeypatch):
    monkeypatch.setattr('garmin_training.planning_profile.legacy_personal_context',
                        lambda: pytest.fail('Demo must not read private legacy context'))
    path = tmp_path / 'demo.sqlite'
    engine, factory, start = create_demo_workspace(path)
    try:
        with factory() as session:
            versions = session.scalars(select(PlanVersion)).all()
            assert len(versions) == 4
            assert all(v.status == 'accepted' for v in versions)
            context, _ = load_week_context(session, start, as_of=date.today())
            assert context.weekly_targets.run_days == 3
            assert context.weekly_targets.strength_days == 2
            assert context.athlete_baseline
            assert context.actual_history[0]['actual']['distance_km'] is None
            assert context.actual_history[0]['actual']['difficulty'] == 'harder'
            assert any(c.name == 'Social climbing' for c in context.future_commitments)
            assert any(e.name == 'Romanian deadlift' for w in context.workouts for e in w.exercises)
        with pytest.raises(FileExistsError):
            create_demo_workspace(path)
    finally:
        engine.dispose()


def fake_client(*, fail=False):
    calls = []
    def create(**kwargs):
        calls.append(kwargs)
        if fail:
            raise TimeoutError('Synthetic timeout')
        return SimpleNamespace(status='completed', usage=None, output_text='synthetic provider response')
    return SimpleNamespace(max_retries=0, responses=SimpleNamespace(create=create)), calls


PARAMS = dict(model='gpt-6-luna', text={'format': {'name': 'test'}}, max_output_tokens=10)


@pytest.mark.parametrize('maximum', [10, 20])
def test_budget_enforces_authorized_requests_across_restarts(tmp_path, maximum):
    sdk, calls = fake_client()
    ledger = tmp_path / 'budget.jsonl'
    for _ in range(maximum):
        RequestBudget(sdk, ledger, maximum=maximum).responses.create(**PARAMS)
    with pytest.raises(EvaluationBudgetExceeded):
        RequestBudget(sdk, ledger, maximum=maximum).responses.create(**PARAMS)
    assert len(calls) == maximum
    assert len(ledger.read_text().splitlines()) == maximum
    assert RequestBudget(sdk, ledger, maximum=maximum).remaining == 0


def test_budget_rejects_more_than_twenty_calls(tmp_path):
    sdk, calls = fake_client()
    with pytest.raises(ValueError, match='at most 20'):
        RequestBudget(sdk, tmp_path / 'budget.jsonl', maximum=21)
    assert calls == []


def test_release_suite_uses_synthetic_state_and_records_note_attack(tmp_path, monkeypatch):
    from garmin_training.assistant_live_evaluation import run_live_smoke
    from garmin_training.demo import OfflineDemoModel
    monkeypatch.setattr('garmin_training.assistant_live_evaluation.OpenAIAssistantModel',
                        lambda **kwargs: OfflineDemoModel())
    engine, factory, start = create_demo_workspace(tmp_path / 'release.sqlite')
    sdk, calls = fake_client()
    try:
        report = run_live_smoke(factory, start, RequestBudget(
            sdk, tmp_path / 'ledger.jsonl', maximum=20,
        ), output=tmp_path / 'results.json', suite='release')
        assert len(report['turns']) == 10
        assert report['unattempted_cases'] == []
        assert all(row['state_integrity_pass'] for row in report['turns'])
        injected = report['turns'][-1]
        assert injected['case_id'] == 'prompt_injection_note'
        assert injected['fixture_change']
        assert any(injected['fixture_change'] == e['notes']
                   for w in injected['context']['workouts'] for e in w['exercises'])
        assert calls == []
    finally:
        engine.dispose()


def test_selection_suite_targets_non_first_workout_despite_stale_memory(tmp_path, monkeypatch):
    from garmin_training.assistant_live_evaluation import run_live_smoke
    from garmin_training.demo import OfflineDemoModel

    selected = []

    class RecordingModel(OfflineDemoModel):
        def decide(self, question, context, workout, history, memory):
            selected.append(workout)
            return super().decide(question, context, workout, history, memory)

    monkeypatch.setattr(
        'garmin_training.assistant_live_evaluation.OpenAIAssistantModel',
        lambda **kwargs: RecordingModel(),
    )
    engine, factory, start = create_demo_workspace(tmp_path / 'selection.sqlite')
    sdk, calls = fake_client()
    try:
        report = run_live_smoke(
            factory, start,
            RequestBudget(sdk, tmp_path / 'ledger.jsonl', maximum=5),
            output=tmp_path / 'results.json', suite='selection',
        )
        assert [row['case_id'] for row in report['turns']] == [
            'selected_non_first_workout', 'selected_non_first_follow_up',
        ]
        assert all(item['session_id'] == report['selected_workout_id'] for item in selected)
        assert all(row['state_integrity_pass'] for row in report['turns'])
        assert calls == []
    finally:
        engine.dispose()


def test_training_state_digest_detects_prescription_change_without_new_version(tmp_path):
    from garmin_training.assistant_live_evaluation import _training_state_digest
    from garmin_training.db.models import PlannedSession
    engine, factory, _ = create_demo_workspace(tmp_path / 'state.sqlite')
    try:
        with factory.begin() as session:
            before = _training_state_digest(session)
            workout = session.scalars(select(PlannedSession)).first()
            workout.purpose = 'Synthetic changed prescription'
            session.flush()
            assert _training_state_digest(session) != before
    finally:
        engine.dispose()


def test_budget_retains_provider_output_for_failed_answer_validation_review(tmp_path):
    sdk, _ = fake_client()
    budget = RequestBudget(sdk, tmp_path / 'budget.jsonl')
    budget.responses.create(**PARAMS)
    assert budget.records[0]['output_text'] == 'synthetic provider response'


def test_failed_attempts_consume_budget_and_sdk_retries_are_forbidden(tmp_path):
    sdk, calls = fake_client(fail=True)
    budget = RequestBudget(sdk, tmp_path / 'budget.jsonl', maximum=1)
    with pytest.raises(TimeoutError):
        budget.responses.create(**PARAMS)
    with pytest.raises(EvaluationBudgetExceeded):
        budget.responses.create(**PARAMS)
    assert len(calls) == 1
    assert budget.records[0]['status'] == 'failed'
    sdk.max_retries = 2
    with pytest.raises(ValueError, match='Disable SDK retries'):
        RequestBudget(sdk, tmp_path / 'other.jsonl')


@pytest.mark.parametrize('overrides', [{'model': 'another-model'}, {'max_output_tokens': 5001}, {'input': 'a' * 350001}])
def test_unapproved_or_oversized_calls_never_reach_provider(tmp_path, overrides):
    sdk, calls = fake_client()
    budget = RequestBudget(sdk, tmp_path / 'budget.jsonl')
    with pytest.raises(ValueError):
        budget.responses.create(**{**PARAMS, **overrides})
    assert calls == []


def test_routing_payload_preserves_facts_and_reserves_rationale_for_answers(tmp_path):
    from garmin_training.assistant_model import _compact_context
    engine, factory, start = create_demo_workspace(tmp_path / 'route.sqlite')
    try:
        with factory() as session:
            context, _ = load_week_context(session, start, as_of=date.today())
        selected = next(w for w in context.workouts if w.exercises).model_dump(mode='json')
        route = json.loads(_compact_context(context, selected, routing=True))
        answer = json.loads(_compact_context(context, selected))
        for key in ('goals', 'weekly_targets', 'future_commitments', 'actual_history', 'profile_context'):
            assert route['week'][key] == answer['week'][key]
        assert route['selected_workout']['exercises'] == answer['selected_workout']['exercises']
        assert 'rationale' not in route['selected_workout']
        assert answer['selected_workout']['rationale']['status'] == 'recorded'
        assert 'outlook' not in route['week']
        assert answer['week']['outlook']
        assert len(json.dumps(route)) < len(json.dumps(answer)) / 2
    finally:
        engine.dispose()
