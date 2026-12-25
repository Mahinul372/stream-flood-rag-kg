# River Severn RAG benchmark results

40 verified questions (9 multi-hop, 8 insufficient-evidence), top-k=5, extractive cited excerpts (no language model), key-phrase coverage scoring. In-memory retrieval; does not test Neo4j/pgvector serving. Refusal rules are hand-written and were refined against this benchmark, so refusal 8/8 is not an independent generalisation test. Two vector models on identical SQL/graph/composer: sparse BM25 (lexical baseline) and local semantic embeddings (sentence-transformers/all-MiniLM-L6-v2 via fastembed/ONNX, 384-d, raw cosine). Chart shows the BM25 baseline.

| Vector | Config | Precision | Recall | Citation correctness | Key-phrase coverage | Answerable coverage | Refusal accuracy | Multi-hop accuracy | Mean latency (ms) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| bm25 | A vector | 0.085 | 0.425 | 0.285 | 0.650 | 0.562 | 1.000 | 0.000 | 0.62 |
| bm25 | B vector+SQL | 0.110 | 0.537 | 0.310 | 0.750 | 0.688 | 1.000 | 0.000 | 4.51 |
| bm25 | C vector+graph | 0.190 | 0.637 | 0.390 | 0.850 | 0.812 | 1.000 | 0.778 | 5.18 |
| bm25 | D full hybrid | 0.210 | 0.738 | 0.410 | 0.950 | 0.938 | 1.000 | 0.778 | 9.09 |
| semantic | A vector | 0.085 | 0.425 | 0.285 | 0.625 | 0.531 | 1.000 | 0.000 | 13.80 |
| semantic | B vector+SQL | 0.115 | 0.550 | 0.315 | 0.775 | 0.719 | 1.000 | 0.222 | 15.62 |
| semantic | C vector+graph | 0.185 | 0.613 | 0.385 | 0.800 | 0.750 | 1.000 | 0.778 | 19.65 |
| semantic | D full hybrid | 0.205 | 0.713 | 0.405 | 0.900 | 0.875 | 1.000 | 0.778 | 32.79 |

![Benchmark chart](chart.svg)

## Limitations

- 40 hand-authored questions over a 21-document snippet corpus; not a generalisation estimate. Accuracy differences of one question are 0.025 and not significant.
- Modality separation by design: structured station/flood-area facts exist only in the SQL pool and relationship facts only as graph edge evidence, so B/C/D gains partly measure coverage, not ranking quality alone.
- Semantic scores are raw MiniLM cosines merged against SQL/graph scores without calibration tuning; on this small all-flood corpus cosines run high, so semantic chunks can displace structured/graph gold evidence in the hybrid merge. No LLM synthesis: answers are verbatim excerpts with citations.
- Insufficient-evidence refusal is a lexical grounding gate (future/live intent, named-entity and identifier grounding, asked-attribute grounding, content-token coverage), not semantic entailment. The asked-attribute check refuses a question whose counted entity/predicate or named attribute does not appear in the retrieved evidence (e.g. an evacuation count for a well-documented storm), which the entity terms alone would otherwise ground.
- Retrieval precision is low because top-k=5 is always filled and gold sets are small (usually one evidence id); precision/recall for empty-gold insufficient-evidence items score 1 only when nothing is retrieved, so they depress both means even when refusal is correct. Citation correctness counts a refusal on an empty-gold item as 1 and a refusal on an answerable item as 0.
- Latency is in-memory Python on this shared VM with large run-to-run variance; not a serving claim.

Files: `metrics.json`, `metrics.csv`, `per_item.csv`, `chart.svg`. Regenerate: `python3 scripts/run_rag_benchmark.py` (after `python3 scripts/build_corpus.py`; semantic rows need `pip install fastembed` and the one-time model download, otherwise the script reports BM25 only).
