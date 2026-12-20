# Data Access and Licences — River Severn

Binding access rules for every source in `data_source_inventory.csv`.
When in doubt, the stricter reading applies: record the licence per
source in `bronze.sources`, keep restricted raw data out of git and
out of images, and attribute open data exactly as required.

## 1. Environment Agency data — Open Government Licence

EA real-time flood monitoring, the EA Hydrology archive, EA rain
gauges and EA Historic Flood Warnings (2006–2026) are open data under
the Open Government Licence (OGL). No API key is required.

- **Attribution:** every publication, dashboard view and exported
  dataset that uses EA data carries: "Contains Environment Agency
  data licensed under the Open Government Licence v3.0" (with a link
  to the licence where the medium allows).
- **Audited coverage relied on here:** 22 Severn stations listed, 20
  active; Bewdley station reference 2001; 64 flood areas (exact riverOrSea=River Severn; 85 names contain Severn including tidal estuary); Bewdley
  Hydrology flow 1921–2026 and level 1970–2026; Historic Flood
  Warnings 2006–2026.
- **Provenance still applies:** OGL permits reuse, but observed /
  published / ingested timestamps, station identity and flood-area
  identity are preserved per record, and historical replay is
  labelled replay, never live.
- **No endorsement:** attribution must not imply EA endorsement of
  this system or its predictions.

## 2. NRFA data — raw redistribution restricted

National River Flow Archive thresholds and catchment rainfall are
used under NRFA terms. **Raw NRFA data must not be redistributed.**

- Raw NRFA files live only in the gitignored local cache
  (`data/cache/`, `NRFA_CACHE_DIR`); `.gitignore` also covers
  `data/raw/`, `nrfa_raw/` and `raw_nrfa/` patterns. Raw NRFA data
  must never be committed, baked into a Docker image, or shared as a
  volume/export.
- The warehouse and publications store **derived values only** —
  e.g. Bewdley bankfull 420 m³/s, QMED 341.471 m³/s, Q05 207 m³/s;
  Haw Bridge bankfull 460 m³/s — dated, with source and evidence
  reference in `silver.threshold_history`, and cited to NRFA (UK
  Centre for Ecology & Hydrology) wherever they appear.
- Catchment rainfall enters as derived series values needed for
  features, with the same no-raw-redistribution rule.
- Anyone reproducing the work re-obtains NRFA inputs from NRFA under
  its own terms; this repository does not grant rights to raw NRFA
  data.

## 3. Flood reports — publisher rights preserved

- EA Historic Flood Warnings are OGL (section 1) and may be stored
  and quoted with attribution.
- Any additional flood reports (agency, local authority, news or
  charity publications) keep their publisher's rights. Default
  storage is metadata + citation + link (`body_storage_rights =
  metadata_only`); body text or excerpts are stored only where the
  recorded rights for that source allow it, and the rights value is
  set per record at ingest, never assumed.
- Citations always credit the original publishing organisation and
  link the original URL; derived Severn relevance is labelled as
  derived, never as an official tag.

## 4. NASA GPM IMERG — optional ablation only

IMERG satellite rainfall is an optional ablation input, not yet
validated for the Severn and never a primary rainfall source here.

- Access needs a NASA Earthdata account (credentials live outside
  the repo; `.env.example` carries placeholders only).
- Any use cites the IMERG dataset DOI and access date, records
  product/run/version per observation, and converts half-hourly
  rates (mm/hr) to accumulation as rate × 0.5 hr.
- IMERG features enter the prediction experiment only in the
  labelled ablation, after validation against EA gauges / NRFA
  catchment rainfall on held-out data.

## 5. Secrets and local data

- `.env` is gitignored; `.env.example` contains placeholders only.
  EA data needs no key. Earthdata credentials and database/Neo4j
  passwords are local configuration, never committed.
- `data/cache/`, `data/raw/`, `data/private/`, `.venv/`,
  `__pycache__/` and `.env` are covered by `.gitignore`.
- Synthetic fixtures exist only in unit tests, labelled synthetic;
  they are not source data and carry no licence claim.

## 6. Per-source summary

| Source | Access | Licence | Redistribution |
|---|---|---|---|
| EA real-time flood monitoring | Open, no key | OGL | Permitted with attribution |
| EA Hydrology archive | Open, no key | OGL | Permitted with attribution |
| EA rain gauges | Open, no key | OGL | Permitted with attribution |
| EA Historic Flood Warnings 2006–2026 | Open, no key | OGL | Permitted with attribution |
| NRFA thresholds / catchment rainfall | NRFA terms | Restricted raw data | Raw: no. Derived values with citation: yes |
| Other flood reports | Publisher terms | Per publisher | Metadata/citation by default |
| NASA GPM IMERG | Earthdata account | Open with DOI citation | Per NASA terms; ablation only here |
