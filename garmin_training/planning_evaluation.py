"""Offline evaluation of saved prescriptions; never used by production planning.

Hard checks reuse the existing validator on copies. Quality findings are review
heuristics, not physiological limits. Missing inputs are never scored as passes.
"""
from collections import Counter
from copy import deepcopy
from datetime import date, timedelta
import hashlib
import json
import math
from pathlib import Path
import re
from uuid import NAMESPACE_URL, uuid5

import yaml

from garmin_training.calendar_requests import StoredCalendarWorkoutRequest
from garmin_training.planning_domain import Goal
from garmin_training.planning_inputs import check_input_feasibility, snapshot_week_input, validate_proposal
from garmin_training.planning import validate_plan_json_content
from garmin_training.scheduling_policy import POLICY_VERSION, scheduling_advisories
from garmin_training.weekly_targets import WeeklyTargets
from garmin_training.weekly_validation import validate_week
from garmin_training.workout_library import load_exercise_catalog, load_exercise_composition_rules


EVALUATOR_VERSION = 'workout-quality-baseline-v1'
ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / 'evaluations/planning/scenarios.yaml'
REVIEW_DIMENSIONS = (
    'goal_alignment', 'prescription_quality', 'recovery_tradeoffs',
    'diversity_and_continuity', 'explanation_grounding', 'practical_usefulness',
)
# Auditable translations of selected catalog rules, not a new planner policy.
# Optional patterns are deliberately omitted. Unknown names make this inconclusive.
PATTERN_GROUPS = {
    'lower_strength_glute': [
        {'bilateral_squat', 'hinge', 'unilateral_lower'},
        {'hip_extension', 'hinge', 'unilateral_lower', 'glute_isolation'},
    ],
    'full_body_hyrox_strength': [
        {'bilateral_squat', 'hinge', 'unilateral_lower', 'hip_extension'},
        {'upper_push', 'upper_pull'},
        {'trunk_control', 'carry', 'hyrox_lower_station', 'hyrox_erg'},
    ],
    'upper_core_prehab': [
        {'upper_push', 'upper_pull'}, {'trunk_control', 'carry'}, {'lower_limb_prehab'},
    ],
}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _id(key):
    return str(uuid5(NAMESPACE_URL, f'runsage-evaluation-v1/{key}'))


def _fixture_session(day, kind, fixed=False):
    """Synthetic historical input, never a claimed model-generated output."""
    running = kind == 'run'
    return {
        'date': day, 'day': date.fromisoformat(day).strftime('%A'),
        'source_session_id': _id(f'accepted/{day}/{kind}'),
        'calendar_request_id': None, 'scheduled_time': None, 'is_fixed': fixed,
        'session': f'Synthetic {kind}', 'type': kind,
        'template_id': 'easy_run' if running else 'upper_core_prehab',
        'intensity': 'easy', 'duration_min': 30, 'lower_body_load': 'low',
        'workout': {'activity_type': kind},
        'exercises': [] if running else [{'name': 'Push-up', 'sets': 2, 'reps': '8'}],
        'run_format': '30 minutes easy' if running else None,
        'purpose': 'Synthetic protected prescription', 'fallback': 'Shorten if needed',
    }


