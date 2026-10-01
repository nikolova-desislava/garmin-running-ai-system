"""Synthetic scheduling and lifecycle scenarios; never uses application records."""
from copy import deepcopy
from datetime import date, timedelta
import json

import pytest
from sqlalchemy.orm import Session

from garmin_training import planning
from garmin_training.calendar_request_service import create_workout_request
from garmin_training.planner_output import PlanOutput
from garmin_training.planning_lifecycle import get_plan_version
from garmin_training.weekly_targets import WeeklyTargets, save_weekly_targets
from test_calendar_planning import engine, MONDAY, SUNDAY
from test_planning_lifecycle import sample_plan
from test_planner_output import fake_api, snapshot


def workout_on(offset, kind='run', **changes):
    item = deepcopy(sample_plan()['sessions'][0])
    day = MONDAY + timedelta(days=offset)
    item.update(date=day.isoformat(), day=day.strftime('%A'), type=kind,
                template_id={'run': 'easy_run', 'strength': 'full_body_hyrox_strength',
                             'hyrox': 'hyrox_strength_endurance', 'dance': 'dance', 'rest': 'rest'}[kind],
                session=kind.title())
    if kind in {'strength', 'hyrox'}:
        item['exercises'] = [{'name': 'Squat', 'sets': 3, 'reps': 8}]
    if kind == 'rest':
        item.update(duration_min=None, run_format=None)
    item.update(changes)
    return item


@pytest.mark.parametrize('fixed_dance', [False, True])
def test_targets_create_sessions_without_manually_scheduled_training(engine, monkeypatch, fixed_dance):
    payload = sample_plan()
    payload['sessions'] = [workout_on(i) for i in (0, 2, 4)]
    with Session(engine) as session:
        save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=3,
            strength_days=2 if fixed_dance else 0, dance_days=int(fixed_dance)))
        if fixed_dance:
            fixed = create_workout_request(session, {'week_start': MONDAY, 'request_date': MONDAY + timedelta(days=1),
                                                     'workout': {'activity_type': 'dance', 'duration_min': 50}})
            payload['sessions'] += [workout_on(i, 'strength') for i in (3, 5)]
            payload['sessions'].append(workout_on(1, 'dance', calendar_request_id=str(fixed.id),
                                                   workout=fixed.workout.model_dump(mode='json'), duration_min=50))
        session.commit()
    api = fake_api(monkeypatch, [json.dumps(payload)])
    result = planning.generate_training_plan(week_start=MONDAY)
    assert len(api.calls) == 1
    assert 'Remaining scheduling demand' in api.calls[0]['input']
    groups = api.calls[0]['text']['format']['schema']['properties']['target_sessions']['properties']
    assert sum(group['minItems'] for group in groups.values()) == (5 if fixed_dance else 3)
    assert all(group['minItems'] == group['maxItems'] for group in groups.values())
    with Session(engine) as session:
        draft = get_plan_version(session, result.version_id)
        assert sum(item.session_type == 'run' for item in draft.sessions) == 3
        assert len(draft.sessions) == (6 if fixed_dance else 3)


def test_positive_demand_rejects_empty_model_response_at_contract_boundary():
    snap = snapshot()
    snap['weeks'][0]['targets']['run_days'] = 3
    from planner_fakes import response_plan
    response = response_plan(sample_plan(), snap)
    response['target_sessions']['week_1_run'] = []
    with pytest.raises(ValueError, match='minItems'):
        PlanOutput(snap).assemble(response)


