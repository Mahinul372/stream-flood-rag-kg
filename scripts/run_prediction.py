#!/usr/bin/env python3
"""Run the River Severn exceedance evaluation on the derived dataset.

Reads ``data/processed/severn_prediction_dataset.csv`` (build it with
``scripts/build_dataset.py``) and writes derived results only to
``results/prediction/``:

* ``metrics.json`` -- full pooled + station-stratified metrics,
  calibration, operating points, event-blocked and
  station-held-out blocks, counts, protocol and warnings;
* ``metrics.csv`` -- one row per task/split/model (pooled);
* ``station_counts.csv`` -- positives by station/split/task;
* ``calibration_bins.csv`` -- reliability bins per task/model/split
  (raw and validation-Platt-calibrated);
* ``operating_points.csv`` -- validation-selected operating points
  with test metrics at the frozen thresholds;
* ``event_blocked.csv`` -- per-event detection/recall per task/model;
* ``station_held_out.csv`` -- leave-one-station-out test metrics;
* ``average_precision_by_task.svg`` -- test AP by task and model;
* ``reliability_primary.svg`` -- primary-task reliability diagram;
* ``operating_points_primary.svg`` -- primary validation PR curves
  with validation-selected operating points;
* ``station_held_out_primary.svg`` -- primary leave-one-station-out
  AP vs pooled-model AP.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingestion.severn import EA_OGL_LICENCE, NRFA_ACKNOWLEDGEMENT  # noqa: E402
from prediction.dataset import rows_from_csv, summarise_rows  # noqa: E402
from prediction.evaluate import evaluate_all  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MODELS = ("ml_logistic", "ml_gradient_boosting",
          "persistence_baseline", "upstream_baseline")
ML_MODELS = ("ml_logistic", "ml_gradient_boosting")
COLOURS = {"ml_logistic": "#1b6ac9", "ml_gradient_boosting": "#c2185b",
           "persistence_baseline": "#8a8d93", "upstream_baseline": "#3f9e6e"}
NAMES = {"ml_logistic": "ML logistic",
         "ml_gradient_boosting": "ML gradient boosting",
         "persistence_baseline": "Persistence",
         "upstream_baseline": "Upstream"}


def write_metrics_csv(tasks: dict, path: Path) -> None:
    fields = ["task", "split", "model", "n", "positives", "prevalence",
              "threshold", "tp", "fp", "tn", "fn", "precision", "recall",
              "f1", "average_precision", "roc_auc", "brier", "log_loss",
              "ece"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for label, task in tasks.items():
            for split in ("validation", "test"):
                if split not in task:
                    continue
                for model in MODELS:
                    metrics = task[split][model]
                    writer.writerow({"task": label, "split": split,
                                     "model": model,
                                     **{f: metrics.get(f) for f in fields[3:]}})


def write_station_counts_csv(tasks: dict, path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["task", "station_key", "split", "positives"])
        for label, task in tasks.items():
            for station_key, by_split in task[
                    "positives_by_station_split"].items():
                for split, positives in by_split.items():
                    writer.writerow([label, station_key, split, positives])


def write_calibration_bins_csv(tasks: dict, path: Path) -> None:
    fields = ["task", "model", "split", "variant", "bin_lower", "bin_upper",
              "n", "positives", "mean_predicted", "observed_frequency",
              "brier", "log_loss", "ece", "brier_skill_vs_climatology"]
    variants = (("validation", "raw", "validation_raw"),
                ("test", "raw", "test_raw"),
                ("test", "platt_calibrated_on_validation",
                 "test_platt_calibrated"))
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for label, task in tasks.items():
            if "calibration" not in task:
                continue
            for model in ML_MODELS:
                entry = task["calibration"]["models"][model]
                for split, variant, key in variants:
                    if key not in entry:
                        continue
                    summary = entry[key]
                    for bin_entry in summary["reliability_bins"]:
                        writer.writerow({
                            "task": label, "model": model, "split": split,
                            "variant": variant,
                            **{f: bin_entry.get(f) for f in fields[4:10]},
                            "brier": summary["brier"],
                            "log_loss": summary["log_loss"],
                            "ece": summary["ece"],
                            "brier_skill_vs_climatology":
                                summary.get("brier_skill_vs_climatology"),
                        })


def write_operating_points_csv(tasks: dict, path: Path) -> None:
    fields = ["task", "model", "criterion", "selection_source", "threshold",
              "validation_precision", "validation_recall", "validation_f1",
              "validation_alert_rate", "test_precision", "test_recall",
              "test_f1", "test_alert_rate", "test_tp", "test_fp",
              "test_fn"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for label, task in tasks.items():
            if "operating_points" not in task:
                continue
            for model in ML_MODELS:
                for point in task["operating_points"][model]["points"]:
                    if point.get("threshold") is None:
                        writer.writerow({
                            "task": label, "model": model,
                            "criterion": point["criterion"],
                            "selection_source": point["selection_source"]})
                        continue
                    validation = point["validation"]
                    test = point["test_at_frozen_threshold"]
                    writer.writerow({
                        "task": label, "model": model,
                        "criterion": point["criterion"],
                        "selection_source": point["selection_source"],
                        "threshold": point["threshold"],
                        "validation_precision": validation["precision"],
                        "validation_recall": validation["recall"],
                        "validation_f1": validation["f1"],
                        "validation_alert_rate": validation["alert_rate"],
                        "test_precision": test["precision"],
                        "test_recall": test["recall"],
                        "test_f1": test["f1"],
                        "test_alert_rate": test["alert_rate"],
                        "test_tp": test["tp"], "test_fp": test["fp"],
                        "test_fn": test["fn"],
                    })


def write_event_blocked_csv(tasks: dict, path: Path) -> None:
    fields = ["task", "split", "model", "event", "start", "positives",
              "tp", "fn", "recall", "detected", "fp_in_window",
              "max_score_on_positives", "leave_one_event_out_ap"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for label, task in tasks.items():
            for split in ("validation", "test"):
                block = task.get(f"event_blocked_{split}")
                if not block:
                    continue
                for model, model_block in block["models"].items():
                    loeo = model_block["leave_one_event_out_ap"]["per_event"]
                    for event in model_block["per_event"]:
                        writer.writerow({
                            "task": label, "split": split, "model": model,
                            **{f: event.get(f) for f in fields[3:12]},
                            "leave_one_event_out_ap": loeo[event["event"] - 1],
                        })


def write_station_held_out_csv(tasks: dict, path: Path) -> None:
    fields = ["task", "held_station", "model", "status", "n_train",
              "train_positives", "n_validation_for_threshold",
              "validation_positives_for_threshold", "threshold",
              "threshold_source", "n_test", "test_positives", "precision",
              "recall", "f1", "average_precision", "roc_auc", "brier",
              "log_loss", "pooled_model_average_precision"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for label, task in tasks.items():
            if "station_held_out" not in task:
                continue
            for station_key, entry in task[
                    "station_held_out"]["stations"].items():
                for model in (*ML_MODELS, "persistence_baseline"):
                    model_entry = entry["models"].get(model, {})
                    metrics = model_entry.get("test", {})
                    writer.writerow({
                        "task": label, "held_station": station_key,
                        "model": model, "status": entry["status"],
                        "n_train": entry["n_train"],
                        "train_positives": entry["train_positives"],
                        "n_validation_for_threshold":
                            entry["n_validation_for_threshold"],
                        "validation_positives_for_threshold":
                            entry["validation_positives_for_threshold"],
                        "threshold": model_entry.get("threshold"),
                        "threshold_source": model_entry.get("threshold_source"),
                        "n_test": entry["n_test"],
                        "test_positives": entry["test_positives"],
                        **{f: metrics.get(f) for f in fields[12:19]},
                        "pooled_model_average_precision": entry.get(
                            "pooled_model_test_average_precision", {}
                        ).get(model),
                    })


def _svg_header(width: int, height: int, title: str, subtitle: str) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="white"/>',
        f'<text x="70" y="32" font-family="sans-serif" font-size="18" '
        f'font-weight="bold">{title}</text>',
        f'<text x="70" y="52" font-family="sans-serif" font-size="12" '
        f'fill="#444">{subtitle}</text>',
    ]


def write_svg(tasks: dict, path: Path) -> None:
    """Grouped bars: test average precision per task/model + prevalence."""
    labels = [label for label, task in tasks.items() if "test" in task]
    width, height = 980, 480
    left, right, top, bottom = 70, 30, 60, 90
    plot_w = width - left - right
    plot_h = height - top - bottom
    parts = _svg_header(
        width, height,
        "River Severn next-water-day exceedance: test average precision",
        "Test label days from 2019-10-01; black tick = prevalence "
        "(no-skill AP). Sparse tasks are flagged in metrics.json.")
    for grid in range(0, 11, 2):
        value = grid / 10
        y = top + plot_h * (1 - value)
        parts.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" '
            'stroke="#ddd"/>')
        parts.append(
            f'<text x="{left - 8}" y="{y + 4:.1f}" text-anchor="end" '
            f'font-family="sans-serif" font-size="11">{value:.1f}</text>')
    group_w = plot_w / max(len(labels), 1)
    bar_w = group_w / 6
    for group_index, label in enumerate(labels):
        task = tasks[label]
        base_x = left + group_index * group_w
        for model_index, model in enumerate(MODELS):
            ap = task["test"][model]["average_precision"]
            if ap is None:
                continue
            x = base_x + (model_index + 1) * bar_w
            bar_h = plot_h * ap
            y = top + plot_h - bar_h
            parts.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w * 0.85:.1f}" '
                f'height="{bar_h:.1f}" fill="{COLOURS[model]}"/>')
            parts.append(
                f'<text x="{x + bar_w * 0.42:.1f}" y="{y - 4:.1f}" '
                'text-anchor="middle" font-family="sans-serif" '
                f'font-size="11">{ap:.3f}</text>')
        prevalence = task["test"]["ml_logistic"]["prevalence"]
        y = top + plot_h * (1 - prevalence)
        parts.append(
            f'<line x1="{base_x + bar_w * 0.7:.1f}" y1="{y:.1f}" '
            f'x2="{base_x + bar_w * 5.3:.1f}" y2="{y:.1f}" '
            'stroke="black" stroke-width="2"/>')
        positives = task["counts"]["test"]["positives"]
        parts.append(
            f'<text x="{base_x + group_w / 2:.1f}" y="{top + plot_h + 22}" '
            'text-anchor="middle" font-family="sans-serif" '
            f'font-size="13">{label}</text>')
        parts.append(
            f'<text x="{base_x + group_w / 2:.1f}" y="{top + plot_h + 40}" '
            'text-anchor="middle" font-family="sans-serif" font-size="11" '
            f'fill="#444">{positives} test positives</text>')
    legend_x = left
    for model in MODELS:
        parts.append(
            f'<rect x="{legend_x}" y="{height - 34}" width="14" height="14" '
            f'fill="{COLOURS[model]}"/>')
        parts.append(
            f'<text x="{legend_x + 20}" y="{height - 22}" '
            f'font-family="sans-serif" font-size="12">{NAMES[model]}</text>')
        legend_x += 220
    parts.append("</svg>")
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")


def _panel_axes(parts: list[str], left: float, top: float, size: float,
                title: str, x_label: str, y_label: str) -> None:
    parts.append(
        f'<text x="{left + size / 2:.0f}" y="{top - 10:.0f}" '
        'text-anchor="middle" font-family="sans-serif" font-size="13" '
        f'font-weight="bold">{title}</text>')
    for grid in range(0, 11, 2):
        value = grid / 10
        y = top + size * (1 - value)
        x = left + size * value
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + size}" '
                     f'y2="{y:.1f}" stroke="#eee"/>')
        parts.append(f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" '
                     f'y2="{top + size}" stroke="#eee"/>')
        parts.append(f'<text x="{left - 6}" y="{y + 4:.1f}" text-anchor="end" '
                     f'font-family="sans-serif" font-size="10">{value:.1f}</text>')
        parts.append(f'<text x="{x:.1f}" y="{top + size + 16}" '
                     'text-anchor="middle" font-family="sans-serif" '
                     f'font-size="10">{value:.1f}</text>')
    parts.append(f'<rect x="{left}" y="{top}" width="{size}" height="{size}" '
                 'fill="none" stroke="#999"/>')
    parts.append(f'<text x="{left + size / 2:.0f}" y="{top + size + 34}" '
                 'text-anchor="middle" font-family="sans-serif" '
                 f'font-size="11">{x_label}</text>')
    parts.append(
        f'<text x="{left - 38}" y="{top + size / 2:.0f}" text-anchor="middle" '
        f'font-family="sans-serif" font-size="11" '
        f'transform="rotate(-90 {left - 38} {top + size / 2:.0f})">'
        f'{y_label}</text>')


def write_reliability_svg(tasks: dict, path: Path) -> None:
    """Primary-task reliability: validation/test, raw probabilities."""
    task = tasks.get("primary", {})
    if "calibration" not in task:
        return
    width, height, size, top = 920, 520, 330, 90
    parts = _svg_header(
        width, height, "Primary task reliability (raw probabilities)",
        "10 equal-width bins; marker area grows with bin count. "
        "Diagonal = perfect calibration. Bin counts in calibration_bins.csv.")
    for panel, (split, key) in enumerate(
            (("validation", "validation_raw"), ("test", "test_raw"))):
        left = 80 + panel * 440
        _panel_axes(parts, left, top, size, split,
                    "mean predicted probability", "observed frequency")
        parts.append(
            f'<line x1="{left}" y1="{top + size}" x2="{left + size}" '
            f'y2="{top}" stroke="#999" stroke-dasharray="4 3"/>')
        for model in ML_MODELS:
            summary = task["calibration"]["models"][model][key]
            points = []
            for entry in summary["reliability_bins"]:
                if not entry["n"]:
                    continue
                x = left + size * entry["mean_predicted"]
                y = top + size * (1 - entry["observed_frequency"])
                points.append((x, y))
                radius = 3 + min(9, entry["n"] ** 0.5 / 6)
                parts.append(
                    f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius:.1f}" '
                    f'fill="{COLOURS[model]}" fill-opacity="0.75"/>')
            if len(points) > 1:
                polyline = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
                parts.append(
                    f'<polyline points="{polyline}" fill="none" '
                    f'stroke="{COLOURS[model]}" stroke-width="1.5"/>')
    legend_x = 80
    for model in ML_MODELS:
        parts.append(f'<circle cx="{legend_x + 7}" cy="{height - 28}" r="7" '
                     f'fill="{COLOURS[model]}"/>')
        parts.append(f'<text x="{legend_x + 20}" y="{height - 24}" '
                     f'font-family="sans-serif" font-size="12">'
                     f'{NAMES[model]}</text>')
        legend_x += 260
    parts.append("</svg>")
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")


def write_operating_points_svg(tasks: dict, path: Path) -> None:
    """Primary validation PR curves + validation-selected points."""
    task = tasks.get("primary", {})
    if "operating_points" not in task:
        return
    width, height, size, top, left = 680, 560, 420, 90, 90
    parts = _svg_header(
        width, height, "Primary task: validation precision-recall",
        "Curves and circled operating points are validation-selected; "
        "test is scored only at the frozen thresholds (operating_points.csv).")
    _panel_axes(parts, left, top, size, "validation",
                "recall", "precision")
    prevalence = task["validation"]["ml_logistic"]["prevalence"]
    y = top + size * (1 - prevalence)
    parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + size}" '
                 f'y2="{y:.1f}" stroke="black" stroke-dasharray="4 3"/>')
    parts.append(f'<text x="{left + size - 4}" y="{y - 5:.1f}" '
                 'text-anchor="end" font-family="sans-serif" font-size="10">'
                 f'prevalence {prevalence:.3f}</text>')
    for model in ML_MODELS:
        curve = task["operating_points"][model]["validation_pr_curve"]
        points = " ".join(
            f"{left + size * point['recall']:.1f},"
            f"{top + size * (1 - point['precision']):.1f}"
            for point in curve)
        parts.append(f'<polyline points="{points}" fill="none" '
                     f'stroke="{COLOURS[model]}" stroke-width="2"/>')
        for point in task["operating_points"][model]["points"]:
            if point.get("threshold") is None:
                continue
            validation = point["validation"]
            x = left + size * validation["recall"]
            y = top + size * (1 - validation["precision"])
            parts.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="none" '
                f'stroke="{COLOURS[model]}" stroke-width="2"/>')
    legend_x = left
    for model in ML_MODELS:
        parts.append(f'<rect x="{legend_x}" y="{height - 34}" width="14" '
                     f'height="14" fill="{COLOURS[model]}"/>')
        parts.append(f'<text x="{legend_x + 20}" y="{height - 22}" '
                     f'font-family="sans-serif" font-size="12">'
                     f'{NAMES[model]}</text>')
        legend_x += 260
    parts.append("</svg>")
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")


def write_station_held_out_svg(tasks: dict, path: Path) -> None:
    """Primary LOSO AP bars with pooled-model AP ticks."""
    task = tasks.get("primary", {})
    if "station_held_out" not in task:
        return
    stations = list(task["station_held_out"]["stations"].items())
    width, height = 980, 500
    left, right, top, bottom = 70, 30, 60, 100
    plot_w, plot_h = width - left - right, height - top - bottom
    parts = _svg_header(
        width, height,
        "Primary task: leave-one-station-out test average precision",
        "Bars = refit without the station (threshold from other-station "
        "validation); black tick = pooled model at that station.")
    for grid in range(0, 11, 2):
        value = grid / 10
        y = top + plot_h * (1 - value)
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" '
                     f'y2="{y:.1f}" stroke="#ddd"/>')
        parts.append(f'<text x="{left - 8}" y="{y + 4:.1f}" text-anchor="end" '
                     f'font-family="sans-serif" font-size="11">{value:.1f}</text>')
    group_w = plot_w / max(len(stations), 1)
    bar_w = group_w / 4
    for group_index, (station_key, entry) in enumerate(stations):
        base_x = left + group_index * group_w
        for model_index, model in enumerate(ML_MODELS):
            metrics = entry["models"].get(model, {}).get("test", {})
            ap = metrics.get("average_precision")
            if ap is None:
                continue
            x = base_x + (model_index + 1) * bar_w
            bar_h = plot_h * ap
            y = top + plot_h - bar_h
            parts.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w * 0.85:.1f}" '
                f'height="{bar_h:.1f}" fill="{COLOURS[model]}"/>')
            parts.append(
                f'<text x="{x + bar_w * 0.42:.1f}" y="{y - 4:.1f}" '
                'text-anchor="middle" font-family="sans-serif" '
                f'font-size="11">{ap:.3f}</text>')
            pooled = entry.get(
                "pooled_model_test_average_precision", {}).get(model)
            if pooled is not None:
                tick_y = top + plot_h * (1 - pooled)
                parts.append(
                    f'<line x1="{x - 2:.1f}" y1="{tick_y:.1f}" '
                    f'x2="{x + bar_w * 0.85 + 2:.1f}" y2="{tick_y:.1f}" '
                    'stroke="black" stroke-width="2"/>')
        parts.append(
            f'<text x="{base_x + group_w / 2:.1f}" y="{top + plot_h + 22}" '
            'text-anchor="middle" font-family="sans-serif" '
            f'font-size="12">{station_key}</text>')
        parts.append(
            f'<text x="{base_x + group_w / 2:.1f}" y="{top + plot_h + 40}" '
            'text-anchor="middle" font-family="sans-serif" font-size="11" '
            f'fill="#444">{entry["test_positives"]} test positives</text>')
    legend_x = left
    for model in ML_MODELS:
        parts.append(f'<rect x="{legend_x}" y="{height - 34}" width="14" '
                     f'height="14" fill="{COLOURS[model]}"/>')
        parts.append(f'<text x="{legend_x + 20}" y="{height - 22}" '
                     f'font-family="sans-serif" font-size="12">'
                     f'{NAMES[model]}</text>')
        legend_x += 260
    parts.append("</svg>")
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        default=str(ROOT / "data" / "processed" / "severn_prediction_dataset.csv"))
    parser.add_argument("--output-dir",
                        default=str(ROOT / "results" / "prediction"))
    args = parser.parse_args()

    rows = rows_from_csv(args.dataset)
    if not rows:
        raise SystemExit(f"no rows in {args.dataset}")
    evaluation = evaluate_all(rows)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset": str(Path(args.dataset).name),
        "reach": "Montford -> Buildwas -> Bewdley -> Saxons Lode -> Haw Bridge "
                 "(non-tidal River Severn, England)",
        "licences": {"ea": EA_OGL_LICENCE, "nrfa": NRFA_ACKNOWLEDGEMENT},
        "summary": summarise_rows(rows),
        **evaluation,
    }
    (output_dir / "metrics.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    write_metrics_csv(evaluation["tasks"], output_dir / "metrics.csv")
    write_station_counts_csv(evaluation["tasks"],
                             output_dir / "station_counts.csv")
    write_calibration_bins_csv(evaluation["tasks"],
                               output_dir / "calibration_bins.csv")
    write_operating_points_csv(evaluation["tasks"],
                               output_dir / "operating_points.csv")
    write_event_blocked_csv(evaluation["tasks"],
                            output_dir / "event_blocked.csv")
    write_station_held_out_csv(evaluation["tasks"],
                               output_dir / "station_held_out.csv")
    write_svg(evaluation["tasks"],
              output_dir / "average_precision_by_task.svg")
    write_reliability_svg(evaluation["tasks"],
                          output_dir / "reliability_primary.svg")
    write_operating_points_svg(evaluation["tasks"],
                               output_dir / "operating_points_primary.svg")
    write_station_held_out_svg(evaluation["tasks"],
                               output_dir / "station_held_out_primary.svg")
    for label, task in evaluation["tasks"].items():
        counts = task["counts"]
        print(f"{label}: positives train={counts['train']['positives']} "
              f"validation={counts['validation']['positives']} "
              f"test={counts['test']['positives']} "
              f"backends={task.get('model_backends')}")
        if "test" in task:
            for model in MODELS:
                metrics = task["test"][model]
                print(f"  test {model}: AP={metrics['average_precision']} "
                      f"F1={metrics['f1']:.3f} P={metrics['precision']:.3f} "
                      f"R={metrics['recall']:.3f} "
                      f"Brier={metrics['brier']} logloss={metrics['log_loss']}")
            for model in ML_MODELS:
                calibration = task["calibration"]["models"][model]
                raw = calibration["test_raw"]
                print(f"  calibration test {model}: Brier={raw['brier']:.4f} "
                      f"logloss={raw['log_loss']:.4f} ECE={raw['ece']:.4f} "
                      f"skill={raw['brier_skill_vs_climatology']:.3f} "
                      f"platt={calibration['platt_status']}")
                events = task["event_blocked_test"]["models"][model]
                print(f"  events test {model}: detected "
                      f"{events['events_detected']}/"
                      f"{task['event_blocked_test']['n_events']} "
                      f"LOEO AP min/med/max="
                      f"{events['leave_one_event_out_ap']['min']}/"
                      f"{events['leave_one_event_out_ap']['median']}/"
                      f"{events['leave_one_event_out_ap']['max']}")
        for warning in task.get("warnings", []):
            print(f"  WARNING: {warning}")
    print(f"wrote results to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
