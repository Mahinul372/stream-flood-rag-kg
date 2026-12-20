# RAG slice: Hybrid Graph-RAG over the River Severn corpus

Four retrieval configurations over the verified official corpus in
`../corpus/` (EA datasets/API, Met Office, Flood Forecasting Centre,
Severn FRMP; metadata + short snippets, per-document rights, no
full-text redistribution by default) and the graph seed in
`../knowledge_graph/seed.json`.

| Config | Components |
|---|---|
| A `A_vector` | BM25 over document snippets only |
| B `B_vector_sql` | A + structured EA station/flood-area/warning-level facts |
| C `C_vector_graph` | A + graph neighbourhood / relationship evidence |
| D `D_full_hybrid` | A + structured + graph |

## Modules

| Module | Contents |
|---|---|
| `evidence.py` | `Evidence` provenance unit; `RetrievalQuery` station/time filters (unknown station/time never matches a filter). |
| `embeddings.py` | `Embedder` protocol + deterministic hashing test embedder (contract tests only, never research claims); cosine/lexical helpers. |
| `retrievers.py` | In-memory vector (hash/lexical), sparse `BM25VectorRetriever` (lexical, calibrated squash `raw/(4+raw)`), SQL-style structured retriever (exact filters + token/title ranking; not a database), graph retriever (BFS, hop decay, relation-aware edge bonus; not Neo4j). |
| `configurations.py` | A-D construction; merge deduplicates by evidence id, keeps the highest-scored copy, records `also_retrieved_via`. |
| `answer.py` | `ExtractiveAnswerComposer`: verbatim excerpts with `[E#]` citations; explicit insufficient-evidence refusal below the score threshold or when the generic grounding gate (`insufficient_evidence_reason`: future/live intent, named-entity and identifier grounding, content-token coverage) finds the retrieved evidence does not ground the question; no uncited synthesis, no LLM assumed. |
| `benchmark.py` | Benchmark schema/harness: retrieval precision/recall, citation correctness, answer correctness (manual labels > key-phrase containment > normalized exact match; insufficient-evidence correct only on refusal), multi-hop and per-type accuracy, latency. |
| `severn.py` | Loads corpus evidence, structured facts, graph seed and `corpus/benchmark.json`; builds configurations A-D. Structured facts stay in the SQL pool and relationship facts are graph-only edge evidence, so modality gains are measurable (and reported as a limitation). |

## Benchmark

40 verified questions in `../corpus/benchmark.json` (factual, station,
structured-numerical, temporal, geographic-relationship, comparison,
multi-hop, multiple-evidence, insufficient-evidence), gold evidence ids
resolving to real corpus/structured/graph evidence. Run:

```bash
python3 scripts/build_corpus.py        # regenerate corpus + graph seed
python3 scripts/run_rag_benchmark.py   # writes ../results/rag/*
```

Measured results, chart, sample cited answers, and limitations are in
`../results/rag/README.md` / `metrics.json`. Headline: full hybrid
leads on recall/answer accuracy; the grounding gate refuses 7 of 8
insufficient-evidence questions in every configuration — the remaining
one (an unsupported attribute of a well-documented event) still passes
the lexical gate and is reported, not hidden.

## Limitations

BM25 is lexical, not semantic; the corpus is 21 documents' snippets,
not full text; station-to-flood-area association and downstream order
are derived (labelled in the graph); live EA readings/warnings are not
archived. A real deployment still needs pgvector/SQL/Neo4j retrievers
behind the same protocols and a larger, independently authored
benchmark before any general superiority claim.
