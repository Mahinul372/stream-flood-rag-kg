# River Severn RAG benchmark results

40 verified questions (9 multi-hop, 8 insufficient-evidence), top-k=5, extractive cited answers, key-phrase scoring. Vector = sparse BM25 over official-document snippets (lexical, not semantic embeddings).

| Config | Precision | Recall | Citation correctness | Answer accuracy | Multi-hop accuracy | Mean latency (ms) |
|---|---:|---:|---:|---:|---:|---:|
| A vector | 0.085 | 0.425 | 0.260 | 0.625 | 0.000 | 2.79 |
| B vector+SQL | 0.110 | 0.537 | 0.285 | 0.725 | 0.000 | 23.41 |
| C vector+graph | 0.190 | 0.637 | 0.365 | 0.825 | 0.778 | 11.45 |
| D full hybrid | 0.210 | 0.738 | 0.385 | 0.925 | 0.778 | 15.41 |

![Benchmark chart](chart.svg)

## Limitations

- 40 hand-authored questions over a 21-document snippet corpus; not a generalisation estimate.
- Modality separation by design: structured station/flood-area facts exist only in the SQL pool and relationship facts only as graph edge evidence, so B/C/D gains partly measure coverage, not ranking quality alone.
- BM25 is lexical; paraphrase/semantic retrieval is untested. No LLM synthesis: answers are verbatim excerpts with citations.
- Insufficient-evidence refusal is a lexical grounding gate (future/live intent, named-entity and identifier grounding, content-token coverage), not semantic entailment: 7 of 8 insufficient-evidence items are refused in every configuration, but severn-40 (an unsupported evacuation count for a well-documented storm) still passes the gate and is answered wrongly in every configuration.
- Retrieval precision is low because top-k=5 is always filled and gold sets are small (usually one evidence id); precision/recall for empty-gold insufficient-evidence items score 1 only when nothing is retrieved, so they depress both means even when refusal is correct. Citation correctness counts a refusal on an empty-gold item as 1 and a refusal on an answerable item as 0.
- Latency is in-memory Python on this shared VM with large run-to-run variance; not a serving claim.

Files: `metrics.json`, `metrics.csv`, `per_item.csv`, `chart.svg`. Regenerate: `python3 scripts/run_rag_benchmark.py` (after `python3 scripts/build_corpus.py`).
