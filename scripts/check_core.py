"""Reproducible core suite: synthetic data, no application DB or provider calls."""
from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
TESTS = (
    'test_release_demo', 'test_assistant_evaluation', 'test_assistant_model',
    'test_assistant_safety', 'test_assistant_ui', 'test_planning_assistant',
    'test_plan_workflow', 'test_plan_workflow_ui', 'test_planning_lifecycle',
    'test_calendar_completion', 'test_calendar_planning', 'test_training_feedback',
    'test_athlete_state', 'test_scheduling_workflow', 'test_running_policy',
    'test_running_trajectory', 'test_running_outlook_service', 'test_hybrid_outlook',
    'test_joint_schedule', 'test_workout_composer',
    'test_explanation_scope',
    'test_workout_dose_policy', 'test_evidence_rag',
)


def main():
    env = {**os.environ, 'OPENAI_API_KEY': '', 'ASSISTANT_LANGFUSE_ENABLED': 'false'}
    env.pop('GARMIN_CALENDAR_TEST_DATABASE_URL', None)
    return subprocess.call([sys.executable, '-m', 'pytest', '-o', 'addopts=', '-q',
                            *(f'tests/{name}.py' for name in TESTS), '--tb=short'], cwd=ROOT, env=env)


if __name__ == '__main__':
    raise SystemExit(main())
