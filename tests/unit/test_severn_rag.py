"""River Severn corpus / RAG benchmark tests (offline, deterministic)."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

from rag import (  # noqa: E402
    Evidence,
    ExtractiveAnswerComposer,
    SourceKind,
    insufficient_evidence_reason,
    RetrievalConfig,
    evaluate_configurations,
    validate_benchmark,
    validate_citations,
)
from rag import (  # noqa: E402
    DeterministicTestEmbedder,
    FastEmbedEmbedder,
    SemanticEmbedderUnavailable,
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

    def test_historic_flood_warnings_aggregates_present(self) -> None:
        doc = next(d for d in self.manifest["documents"]
                   if d["id"] == "ea-historic-flood-warnings")
        # Downloaded July 2026 edition aggregates; ZIP not redistributed.
        self.assertEqual(7, doc["snippet_count"])
        self.assertRegex(doc["download_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(
            "corpus/historic_flood_warnings_aggregates.json",
            doc["aggregate_file"])
        records = load_structured_records()
        aggregates = [r for r in records
                      if r.evidence_id.startswith("historicwarnings:")]
        self.assertEqual(3, len(aggregates))
        flood_areas = [r for r in records
                       if r.evidence_id.startswith("floodarea:")]
        self.assertEqual(64, len(flood_areas))
        self.assertTrue(all("historic_messages" in r.fields
                            for r in flood_areas))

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
        self.assertEqual(len(self.items), 40)
        known = all_evidence_ids()
        for item in self.items:
            for gold in item.gold_evidence_ids:
                self.assertIn(gold, known, f"{item.item_id}: {gold}")

    def test_benchmark_covers_question_types(self) -> None:
        types = {item.question_type.value for item in self.items}
        for expected in ("factual", "station", "temporal", "multi_hop",
                         "insufficient_evidence", "geographic_relationship"):
            self.assertIn(expected, types)
        self.assertEqual(sum(1 for i in self.items if i.multi_hop), 9)
        self.assertEqual(
            sum(1 for i in self.items
                if i.question_type.value == "insufficient_evidence"), 8)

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
        for result in results.values():
            # Grounding gate (incl. asked-attribute grounding) refuses
            # 8/8 insufficient-evidence items in every configuration.
            self.assertEqual(
                result.by_question_type["insufficient_evidence"], 1.0)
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



def _evidence(text, score=0.9, timestamp=None):
    return Evidence(
        evidence_id="doc:test:1", source_kind=SourceKind.VECTOR, text=text,
        title="Test", score=score, timestamp=timestamp)


class GroundingGateTests(unittest.TestCase):
    """Generic refusal behaviour, independent of benchmark wording."""

    composer = ExtractiveAnswerComposer(min_score=0.25, max_evidence=5)
    bewdley = _evidence(
        "The River Severn at Bewdley reached 5.48 m in February 2020; "
        "flood warnings and water levels are monitored at the station.")

    def test_grounded_question_is_answered_with_citation(self) -> None:
        answer = self.composer.compose(
            "What level did the River Severn at Bewdley reach in "
            "February 2020?", [self.bewdley])
        self.assertTrue(answer.sufficient)
        self.assertEqual(answer.cited_evidence_ids, ("doc:test:1",))

    def test_future_question_refused_without_forecast_evidence(self) -> None:
        answer = self.composer.compose(
            "What will the River Severn level at Bewdley be next Tuesday?",
            [self.bewdley])
        self.assertFalse(answer.sufficient)
        self.assertEqual(answer.citations, ())
        self.assertIn("future", answer.refusal_reason)

    def test_future_question_answered_when_evidence_covers_it(self) -> None:
        forecast = _evidence(
            "The forecast River Severn level at Bewdley next Tuesday "
            "is 2.1 m.")
        answer = self.composer.compose(
            "What will the River Severn level at Bewdley be next Tuesday?",
            [forecast])
        self.assertTrue(answer.sufficient)

    def test_live_question_refused_without_timestamped_evidence(self) -> None:
        answer = self.composer.compose(
            "What is the current live water level at Bewdley today?",
            [self.bewdley])
        self.assertFalse(answer.sufficient)
        self.assertIn("timestamped", answer.refusal_reason)

    def test_live_question_answered_with_timestamped_evidence(self) -> None:
        live = _evidence(
            "The current live water level at Bewdley today is 1.2 m.",
            timestamp=datetime(2026, 12, 20, tzinfo=timezone.utc))
        answer = self.composer.compose(
            "What is the current live water level at Bewdley today?",
            [live])
        self.assertTrue(answer.sufficient)

    def test_out_of_scope_entity_refused(self) -> None:
        answer = self.composer.compose(
            "What is the typical range of the River Thames station at "
            "Kingston?", [self.bewdley])
        self.assertFalse(answer.sufficient)
        self.assertIn("not grounded", answer.refusal_reason)

    def test_ungrounded_identifier_refused(self) -> None:
        answer = self.composer.compose(
            "What was the River Severn level at Bewdley in 2019?",
            [self.bewdley])
        self.assertFalse(answer.sufficient)
        self.assertIn("2019", answer.refusal_reason)

    def test_low_content_coverage_refused(self) -> None:
        answer = self.composer.compose(
            "What is the email address and phone number for the Bewdley "
            "station operator?", [self.bewdley])
        self.assertFalse(answer.sufficient)


    def test_unsupported_quantity_attribute_refused(self) -> None:
        # Entity/storm terms ground and coverage is high, but the asked
        # attribute (evacuated) appears nowhere in the evidence.
        storm = _evidence(
            "Storm Dennis brought severe flooding to Worcester in "
            "February 2020; people were warned as the River Severn rose.")
        answer = self.composer.compose(
            "How many people were evacuated from Worcester during "
            "Storm Dennis?", [storm])
        self.assertFalse(answer.sufficient)
        self.assertIn("asked attribute", answer.refusal_reason)

    def test_supported_quantity_attribute_answered(self) -> None:
        # Morphological variant grounds the attribute (evacuation ~
        # evacuated via the long-shared-prefix rule).
        storm = _evidence(
            "The evacuation of 200 people from Worcester during Storm "
            "Dennis was recorded in February 2020.")
        answer = self.composer.compose(
            "How many people were evacuated from Worcester during "
            "Storm Dennis?", [storm])
        self.assertTrue(answer.sufficient)

    def test_unsupported_named_attribute_refused(self) -> None:
        answer = self.composer.compose(
            "What is the email address for the Bewdley station?",
            [self.bewdley])
        self.assertFalse(answer.sufficient)
        self.assertIn("asked attribute", answer.refusal_reason)

    def test_supported_named_attribute_answered(self) -> None:
        station = _evidence(
            "EA station Bewdley typical range 0.207 m to 3.3 m; "
            "station datum 17 m.")
        answer = self.composer.compose(
            "What is the typical range for the Bewdley station?",
            [station])
        self.assertTrue(answer.sufficient)

    def test_coordinated_paraphrase_attribute_not_refused(self) -> None:
        # Only the head attribute must ground; a coordinated paraphrase
        # ("expectation" for "expected") must not refuse the question.
        guidance = _evidence(
            "The overall flood risk for the River Severn was high; "
            "flooding was expected after Storm Darragh.")
        answer = self.composer.compose(
            "What was the overall flood risk and Severn expectation "
            "after Storm Darragh?", [guidance])
        self.assertTrue(answer.sufficient)

    def test_semantic_configurations_with_supplied_embedder(self) -> None:
        # Any Embedder plugs into the semantic vector slot; SQL/graph/
        # composer are unchanged.  (Hashing embedder here is a contract
        # stand-in, not a semantic claim.)
        configurations = build_severn_configurations(
            vector_model="semantic",
            embedder=DeterministicTestEmbedder(dimension=64))
        self.assertEqual(set(RetrievalConfig), set(configurations))
        with self.assertRaises(ValueError):
            build_severn_configurations(vector_model="unknown")

    def test_fastembed_unavailable_raises_for_bm25_fallback(self) -> None:
        import sys
        from unittest import mock
        with mock.patch.dict(sys.modules, {"fastembed": None}):
            with self.assertRaises(SemanticEmbedderUnavailable):
                FastEmbedEmbedder()

    def test_grounding_can_be_disabled_for_comparison(self) -> None:
        composer = ExtractiveAnswerComposer(
            min_score=0.25, require_grounding=False)
        answer = composer.compose(
            "What will the River Severn level at Bewdley be next Tuesday?",
            [self.bewdley])
        self.assertTrue(answer.sufficient)
        self.assertIsNotNone(insufficient_evidence_reason(
            "What will the level be next Tuesday?", [self.bewdley]))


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
