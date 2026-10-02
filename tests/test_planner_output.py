"""Synthetic contract and persistence checks for fast plan generation."""
from copy import deepcopy
from datetime import date
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from jsonschema import Draft202012Validator, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from garmin_training import planning
from garmin_training.planner_output import PlanOutput
from garmin_training.plan_rendering import render_plan_markdown
from garmin_training.planning_lifecycle import create_plan_draft, accept_plan_version, discard_plan_version
from garmin_training.db.models import PlanVersion, RevisionRequest
from garmin_training.weekly_targets import WeeklyTargets, save_weekly_targets
from test_calendar_planning import engine, MONDAY
from test_planning_lifecycle import sample_plan
from planner_fakes import FakeResponses, response_plan, workout


def snapshot():
    return {'start': '2026-09-21', 'end': '2026-09-27', 'as_of': '2026-09-21',
            'accepted_sessions': [], 'manual_removed': [], 'weeks': [
                {'targets': {'week_start': '2026-09-21', 'run_days': None, 'strength_days': None,
                             'dance_days': None, 'recovery_days': None},
                 'requests': [], 'performed': [], 'completed_requests': []}]}


def validate(response, snap):
    Draft202012Validator(PlanOutput(snap).schema).validate(response)


def fake_api(monkeypatch, outputs, *, invalid=False):
    responses = FakeResponses(outputs, invalid=invalid)
    monkeypatch.setattr(planning, 'openai_client', lambda: SimpleNamespace(responses=responses))
    return responses


@pytest.mark.parametrize('category,subtype,template', [
    ('run', None, 'hyrox_compromised_run'), ('run', 'easy', 'easy_run'), ('run', 'long', 'long_run'),
    ('run', 'tempo', 'tempo_run'), ('run', 'intervals', 'intervals'),
    ('strength', None, 'upper_core_prehab'), ('strength', 'upper_body', 'upper_core_prehab'),
    ('strength', 'lower_body', 'lower_strength_glute'), ('strength', 'full_body', 'full_body_hyrox_strength'),
    ('strength', 'hyrox', 'hyrox_strength_endurance'), ('dance', None, 'dance'),
    ('other', None, 'custom'), ('recovery', None, 'rest'),
])
def test_all_categories_assemble_consistent_prescriptions(category, subtype, template):
    snap = snapshot()
    item = sample_plan()['sessions'][0]
    item.update(type={'other': 'mixed', 'recovery': 'rest'}.get(category, category), template_id=template,
                workout={'activity_type': category})
    if category in {'run', 'strength'}:
        item['workout']['subtype'] = subtype
    if category == 'strength':
        item['exercises'] = [{'name': 'Squat', 'sets': 3, 'reps': '6-8'}]
    if category == 'other':
        item['workout']['description'] = item['session'] = 'Climbing'
    if category == 'recovery':
        item.update(duration_min=None, run_format=None)
    response = response_plan(sample_plan(), snap)
    response['sessions'][0]['workout'] = workout(item)
    plan = PlanOutput(snap).assemble(response)
    planning.validate_plan_json_content(plan)
    assert plan['sessions'][0]['workout']['activity_type'] == category
    assert plan['sessions'][0]['day'] == 'Monday'
    assert all(section in render_plan_markdown(plan) for section in planning.PLAN_REQUIRED_SECTIONS)


@pytest.mark.parametrize('field,value', [
    ('template_id', None), ('template_id', 'invented'), ('template_id', 'upper_core_prehab'),
    ('subtype', 'long'), ('distance_km', -1), ('distance_km', '5'), ('duration_min', 0),
    ('source_session_id', 'invented'), ('calendar_request_id', 'invented'),
    ('workout', {'intensity': 'hard'}), ('scheduled_time', '09:00'), ('day', 'Wrongday'),
])
def test_invalid_or_duplicate_fields_rejected(field, value):
    snap = snapshot()
    response = response_plan(sample_plan(), snap)
    response['sessions'][0]['workout'][field] = value
    with pytest.raises(ValueError, match='contract'):
        PlanOutput(snap).assemble(response)


@pytest.mark.parametrize('value', [None, '', '   ', 0, -1])
def test_exercise_quantity_must_be_usable(value):
    snap = snapshot()
    response = response_plan(sample_plan(), snap)
    response['sessions'][0]['workout']['exercises'] = [{
        'name': 'Carry', 'sets': value, 'reps': None, 'distance': None, 'duration': None, 'rest': None, 'notes': None}]
    with pytest.raises(ValueError, match='contract'):
        PlanOutput(snap).assemble(response)