def test_user_eight_session_week_generates_accepts_and_reloads(engine, monkeypatch):
    from test_planner_output import exact_target_week
    from garmin_training.planning_lifecycle import accept_plan_version
    snap, payload = exact_target_week()
    with Session(engine) as session:
        save_weekly_targets(session, WeeklyTargets(**snap['weeks'][0]['targets']))
        session.commit()
    api = fake_api(monkeypatch, [json.dumps(payload)])
    result = planning.generate_training_plan(week_start=MONDAY)
    assert len(api.calls) == 1
    with Session(engine) as session:
        accept_plan_version(session, result.version_id)
        session.commit()
    with Session(engine) as session:
        version = get_plan_version(session, result.version_id)
        assert version.status == 'accepted'
        assert {kind: len({s.scheduled_date for s in version.sessions if s.session_type == kind})
                for kind in ('run', 'strength', 'dance', 'rest')} == {
                    'run': 3, 'strength': 3, 'dance': 1, 'rest': 1}


@pytest.mark.parametrize('kinds', [('run', 'run'), ('strength', 'hyrox'), ('run', 'strength', 'dance'), ('rest', 'run')])
def test_generated_invalid_same_day_combinations(kinds):
    from planner_fakes import response_plan
    payload = sample_plan()
    payload['sessions'] = [workout_on(0, kind) for kind in kinds]
    with pytest.raises(ValueError, match='same run|same strength|at most two|Rest/Recovery'):
        PlanOutput(snapshot()).assemble(response_plan(payload, snapshot()))


@pytest.mark.parametrize('kinds', [('run', 'strength'), ('dance', 'run'), ('dance', 'strength')])
def test_generated_compatible_same_day_combinations(kinds):
    from planner_fakes import response_plan
    payload = sample_plan()
    payload['sessions'] = [workout_on(0, kind) for kind in kinds]
    assert len(PlanOutput(snapshot()).assemble(response_plan(payload, snapshot()))['sessions']) == 2


def test_fixed_three_same_day_runs_preserved_but_do_not_authorize_generated_additions(engine):
    from garmin_training.planning_inputs import load_input_snapshot
    from planner_fakes import response_plan
    with Session(engine) as session:
        payload = sample_plan()
        payload['sessions'] = []
        for _ in range(3):
            r = create_workout_request(session, {'week_start': MONDAY, 'request_date': MONDAY,
                                                 'workout': {'activity_type': 'run'}})
            payload['sessions'].append(workout_on(0, calendar_request_id=str(r.id)))
        snap = load_input_snapshot(session, MONDAY, SUNDAY)
        contract = PlanOutput(snap)
        assert len(contract.assemble(response_plan(payload, snap))['sessions']) == 3
        payload['sessions'].append(workout_on(0, 'dance'))
        with pytest.raises(ValueError, match='at most two'):
            contract.assemble(response_plan(payload, snap))


@pytest.mark.parametrize('counts,feasible', [((5, 4, 2), True), ((7, 7, 1), False)])
def test_preflight_two_a_day_capacity_with_no_requests(engine, monkeypatch, counts, feasible):
    from garmin_training.planning_inputs import load_input_snapshot, check_input_feasibility
    with Session(engine) as session:
        save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=counts[0],
                                                   strength_days=counts[1], dance_days=counts[2]))
        snap = load_input_snapshot(session, MONDAY, SUNDAY)
        if feasible:
            check_input_feasibility(session, snap)
        else:
            with pytest.raises(ValueError, match='cannot fit'):
                check_input_feasibility(session, snap)
        session.commit()
    if not feasible:
        with pytest.raises(ValueError, match='cannot fit'):
            planning.generate_training_plan(week_start=MONDAY)  # fixture forbids model calls
        return
    payload = sample_plan()
    payload['sessions'] = ([workout_on(i) for i in range(5)] +
                           [workout_on(i, 'strength') for i in (0, 1, 5, 6)] +
                           [workout_on(i, 'dance') for i in (2, 3)])
    fake_api(monkeypatch, [json.dumps(payload)])
    result = planning.generate_training_plan(week_start=MONDAY)
    from garmin_training.planning_lifecycle import accept_plan_version
    with Session(engine) as session:
        version = accept_plan_version(session, result.version_id)
        assert len(version.sessions) == 11
        session.commit()


