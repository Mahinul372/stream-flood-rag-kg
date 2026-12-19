# Phase 1 Data Audit

**Project:** An End-to-End Streaming Data Engineering and Hybrid Graph-RAG Framework for Evidence-Grounded River Flood Intelligence  
**Study area:** Jamuna River Basin, Bangladesh  
**Audit date:** 20 December 2026 (Asia/Dhaka)  
**Decision:** **Conditional go for project design; no-go for prediction implementation until historical FFWC access is verified.**

## Executive conclusion

The three-source design is scientifically plausible, but the foundation is not yet proven:

1. **FFWC/BWDB is the authoritative river source.** Public official material verifies 10 Jamuna stations, stable `SW...` station IDs, danger levels, administrative locations, and timestamped snapshots. It does not publicly verify the API endpoints, authentication, response schema, historical depth, station coordinates, timezone, warning schema, or licence. Developer documentation is explicitly provided upon registration.
2. **NASA GPM IMERG is suitable for rainfall matching in principle.** It provides a long, gridded record at 0.1° × 0.1° with half-hourly and daily products. Final Run is appropriate for historical research; Late Run is appropriate for operational-style replay. Numeric data were not downloaded because Earthdata Login and GES DISC authorization are required.
3. **ReliefWeb is suitable for a citation-grade report corpus after access approval.** Its API requires a pre-approved `appname`. Report metadata and body/PDF availability are well documented, but Jamuna relevance is not an official geographic tag and must be derived from text with provenance. Redistribution is restricted.
4. **HDX is complementary.** It can provide licensed geospatial/context datasets and some report files, but it is a dataset catalogue rather than a flood-report full-text archive. Licensing is per dataset.
5. **Prediction remains gated.** A 24-hour danger-level label is well defined, but there is not yet a verified historical FFWC series with coordinates, timezone, contemporaneous danger levels, and enough positive examples. Public PDF snapshots must not be used as a training archive.

No API endpoint, station record, historical observation, report count, or result in this audit was invented. Items that could not be verified from primary sources are labelled unverified.

## Audit method

- Started from the official URLs supplied for FFWC, NASA GPM, ReliefWeb, and HDX.
- Used primary documentation, official bulletins/pages, NASA/GES DISC/Earthdata metadata, ReliefWeb API documentation, and HDX terms/developer pages.
- Excluded third-party claims about undocumented endpoints, station counts, and data availability.
- Recorded access gates instead of guessing endpoint paths or schemas.
- Did not download restricted corpora or numeric NASA granules without the required accounts/authorizations.
- Treated public bulletin snapshots as schema/provenance evidence, not as a historical dataset.

## 1. FFWC/BWDB river observations

### Verified access position

Official starting points:

- API landing page: https://api.ffwc.gov.bd/
- Main site: https://ffwc.gov.bd/
- Support address shown on the landing page: `api.support@bwdb.gov.bd`

The landing page states that the API provides real-time and historical flood-related data and lists real-time water levels, flood warnings, 24/48-hour forecasts, historical data, and geospatial station-location details as features. It also states:

> Developer Documentation: (Link will be provided upon registration)

Therefore, the following remain **unverified**:

- endpoint paths and HTTP methods;
- authentication mechanism;
- JSON or other response schema;
- historical start date, depth, and granularity;
- station-coordinate fields;
- timezone convention;
- warning message/severity schema;
- update cadence and rate limits;
- licence, attribution, and redistribution terms.

No source-specific FFWC producer should be coded against guessed endpoints.

### Verified public outputs

The audit verified these official public outputs:

- River-situation bulletin: https://api.ffwc.gov.bd/assets/uploads/fbullev.pdf
- Three- and five-day forecast bulletin: https://api.ffwc.gov.bd/assets/uploads/ffc5.pdf
- Weekly bulletin: https://api.ffwc.gov.bd/assets/uploads/fbull.pdf
- Annual Flood Report 2020: https://api.ffwc.gov.bd/assets/annual-reports/annual20.pdf
- Station records page: http://old.ffwc.gov.bd/?id=riv
- Forecast water-level table: http://old.ffwc.gov.bd/ffwc_charts/waterlevelfcast.php
- Forecast station list: http://old.ffwc.gov.bd/dev/index.php/hydrograph/forecast

The bulletin filenames appear fixed and overwritten in place. No dated public archive sufficient to reconstruct a training series was verified.

