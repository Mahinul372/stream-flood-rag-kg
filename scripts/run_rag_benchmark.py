#!/usr/bin/env python3
"""Run the River Severn RAG benchmark across configurations A-D.

A vector, B vector+SQL (structured EA station/flood-area facts),
C vector+graph (seed graph neighbourhood + relationship evidence),
D full hybrid.  Two vector models are compared fairly on the same
40 questions with identical SQL/graph/composer: sparse BM25 (lexical
baseline, offline) and local semantic embeddings
(sentence-transformers/all-MiniLM-L6-v2 via fastembed/ONNX, raw cosine
scores, no calibration tuning).  ``--vector both`` (default) falls
back to BM25-only with the reason recorded when fastembed or the model
is unavailable; ``--vector semantic`` fails loudly instead.  Answers
are extractive with [E#] citations; answer correctness is key-phrase
based (see rag/benchmark.py).  Writes results/rag/{metrics.json,
metrics.csv,per_item.csv,chart.svg,README.md}; chart.svg shows the
BM25 baseline.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rag import (  # noqa: E402
    DEFAULT_SEMANTIC_MODEL,
    ExtractiveAnswerComposer,
    SemanticEmbedderUnavailable,
    evaluate_configurations,
)
from rag.severn import build_severn_configurations, load_benchmark  # noqa: E402

TOP_K = 5
MIN_SCORE = 0.25
LABELS = {
    "A_vector": "A vector",
    "B_vector_sql": "B vector+SQL",
    "C_vector_graph": "C vector+graph",
    "D_full_hybrid": "D full hybrid",
}
METRICS = ["retrieval_precision", "retrieval_recall", "citation_correctness",
           "answer_accuracy", "multi_hop_accuracy"]
COLORS = {"A_vector": "#7f8c8d", "B_vector_sql": "#2471a3",
          "C_vector_graph": "#229954", "D_full_hybrid": "#7d3c98"}


def chart_svg(rows: list[dict]) -> str:
    width, height = 880, 460
    plot_w, plot_h = 760, 320
    left, top = 70, 50
    group_w = plot_w / len(METRICS)
    bar_w = group_w / (len(rows) + 1)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img">',
        "<title>River Severn RAG benchmark by configuration</title>",
        f'<rect width="{width}" height="{height}" fill="white"/>',
        f'<text x="{width/2}" y="28" text-anchor="middle" font-family="sans-serif" '
        f'font-size="17" font-weight="bold">River Severn RAG benchmark '
        f'({rows[0]["benchmark_items"]} questions, top-k=5)</text>',
    ]
    for tick in (0, 0.25, 0.5, 0.75, 1.0):
        y = top + plot_h * (1 - tick)
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left+plot_w}" y2="{y:.1f}" stroke="#ddd"/>')
        parts.append(f'<text x="{left-8}" y="{y+4:.1f}" text-anchor="end" '
                     f'font-family="sans-serif" font-size="11">{tick:.2f}</text>')
    for group, metric in enumerate(METRICS):
        gx = left + group * group_w
        for index, row in enumerate(rows):
            value = row[metric] or 0.0
            x = gx + (index + 0.5) * bar_w
            bar_h = plot_h * value
            y = top + plot_h - bar_h
            parts.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w*0.85:.1f}" '
                f'height="{bar_h:.1f}" fill="{COLORS[row["config"]]}"/>')
            parts.append(
                f'<text x="{x+bar_w*0.425:.1f}" y="{y-4:.1f}" text-anchor="middle" '
                f'font-family="sans-serif" font-size="10">{value:.2f}</text>')
        parts.append(
            f'<text x="{gx+group_w/2:.1f}" y="{top+plot_h+20}" text-anchor="middle" '
            f'font-family="sans-serif" font-size="12">{"key-phrase coverage" if metric == "answer_accuracy" else metric.replace("_", " ")}</text>')
    legend_x = left
    for row in rows:
        parts.append(f'<rect x="{legend_x}" y="{height-32}" width="14" height="14" '
                     f'fill="{COLORS[row["config"]]}"/>')
        parts.append(f'<text x="{legend_x+20}" y="{height-20}" font-family="sans-serif" '
                     f'font-size="12">{LABELS[row["config"]]}</text>')
        legend_x += 190
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vector", choices=("bm25", "semantic", "both"),
                        default="both",
                        help="vector model(s) to evaluate (default both, "
                             "BM25 fallback if semantic unavailable)")
    args = parser.parse_args()

    items = load_benchmark()
    composer = ExtractiveAnswerComposer(min_score=MIN_SCORE, max_evidence=TOP_K)
    insufficient = [i for i in items
                    if i.question_type.value == "insufficient_evidence"]
    answerable = [i for i in items if i not in insufficient]

    models = ["bm25", "semantic"] if args.vector == "both" else [args.vector]
    rows_by_model: dict[str, list[dict]] = {}
    per_item: list[dict] = []
    configurations_by_model = {}
    semantic_unavailable = None
    for vector_model in models:
        try:
            configurations = build_severn_configurations(
                top_k_per_source=TOP_K, vector_model=vector_model)
        except SemanticEmbedderUnavailable as exc:
            if args.vector == "semantic":
                raise SystemExit(f"semantic embeddings unavailable: {exc}")
            semantic_unavailable = str(exc)
            print(f"WARNING: {exc}; reporting BM25 only", file=sys.stderr)
            continue
        configurations_by_model[vector_model] = configurations
        results = evaluate_configurations(
            configurations, items, composer=composer, top_k=TOP_K)
        rows = []
        for config, result in results.items():
            correct = {r.item_id: r.answer_correctness for r in result.items}
            rows.append({
                "vector_model": vector_model,
                "config": config.value,
                "label": LABELS[config.value],
                "benchmark_items": len(items),
                "top_k": TOP_K,
                "retrieval_precision": round(result.retrieval_precision, 4),
                "retrieval_recall": round(result.retrieval_recall, 4),
                "citation_correctness": round(result.citation_correctness, 4),
                "answer_accuracy": round(result.answer_accuracy, 4),
                "answerable_accuracy": round(
                    sum(correct[i.item_id] for i in answerable)
                    / len(answerable), 4),
                "refusal_accuracy": round(
                    sum(correct[i.item_id] for i in insufficient)
                    / len(insufficient), 4),
                "multi_hop_accuracy": (
                    round(result.multi_hop_accuracy, 4)
                    if result.multi_hop_accuracy is not None else None),
                "mean_latency_ms": round(result.mean_latency_seconds * 1000, 3),
                "by_question_type": {k: round(v, 4)
                                     for k, v in result.by_question_type.items()},
            })
            gold = {item.item_id: item.gold_evidence_ids for item in items}
            for item_result in result.items:
                per_item.append({
                    "vector_model": vector_model,
                    "config": config.value,
                    "item_id": item_result.item_id,
                    "gold_evidence_ids": ";".join(gold[item_result.item_id]),
                    "retrieved_evidence_ids": ";".join(
                        item_result.retrieved_evidence_ids),
                    "cited_evidence_ids": ";".join(
                        item_result.cited_evidence_ids),
                    "retrieval_precision": round(
                        item_result.retrieval_precision, 4),
                    "retrieval_recall": round(item_result.retrieval_recall, 4),
                    "citation_correctness": round(
                        item_result.citation_correctness, 4),
                    "answer_correctness": item_result.answer_correctness,
                    "multi_hop": item_result.multi_hop,
                    "sufficient": item_result.sufficient,
                    "latency_ms": round(item_result.latency_seconds * 1000, 3),
                })
        rows_by_model[vector_model] = rows

    rows = rows_by_model.get("bm25") or rows_by_model["semantic"]
    semantic_rows = rows_by_model.get("semantic")
    comparison = None
    if semantic_rows and "bm25" in rows_by_model:
        comparison = [{
            "config": sem["config"],
            "answer_accuracy_delta_semantic_minus_bm25": round(
                sem["answer_accuracy"] - base["answer_accuracy"], 4),
            "retrieval_recall_delta": round(
                sem["retrieval_recall"] - base["retrieval_recall"], 4),
            "refusal_accuracy_bm25": base["refusal_accuracy"],
            "refusal_accuracy_semantic": sem["refusal_accuracy"],
        } for base, sem in zip(rows_by_model["bm25"], semantic_rows)]

    # Sample cited answers from the BM25 full-hybrid configuration
    # (severn-40 included: the unsupported-attribute refusal).
    sample_model = "bm25" if "bm25" in configurations_by_model else "semantic"
    configurations = configurations_by_model[sample_model]
    hybrid = configurations[[c for c in configurations
                             if c.value == "D_full_hybrid"][0]]
    samples = []
    for item in items:
        if item.item_id in ("severn-02", "severn-15", "severn-18",
                            "severn-27", "severn-40"):
            evidence = hybrid.retrieve(item.question, top_k=TOP_K)
            answer = composer.compose(item.question, evidence)
            samples.append({
                "item_id": item.item_id, "question": item.question,
                "answer": answer.text, "sufficient": answer.sufficient,
                "refusal_reason": answer.refusal_reason,
                "citations": [{"label": c.label, "evidence_id": c.evidence_id,
                               "source_kind": c.source_kind, "title": c.title,
                               "url": c.url} for c in answer.citations],
            })

    out = ROOT / "results" / "rag"
    out.mkdir(parents=True, exist_ok=True)
    refusal_note = (
        "Insufficient-evidence refusal is a lexical grounding gate "
        "(future/live intent, named-entity and identifier grounding, "
        "asked-attribute grounding, content-token coverage), not "
        "semantic entailment. The asked-attribute check refuses a "
        "question whose counted entity/predicate or named attribute "
        "does not appear in the retrieved evidence (e.g. an evacuation "
        "count for a well-documented storm), which the entity terms "
        "alone would otherwise ground.")
    payload = {
        "benchmark": "River Severn verified RAG benchmark",
        "benchmark_items": len(items),
        "multi_hop_items": sum(1 for i in items if i.multi_hop),
        "insufficient_evidence_items": len(insufficient),
        "top_k": TOP_K,
        "composer": {"type": "extractive", "min_score": MIN_SCORE,
                     "max_evidence": TOP_K, "require_grounding": True,
                     "min_coverage": composer.min_coverage,
                     "grounding_gate": "future/live intent, named-entity, "
                     "identifier and asked-attribute grounding, "
                     "content-token coverage "
                     "(rag.answer.insufficient_evidence_reason)"},
        "vector_models": {
            "bm25": "sparse BM25 over official-document snippets "
                    "(lexical baseline; score squash raw/(4+raw))",
            "semantic": f"fastembed ONNX {DEFAULT_SEMANTIC_MODEL} "
                        "(384-d, local CPU, raw cosine scores, no "
                        "calibration tuning)"
                        if semantic_rows else
                        f"unavailable in this run: {semantic_unavailable}",
        },
        "answer_scoring": "key-phrase containment in the extractive answer; "
                          "insufficient-evidence items correct only on refusal",
        "configurations": rows,
        "semantic_configurations": semantic_rows,
        "comparison_semantic_vs_bm25": comparison,
        "sample_answers_full_hybrid": samples,
        "sample_vector_model": sample_model,
        "limitations": [
            f"{len(items)} hand-authored questions over a 21-document "
            "snippet corpus; not a generalisation estimate. Accuracy "
            "differences of one question are 0.025 and not significant.",
            "Modality separation by design: structured station/flood-area "
            "facts exist only in the SQL pool and relationship facts only "
            "as graph edge evidence, so B/C/D gains partly measure "
            "coverage, not ranking quality alone.",
            "Semantic scores are raw MiniLM cosines merged against "
            "SQL/graph scores without calibration tuning; on this small "
            "all-flood corpus cosines run high, so semantic chunks can "
            "displace structured/graph gold evidence in the hybrid "
            "merge. No LLM synthesis: answers are verbatim excerpts "
            "with citations.",
            refusal_note,
            "Retrieval precision is low because top-k=5 is always filled "
            "and gold sets are small (usually one evidence id); "
            "precision/recall for empty-gold insufficient-evidence items "
            "score 1 only when nothing is retrieved, so they depress "
            "both means even when refusal is correct. Citation "
            "correctness counts a refusal on an empty-gold item as 1 "
            "and a refusal on an answerable item as 0.",
            "Latency is in-memory Python on this shared VM with large run-to-run variance; not a serving claim.",
        ],
    }
    (out / "metrics.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    all_rows = [row for model_rows in rows_by_model.values()
                for row in model_rows]
    with open(out / "metrics.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "vector_model", "config", "label", "benchmark_items", "top_k",
            "retrieval_precision", "retrieval_recall", "citation_correctness",
            "answer_accuracy", "answerable_accuracy", "refusal_accuracy",
            "multi_hop_accuracy", "mean_latency_ms"],
            extrasaction="ignore")
        writer.writeheader()
        writer.writerows(all_rows)
    with open(out / "per_item.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(per_item[0].keys()))
        writer.writeheader()
        writer.writerows(per_item)
    (out / "chart.svg").write_text(chart_svg(rows), encoding="utf-8")

    lines = [
        "# River Severn RAG benchmark results",
        "",
        f"{len(items)} verified questions "
        f"({payload['multi_hop_items']} multi-hop, "
        f"{payload['insufficient_evidence_items']} insufficient-evidence), "
        f"top-k={TOP_K}, extractive cited excerpts (no language model), "
        "key-phrase coverage scoring. In-memory retrieval; does not test "
        "Neo4j/pgvector serving. Refusal rules are hand-written and were "
        "refined against this benchmark, so refusal 8/8 is not an "
        "independent generalisation test. "
        "Two vector models on identical SQL/graph/composer: sparse BM25 "
        "(lexical baseline) and local semantic embeddings "
        f"({DEFAULT_SEMANTIC_MODEL} via fastembed/ONNX, 384-d, raw "
        "cosine). Chart shows the BM25 baseline.",
        "",
        "| Vector | Config | Precision | Recall | Citation correctness | Key-phrase coverage | Answerable coverage | Refusal accuracy | Multi-hop accuracy | Mean latency (ms) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in all_rows:
        lines.append(
            f"| {row['vector_model']} | {row['label']} | "
            f"{row['retrieval_precision']:.3f} | "
            f"{row['retrieval_recall']:.3f} | {row['citation_correctness']:.3f} | "
            f"{row['answer_accuracy']:.3f} | {row['answerable_accuracy']:.3f} | "
            f"{row['refusal_accuracy']:.3f} | {row['multi_hop_accuracy']:.3f} | "
            f"{row['mean_latency_ms']:.2f} |")
    if semantic_unavailable:
        lines += ["", f"Semantic model unavailable in this run "
                      f"({semantic_unavailable}); BM25 only."]
    lines += ["", "![Benchmark chart](chart.svg)", "", "## Limitations", ""]
    lines += [f"- {text}" for text in payload["limitations"]]
    lines += ["", "Files: `metrics.json`, `metrics.csv`, `per_item.csv`, "
              "`chart.svg`. Regenerate: `python3 scripts/run_rag_benchmark.py` "
              "(after `python3 scripts/build_corpus.py`; semantic rows need "
              "`pip install fastembed` and the one-time model download, "
              "otherwise the script reports BM25 only).", ""]
    (out / "README.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(all_rows, indent=2))


if __name__ == "__main__":
    main()