def test_fatigue_is_advisory_not_a_blocker():
    from planner_fakes import response_plan
    payload = sample_plan()
    payload['sessions'] = [workout_on(0, kind, intensity='hard', lower_body_load='high') for kind in ('run', 'hyrox')]
    assembled = PlanOutput(snapshot()).assemble(response_plan(payload, snapshot()))
    assert any('compete for recovery' in warning for warning in planning.review_plan_json(assembled)['warnings'])


def generate_one(monkeypatch, payload=None):
    fake_api(monkeypatch, [json.dumps(payload or sample_plan())])
    return planning.generate_training_plan(week_start=MONDAY)


def test_whole_draft_revision_moves_generated_work_before_acceptance(engine, monkeypatch):
    first = generate_one(monkeypatch)
    changed = sample_plan()
    changed['sessions'] = [workout_on(5)]
    api = fake_api(monkeypatch, [json.dumps(changed)])
    second = planning.revise_draft_plan(first.version_id, 'Move the run to Saturday')
    from garmin_training.planning_lifecycle import accept_plan_version
    assert 'Current draft week' in api.calls[0]['input']
    assert 'WHOLE editable week' in api.calls[0]['input']
    with Session(engine) as session:
        old = get_plan_version(session, first.version_id)
        new = get_plan_version(session, second.version_id)
        assert old.status == 'superseded' and new.status == 'draft'
        assert new.planner_metadata['parent_draft_version_id'] == str(old.id)
        assert new.planner_metadata['input_snapshot'] == old.planner_metadata['input_snapshot']
        assert old.sessions[0].scheduled_date == MONDAY
        assert new.sessions[0].scheduled_date == MONDAY + timedelta(days=5)
        accept_plan_version(session, new.id)
        session.commit()
    with Session(engine) as session:
        assert get_plan_version(session, second.version_id).status == 'accepted'


def test_draft_revision_keeps_fixed_and_completed_work(engine, monkeypatch):
    from test_calendar_planning import requested_plan
    from garmin_training.planning_lifecycle import accept_plan_version, create_plan_draft
    from garmin_training.training_feedback import record_session_outcome, get_session_outcome
    with Session(engine) as session:
        request, payload = requested_plan(session)
        payload['sessions'] += [workout_on(2)]
        current = create_plan_draft(session, payload, rendered_markdown='')
        accept_plan_version(session, current.id)
        completed = current.sessions[0]
        outcome = record_session_outcome(session, completed.id, status='completed')
        completed_id, outcome_id = completed.id, outcome.id
        dance = create_workout_request(session, {'week_start': MONDAY, 'request_date': MONDAY + timedelta(days=1),
                                                'workout': {'activity_type': 'dance', 'duration_min': 50}})
        payload['sessions'].append(workout_on(1, 'dance', calendar_request_id=str(dance.id), duration_min=50))
        session.commit()
    first = generate_one(monkeypatch, payload)
    changed = deepcopy(payload)
    changed['sessions'][1] = workout_on(5)
    fake_api(monkeypatch, [json.dumps(changed)])
    second = planning.revise_draft_plan(first.version_id, 'Keep dance; move the generated run')
    with Session(engine) as session:
        draft = get_plan_version(session, second.version_id)
        fact = next(s for s in draft.sessions if s.supersedes_session_id == completed_id)
        assert get_session_outcome(session, fact).id == outcome_id
        fixed = next(s for s in draft.sessions if s.calendar_request_id == dance.id)
        assert fixed.scheduled_date == MONDAY + timedelta(days=1) and fixed.planned_duration_min == 50
        assert any(s.scheduled_date == MONDAY + timedelta(days=5) for s in draft.sessions)
        accept_plan_version(session, draft.id)
        session.commit()


