"""Extractive, citation-bound answer composition.

The default composer performs no synthesis: every factual line is a
verbatim excerpt of one evidence item followed by its ``[E#]`` citation.
When no evidence meets the score threshold it says so explicitly instead
of answering from model memory.  An LLM may be plugged in only through
the :class:`AnswerGenerator` protocol -- no API, vendor, or key is assumed
-- and its output must still pass citation validation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol, Sequence, runtime_checkable

from .evidence import Evidence

INSUFFICIENT_EVIDENCE_TEXT = (
    "Insufficient evidence to answer this question from the retrieved sources."
)

_CITATION_RE = re.compile(r"\[(E\d+)\]")


@dataclass(frozen=True)
class Citation:
    label: str  # "E1", "E2", ... in answer order
    evidence_id: str
    source_kind: str
    title: str | None = None
    source: str | None = None
    date: str | None = None
    url: str | None = None


@dataclass(frozen=True)
class Answer:
    question: str
    text: str
    citations: tuple[Citation, ...]
    evidence: tuple[Evidence, ...]  # evidence actually cited, in label order
    sufficient: bool

    @property
    def cited_evidence_ids(self) -> tuple[str, ...]:
        return tuple(citation.evidence_id for citation in self.citations)


@runtime_checkable
class AnswerGenerator(Protocol):
    """Optional LLM interface. Implementations must cite as [E1], [E2], ...

    numbering the supplied evidence in order, and must return
    ``INSUFFICIENT_EVIDENCE_TEXT`` (or equivalent refusal) when the
    evidence does not support an answer.  No implementation is provided
    or assumed by this package.
    """

    def generate(self, question: str, evidence: Sequence[Evidence]) -> str:
        ...


def _excerpt(text: str, max_chars: int) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= max_chars:
        return collapsed
    cut = collapsed[:max_chars].rsplit(" ", 1)[0].rstrip(" ,;:")
    return cut + "…"


class ExtractiveAnswerComposer:
    """Verbatim-excerpt answers with [E#] citations; no uncited synthesis."""

    def __init__(
        self,
        *,
        min_score: float = 0.0,
        max_evidence: int = 5,
        max_chars_per_evidence: int = 400,
    ) -> None:
        if max_evidence <= 0:
            raise ValueError("max_evidence must be positive")
        if max_chars_per_evidence <= 0:
            raise ValueError("max_chars_per_evidence must be positive")
        self.min_score = min_score
        self.max_evidence = max_evidence
        self.max_chars_per_evidence = max_chars_per_evidence

    def compose(self, question: str, evidence: Sequence[Evidence]) -> Answer:
        if not question.strip():
            raise ValueError("question must be non-empty")
        # Deduplicate by id (first/highest-ranked copy wins), then threshold.
        seen: set[str] = set()
        selected: list[Evidence] = []
        for item in evidence:
            if item.evidence_id in seen:
                continue
            seen.add(item.evidence_id)
            if item.score >= self.min_score:
                selected.append(item)
            if len(selected) >= self.max_evidence:
                break
        if not selected:
            return Answer(
                question=question,
                text=INSUFFICIENT_EVIDENCE_TEXT,
                citations=(),
                evidence=(),
                sufficient=False,
            )
        lines = ["Based on the retrieved evidence:"]
        citations: list[Citation] = []
        for index, item in enumerate(selected, start=1):
            label = f"E{index}"
            lines.append(f"- {_excerpt(item.text, self.max_chars_per_evidence)} [{label}]")
            citations.append(
                Citation(
                    label=label,
                    evidence_id=item.evidence_id,
                    source_kind=item.source_kind.value,
                    title=item.title,
                    source=item.source,
                    date=item.date.isoformat() if item.date is not None else None,
                    url=item.url,
                )
            )
        return Answer(
            question=question,
            text="\n".join(lines),
            citations=tuple(citations),
            evidence=tuple(selected),
            sufficient=True,
        )


def validate_citations(text: str, evidence: Sequence[Evidence]) -> list[str]:
    """Return citation problems in generated text ([] means valid).

    Every ``[E#]`` must reference supplied evidence (1-based, in order),
    and a non-refusal answer must cite at least one item.  This checks
    citation *form*, not factual support -- that remains human/benchmark
    judgement.
    """

    problems: list[str] = []
    labels = _CITATION_RE.findall(text)
    for label in labels:
        index = int(label[1:])
        if index < 1 or index > len(evidence):
            problems.append(f"citation [{label}] has no corresponding evidence")
    if not labels and INSUFFICIENT_EVIDENCE_TEXT not in text:
        problems.append("answer contains no citations")
    return problems