@pytest.mark.parametrize('field,value', [('date', '2099-01-01'), ('date', '2026-09-20'),
                                       ('slot', 'invented'), ('date', '2026-09-21T00:00:00')])
def test_invalid_dates_and_ids_rejected(field, value):
    snap = snapshot()
    response = response_plan(sample_plan(), snap)
    response['sessions'][0][field] = value
    with pytest.raises(ValueError, match='contract'):
        PlanOutput(snap).assemble(response)


def test_fixed_requests_are_required_and_ids_dates_details_come_from_python():
    snap = snapshot()
    p = sample_plan()
    for day in ('2026-09-21', '2026-09-21'):
        request = {'id': str(uuid4()), 'request_date': day,
                   'workout': {'activity_type': 'run', 'subtype': 'easy', 'distance_km': 6, 'intensity': 'easy'}}
        snap['weeks'][0]['requests'].append(request)
    p['sessions'] *= 2
    p['sessions'] = [dict(item, calendar_request_id=r['id']) for item, r in zip(p['sessions'], snap['weeks'][0]['requests'])]
    response = response_plan(p, snap)
    contract = PlanOutput(snap)
    original = deepcopy(snap)
    assert not {'date', 'calendar_request_id', 'distance_km', 'intensity', 'subtype'} & response['requested']['request_1'].keys()
    plan = contract.assemble(response)
    assert snap == original and len(plan['sessions']) == 2
    assert {i['calendar_request_id'] for i in plan['sessions']} == {r['id'] for r in snap['weeks'][0]['requests']}
    assert all(i['workout']['distance_km'] == 6 and i['intensity'] == i['workout']['intensity'] == 'easy' for i in plan['sessions'])
    response['requested'].pop('request_2')
    with pytest.raises(ValueError, match='requested'):
        contract.assemble(response)


@pytest.mark.parametrize('outcome,fixed', [('completed', False), ('modified', False), (None, True)])
def test_protected_legacy_workout_is_copied_exactly(outcome, fixed):
    snap = snapshot()
    old = sample_plan()['sessions'][0]
    old.update(source_session_id=str(uuid4()), is_fixed=fixed, scheduled_time='06:43:00')
    old['exercises'] = [{'name': 'Carry', 'distance': '40 m', 'legacy_note': 'keep exactly'}]
    snap['accepted_sessions'] = [{'prescription': old, 'outcome': outcome}]
    response = response_plan(sample_plan(), snap)
    assert response['sessions'] == []
    contract = PlanOutput(snap)
    plan = contract.assemble(response)
    assert plan['sessions'] == [old] and 'legacy_note' not in str(contract.schema)
    assert '06:43:00' in render_plan_markdown(plan)


def test_duplicate_retained_session_rejected():
    snap = snapshot()
    old = sample_plan()['sessions'][0]
    old['source_session_id'] = str(uuid4())
    snap['accepted_sessions'] = [{'prescription': old, 'outcome': None}]
    response = response_plan(sample_plan(), snap)
    response['sessions'].append(deepcopy(response['sessions'][0]))
    with pytest.raises(ValueError, match='Repeated accepted'):
        PlanOutput(snap).assemble(response)


def test_numeric_targets_still_enforced():
    snap = snapshot()
    snap['weeks'][0]['targets']['run_days'] = 0
    with pytest.raises(ValueError, match='maxItems contract'):
        PlanOutput(snap).assemble(response_plan(sample_plan(), snap))


def exact_target_week():
    from test_scheduling_workflow import workout_on
    snap = snapshot()
    snap['weeks'][0]['targets'].update(run_days=3, strength_days=3, dance_days=1, recovery_days=1)
    payload = sample_plan()
    payload['sessions'] = ([workout_on(i) for i in (0, 2, 5)] +
                           [workout_on(i, 'strength') for i in (1, 3, 4)] +
                           [workout_on(1, 'dance'), workout_on(6, 'rest')])
    return snap, payload


def test_three_runs_three_strength_dance_rest_assemble_and_keep_snapshot():
    snap, payload = exact_target_week()
    before = deepcopy(snap)
    response = response_plan(payload, snap)
    contract = PlanOutput(snap)
    plan = contract.assemble(response)
    assert len(plan['sessions']) == 8
    assert [len(response['target_sessions'][f'week_1_{kind}']) for kind in
            ('run', 'strength', 'dance', 'recovery')] == [3, 3, 1, 1]
    assert response['sessions'] == [] and snap == before
    assert 'target_sessions' not in plan  # persistence/rendering contract unchanged