@pytest.mark.parametrize('change', ['targets', 'discard_during_call', 'invalid_output'])
def test_draft_revision_failure_preserves_previous_draft(engine, monkeypatch, change):
    from garmin_training.planning_lifecycle import discard_plan_version
    from garmin_training.db.models import PlanVersion
    from sqlalchemy import select, func
    from planner_fakes import response_plan
    first = generate_one(monkeypatch)
    if change == 'targets':
        with Session(engine) as session:
            save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=2))
            session.commit()
    def response(snap):
        if change == 'discard_during_call':
            with Session(engine) as session:
                discard_plan_version(session, first.version_id)
                session.commit()
        result = response_plan(sample_plan(), snap)
        if change == 'invalid_output':
            result['sessions'][0]['date'] = '2099-01-01'
        return result
    api = fake_api(monkeypatch, [response], invalid=change == 'invalid_output')
    with pytest.raises(ValueError, match='fresh proposal|discarded|contract'):
        planning.revise_draft_plan(first.version_id, 'Move a run')
    assert len(api.calls) == (0 if change == 'targets' else 1)
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 1
        assert get_plan_version(session, first.version_id).status == ('superseded' if change == 'discard_during_call' else 'draft')


def test_draft_revision_cannot_move_fixed_request_in_response(engine, monkeypatch):
    from test_calendar_planning import requested_plan
    from planner_fakes import response_plan
    with Session(engine) as session:
        _, payload = requested_plan(session)
        session.commit()
    first = generate_one(monkeypatch, payload)
    def bad(snap):
        result = response_plan(payload, snap)
        result['requested']['request_1']['date'] = '2026-09-26'
        return result
    fake_api(monkeypatch, [bad], invalid=True)
    with pytest.raises(ValueError, match='contract'):
        planning.revise_draft_plan(first.version_id, 'Move fixed Monday run')
    with Session(engine) as session:
        assert get_plan_version(session, first.version_id).status == 'draft'


def targeted_api(monkeypatch, item, *, during_call=None):
    from types import SimpleNamespace
    from planner_fakes import workout
    from jsonschema import Draft202012Validator
    calls = []
    def create(**kwargs):
        calls.append(kwargs)
        value = {'workout': workout(item), 'rationale': 'Shortened selected session; other sessions unchanged.'}
        Draft202012Validator(kwargs['text']['format']['schema']).validate(value)
        if during_call:
            during_call()
        return SimpleNamespace(status='completed', output_text=json.dumps(value))
    monkeypatch.setattr(planning, 'openai_client', lambda: SimpleNamespace(responses=SimpleNamespace(create=create)))
    return calls


def accept_two(engine):
    from garmin_training.planning_lifecycle import create_plan_draft, accept_plan_version
    with Session(engine) as session:
        payload = sample_plan()
        payload['sessions'] = [workout_on(0), workout_on(2)]
        first = create_plan_draft(session, payload, rendered_markdown='Original')
        accept_plan_version(session, first.id)
        save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=2, strength_days=0))
        ids = first.id, first.sessions[0].id, first.sessions[1].id
        session.commit()
        return ids


def test_targeted_revision_preserves_unrelated_session_and_lineage(engine, monkeypatch):
    from garmin_training.planning_lifecycle import accept_plan_version, plan_version_to_json
    first_id, selected_id, other_id = accept_two(engine)
    calls = targeted_api(monkeypatch, workout_on(0, duration_min=20))
    result = planning.revise_accepted_session(selected_id, "Shorten today's run")
    assert len(calls) == 1 and 'ONLY the selected' in calls[0]['input']
    assert set(calls[0]['text']['format']['schema']['properties']) == {'workout', 'rationale'}
    with Session(engine) as session:
        draft = get_plan_version(session, result.version_id)
        old = get_plan_version(session, first_id)
        assert old.status == 'accepted' and draft.status == 'draft'
        assert next(s for s in draft.sessions if s.supersedes_session_id == selected_id).planned_duration_min == 20
        old_other = next(s for s in plan_version_to_json(old)['sessions'] if s['date'] == '2026-09-23')
        new_other = next(s for s in plan_version_to_json(draft)['sessions'] if s['date'] == '2026-09-23')
        assert old_other == new_other
        assert next(s for s in draft.sessions if s.scheduled_date == date(2026, 9, 23)).supersedes_session_id == other_id
        accept_plan_version(session, draft.id)
        session.commit()
    with Session(engine) as session:
        assert get_plan_version(session, result.version_id).status == 'accepted'


