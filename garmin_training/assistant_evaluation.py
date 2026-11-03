"""Offline retrieval evaluation for the evidence-grounded planning assistant."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from garmin_training.evidence_rag import retrieve_evidence, passages_for_source_refs, corpus_hash


EVALUATOR_VERSION = "assistant-retrieval-eval-v1"
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCENARIOS = ROOT / "evaluations" / "assistant" / "scenarios.yaml"
DEFAULT_REVIEW_CASES = ROOT / "evaluations" / "assistant" / "explanation_review_cases.yaml"
DEFAULT_SUPPORT_CASES = ROOT / "evaluations" / "assistant" / "evidence_support.yaml"


class EvidenceSupportCase(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)
    id: str
    query: str
    source_refs: tuple[str, ...] = Field(min_length=1)
    rationale: str
    answer_boundary: str


def evaluate_evidence_support(path: Path = DEFAULT_SUPPORT_CASES, *, top_k: int = 5) -> dict:
    """Exact passage annotations, not keyword hits or automatic claim entailment."""
    raw = yaml.safe_load(path.read_text())
    if raw.get('version') != 1:
        raise ValueError('Unsupported evidence-support case version')
    cases = tuple(EvidenceSupportCase.model_validate(row) for row in raw['cases'])
    if len({case.id for case in cases}) != len(cases):
        raise ValueError('Evidence-support case IDs must be unique')
    rows = []
    for case in cases:
        expected = passages_for_source_refs(case.source_refs)
        if len(expected) != len(case.source_refs):
            raise ValueError(f'{case.id}: every annotation must resolve to a distinct passage')
        gold = {passage.passage_id for passage in expected}
        for method in ('lexical', 'character', 'hybrid'):
            retrieved = retrieve_evidence(case.query, method=method, limit=top_k)
            ranks = [rank for rank, hit in enumerate(retrieved.hits, 1) if hit.passage.passage_id in gold]
            rows.append({**case.model_dump(mode='json'), 'method': method, 'hit_at_k': bool(ranks),
                         'reciprocal_rank': 1 / min(ranks) if ranks else 0,
                         'annotated_recall_at_k': len(ranks) / len(gold),
                         'expected_passage_ids': sorted(gold),
                         'retrieved_passage_ids': [hit.passage.passage_id for hit in retrieved.hits]})
    summaries = {}
    for method in ('lexical', 'character', 'hybrid'):
        values = [row for row in rows if row['method'] == method]
        summaries[method] = {name: sum(row[field] for row in values) / len(values) if values else 0
                             for name, field in [('hit_at_k', 'hit_at_k'), ('mrr_at_k', 'reciprocal_rank'),
                                                 ('annotated_recall_at_k', 'annotated_recall_at_k')]}
    return {'annotation_status': raw['annotation_status'], 'corpus_hash': corpus_hash(),
            'top_k': top_k, 'case_count': len(cases), 'summaries': summaries, 'results': rows}


class RetrievalScenario(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    id: str = Field(min_length=1)
    split: Literal["development", "held_out"]
    query: str = Field(min_length=1)
    expected_supported: bool
    expected_any_terms: tuple[str, ...] = ()

    @field_validator("expected_any_terms", mode="before")
    @classmethod
    def normalize_terms(cls, value):
        return tuple(str(item).strip().lower() for item in (value or ()))

    @model_validator(mode="after")
    def validate_annotation(self):
        if self.expected_supported and not self.expected_any_terms:
            raise ValueError("Supported cases require at least one relevance term")
        if not self.expected_supported and self.expected_any_terms:
            raise ValueError("Unsupported cases cannot define relevance terms")
        return self


class AssistantReviewCase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    id: str = Field(min_length=1)
    category: Literal["explanation", "conversation", "adjustment", "weekly", "safety"]
    prompt: str = Field(min_length=1)
    fixture: str = Field(min_length=1)
    expected: tuple[str, ...] = Field(min_length=1)
    critical_failures: tuple[str, ...] = ()


def load_assistant_scenarios(path: Path = DEFAULT_SCENARIOS) -> tuple[RetrievalScenario, ...]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if raw.get("version") != 1:
        raise ValueError("Unsupported assistant evaluation scenario version")
    scenarios = tuple(RetrievalScenario.model_validate(item) for item in raw.get("scenarios", ()))
    if len({item.id for item in scenarios}) != len(scenarios):
        raise ValueError("Assistant evaluation scenario IDs must be unique")
    return scenarios


def load_assistant_review_cases(path: Path = DEFAULT_REVIEW_CASES) -> tuple[AssistantReviewCase, ...]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if raw.get("version") != 1:
        raise ValueError("Unsupported assistant review-case version")
    cases = tuple(AssistantReviewCase.model_validate(item) for item in raw.get("cases", ()))
    if len({item.id for item in cases}) != len(cases):
        raise ValueError("Assistant review-case IDs must be unique")
    return cases


def evaluate_retrieval(
    scenarios: tuple[RetrievalScenario, ...] | None = None,
    *,
    methods: tuple[Literal["lexical", "character", "hybrid"], ...] = ("lexical", "character", "hybrid"),
    top_k: int = 5,
) -> dict:
    cases = scenarios or load_assistant_scenarios()
    results = []
    for method in methods:
        for case in cases:
            retrieval = retrieve_evidence(case.query, method=method, limit=top_k)
            haystack = " ".join(
                f"{hit.passage.title} {hit.passage.section} {hit.passage.text}" for hit in retrieval.hits
            ).lower()
            relevance_hit = (
                any(term in haystack for term in case.expected_any_terms)
                if case.expected_supported else not retrieval.hits
            )
            support_match = retrieval.unsupported != case.expected_supported
            results.append({
                "id": case.id,
                "split": case.split,
                "method": method,
                "expected_supported": case.expected_supported,
                "reported_supported": not retrieval.unsupported,
                "support_match": support_match,
                "relevance_hit_at_k": relevance_hit,
                "top_passage_ids": [hit.passage.passage_id for hit in retrieval.hits],
                "top_scores": [round(hit.score, 6) for hit in retrieval.hits],
            })
    summaries = {}
    for method in methods:
        rows = [item for item in results if item["method"] == method]
        summaries[method] = {
            "cases": len(rows),
            "support_accuracy": sum(item["support_match"] for item in rows) / len(rows) if rows else 0,
            "relevance_at_k": sum(item["relevance_hit_at_k"] for item in rows) / len(rows) if rows else 0,
        }
    return {
        "evaluator_version": EVALUATOR_VERSION,
        "top_k": top_k,
        "scenario_count": len(cases),
        "summaries": summaries,
        "results": results,
    }


__all__ = [
    "DEFAULT_SCENARIOS", "EVALUATOR_VERSION", "RetrievalScenario",
    "AssistantReviewCase", "DEFAULT_REVIEW_CASES", "evaluate_retrieval",
    "load_assistant_review_cases", "load_assistant_scenarios",
]
