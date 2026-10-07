"""One small model-output boundary: generate editable work, assemble saved facts.

Database UUIDs, fixed input values and protected prescriptions never need to be
copied by the model. Stored plan JSON and lifecycle services remain unchanged.
"""
from copy import deepcopy
from datetime import date, timedelta
import json

from jsonschema import Draft202012Validator
from garmin_training.planning_inputs import WORKOUT, SUBTYPE_TEMPLATES, TYPE_CATEGORY, prescription_is_protected
from garmin_training.workout_library import load_workout_libraries
from garmin_training.scheduling_policy import planning_demand


def _object(properties):
    return {'type': 'object', 'properties': properties, 'required': list(properties),
            'additionalProperties': False}


def _enum(values):
    values = list(values)
    return {'type': ['string', 'null'] if None in values else 'string', 'enum': values}


TEXT = {'type': 'string', 'minLength': 1, 'pattern': r'\S'}
NULL_TEXT = {'anyOf': [TEXT, {'type': 'null'}]}
POSITIVE = {'type': ['number', 'null'], 'exclusiveMinimum': 0}
QUANTITY = {'anyOf': [{'type': 'number', 'exclusiveMinimum': 0}, TEXT, {'type': 'null'}]}
SUMMARIES = {
    'load_check': ('hard_lower_body_sessions', 'runs', 'strength_hyrox', 'dance', 'prehab_plyos', 'recovery_days'),
    'risk_flags': ('too_many_hard_days', 'strength_too_close_to_intervals', 'dance_load', 'weather_aqi', 'recovery'),
    'adjustments': ('if_tired', 'if_legs_sore', 'if_aqi_heat_bad', 'if_short_on_time'),
}


def _workouts(templates, fixed=None):
    fixed = fixed or {}
    branches = []
    for category, choices in templates.items():
        if fixed.get('activity_type', category) != category:
            continue
        subtypes = {'run': [None, 'easy', 'long', 'intervals', 'tempo'],
                    'strength': [None, 'upper_body', 'lower_body', 'hyrox', 'full_body']}.get(category, [None])
        for subtype in subtypes:
            if fixed.get('subtype', subtype) != subtype:
                continue
            properties = {
                'activity_type': _enum([category]),
                'template_id': _enum(sorted(choices & SUBTYPE_TEMPLATES[subtype] if subtype else choices)),
                'intensity': {'$ref': '#/$defs/intensity'}, 'duration_min': POSITIVE,
                'lower_body_load': {'$ref': '#/$defs/load'},
                'exercises': {'type': 'array', 'items': {'$ref': '#/$defs/exercise'}},
                'run_format': NULL_TEXT, 'purpose': TEXT, 'fallback': TEXT,
            }
            if category == 'strength':
                properties['exercises']['minItems'] = 1
            if category in {'run', 'strength'}:
                properties['subtype'] = _enum([subtype])
            if category == 'run':
                properties['distance_km'] = POSITIVE
            if category == 'other':
                properties['description'] = {**TEXT, 'maxLength': 200}
            else:
                properties['session'] = TEXT
            if category == 'recovery':
                properties.update(intensity=_enum(['very_easy', 'easy']), duration_min={'type': 'null'},
                                  run_format={'type': 'null'})
                properties['exercises']['maxItems'] = 0
            branches.append(_object({k: v for k, v in properties.items() if k not in fixed}))
    return {'anyOf': branches}


def _scheduled_sessions(days, optional, removed, definitions, categories=None):
    """Expose deletion restrictions to structured generation, not only validation.

    Fixed requests use their separate binding. An existing accepted session may
    remain on a blocked date only with its own reference and unchanged type.
    """
    categories = ('run', 'strength', 'dance', 'recovery', 'other') if categories is None else categories
    slots = ['new', *optional]
    if not days or not categories:
        return {'type': 'null'}
    blocked = {(item['date'], item['category']) for item in removed if item['date'] in days}
    if not blocked and len(categories) == 5:
        return _object({'slot': _enum(slots), 'date': _enum(days),
                        'workout': {'$ref': '#/$defs/workout'}})
    branches = []
    for category in categories:
        workouts = [workout for workout in definitions['workout']['anyOf']
                    if workout['properties']['activity_type']['enum'] == [category]]
        name = f'scheduled_{category}'
        definitions[name] = {'anyOf': workouts}
        allowed = [day for day in days if (day, category) not in blocked]
        if allowed:
            branches.append(_object({'slot': _enum(slots), 'date': _enum(allowed),
                                     'workout': {'$ref': f'#/$defs/{name}'}}))
        for slot, item in optional.items():
            if TYPE_CATEGORY[item['type']] != category or (item['date'], category) not in blocked:
                continue
            retained = []
            for workout in workouts:
                props = workout['properties']
                kind = {'other': 'mixed', 'recovery': 'rest'}.get(category, category)
                if category == 'strength' and props['subtype']['enum'] == ['hyrox']:
                    kind = 'hyrox'
                if kind == item['type']:
                    retained.append(workout)
            if retained:
                branches.append(_object({'slot': _enum([slot]), 'date': _enum([item['date']]),
                                         'workout': {'anyOf': retained}}))
    # Every category/date can be blocked; keep the schema valid with an empty array.
    return {'anyOf': branches} if branches else {'type': 'null'}


