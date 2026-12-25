# Data Audit — River Severn Flood Intelligence

**Study area:** River Severn, England — non-tidal reach from Montford
to Haw Bridge. The tidal Gloucester-Sharpness reach is excluded from
prediction.
**Default station:** Bewdley (EA station reference 2001).
**Checked:** 2026-12-20.
**Decision:** **Go.** The Severn has open, long-record EA data, dated
NRFA flow thresholds and an OGL historic-warning corpus, so the
streaming, warehouse, prediction and evidence layers can all be built
on verified sources. Two honest limits stand: raw NRFA data must not
be redistributed. Full-stack integration is verified end to end,
including exact Docker Engine container/bridge execution and the
repository Postgres Dockerfile build in GitHub Actions (https://github.com/Mahinul372/stream-flood-rag-kg/actions/runs/50859242962;
ACCEPTANCE.md).

## Executive summary

1. **EA real-time flood monitoring is the live observation source
   (Open Government Licence).** The audit found 22 Severn stations
   listed, 20 active, Bewdley station reference 2001, and 64 flood
   areas (exact riverOrSea=River Severn).
2. **EA Hydrology is the historical archive (OGL).** At Bewdley the
   flow record spans 1921–2026 and the level record 1970–2026, which
   supports chronological training/evaluation and historical replay
   (always labelled replay, never live).
3. **NRFA supplies flow thresholds and catchment rainfall, with raw
   redistribution restricted.** Bewdley bankfull 420 m³/s, QMED
   341.471 m³/s, Q05 207 m³/s; Haw Bridge bankfull 460 m³/s. Raw NRFA
   files stay in the gitignored local cache (`data/cache/`); derived
   thresholds are stored dated, with citation, in
   `silver.threshold_history`.
4. **EA Historic Flood Warnings 2006–2026 (OGL)** provide the warning
   evidence corpus across the 64 flood areas (exact riverOrSea=River Severn; 85 names contain Severn including tidal estuary) for the knowledge-graph
   and Hybrid Graph-RAG layers.
5. **Rainfall:** EA rain gauges plus NRFA catchment rainfall are the
   primary sources. NASA GPM IMERG is an optional ablation input
   only and is not yet validated against gauge/catchment rainfall
   for the Severn.
6. **Prediction task:** next-water-day bankfull/QMED exceedance at
   non-tidal stations, features restricted to information available
   by issue time, chronological (station-aware) evaluation only.
