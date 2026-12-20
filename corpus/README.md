# River Severn official corpus

Snapshot date: 2026-12-20. Scope: River Severn, England — EA flood
warnings/areas/stations, recorded flood outlines metadata, and verified
EA / Met Office / Flood Forecasting Centre / FRMP reports.

This uses Environment Agency flood and river level data from the real-time data API (Beta), licensed under the Open Government Licence v3.0.

## Rights policy

Metadata, URLs, bounded-sample SHA-256 hashes, and short snippets only.
**No full text is redistributed by default**, even where the Open
Government Licence would permit reuse with attribution. Every document
in `manifest.json`/`manifest.csv` carries its own `rights` field;
documents without an explicit reuse licence in the sampled pages are
paraphrase-only. The Historic Flood Warnings ZIP and Recorded Flood
Outlines geometries are linked, not copied.

## Contents

| File | Contents |
|---|---|
| `manifest.json` / `manifest.csv` | 21 official documents/datasets with publisher, dates, coverage, URL, rights, sample hash |
| `evidence.jsonl` | 41 short snippet chunks (`doc:*`) for vector retrieval |
| `structured_facts.jsonl` | 29 structured facts: 9 EA stations, 17 flood areas, 3 warning levels |
| `benchmark.json` | 28 verified questions with gold evidence ids and key phrases |
| `fetch_report.json` | only after `build_corpus.py --fetch`: bounded live-check results |

Graph seed derived from the same facts: `../knowledge_graph/seed.json`
(64 nodes, 120 edges) with
`nodes.csv`/`edges.csv` views.

## Coverage notes and limitations

- Historic Flood Warnings: warnings since 26 January 2006; the landing
  page retrieved 2026-12-20 ran to the end of September 2026
  (quarterly updates; an earlier snapshot ran to June 2026). The ZIP was
  not downloaded, so no per-warning Severn counts are claimed here.
- Recorded Flood Outlines: metadata/guidance only; no outline
  geometries or per-event Severn outline records are included.
- Stations: the nine named Severn stations verified via the EA
  flood-monitoring API (`search` + `riverName=River Severn`), with
  stage-scale typical ranges and max-on-record values. Live readings
  are not archived.
- Flood areas: a name-matched subset for the nine stations from EA API
  county queries; station-to-area association is derived (labelled in
  the graph), not an EA-published link.
- Snippets are short paraphrases for retrieval, not document text;
  answers must cite the evidence id and link back to the official URL.

Regenerate offline (deterministic): `python3 scripts/build_corpus.py`.
Bounded live verification: `python3 scripts/build_corpus.py --fetch`.
