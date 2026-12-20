# River Severn RAG benchmark results

28 verified questions (5 multi-hop, 2 insufficient-evidence), top-k=5, extractive cited answers, key-phrase scoring. Vector = sparse BM25 over official-document snippets (lexical, not semantic embeddings).

| Config | Precision | Recall | Citation correctness | Answer accuracy | Multi-hop accuracy | Mean latency (ms) |
|---|---:|---:|---:|---:|---:|---:|
| A vector | 0.107 | 0.536 | 0.107 | 0.536 | 0.000 | 0.43 |
| B vector+SQL | 0.150 | 0.714 | 0.150 | 0.750 | 0.200 | 1.48 |
| C vector+graph | 0.179 | 0.696 | 0.179 | 0.714 | 0.600 | 3.06 |
| D full hybrid | 0.207 | 0.839 | 0.207 | 0.857 | 0.600 | 4.29 |

![Benchmark chart](chart.svg)

## Limitations

- 28 hand-authored questions over a 21-document snippet corpus; not a generalisation estimate.
- Modality separation by design: structured station/flood-area facts exist only in the SQL pool and relationship facts only as graph edge evidence, so B/C/D gains partly measure coverage, not ranking quality alone.
- BM25 is lexical; paraphrase/semantic retrieval is untested. No LLM synthesis: answers are verbatim excerpts with citations.
- Both insufficient-evidence questions fail in every configuration: the extractive composer has no out-of-scope / future-forecast refusal gate beyond a score threshold.
- Retrieval precision is low because top-k=5 is always filled and gold sets are small (usually one evidence id).
- Latency is in-memory Python on this VM; not a serving claim.

Files: `metrics.json`, `metrics.csv`, `per_item.csv`, `chart.svg`. Regenerate: `python3 scripts/run_rag_benchmark.py` (after `python3 scripts/build_corpus.py`).