### Jamuna stations and danger levels

The 4 November 2026 river-situation bulletin lists 10 stations on the Jamuna under the Brahmaputra Basin. Station IDs, administrative locations, and danger levels below were cross-checked against the official station page snapshot dated 8 August 2026.

| Station | Station ID | District / Upazila | Danger level (mMSL) | Recorded highest water level (mMSL) |
|---|---|---|---:|---:|
| Fulchari | SW46.9R | Gaibandha / Fulchari | 19.35 | 20.69 |
| Bahadurabad | SW46.9L | Jamalpur / Islampur | 19.05 | 20.63 |
| Saghata | SW46.5 | Gaibandha / Saghata | 18.50 | 21.20 |
| Sariakandi | SW15J | Bogra / Sariakandi | 16.25 | 18.59 |
| Kazipur | SW49A | Sirajganj / Kazipur | 14.80 | 16.59 |
| Jagannathganj | SW48 | Jamalpur / Sarishabari | 13.55 | 16.26 |
| Serajganj | SW49 | Sirajganj / Sirajganj Sadar | 12.90 | 14.70 |
| Porabari | SW50 | Tangail / Nagarpur | 11.80 | 18.55 |
| Mathura | SW50.3 | Pabna / Bera | 9.60 | 11.08 |
| Aricha | SW50.6 | Manikganj / Shibalaya | 8.95 | 9.90 |

Mathura is listed as Brahmaputra-Jamuna in the station material. Icha-Jamuna and Little Jamuna stations are distinct and should not be silently included in a Jamuna-mainstem set.

Upstream Brahmaputra stations that may be useful predictors, subject to scope confirmation during design, include Noonkhawa, Hatia, Chilmari, Char-Rajibpur, and Kamarjani.

### Danger-level and datum risks

Danger levels cannot be treated as timeless constants:

- Older bulletins use an mPWD datum, while current material uses mMSL; values can differ by roughly 0.45 m.
- Saghata and Porabari danger levels differ across audited bulletin years.
- One forecast bulletin printed Serajganj danger level as 14.80 mMSL, while the river bulletin and station page gave 12.90 mMSL. This apparent inconsistency requires validation and quarantine rules.
- Jagannathganj recorded highest water level was present in the November bulletin but blank in the August station-page snapshot.

Labels must therefore use the danger level contemporaneous with each observation, in one verified datum. A danger-level history with effective dates is a required registration question.

### Coordinates

The API landing page claims geospatial station-location details, but no coordinate table was returned by the FFWC pages audited. The station page provides division, district, upazila, and union.

One official BWDB sediment-data table lists Bahadurabad Transit (`SW46.9L`) at latitude 25.1303, longitude 89.7346:

https://hims.bwdb.gov.bd/includes/sediment_data_available_print.php?river=&dist=

Another official BWDB document found during the audit gave approximately 25.15690, 89.70000 for the same station ID, a discrepancy of roughly 4 km. Coordinates for the other nine Jamuna stations were not verified from official sources in this audit.

**Consequence:** station-point rainfall extraction cannot yet be implemented defensibly. Coordinates must be obtained from FFWC/BWDB registration material or another authoritative source and reconciled by station ID.

### Observation fields, cadence, and timestamps

Verified public-output fields include:

- station name and ID;
- river name;
- division, district, upazila, and union;
- recorded highest water level;
- danger level;
- water level in mMSL;
- observation timestamp;
- amount above/below danger level;
- last-three-hour trend;
- last-24-hour rise/fall; and
- forecast levels at 24, 48, 72, 96, and 120 hours in the forecast bulletin.

Bulletins carry 09:00 and 15:00 readings, and the station page exposes a last-three-hour trend. That suggests underlying readings at least every three hours, but the API cadence is unverified.

No timezone was stated in the retrieved official documents. Asia/Dhaka local time is plausible but remains an inference. It must be confirmed before aligning FFWC observations with UTC rainfall data or defining a 24-hour label.

### Snapshot sample and missingness

Only snapshot evidence was available:

