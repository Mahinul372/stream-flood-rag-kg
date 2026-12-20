# RAG slice: Hybrid Graph-RAG contracts (corpus-gated)

This package implements the *software contracts* for the four-configuration
Hybrid Graph-RAG comparison. It contains **no real corpus, no benchmark
questions, and no retrieval/answer performance claim**: ReliefWeb requires
a pre-approved `appname`, and structured/graph evidence depends on the
gated FFWC/warehouse work (see `../DATA_AUDIT.md`). Synthetic evidence and
benchmark items in `../tests/unit/test_rag.py` are unit-test fixtures only.

## Modules

| Module | Contents |
|---|---|
| `evidence.py` | `Evidence` dataclass: `evidence_id`, `source_kind` (`vector`/`sql`/`graph`), text, title/source/date/URL/station/timestamp metadata, score. `RetrievalQuery` with optional station/time filters (unknown station/time never matches a filter). |
| `embeddings.py` | `Embedder` protocol (the contract a real CPU-lightweight or approved-service embedder must satisfy) and `DeterministicTestEmbedder`, a hashing bag-of-words embedder **for contract/unit tests only** — token overlap, not semantics, never for research claims. Cosine/lexical scoring helpers. |
| `retrievers.py` | `Retriever` protocol plus in-memory implementations over *supplied* records: `InMemoryVectorRetriever` (hash-embedding or lexical; pgvector stand-in), `InMemorySqlEvidenceRetriever` (exact station/time filters + token ranking over supplied `StructuredRecord`s; **not a database**), `InMemoryGraphRetriever` (BFS over supplied nodes/edges/evidence with hop decay; **not Neo4j**). Deterministic ordering: score desc, evidence_id tie-break. |
| `configurations.py` | A vector, B vector+SQL, C vector+graph, D full hybrid. Unused components are never called; missing required components raise. Merge deduplicates by `evidence_id`, keeps the highest-scored copy, and records other source kinds in `also_retrieved_via` metadata so provenance survives. |
| `answer.py` | `ExtractiveAnswerComposer`: verbatim excerpts, each with an `[E#]` citation tied to evidence; explicit insufficient-evidence response when nothing meets the threshold; no uncited synthesis. `AnswerGenerator` is an optional LLM protocol only — no API/vendor/key assumed — and `validate_citations` checks citation form. |
| `benchmark.py` | `BenchmarkItem` schema/validation (question type (factual, structured numerical, geographic relationship, temporal, station, comparison, multi-hop, multiple-evidence, insufficient-evidence), reference + acceptable answers, gold evidence IDs, multi-hop flag; multi-hop needs >=2 gold ids; empty gold only for insufficient-evidence items) and the evaluation harness. |

## Evaluation harness

`evaluate_configurations` runs the **same** items through every supplied
configuration and reports, per configuration and per item:

- retrieval precision/recall against gold evidence IDs (empty-gold
  convention: 1.0 iff nothing was retrieved, else 0.0);
- citation correctness: fraction of cited IDs that are gold (no citations
  scores 1.0 only when gold is empty, else 0.0);
- answer correctness from supplied manual labels when present, otherwise
  normalized exact match (lowercase, punctuation/citations stripped)
  against reference/acceptable answers — strict by design; manual labels
  are the defensible route for extractive answers;
- multi-hop accuracy (mean answer correctness on multi-hop items; `None`
  when there are none) and per-question-type accuracy;
- latency of retrieve+compose via an injected timer (deterministic in
  tests, `time.perf_counter` by default).

## Decisions worth knowing

- **Scores across retrievers** are merged as-is; the in-memory
  implementations return roughly [0, 1]. A real deployment must calibrate
  scores or rank-fuse explicitly and document the choice before comparing
  configurations.
- **Graph station filter** seeds traversal rather than filtering results,
  so neighbouring-station evidence found via relationships is kept; time
  filters still apply to evidence timestamps.
- **SQL filter-only queries** (station/time given, no token overlap)
  return matching rows at score 0.01, mirroring a `WHERE` clause.
- **Citation labels** `[E1]...` are assigned in answer order and map to
  evidence IDs in `Answer.citations`; benchmark scoring uses IDs, not
  labels, so relabelling cannot inflate scores.

## What remains blocked

Approved ReliefWeb access and corpus harvest with provenance, warehouse
SQL evidence, Neo4j graph construction, a real embedder choice, and
benchmark authoring against the real corpus. No configuration is claimed
superior before the fixed benchmark runs on that data.
