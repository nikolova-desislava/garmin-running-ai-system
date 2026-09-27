"""Legacy records remain immutable; selected-week actions use explicit lineage."""
from copy import deepcopy
from datetime import timedelta
import json

import pytest
from sqlalchemy.orm import Session

from garmin_training import planning
from garmin_training.db.models import PlanVersion
from garmin_training.planning_inputs import ensure_snapshot_current, load_input_snapshot
from garmin_training.planning_lifecycle import (
    accept_plan_version, clear_accepted_plan, create_plan_draft, get_active_plan,
    get_plan_version, plan_version_to_json,
)
from garmin_training.plan_rendering import render_plan_markdown
from garmin_training.training_workspace import load_training_week
from garmin_training.training_feedback import get_session_outcome, record_session_outcome
from garmin_training.manual_planning import change_accepted_workout
from test_calendar_planning import engine, MONDAY, SUNDAY, accept_next_week
from test_planning_lifecycle import sample_plan
from test_scheduling_workflow import workout_on


def legacy_plan(session, *, rolling=True):
    payload = sample_plan()
    if rolling:
        payload.update(week_start=str(MONDAY - timedelta(days=2)), week_end=str(MONDAY + timedelta(days=4)))
        payload['sessions'] = [workout_on(-2), workout_on(0), workout_on(2)]
    version = create_plan_draft(session, payload, rendered_markdown='',
                                planner_metadata={'imported_from': 'legacy_json', 'source_file': 'synthetic-legacy.json'})
    accept_plan_version(session, version.id)
    return version


def test_rolling_accepted_plan_loads_without_reconstructing_metadata(engine):
    with Session(engine) as session:
        old = legacy_plan(session)
        identity = old.id
        payload, metadata = deepcopy(plan_version_to_json(old)), deepcopy(old.planner_metadata)
        later = accept_next_week(session)
        later_plan = later.training_plan_id
        session.commit()
    with Session(engine) as session:
        view = load_training_week(session, MONDAY, as_of=MONDAY)
        assert view.accepted.id == identity and not session.dirty and not session.new
        assert get_active_plan(session).id == later_plan
    # All relationships needed for rendering survive closing the DB session.
    assert plan_version_to_json(view.accepted) == payload
    assert '2026-09-19 to 2026-09-25' in render_plan_markdown(payload)
    assert view.accepted.planner_metadata == metadata
    assert all(s.workout is None and s.calendar_request_id is None for s in view.accepted.sessions)


def test_overlapping_legacy_and_calendar_windows_can_be_selected_explicitly(engine):
    with Session(engine) as session:
        legacy = legacy_plan(session)
        exact = legacy_plan(session, rolling=False)
        session.commit()
        view = load_training_week(session, MONDAY, as_of=MONDAY)
        assert view.accepted.id == exact.id and len(view.accepted_choices) == 2
        view = load_training_week(session, MONDAY, as_of=MONDAY, accepted_plan_id=legacy.training_plan_id)
        assert view.accepted.id == legacy.id
        assert legacy.training_plan.status == 'superseded'
        assert get_active_plan(session).id == exact.training_plan_id


def test_historical_accepted_feedback_and_manual_edit_do_not_reactivate_week(engine):
    with Session(engine) as session:
        old = legacy_plan(session)
        identity = old.id
        recorded, editable = old.sessions[1].id, old.sessions[2].id
        later = accept_next_week(session)
        later_plan, later_version = later.training_plan_id, later.id
        session.commit()
    with Session(engine) as session:
        fact = record_session_outcome(session, recorded, status='completed', actual_duration_min=30)
        fact_id = fact.id
        edited = change_accepted_workout(session, editable, changes={'duration_min': 20})
        edited_id = edited.id
        assert get_active_plan(session).id == later_plan
        assert edited.training_plan.status == 'superseded'
        session.commit()
    with Session(engine) as session:
        edited = get_plan_version(session, edited_id)
        assert any(get_session_outcome(session, s) and get_session_outcome(session, s).id == fact_id for s in edited.sessions)
        assert get_plan_version(session, identity).status == 'superseded'
        assert get_plan_version(session, later_version).status == 'accepted'
        with pytest.raises(ValueError, match='replaced'):
            record_session_outcome(session, recorded, status='skipped')
        with pytest.raises(ValueError, match='plan changed'):
            change_accepted_workout(session, editable, changes={'duration_min': 15})


