"""The four retrieval configurations under comparison.

A: vector only.  B: vector + SQL.  C: vector + graph.  D: full hybrid.
The same River Severn benchmark is run against all four (see
``benchmark.py`` and ``scripts/run_rag_benchmark.py``); results are
reported as measured on that fixed benchmark, with its limitations.
"""

from __future__ import annotations

from enum import Enum
from typing import Sequence

from .evidence import Evidence, RetrievalQuery
from .retrievers import Retriever


class RetrievalConfig(str, Enum):
    A_VECTOR = "A_vector"
    B_VECTOR_SQL = "B_vector_sql"
    C_VECTOR_GRAPH = "C_vector_graph"
    D_FULL_HYBRID = "D_full_hybrid"

    @property
    def uses_sql(self) -> bool:
        return self in (RetrievalConfig.B_VECTOR_SQL, RetrievalConfig.D_FULL_HYBRID)

    @property
    def uses_graph(self) -> bool:
        return self in (RetrievalConfig.C_VECTOR_GRAPH, RetrievalConfig.D_FULL_HYBRID)


def merge_evidence(
    groups: Sequence[Sequence[Evidence]], *, top_k: int
) -> list[Evidence]:
    """Deduplicate by evidence_id, preserving provenance.

    The highest-scored copy of a duplicated item wins; the other source
    kinds that also surfaced it are recorded in ``also_retrieved_via``
    metadata so provenance is not lost.  Scores are assumed comparable
    across retrievers (the in-memory implementations return roughly
    [0, 1]); a real deployment must calibrate or rank-fuse explicitly and
    document the choice.
    """

    if top_k <= 0:
        raise ValueError("top_k must be positive")
    best: dict[str, Evidence] = {}
    kinds: dict[str, set[str]] = {}
    for group in groups:
        for item in group:
            kinds.setdefault(item.evidence_id, set()).add(item.source_kind.value)
            current = best.get(item.evidence_id)
            if current is None or item.score > current.score:
                best[item.evidence_id] = item
    merged: list[Evidence] = []
    for evidence_id, item in best.items():
        others = sorted(kinds[evidence_id] - {item.source_kind.value})
        if others:
            item = item.with_metadata(also_retrieved_via=",".join(others))
        merged.append(item)
    merged.sort(key=lambda e: (-e.score, e.evidence_id))
    return merged[:top_k]


class HybridRetriever:
    """One configuration's retriever; unused components are never called."""

    def __init__(
        self,
        config: RetrievalConfig,
        *,
        vector: Retriever,
        sql: Retriever | None = None,
        graph: Retriever | None = None,
        top_k_per_source: int | None = None,
    ) -> None:
        if not isinstance(config, RetrievalConfig):
            config = RetrievalConfig(config)
        if config.uses_sql and sql is None:
            raise ValueError(f"configuration {config.value} requires an SQL retriever")
        if config.uses_graph and graph is None:
            raise ValueError(f"configuration {config.value} requires a graph retriever")
        if top_k_per_source is not None and top_k_per_source <= 0:
            raise ValueError("top_k_per_source must be positive")
        self.config = config
        self._vector = vector
        self._sql = sql
        self._graph = graph
        self._top_k_per_source = top_k_per_source

    def retrieve(self, query: str | RetrievalQuery, *, top_k: int = 5) -> list[Evidence]:
        if top_k <= 0:
            raise ValueError("top_k must be positive")
        per_source = self._top_k_per_source or top_k
        groups = [self._vector.retrieve(query, top_k=per_source)]
        if self.config.uses_sql:
            assert self._sql is not None
            groups.append(self._sql.retrieve(query, top_k=per_source))
        if self.config.uses_graph:
            assert self._graph is not None
            groups.append(self._graph.retrieve(query, top_k=per_source))
        return merge_evidence(groups, top_k=top_k)


def build_retriever(
    config: RetrievalConfig,
    *,
    vector: Retriever,
    sql: Retriever | None = None,
    graph: Retriever | None = None,
    top_k_per_source: int | None = None,
) -> HybridRetriever:
    return HybridRetriever(
        config, vector=vector, sql=sql, graph=graph,
        top_k_per_source=top_k_per_source,
    )


def build_all_configurations(
    *,
    vector: Retriever,
    sql: Retriever,
    graph: Retriever,
    top_k_per_source: int | None = None,
) -> dict[RetrievalConfig, HybridRetriever]:
    """All four configurations over the same component retrievers."""

    return {
        config: build_retriever(
            config, vector=vector, sql=sql, graph=graph,
            top_k_per_source=top_k_per_source,
        )
        for config in RetrievalConfig
    }
