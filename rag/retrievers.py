"""Retriever protocols and in-memory implementations.

These implementations operate over *supplied* records only.  The SQL-style
retriever is not a database and the graph retriever is not Neo4j; they are
contract implementations so the four-configuration comparison and its
benchmark harness can be tested before the gated warehouse/graph exist.
Real pgvector/SQL/Neo4j retrievers must implement the same protocol.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Mapping, Protocol, Sequence, runtime_checkable

from .embeddings import (
    DeterministicTestEmbedder,
    Embedder,
    cosine_similarity,
    lexical_overlap_score,
    tokenize,
    validate_embeddings,
)
from .evidence import Evidence, RetrievalQuery, SourceKind, as_query, matches_filters


@runtime_checkable
class Retriever(Protocol):
    """Contract: ranked evidence, best first, deterministic tie-breaking."""

    def retrieve(
        self, query: str | RetrievalQuery, *, top_k: int = 5
    ) -> list[Evidence]:
        ...


def _check_top_k(top_k: int) -> None:
    if top_k <= 0:
        raise ValueError("top_k must be positive")


def _rank(scored: list[Evidence], top_k: int) -> list[Evidence]:
    scored.sort(key=lambda e: (-e.score, e.evidence_id))
    return scored[:top_k]


class InMemoryVectorRetriever:
    """Vector retrieval over supplied chunks.

    ``scoring="hash_embedding"`` uses the deterministic test embedder by
    default (contract tests only); pass a real :class:`Embedder` for real
    use.  ``scoring="lexical"`` uses token-overlap.  Either way this is an
    in-memory stand-in for pgvector, labelled as such.
    """

    def __init__(
        self,
        documents: Sequence[Evidence],
        *,
        embedder: Embedder | None = None,
        scoring: str = "hash_embedding",
        min_score: float = 0.0,
    ) -> None:
        if scoring not in ("hash_embedding", "lexical"):
            raise ValueError(f"unknown scoring {scoring!r}")
        for document in documents:
            if document.source_kind is not SourceKind.VECTOR:
                raise ValueError(
                    f"vector retriever received {document.source_kind.value} evidence "
                    f"{document.evidence_id!r}"
                )
        ids = [d.evidence_id for d in documents]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate evidence_id in vector documents")
        self._documents = list(documents)
        self._scoring = scoring
        self._min_score = min_score
        self._embedder = embedder or DeterministicTestEmbedder()
        self._vectors: list[list[float]] = []
        if scoring == "hash_embedding" and self._documents:
            self._vectors = self._embedder.embed([d.text for d in self._documents])
            validate_embeddings(
                self._vectors,
                dimension=self._embedder.dimension,
                expected_count=len(self._documents),
            )

    def retrieve(self, query: str | RetrievalQuery, *, top_k: int = 5) -> list[Evidence]:
        _check_top_k(top_k)
        parsed = as_query(query)
        if self._scoring == "lexical":
            scores = [lexical_overlap_score(parsed.text, d.text) for d in self._documents]
        else:
            if not self._documents:
                return []
            query_vector = self._embedder.embed([parsed.text])[0]
            validate_embeddings(
                [query_vector], dimension=self._embedder.dimension, expected_count=1
            )
            scores = [cosine_similarity(query_vector, v) for v in self._vectors]
        scored = [
            document.with_score(score)
            for document, score in zip(self._documents, scores)
            if score > self._min_score and matches_filters(document, parsed)
        ]
        return _rank(scored, top_k)


@dataclass(frozen=True)
class StructuredRecord:
    """One structured (SQL-style) record supplied by the caller."""

    evidence_id: str
    text: str
    title: str | None = None
    source: str | None = None
    date: date | datetime | None = None
    url: str | None = None
    station_id: str | None = None
    timestamp: datetime | None = None
    fields: Mapping[str, str] = field(default_factory=dict)

    def to_evidence(self, score: float) -> Evidence:
        return Evidence(
            evidence_id=self.evidence_id,
            source_kind=SourceKind.SQL,
            text=self.text,
            title=self.title,
            source=self.source,
            date=self.date,
            url=self.url,
            station_id=self.station_id,
            timestamp=self.timestamp,
            score=score,
            metadata=dict(self.fields),
        )


class InMemorySqlEvidenceRetriever:
    """Structured-evidence retrieval over supplied records (not a database).

    Station/time filters are exact; ranking is token overlap over the
    record text plus field values.  A real implementation would translate
    the same query/filters to SQL against the warehouse.
    """

    def __init__(
        self, records: Sequence[StructuredRecord], *, min_score: float = 0.0
    ) -> None:
        ids = [r.evidence_id for r in records]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate evidence_id in structured records")
        self._records = list(records)
        self._min_score = min_score

    def retrieve(self, query: str | RetrievalQuery, *, top_k: int = 5) -> list[Evidence]:
        _check_top_k(top_k)
        parsed = as_query(query)
        scored: list[Evidence] = []
        for record in self._records:
            evidence = record.to_evidence(0.0)
            if not matches_filters(evidence, parsed):
                continue
            haystack = record.text + " " + " ".join(
                f"{key} {value}" for key, value in record.fields.items()
            )
            score = lexical_overlap_score(parsed.text, haystack)
            # A pure filter query (no token overlap) still returns matching
            # structured rows at a small positive score, like a SQL WHERE.
            if score == 0.0 and (parsed.station_id is not None or parsed.start or parsed.end):
                score = 0.01
            if score > self._min_score:
                scored.append(record.to_evidence(score))
        return _rank(scored, top_k)


@dataclass(frozen=True)
class GraphNode:
    node_id: str
    label: str  # e.g. "Station", "District", "Report" -- caller-defined
    name: str
    station_id: str | None = None
    evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class GraphEdge:
    source_id: str
    target_id: str
    relation: str
    evidence_ids: tuple[str, ...] = ()


class InMemoryGraphRetriever:
    """Graph-neighbourhood retrieval over supplied adjacency (not Neo4j).

    Seed nodes are those whose name/label matches query tokens or whose
    ``station_id`` matches the query filter.  Breadth-first expansion up to
    ``max_hops`` collects evidence attached to visited nodes/edges; score
    decays with hop distance and rewards seed lexical match.  Traversal is
    undirected for retrieval purposes and fully deterministic.
    """

    def __init__(
        self,
        *,
        nodes: Sequence[GraphNode],
        edges: Sequence[GraphEdge],
        evidence: Sequence[Evidence],
        max_hops: int = 2,
        hop_decay: float = 0.5,
    ) -> None:
        if max_hops < 0:
            raise ValueError("max_hops must be >= 0")
        if not 0.0 < hop_decay <= 1.0:
            raise ValueError("hop_decay must be within (0, 1]")
        self._nodes = {node.node_id: node for node in nodes}
        if len(self._nodes) != len(nodes):
            raise ValueError("duplicate node_id in graph nodes")
        self._evidence = {item.evidence_id: item for item in evidence}
        if len(self._evidence) != len(evidence):
            raise ValueError("duplicate evidence_id in graph evidence")
        self._adjacency: dict[str, list[tuple[str, GraphEdge]]] = {
            node_id: [] for node_id in self._nodes
        }
        for edge in edges:
            for endpoint in (edge.source_id, edge.target_id):
                if endpoint not in self._nodes:
                    raise ValueError(f"edge references unknown node {endpoint!r}")
            self._adjacency[edge.source_id].append((edge.target_id, edge))
            self._adjacency[edge.target_id].append((edge.source_id, edge))
        for neighbours in self._adjacency.values():
            neighbours.sort(key=lambda pair: (pair[0], pair[1].relation))
        self._max_hops = max_hops
        self._hop_decay = hop_decay

    def retrieve(self, query: str | RetrievalQuery, *, top_k: int = 5) -> list[Evidence]:
        _check_top_k(top_k)
        parsed = as_query(query)
        query_tokens = set(tokenize(parsed.text))
        seeds: dict[str, float] = {}
        for node in self._nodes.values():
            overlap = lexical_overlap_score(parsed.text, f"{node.label} {node.name}")
            station_match = (
                parsed.station_id is not None and node.station_id == parsed.station_id
            )
            if overlap > 0 or station_match:
                seeds[node.node_id] = max(overlap, 1.0 if station_match else 0.0)
        if not seeds:
            return []

        # BFS: node_id -> (hop, seed_score)
        visited: dict[str, tuple[int, float]] = {
            node_id: (0, score) for node_id, score in seeds.items()
        }
        queue: deque[str] = deque(sorted(seeds))
        edge_evidence: dict[str, tuple[int, float]] = {}
        while queue:
            node_id = queue.popleft()
            hop, seed_score = visited[node_id]
            if hop >= self._max_hops:
                continue
            for neighbour_id, edge in self._adjacency[node_id]:
                for evidence_id in edge.evidence_ids:
                    candidate = (hop + 1, seed_score)
                    if evidence_id not in edge_evidence or candidate[0] < edge_evidence[evidence_id][0]:
                        edge_evidence[evidence_id] = candidate
                if neighbour_id not in visited:
                    visited[neighbour_id] = (hop + 1, seed_score)
                    queue.append(neighbour_id)

        best: dict[str, float] = {}

        def offer(evidence_id: str, hop: int, seed_score: float) -> None:
            if evidence_id not in self._evidence:
                raise ValueError(
                    f"graph references unknown evidence_id {evidence_id!r}"
                )
            score = max(seed_score, 0.01) * (self._hop_decay ** hop)
            if evidence_id not in best or score > best[evidence_id]:
                best[evidence_id] = score

        for node_id, (hop, seed_score) in visited.items():
            for evidence_id in self._nodes[node_id].evidence_ids:
                offer(evidence_id, hop, seed_score)
        for evidence_id, (hop, seed_score) in edge_evidence.items():
            offer(evidence_id, hop, seed_score)

        scored = []
        for evidence_id, score in best.items():
            item = self._evidence[evidence_id]
            # Graph provenance: kind is graph regardless of how the caller
            # labelled the stored item; all other metadata is preserved.
            candidate = replace(item, source_kind=SourceKind.GRAPH).with_score(score)
            # Station filter already seeded the traversal; do not drop
            # neighbouring-station evidence the graph legitimately found.
            # Time filters, however, still apply to the evidence itself.
            time_query = RetrievalQuery(text=parsed.text, start=parsed.start, end=parsed.end)
            if matches_filters(candidate, time_query):
                scored.append(candidate)
        return _rank(scored, top_k)
