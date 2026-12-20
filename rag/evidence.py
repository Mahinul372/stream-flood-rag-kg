"""Evidence records shared by every retrieval configuration.

An ``Evidence`` item is the unit of provenance: whatever the source
(vector chunk, structured SQL-style record, graph neighbourhood), it
carries its identity, kind, text, and title/source/date/URL/station/time
metadata so answers can cite it and benchmarks can score it.  Real
evidence is the River Severn corpus in ``corpus/`` (EA / Met Office /
Flood Forecasting Centre metadata and short snippets, with per-document
rights); synthetic evidence remains unit-test fixture data only.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from enum import Enum
from typing import Mapping


class SourceKind(str, Enum):
    VECTOR = "vector"
    SQL = "sql"
    GRAPH = "graph"


@dataclass(frozen=True)
class Evidence:
    evidence_id: str
    source_kind: SourceKind
    text: str
    title: str | None = None
    source: str | None = None  # reporting organization / dataset, not the index
    date: date | datetime | None = None  # publication date of the source item
    url: str | None = None
    station_id: str | None = None
    timestamp: datetime | None = None  # observation/event time, if applicable
    score: float = 0.0
    metadata: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.evidence_id, str) or not self.evidence_id.strip():
            raise ValueError("evidence_id must be a non-empty string")
        if not isinstance(self.text, str) or not self.text.strip():
            raise ValueError("evidence text must be non-empty")
        if not isinstance(self.source_kind, SourceKind):
            object.__setattr__(self, "source_kind", SourceKind(self.source_kind))
        score = float(self.score)
        if not math.isfinite(score):
            raise ValueError(f"score must be finite, got {score!r}")
        object.__setattr__(self, "score", score)
        if self.url is not None and not self.url.startswith(("http://", "https://")):
            raise ValueError(f"url must be http(s) or None, got {self.url!r}")
        if self.timestamp is not None and (
            self.timestamp.tzinfo is None or self.timestamp.utcoffset() is None
        ):
            raise ValueError("timestamp must be timezone-aware")
        object.__setattr__(self, "metadata", dict(self.metadata))

    def with_score(self, score: float) -> "Evidence":
        """Copy with a retrieval score; provenance fields are preserved."""

        return replace(self, score=float(score))

    def with_metadata(self, **updates: str) -> "Evidence":
        merged = dict(self.metadata)
        merged.update(updates)
        return replace(self, metadata=merged)


@dataclass(frozen=True)
class RetrievalQuery:
    """A question plus optional structured filters shared across retrievers."""

    text: str
    station_id: str | None = None
    start: datetime | None = None
    end: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.text, str) or not self.text.strip():
            raise ValueError("query text must be non-empty")
        for name in ("start", "end"):
            value = getattr(self, name)
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise ValueError(f"query {name} must be timezone-aware")
        if self.start is not None and self.end is not None and self.end < self.start:
            raise ValueError("query end must not precede start")


def as_query(query: str | RetrievalQuery) -> RetrievalQuery:
    return query if isinstance(query, RetrievalQuery) else RetrievalQuery(text=query)


def matches_filters(evidence: Evidence, query: RetrievalQuery) -> bool:
    """Station/time filter check; unfiltered queries match everything.

    Evidence lacking the filtered field does not match a filter on it --
    unknown station/time is not treated as matching.
    """

    if query.station_id is not None and evidence.station_id != query.station_id:
        return False
    if query.start is not None or query.end is not None:
        if evidence.timestamp is None:
            return False
        if query.start is not None and evidence.timestamp < query.start:
            return False
        if query.end is not None and evidence.timestamp > query.end:
            return False
    return True
