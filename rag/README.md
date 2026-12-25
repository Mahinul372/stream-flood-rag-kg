# RAG slice: Hybrid Graph-RAG over the River Severn corpus

Four retrieval configurations over the verified official corpus in
`../corpus/` (EA datasets/API, Met Office, Flood Forecasting Centre,
Severn FRMP; metadata + short snippets, per-document rights, no
full-text redistribution by default) and the graph seed in
`../knowledge_graph/seed.json`.

| Config | Components |
|---|---|
| A `A_vector` | Vector over document snippets only (BM25 baseline, or semantic MiniLM embeddings) |
| B `B_vector_sql` | A + structured EA station/flood-area/warning-level facts |
| C `C_vector_graph` | A + graph neighbourhood / relationship evidence |
| D `D_full_hybrid` | A + structured + graph |

## Modules

| Module | Contents |
|---|---|
| `evidence.py` | `Evidence` provenance unit; `RetrievalQuery` station/time filters (unknown station/time never matches a filter). |
| `embeddings.py` | `Embedder` protocol; deterministic hashing test embedder (contract tests only, never research claims); `FastEmbedEmbedder` = sentence-transformers/all-MiniLM-L6-v2 (384-d) via fastembed/ONNX on CPU, optional dependency imported lazily (`SemanticEmbedderUnavailable` → BM25 fallback); cosine/lexical helpers. |
| `retrievers.py` | In-memory vector (hash/lexical), sparse `BM25VectorRetriever` (lexical, calibrated squash `raw/(4+raw)`), SQL-style structured retriever (exact filters + token/title ranking; not a database), graph retriever (BFS, hop decay, relation-aware edge bonus; not Neo4j). |
| `configurations.py` | A-D construction; merge deduplicates by evidence id, keeps the highest-scored copy, records `also_retrieved_via`. |
| `answer.py` | `ExtractiveAnswerComposer`: verbatim excerpts with `[E#]` citations; explicit insufficient-evidence refusal below the score threshold or when the generic grounding gate (`insufficient_evidence_reason`: future/live intent, named-entity, identifier and asked-attribute grounding, content-token coverage) finds the retrieved evidence does not ground the question; no uncited synthesis, no LLM assumed. Asked-attribute grounding requires the counted entity/predicate in a "how many/much" clause, or the head noun phrase in "what is the <attribute> of/for/at …", to appear term by term in the evidence — an unsupported attribute of a well-documented entity is refused even when entity terms ground. |
| `benchmark.py` | Benchmark schema/harness: retrieval precision/recall, citation correctness, answer correctness (manual labels > key-phrase containment > normalized exact match; insufficient-evidence correct only on refusal), multi-hop and per-type accuracy, latency. |
| `severn.py` | Loads corpus evidence, structured facts, graph seed and `corpus/benchmark.json`; builds configurations A-D (`vector_model="bm25"` default, `"semantic"` swaps only the vector component). Structured facts stay in the SQL pool and relationship facts are graph-only edge evidence, so modality gains are measurable (and reported as a limitation). |

## Benchmark

40 verified questions in `../corpus/benchmark.json` (factual, station,
structured-numerical, temporal, geographic-relationship, comparison,
multi-hop, multiple-evidence, insufficient-evidence), gold evidence ids
resolving to real corpus/structured/graph evidence. Run:

```bash
python3 scripts/build_corpus.py        # regenerate corpus + graph seed
pip install fastembed                  # optional, for semantic rows
python3 scripts/run_rag_benchmark.py   # BM25 + semantic, writes ../results/rag/*
python3 scripts/load_pgvector_evidence.py  # semantic pgvector index (384-d)
```

Measured results, chart, sample cited answers, and limitations are in
`../results/rag/README.md` / `metrics.json`. Headline (2026-12-20):
BM25 full hybrid 0.950 key-phrase coverage (citation correctness 0.410), semantic full hybrid 0.900 —
semantic embeddings do **not** beat BM25 on this small benchmark
(better only in B vector+SQL, 0.775 vs 0.750; raw MiniLM cosines merge
against SQL/graph scores without calibration tuning and can displace
structured/graph gold evidence). The grounding gate now refuses 8 of 8
insufficient-evidence questions in every configuration under both
vector models, with answerable coverage unchanged by the
asked-attribute check. The pgvector evidence index
(`gold.evidence_chunks`, 45 chunks) holds the same MiniLM embeddings;
`--embedder hashing` on the loader restores the lexical fallback,
labelled non-semantic in the DB.

## Limitations

BM25 is lexical; the semantic model is a small general-purpose MiniLM
not fine-tuned for flood text, and its raw cosine scores are not
calibration-tuned for the hybrid merge. The corpus is 21 documents'
snippets, not full text; station-to-flood-area association and
downstream order are derived (labelled in the graph); live EA
readings/warnings are not archived. fastembed is an optional
dependency not yet in `requirements.txt` (model ~87 MB downloads once
into the fastembed cache; ~260-280 MB peak RSS at inference here).
A real deployment still needs SQL/Neo4j retrievers behind the same
protocols (pgvector loading/query is real) and a larger, independently
authored benchmark before any general superiority claim.