7. **Full-stack service integration verified.** Apache Kafka,
   PostgreSQL/PostGIS/pgvector, dbt, Neo4j and Streamlit ran
   together end to end, and exact Docker Engine container/bridge
   execution passed in GitHub Actions (https://github.com/Mahinul372/stream-flood-rag-kg/actions/runs/50859242962).

## 1. EA real-time flood monitoring

- **Coverage (audited):** 22 Severn stations listed, 20 active;
  Bewdley station reference 2001; 64 flood areas (exact riverOrSea=River Severn; 85 names contain Severn including tidal estuary).
- **Use:** live/delayed river flow and level observations, flood-area
  and warning state for the dashboard and streaming layer.
- **Licence:** Open Government Licence; attribution required (see
  `docs/DATA_ACCESS_AND_LICENCES.md`). No API key is required.
- **Timestamp discipline:** observed, published and ingested
  timestamps are stored separately. A feed is shown as live only
  when its declared mode, observation age and ingestion lag all pass
  the dashboard freshness rules; replay and synthetic data are never
  shown as live.
- **Scope filter:** stations are classified tidal/non-tidal at
  ingest. Prediction uses the non-tidal Montford to Haw Bridge
  reach only; tidal Gloucester-Sharpness stations may be displayed
  for context but are flagged out of prediction scope.

## 2. EA Hydrology archive

- **Coverage (audited):** Bewdley flow 1921–2026; Bewdley level
  1970–2026. Other Severn stations enter with their own audited
  record spans recorded per station at ingest; no span is assumed
  for a station that has not been checked.
- **Use:** historical training/evaluation series and historical
  replay through the same event envelope as live data, with
  `data_mode=historical_replay`.
- **Licence:** Open Government Licence with attribution.
- **Water day:** daily values carry the source-defined water-day
  label verbatim. The water-day definition/timezone convention is
  recorded from source metadata (`source_timezone`,
  `timezone_confirmed`) before labels are built; it is never guessed
  in code.
- **Missing values:** missing flow/level stays NULL with an explicit
  quality flag, never zero. A row with neither flow nor level is
  `missing_at_source`.

## 3. NRFA thresholds and catchment rainfall

- **Thresholds (audited, m³/s):**

  | Station | Bankfull | QMED | Q05 |
  |---|---:|---:|---:|
  | Bewdley | 420 | 341.471 | 207 |
  | Haw Bridge | 460 | — | — |

  QMED is the median annual maximum flow; Q05 is the flow with 5%
  annual exceedance probability. Dashes mean "not audited here", not
  zero and not "does not exist": thresholds for other stations/types
  are added only from checked NRFA records.
- **Restriction:** raw NRFA data redistribution is restricted. Raw
  files live only in the gitignored local cache; the warehouse stores
  derived threshold values dated, with source and evidence reference,
  and publications cite NRFA. See
  `docs/DATA_ACCESS_AND_LICENCES.md`.
- **Catchment rainfall:** NRFA catchment rainfall series complement
  EA rain gauges as antecedent-rainfall features, matched by
  catchment with the matching method recorded per row.
- **Label grade:** a threshold supplies prediction labels only when
  it is dated (`effective_from` known) and verified. Snapshot values
  without an effective date are evidence, not labels.

## 4. EA Historic Flood Warnings and flood reports

- **Coverage (audited):** Historic Flood Warnings 2006–2026, Open
  Government Licence, across the 64 Severn flood areas (exact riverOrSea=River Severn).
  The ZIP served 2026-12-20 was the July 2026 edition (85,993 message
  rows, 2006-01-31 to 2026-06-25); derived aggregates only are stored
  (`corpus/historic_flood_warnings_aggregates.json`): 1,368 messages
  for 59 of the 64 current codes (26 severe, 1,029 warning, 313 alert
  including pre-2010 Flood Watch, 166 updates). Rows are messages,
  not distinct events, and retired codes understate earlier decades.
- **Use:** warning evidence corpus for the knowledge graph and Hybrid
  Graph-RAG: flood area, severity, issue/publication timestamps and
  text, with citations preserved per record.
- **Relevance:** Severn relevance is derived by flood-area match or
  text screening with method and evidence stored; it is never
  presented as an official source tag.
- **Report rights:** EA warning material is OGL. Any additional flood
  reports keep their publisher's rights: metadata and citations are
  stored by default, body text only where the recorded rights allow
  it (`body_storage_rights` per record).

## 5. Rainfall design

- **Primary:** EA rain gauges (point accumulations) and NRFA
  catchment rainfall (areal series), each row carrying gauge/catchment
  identity, period bounds, accumulation, matching method and
  `available_at` for leakage control.
- **Optional ablation:** NASA GPM IMERG satellite rainfall may be
  evaluated as an additional feature source. It is not yet validated
  for the Severn, requires Earthdata access, and must beat or
  complement gauge/catchment rainfall on held-out data before any
  feature use. Half-hourly IMERG rates (mm/hr) convert to
  accumulation as rate × 0.5 hr; summing rates directly would double
  rainfall.
- **Leakage rule:** antecedent rainfall features count only rows with
  `available_at <= issue time`.

## 6. Prediction design

- **Task:** for each non-tidal station and water day, predict whether
  flow on the next water day reaches or exceeds (a) bankfull and
  (b) QMED: `next_water_day_bankfull_exceedance`,
  `next_water_day_qmed_exceedance`.
- **Labels:** built from the following water day's observations
  against the threshold in force; NULL when that day has no usable
  flow/threshold pair. Labels are never manufactured from warnings,
  interpolated crossings or synthetic rows.
- **Features:** current/lagged flow and level, margin and ratio to
  bankfull/QMED/Q05, antecedent EA/NRFA rainfall (1/3/7-day),
  seasonality; IMERG features only in the labelled ablation.
- **Evaluation:** chronological, station-aware splits; no random row
  splitting. Baselines (persistence/climatology) reported alongside
  any model.
- **Exclusions:** tidal Gloucester-Sharpness reach, synthetic rows,
  and any station without a dated label-grade threshold.

**Prediction results (real data, 2026-12-20):** 51,138 derived rows,
label days 1990-10-01 to 2025-06-29; chronological split train
<2015-10-01, validation 2015-2019, test >=2019-10-01, 14-day event
embargo. Test positives: primary 229, bankfull 216, QMED 94, Q05 653.
Test pooled average precision (gradient boosting / logistic /
persistence / upstream): primary 0.987/0.960/0.812/0.673, bankfull
0.986/0.966/0.780/0.558, QMED 0.981/0.941/0.670/0.701, Q05
0.965/0.934/0.919/0.909. Correction: the previously reported logistic
primary AP 0.868 was an unconverged-solver artefact; the converged
logistic model gives 0.960 (see `results/prediction/README.md`).
Primary calibration on test: gradient boosting Brier 0.0034, ECE
0.0026; logistic raw Brier 0.0171, ECE 0.0236, improved by
validation-fit Platt scaling to Brier 0.0060, ECE 0.0032.
Event-blocked primary test: gradient boosting detects 16/16 events,
logistic and persistence 15/16. Station-held-out ranking transfers
(primary AP within 0.03 of pooled) but operating thresholds do not
(Saxons Lode/Haw Bridge logistic recall 0.278/0.311), and QMED at
held Haw Bridge collapses (gradient boosting AP 0.068, below
persistence 0.905). QMED validation had zero positives, so its
threshold is a fixed 0.5 fallback. See `results/prediction/`.

## 7. Evidence / RAG design

- **Corpus:** EA Historic Flood Warnings (2006–2026, OGL) plus
  rights-cleared Severn flood reports, chunked with citation metadata
  denormalised onto every chunk.
- **Configurations compared:** vector RAG, vector+SQL, vector+KG and
  Hybrid Graph-RAG over the same fixed question set; answers without
  citations are reported as insufficient evidence.
- **Graph:** stations, flood areas, warnings/reports and threshold
  concepts as nodes; relationships only from provenanced records.

**RAG results (2026-12-20):** 21-document official corpus manifest,
45 evidence chunks, 79 structured facts, 112-node/227-edge graph
seed, 40-question verified benchmark (9 multi-hop,
8 insufficient-evidence), top-k=5, extractive cited answers.
Final key-phrase coverage (BM25, extractive excerpts, no language model; `results/rag/metrics.csv`):
vector 0.650, vector+SQL 0.750, vector+graph 0.850, full hybrid
0.950; hybrid precision 0.210, recall 0.738, citation correctness
0.410, multi-hop 0.778. A generic asked-attribute grounding gate
refuses 8 of 8 insufficient-evidence questions in every
configuration and both vector models — but the hand-written rules were
refined against this same benchmark, so 8/8 is not an independent
generalisation test. The benchmark uses in-memory retrieval and does
not test Neo4j/pgvector serving (semantic MiniLM full hybrid
0.900, honestly worse, so BM25 remains the default). Historic Flood Warnings aggregates (July
2026 edition, OGL) cover 1,368 messages across 59 of the 64 current
River Severn flood-area codes; rows are messages, not events.
See `results/rag/` and `corpus/`.

## 8. Stack and verification

Kafka (KRaft) topics `river_observations`, `rainfall_observations`,
`flood_reports`, `dead_letter`; PostgreSQL + PostGIS + pgvector
warehouse (bronze/silver/gold) with dbt models and singular tests;
Neo4j knowledge graph; Streamlit dashboard with Severn defaults
(Bewdley, Montford to Haw Bridge) and freshness-honest labelling;
Docker Compose for the full stack.

Live-stack evidence (2026-12-20): migrations
001–007, dbt PASS=108, Neo4j 112/227, dashboard health ok; see
`ACCEPTANCE.md`, including the exact-Docker GitHub Actions run.

## 9. Risks and open checks

| Item | Status | Next action |
|---|---|---|
| Thresholds for stations beyond Bewdley/Haw Bridge | Partially audited | Record per-station bankfull/QMED/Q05 from checked NRFA pages before labelling those stations |
| Water-day definition/timezone per source | To record at ingest | Store convention from source metadata; confirm before label construction |
| IMERG value for Severn features | Not yet validated | Small-subset validation against EA gauges/NRFA catchment rainfall; ablation only |
| Full-stack integration | Verified, including exact Docker in GitHub Actions | — |
| Prediction/RAG metrics | Recorded 2026-12-20 | See `results/prediction/` and `results/rag/`; expand benchmark/calibration monitoring as new data arrives |

## 10. Source inventory

See `data_source_inventory.csv` for the machine-readable inventory
(source, access status, verified fields, coverage, licence, project
use, blocker, next action, checked date) and
`docs/DATA_ACCESS_AND_LICENCES.md` for the binding access rules.