def test_targeted_hard_conflict_does_not_restructure_week(engine, monkeypatch):
    first, selected, _ = accept_two(engine)
    targeted_api(monkeypatch, workout_on(0, 'strength'))
    with pytest.raises(ValueError, match='Targeted revision conflicts.*weekly target.*explicitly'):
        planning.revise_accepted_session(selected, 'Replace this run with strength')
    with Session(engine) as session:
        current = get_plan_version(session, first)
        assert current.status == 'accepted' and len(current.training_plan.versions) == 1


def test_targeted_scope_rechecked_at_acceptance(engine, monkeypatch):
    from garmin_training.planning_lifecycle import accept_plan_version
    first, selected, other = accept_two(engine)
    targeted_api(monkeypatch, workout_on(0, duration_min=20))
    result = planning.revise_accepted_session(selected, 'Shorter')
    with Session(engine) as session:
        draft = get_plan_version(session, result.version_id)
        next(s for s in draft.sessions if s.supersedes_session_id == other).name = 'Unauthorized unrelated change'
        session.flush()
        with pytest.raises(ValueError, match='Unrelated sessions must remain unchanged'):
            accept_plan_version(session, draft.id)
        session.rollback()
        assert get_plan_version(session, first).status == 'accepted'


def test_targeted_snapshot_stale_during_model_call(engine, monkeypatch):
    first, selected, _ = accept_two(engine)
    def change():
        with Session(engine) as session:
            save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=3))
            session.commit()
    targeted_api(monkeypatch, workout_on(0, duration_min=20), during_call=change)
    with pytest.raises(ValueError, match='fresh proposal'):
        planning.revise_accepted_session(selected, 'Shorter')
    with Session(engine) as session:
        assert len(get_plan_version(session, first).training_plan.versions) == 1


@pytest.mark.parametrize('protection', ['completed', 'modified', 'fixed', 'past'])
def test_targeted_protected_session_rejected_before_call(engine, protection):
    from garmin_training.training_feedback import record_session_outcome
    from garmin_training.db.models import PlannedSession
    first, selected, _ = accept_two(engine)
    with Session(engine) as session:
        item = session.get(PlannedSession, selected)
        if protection in {'completed', 'modified'}:
            record_session_outcome(session, selected, status=protection)
        elif protection == 'fixed':
            item.is_fixed = True
        else:
            item.scheduled_date = MONDAY - timedelta(days=1)
        session.commit()
    with pytest.raises(ValueError, match='past, recorded or manually protected'):
        planning.revise_accepted_session(selected, 'Shorter')  # engine fixture forbids API


