"""Checked synthetic responses in the editable model contract."""
from copy import deepcopy
from datetime import date, timedelta
import json
from types import SimpleNamespace
from jsonschema import Draft202012Validator
from garmin_training.planner_output import PlanOutput, SUMMARIES
from garmin_training.planning_inputs import TYPE_CATEGORY


def workout(item):
    category = TYPE_CATEGORY[item['type']]
    details = item.get('workout') or {}
    result = {k: deepcopy(item[k]) for k in ('template_id', 'duration_min', 'intensity',
                                           'lower_body_load', 'run_format', 'purpose', 'fallback')}
    result['activity_type'] = category
    result['exercises'] = [{k: x.get(k) for k in ('name', 'sets', 'reps', 'duration', 'distance', 'rest', 'notes')}
                           for x in item['exercises']]
    if category in {'run', 'strength'}:
        result['subtype'] = details.get('subtype')
    if category == 'run':
        result['distance_km'] = details.get('distance_km')
    if category == 'other':
        result['description'] = details.get('description', item['session'])
    else:
        result['session'] = item['session']
    return result


def response_plan(payload, snapshot):
    contract = PlanOutput(snapshot)
    result = {k: payload[k] for k in ('focus', 'main_risk', 'rationale')}
    result.update({key: {field: payload.get(key, {}).get(field, 'Synthetic summary') for field in fields}
                   for key, fields in SUMMARIES.items()})
    result.update(requested={}, target_sessions={key: [] for key in contract.target_groups}, sessions=[])
    consumed = set()
    for slot, binding in contract.requested.items():
        request = binding['request']
        index, item = next((i, x) for i, x in enumerate(payload['sessions'])
                           if x.get('calendar_request_id') == request['id'])
        fixed = {k: v for k, v in request['workout'].items() if v is not None}
        result['requested'][slot] = {k: v for k, v in workout(item).items() if k not in fixed}
        consumed.add(index)
    def matches(item, old):
        return item.get('source_session_id') == old['source_session_id'] or all(
            item.get(k) == old.get(k) for k in ('date', 'type', 'template_id'))
    for index, item in enumerate(payload['sessions']):
        if index in consumed or any(matches(item, old) for old in contract.protected):
            continue
        slot = next((key for key, old in contract.optional.items() if matches(item, old)), 'new')
        group = next((key for key, group in contract.target_groups.items()
                      if group['category'] == TYPE_CATEGORY[item['type']]
                      and group['week_start'] <= item['date'] <=
                      (date.fromisoformat(group['week_start']) + timedelta(days=6)).isoformat()), None)
        destination = result['target_sessions'][group] if group else result['sessions']
        destination.append({'slot': slot, 'date': item['date'], 'workout': workout(item)})
    return result


class FakeResponses:
    def __init__(self, outputs, *, invalid=False):
        self.outputs = iter(outputs)
        self.calls = []
        self.invalid = invalid

    def create(self, **kwargs):
        from garmin_training.planning import extract_plan_json
        self.calls.append(kwargs)
        snapshot = json.loads(kwargs['input'].split('Authoritative planning snapshot (JSON):\n')[1].split('\n')[0])
        value = next(self.outputs)
        payload = value(snapshot) if callable(value) else response_plan(extract_plan_json(value), snapshot)
        if not self.invalid:
            Draft202012Validator(kwargs['text']['format']['schema']).validate(payload)
        return SimpleNamespace(status='completed', output_text=json.dumps(payload))