def test_hyrox_uses_one_of_the_three_strength_places():
    snap, payload = exact_target_week()
    response = response_plan(payload, snap)
    item = response['target_sessions']['week_1_strength'][0]['workout']
    item.update(subtype='hyrox', template_id='hyrox_strength_endurance')
    plan = PlanOutput(snap).assemble(response)
    assert sum(item['type'] == 'hyrox' for item in plan['sessions']) == 1
    assert sum(item['type'] == 'strength' for item in plan['sessions']) == 2


@pytest.mark.parametrize('mutation', ['fourth_strength', 'missing_strength', 'strength_in_run', 'auto_escape', 'wrong_week'])
def test_explicit_category_allocation_enforced_by_response_schema(mutation):
    snap, payload = exact_target_week()
    response = response_plan(payload, snap)
    group = response['target_sessions']['week_1_strength']
    if mutation == 'fourth_strength':
        group.append(deepcopy(group[0]))
    elif mutation == 'missing_strength':
        group.pop()
    elif mutation == 'strength_in_run':
        response['target_sessions']['week_1_run'][0] = deepcopy(group[0])
    elif mutation == 'auto_escape':
        response['sessions'].append(deepcopy(group[0]))
    else:
        group[0]['date'] = '2026-09-28'
    # Rejected by the schema itself, before post-generation count validation.
    with pytest.raises(ValidationError):
        validate(response, snap)


@pytest.mark.parametrize('commitment', ['request', 'fixed', 'completed'])
def test_category_allocation_subtracts_fixed_and_factual_days(commitment):
    snap, payload = exact_target_week()
    item = payload['sessions'][3]  # Tuesday strength
    if commitment == 'request':
        item['calendar_request_id'] = str(uuid4())
        snap['weeks'][0]['requests'] = [{'id': item['calendar_request_id'], 'request_date': item['date'],
                                        'workout': {'activity_type': 'strength'}}]
    else:
        item.update(source_session_id=str(uuid4()), is_fixed=commitment == 'fixed')
        snap['accepted_sessions'] = [{'prescription': deepcopy(item),
                                      'outcome': 'completed' if commitment == 'completed' else None}]
        if commitment == 'completed':
            # Two factual workouts on one day still consume only one day of demand.
            snap['weeks'][0]['performed'] = [{'category': 'strength', 'performed_date': item['date']}] * 2
            snap['as_of'] = item['date']
            run = payload['sessions'][0]
            run['source_session_id'] = str(uuid4())
            snap['accepted_sessions'].append({'prescription': deepcopy(run), 'outcome': 'completed'})
            snap['weeks'][0]['performed'].append({'category': 'run', 'performed_date': run['date']})
            # The factual double-strength day is already full; put dance with Wednesday's run.
            payload['sessions'][6].update(date='2026-09-23', day='Wednesday')
    contract = PlanOutput(snap)
    assert contract.target_groups['week_1_strength']['count'] == 2
    assembled = contract.assemble(response_plan(payload, snap))
    assert len(assembled['sessions']) == 8
    if commitment != 'request':
        assert item in assembled['sessions']


def test_category_groups_respect_each_week_and_preserve_auto():
    from test_scheduling_workflow import workout_on
    snap = snapshot()
    snap['end'] = '2026-10-04'
    second = deepcopy(snap['weeks'][0])
    second['targets'].update(week_start='2026-09-28', run_days=0, strength_days=1)
    snap['weeks'][0]['targets']['run_days'] = 1
    snap['weeks'].append(second)
    payload = sample_plan()
    payload.update(week_end=snap['end'], sessions=[workout_on(0), workout_on(1, 'strength'),
                                                 workout_on(8, 'strength'), workout_on(9, 'dance')])
    contract = PlanOutput(snap)
    response = response_plan(payload, snap)
    assert len(response['sessions']) == 2  # week-one Auto strength; week-two Auto dance
    assert len(contract.assemble(response)['sessions']) == 4
    response['target_sessions']['week_1_run'][0]['date'] = '2026-09-28'
    with pytest.raises(ValidationError):
        validate(response, snap)


def test_schema_is_strict():
    schema = PlanOutput(snapshot()).schema
    Draft202012Validator.check_schema(schema)
    def check(node):
        if isinstance(node, dict):
            if node.get('type') == 'object':
                assert set(node['required']) == set(node['properties']) and node['additionalProperties'] is False
            for value in node.values():
                check(value)
        elif isinstance(node, list):
            for value in node:
                check(value)
    check(schema)


