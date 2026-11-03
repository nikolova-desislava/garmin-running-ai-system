from types import SimpleNamespace as NS

import pytest

from garmin_training.assistant_contracts import AssistantAnswer, AssistantDecision
from garmin_training.assistant_model import OpenAIAssistantModel, AssistantResponseError


def test_missing_api_key_has_actionable_ui_error(monkeypatch):
    monkeypatch.setattr('garmin_training.assistant_model.load_dotenv', lambda: None)
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    with pytest.raises(AssistantResponseError, match='OPENAI_API_KEY is missing.*restart Streamlit'):
        OpenAIAssistantModel()


def response(text='', *, status='completed', reason=None, refusal=False):
    return NS(id='synthetic-response', status=status, output_text=text,
              incomplete_details=NS(reason=reason),
              output=[NS(content=[NS(type='refusal')])] if refusal else [],
              usage=NS(input_tokens=100, output_tokens=80, total_tokens=180))


def model_for(*responses):
    calls = []
    iterator = iter(responses)
    def create(**kwargs):
        calls.append(kwargs)
        return next(iterator)
    return OpenAIAssistantModel(client=NS(responses=NS(create=create)), model='synthetic'), calls


def test_truncated_answer_retries_without_parsing_partial_json_and_counts_both_calls():
    model, calls = model_for(response('{"answer":"two weekly', status='incomplete', reason='max_output_tokens'),
                             response('{"answer":"A complete answer."}'))
    answer = model._parse(AssistantAnswer, instructions='Explain.', payload={})
    assert answer.answer == 'A complete answer.'
    assert len(calls) == 2 and calls[0]['max_output_tokens'] == 5000
    assert 'concise complete result' in calls[1]['instructions']
    assert model.usage['total_tokens'] == 360
    assert model.attempts[0]['error'] == 'max_output_tokens'
    assert calls[0]['text']['format']['strict'] is True


def test_invalid_completed_json_has_one_retry_then_friendly_error():
    model, calls = model_for(response('{"answer":"partial'), response('{"answer":12}'))
    with pytest.raises(AssistantResponseError, match='one retry'):
        model._parse(AssistantAnswer, instructions='Explain.', payload={})
    assert len(calls) == 2
    assert model.attempts[0]['error'][0]['type'] == 'json_invalid'


def test_refusal_is_not_retried_or_presented_as_json_error():
    model, calls = model_for(response(refusal=True))
    with pytest.raises(AssistantResponseError, match='training-focused'):
        model._parse(AssistantAnswer, instructions='Explain.', payload={})
    assert len(calls) == 1


def test_router_budget_separate_and_filters_not_retried():
    model, calls = model_for(response(status='incomplete', reason='content_filter'))
    with pytest.raises(AssistantResponseError, match='service'):
        model._parse(AssistantDecision, instructions='Route.', payload={})
    assert len(calls) == 1 and calls[0]['max_output_tokens'] == 1800
