# Prediction results: River Severn next-water-day exceedance

Derived results only. Full metrics in `metrics.json` / `metrics.csv`;
calibration bins in `calibration_bins.csv`, validation-selected
operating points in `operating_points.csv`, per-event results in
`event_blocked.csv`, leave-one-station-out results in
`station_held_out.csv`, positives by station/split in
`station_counts.csv`. Figures: `average_precision_by_task.svg`,
`reliability_primary.svg`, `operating_points_primary.svg`,
`station_held_out_primary.svg`. Reproduce with
`python3 scripts/build_dataset.py && python3 scripts/run_prediction.py`
(scikit-learn per `requirements.txt`; deterministic numpy fallbacks
exist and the backend used is recorded in `metrics.json`).

Reach: Montford → Buildwas → Bewdley → Saxons Lode → Haw Bridge
(non-tidal). Label days 1990-10-01..2025-06-29; chronological split
train <2015-10-01, validation 2015-10-01..2019-09-30, test
≥2019-10-01, 14-day embargo before boundaries. Features use complete
water days up to the day before the label day only. Models:
class-weighted L2 logistic regression and class-weighted
gradient-boosted trees (HistGradientBoosting, 300 iterations,
learning rate 0.05, 15 leaves, min leaf 40, L2 1.0, early stopping
off; hyperparameters fixed a priori, not tuned on any split). ML
thresholds and Platt calibration are selected on validation only,
except QMED (see blockers); test is scored at frozen values.

## Correction to the previous headline

The previously reported primary test AP of **0.868** for logistic
regression was a solver artefact: the old numpy fallback ran 600
steps of full-batch gradient descent, which did not converge on this
near-separable, collinear feature set. Solving the same stated
objective to convergence (scikit-learn with tight tolerance, or the
new Newton fallback — they agree) gives primary test AP **0.960**.
This also flips the Q05 conclusion: logistic AP 0.934 now beats
persistence (0.919), where the unconverged model (0.906) did not.
Persistence/upstream numbers are unchanged. Do not cite 0.868.

## Headline test results (pooled)

| Task | Test n / positives | Prevalence | Logistic AP | Grad-boost AP | Persistence AP | Upstream AP | Logistic F1 (P/R) | Grad-boost F1 (P/R) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| primary (daily-max ≥ min(bankfull, QMED)) | 6,509 / 229 | 0.035 | 0.960 | **0.987** | 0.812 | 0.673 | 0.887 (0.883/0.891) | 0.939 (0.943/0.934) |
| bankfull (daily-max ≥ bankfull) | 6,509 / 216 | 0.033 | 0.966 | **0.986** | 0.780 | 0.558 | 0.895 (0.901/0.889) | 0.911 (0.979/0.852) |
| qmed (daily-max ≥ QMED) | 5,436 / 94 | 0.017 | 0.941 | **0.981** | 0.670 | 0.701 | 0.633 (0.465/0.989) | 0.919 (0.934/0.904) |
| q05 (daily-mean ≥ Q05, secondary) | 7,935 / 653 | 0.082 | 0.934 | **0.965** | 0.919 | 0.909 | 0.854 (0.834/0.876) | 0.896 (0.931/0.864) |

F1 uses each model's validation-max-F1 threshold (primary: logistic
0.944, gradient boosting 0.745; QMED: fixed 0.5 fallback, not tuned —
its F1 is not comparable with the other tasks'). Gradient boosting
has the best AP on every task and beats persistence by 0.05–0.31 AP.
Validation AP is lower than test AP throughout (primary: logistic
0.901, gradient boosting 0.960, persistence 0.691 on 53 positives at
prevalence 0.011 vs 0.035 on test), so test skill partly reflects an
easier, higher-prevalence test period, not just the models.
Positive counts by split (train / validation / test): primary
696/53/229, bankfull 664/53/216, QMED 153/0/94, Q05 1,904/238/653.

Station-stratified primary-task test AP (logistic / gradient
boosting / persistence): Montford 0.965/0.951/0.711 (19 positives),
Buildwas 0.986/0.984/0.850 (47), Bewdley 0.941/0.975/0.750 (21),
Saxons Lode 0.975/0.991/0.773 (36), Haw Bridge 0.981/0.995/0.908
(106).

## Calibration (primary task; all tasks in `calibration_bins.csv`)