def test_save_export_failure_retry_discard_and_reload(engine, monkeypatch):
    fake = fake_api(monkeypatch, [json.dumps(sample_plan())])
    writer = planning.write_plan_outputs
    def fail(*args):
        raise OSError('synthetic export failure')
    monkeypatch.setattr(planning, 'write_plan_outputs', fail)
    result = planning.generate_training_plan(week_start=MONDAY)
    assert result.export_warning and result.json_path is None
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 1
        assert session.get(PlanVersion, result.version_id).status == 'draft'
    monkeypatch.setattr(planning, 'write_plan_outputs', writer)
    retried = planning.retry_plan_exports(result.version_id)
    assert len(fake.calls) == 1 and retried.export_warning is None
    assert retried.markdown_path.read_text() == render_plan_markdown(json.loads(retried.json_path.read_text()))
    with Session(engine) as session:
        discard_plan_version(session, result.version_id)
        session.commit()
    with Session(engine) as session:
        assert session.get(PlanVersion, result.version_id).status == 'superseded'


def test_failed_revision_then_retry_accept_reload(engine, monkeypatch):
    with Session(engine) as session:
        first = create_plan_draft(session, sample_plan(), rendered_markdown='Original')
        accept_plan_version(session, first.id)
        session.commit()
    def invalid(snap):
        response = response_plan(sample_plan(), snap)
        response['sessions'][0]['slot'] = 'invented'
        return response
    fake_api(monkeypatch, [invalid], invalid=True)
    with pytest.raises(ValueError, match='contract'):
        planning.revise_training_plan('Keep manageable')
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 1
        assert session.scalar(select(RevisionRequest)).status == 'failed'
    fake_api(monkeypatch, [json.dumps(sample_plan())])
    result = planning.revise_training_plan('Keep manageable')
    with Session(engine) as session:
        accept_plan_version(session, result.version_id)
        session.commit()
    with Session(engine) as session:
        version = session.get(PlanVersion, result.version_id)
        assert version.status == 'accepted' and version.sessions[0].supersedes_session_id is not None
        assert set(session.scalars(select(RevisionRequest.status))) == {'failed', 'completed'}


def test_changed_snapshot_rejects_without_saving(engine, monkeypatch):
    def change(snap):
        with Session(engine) as session:
            save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=1))
            session.commit()
        return response_plan(sample_plan(), snap)
    fake_api(monkeypatch, [change])
    with pytest.raises(ValueError, match='fresh proposal'):
        planning.generate_training_plan(week_start=MONDAY)
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 0


@pytest.mark.parametrize('status,text', [('incomplete', '{}'), ('failed', '{}'), ('completed', '')])
def test_partial_empty_responses_never_save(engine, monkeypatch, status, text):
    response = SimpleNamespace(status=status, output_text=text)
    monkeypatch.setattr(planning, 'openai_client', lambda: SimpleNamespace(responses=SimpleNamespace(create=lambda **kw: response)))
    with pytest.raises(ValueError, match='No proposal was saved'):
        planning.generate_training_plan(week_start=MONDAY)
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 0


def test_renderer_preserves_values_and_legacy_json_reader(tmp_path):
    p = sample_plan()
    p['sessions'][0].update(session='Run | optional\nwalk', duration_min=32.5,
                           workout={'activity_type': 'run', 'distance_km': 6.5},
                           exercises=[{'name': 'Carry', 'distance': '40 m', 'legacy_note': 'Keep easy'}])
    before = deepcopy(p)
    markdown = render_plan_markdown(p)
    assert p == before
    assert all(value in markdown for value in ('32.5 min', '6.5 km', '40 m', 'Keep easy', r'Run \| optional<br>walk'))
    for response in (json.dumps(p), '# Old prose\n```plan_json\n' + json.dumps(p) + '\n```'):
        md, structured = planning.write_plan_outputs(tmp_path / 'plan.md', response)
        assert md.read_text() == render_plan_markdown(json.loads(structured.read_text()))
        assert 'Old prose' not in md.read_text()