@pytest.mark.parametrize('kind', ['missing', 'partial', 'v1', 'v2', 'future'])
def test_legacy_draft_revision_fails_actionably_without_rewriting_snapshot(engine, kind):
    with Session(engine) as session:
        snap = load_input_snapshot(session, MONDAY, SUNDAY)
        if kind == 'missing':
            metadata = {'imported_from': 'legacy_json'}
        else:
            if kind == 'partial':
                snap = {'schema_version': 1}
            elif kind in {'v1', 'v2'}:
                snap.pop('scheduling_policy')
                for week in snap['weeks']:
                    week.pop('day_policy')
                if kind == 'v1':
                    snap.pop('goals')
                    snap['schema_version'] = 1
            else:
                snap['schema_version'] = 99
            metadata = {'input_snapshot': snap}
        # Represents previously saved rows; today's create checks must not adapt them.
        draft = create_plan_draft(session, sample_plan(), rendered_markdown='Saved legacy draft')
        draft.planner_metadata = deepcopy(metadata)
        identity = draft.id
        session.commit()
    with pytest.raises(ValueError, match='fresh proposal'):
        planning.revise_draft_plan(identity, 'Reorganize the week')
    with Session(engine) as session:
        saved = get_plan_version(session, identity)
        assert saved.planner_metadata == metadata and saved.status == 'draft'
        assert 'Easy run' in render_plan_markdown(plan_version_to_json(saved))
        if kind != 'missing':
            with pytest.raises(ValueError, match='fresh proposal'):
                accept_plan_version(session, identity)


def test_reset_legacy_rolling_window_changes_only_selected_week(engine):
    with Session(engine) as session:
        legacy = legacy_plan(session)
        original = deepcopy(plan_version_to_json(legacy))
        identity, outside_id = legacy.id, legacy.sessions[0].id
        recorded = legacy.sessions[1]
        outcome = record_session_outcome(session, recorded.id, status='completed')
        outcome_id = outcome.id
        later = accept_next_week(session)
        later_id, later_plan_id = later.id, later.training_plan_id
        session.commit()
    with Session(engine) as session:
        reset = clear_accepted_plan(session, identity, week_start=MONDAY)
        reset_id = reset.id
        assert len(reset.sessions) == 2  # earlier week's session and the completed one
        assert outside_id in {s.supersedes_session_id for s in reset.sessions}
        assert reset.training_plan.start_date == MONDAY - timedelta(days=2)
        assert get_active_plan(session).id == later_plan_id
        assert plan_version_to_json(get_plan_version(session, identity)) == original
        session.commit()
    with Session(engine) as session:
        reset = get_plan_version(session, reset_id)
        assert reset.status == 'accepted'
        assert any(get_session_outcome(session, s) and get_session_outcome(session, s).id == outcome_id for s in reset.sessions)
        assert get_plan_version(session, later_id).status == 'accepted'
        with pytest.raises(ValueError, match='does not overlap'):
            clear_accepted_plan(session, reset.id, week_start=MONDAY + timedelta(days=14))


def test_new_generated_week_reset_keeps_fixed_goals_targets_facts_and_other_week(engine, monkeypatch):
    from test_scheduling_workflow import generate_one
    from garmin_training.calendar_request_service import create_workout_request, list_workout_requests
    from garmin_training.goals import create_goal, list_goals
    from garmin_training.planning_domain import Goal
    from garmin_training.weekly_targets import WeeklyTargets, save_weekly_targets, get_weekly_targets
    with Session(engine) as session:
        fixed = create_workout_request(session, {'week_start': MONDAY, 'request_date': MONDAY + timedelta(days=1),
                                                'workout': {'activity_type': 'dance'}})
        create_goal(session, Goal(title='Running', focus_key='run', intent='improve', priority=1))
        save_weekly_targets(session, WeeklyTargets(week_start=MONDAY, run_days=2, dance_days=1))
        preserved = list_workout_requests(session, MONDAY), list_goals(session), get_weekly_targets(session, MONDAY)
        session.commit()
    payload = sample_plan()
    payload['sessions'] = [workout_on(0), workout_on(2), workout_on(1, 'dance', calendar_request_id=str(fixed.id))]
    generated = generate_one(monkeypatch, payload)
    with Session(engine) as session:
        accepted = accept_plan_version(session, generated.version_id)
        performed = next(s for s in accepted.sessions if s.scheduled_date == MONDAY)
        outcome = record_session_outcome(session, performed.id, status='completed')
        outcome_id = outcome.id
        other = accept_next_week(session)
        other_id, other_plan_id = other.id, other.training_plan_id
        session.commit()
    with Session(engine) as session:
        reset = clear_accepted_plan(session, generated.version_id, week_start=MONDAY)
        reset_id = reset.id
        session.commit()
    with Session(engine) as session:
        reset = get_plan_version(session, reset_id)
        assert len(reset.sessions) == 2
        assert any(s.calendar_request_id == fixed.id for s in reset.sessions)
        assert any(get_session_outcome(session, s) and get_session_outcome(session, s).id == outcome_id for s in reset.sessions)
        assert (list_workout_requests(session, MONDAY), list_goals(session), get_weekly_targets(session, MONDAY)) == preserved
        assert get_plan_version(session, other_id).status == 'accepted'
        assert get_active_plan(session).id == other_plan_id