def test_realistic_goals_draft_revision_targeted_discard_accept_and_clear(engine, monkeypatch):
    """Full service workflow with schema-checked LLM doubles and fresh DB sessions."""
    from garmin_training.goals import create_goal, list_goals
    from garmin_training.planning_domain import Goal
    from garmin_training.calendar_request_service import list_workout_requests
    from garmin_training.weekly_targets import get_weekly_targets
    from garmin_training.planning_lifecycle import accept_plan_version, discard_plan_version, clear_accepted_plan
    from garmin_training.training_feedback import record_session_outcome, get_session_outcome
    payload = sample_plan()
    payload['sessions'] = [workout_on(i) for i in (0, 2, 4)] + [workout_on(i, 'strength') for i in (1, 3)]
    with Session(engine) as session:
        for priority, title in enumerate(('HYROX', 'Running', 'Glute hypertrophy', 'Mobility'), 1):
            create_goal(session, Goal(title=title, focus_key=title.lower(), intent='improve', priority=priority))
        for offset in (1, 5):
            r = create_workout_request(session, {'week_start': MONDAY, 'request_date': MONDAY + timedelta(days=offset),
                                                'workout': {'activity_type': 'dance', 'duration_min': 60, 'intensity': 'moderate'}})
            payload['sessions'].append(workout_on(offset, 'dance', calendar_request_id=str(r.id),
                                                  duration_min=60, intensity='moderate'))
        save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=3, strength_days=2, dance_days=2))
        inputs = (list_goals(session), list_workout_requests(session, MONDAY), get_weekly_targets(session, MONDAY))
        session.commit()
    first = generate_one(monkeypatch, payload)
    changed = deepcopy(payload)
    changed['sessions'][2] = workout_on(5)  # run shares Saturday with fixed dance
    fake_api(monkeypatch, [json.dumps(changed)])
    revised = planning.revise_draft_plan(first.version_id, 'Move Friday run to Saturday, keeping fixed dance')
    with Session(engine) as session:
        draft = get_plan_version(session, revised.version_id)
        assert len(draft.sessions) == 7
        assert [g['title'] for g in draft.planner_metadata['input_snapshot']['goals']] == [g.title for g in inputs[0]]
        accept_plan_version(session, draft.id)
        completed = next(s for s in draft.sessions if s.scheduled_date == MONDAY)
        outcome = record_session_outcome(session, completed.id, status='completed', actual_duration_min=30)
        outcome_id = outcome.id
        selected = next(s.id for s in draft.sessions if s.scheduled_date == MONDAY + timedelta(days=2))
        session.commit()
    for accept in (False, True):
        targeted_api(monkeypatch, workout_on(2, duration_min=20))
        targeted = planning.revise_accepted_session(selected, 'Shorten this run')
        with Session(engine) as session:
            if accept:
                accepted = accept_plan_version(session, targeted.version_id)
                accepted_id = accepted.id
            else:
                discard_plan_version(session, targeted.version_id)
                assert get_plan_version(session, revised.version_id).status == 'accepted'
            assert (list_goals(session), list_workout_requests(session, MONDAY), get_weekly_targets(session, MONDAY)) == inputs
            session.commit()
    with Session(engine) as session:
        reset = clear_accepted_plan(session, accepted_id)
        reset_id = reset.id
        assert len(reset.sessions) == 3  # two fixed dances + completed run
        assert reset.planner_metadata['operation'] == 'clear_accepted_plan'
        assert reset.planner_metadata['manual_removed'] == []
        session.commit()
    with Session(engine) as session:
        reset = get_plan_version(session, reset_id)
        assert reset.status == 'accepted'
        assert get_plan_version(session, accepted_id).status == 'superseded'
        assert len(get_plan_version(session, accepted_id).sessions) == 7
        assert (list_goals(session), list_workout_requests(session, MONDAY), get_weekly_targets(session, MONDAY)) == inputs
        assert any(get_session_outcome(session, s) and get_session_outcome(session, s).id == outcome_id for s in reset.sessions)
    # Clearing does not prohibit satisfying targets again.
    regenerated = generate_one(monkeypatch, changed)
    with Session(engine) as session:
        assert len(get_plan_version(session, regenerated.version_id).sessions) == 7


def test_clear_is_scoped_auditable_stale_safe_and_rollbackable(engine):
    from test_calendar_planning import accept_next_week
    from garmin_training.planning_lifecycle import clear_accepted_plan, get_active_plan
    first, _, _ = accept_two(engine)
    with Session(engine) as session:
        next_week = accept_next_week(session)
        other_id, other_plan_id = next_week.id, next_week.training_plan_id
        session.commit()
    with Session(engine) as session:
        clear_accepted_plan(session, first)
        session.rollback()
        assert get_plan_version(session, first).status == 'accepted'
        assert len(get_plan_version(session, first).sessions) == 2
        reset = clear_accepted_plan(session, first)
        reset_id = reset.id
        assert reset.sessions == []
        assert reset.training_plan.status == 'superseded'
        assert get_active_plan(session).id == other_plan_id
        with pytest.raises(ValueError, match='week changed'):
            clear_accepted_plan(session, first)
        session.commit()
    with Session(engine) as session:
        assert get_plan_version(session, other_id).status == 'accepted'
        assert get_active_plan(session).id == other_plan_id
        assert get_plan_version(session, reset_id).sessions == []


