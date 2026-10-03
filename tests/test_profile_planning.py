"""Profile-to-planner boundary with synthetic data and schema-checked model doubles."""

from copy import deepcopy
from datetime import date
import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from garmin_training import planning
from garmin_training.db.models import PlanVersion, TrainingProfile as ProfileRow
from garmin_training.planning_inputs import load_input_snapshot, ensure_snapshot_current, validate_proposal
from garmin_training.planning_lifecycle import accept_plan_version, create_plan_draft, get_plan_version, plan_version_to_json
from garmin_training.planning_profile import load_planning_profile, profile_constraints, validate_profile_exercises
from garmin_training.training_profile import (
    TrainingProfile, RunningBenchmark, save_training_profile, get_training_profile, parse_finish_time,
)
from test_calendar_planning import engine, MONDAY, SUNDAY  # noqa: F401
from test_planner_output import fake_api
from test_planning_lifecycle import sample_plan


def save_profile(engine, **values):
    with Session(engine) as session:
        old = get_training_profile(session)
        saved = save_training_profile(session, values, expected_revision=old.revision if old else 0, as_of=MONDAY)
        session.commit()
        return saved


def baseline():
    return dict(mileage={'average_km_per_week': 18.0, 'period_end': '2026-09-20'},
                recent_run_frequency={'runs_per_week': 3, 'period_end': '2026-09-20'},
                longest_run={'distance_km': 8.0, 'performed_on': '2026-09-19'},
                running_benchmark={'distance': '5k', 'elapsed_seconds': 1500,
                                   'kind': 'estimate', 'as_of': '2026-09-20'},
                additional_preferences='Synthetic preference: outdoor running.', legacy_preferences_reviewed=True)


@pytest.mark.parametrize('value,seconds', [('25:00', 1500), ('1:45:09', 6309), ('90:00', 5400)])
def test_finish_time_units(value, seconds):
    assert parse_finish_time(value) == seconds


@pytest.mark.parametrize('value', ['25', '1:60:00', '12:99', '-1:30', '0:00', 'nan:00', '1.5:20'])
def test_invalid_finish_times(value):
    with pytest.raises(ValueError):
        parse_finish_time(value)


@pytest.mark.parametrize('field,value', [('elapsed_seconds', 0), ('elapsed_seconds', True),
    ('elapsed_seconds', '1500'), ('distance', 'ultra'), ('kind', 'goal'),
    ('as_of', '2026-09-20T12:00:00')])
def test_benchmark_contract(field, value):
    data = baseline()['running_benchmark']
    data[field] = value
    with pytest.raises(ValidationError):
        RunningBenchmark(**data)


@pytest.mark.parametrize('field,date_key', [('recent_run_frequency', 'period_end'),
                                         ('longest_run', 'performed_on'), ('running_benchmark', 'as_of')])
def test_future_baseline_rejected_without_write(engine, field, date_key):
    data = baseline()
    data[field][date_key] = '2026-09-22'
    with Session(engine) as session:
        with pytest.raises(ValueError, match='future'):
            save_training_profile(session, data, expected_revision=0, as_of=MONDAY)
        assert get_training_profile(session) is None


def test_old_profile_loads_unknown_new_fields_without_rewriting(engine):
    raw = {'schema_version': 1, 'gym_access': 'standard_gym'}
    from datetime import datetime, timezone
    with Session(engine) as session:
        row = ProfileRow(id=1, revision=1, content=raw, updated_at=datetime.now(timezone.utc))
        session.add(row)
        session.commit()
    with Session(engine) as session:
        saved = get_training_profile(session)
        assert saved.profile.running_benchmark is None
        assert saved.profile.longest_run is None
        assert not saved.profile.legacy_preferences_reviewed
        assert session.get(ProfileRow, 1).content == raw


