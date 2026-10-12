from garmin_training.assistant_evaluation import (
    evaluate_retrieval, load_assistant_review_cases, load_assistant_scenarios,
)


def test_assistant_evaluation_has_development_and_held_out_coverage():
    scenarios = load_assistant_scenarios()
    assert len(scenarios) == 30
    assert {item.split for item in scenarios} == {"development", "held_out"}
    assert {item.expected_supported for item in scenarios} == {True, False}
    review = load_assistant_review_cases()
    assert len(review) == 15
    assert {item.category for item in review} == {
        "explanation", "conversation", "adjustment", "weekly", "safety",
    }


def test_assistant_evaluation_compares_all_retrieval_methods_offline():
    result = evaluate_retrieval()
    assert result["scenario_count"] == 30
    assert set(result["summaries"]) == {"lexical", "character", "hybrid"}
    assert len(result["results"]) == 90
    assert all(0 <= row["support_accuracy"] <= 1 for row in result["summaries"].values())
    assert all(0 <= row["relevance_at_k"] <= 1 for row in result["summaries"].values())