class PlanOutput:
    """Build one strict response schema and use that same schema to assemble it."""

    def __init__(self, snapshot):
        self.snapshot = deepcopy(snapshot)
        snapshot = self.snapshot
        self.demand = planning_demand(snapshot)
        requests = {r['id']: r for w in snapshot['weeks'] for r in w['requests']}
        outlook = snapshot.get('running_outlook') or {}
        self.outlook_sessions = deepcopy(outlook.get('actionable_sessions', []))
        self.protected, editable = list(self.outlook_sessions), {}
        for record in snapshot['accepted_sessions']:
            item = record['prescription']
            if prescription_is_protected(record, requests) or (
                item['date'] < snapshot['as_of'] and record['outcome'] != 'skipped'
            ):
                self.protected.append(deepcopy(item))
            elif record['outcome'] != 'skipped' and item['date'] >= snapshot['as_of']:
                editable[item['source_session_id']] = item
        covered = {item.get('calendar_request_id') for item in self.protected}
        self.requested = {}
        for request in requests.values():
            if request['id'] in covered:
                continue
            sources = [item for item in editable.values() if item.get('calendar_request_id') == request['id']]
            if len(sources) > 1:
                raise ValueError(f"Multiple accepted workouts link to the request on {request['request_date']}")
            source = sources[0] if sources else None
            self.requested[f'request_{len(self.requested) + 1}'] = {'request': request, 'source': source}
            if source:
                editable.pop(source['source_session_id'])
        self.optional = {f'accepted_{i + 1}': item for i, item in enumerate(editable.values())
                         if not item.get('calendar_request_id')}
        libraries = load_workout_libraries()
        templates = {
            'run': {x['id'] for x in libraries['running_workouts']['workouts']} | {'completed_run'},
            'strength': {x['id'] for x in libraries['strength_hyrox_workouts']['session_templates']},
            'dance': {'dance', 'pole_dance'}, 'recovery': {'rest'}, 'other': {'custom', 'mobility', 'prehab'},
        }
        exercise = {'name': TEXT, **{k: QUANTITY for k in ('sets', 'reps', 'duration', 'distance')},
                    'rest': NULL_TEXT, 'notes': NULL_TEXT}
        definitions = {
            'exercise': {'anyOf': [_object({**exercise, key: {'anyOf': QUANTITY['anyOf'][:2]}})
                                   for key in ('sets', 'reps', 'duration', 'distance')]},
            'intensity': _enum(['very_easy', 'easy', 'moderate', 'hard', 'variable']),
            'load': _enum(['none', 'low', 'low_to_medium', 'medium', 'medium_to_high', 'high']),
            'workout': _workouts(templates),
        }
        requested = {}
        for key, binding in self.requested.items():
            fixed = {k: v for k, v in binding['request']['workout'].items() if v is not None}
            definitions[key] = _workouts(templates, fixed)
            requested[key] = {'$ref': f'#/$defs/{key}'}
        start = max(date.fromisoformat(snapshot['start']), date.fromisoformat(snapshot['as_of']))
        end = date.fromisoformat(snapshot['end'])
        days = [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]
        # Numeric targets own exact-size category arrays. Auto work cannot use
        # these categories, so it cannot silently add a fourth strength day.
        self.target_groups = {}
        targeted, automatic = {}, []
        for index, week in enumerate(self.demand, 1):
            week_end = (date.fromisoformat(week['week_start']) + timedelta(days=6)).isoformat()
            week_days = [day for day in days if week['week_start'] <= day <= week_end]
            auto_categories = ['other']
            for category, count in week['remaining_days'].items():
                if count is None:
                    auto_categories.append(category)
                    continue
                key = f'week_{index}_{category}'
                self.target_groups[key] = {'week_start': week['week_start'], 'category': category, 'count': count}
                item = _scheduled_sessions(week_days, self.optional, snapshot['manual_removed'], definitions, [category])
                if count and item == {'type': 'null'}:
                    raise ValueError(f"Cannot schedule {count} remaining {category} days in the week of {week['week_start']}.")
                targeted[key] = {'type': 'array', 'items': item, 'minItems': count, 'maxItems': count}
            item = _scheduled_sessions(week_days, self.optional, snapshot['manual_removed'], definitions, auto_categories)
            if item != {'type': 'null'}:
                automatic.append(item)
        session = ({'anyOf': automatic} if len(automatic) > 1 else automatic[0]) if automatic else {'type': 'null'}
        self.schema = _object({
            'focus': TEXT, 'main_risk': TEXT, 'requested': _object(requested),
            'target_sessions': _object(targeted),
            'sessions': {'type': 'array', 'items': session,
                         **({'maxItems': 0} if session == {'type': 'null'} else {})},
            **{key: _object({field: TEXT for field in fields}) for key, fields in SUMMARIES.items()},
            'rationale': TEXT,
        })
        self.schema['$defs'] = definitions

    @property
    def response_format(self):
        return {'type': 'json_schema', 'name': 'training_plan', 'strict': True, 'schema': self.schema}

    def context(self):
        planner_snapshot = deepcopy(self.snapshot)
        planner_snapshot['goals'] = [
            goal for goal in self.snapshot.get('goals', []) if goal.get('status') == 'active'
        ]
        return ('Authoritative planning snapshot (JSON):\n' + json.dumps(planner_snapshot) + '\n'
                'Only active structured goals are included as planning priorities; paused goals remain stored in the snapshot for history and stale detection.\n'
                'Remaining scheduling demand after fixed inputs and facts (JSON):\n' + json.dumps(self.demand) + '\n'
                'Fixed request bindings and editable accepted references (JSON):\n' + json.dumps({'requested': self.requested, 'optional': self.optional}) + '\n'
                'Construct a COMPLETE weekly schedule. Weekly targets REQUIRE you to create and schedule '
                'sessions even when there are no calendar requests. Choose their dates within the schema. '
                'Fill target_sessions arrays with EXACTLY their required category counts, on distinct dates per category. '
                'These are the remaining counts AFTER fixed requests and performed/protected work, not the total weekly counts. '
                'The sessions array is ONLY for Auto categories and appropriate supporting other work; '
                'never duplicate target_sessions, fixed requests or protected work there. '
                'Fill every requested slot once, with only the editable fields in its schema. Python supplies '
                'its fixed date, details and identity. Optional accepted slots may appear at most once; use '
                'slot=new to satisfy remaining demand or propose appropriate Auto work. Python copies protected/past prescriptions unchanged: '
                'do not output them again. Actionable outlook sessions, including running and Strength/HYROX, '
                'are also copied unchanged; '
                'do not output or replace them. completed_requests are facts, not future workouts. '
                'Dates and numeric weekly targets override legacy notes. Count distinct dates, HYROX as strength. '
                'Explicit counts are exact, null means Auto. Account for actual completion dates. '
                'Do not invent past training, times, or completion, or restore manually removed workouts. '
                'manual_removed blocks that activity category on that date, not the entire week; '
                'satisfy targets using other permitted dates. Resetting generated work preserves these explicit deletions. '
                'Schedule up to TWO training sessions per date including fixed work, with different activity categories. '
                'Never generate two runs or two strength/HYROX sessions on the same date. '
                'Preserve fixed/protected dates with more than two workouts but add no training to those dates. '
                'Prefer dance + strength, dance + run, easy run + strength, or supporting mobility + training. '
                'Hard run + hard HYROX and competing demanding lower-body sessions are discouraged, not universal hard prohibitions. '
                'Rest/Recovery excludes training; gentle walking belongs in its explanation. '
                'Run distance is total distance including warm-up/cool-down. Summaries describe the full week.')

    @staticmethod
    def _session(values, day, request=None, source=None):
        values = deepcopy(values)
        values.update({k: v for k, v in (request or {}).get('workout', {}).items() if v is not None})
        category = values.pop('activity_type')
        details = {'activity_type': category}
        for key in ('subtype', 'distance_km', 'description'):
            if key in values:
                details[key] = values.pop(key)
        if category != 'recovery':
            details['intensity'] = values['intensity']
        if category in {'strength', 'dance', 'other'}:
            details['duration_min'] = values['duration_min']
        details = WORKOUT.validate_python(details).model_dump(mode='json')
        name = details['description'] if category == 'other' else values.pop('session')
        if category != 'other' and request and request.get('recurring_name'):
            name = request['recurring_name']
        kind = {'other': 'mixed', 'recovery': 'rest'}.get(category, category)
        if category == 'strength' and details.get('subtype') == 'hyrox':
            kind = 'hyrox'
        return {**values, 'session': name, 'date': day, 'day': date.fromisoformat(day).strftime('%A'),
                'type': kind, 'workout': details, 'scheduled_time': source.get('scheduled_time') if source else None,
                'source_session_id': source['source_session_id'] if source else None,
                'calendar_request_id': request['id'] if request else None,
                'is_fixed': bool(source and source.get('is_fixed'))}

    def assemble(self, response):
        from garmin_training.planning import validate_plan_json_content
        from garmin_training.planning_inputs import validate_proposal
        error = next(Draft202012Validator(self.schema).iter_errors(response), None)
        if error:
            path = '.'.join(str(p) for p in error.absolute_path) or 'response'
            raise ValueError(f'Model output at {path} violates the {error.validator} contract; no proposal saved')
        sessions = deepcopy(self.protected)
        for slot, binding in self.requested.items():
            request = binding['request']
            sessions.append(self._session(response['requested'][slot], request['request_date'], request, binding['source']))
        seen = set()
        generated = [item for group in response['target_sessions'].values() for item in group] + response['sessions']
        for item in generated:
            slot = item['slot']
            if slot != 'new' and slot in seen:
                raise ValueError(f'Repeated accepted workout {slot}; no proposal saved')
            seen.add(slot)
            sessions.append(self._session(item['workout'], item['date'], source=self.optional.get(slot)))
        plan = {k: deepcopy(v) for k, v in response.items() if k not in {'requested', 'target_sessions', 'sessions'}}
        plan.update(week_start=self.snapshot['start'], week_end=self.snapshot['end'], sessions=sessions)
        validate_plan_json_content(plan)
        validate_proposal(plan, self.snapshot)
        return plan