- 4 November 2026 bulletin: 127 numbered stations nationally. The Jamuna subset contained 10 stations × 2 readings = 20 observations. Saghata was missing both readings, leaving 18 present. The other nine Jamuna stations were approximately 4.8–5.9 m below danger level at 15:00. This dry-season snapshot contains no positive danger-level examples.
- 8 August 2026 station snapshot: all 10 Jamuna stations were present and approximately 0.45–1.74 m below danger level. No Jamuna station was above danger level in that snapshot.
- Missing values are represented explicitly, including `-` in bulletins and blank fields on the station page. They must never be converted to zero.

These snapshots verify schema-like fields and missing-data behaviour. They do not establish historical depth, class balance, or prediction feasibility.

### Warnings and rainfall in FFWC material

The API landing page claims flood warnings/alerts, and public outputs encode above/below-danger-level status. No warning text, severity taxonomy, or warning payload schema was verified.

The weekly bulletin includes daily rainfall for a small set of stations. In the audited Brahmaputra Basin table, only Serajganj coincided with a Jamuna water-level station. That table is not sufficient as the basin rainfall predictor set. Whether the registered API exposes rainfall is unverified.

### FFWC licensing

No licence, terms, or attribution requirement was found in the retrieved official material. Open reuse must not be assumed. Interim attribution should name FFWC/BWDB, and registration should explicitly ask about storage, redistribution, publication, and derived-data rights.

## 2. NASA GPM IMERG rainfall

### Product choice

Current audited collections are V07/V07B, Level 3, global, 0.1° × 0.1° (approximately 10 km), with native half-hourly products and derived daily products.

| Run | Half-hourly / daily short names | Approximate latency | Recommended project use |
|---|---|---:|---|
| Early | `GPM_3IMERGHHE` / `GPM_3IMERGDE` | 4 hours | Only if very low latency is essential |
| Late | `GPM_3IMERGHHL` / `GPM_3IMERGDL` | 14 hours nominal | Operational-style replay and deployable-feature design |
| Final | `GPM_3IMERGHH` / `GPM_3IMERGDF` | 3.5–4 months | Historical/research training |

Primary references:

- https://gpm.nasa.gov/data/imerg
- https://www.earthdata.nasa.gov/data/catalog/ges-disc-gpm-3imerghh-07
- https://disc.gsfc.nasa.gov/datasets/GPM_3IMERGHHE_07/summary
- https://disc.gsfc.nasa.gov/datasets/GPM_3IMERGDL_07/summary
- https://cmr.earthdata.nasa.gov/stac/GES_DISC/collections/GPM_3IMERGHH_07

Important coverage constraints:

- The V07B record extends to 1998-01-01, but January 1998–May 2000 uses a different infrared input source and may be inconsistent with the later record. Main training should begin no earlier than 2000-06-01 unless a sensitivity analysis justifies otherwise.
- Final V07 ends **2025-09-30** in the audited metadata. Later evaluation must use Early/Late or wait for a verified V08 Final record.
- Early/Late production changes in 2026 may introduce a regime discontinuity. Product version and run must be stored with every rainfall observation.

### Variables and units

For V07 half-hourly HDF5, the principal field is `Grid/precipitation` in **mm/hr**. It represents a rate over the half-hour; accumulation is:

```text
accumulation_mm = sum(precipitation_rate_mm_per_hr × 0.5 hr)
```

Summing rates without multiplying by 0.5 would double rainfall.

Daily NetCDF `precipitation` is in **mm/day** and is numerically the daily accumulation. Completeness fields such as `precipitation_cnt` should be retained and used to reject or flag incomplete days.

Useful quality/context fields include `randomError`, `probabilityLiquidPrecipitation`, and, for half-hourly data, `precipitationQualityIndex`. Exact fields must be revalidated against the first downloaded granule.

PPS GIS GeoTIFF products use scaling that differs by accumulation period. They are not the preferred first route because scaling mistakes are easy; GES DISC HDF5/NetCDF with explicit units is safer.

### Access and sample status

IMERG data are openly shared, but numeric download requires registration:

- Earthdata Login: https://urs.earthdata.nasa.gov/users/new
- GES DISC Earthdata guidance: https://disc.gsfc.nasa.gov/earthdata-login
- Data-access services: https://disc.gsfc.nasa.gov/data-access
- Giovanni: https://giovanni.gsfc.nasa.gov/giovanni/#dataKeyword=IMERG

Documented mechanisms include Earthdata Search/CMR discovery, Harmony subsetting, Giovanni time-series services, Cloud OPeNDAP, and granule download. Exact request syntax should be taken from current GES DISC guidance after account authorization; it was not guessed here.