def test_clear_keeps_manual_prescriptions_and_cancels_pending_drafts(engine):
    from garmin_training.planning_lifecycle import create_plan_draft, accept_plan_version, clear_accepted_plan, request_revision, attach_revision_draft
    from garmin_training.db.models import RevisionRequest
    payload = sample_plan()
    payload['sessions'][0]['is_fixed'] = True
    payload['sessions'].append(workout_on(2))
    with Session(engine) as session:
        current = create_plan_draft(session, payload, rendered_markdown='')
        accept_plan_version(session, current.id)
        revision = request_revision(session, current.training_plan_id, 'Try a change')
        pending = attach_revision_draft(session, revision.id, payload, rendered_markdown='')
        reset = clear_accepted_plan(session, current.id)
        assert len(reset.sessions) == 1 and reset.sessions[0].is_fixed
        assert reset.sessions[0].supersedes_session_id == current.sessions[0].id
        assert pending.status == 'superseded' and revision.status == 'cancelled'


def test_delete_reset_regenerate_uses_other_dates_and_retains_deletion_memory(engine, monkeypatch):
    from garmin_training.manual_planning import change_accepted_workout
    from garmin_training.planning_inputs import load_input_snapshot, validate_proposal
    from garmin_training.planning_lifecycle import create_plan_draft, accept_plan_version, clear_accepted_plan
    from garmin_training.calendar_request_service import list_workout_requests
    payload = sample_plan()
    payload['sessions'] = [workout_on(0), workout_on(2)]
    with Session(engine) as session:
        fixed = create_workout_request(session, {'week_start': MONDAY, 'request_date': MONDAY + timedelta(days=1),
                                                 'workout': {'activity_type': 'dance'}})
        payload['sessions'].append(workout_on(1, 'dance', calendar_request_id=str(fixed.id),
                                              workout=fixed.workout.model_dump(mode='json')))
        save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=2, dance_days=1))
        first = create_plan_draft(session, payload, rendered_markdown='Original')
        accept_plan_version(session, first.id)
        removed = change_accepted_workout(session, next(s.id for s in first.sessions if s.scheduled_date == MONDAY), delete=True)
        reset = clear_accepted_plan(session, removed.id, week_start=MONDAY)
        reset_id = reset.id
        exclusions = [{'date': MONDAY.isoformat(), 'category': 'run'}]
        assert reset.planner_metadata['manual_removed'] == exclusions
        snap = load_input_snapshot(session, MONDAY, SUNDAY)
        with pytest.raises(ValueError, match='run on 2026-09-21.*manually removed'):
            validate_proposal(deepcopy(payload), snap)
        session.commit()
    payload['sessions'][0] = workout_on(4)
    api = fake_api(monkeypatch, [json.dumps(payload)])
    result = planning.generate_training_plan(week_start=MONDAY)
    assert len(api.calls) == 1
    with Session(engine) as session:
        accepted = accept_plan_version(session, result.version_id)
        assert accepted.planner_metadata['manual_removed'] == exclusions
        assert {s.scheduled_date for s in accepted.sessions if s.session_type == 'run'} == {
            MONDAY + timedelta(days=2), MONDAY + timedelta(days=4)}
        assert len(list_workout_requests(session, MONDAY)) == 1
        assert get_plan_version(session, reset_id).status == 'superseded'
        session.commit()
    with Session(engine) as session:
        assert get_plan_version(session, result.version_id).planner_metadata['manual_removed'] == exclusions