Climatology reference = training prevalence 0.0232. Raw outputs are
class-weighted, so logistic probabilities over-predict (test mean
predicted 0.059 vs prevalence 0.035); gradient boosting is already
close (0.037 vs 0.035).

| Split / variant | Logistic Brier | Logistic log loss | Logistic ECE | GB Brier | GB log loss | GB ECE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| validation raw | 0.0097 | 0.0313 | 0.0142 | 0.0021 | 0.0080 | 0.0019 |
| test raw | 0.0171 | 0.0545 | 0.0236 | 0.0034 | 0.0123 | 0.0026 |
| test, Platt fit on validation | 0.0060 | 0.0188 | 0.0032 | 0.0033 | 0.0109 | 0.0023 |
| test climatology (train prevalence) | 0.0341 | — | — | 0.0341 | — | — |

Brier skill vs climatology on test: logistic 0.499 raw → 0.825
Platt-calibrated; gradient boosting 0.900 raw → 0.903 calibrated.
Platt parameters (validation fit): logistic a=1.184, b=−3.853;
gradient boosting a=0.708, b=−1.021. Reliability bins show the
logistic raw model is badly over-confident in mid/high bins (test
bin 0.8–0.9: mean predicted 0.858, observed 0.130, n=46; bin
0.9–1.0: 0.980 vs 0.821, n=268), which Platt largely repairs
(0.9–1.0: 0.987 vs 0.992, n=125). MCE stays large for both raw
models (logistic 0.727, GB 0.327) because mid-probability bins are
sparse (n≤55) — ECE, not MCE, is the stable summary here. QMED has
no validation positives, so no Platt mapping exists for it; its raw
test Brier/log loss/ECE are logistic 0.0143/0.0470/0.0183 and GB
0.0023/0.0075/0.0019 (skill 0.162 / 0.865).

## Operating points (selected on validation only, primary task)

Test columns are evaluation at the frozen threshold, never selection.
Full table for all tasks/models in `operating_points.csv`.

| Criterion (validation) | Model | Threshold | Val P/R | Test P/R/F1 | Test TP/FP/FN |
| --- | --- | ---: | ---: | ---: | ---: |
| max F1 | logistic | 0.944 | 0.762/0.906 | 0.883/0.891/0.887 | 204/27/25 |
| max F1 | grad-boost | 0.745 | 0.891/0.925 | 0.943/0.934/0.939 | 214/13/15 |
| max precision @ recall ≥0.95 | logistic | 0.866 | 0.662/0.962 | 0.771/0.983/0.864 | 225/67/4 |
| max precision @ recall ≥0.95 | grad-boost | 0.075 | 0.739/0.962 | 0.823/0.996/0.901 | 228/49/1 |
| max recall @ precision ≥0.90 | logistic | 0.982 | 0.917/0.623 | 0.959/0.721/0.823 | 165/7/64 |
| max recall @ precision ≥0.90 | grad-boost | 0.883 | 0.922/0.887 | 0.954/0.904/0.928 | 207/10/22 |
| max Youden J | logistic | 0.280 | 0.363/1.000 | 0.538/1.000/0.699 | 229/197/0 |
| max Youden J | grad-boost | 0.002 | 0.477/1.000 | 0.617/1.000/0.763 | 229/142/0 |
| fixed 0.5 (reference) | logistic | 0.500 | 0.441/0.981 | 0.609/1.000/0.757 | 229/147/0 |
| fixed 0.5 (reference) | grad-boost | 0.500 | 0.845/0.925 | 0.917/0.965/0.940 | 221/20/8 |

Negative findings: Youden-J thresholds are operationally poor here
(recall 1.000 bought with 142–197 false alarms); the logistic fixed
0.5 threshold is far too low for its class-weighted probabilities.
The GB fixed-0.5 test F1 (0.940) marginally exceeds its
validation-selected max-F1 point on test (0.939) — noted, not used:
selection stays on validation. Alert rates at max-F1 thresholds are
3.5% of test rows for both models.

## Event-blocked evaluation (test)

Events = positive label days (any station) separated by >14 days:
primary/bankfull 16 events, QMED 12, Q05 19. Detection = ≥1 true
positive in the event window at the frozen threshold.

