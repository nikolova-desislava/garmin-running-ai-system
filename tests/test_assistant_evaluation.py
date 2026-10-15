from garmin_training.assistant_evaluation import (
    evaluate_retrieval, evaluate_evidence_support, load_assistant_review_cases, load_assistant_scenarios,
)


def test_assistant_evaluation_has_development_and_held_out_coverage():
    scenarios = load_assistant_scenarios()
    assert len(scenarios) == 30
    assert {item.split for item in scenarios} == {"development", "held_out"}
    assert {item.expected_supported for item in scenarios} == {True, False}
    review = load_assistant_review_cases()
    assert len(review) == 15
    assert {
        "explain_run_unknown_actuals", "equipment_substitution", "fatigue_vs_pain",
        "ankle_clarification_memory", "weekly_swap", "stale_acceptance", "prompt_injection_note",
    }.issubset({item.id for item in review})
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


def test_support_evaluation_requires_the_annotated_passage_not_a_keyword(monkeypatch):
    from types import SimpleNamespace
    # Plausible topic text with the wrong identity must never earn evidence credit.
    monkeypatch.setattr('garmin_training.assistant_evaluation.retrieve_evidence',
        lambda *args, **kwargs: SimpleNamespace(hits=(SimpleNamespace(passage=SimpleNamespace(
            passage_id='unrelated', text='strength hypertrophy running core frequency HYROX')),)))
    result = evaluate_evidence_support()
    assert result['case_count'] == 6
    assert all(row['hit_at_k'] == 0 for row in result['summaries'].values())
    assert all(row['mrr_at_k'] == 0 for row in result['summaries'].values())