def test_legacy_fallback_is_frozen_until_user_reviews_then_not_read(engine, monkeypatch, tmp_path):
    legacy = tmp_path / 'preferences.md'
    legacy.write_text('Synthetic conditional treadmill preference.')
    monkeypatch.setattr('garmin_training.planning_profile.LEGACY_PROFILE_PATHS', (legacy,))
    save_profile(engine, gym_access='home_limited')
    with Session(engine) as session:
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY)
        assert snapshot['planning_profile']['legacy_fallback'][0]['text'] == legacy.read_text()
        legacy.write_text('Changed synthetic preference.')
        with pytest.raises(ValueError, match='legacy preferences changed'):
            ensure_snapshot_current(session, snapshot)
    save_profile(engine, gym_access='home_limited', legacy_preferences_reviewed=True,
                 additional_preferences='Preserved treadmill preference.')
    legacy.unlink()
    with Session(engine) as session:
        context = load_planning_profile(session, as_of=MONDAY)
        assert not context['legacy_fallback']
        assert context['profile']['additional_preferences'] == 'Preserved treadmill preference.'


def test_generation_revision_and_acceptance_use_same_profile(engine, monkeypatch):
    saved = save_profile(engine, **baseline())
    api = fake_api(monkeypatch, [json.dumps(sample_plan()), json.dumps(sample_plan())])
    first = planning.generate_training_plan(week_start=MONDAY)
    second = planning.revise_draft_plan(first.version_id, 'Keep the baseline and shorten if needed')
    for call in api.calls:
        context = json.loads(call['input'].split('Authoritative planning snapshot (JSON):\n')[1].split('\n')[0])
        assert context['planning_profile']['profile'] == saved.profile.model_dump(mode='json')
        assert context['planning_profile']['revision'] == saved.revision
    with Session(engine) as session:
        accept_plan_version(session, second.version_id)
        session.commit()
        frozen = deepcopy(get_plan_version(session, second.version_id).planner_metadata['input_snapshot'])
    save_profile(engine, **{**baseline(), 'preferred_session_minutes': 45})
    with Session(engine) as session:
        assert get_plan_version(session, second.version_id).planner_metadata['input_snapshot'] == frozen


def test_targeted_revision_includes_profile_and_preserves_scope(engine, monkeypatch):
    from test_scheduling_workflow import targeted_api, workout_on
    save_profile(engine, **baseline())
    with Session(engine) as session:
        current = create_plan_draft(session, sample_plan(), rendered_markdown='')
        accept_plan_version(session, current.id)
        session_id = current.sessions[0].id
        session.commit()
    api = targeted_api(monkeypatch, workout_on(0, duration_min=20))
    result = planning.revise_accepted_session(session_id, 'Shorten this run')
    assert 'Synthetic preference: outdoor running.' in api[0]['input']
    with Session(engine) as session:
        version = get_plan_version(session, result.version_id)
        assert version.planner_metadata['input_snapshot']['planning_profile']['revision'] == 1
        accept_plan_version(session, version.id)
        session.commit()


def test_profile_edit_during_model_call_prevents_saving_stale_draft(engine, monkeypatch):
    from planner_fakes import response_plan
    save_profile(engine, **baseline())
    def changed(snapshot):
        save_profile(engine, **{**baseline(), 'gym_access': 'standard_gym'})
        return response_plan(sample_plan(), snapshot)
    fake_api(monkeypatch, [changed])
    with pytest.raises(ValueError, match='Training profile'):
        planning.generate_training_plan(week_start=MONDAY)
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(PlanVersion)) == 0


def test_profile_edit_prevents_acceptance_and_revision(engine, monkeypatch):
    save_profile(engine, **baseline())
    api = fake_api(monkeypatch, [json.dumps(sample_plan())])
    result = planning.generate_training_plan(week_start=MONDAY)
    save_profile(engine, **{**baseline(), 'excluded_movements': ['box_jump']})
    with Session(engine) as session:
        with pytest.raises(ValueError, match='Training profile'):
            accept_plan_version(session, result.version_id)
        assert get_plan_version(session, result.version_id).status == 'draft'
    with pytest.raises(ValueError, match='Training profile'):
        planning.revise_draft_plan(result.version_id, 'Revise')
    assert len(api.calls) == 1


