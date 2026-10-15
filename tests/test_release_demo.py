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


def test_budget_enforces_ten_requests_across_restarts(tmp_path):
    sdk, calls = fake_client()
    ledger = tmp_path / 'budget.jsonl'
    for _ in range(10):
        RequestBudget(sdk, ledger).responses.create(**PARAMS)
    with pytest.raises(EvaluationBudgetExceeded):
        RequestBudget(sdk, ledger).responses.create(**PARAMS)
    assert len(calls) == 10
    assert len(ledger.read_text().splitlines()) == 10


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