**No numeric IMERG sample was downloaded in Phase 1.** Public metadata and documentation were verified, but station-level rainfall values cannot be quoted until Mahi creates/authorizes the required Earthdata access.

The first sample after authorization should be:

1. one monsoon week of Final daily data subset to the Jamuna/upstream bounding box;
2. the same week from Late daily data;
3. schema, units, timestamps, missing values, and completeness checks; and
4. a Final-versus-Late comparison before committing the training design.

Unsubsetted global half-hourly data would be approximately 49 GB/year based on audited file-size metadata. Bounding-box subsetting is essential.

### Licensing and citation

Earthdata metadata describes the data as openly shared, and CMR STAC lists CC0-1.0 for the audited Final collection. Dataset citation with DOI and access date is still required practice. Examples:

- Final half-hourly: https://doi.org/10.5067/GPM/IMERG/3B-HH/07
- Early half-hourly: https://doi.org/10.5067/GPM/IMERG/3B-HH-E/07
- Late half-hourly: https://doi.org/10.5067/GPM/IMERG/3B-HH-L/07
- Final daily: https://doi.org/10.5067/GPM/IMERGDF/DAY/07
- Late daily: https://doi.org/10.5067/GPM/IMERGDL/DAY/07

### Matching design

Rainfall matching is feasible once station coordinates and FFWC timezone are confirmed:

- **Spatial:** compare containing-cell rainfall, 3×3 neighbourhood mean, and upstream-basin areal accumulations. Jamuna levels are driven strongly by upstream inflow, so basin/upstream aggregates and lag bands are physically more defensible than rainfall only at the gauge point.
- **Temporal:** convert all timestamps to UTC while preserving original local timestamps. Build antecedent accumulations ending at issue time, such as 1, 3, 7, 14, and 30 days.
- **Latency:** replay must only use rainfall that would have been available by issue time. Early and Late latency must be applied explicitly.
- **Distribution shift:** training on Final and deploying/replaying with Late/Early can change feature distributions. The deployable model should be trained or calibrated on the same run intended for replay, with Final used as a research comparison.
- **Quality:** retain random-error and quality fields; validate extreme accumulations rather than treating satellite rainfall as exact.

## 3. ReliefWeb official flood reports

### Access

Primary documentation:

- https://apidoc.reliefweb.int/
- https://apidoc.reliefweb.int/read
- https://apidoc.reliefweb.int/read/resources/reports
- https://apidoc.reliefweb.int/read/filtering
- https://apidoc.reliefweb.int/read/search
- https://apidoc.reliefweb.int/read/response

Every API call requires a **pre-approved `appname`** query parameter. The documented reports endpoint pattern is:

```text
https://api.reliefweb.int/v2/reports?appname=YOUR-APPROVED-APPNAME
```

Missing and unapproved appnames return errors. Publishing is a separate capability and is not required.

Audited official limits were 1,000 entries per call and 10,000 calls per day. Limits must be rechecked at ingest time.

**No ReliefWeb corpus or verified Bangladesh/Jamuna report count was obtained in Phase 1**, because no approved appname was available. Counts must come from live `totalCount` responses after approval.

### Schema and provenance

The reports resource supports full-text query, nested filters, date ranges, profiles, field selection, sorting, pagination, facets, and a `totalCount` response field.

Important fields include:

- `id`, `uuid`, `title`, `url`, `url_alias`, and `origin`;
- `body` in Markdown and `body-html`;
- `date.original` for original publication;
- `date.created` for addition to ReliefWeb;
- `date.changed`;
- country and primary-country tags;
- source name, homepage, type, and disclaimer;
- disaster name, ID, GLIDE identifier, status, and type;
- format, theme, and language; and
- file URL, filename, MIME type, size, page count, and hash.

For this project, observation, publication, ReliefWeb-ingestion, and system-ingestion timestamps must remain separate fields. `date.original` is the publication timestamp; it is not a river-observation timestamp.

### Jamuna relevance

ReliefWeb reports do not expose a Jamuna basin/district field in the audited schema. Geography is principally country tags, related disaster metadata, and free text.

Jamuna relevance must therefore be established through:

1. full-text queries for Jamuna variants and relevant district names;
2. relevance screening;
3. a derived relevance label; and
4. a stored evidence snippet showing why the report was included.