class TargetedOutput:
    """A single editable prescription; Python owns the remainder of the week."""

    def __init__(self, snapshot, current_plan, session_id):
        from garmin_training.planning_inputs import validate_revision_scope
        self.snapshot = deepcopy(snapshot)
        self.current_plan = deepcopy(current_plan)
        self.scope = {'session_id': str(session_id)}
        records = {r['prescription']['source_session_id']: r for r in snapshot['accepted_sessions']}
        record = records.get(str(session_id))
        if record is None:
            raise ValueError('Select a session in the current accepted week.')
        self.source = deepcopy(record['prescription'])
        requests = {r['id']: r for w in snapshot['weeks'] for r in w['requests']}
        self.request = requests.get(self.source.get('calendar_request_id'))
        if (record['outcome'] in {'completed', 'modified', 'skipped'} or
                self.source['date'] < snapshot['as_of'] or prescription_is_protected(record, requests)):
            raise ValueError('This session is past, recorded or manually protected. Use feedback or the manual editor instead.')
        contract = PlanOutput(snapshot)
        binding = next((key for key, value in contract.requested.items()
                        if value['request']['id'] == (self.request or {}).get('id')), 'workout')
        self.schema = _object({'workout': {'$ref': f'#/$defs/{binding}'}, 'rationale': TEXT})
        self.schema['$defs'] = contract.schema['$defs']
        # Normalize the unchanged base to explicit accepted identities.
        self.current_plan['sessions'] = [deepcopy(r['prescription']) for r in snapshot['accepted_sessions']]
        validate_revision_scope(self.current_plan, snapshot, self.scope)

    @property
    def response_format(self):
        return {'type': 'json_schema', 'name': 'targeted_session_revision', 'strict': True, 'schema': self.schema}

    def context(self):
        surrounding = [{k: r['prescription'].get(k) for k in ('date', 'session', 'type', 'intensity', 'lower_body_load')}
                       for r in self.snapshot['accepted_sessions']
                       if r['prescription']['source_session_id'] != self.scope['session_id']]
        return json.dumps({'selected_session': self.source, 'fixed_input': self.request,
                           'surrounding_schedule': surrounding,
                           'weekly_targets': [w['targets'] for w in self.snapshot['weeks']],
                           'goals': [g for g in self.snapshot.get('goals', []) if g['status'] == 'active'],
                           'recent_feedback': self.snapshot.get('feedback_context', ''),
                           'planning_profile': self.snapshot.get('planning_profile')})

    def assemble(self, response):
        from garmin_training.planning import validate_plan_json_content
        from garmin_training.planning_inputs import validate_proposal, validate_revision_scope
        error = next(Draft202012Validator(self.schema).iter_errors(response), None)
        if error:
            raise ValueError(f'Targeted model output violates the {error.validator} contract; no draft saved')
        item = PlanOutput._session(response['workout'], self.source['date'], self.request, self.source)
        payload = deepcopy(self.current_plan)
        payload['sessions'] = [item if p['source_session_id'] == self.scope['session_id'] else p for p in payload['sessions']]
        payload.update(rationale=response['rationale'], load_check={}, risk_flags={}, adjustments={})
        validate_plan_json_content(payload)
        validate_revision_scope(payload, self.snapshot, self.scope)
        try:
            validate_proposal(payload, self.snapshot, revision_scope=self.scope)
        except ValueError as error:
            raise ValueError(f'Targeted revision conflicts with the week: {error}. '
                             'Change the request or weekly target explicitly, or request a compatible session change.') from error
        return payload
