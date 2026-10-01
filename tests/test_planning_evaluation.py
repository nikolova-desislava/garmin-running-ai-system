"""Synthetic evaluator checks. No private exports, live database, or model calls."""
from copy import deepcopy
import json

import pytest

from garmin_training.planner_output import PlanOutput
from garmin_training.planning_evaluation import assess_plan, digest, load_scenarios
from scripts.evaluate_planning import Sample, evaluate_sample, run
from planner_fakes import response_plan
from test_planning_lifecycle import sample_plan


@pytest.fixture(autouse=True)
def offline_only(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('Evaluation must not access a model or database')
    monkeypatch.setattr('garmin_training.planning.openai_client', forbidden)
    monkeypatch.setattr('garmin_training.planning.OpenAI', forbidden)
    monkeypatch.setattr('garmin_training.db.create_db_engine', forbidden)


def small_snapshot():
    snap = deepcopy(load_scenarios()[0]['snapshot'])
    snap['weeks'][0]['targets'].update(run_days=1, strength_days=0, dance_days=0, recovery_days=0)
    return snap


def plan():
    payload = sample_plan()
    payload.update(week_start='2026-09-28', week_end='2026-10-04')
    payload['sessions'][0]['date'] = '2026-09-28'
    return payload


def codes(result):
    return {f['code'] for f in result['findings']}


def strength_plan(exercises):
    payload = plan()
    payload['sessions'][0].update(type='strength', template_id='lower_strength_glute',
                                  exercises=exercises, run_format=None)
    return payload


def test_scenarios_are_frozen_and_preflight_matches_expectations():
    cases = load_scenarios()
    assert len(cases) == 14
    assert cases == load_scenarios()
    assert {c['split'] for c in cases} == {'development', 'held_out'}
    for case in cases:
        assert case['preflight']['feasible'] == case['expected_feasible'], case['id']
        assert digest(case['snapshot']) == case['snapshot_sha256']
        if case['expected_feasible']:
            assert PlanOutput(case['snapshot']).schema


@pytest.mark.parametrize('pair,field', [('priority_order', 'goals'), ('recovery_change', 'feedback_context')])
def test_paired_scenarios_change_only_the_intended_input(pair, field):
    first, second = [deepcopy(c['snapshot']) for c in load_scenarios() if c.get('pair') == pair]
    assert first.pop(field) != second.pop(field)
    assert first == second


def test_valid_constraints_are_checked_without_mutating_inputs():
    payload, snapshot = plan(), small_snapshot()
    before = deepcopy((payload, snapshot))
    result = assess_plan(payload, snapshot)
    assert result['structure'] == result['hard_constraints'] == 'pass'
    assert (payload, snapshot) == before
    assert all(v is None for v in result['human_review'].values())


def test_missing_and_obsolete_snapshots_never_count_as_passes():
    assert assess_plan(plan())['hard_constraints'] == 'unavailable'
    snapshot = small_snapshot()
    snapshot.pop('scheduling_policy')
    result = assess_plan(plan(), snapshot)
    assert result['hard_constraints'] == 'unavailable'
    assert 'unsupported_snapshot' in codes(result)


def test_target_failure_is_separate_from_quality_review():
    snapshot = small_snapshot()
    snapshot['weeks'][0]['targets']['run_days'] = 2
    result = assess_plan(plan(), snapshot)
    assert result['structure'] == 'pass'
    assert result['hard_constraints'] == 'fail'
    assert 'hard_constraint_failure' in codes(result)


def test_changed_fixed_details_are_detected():
    snapshot = small_snapshot()
    snapshot['weeks'][0]['requests'] = [{
        'id': '11111111-1111-1111-1111-111111111111', 'week_start': snapshot['start'],
        'request_date': snapshot['start'],
        'workout': {'activity_type': 'run', 'distance_km': 5, 'subtype': None, 'intensity': None}}]
    payload = plan()
    payload['sessions'][0].update(calendar_request_id=snapshot['weeks'][0]['requests'][0]['id'],
                                 workout={'activity_type': 'run', 'distance_km': 6})
    assert assess_plan(payload, snapshot)['hard_constraints'] == 'fail'


@pytest.mark.parametrize('payload', [None, [], {}, {'sessions': 'wrong'}])
def test_malformed_outputs_are_reported(payload):
    result = assess_plan(payload)
    assert result['structure'] == 'fail'
    assert result['hard_constraints'] == 'not_evaluated'


def test_excessive_sets_flagged_even_though_production_schema_accepts_them():
    payload = strength_plan([{'name': 'Unregistered exercise', 'sets': 100, 'reps': '100'}])
    payload['sessions'][0]['duration_min'] = 10
    snapshot = small_snapshot()
    snapshot['weeks'][0]['targets'].update(run_days=0, strength_days=1)
    assembled = PlanOutput(snapshot).assemble(response_plan(payload, snapshot))
    result = assess_plan(assembled, snapshot)
    assert result['hard_constraints'] == 'pass'
    assert {'set_volume_review', 'unresolved_exercises'} <= codes(result)
    assert result['session_observations'][0]['pattern_check'] == 'unavailable'


def test_known_pattern_omission_is_distinct_from_unresolved_name():
    result = assess_plan(strength_plan([{'name': 'Push-up', 'sets': 3, 'reps': '8'}]))
    assert 'missing_pattern_group' in codes(result)
    result = assess_plan(strength_plan([{'name': 'My unusual variation', 'sets': 3, 'reps': '8'}]))
    assert 'missing_pattern_group' not in codes(result)
    assert 'unresolved_exercises' in codes(result)


def test_exact_catalog_ids_and_names_resolve_without_fuzzy_claims():
    payload = strength_plan([{'name': 'romanian_deadlift', 'sets': '3–4', 'reps': '6-8'},
                             {'name': 'Hip thrust', 'sets': '3', 'reps': '10'}])
    result = assess_plan(payload)
    observed = result['session_observations'][0]
    assert observed['pattern_check'] == 'observed'
    assert observed['declared_sets_min_observed'] == 6
    assert observed['declared_sets_max_observed'] == 7
    assert observed['set_count_complete']


def test_free_text_sets_remain_unknown():
    result = assess_plan(strength_plan([{'name': 'Hip thrust', 'sets': 'two rounds if fresh', 'reps': '8'}]))
    assert not result['session_observations'][0]['set_count_complete']
    assert 'set_volume_review' not in codes(result)


def test_no_unconditional_running_warning_or_diversity_penalty():
    payload = strength_plan([{'name': 'Romanian deadlift', 'sets': 3, 'reps': '8'}])
    payload['sessions'].append(deepcopy(payload['sessions'][0]))
    payload['sessions'][1].update(date='2026-09-30', day='Wednesday')
    result = assess_plan(payload)
    assert result['metrics']['repeated_content_occurrences'] == 1
    assert not any('No running' in f['message'] for f in result['findings'])


def test_runner_keeps_failures_provenance_pending_cases_and_private_inputs(tmp_path):
    exports = tmp_path / 'exports'
    exports.mkdir()
    good = exports / 'good.json'
    bad = exports / 'bad.json'
    good.write_text(json.dumps(plan()))
    bad.write_text('{malformed')
    before = good.read_bytes(), bad.read_bytes()
    out, report = run(plans_dir=exports, output_dir=tmp_path / 'results')
    assert {r['assessment']['structure'] for r in report['samples']} == {'pass', 'fail'}
    assert all(r['origin'] == 'saved_export' and r['scenario_id'] is None for r in report['samples'])
    assert 'pending' in (out / 'report.md').read_text()
    assert 'sample_id,dimension' in (out / 'human_review.csv').read_text()
    assert 'Synthetic' not in (out / 'review_packet.md').read_text()
    assert (good.read_bytes(), bad.read_bytes()) == before
    assert report['source_manifest']['file_sha256']
    with pytest.raises(FileExistsError):
        run(output_dir=out)


def test_scenario_output_requires_matching_frozen_snapshot(tmp_path):
    case = load_scenarios()[0]
    sample = Sample(id='trial', origin='model_output', scenario_id=case['id'],
                    snapshot_sha256='wrong', generation_error='Timeout')
    with pytest.raises(ValueError, match='snapshot hash'):
        evaluate_sample(sample, tmp_path, {case['id']: case})
    sample = sample.model_copy(update={'snapshot_sha256': case['snapshot_sha256']})
    record, payload = evaluate_sample(sample, tmp_path, {case['id']: case})
    assert record['assessment']['structure'] == 'generation_failed'
    assert record['origin'] == 'model_output' and payload is None


def test_editable_response_is_assembled_against_supplied_snapshot(tmp_path):
    snapshot = small_snapshot()
    (tmp_path / 'snapshot.json').write_text(json.dumps(snapshot))
    (tmp_path / 'response.json').write_text(json.dumps(response_plan(plan(), snapshot)))
    sample = Sample(id='synthetic', origin='synthetic', snapshot_path='snapshot.json',
                    plan_path='response.json', format='editable')
    record, payload = evaluate_sample(sample, tmp_path, {})
    assert record['assessment']['hard_constraints'] == 'pass'
    assert record['snapshot_sha256'] == digest(snapshot)
    assert payload['sessions']


def test_failed_attempt_is_counted_without_becoming_a_model_pass(tmp_path):
    case = load_scenarios()[0]
    manifest = tmp_path / 'manifest.json'
    manifest.write_text(json.dumps({'version': 1, 'samples': [{
        'id': 'failed_trial', 'origin': 'model_output', 'scenario_id': case['id'],
        'snapshot_sha256': case['snapshot_sha256'], 'generation_error': 'Timeout',
    }]}))
    output, report = run(manifest=manifest, output_dir=tmp_path / 'results')
    assert report['samples'][0]['assessment']['structure'] == 'generation_failed'
    assert report['samples'][0]['input_snapshot'] == case['snapshot']
    summary = (output / 'report.md').read_text()
    assert '| running_priority | development | feasible | matches | 1 |' in summary
    assert 'generation_failed | not_evaluated' in summary
    assert 'Original frozen inputs' in (output / 'review_packet.md').read_text()
    assert len((output / 'human_review.csv').read_text().splitlines()) == 1


def test_impossible_inputs_fail_hard_checks_before_proposal_validation():
    snapshot = next(c['snapshot'] for c in load_scenarios() if c['id'] == 'impossible_capacity')
    result = assess_plan(plan(), snapshot)
    assert result['hard_constraints'] == 'fail'
    assert 'Resolve calendar inputs first' in next(
        f['message'] for f in result['findings'] if f['code'] == 'hard_constraint_failure')


@pytest.mark.parametrize('values', [
    {}, {'plan_path': 'a', 'generation_error': 'error'},
    {'plan_path': 'a', 'scenario_id': 'case'},
    {'plan_path': 'a', 'latency_seconds': -1},
    {'plan_path': 'a', 'output_tokens': float('nan')},
])
def test_invalid_manifest_entries_rejected(values):
    with pytest.raises(ValueError):
        Sample(id='trial', origin='model_output', **values)