def load_scenarios(path=SCENARIOS):
    """Expand compact synthetic cases into frozen native planning snapshots."""
    data = yaml.safe_load(Path(path).read_text())
    if data['version'] != 1:
        raise ValueError('Unsupported scenario version')
    monday = date.fromisoformat(data['week_start'])
    cases = []
    seen = set()
    for spec in data['scenarios']:
        identity = spec['id']
        if identity in seen or not re.fullmatch(r'[a-z0-9_]+', identity):
            raise ValueError(f'Invalid or duplicate scenario ID: {identity}')
        seen.add(identity)
        day = lambda offset: (monday + timedelta(days=offset)).isoformat()
        targets = WeeklyTargets(week_start=monday, **spec['targets']).model_dump(mode='json')
        goals = [Goal(id=_id(f'goal/{focus}'), title=focus, focus_key=focus,
                      intent='improve', priority=i + 1,
                      deadline=spec.get('deadline') if i == 0 else None).model_dump(mode='json')
                 for i, focus in enumerate(spec['goals'])]
        requests = [StoredCalendarWorkoutRequest(
            id=_id(f'{identity}/request/{i}'), week_start=monday,
            request_date=day(r['day']), workout=r['workout']).model_dump(mode='json')
            for i, r in enumerate(spec.get('requests', []))]
        accepted, performed = [], []
        for item in spec.get('accepted', []):
            prescription = _fixture_session(day(item['day']), item['kind'], item.get('fixed', False))
            accepted.append({'prescription': prescription, 'outcome': item.get('outcome')})
            if item.get('outcome') == 'completed':
                performed.append({'outcome_id': _id(f'{identity}/outcome/{item["day"]}'),
                                  'performed_date': prescription['date'], 'category': item['kind']})
        snapshot = {
            'schema_version': 2, 'counting_policy': 'weekly-day-counts-v1',
            'scheduling_policy': POLICY_VERSION, 'start': day(0), 'end': day(6),
            'as_of': day(spec.get('as_of_day', 0)), 'goals': goals,
            'feedback_context': spec.get('feedback', 'No recorded training history. Do not invent actual metrics.'),
            'base_version_id': _id(f'{identity}/base') if accepted else None,
            'accepted_sessions': accepted, 'manual_removed': [],
            'weeks': [{'targets': targets, 'requests': requests, 'performed': performed,
                       'completed_requests': [], 'day_policy': {
                           'unavailable_dates': [day(d) for d in spec.get('unavailable_days', [])],
                           'recovery_dates': [], 'allow_multiple_sessions': True,
                           'multiple_session_dates': [],
                       }}],
        }
        preflight = validate_week(snapshot_week_input(snapshot, snapshot['weeks'][0]))
        cases.append({**spec, 'snapshot': snapshot, 'snapshot_sha256': digest(snapshot),
                      'preflight': preflight.model_dump(mode='json'),
                      'expected_feasible': spec.get('expected_feasible', True)})
    return cases


def _normalized(value):
    return re.sub(r'[^a-z0-9]+', ' ', str(value).casefold()).strip()