A derived Jamuna label must never be presented as an official ReliefWeb tag.

Verified examples found through official site search include a 2024 WFP Jamuna anticipatory-action report and earlier Bangladesh flood bulletins/situation reports. Examples demonstrate corpus potential; they are not a census.

### Licensing and redistribution

ReliefWeb terms restrict reuse and redistribution, and report materials may belong to their original sources:

- https://reliefweb.int/terms-conditions
- https://reliefweb.int/map_permission

The defensible default is private research indexing with citations and links. A public full-text/PDF corpus, commercial use, or derivative redistribution requires source-by-source rights review. Published project artifacts should contain metadata, short evidence excerpts where permitted, and canonical/original URLs—not an unrestricted corpus dump.

## 4. HDX complementary data

Primary references:

- https://data.humdata.org/
- https://data.humdata.org/faqs/devs
- https://data.humdata.org/faqs/terms
- https://centre.humdata.org/ufaqs/data-licenses/

HDX is a CKAN-based dataset catalogue. Public datasets can be searched and downloaded, but the CKAN API searches catalogue metadata rather than text inside resource files. Resources must be downloaded and parsed locally.

Potential uses include administrative boundaries, exposure/population layers, flood-extent datasets, and selected report PDFs. Each candidate dataset requires individual verification of:

- contributing organization;
- geographic and temporal coverage;
- resource format;
- licence and attribution;
- update date; and
- whether the intended redistribution is permitted.

HDX licensing is per dataset. CC BY, CC BY-IGO, CC0, share-alike, ODbL, multiple-licence, and “Other” terms cannot be collapsed into a blanket “HDX is open” claim.

No HDX Bangladesh-flood dataset count or sample was verified in Phase 1.

## 5. FFWC–IMERG matching feasibility

### What is established

- The Jamuna station chain and danger levels are identifiable.
- IMERG has sufficient spatial and temporal resolution for station/basin rainfall features.
- The label can be defined cleanly once the observation series exists.
- Upstream station levels and basin rainfall accumulations are physically meaningful candidate predictors.

### What is not established

- FFWC historical series availability, depth, and granularity.
- Coordinates for all 10 Jamuna stations.
- FFWC timezone and exact observation-time convention.
- Danger-level history and datum consistency.
- Number of positive and negative labels by station, year, and monsoon.
- Missingness over time.
- Whether rainfall features improve prediction beyond current level and upstream levels.

### Decision

**Conditional go:** proceed with architecture, schemas, access requests, and test design.

**No-go:** do not implement or claim the 24-hour prediction experiment until the FFWC historical-data gate passes.

## 6. Prediction experiment gate and redesign options

### Preferred task if data access passes

For station `s` and issue time `t`, anchored initially at the verified 09:00 bulletin reading:

```text
label(s, t) = 1 if water_level(s, t + 24h) >= danger_level(s, t + 24h)
              0 otherwise
```

The danger level must be contemporaneous and in the same datum as the water level. Features may use only information available by issue time, including current and lagged station levels, upstream levels, rate of rise, distance to danger level, and latency-valid rainfall accumulations.

Evaluation must be chronological and station-aware. Random row splitting is prohibited because adjacent observations and stations are dependent. Report precision, recall, F1, PR-AUC, confusion matrix, calibration where appropriate, and geographic generalization. Class imbalance must be measured from the obtained labels, not assumed.

### Minimum evidence required before modelling

- Historical observations for multiple monsoon seasons.
- Station IDs stable across the full period.
- Coordinates reconciled for every included station.
- Timezone and timestamp semantics confirmed.
- Danger-level history and datum documented.
- Missingness by station/year quantified.
- Positive and negative counts by station/year reported.
- A chronological test period containing enough positive events to estimate recall and PR-AUC meaningfully.
- Rainfall availability aligned to issue time without future leakage.

No universal positive-count threshold is imposed in this audit; the threshold must be justified after seeing event clustering and the intended claim. A handful of positives concentrated in one flood episode would not support a general predictive claim.

### Redesign if the gate fails

If reliable labels or history are unavailable, choose one documented redesign before implementation:

