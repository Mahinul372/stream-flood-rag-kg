# Processed data: River Severn prediction dataset

`severn_prediction_dataset.csv` is a **derived** dataset built by
`scripts/build_dataset.py` from EA Hydrology daily series (OGL v3)
and NRFA published bankfull/QMED/Q05 thresholds. It contains derived
features, labels and target ratios only — no bulk raw series. Raw
API responses are cached under `data/cache/` (gitignored; NRFA cache
TTL ≤30 days) and are never committed.

`dataset_manifest.json` records provenance, per-series record/value
counts, quality and completeness tallies, date ranges, thresholds,
row/positive counts by split and station, and drop reasons.

Reach: Montford → Buildwas → Bewdley → Saxons Lode → Haw Bridge
(non-tidal). Issue time is 09:00 UTC at the start of the label water
day; features use complete water days up to the previous day only.
See `prediction/README.md` for the task definition.

Acknowledgement: Data from the UK National River Flow Archive
(thresholds). EA attribution: this uses Environment Agency flood and
river level data from the real-time data API (Beta).
