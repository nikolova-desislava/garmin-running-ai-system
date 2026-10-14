"""Versioned local retrieval over the project's reviewed training evidence.

The corpus is intentionally small and inspectable.  Personal training records
never enter this index; they are loaded through typed application services.
"""

from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import math
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


CORPUS_VERSION = "training-evidence-rag-v3"
ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_DIR = ROOT / "knowledge" / "evidence_sources"
CORPUS_PATHS = (
    EVIDENCE_DIR / "sources.md",
    EVIDENCE_DIR / "source_registry_v1.md",
    *(sorted((EVIDENCE_DIR / "extracted").glob("*.md"))),
    ROOT / "docs" / "training_policy_evidence.md",
    ROOT / "docs" / "workout_composition_evidence.md",
    ROOT / "docs" / "running_policy_research_2026_10.md",
)
URL_RE = re.compile(r"https?://[^)\s>]+")
HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
WORD_RE = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)?")
OUT_OF_SCOPE_RE = re.compile(
    r"\b(prescription medication|which medication|surgery technique|pregnan(?:cy|t)|"
    r"renal disease|kidney disease|clinical meal plan)\b",
    re.IGNORECASE,
)


class EvidenceContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EvidencePassage(EvidenceContract):
    passage_id: Annotated[str, Field(min_length=12)]
    corpus_version: Literal["training-evidence-rag-v3"] = CORPUS_VERSION
    source_path: str
    title: str
    section: str
    text: str
    urls: tuple[str, ...] = ()
    source_kind: Literal["source_index", "source_registry", "evidence_note", "policy_review"]
    access_level: Literal["unknown", "abstract", "full_text", "official", "authored_summary"] = "unknown"
    limitations: tuple[str, ...] = ()
    content_hash: str

    @field_validator("title", "section", "text", mode="before")
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_identity(self):
        if not self.text:
            raise ValueError("Evidence passages cannot be empty")
        return self


class EvidenceHit(EvidenceContract):
    passage: EvidencePassage
    score: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    lexical_score: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    character_score: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    matched_terms: tuple[str, ...] = ()


class RetrievalResult(EvidenceContract):
    query: str
    method: Literal["lexical", "character", "hybrid"]
    corpus_hash: str
    hits: tuple[EvidenceHit, ...]
    unsupported: bool


def _kind(path: Path) -> str:
    if path.name == "sources.md":
        return "source_index"
    if path.name == "source_registry_v1.md":
        return "source_registry"
    if path.parent.name == "docs":
        return "policy_review"
    return "evidence_note"


def _access(text: str, kind: str) -> str:
    lowered = text.lower()
    if "access: full" in lowered or "full article" in lowered or "full position stand" in lowered:
        return "full_text"
    if "access: abstract" in lowered or "pubmed abstract" in lowered:
        return "abstract"
    if "official" in lowered and ("rulebook" in lowered or "guidance" in lowered or "position stand" in lowered):
        return "official"
    if kind in {"source_index", "source_registry"}:
        return "authored_summary"
    return "unknown"


def _limitations(text: str) -> tuple[str, ...]:
    values = []
    for line in text.splitlines():
        cleaned = line.strip().lstrip("- ").strip()
        if cleaned.lower().startswith(("caveat", "limitation", "boundary")):
            values.append(cleaned)
    return tuple(dict.fromkeys(values))


def _sections(path: Path) -> list[tuple[str, str, str]]:
    title = path.stem.replace("_", " ").title()
    hierarchy: dict[int, str] = {}
    current_heading = title
    buffer: list[str] = []
    result: list[tuple[str, str, str]] = []

    def flush():
        text = "\n".join(buffer).strip()
        if text and len(WORD_RE.findall(text)) >= 10:
            result.append((title, current_heading, text))

    for line in path.read_text(encoding="utf-8").splitlines():
        match = HEADING_RE.match(line)
        if not match:
            buffer.append(line)
            continue
        flush()
        buffer.clear()
        level, heading = len(match.group(1)), match.group(2).strip()
        hierarchy[level] = heading
        for old in tuple(hierarchy):
            if old > level:
                hierarchy.pop(old)
        if level == 1:
            title = heading
        current_heading = " / ".join(hierarchy[key] for key in sorted(hierarchy))
    flush()
    return result


@lru_cache(maxsize=1)
def load_evidence_corpus() -> tuple[EvidencePassage, ...]:
    passages: list[EvidencePassage] = []
    for path in CORPUS_PATHS:
        if not path.exists() or path.name == "README.md":
            continue
        kind = _kind(path)
        for ordinal, (title, section, text) in enumerate(_sections(path)):
            digest = sha256(text.encode("utf-8")).hexdigest()
            identity = sha256(f"{path.relative_to(ROOT)}:{section}:{ordinal}:{digest}".encode()).hexdigest()[:24]
            passages.append(EvidencePassage(
                passage_id=f"ev-{identity}", source_path=str(path.relative_to(ROOT)),
                title=title, section=section, text=text, urls=tuple(dict.fromkeys(URL_RE.findall(text))),
                source_kind=kind, access_level=_access(text, kind), limitations=_limitations(text),
                content_hash=digest,
            ))
    return tuple(passages)


