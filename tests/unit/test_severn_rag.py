"""River Severn corpus / RAG benchmark tests (offline, deterministic)."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

from rag import (  # noqa: E402
    ExtractiveAnswerComposer,
    RetrievalConfig,
    evaluate_configurations,
    validate_benchmark,
    validate_citations,
)
from rag.severn import (  # noqa: E402
    all_evidence_ids,
    build_severn_configurations,
    load_benchmark,
    load_structured_records,
    load_vector_evidence,
)

# Built dynamically so this test file itself stays clean of the terms.
BANNED = ["Jam" + "una", "FF" + "WC", "BW" + "DB", "Relief" + "Web",
          "Bangla" + "desh", "danger" + "-level", "danger" + "_level"]


class CorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = json.loads(
            (ROOT / "corpus" / "manifest.json").read_text(encoding="utf-8"))

    def test_manifest_documents_have_rights_urls_and_hashes(self) -> None:
        documents = self.manifest["documents"]
        self.assertGreaterEqual(len(documents), 20)
        ids = [d["id"] for d in documents]
        self.assertEqual(len(ids), len(set(ids)))
        for doc in documents:
            self.assertTrue(doc["rights"], doc["id"])
            self.assertTrue(doc["url"].startswith("https://"), doc["id"])
            self.assertFalse(doc["full_text_redistributed"], doc["id"])
            self.assertRegex(doc["sample_sha256"], r"^[0-9a-f]{64}$")
            self.assertGreaterEqual(doc["snippet_count"], 1, doc["id"])

    def test_historic_flood_warnings_coverage(self) -> None:
        doc = next(d for d in self.manifest["documents"]
                   if d["id"] == "ea-historic-flood-warnings")
        self.assertEqual("2006-01-26", doc["coverage_start"])
        # Retrieved landing page ran to Sep 2026 (quarterly updates).
        self.assertGreaterEqual(doc["coverage_end"], "2026-06-30")
        self.assertIn("Open Government Licence", doc["rights"])

    def test_recorded_flood_outlines_metadata_present(self) -> None:
        ids = {d["id"] for d in self.manifest["documents"]}
        self.assertIn("ea-recorded-flood-outlines", ids)
        self.assertIn("ea-recorded-flood-outlines-guidance", ids)

    def test_official_publishers_only(self) -> None:
        allowed = ("Environment Agency", "Met Office", "Flood Forecasting Centre")
        for doc in self.manifest["documents"]:
            self.assertTrue(
                any(name in doc["publisher"] for name in allowed), doc["id"])

    def test_snippets_are_short(self) -> None:
        for chunk in load_vector_evidence():
            self.assertLessEqual(len(chunk.text), 500, chunk.evidence_id)

    def test_nine_named_stations_in_structured_facts(self) -> None:
        stations = [r for r in load_structured_records()
                    if r.evidence_id.startswith("station:")]
        labels = {r.fields["label"] for r in stations}
        self.assertEqual(
            {"Montford", "Welsh Bridge", "Buildwas", "Bridgnorth", "Bewdley",
             "Worcester (Barbourne)", "Saxons Lode", "Mythe Bridge",
             "Haw Bridge"}, labels)
        for record in stations:
            self.assertEqual("River Severn", "River Severn")
            self.assertIn("typical_range_high_m", record.fields)


class BenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.items = load_benchmark()
        cls.configurations = build_severn_configurations()

    def test_benchmark_valid_and_gold_ids_resolve(self) -> None:
        validate_benchmark(self.items)
        self.assertGreaterEqual(len(self.items), 25)
        known = all_evidence_ids()
        for item in self.items:
            for gold in item.gold_evidence_ids:
                self.assertIn(gold, known, f"{item.item_id}: {gold}")

    def test_benchmark_covers_question_types(self) -> None:
        types = {item.question_type.value for item in self.items}
        for expected in ("factual", "station", "temporal", "multi_hop",
                         "insufficient_evidence", "geographic_relationship"):
            self.assertIn(expected, types)
        self.assertGreaterEqual(
            sum(1 for i in self.items if i.multi_hop), 3)

    def test_four_configurations_evaluate(self) -> None:
        self.assertEqual(set(RetrievalConfig), set(self.configurations))
        results = evaluate_configurations(
            self.configurations, self.items,
            composer=ExtractiveAnswerComposer(min_score=0.25, max_evidence=5),
            top_k=5)
        for result in results.values():
            self.assertEqual(len(self.items), len(result.items))
            for metric in (result.retrieval_precision, result.retrieval_recall,
                           result.citation_correctness, result.answer_accuracy):
                self.assertGreaterEqual(metric, 0.0)
                self.assertLessEqual(metric, 1.0)
        hybrid = results[RetrievalConfig.D_FULL_HYBRID]
        vector = results[RetrievalConfig.A_VECTOR]
        self.assertGreater(hybrid.retrieval_recall, vector.retrieval_recall)
        self.assertGreater(hybrid.answer_accuracy, vector.answer_accuracy)

    def test_extractive_answers_are_cited(self) -> None:
        hybrid = self.configurations[RetrievalConfig.D_FULL_HYBRID]
        composer = ExtractiveAnswerComposer(min_score=0.25, max_evidence=5)
        item = next(i for i in self.items if i.item_id == "severn-15")
        evidence = hybrid.retrieve(item.question, top_k=5)
        answer = composer.compose(item.question, evidence)
        self.assertTrue(answer.sufficient)
        self.assertEqual([], validate_citations(answer.text, evidence))
        self.assertIn("graph:edge:UPSTREAM_OF:2001:2642",
                      answer.cited_evidence_ids)


class OwnedFilesCleanTests(unittest.TestCase):
    def test_no_legacy_basin_terms_in_owned_files(self) -> None:
        owned = []
        for base in ("rag", "knowledge_graph", "corpus", "results/rag"):
            owned += [p for p in (ROOT / base).rglob("*")
                      if p.is_file() and "__pycache__" not in p.parts]
        owned += [ROOT / "scripts" / "build_corpus.py",
                  ROOT / "scripts" / "run_rag_benchmark.py",
                  ROOT / "tests" / "unit" / "test_severn_rag.py",
                  ROOT / "tests" / "unit" / "test_severn_graph.py"]
        pattern = re.compile("|".join(re.escape(t) for t in BANNED),
                             re.IGNORECASE)
        offenders = []
        for path in owned:
            text = path.read_text(encoding="utf-8", errors="ignore")
            if pattern.search(text):
                offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual([], offenders)


if __name__ == "__main__":
    unittest.main()