def _set_range(value):
    """Parse only explicit integer counts/ranges; never guess from instructions."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (float, int)):
        return (int(value), int(value)) if math.isfinite(value) and value >= 0 and int(value) == value else None
    match = re.fullmatch(r'(\d+)(?:\s*[-–]\s*(\d+))?', str(value).strip())
    if match:
        low, high = int(match[1]), int(match[2] or match[1])
        return (low, high) if low <= high else None
    return None


def assess_plan(plan, snapshot=None):
    """Return content observations, not a coaching score or acceptance decision."""
    result = {'structure': 'pass', 'hard_constraints': 'unavailable', 'findings': [],
              'metrics': {}, 'session_observations': [],
              'human_review': {key: None for key in REVIEW_DIMENSIONS}}

    def finding(code, message, session=None, level='review'):
        result['findings'].append({'code': code, 'level': level, 'session_index': session, 'message': message})

    try:
        validate_plan_json_content(deepcopy(plan))
        # Historical validation is permissive in places: guard evaluator inputs.
        for item in plan['sessions']:
            if not isinstance(item['run_format'], (str, type(None))):
                raise ValueError('run_format must be text or null')
            if not isinstance(item['exercises'], list) or any(not isinstance(x, dict) for x in item['exercises']):
                raise ValueError('exercises must be objects')
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as error:
        result['structure'] = 'fail'
        result['hard_constraints'] = 'not_evaluated'
        finding('invalid_plan', str(error), level='error')
        return result

    if snapshot is not None:
        if snapshot.get('scheduling_policy') != POLICY_VERSION or snapshot.get('schema_version') != 2:
            finding('unsupported_snapshot', 'Historical snapshot policy/schema differs; hard checks unavailable.', level='limitation')
        else:
            try:
                # The service accepts a session argument but this check is pure.
                # Reuse its Auto/unknown-outcome and complete-week semantics.
                check_input_feasibility(None, deepcopy(snapshot))
                validate_proposal(deepcopy(plan), deepcopy(snapshot))
                result['hard_constraints'] = 'pass'
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                result['hard_constraints'] = 'fail'
                finding('hard_constraint_failure', str(error), level='error')
    else:
        finding('missing_snapshot', 'No original snapshot: targets, fixed fields, goals and history cannot be verified.', level='limitation')

    catalog = load_exercise_catalog(ROOT / 'knowledge/workout_library/exercise_catalog.yaml')
    rules = load_exercise_composition_rules(ROOT / 'knowledge/workout_library/exercise_composition_rules.yaml')['session_rules']
    lookup = {}
    for exercise in catalog['exercises']:
        for name in (exercise['id'], exercise['name']):
            lookup[_normalized(name)] = exercise
    signatures = Counter()
    all_patterns = Counter()
    resolved_count = total_exercises = 0
    training_dates = Counter()
    sessions = plan['sessions']
    for index, item in enumerate(sessions):
        exercises = item['exercises']
        patterns, unresolved = set(), []
        ranges = []
        for exercise in exercises:
            total_exercises += 1
            known = lookup.get(_normalized(exercise.get('name', '')))
            if known:
                resolved_count += 1
                patterns.update(known['patterns'])
            else:
                unresolved.append(exercise.get('name'))
            ranges.append(_set_range(exercise.get('sets')))
            for key in ('sets', 'reps', 'duration', 'distance'):
                value = exercise.get(key)
                if isinstance(value, (int, float)) and (isinstance(value, bool) or not math.isfinite(value) or value <= 0):
                    finding('invalid_numeric_quantity', f'Exercise {exercise.get("name")}: invalid {key}.', index)
            if not any(exercise.get(k) is not None and str(exercise[k]).strip() for k in ('sets', 'reps', 'duration', 'distance')):
                finding('missing_exercise_dose', f'Exercise {exercise.get("name")}: no usable quantity.', index)
        all_patterns.update(patterns)
        known_ranges = [r for r in ranges if r is not None]
        minimum = sum(r[0] for r in known_ranges)
        maximum = sum(r[1] for r in known_ranges)
        complete = bool(exercises) and len(known_ranges) == len(exercises)
        groups = PATTERN_GROUPS.get(item['template_id'])
        missing = [sorted(group) for group in groups or [] if not patterns & group]
        pattern_status = 'unavailable' if groups is None or unresolved else ('review' if missing else 'observed')
        if unresolved:
            finding('unresolved_exercises', 'No exact catalog match for: ' + ', '.join(map(str, unresolved)) + '. This does not imply invalid exercises.', index, 'limitation')
        if missing and not unresolved:
            finding('missing_pattern_group', f'Catalog pattern group(s) not observed: {missing}.', index)
        cap = rules.get(item['template_id'], {}).get('set_guidance', {}).get('upper_cap')
        if cap is not None and minimum > cap:
            finding('set_volume_review', f'At least {minimum} declared sets exceed catalog review cap {cap}. Working versus warm-up sets are unknown; this is not a safety limit.', index)
        if item['type'] == 'run' and not (item['run_format'] or '').strip():
            finding('missing_run_structure', 'No run_format to review for execution details.', index)
        if item['template_id'] == 'hyrox_station_technique' and item['intensity'] == 'hard':
            finding('technique_intensity_review', 'Hard intensity conflicts with the catalog technique-session emphasis; review intent.', index)
        if item['type'] not in {'rest', 'recovery'}:
            training_dates[item['date']] += 1
            signatures[(item['template_id'], tuple(_normalized(x.get('name')) for x in exercises), item['run_format'])] += 1
        result['session_observations'].append({
            'session_index': index, 'date': item['date'], 'template_id': item['template_id'],
            'matched_patterns': sorted(patterns), 'unresolved_exercises': unresolved,
            'declared_sets_min_observed': minimum, 'declared_sets_max_observed': maximum,
            'set_count_complete': complete, 'pattern_check': pattern_status,
        })
    for message in scheduling_advisories(sessions):
        finding('spacing_review', message + ' Based on declared intensity/load, not measured fatigue.')
    result['metrics'] = {
        'sessions': len(sessions), 'template_counts': dict(Counter(s['template_id'] for s in sessions)),
        'exercise_count': total_exercises, 'exact_catalog_matches': resolved_count,
        'pattern_session_counts': dict(sorted(all_patterns.items())),
        'multiple_training_dates': sum(n > 1 for n in training_dates.values()),
        'repeated_content_occurrences': sum(n - 1 for n in signatures.values()),
    }
    result['limitations'] = [
        'Counts describe prescriptions, not actual performances.',
        'Repeated content and two-a-days are descriptive; necessity and usefulness require review.',
        'No automated goal-support, progression, duration-fit or citation-entailment score.',
        'Free-text run segments, effort, loads and equipment suitability require human review.',
        'No live stale-input, database acceptance or targeted-revision scope check is performed.',
    ]
    return result
