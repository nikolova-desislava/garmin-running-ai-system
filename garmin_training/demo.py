"""Synthetic workspace shared by the offline demo and bounded live evaluation.

No application database or private files are read. Callers own a new SQLite file.
"""
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from garmin_training.calendar_completion import complete_workout_request
from garmin_training.calendar_request_service import create_workout_request
from garmin_training.db.base import Base
from garmin_training.db.models import PlanVersion
from garmin_training.plan_workflow import PlanConfiguration, WeeklyRhythm, build_plan_preview, accept_plan_preview
from garmin_training.training_profile import save_training_profile
from garmin_training.weekly_targets import week_start_for


def create_demo_workspace(path: Path, *, today: date | None = None):
    """Create once; refuse overwriting any existing file, including real databases."""
    today = today or date.today()
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation also prevents accidentally resetting a running demo.
    with path.open('x'):
        pass
    engine = create_engine(f'sqlite:///{path}')
    factory = sessionmaker(engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    start = week_start_for(today) + timedelta(days=7)
    with factory.begin() as session:
        save_training_profile(session, {
            'legacy_preferences_reviewed': True,
            'mileage': {'average_km_per_week': 18.0, 'period_end': today.isoformat()},
            'recent_run_frequency': {'runs_per_week': 3, 'period_end': today.isoformat()},
            'longest_run': {'distance_km': 8.0, 'performed_on': (today - timedelta(days=7)).isoformat()},
            'running_benchmark': {'distance': '5k', 'elapsed_seconds': 1800, 'kind': 'actual',
                                  'as_of': (today - timedelta(days=14)).isoformat()},
            'gym_access': 'standard_gym',
            'familiarity': {'running': 'some_experience', 'strength': 'experienced', 'hyrox': 'some_experience'},
            'additional_preferences': 'Synthetic demo athlete. General running improvement with strength support.',
        }, expected_revision=0, as_of=today)
        recent = today - timedelta(days=1)
        completed = create_workout_request(session, {
            'week_start': week_start_for(recent), 'request_date': recent,
            'workout': {'activity_type': 'run', 'subtype': 'easy', 'distance_km': 6.0},
        })
        complete_workout_request(session, completed.id, as_of=today, actual_difficulty='harder')
        create_workout_request(session, {
            'week_start': start, 'request_date': start + timedelta(days=5),
            'workout': {'activity_type': 'other', 'description': 'Social climbing', 'intensity': 'moderate'},
        })
        preview = build_plan_preview(session, PlanConfiguration(
            start_date=start, primary_goal='running.performance', secondary_goal='hyrox.performance',
            rhythm=WeeklyRhythm(run_days=3, strength_days=2)), cutoff=today)
        accept_plan_preview(session, preview, as_of=today)
        assert len(session.scalars(select(PlanVersion)).all()) == 4
    return engine, factory, start


class OfflineDemoModel:
    """Clearly labelled scripted responses; never a substitute for live-model evaluation."""
    model_name = 'offline-scripted-demo'
    usage = {}

    def decide(self, question, context, selected, history, memory):
        from garmin_training.assistant_contracts import AssistantDecision
        return AssistantDecision(action='explain_workout' if selected else 'inspect_week')

    def answer(self, question, context, selected, evidence, history, **kwargs):
        from garmin_training.assistant_contracts import AssistantAnswer, AssistantSection
        detail = (f"{selected['name']}: {selected['purpose']}" if selected else
                  f"This saved week contains {len(context.workouts)} prescriptions. Its focus is {context.plan_focus}.")
        return AssistantAnswer(
            answer=f'Offline scripted demo — no LLM request was made. {detail}',
            response_type='workout_explanation' if selected else 'plan_audit',
            sections=(AssistantSection(kind='plan_facts', heading='Saved synthetic plan', content=detail),),
            limitations=('This demonstrates context and persistence, not live AI answer quality.',),
        )

    def select(self, *args, **kwargs):
        from garmin_training.assistant_contracts import CandidateSelection
        return CandidateSelection(action='no_change', rationale='Offline demo: no live model selection.')
