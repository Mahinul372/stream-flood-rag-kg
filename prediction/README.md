# Prediction: River Severn next-water-day exceedance

Reach (non-tidal, upstream → downstream): Montford → Buildwas →
Bewdley → Saxons Lode → Haw Bridge. The tidal reach downstream of
Haw Bridge is excluded.

## Task

Water day `D` runs 09:00 GMT on `D` to 08:59 GMT on `D+1`. At issue
time 09:00 UTC on `D+1`, using complete water days up to `D`, predict
exceedance during water day `D+1`:

| Task | Label | Threshold source |
| --- | --- | --- |
| `primary` | daily-max flow ≥ min(bankfull, QMED), or the published one where only one exists (Saxons Lode has no QMED) | NRFA published metadata |
| `bankfull` | daily-max flow ≥ bankfull | NRFA |
| `qmed` | daily-max flow ≥ QMED (unavailable at Saxons Lode) | NRFA |
| `q05` (secondary) | daily-mean flow ≥ Q05 | NRFA gauged-daily-flow statistic |

Bankfull/QMED are peak-flow quantities, hence daily-max flow; Q05 is
a daily-mean statistic, hence daily-mean flow. Daily series are EA
Hydrology qualified data (OGL v3) with quality/completeness flags;
`Missing`/`Suspect` values are treated as missing, never zero.

## Features (water days ≤ D only)

Log ratios of daily mean/max flow to the station's Q05/primary
threshold, 1-day change, 3-/7-day rolling mean and max, daily max
level and its change, upstream station flow ratios, day-of-year
seasonality, station indicators. Missing level/upstream values are
explicit (`None` + indicator); imputation/standardisation are fit on
the training split only. No feature uses the label day, and
thresholds are published values, not fit on any split — so there is
no label or threshold leakage.

Catchment rainfall (NRFA `cdr`) is implemented in the ingestion
client but deliberately **not** a model feature: NRFA terms forbid
making the data available for download, so a committed derived
dataset containing rainfall aggregates would be a licence risk, and
the EA-only feature set keeps the processed dataset reproducible
under OGL.

## Evaluation protocol

Chronological by label day with a 14-day embargo before each
boundary (event blocking): train < 2015-10-01, validation
2015-10-01–2019-09-30, test ≥ 2019-10-01. Models: persistence
baseline, upstream baseline (natural threshold 1.0 on the ratio
score), and two ML models — class-weighted L2 logistic regression
and class-weighted gradient-boosted trees (scikit-learn
`HistGradientBoostingClassifier`, early stopping off; deterministic
numpy fallbacks — Newton solver for the same logistic objective,
gradient-boosted stumps — when scikit-learn is absent; the backend
used is recorded in the metrics). Hyperparameters are fixed a
priori, not tuned on validation or test. Each ML decision threshold
is chosen by max F1 on validation only. Reporting is pooled and
station-stratified (same pooled models and thresholds per station),
with positive counts by split/station and explicit warnings where
test positives are sparse (<10).

Beyond pooled AP/F1, each task reports (`prediction/analysis.py`):

- **Calibration** — Brier score, log loss, ECE/MCE and 10-bin
  reliability tables on validation and test, against a climatology
  reference at the *training* prevalence (Brier skill < 0 = worse
  than climatology), plus Platt scaling fit on validation only and
  applied frozen to test. Class weighting deliberately distorts raw
  probabilities, so uncalibrated outputs are ranking scores, not
  flood probabilities.
- **Operating points** — max F1/F0.5/F2, max Youden J, highest
  precision at recall ≥ 0.80/0.90/0.95 and highest recall at
  precision ≥ 0.80/0.90, all selected on validation only; test is
  scored at the frozen thresholds. Where validation has no
  positives (QMED) no validation-selected point exists and only the
  fixed 0.5 reference is reported.
- **Event-blocked evaluation** — exceedance events are positive
  label days (any station) separated by >14 days. Per model:
  events detected at the frozen threshold, per-event recall, false
  alarms outside event windows, and leave-one-event-out AP range
  (sensitivity to single flood events; row-level metrics overstate
  the effective sample size because days within an event are
  dependent).
- **Station-held-out sensitivity** — leave-one-station-out refits:
  train on the other stations, choose the threshold on
  other-station validation, score the held station's test rows.
  The held station's one-hot is unseen in training and downstream
  training rows may still use it as an upstream *input* feature, so
  this is label-held-out sensitivity, not an ungauged-catchment
  test.

Test rows are never used for fitting, threshold/calibration
selection, or hyperparameter choice.

## Reproduce

```bash
python3 scripts/build_dataset.py     # EA Hydrology + NRFA thresholds -> data/processed/
python3 scripts/run_prediction.py    # -> results/prediction/
```

Raw API responses are cached under `data/cache/` (must stay
gitignored; NRFA cache TTL ≤30 days). The processed dataset contains
derived features/labels/ratios only, not bulk raw series.
