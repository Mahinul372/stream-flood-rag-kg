#!/usr/bin/env python3
"""Run the River Severn exceedance evaluation on the derived dataset.

Reads ``data/processed/severn_prediction_dataset.csv`` (build it with
``scripts/build_dataset.py``) and writes derived results only to
``results/prediction/``:

* ``metrics.json`` -- full pooled + station-stratified metrics,
  positive counts by split/station, protocol and warnings;
* ``metrics.csv`` -- one row per task/split/model (pooled);
* ``station_counts.csv`` -- positives by station/split/task;
* ``average_precision_by_task.svg`` -- test average precision by
  task and model, with prevalence as the no-skill reference.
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
MODELS = ("ml_logistic", "persistence_baseline", "upstream_baseline")


def write_metrics_csv(tasks: dict, path: Path) -> None:
    fields = ["task", "split", "model", "n", "positives", "prevalence",
              "threshold", "tp", "fp", "tn", "fn", "precision", "recall",
              "f1", "average_precision", "roc_auc", "brier"]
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


def write_svg(tasks: dict, path: Path) -> None:
    """Grouped bars: test average precision per task/model + prevalence."""
    labels = [label for label, task in tasks.items() if "test" in task]
    width, height = 920, 480
    left, right, top, bottom = 70, 30, 60, 90
    plot_w = width - left - right
    plot_h = height - top - bottom
    colours = {"ml_logistic": "#1b6ac9", "persistence_baseline": "#8a8d93",
               "upstream_baseline": "#3f9e6e"}
    names = {"ml_logistic": "ML logistic", "persistence_baseline": "Persistence",
             "upstream_baseline": "Upstream"}
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="white"/>',
        '<text x="70" y="32" font-family="sans-serif" font-size="18" '
        'font-weight="bold">River Severn next-water-day exceedance: '
        'test average precision</text>',
        '<text x="70" y="52" font-family="sans-serif" font-size="12" '
        'fill="#444">Test label days from 2019-10-01; black tick = '
        'prevalence (no-skill AP). Sparse tasks are flagged in metrics.json.</text>',
    ]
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
    bar_w = group_w / 5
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
                f'height="{bar_h:.1f}" fill="{colours[model]}"/>')
            parts.append(
                f'<text x="{x + bar_w * 0.42:.1f}" y="{y - 4:.1f}" '
                'text-anchor="middle" font-family="sans-serif" '
                f'font-size="11">{ap:.3f}</text>')
        prevalence = task["test"]["ml_logistic"]["prevalence"]
        y = top + plot_h * (1 - prevalence)
        parts.append(
            f'<line x1="{base_x + bar_w * 0.7:.1f}" y1="{y:.1f}" '
            f'x2="{base_x + bar_w * 4.3:.1f}" y2="{y:.1f}" '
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
            f'fill="{colours[model]}"/>')
        parts.append(
            f'<text x="{legend_x + 20}" y="{height - 22}" '
            f'font-family="sans-serif" font-size="12">{names[model]}</text>')
        legend_x += 190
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
    write_svg(evaluation["tasks"],
              output_dir / "average_precision_by_task.svg")
    for label, task in evaluation["tasks"].items():
        counts = task["counts"]
        print(f"{label}: positives train={counts['train']['positives']} "
              f"validation={counts['validation']['positives']} "
              f"test={counts['test']['positives']} "
              f"backend={task.get('model_backend')}")
        if "test" in task:
            for model in MODELS:
                metrics = task["test"][model]
                print(f"  test {model}: AP={metrics['average_precision']} "
                      f"F1={metrics['f1']:.3f} P={metrics['precision']:.3f} "
                      f"R={metrics['recall']:.3f}")
        for warning in task.get("warnings", []):
            print(f"  WARNING: {warning}")
    print(f"wrote results to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