| Task | Model | Events detected | Median per-event recall | False alarms outside windows | Leave-one-event-out AP min/median/max |
| --- | --- | ---: | ---: | ---: | ---: |
| primary | logistic | 15/16 | 0.887 | 13 / 5,919 rows | 0.947 / 0.960 / 0.967 |
| primary | grad-boost | 16/16 | 0.964 | 3 / 5,919 | 0.983 / 0.987 / 0.988 |
| primary | persistence | 15/16 | 0.750 | 25 / 5,919 | 0.793 / 0.811 / 0.825 |
| bankfull | logistic | 14/16 | 0.904 | 10 / 5,919 | 0.957 / 0.966 / 0.969 |
| bankfull | grad-boost | 16/16 | 0.850 | 2 / 5,919 | 0.983 / 0.986 / 0.988 |
| qmed | logistic | 12/12 | 1.000 | 73 / 5,184 | 0.921 / 0.939 / 0.950 |
| qmed | grad-boost | 11/12 | 0.980 | 2 / 5,184 | 0.974 / 0.981 / 0.983 |
| q05 | logistic | 19/19 | 0.833 | 42 / 6,511 | 0.922 / 0.933 / 0.939 |
| q05 | grad-boost | 19/19 | 0.833 | 14 / 6,511 | 0.959 / 0.966 / 0.968 |

The one primary event missed by logistic and persistence is the
single-positive-day event of 2025-01-29 (1 positive); GB detects it.
LOEO AP ranges are narrow (±0.01 primary), so no single event drives
the headline AP. QMED logistic's 73 outside-window false alarms at
the untuned 0.5 threshold (vs GB's 2) show its threshold, not its
ranking, is the problem. Validation event-blocked results (8 primary
events; logistic detects 7, GB 8, persistence 6) are in
`metrics.json` / `event_blocked.csv`.

## Station-held-out sensitivity (leave-one-station-out, primary)

Refit without the station; threshold from other-station validation.

| Held station | Test positives | Logistic AP (pooled AP) | Logistic P/R | GB AP (pooled AP) | GB P/R | Persistence AP |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Montford | 19 | 0.938 (0.965) | 0.600/0.947 | 0.967 (0.951) | 0.810/0.895 | 0.711 |
| Buildwas | 47 | 0.984 (0.986) | 0.863/0.936 | 0.988 (0.984) | 0.900/0.957 | 0.850 |
| Bewdley | 21 | 0.938 (0.941) | 0.438/1.000 | 0.963 (0.975) | 0.724/1.000 | 0.750 |
| Saxons Lode | 36 | 0.961 (0.975) | 1.000/0.278 | 0.987 (0.991) | 0.943/0.917 | 0.773 |
| Haw Bridge | 106 | 0.971 (0.981) | 1.000/0.311 | 0.978 (0.995) | 0.984/0.566 | 0.908 |

Ranking transfers well (held-out AP within 0.03 of pooled for
primary), but **thresholds do not**: at Saxons Lode and Haw Bridge
the other-station-validation threshold is far too high for the held
downstream station (logistic recall 0.278/0.311 at precision 1.000;
GB recall 0.917/0.566). A deployed threshold would need
station-local validation data. The failure is severe for QMED at
Haw Bridge: held-out AP collapses to 0.483 (logistic) and **0.068
(gradient boosting, below persistence 0.905)** vs pooled 0.956/0.988
— with only 85 QMED training positives at other stations and no
validation positives anywhere, QMED does not transfer to an unseen
downstream station. QMED Montford held-out AP (0.250 logistic,
0.167 GB) rests on 1 test positive and is meaningless; Saxons Lode
has no QMED. Caveats: the held station's one-hot is unseen in
training, and downstream training rows may use it as an upstream
input feature, so this is label-held-out sensitivity, not an
ungauged-catchment test.

## Blockers and caveats (honest)

- **QMED validation has zero positives** (2015–2019, all stations),
  so no validation-chosen threshold, operating point or Platt
  calibration exists; the fixed 0.5 fallback gives logistic recall
  0.989 at precision 0.465 on test (GB 0.904/0.934). QMED AP is
  comparable; its F1 is not tuned and must not be compared with the
  other tasks' F1. Montford QMED has only 1 test positive; Saxons
  Lode has no published QMED at all.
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
  prevalence mixes station regimes; stratified and held-out results
  matter, and pooled thresholds misfire at individual stations
  (see station-held-out).
- **Raw probabilities are not calibrated** (class weighting),
  especially logistic; use the validation-Platt-calibrated values
  (or gradient boosting) if probabilities, not just rankings, are
  needed. Prevalence shifts between splits (primary 0.023 train /
  0.011 validation / 0.035 test) limit how far any calibration
  transfers.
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