1. **Threshold-crossing case study:** analyse verified flood episodes descriptively without claiming general predictive performance.
2. **Water-level change forecasting:** predict 24-hour rise/fall or level change if continuous history exists but danger-level crossings are too rare.
3. **Station risk-state classification:** classify below/approaching/above danger level for current conditions, clearly labelled as nowcasting rather than 24-hour prediction.
4. **Retrieval-only research focus:** retain streaming, warehouse, graph, and Hybrid Graph-RAG evaluation while removing the supervised prediction claim.

Manufacturing positives, oversampling before splitting, or reporting synthetic performance is prohibited.

## 7. Hybrid Graph-RAG corpus feasibility

The report corpus is feasible after ReliefWeb approval, provided that:

- raw responses and provenance are preserved privately;
- Jamuna relevance is evidence-labelled;
- original publication and ReliefWeb ingestion dates are separate;
- source organizations are credited correctly;
- chunks retain report ID, title, source, date, canonical URL, and original URL;
- structured SQL and graph evidence retain observation timestamps and station IDs; and
- answers cite evidence or explicitly state insufficient evidence.

The four-configuration comparison remains scientifically meaningful:

1. Vector RAG;
2. Vector RAG + SQL;
3. Vector RAG + Knowledge Graph;
4. Full Hybrid Graph-RAG.

No superiority claim is justified before the fixed benchmark is run.

## 8. Local runtime constraints

The audit VM has Python 3.12.3, 1.5 shared CPUs, a 6 GiB shared-memory runtime limit, no GPU, and no Docker/Podman, Kafka, PostgreSQL, Neo4j, dbt, or Streamlit service installed. Relevant Python packages for the full stack are also absent from system Python.

Implications:

- Unit tests, schemas, matching logic, mocked streaming/database tests, and lightweight CPU experiments are feasible after creating a project virtual environment.
- Real Kafka/PostgreSQL/Neo4j integration and Docker Compose execution cannot be verified in this VM as currently configured.
- Compose files can be authored and statically validated here, but clean-environment deployment must be tested on Mahi's computer, a cloud VM, or managed services.
- Embedding/generation design must be CPU-lightweight or use an explicitly approved external service. No paid API access is assumed.

## 9. Required actions and owners

| Gate | Required action | Owner |
|---|---|---|
| FFWC access | Register/contact `api.support@bwdb.gov.bd`; obtain docs, schema, history, coordinates, timezone, DL history, warnings, licence, and rate limits | Mahi, with a prepared question list from the project |
| NASA access | Create free Earthdata Login and authorize NASA GESDISC DATA ARCHIVE | Mahi |
| ReliefWeb access | Request a pre-approved API `appname` | Mahi |
| Rainfall sample | Download and validate a small Final/Late Jamuna subset after authorization | Project implementation |
| Report corpus | Run verified count queries, then harvest with provenance after appname approval | Project implementation |
| Prediction | Decide go/redesign from actual label counts and missingness | Project evaluation |
| Deployment | Provide a Docker-capable machine/VM for full-stack integration tests | Mahi or approved cloud environment |

Credentials must never be committed. Account passwords and tokens should be supplied only through an approved secure mechanism, not pasted into repository files.

## 10. Phase 1 acceptance assessment

| Criterion | Status | Evidence |
|---|---|---|
| FFWC station IDs and danger levels identified | Passed | 10 Jamuna stations cross-checked in official bulletin/station page |
| FFWC API endpoints/schema verified | Blocked | Documentation registration-gated |
| FFWC coordinates verified for all stations | Blocked | Only conflicting Bahadurabad coordinates found |
| FFWC historical depth verified | Blocked | Public snapshots only |
| FFWC timezone verified | Blocked | Not stated in retrieved documents |
| IMERG product/access design verified | Passed | NASA/GES DISC metadata and documentation |
| IMERG numeric sample downloaded | Blocked | Earthdata/GES DISC authorization required |
| ReliefWeb schema/access design verified | Passed | Official API documentation |
| ReliefWeb corpus/count obtained | Blocked | Approved `appname` required |
| HDX role and licensing model verified | Passed | Official developer/terms/licence pages |
| Rainfall-matching method designed | Passed, conditional | Requires coordinates/timezone confirmation |
| Prediction dataset approved | No-go for now | Historical labels and class balance unknown |
| Licensing risks documented | Passed | FFWC unknown; NASA citation; ReliefWeb restrictive; HDX per-dataset |

Phase 1 is complete as an audit. The project foundation is **conditionally feasible**, not yet implementation-ready for source-specific ingestion or prediction.