def test_database_failure_rolls_back_partial_draft(engine, monkeypatch):
    fake_api(monkeypatch, [json.dumps(sample_plan())])
    from garmin_training import planning_lifecycle
    original = planning_lifecycle.create_plan_draft
    def fail(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError('Synthetic storage failure after flush')
    monkeypatch.setattr(planning_lifecycle, 'create_plan_draft', fail)
    with pytest.raises(RuntimeError, match='storage failure'):
        planning.generate_training_plan(week_start=MONDAY)
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 0


def test_export_warning_keeps_draft_visible_and_retry_avoids_generation(ui_engine, monkeypatch):
    from test_planning_ui import start_app, widget
    class FixedDate(date):
        @classmethod
        def today(cls):
            return date(2026, 9, 23)
    monkeypatch.setattr('garmin_training.ui.plan_review.date', FixedDate)
    calls = []
    def generate(**kwargs):
        with Session(ui_engine) as session:
            draft = create_plan_draft(session, sample_plan(), rendered_markdown='Saved draft')
            session.commit()
            calls.append(draft.id)
            return SimpleNamespace(version_id=draft.id, export_warning='Draft saved. File export failed.')
    retries = []
    def retry(identity):
        retries.append(identity)
        return SimpleNamespace(export_warning=None)
    monkeypatch.setattr(planning, 'generate_training_plan', generate)
    monkeypatch.setattr(planning, 'retry_plan_exports', retry)
    app = start_app(select_accepted=False)
    widget(app.button, 'Generate week proposal').click().run()
    assert not app.exception
    assert any('Draft saved. File export failed.' in item.value for item in app.warning)
    assert any('Proposed draft' in item.value for item in app.subheader)
    widget(app.button, 'Export plan files').click().run()
    assert not app.exception and retries == calls and len(calls) == 1
    assert any('Plan files exported.' in item.value for item in app.success)


from test_planning_ui import ui_engine


@pytest.mark.parametrize('kind,category', [('run', 'run'), ('strength', 'strength'), ('hyrox', 'strength'),
                                          ('dance', 'dance'), ('rest', 'recovery')])
def test_deleted_activity_date_is_excluded_from_generation_schema(kind, category):
    from test_scheduling_workflow import workout_on
    snap = snapshot()
    snap['manual_removed'] = [{'date': snap['start'], 'category': category}]
    payload = sample_plan()
    payload['sessions'] = [workout_on(0, kind)]
    response = response_plan(payload, snap)
    # Even schema-conforming output can no longer reintroduce the deleted activity.
    with pytest.raises(ValidationError):
        validate(response, snap)
    response['sessions'][0]['date'] = '2026-09-22'
    assert PlanOutput(snap).assemble(response)['sessions'][0]['date'] == '2026-09-22'
    # Another activity on the deleted date remains available.
    payload['sessions'] = [workout_on(0, 'dance' if category != 'dance' else 'run')]
    assert len(PlanOutput(snap).assemble(response_plan(payload, snap))['sessions']) == 1


@pytest.mark.parametrize('kind', ['run', 'strength', 'hyrox'])
def test_deletion_schema_preserves_existing_accepted_reference_only(kind):
    from test_scheduling_workflow import workout_on
    from garmin_training.planning_inputs import TYPE_CATEGORY
    snap = snapshot()
    item = workout_on(0, kind, source_session_id=str(uuid4()))
    if kind == 'hyrox':
        item['workout'] = {'activity_type': 'strength', 'subtype': 'hyrox'}
    snap['accepted_sessions'] = [{'prescription': item, 'outcome': None}]
    snap['manual_removed'] = [{'date': snap['start'], 'category': TYPE_CATEGORY[kind]}]
    payload = sample_plan()
    payload['sessions'] = [item]
    response = response_plan(payload, snap)
    contract = PlanOutput(snap)
    assert contract.assemble(response)['sessions'][0]['source_session_id'] == item['source_session_id']
    response['sessions'][0]['slot'] = 'new'
    with pytest.raises(ValidationError):
        Draft202012Validator(contract.schema).validate(response)
    if kind in {'strength', 'hyrox'}:
        response['sessions'][0]['slot'] = next(iter(contract.optional))
        response['sessions'][0]['workout'] = workout(workout_on(0, 'hyrox' if kind == 'strength' else 'strength',
            workout={'activity_type': 'strength', 'subtype': 'hyrox' if kind == 'strength' else 'full_body'}))
        with pytest.raises(ValidationError):
            Draft202012Validator(contract.schema).validate(response)


def test_new_explicit_request_can_override_deleted_activity_date():
    from test_scheduling_workflow import workout_on
    snap = snapshot()
    snap['manual_removed'] = [{'date': snap['start'], 'category': 'run'}]
    request = {'id': str(uuid4()), 'request_date': snap['start'], 'workout': {'activity_type': 'run'}}
    snap['weeks'][0]['requests'] = [request]
    payload = sample_plan()
    payload['sessions'] = [workout_on(0, calendar_request_id=request['id'])]
    assert PlanOutput(snap).assemble(response_plan(payload, snap))['sessions'][0]['calendar_request_id'] == request['id']
