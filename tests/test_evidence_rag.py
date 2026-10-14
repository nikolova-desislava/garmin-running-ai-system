from garmin_training.evidence_rag import (
    CORPUS_VERSION, corpus_hash, load_evidence_corpus, passages_for_source_refs, retrieve_evidence,
)


def test_evidence_corpus_is_versioned_stable_and_excludes_personal_data():
    passages = load_evidence_corpus()
    assert len(passages) >= 20
    assert len({item.passage_id for item in passages}) == len(passages)
    assert all(item.corpus_version == CORPUS_VERSION for item in passages)
    assert all(item.source_path.startswith(("knowledge/evidence_sources/", "docs/")) for item in passages)
    assert all(item.source_path in {
        "docs/training_policy_evidence.md", "docs/workout_composition_evidence.md",
        "docs/running_policy_research_2026_10.md",
    } for item in passages if item.source_path.startswith("docs/"))
    assert all("data/" not in item.source_path for item in passages)
    assert len(corpus_hash(passages)) == 64


def test_hybrid_retrieval_finds_relevant_reviewed_evidence():
    result = retrieve_evidence("Does strength training help running economy?")
    assert not result.unsupported
    assert result.hits
    combined = " ".join(
        f"{item.passage.title} {item.passage.section} {item.passage.text}" for item in result.hits[:3]
    ).lower()
    assert "strength" in combined
    assert "running" in combined
    assert all(0 <= item.score <= 1 for item in result.hits)


def test_irrelevant_query_returns_explicitly_unsupported_result():
    result = retrieve_evidence("quantum banana teleportation")
    assert result.unsupported
    assert result.hits == ()


def test_retrieval_variants_remain_explicit_for_offline_comparison():
    lexical = retrieve_evidence("taper training volume", method="lexical")
    character = retrieve_evidence("taper training volume", method="character")
    assert lexical.method == "lexical"
    assert character.method == "character"
    assert lexical.corpus_hash == character.corpus_hash


def test_explicit_policy_reference_resolves_without_fuzzy_retrieval():
    passages = passages_for_source_refs((
        "docs/workout_composition_evidence.md#w03--general-resistance-training",
    ))
    assert len(passages) == 1
    assert passages[0].source_path == "docs/workout_composition_evidence.md"
    assert "General resistance training" in passages[0].section
