# Prediction results: River Severn next-water-day exceedance

Derived results only. Full metrics in `metrics.json` / `metrics.csv`,
positives by station/split in `station_counts.csv`, figure in
`average_precision_by_task.svg`. Reproduce with
`python3 scripts/build_dataset.py && python3 scripts/run_prediction.py`.

Reach: Montford → Buildwas → Bewdley → Saxons Lode → Haw Bridge
(non-tidal). Label days 1990-10-01..2025-06-29; chronological split
train <2015-10-01, validation 2015-10-01..2019-09-30, test
≥2019-10-01, 14-day embargo before boundaries. Features use complete
water days up to the day before the label day only. Model:
class-weighted L2 logistic regression, numpy backend (scikit-learn
was not installed in the build environment; the backend is recorded
in `metrics.json`). ML threshold chosen by max F1 on validation,
except QMED (see blockers).

## Headline test results (pooled)

| Task | Test n / positives | Prevalence | ML AP | Persistence AP | Upstream AP | ML F1 (P/R) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| primary (daily-max ≥ min(bankfull, QMED)) | 6,509 / 229 | 0.035 | 0.868 | 0.812 | 0.673 | 0.774 (0.861/0.703) |
| bankfull (daily-max ≥ bankfull) | 6,509 / 216 | 0.033 | 0.875 | 0.780 | 0.558 | 0.833 (0.803/0.866) |
| qmed (daily-max ≥ QMED) | 5,436 / 94 | 0.017 | 0.740 | 0.670 | 0.701 | 0.302 (0.178/1.000) |
| q05 (daily-mean ≥ Q05, secondary) | 7,935 / 653 | 0.082 | 0.906 | 0.919 | 0.909 | 0.827 (0.797/0.859) |

The ML model beats both baselines on average precision for the
primary, bankfull and QMED tasks, but **not** for Q05, where
persistence is strongest. Positive counts by split (train /
validation / test): primary 696/53/229, bankfull 664/53/216,
QMED 153/0/94, Q05 1,904/238/653.

Station-stratified primary-task test AP (ML vs persistence):
Montford 0.732 vs 0.711 (19 positives), Buildwas 0.957 vs 0.850
(47), Bewdley 0.868 vs 0.750 (21), Saxons Lode 0.933 vs 0.773 (36),
Haw Bridge 0.955 vs 0.908 (106). Full stratified metrics are in
`metrics.json`.

## Blockers and caveats (honest)

- **QMED validation has zero positives** (2015–2019, all stations),
  so no validation-chosen threshold exists; the fixed 0.5 fallback
  with class weighting gives recall 1.000 at precision 0.178 on
  test. QMED AP is still comparable; its F1 is not tuned and must
  not be compared with the other tasks' F1. Montford QMED has only
  1 test positive; Saxons Lode has no published QMED at all.
- **EA daily-max flow series have gaps**: roughly 17–19% of water
  days are absent per station, so primary/bankfull/QMED labels are
  missing for about 19% of dataset rows (labelled test n=6,509 of
  7,947 rows). Missing-label days tend to follow lower-flow days,
  but a missingness bias cannot be ruled out. Deriving daily max
  from 15-minute data would need ~1.2M rows per station and was not
  done under the bounded-request rule.
- **Threshold heterogeneity**: bankfull is exceeded far more often
  at Saxons Lode (340 m3/s; 264 train positives) and Haw Bridge
  (460 m3/s; 188) than at Bewdley (420 m3/s; 8), so pooled
  prevalence mixes station regimes; stratified results matter.
- **Probabilities are not calibrated** (class weighting): Brier
  scores are reported but the outputs should be read as ranking
  scores with a validation-chosen threshold, not flood probabilities.
- Recent EA values include `Unchecked` quality and incomplete
  completeness flags; `Missing`/`Suspect` values were excluded.
  Montford daily series start 1994-10-19 in the fetched window, so
  its early train rows are absent.
- NRFA catchment rainfall is not a model feature (licence: raw NRFA
  data must not be made available for download; see
  `ingestion/README.md`).

Acknowledgement: Data from the UK National River Flow Archive
(thresholds). EA data under OGL v3; attribution: this uses
Environment Agency flood and river level data from the real-time
data API (Beta).
