# Prediction slice: 24-hour danger-level task (contracts only, data-gated)

This package implements the *software contracts* for the prediction
experiment defined in `../DATA_AUDIT.md` section 6. It contains **no real
training data, no trained model, and no performance claim**. Real
FFWC/NASA data remain gated (FFWC registration, Earthdata authorization);
until those gates pass and label counts are measured, modelling must not
proceed. Synthetic records in `../tests/unit/test_prediction.py` are
unit-test fixtures only and must never support research claims.

## Task definition

For station `s` and issue time `t`:
`label = 1` iff `water_level(s, t+24h) >= danger_level(s, t+24h)`, using
the danger level contemporaneous with the target observation, in one
verified datum. Features may use only records with `available_at <= t`.

## Modules

| Module | Contents |
|---|---|
| `records.py` | `StationObservation` / `RainfallObservation` dataclasses with `observed_at`, `available_at`, danger level + datum. Naive timestamps are rejected (FFWC timezone unverified); `available_at < observed_at` is rejected; missing values are never coerced to zero. |
| `labels.py` | `make_label(s)` with an explicit tolerance policy: exact `issue+24h` by default; opt-in `nearest_within` records the deviation. Missing target -> `label=None` with a reason, never an imputed 0. Duplicate target observations raise. |
| `features.py` | `build_features`: current level, distance to danger, level changes/rates over configured lags, antecedent rainfall accumulations (default 1/3/7/14/30 d) with coverage fractions, calendar features. Only `available_at <= issue_time` records are used; provenance is stored and `validate_no_leakage` re-checks it. Missing inputs are `None`, not 0. Overlapping rainfall periods raise (double-counting guard). |
| `splits.py` | `chronological_split` (train/validation/test by explicit cutoffs) and `station_holdout_split` / `region_holdout_split` for geographic generalization. No random split exists. Examples whose 24 h label window reaches into the next split are purged and counted; unlabelled examples are excluded and counted. |
| `gate.py` | `summarize_class_imbalance` (positives/negatives/prevalence by station and season, label coverage, span) and the modelling gate. `ModellingGateConfig` core thresholds (`min_positives`, `min_negatives`, `min_seasons`) have **no defaults** — the audit imposes no universal threshold, so the experimenter must state and justify them. Optional checks: positive seasons, stations, label coverage, time span. Evaluate each split separately. |
| `baseline.py` | Persistence / distance-to-danger rule (optional stated margin). The reference any learned model must beat. |
| `model.py` | Lazy scikit-learn logistic-regression adapter factory: gate check first, then a clear `MissingDependencyError` if sklearn is absent, then an **unfitted** impute->scale->logistic pipeline. Nothing here fits a model; there is no path that trains on synthetic data. |
| `metrics.py` | Stdlib precision/recall/F1/confusion matrix and average precision (the step-wise PR-AUC form, ties grouped; undefined with no positives -> raises). |

## Decisions worth knowing

- **Season key** defaults to calendar year of issue time and is injectable
  (`season_key=...`) so a monsoon-season definition can replace it once
  justified; calendar year is not claimed hydrologically correct.
- **Lagged levels** use the latest observation at/before `issue-lag` within
  a configurable tolerance (default 3 h); otherwise the change feature is
  `None` rather than a stale comparison.
- **Rainfall periods** must lie fully inside an antecedent window and be
  available by issue time; straddling/late periods are excluded and shown
  in the coverage feature, never prorated. Accumulations must already be
  in mm (rate->accumulation conversion belongs to ingestion).
- **Scores**: baseline score is level-minus-danger in metres (monotone,
  uncalibrated); threshold metrics need a stated threshold.

## What remains blocked

Historical FFWC series, coordinates, timezone, danger-level history, and
label/class-balance measurement (see `../DATA_AUDIT.md`). If the gate
fails on real data, choose a documented redesign instead of manufacturing
positives or reporting synthetic performance.
