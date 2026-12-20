"""River Severn evidence loading and four-configuration construction.

Three evidence pools, mirroring the hybrid architecture:

- **Vector** (``corpus/evidence.jsonl``): short official-document
  snippets, retrieved with sparse BM25 (``BM25VectorRetriever``, the
  default -- a transparent lexical model) or, with
  ``vector_model="semantic"``, local MiniLM embeddings via fastembed/
  ONNX (``FastEmbedEmbedder``; optional dependency, BM25 stays the
  offline fallback).  The benchmark reports both fairly on the same
  questions; see ``results/rag/``.
- **SQL/structured** (``corpus/structured_facts.jsonl``): EA station,
  flood-area, and warning-level facts with exact fields.
- **Graph** (``knowledge_graph/seed.json``): nodes carry the evidence
  ids above; edges additionally carry graph-only relationship evidence
  (``graph:edge:*``) describing upstream/nearby/association/documenting
  relationships, so multi-hop questions can only be answered with the
  graph component.  That separation is the point of the comparison and
  is reported as a limitation: it measures modality coverage as well as
  retrieval quality.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .benchmark import BenchmarkItem
from .configurations import RetrievalConfig, build_all_configurations
from .evidence import Evidence, SourceKind
from .embeddings import Embedder, FastEmbedEmbedder
from .retrievers import (
    BM25VectorRetriever,
    GraphEdge,
    GraphNode,
    InMemoryGraphRetriever,
    InMemorySqlEvidenceRetriever,
    InMemoryVectorRetriever,
    StructuredRecord,
)

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "corpus"
SEED_PATH = ROOT / "knowledge_graph" / "seed.json"


def _parse_date(value: Any) -> date | None:
    if not value or not isinstance(value, str):
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m", "%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def load_vector_evidence(path: Path = CORPUS / "evidence.jsonl") -> list[Evidence]:
    evidence = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        evidence.append(Evidence(
            evidence_id=record["evidence_id"],
            source_kind=SourceKind.VECTOR,
            text=record["text"],
            title=record["title"],
            source=record["source"],
            date=_parse_date(record.get("date")),
            url=record["url"],
            metadata={"document_id": record["document_id"],
                      "rights": record["rights"]},
        ))
    return evidence


def load_structured_records(
        path: Path = CORPUS / "structured_facts.jsonl") -> list[StructuredRecord]:
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        records.append(StructuredRecord(
            evidence_id=record["evidence_id"],
            text=record["text"],
            title=record["title"],
            source=record["source"],
            date=_parse_date(record.get("date")),
            url=record["url"],
            station_id=record.get("station_id"),
            fields=record.get("fields", {}),
        ))
    return records


def _node_name(record: dict) -> str:
    props = record["properties"]
    for key in ("station_name", "river_name", "location_name",
                "flood_area_name", "event_name", "title",
                "warning_level_name"):
        if props.get(key):
            return str(props[key])
    return record["key"]


def _edge_evidence_id(edge: dict) -> str:
    start = edge["start_key"].split(":", 1)[1]
    end = edge["end_key"].split(":", 1)[1]
    return f"graph:edge:{edge['rel_type']}:{start}:{end}"


def load_graph_components(
        seed_path: Path = SEED_PATH,
        vector_evidence: list[Evidence] | None = None,
        structured_records: list[StructuredRecord] | None = None,
) -> tuple[list[GraphNode], list[GraphEdge], list[Evidence]]:
    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    names = {n["key"]: _node_name(n) for n in seed["nodes"]}

    # Evidence pool: document snippets (relabelled graph on retrieval)
    # plus graph-only relationship evidence.  Structured station /
    # flood-area facts deliberately stay in the SQL pool only, so the
    # C-vs-D comparison measures what structured retrieval adds.
    pool: dict[str, Evidence] = {}
    for item in (vector_evidence if vector_evidence is not None
                 else load_vector_evidence()):
        pool[item.evidence_id] = item

    nodes: list[GraphNode] = []
    for record in seed["nodes"]:
        props = record["properties"]
        evidence_ids = []
        ref = props.get("evidence_ref")
        if ref and ref in pool:
            evidence_ids.append(ref)
        # Report nodes also carry their remaining snippet chunks.
        if record["label"] == "FloodReport":
            prefix = f"doc:{props['report_id']}:"
            evidence_ids += sorted(
                eid for eid in pool
                if eid.startswith(prefix) and eid not in evidence_ids)
        nodes.append(GraphNode(
            node_id=record["key"],
            label=record["label"],
            name=_node_name(record),
            station_id=props.get("station_id"),
            evidence_ids=tuple(evidence_ids),
        ))

    edges: list[GraphEdge] = []
    for record in seed["edges"]:
        evidence_id = _edge_evidence_id(record)
        start_name, end_name = names[record["start_key"]], names[record["end_key"]]
        props = record.get("properties", {})
        detail = ""
        if record["rel_type"] == "NEARBY_STATION":
            detail = (f" Straight-line distance {props.get('distance_km')} km "
                      f"({props.get('distance_method')}).")
        elif props.get("method"):
            detail = f" Method: {props['method']}."
        pool[evidence_id] = Evidence(
            evidence_id=evidence_id,
            source_kind=SourceKind.GRAPH,
            text=(f"{start_name} {record['rel_type'].lower().replace('_', ' ')} "
                  f"{end_name} on the River Severn graph.{detail}"),
            title=f"{start_name} -> {end_name}",
            source=record["provenance"]["source_id"],
            metadata={"rel_type": record["rel_type"],
                      "evidence_ref": record["provenance"]["evidence_ref"],
                      "derived": str(props.get("derived", False)).lower()},
        )
        edges.append(GraphEdge(
            source_id=record["start_key"],
            target_id=record["end_key"],
            relation=record["rel_type"],
            evidence_ids=(evidence_id,),
        ))
    return nodes, edges, list(pool.values())


def load_benchmark(path: Path = CORPUS / "benchmark.json") -> list[BenchmarkItem]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [BenchmarkItem(
        item_id=item["item_id"],
        question=item["question"],
        question_type=item["question_type"],
        reference_answer=item["reference_answer"],
        gold_evidence_ids=tuple(item["gold_evidence_ids"]),
        multi_hop=item["multi_hop"],
        station_id=item.get("station_id"),
        key_phrases=tuple(item.get("key_phrases", ())),
    ) for item in payload["items"]]


def all_evidence_ids() -> set[str]:
    vector = load_vector_evidence()
    structured = load_structured_records()
    _nodes, _edges, pool = load_graph_components(vector_evidence=vector)
    return {item.evidence_id for item in pool} | {
        record.evidence_id for record in structured}


def build_severn_configurations(
        top_k_per_source: int = 5,
        *,
        vector_model: str = "bm25",
        embedder: Embedder | None = None,
) -> dict[RetrievalConfig, Any]:
    """Configurations A-D over the real Severn corpus/graph seed.

    ``vector_model="bm25"`` (default) is the lexical baseline and needs
    no optional dependency.  ``vector_model="semantic"`` swaps only the
    vector component for cosine retrieval over ``embedder`` (a
    ``FastEmbedEmbedder`` by default, raising
    ``SemanticEmbedderUnavailable`` when fastembed/the model is
    unavailable so callers fall back to BM25 explicitly); SQL, graph,
    merging, composer, and benchmark are identical, so the comparison
    isolates the vector model.
    """
    if vector_model not in ("bm25", "semantic"):
        raise ValueError(f"unknown vector_model {vector_model!r}")
    vector_evidence = load_vector_evidence()
    structured = load_structured_records()
    nodes, edges, pool = load_graph_components(vector_evidence=vector_evidence)
    if vector_model == "semantic":
        vector = InMemoryVectorRetriever(
            vector_evidence,
            embedder=embedder or FastEmbedEmbedder(),
            scoring="embedding",
        )
    else:
        vector = BM25VectorRetriever(vector_evidence)
    return build_all_configurations(
        vector=vector,
        sql=InMemorySqlEvidenceRetriever(structured),
        graph=InMemoryGraphRetriever(nodes=nodes, edges=edges, evidence=pool,
                                     max_hops=2),
        top_k_per_source=top_k_per_source,
    )