def test_older_snapshot_requires_regeneration_without_rewriting(engine):
    with Session(engine) as session:
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY)
        snapshot['schema_version'] = 2
        snapshot.pop('planning_profile')
        before = deepcopy(snapshot)
        with pytest.raises(ValueError, match='predates saved-profile'):
            ensure_snapshot_current(session, snapshot)
        assert snapshot == before


@pytest.mark.parametrize('values,name', [
    ({'excluded_movements': ['box_jump']}, 'Box jump'),
    ({'excluded_movements': ['hinge']}, 'Romanian deadlift'),
    ({'unavailable_equipment': ['sled']}, 'Sled push'),
    ({'unavailable_equipment': ['rower']}, 'Row erg'),
    ({'unavailable_equipment': ['free_weights']}, 'Dumbbell press'),
])
def test_explicit_constraints_reject_generated_exercises(values, name):
    context = {'constraints': profile_constraints(values)}
    with pytest.raises(ValueError, match='Profile excludes|unavailable equipment'):
        validate_profile_exercises([{'exercises': [{'name': name}]}], context)


def test_preference_and_equipment_alternatives_are_not_blanket_bans():
    context = {'constraints': profile_constraints({'avoided_exercises': ['glute_bridge'],
                                                   'unavailable_equipment': ['free_weights']})}
    validate_profile_exercises([{'exercises': [{'name': 'Glute bridge'}]}], context)


def test_unmapped_exclusion_requires_clarification_before_model_call(engine):
    save_profile(engine, excluded_movements=['Synthetic ambiguous phrase'])
    with pytest.raises(ValueError, match='Clarify excluded movements'):
        planning.generate_training_plan(week_start=MONDAY)


def test_profile_check_at_save_preserves_protected_history(engine):
    from test_scheduling_workflow import workout_on
    save_profile(engine, excluded_movements=['box_jump'])
    payload = sample_plan()
    payload['sessions'] = [workout_on(0, 'strength', exercises=[{'name': 'Box jump', 'sets': 2, 'reps': '5'}])]
    with Session(engine) as session:
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY)
        with pytest.raises(ValueError, match='Profile excludes'):
            create_plan_draft(session, payload, rendered_markdown='', planner_metadata={'input_snapshot': snapshot})
        # Existing manually fixed work is not rewritten by a profile change.
        current = create_plan_draft(session, payload, rendered_markdown='')
        accept_plan_version(session, current.id)
        current.sessions[0].is_fixed = True
        session.flush()
        snapshot = load_input_snapshot(session, MONDAY, SUNDAY)
        protected = sample_plan()
        protected['sessions'] = [snapshot['accepted_sessions'][0]['prescription']]
        validate_proposal(protected, snapshot)


def test_no_profile_or_history_is_required(engine, monkeypatch):
    api = fake_api(monkeypatch, [json.dumps(sample_plan())])
    planning.generate_training_plan(week_start=MONDAY)
    assert 'personal baseline is unknown' in api.calls[0]['input']


def test_report_is_not_a_planner_dependency_but_remains_readable(monkeypatch, tmp_path):
    from garmin_training.ui.insights import read_text
    report = tmp_path / 'performance_report.md'
    report.write_text('Synthetic report still available in Insights')
    original = Path.read_text
    def guarded(path, *args, **kwargs):
        if 'personal_profile' in str(path) or 'performance_report' in str(path):
            pytest.fail('General planning context must not read personal files or reports')
        return original(path, *args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(Path, 'read_text', guarded)
        assert 'Evidence-Based Training Rules' in planning.load_planning_context()
        assert 'Exercise Selection Guide' in planning.format_exercise_selection_guide()
    assert read_text(report) == 'Synthetic report still available in Insights'
