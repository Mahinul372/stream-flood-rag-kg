# River Severn official corpus

Snapshot date: 2026-12-20. Scope: River Severn, England — EA flood
warnings/areas/stations, recorded flood outlines metadata, and verified
EA / Met Office / Flood Forecasting Centre / FRMP reports.

This uses Environment Agency flood and river level data from the real-time data API (Beta), licensed under the Open Government Licence v3.0.

## Rights policy

Metadata, URLs, bounded-sample SHA-256 hashes, short snippets, and
derived aggregates only. **No full text or raw dataset rows are
redistributed by default**, even where the Open Government Licence
would permit reuse with attribution. Every document in
`manifest.json`/`manifest.csv` carries its own `rights` field;
documents without an explicit reuse licence in the sampled pages are
paraphrase-only. The Historic Flood Warnings ZIP (downloaded once to
/tmp for aggregate computation) and Recorded Flood Outlines geometries
are linked, not copied.

## Contents

| File | Contents |
|---|---|
| `manifest.json` / `manifest.csv` | 21 official documents/datasets with publisher, dates, coverage, URL, rights, sample hash |
| `evidence.jsonl` | 45 short snippet chunks (`doc:*`) for vector retrieval |
| `structured_facts.jsonl` | 79 structured facts: 9 EA stations, 64 flood areas, 3 warning levels, 3 Historic Flood Warnings aggregates |
| `historic_flood_warnings_aggregates.json` | Derived Historic Flood Warnings aggregates (July 2026 edition, OGL v3.0): schema, global and River Severn subset counts, per-area counts, severe/event windows; no raw rows |
| `benchmark.json` | 40 verified questions with gold evidence ids and key phrases |
| `fetch_report.json` | only after `build_corpus.py --fetch`: bounded live-check results |

Graph seed derived from the same facts: `../knowledge_graph/seed.json`
(112 nodes, 227 edges) with
`nodes.csv`/`edges.csv` views.

## Coverage notes and limitations

- Historic Flood Warnings: warnings since 26 January 2006. The landing
  page retrieved 2026-12-20 ran to the end of September 2026, but
  the ZIP served by the manifest download URL that day was the July
  2026 edition (documentation: to end June 2026; 85,993 message rows,
  31 January 2006 to 25 June 2026). Aggregates are for that edition
  only: 1,368 messages for 59 of the 64 current River Severn flood-area
  codes (26 severe, 1,029 warning, 313 alert including pre-2010 Flood
  Watch, 166 updates). Rows are messages, not distinct flood events;
  retired codes mean current-code counts understate earlier decades
  (July 2007 severe warnings sit under retired codes). DATE timezone
  is not stated in the dataset documentation.
- Recorded Flood Outlines: metadata/guidance only; no outline
  geometries or per-event Severn outline records are included.
- Stations: the nine named Severn stations verified via the EA
  flood-monitoring API (`search` + `riverName=River Severn`), with
  stage-scale typical ranges and max-on-record values. Live readings
  are not archived.
- Flood areas: all 64 EA areas with `riverOrSea` exactly
  "River Severn" from the EA API snapshot in
  `../data/sample/ea_severn_flood_areas.json`, with published county
  strings (some list several counties) and coordinates. Station-to-area
  association remains the curated name-matched subset for the nine
  stations (derived, labelled in the graph), not an EA-published link.
- Snippets are short paraphrases for retrieval, not document text;
  answers must cite the evidence id and link back to the official URL.

Regenerate offline (deterministic): `python3 scripts/build_corpus.py`.
Bounded live verification: `python3 scripts/build_corpus.py --fetch`.
