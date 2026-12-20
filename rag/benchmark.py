"""Benchmark schema and evaluation harness for the four configurations.

The River Severn benchmark items live in ``corpus/benchmark.json`` and are
authored against the verified corpus/graph/structured facts in
``corpus/`` -- gold evidence IDs must resolve to real evidence, never
invented.  This module defines the schema/validation and a deterministic
harness so the *same* items are scored identically for configurations
A-D.  Synthetic items in unit tests verify the harness arithmetic only.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Mapping, Sequence

from .answer import Answer, ExtractiveAnswerComposer
from .configurations import RetrievalConfig
from .evidence import RetrievalQuery
from .retrievers import Retriever


class QuestionType(str, Enum):
    FACTUAL = "factual"
    STRUCTURED_NUMERICAL = "structured_numerical"
    GEOGRAPHIC_RELATIONSHIP = "geographic_relationship"
    TEMPORAL = "temporal"
    STATION = "station"
    COMPARISON = "comparison"
    MULTI_HOP = "multi_hop"
    MULTIPLE_EVIDENCE = "multiple_evidence"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


@dataclass(frozen=True)
class BenchmarkItem:
    item_id: str
    question: str
    question_type: QuestionType
    reference_answer: str
    gold_evidence_ids: tuple[str, ...] = ()
    multi_hop: bool = False
    acceptable_answers: tuple[str, ...] = ()
    station_id: str | None = None
    # Phrases an extractive answer must contain (normalized substring
    # match).  This is the defensible automatic scorer for verbatim-excerpt
    # answers, where normalized exact match would mark every excerpt wrong.
    key_phrases: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.item_id, str) or not self.item_id.strip():
            raise ValueError("item_id must be non-empty")
        if not self.question.strip():
            raise ValueError(f"item {self.item_id!r}: question must be non-empty")
        if not self.reference_answer.strip():
            raise ValueError(f"item {self.item_id!r}: reference_answer must be non-empty")
        if not isinstance(self.question_type, QuestionType):
            object.__setattr__(self, "question_type", QuestionType(self.question_type))
        gold = tuple(self.gold_evidence_ids)
        if len(gold) != len(set(gold)):
            raise ValueError(f"item {self.item_id!r}: duplicate gold evidence ids")
        if any(not str(g).strip() for g in gold):
            raise ValueError(f"item {self.item_id!r}: gold evidence ids must be non-empty")
        object.__setattr__(self, "gold_evidence_ids", gold)
        object.__setattr__(self, "key_phrases", tuple(self.key_phrases))
        if any(not str(k).strip() for k in self.key_phrases):
            raise ValueError(f"item {self.item_id!r}: key phrases must be non-empty")
        if (
            self.question_type is not QuestionType.INSUFFICIENT_EVIDENCE
            and not gold
        ):
            raise ValueError(
                f"item {self.item_id!r}: gold_evidence_ids required except for "
                "insufficient_evidence items"
            )
        if self.question_type is QuestionType.MULTI_HOP and not self.multi_hop:
            raise ValueError(
                f"item {self.item_id!r}: multi_hop question_type requires multi_hop=True"
            )
        if self.multi_hop and len(gold) < 2:
            raise ValueError(
                f"item {self.item_id!r}: multi-hop items need at least two gold "
                "evidence ids (the hops)"
            )


def validate_benchmark(items: Sequence[BenchmarkItem]) -> None:
    """Whole-benchmark checks: non-empty, unique item ids."""

    if not items:
        raise ValueError("benchmark must contain at least one item")
    ids = [item.item_id for item in items]
    if len(ids) != len(set(ids)):
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        raise ValueError(f"duplicate benchmark item ids: {duplicates}")


def normalize_answer(text: str) -> str:
    """Lowercase, strip punctuation/citations, collapse whitespace."""

    without_citations = re.sub(r"\[E\d+\]", " ", text)
    alphanumeric = re.sub(r"[^a-z0-9 ]+", " ", without_citations.lower())
    return " ".join(alphanumeric.split())


def answer_is_correct(
    item: BenchmarkItem,
    answer: Answer,
    *,
    manual_labels: Mapping[str, bool | float] | None = None,
) -> float:
    """1.0/0.0 (or a manual partial score) for one item.

    Supplied manual labels win.  Otherwise, when the item carries
    ``key_phrases``, the answer is correct iff every normalized key phrase
    appears in it (the extractive-answer route).  Failing both, normalized
    exact match against the reference/acceptable answers is used; it is
    strict by design and will mark paraphrases wrong, which must be
    reported, not hidden.  An insufficient-evidence item is correct iff
    the composer refused (no citations) -- key phrases are not used there.
    """

    if manual_labels is not None and item.item_id in manual_labels:
        value = float(manual_labels[item.item_id])
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"manual label for {item.item_id!r} must be within [0, 1]")
        return value
    if item.question_type is QuestionType.INSUFFICIENT_EVIDENCE:
        return 1.0 if not answer.citations else 0.0
    if item.key_phrases:
        normalized = normalize_answer(answer.text)
        return 1.0 if all(
            normalize_answer(phrase) in normalized for phrase in item.key_phrases
        ) else 0.0
    candidates = {normalize_answer(item.reference_answer)}
    candidates.update(normalize_answer(a) for a in item.acceptable_answers)
    return 1.0 if normalize_answer(answer.text) in candidates else 0.0


@dataclass(frozen=True)
class ItemResult:
    item_id: str
    retrieved_evidence_ids: tuple[str, ...]
    cited_evidence_ids: tuple[str, ...]
    retrieval_precision: float
    retrieval_recall: float
    citation_correctness: float
    answer_correctness: float
    multi_hop: bool
    sufficient: bool
    latency_seconds: float


@dataclass(frozen=True)
class BenchmarkResult:
    config: RetrievalConfig | None
    items: tuple[ItemResult, ...]
    retrieval_precision: float
    retrieval_recall: float
    citation_correctness: float
    answer_accuracy: float
    multi_hop_accuracy: float | None  # None when no multi-hop items
    mean_latency_seconds: float
    total_latency_seconds: float
    by_question_type: Mapping[str, float] = field(default_factory=dict)


def _precision_recall(retrieved: Sequence[str], gold: Sequence[str]) -> tuple[float, float]:
    """Set precision/recall; empty-gold convention documented in README."""

    retrieved_set, gold_set = set(retrieved), set(gold)
    if not gold_set:
        # Insufficient-evidence item: correct iff nothing was retrieved.
        value = 1.0 if not retrieved_set else 0.0
        return value, value
    hits = len(retrieved_set & gold_set)
    precision = hits / len(retrieved_set) if retrieved_set else 0.0
    recall = hits / len(gold_set)
    return precision, recall


def _citation_correctness(cited: Sequence[str], gold: Sequence[str]) -> float:
    if not cited:
        return 1.0 if not gold else 0.0
    gold_set = set(gold)
    return sum(1 for evidence_id in cited if evidence_id in gold_set) / len(cited)


def evaluate_retriever(
    retriever: Retriever,
    items: Sequence[BenchmarkItem],
    *,
    composer: ExtractiveAnswerComposer | None = None,
    top_k: int = 5,
    manual_labels: Mapping[str, bool | float] | None = None,
    timer: Callable[[], float] = time.perf_counter,
    config: RetrievalConfig | None = None,
) -> BenchmarkResult:
    """Run one configuration over the benchmark.

    ``timer`` is injected so latency is deterministic in tests and
    honestly measured (retrieve + compose) in real runs.
    """

    validate_benchmark(items)
    composer = composer or ExtractiveAnswerComposer()
    results: list[ItemResult] = []
    for item in items:
        query = RetrievalQuery(text=item.question, station_id=item.station_id)
        start = timer()
        evidence = retriever.retrieve(query, top_k=top_k)
        answer = composer.compose(item.question, evidence)
        latency = timer() - start
        if latency < 0:
            raise ValueError("timer must be monotonic non-decreasing")
        retrieved_ids = tuple(e.evidence_id for e in evidence)
        precision, recall = _precision_recall(retrieved_ids, item.gold_evidence_ids)
        results.append(
            ItemResult(
                item_id=item.item_id,
                retrieved_evidence_ids=retrieved_ids,
                cited_evidence_ids=answer.cited_evidence_ids,
                retrieval_precision=precision,
                retrieval_recall=recall,
                citation_correctness=_citation_correctness(
                    answer.cited_evidence_ids, item.gold_evidence_ids
                ),
                answer_correctness=answer_is_correct(
                    item, answer, manual_labels=manual_labels
                ),
                multi_hop=item.multi_hop,
                sufficient=answer.sufficient,
                latency_seconds=latency,
            )
        )

    def mean(values: Sequence[float]) -> float:
        return sum(values) / len(values) if values else 0.0

    multi_hop = [r for r in results if r.multi_hop]
    by_type: dict[str, list[float]] = {}
    for item, result in zip(items, results):
        by_type.setdefault(item.question_type.value, []).append(result.answer_correctness)
    return BenchmarkResult(
        config=config,
        items=tuple(results),
        retrieval_precision=mean([r.retrieval_precision for r in results]),
        retrieval_recall=mean([r.retrieval_recall for r in results]),
        citation_correctness=mean([r.citation_correctness for r in results]),
        answer_accuracy=mean([r.answer_correctness for r in results]),
        multi_hop_accuracy=(
            mean([r.answer_correctness for r in multi_hop]) if multi_hop else None
        ),
        mean_latency_seconds=mean([r.latency_seconds for r in results]),
        total_latency_seconds=sum(r.latency_seconds for r in results),
        by_question_type={kind: mean(v) for kind, v in sorted(by_type.items())},
    )


def evaluate_configurations(
    retrievers: Mapping[RetrievalConfig, Retriever],
    items: Sequence[BenchmarkItem],
    *,
    composer: ExtractiveAnswerComposer | None = None,
    top_k: int = 5,
    manual_labels: Mapping[str, bool | float] | None = None,
    timer: Callable[[], float] = time.perf_counter,
) -> dict[RetrievalConfig, BenchmarkResult]:
    """Score every supplied configuration on the *same* benchmark items."""

    if not retrievers:
        raise ValueError("at least one configuration retriever is required")
    validate_benchmark(items)
    return {
        config: evaluate_retriever(
            retriever,
            items,
            composer=composer,
            top_k=top_k,
            manual_labels=manual_labels,
            timer=timer,
            config=config,
        )
        for config, retriever in retrievers.items()
    }
