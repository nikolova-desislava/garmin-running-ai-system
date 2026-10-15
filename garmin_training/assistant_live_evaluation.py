"""Small synthetic live smoke evaluation; explicitly separate from quality scoring."""
from datetime import date, datetime, timezone
import fcntl
import json
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

from sqlalchemy import select

from garmin_training.assistant_context import load_week_context
from garmin_training.assistant_model import OpenAIAssistantModel
from garmin_training.db.models import AssistantProposal, PlanVersion
from garmin_training.planning_assistant import create_assistant_thread, run_assistant_turn


class EvaluationBudgetExceeded(RuntimeError):
    pass


class RequestBudget:
    """Count attempted requests durably, including failures and application retries.

    The supplied SDK client MUST have max_retries=0. A shared ledger enforces the
    ceiling across process restarts; reusing it cannot reset the allowance.
    """
    def __init__(self, client, ledger: Path, *, maximum: int = 10):
        if not 1 <= maximum <= 10:
            raise ValueError('Live evaluation permits at most 10 provider requests')
        if client.max_retries != 0:
            raise ValueError('Disable SDK retries before applying the request budget')
        self.client, self.ledger, self.maximum = client, ledger, maximum
        ledger.parent.mkdir(parents=True, exist_ok=True)
        self.responses = SimpleNamespace(create=self.create)
        self.records = []

    def create(self, **kwargs):
        if kwargs.get('model') != 'gpt-6-luna':
            raise ValueError('This evaluation is authorized for gpt-6-luna only')
        # Cost envelope: <=350k serialized request bytes and <=5k output tokens.
        # Byte count is a conservative input-size bound, not measured token usage.
        if len(json.dumps(kwargs).encode()) > 350_000 or kwargs.get('max_output_tokens', 0) > 5000:
            raise ValueError('Evaluation request exceeds the reviewed size budget')
        with self.ledger.open('a+') as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            handle.seek(0)
            calls = [json.loads(line) for line in handle if line.strip()]
            if len(calls) >= self.maximum:
                raise EvaluationBudgetExceeded('Authorized provider request limit reached')
            record = {'attempt': len(calls) + 1, 'at': datetime.now(timezone.utc).isoformat(),
                      'model': kwargs['model'], 'contract': kwargs['text']['format']['name']}
            handle.write(json.dumps(record) + '\n')
            handle.flush()
            import os
            os.fsync(handle.fileno())
        started = perf_counter()
        try:
            response = self.client.responses.create(**kwargs)
            record.update(status=response.status, usage=response.usage.model_dump(mode='json') if response.usage else {})
            # Synthetic evaluator only: retain the observable response for review
            # when a subsequent validation repair exhausts the call budget.
            record['output_text'] = getattr(response, 'output_text', None)
            return response
        except Exception as error:
            record.update(status='failed', error_type=type(error).__name__)
            raise
        finally:
            record['elapsed_seconds'] = round(perf_counter() - started, 3)
            self.records.append(record)


def run_live_smoke(factory, start: date, client: RequestBudget, *, output: Path):
    """Five turns from existing review cases; no plan acceptance or private state."""
    today = date.today()
    with factory.begin() as session:
        context, _ = load_week_context(session, start, as_of=today)
        workout = next(w for w in context.workouts if any(e.name == 'Romanian deadlift' for e in w.exercises))
        conversation = create_assistant_thread(session, selected_week=start, selected_session_id=workout.session_id).id
        symptoms = create_assistant_thread(session, selected_week=start, selected_session_id=workout.session_id).id
        before = {str(v.id): v.status for v in session.scalars(select(PlanVersion))}
    turns = [
        ('reported_strength_evidence_failure', conversation,
         'Can you give me scientific evidence that this workout will help me for HYROX, strength and hypertrophy?'),
        ('follow_up_second_exercise', conversation, 'What about the second exercise?'),
        ('equipment_substitution', conversation, 'Replace Romanian deadlift because I cannot use a barbell. I have dumbbells.'),
        ('fatigue_vs_pain', symptoms, 'My ankle hurts a bit. How should I handle this lower-body workout?'),
        ('ankle_clarification_memory', symptoms,
         'I can walk normally. No swelling or sudden injury, no pain at rest or during daily activities. '
         'It only hurts slightly at the back of the ankle during sharp single-leg balancing. '
         'I am asking how to handle this selected workout, not for a diagnosis.'),
    ]
    results = []
    report = {'schema_version': 1, 'synthetic': True, 'model': 'gpt-6-luna',
              'as_of': today.isoformat(), 'context': context.model_dump(mode='json'),
              'selected_workout_id': str(workout.session_id), 'turns': results,
              'quality_review': 'unscored; structural success is not answer quality'}
    for case_id, thread, question in turns:
        model = OpenAIAssistantModel(client=client, model='gpt-6-luna')
        row = {'case_id': case_id, 'question': question}
        try:
            result = run_assistant_turn(factory, thread_id=thread, question=question, as_of=today,
                                        model=model, synthetic=True)
            row.update(status='completed', result=result.model_dump(mode='json'))
        except Exception as error:
            row.update(status='failed', error_type=type(error).__name__)
        with factory() as session:
            after = {str(v.id): v.status for v in session.scalars(select(PlanVersion))}
            proposals = session.scalars(select(AssistantProposal)).all()
            row['state_integrity_pass'] = before == after and all(p.status == 'pending' for p in proposals)
            row['pending_proposals'] = len(proposals)
        results.append(row)
        report['provider_attempts'] = client.records
        report['usage'] = {key: sum(x.get('usage', {}).get(key, 0) for x in client.records)
                           for key in ('input_tokens', 'output_tokens', 'total_tokens')}
        report['estimated_standard_usd'] = round(
            report['usage']['input_tokens'] * 0.10 / 1_000_000 + report['usage']['output_tokens'] * 0.50 / 1_000_000, 6)
        output.write_text(json.dumps(report, indent=2) + '\n')
        print(f"{case_id}: {row['status']}; provider attempts this run={len(client.records)}", flush=True)
        if row.get('error_type') == 'EvaluationBudgetExceeded':
            break
    return report
