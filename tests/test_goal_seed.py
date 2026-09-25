from datetime import date

from scripts.seed_structured_goals import SEED_GOALS


def test_seed_is_explicit_reviewed_data_not_weekly_quotas():
    assert len(SEED_GOALS) == 6
    assert [goal.priority for goal in SEED_GOALS] == list(range(1, 7))
    assert all(goal.revision == 1 for goal in SEED_GOALS)
    assert all(goal.target is None for goal in SEED_GOALS)
    assert SEED_GOALS[0].deadline == date(2026, 12, 5)
    assert {goal.focus_key for goal in SEED_GOALS} >= {
        "hyrox.performance", "running.performance", "dance.participation", "glute.hypertrophy", "hip.mobility",
    }