def corpus_hash(passages: tuple[EvidencePassage, ...] | None = None) -> str:
    items = passages or load_evidence_corpus()
    return sha256("\n".join(f"{item.passage_id}:{item.content_hash}" for item in items).encode()).hexdigest()


def _terms(value: str) -> set[str]:
    return {word for word in WORD_RE.findall(value.lower()) if len(word) > 2}


def retrieve_evidence(
    query: str,
    *,
    limit: int = 6,
    method: Literal["lexical", "character", "hybrid"] = "hybrid",
    passages: tuple[EvidencePassage, ...] | None = None,
) -> RetrievalResult:
    """Search reviewed passages. Character n-grams add paraphrase tolerance.

    This local vector-style signal is not presented as a learned embedding model.
    Retrieval variants are kept explicit so evaluations can compare them.
    """
    query = query.strip()
    if not query:
        raise ValueError("Evidence query cannot be empty")
    if not 1 <= limit <= 20:
        raise ValueError("Evidence result limit must be between 1 and 20")
    # Policy-review documents are available for exact saved-lineage lookup,
    # but their broad audit prose would duplicate reviewed evidence notes and
    # reduce precision in ordinary question retrieval.
    corpus = passages or tuple(
        item for item in load_evidence_corpus() if item.source_kind != "policy_review"
    )
    if OUT_OF_SCOPE_RE.search(query):
        return RetrievalResult(
            query=query, method=method, corpus_hash=corpus_hash(corpus), hits=(), unsupported=True,
        )
    if not corpus:
        return RetrievalResult(query=query, method=method, corpus_hash=corpus_hash(corpus), hits=(), unsupported=True)
    texts = [f"{item.title} {item.section} {item.text}" for item in corpus]
    word = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), sublinear_tf=True, stop_words="english")
    char = TfidfVectorizer(lowercase=True, analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
    word_matrix = word.fit_transform(texts)
    char_matrix = char.fit_transform(texts)
    # Keep absolute cosine values. Per-query max normalization would make the
    # strongest irrelevant match look perfectly relevant and defeat the
    # unsupported-answer threshold.
    lexical = [float(value) for value in cosine_similarity(word.transform([query]), word_matrix)[0]]
    characters = [float(value) for value in cosine_similarity(char.transform([query]), char_matrix)[0]]
    query_terms = _terms(query)
    hits = []
    for index, item in enumerate(corpus):
        score = lexical[index] if method == "lexical" else characters[index] if method == "character" else (
            0.62 * lexical[index] + 0.38 * characters[index]
        )
        if math.isclose(score, 0.0):
            continue
        hits.append(EvidenceHit(
            passage=item, score=score, lexical_score=lexical[index], character_score=characters[index],
            matched_terms=tuple(sorted(query_terms & _terms(texts[index])))[:20],
        ))
    hits.sort(key=lambda item: (-item.score, item.passage.passage_id))
    selected = tuple(hits[:limit])
    # A weak character-only resemblance should not be presented as supporting evidence.
    supported = bool(selected and (selected[0].lexical_score >= 0.10 or selected[0].score >= 0.14))
    return RetrievalResult(
        query=query, method=method, corpus_hash=corpus_hash(corpus),
        hits=selected if supported else (), unsupported=not supported,
    )


def passage_map() -> dict[str, EvidencePassage]:
    return {item.passage_id: item for item in load_evidence_corpus()}


def _slug(value: str) -> str:
    value = value.lower().replace("—", "-")
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    return value


def passages_for_source_refs(
    refs: tuple[str, ...] | list[str],
    *,
    passages: tuple[EvidencePassage, ...] | None = None,
) -> tuple[EvidencePassage, ...]:
    """Resolve explicit ``path#heading`` policy lineage without fuzzy matching."""
    corpus = passages or load_evidence_corpus()
    resolved = []
    for ref in refs:
        path, separator, anchor = ref.partition("#")
        if not separator:
            continue
        candidates = [item for item in corpus if item.source_path == path]
        normalized_anchor = _slug(anchor)
        matched = next((item for item in candidates
                        if _slug(item.section.split(" / ")[-1]) == normalized_anchor), None)
        if matched is not None and matched.passage_id not in {item.passage_id for item in resolved}:
            resolved.append(matched)
    return tuple(resolved)


__all__ = [
    "CORPUS_VERSION", "EvidenceHit", "EvidencePassage", "RetrievalResult",
    "corpus_hash", "load_evidence_corpus", "passage_map", "passages_for_source_refs",
    "retrieve_evidence",
]
