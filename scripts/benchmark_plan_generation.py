"""Compare committed dual-output generation with current generation; no DB writes.

Uses a frozen private snapshot, the same current data context/model, alternating
AB/BA requests, default reasoning, no retries, and a 16,000 output-token cap.
"""
import argparse
from copy import deepcopy
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
from sqlalchemy import create_engine
from garmin_training import planning
from garmin_training.planner_output import PlanOutput
from garmin_training.planning_inputs import validate_proposal
from garmin_training.plan_rendering import render_plan_markdown


def capture(module, snapshot, context):
    request = {}
    class Captured(BaseException):
        pass
    def create(**kwargs):
        request.update(kwargs)
        raise Captured()
    engine = create_engine('sqlite:///:memory:')
    try:
        with (patch('garmin_training.db.create_db_engine', return_value=engine),
              patch('garmin_training.planning_inputs.load_input_snapshot', return_value=deepcopy(snapshot)),
              patch('garmin_training.planning_inputs.check_input_feasibility'),
              patch.object(module, 'openai_client', return_value=SimpleNamespace(responses=SimpleNamespace(create=create))),
              patch.object(module, 'load_planning_context', return_value=context[0]),
              patch.object(module, 'format_workout_menu', return_value=context[1]),
              patch.object(module, 'format_exercise_selection_guide', return_value=context[2])):
            try:
                module.generate_training_plan(week_start=date.fromisoformat(snapshot['start']))
            except Captured:
                return request
    finally:
        engine.dispose()
    raise RuntimeError('Did not reach API boundary')


def run(snapshot_path, pairs, baseline_ref):
    load_dotenv('.env')
    commit = subprocess.check_output(['git', 'rev-parse', '--verify', baseline_ref + '^{commit}'], text=True).strip()
    source = subprocess.check_output(['git', 'show', f'{commit}:garmin_training/planning.py'], text=True)
    baseline = ModuleType('benchmark_baseline')
    sys.modules[baseline.__name__] = baseline
    exec(compile(source, 'baseline_planning.py', 'exec'), baseline.__dict__)
    snapshot = json.loads(snapshot_path.read_text())
    started = perf_counter()
    context = (planning.load_planning_context(), planning.format_workout_menu(), planning.format_exercise_selection_guide())
    context_seconds = perf_counter() - started
    requests, preparation = {}, {}
    for name, module in [('baseline', baseline), ('current', planning)]:
        started = perf_counter()
        requests[name] = capture(module, snapshot, context)
        preparation[name] = perf_counter() - started
    assert requests['baseline']['model'] == requests['current']['model']
    directory = Path('artifacts/benchmarks') / datetime.now(timezone.utc).strftime('planner_speed_%Y%m%dT%H%M%SZ')
    directory.mkdir(parents=True, mode=0o700)
    report = {'baseline_commit': commit, 'model': requests['current']['model'], 'snapshot_as_of': snapshot['as_of'],
              'context_seconds': context_seconds, 'preparation_seconds': preparation, 'runs': [],
              'method': 'AB/BA, same frozen snapshot/data/model, original prompt per version, default reasoning, '
                        'no retries, 180s timeout, 16000 output tokens max. No application database access.',
              'source_sha256': {name: hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in
                                ('garmin_training/planning.py', 'garmin_training/planner_output.py', 'garmin_training/plan_rendering.py')}}
    (directory / 'requests.json').write_text(json.dumps(requests, indent=2))
    (directory / 'snapshot.json').write_text(json.dumps(snapshot, indent=2))
    client = planning.openai_client().with_options(max_retries=0, timeout=180)
    contract = PlanOutput(snapshot)
    print(f'Private evidence: {directory}', flush=True)
    try:
        for pair in range(pairs):
            for name in (['baseline', 'current'] if pair % 2 == 0 else ['current', 'baseline']):
                print(f'Starting pair {pair + 1}/{pairs}: {name}', flush=True)
                started = perf_counter()
                response = client.responses.create(**requests[name], max_output_tokens=16000)
                row = {'pair': pair + 1, 'variant': name, 'api_seconds': perf_counter() - started,
                       'status': response.status, 'model': response.model, 'service_tier': response.service_tier,
                       'usage': response.usage.model_dump(), 'valid': False}
                stem = f'{pair + 1}_{name}'
                (directory / f'{stem}_response.txt').write_text(response.output_text)
                try:
                    if response.status != 'completed':
                        raise ValueError('Response did not complete')
                    payload = planning.extract_plan_json(response.output_text)
                    if name == 'current':
                        payload = contract.assemble(payload)
                    else:
                        baseline.validate_plan_json_content(payload)
                        validate_proposal(payload, deepcopy(snapshot))
                    markdown = render_plan_markdown(payload)
                    row.update(valid=True, ready_seconds=perf_counter() - started, sessions=len(payload['sessions']))
                    (directory / f'{stem}_assembled.json').write_text(json.dumps(payload, indent=2))
                    (directory / f'{stem}.md').write_text(markdown)
                except (ValueError, TypeError, KeyError) as error:
                    row['validation_error'] = str(error)
                row['total_seconds'] = perf_counter() - started
                report['runs'].append(row)
                (directory / 'results.json').write_text(json.dumps(report, indent=2))
                print(json.dumps(row), flush=True)
    except Exception as error:
        report['interruption'] = {'type': type(error).__name__, 'code': getattr(error, 'code', None)}
        raise
    finally:
        client.close()
        (directory / 'results.json').write_text(json.dumps(report, indent=2))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--pairs', type=int, choices=[1, 2, 3], default=2)
    parser.add_argument('--baseline-ref', default='42e1d17')
    args = parser.parse_args()
    run(args.snapshot, args.pairs, args.baseline_ref)
