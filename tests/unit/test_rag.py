"""Unit tests for the RAG slice.

ALL evidence, graph data, and benchmark items below are SYNTHETIC
UNIT-TEST FIXTURES ONLY (fictional station "SYN-A", invented fixture
sentences).  They verify software behaviour and harness arithmetic and
must never be used for research claims.  Real ReliefWeb/FFWC corpora
remain gated (see DATA_AUDIT.md).
"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from rag import (
    INSUFFICIENT_EVIDENCE_TEXT,
    BenchmarkItem,
    DeterministicTestEmbedder,
    Evidence,
    ExtractiveAnswerComposer,
    GraphEdge,
    GraphNode,
    InMemoryGraphRetriever,
    InMemorySqlEvidenceRetriever,
    InMemoryVectorRetriever,
    QuestionType,
    RetrievalConfig,
    RetrievalQuery,
    SourceKind,
    StructuredRecord,
    build_all_configurations,
    build_retriever,
    cosine_similarity,
    evaluate_configurations,
    evaluate_retriever,
    merge_evidence,
    normalize_answer,
    validate_benchmark,
    validate_citations,
)

UTC = timezone.utc
T0 = datetime(2026, 7, 1, 9, 0, tzinfo=UTC)  # synthetic fixture time


def vector_doc(evidence_id, text, **kwargs):
    """Synthetic fixture evidence (unit-test only)."""
    return Evidence(
        evidence_id=evidence_id, source_kind=SourceKind.VECTOR, text=text,
        title=f"Fixture {evidence_id}", source="synthetic-fixture",
        url="https://example.invalid/fixture", **kwargs,
    )


def make_components():
    """Synthetic fixture corpus shared by configuration tests."""
    vector = InMemoryVectorRetriever(
        [
            vector_doc("vec-1", "Jamuna river level rising near fixture station alpha",
                       station_id="SYN-A", timestamp=T0),
            vector_doc("vec-2", "Rainfall accumulation increased upstream fixture"),
            vector_doc("vec-3", "Unrelated fixture text about cooking rice"),
        ],
        scoring="lexical",
    )
    sql = InMemorySqlEvidenceRetriever(
        [
            StructuredRecord(
                evidence_id="sql-1",
                text="Fixture station alpha water level record",
                station_id="SYN-A", timestamp=T0,
                fields={"water_level_m": "9.5", "danger_level_m": "10.0"},
            ),
            StructuredRecord(
                evidence_id="sql-2",
                text="Fixture station beta water level record",
                station_id="SYN-B", timestamp=T0,
                fields={"water_level_m": "8.0"},
            ),
        ]
    )
    graph = InMemoryGraphRetriever(
        nodes=[
            GraphNode("station-alpha", "Station", "fixture station alpha",
                      station_id="SYN-A", evidence_ids=("graph-1",)),
            GraphNode("district-one", "District", "fixture district",
                      evidence_ids=("graph-2",)),
        ],
        edges=[GraphEdge("station-alpha", "district-one", "located_in",
                         evidence_ids=("graph-3",))],
        evidence=[
            Evidence("graph-1", SourceKind.GRAPH,
                     "Fixture station alpha is monitored daily",
                     station_id="SYN-A", timestamp=T0),
            Evidence("graph-2", SourceKind.GRAPH,
                     "Fixture district flood preparedness note"),
            Evidence("graph-3", SourceKind.GRAPH,
                     "Fixture station alpha located in fixture district"),
        ],
    )
    return vector, sql, graph


class EvidenceAndEmbeddingTests(unittest.TestCase):
    def test_evidence_validation_and_provenance_preserved_on_rescore(self):
        item = vector_doc("vec-1", "fixture text", station_id="SYN-A", timestamp=T0)
        rescored = item.with_score(0.7)
        self.assertEqual(0.7, rescored.score)
        self.assertEqual(item.title, rescored.title)
        self.assertEqual("SYN-A", rescored.station_id)
        with self.assertRaises(ValueError):
            vector_doc("", "fixture")
        with self.assertRaises(ValueError):
            Evidence("x", SourceKind.VECTOR, "fixture", url="ftp://example.invalid")
        with self.assertRaises(ValueError):
            Evidence("x", SourceKind.VECTOR, "fixture",
                     timestamp=datetime(2026, 7, 1))  # naive

    def test_deterministic_test_embedder_contract(self):
        embedder = DeterministicTestEmbedder(dimension=32)
        first = embedder.embed(["jamuna river level", "jamuna river level"])
        self.assertEqual(first[0], first[1])  # deterministic
        self.assertEqual(32, len(first[0]))
        self.assertAlmostEqual(1.0, cosine_similarity(first[0], first[1]))
        empty = embedder.embed([""])[0]
        self.assertEqual(0.0, cosine_similarity(empty, first[0]))


class RetrieverTests(unittest.TestCase):
    def setUp(self):
        self.vector, self.sql, self.graph = make_components()

    def test_vector_lexical_ranking_and_determinism(self):
        results = self.vector.retrieve("jamuna river level", top_k=2)
        self.assertEqual("vec-1", results[0].evidence_id)
        self.assertEqual(results, self.vector.retrieve("jamuna river level", top_k=2))
        self.assertTrue(all(r.source_kind is SourceKind.VECTOR for r in results))

    def test_vector_hash_embedding_retriever(self):
        retriever = InMemoryVectorRetriever(
            [vector_doc("vec-1", "jamuna river level rising"),
             vector_doc("vec-2", "cooking rice recipe")],
            scoring="hash_embedding",
        )
        results = retriever.retrieve("jamuna river level", top_k=1)
        self.assertEqual("vec-1", results[0].evidence_id)

    def test_vector_rejects_wrong_kind_and_duplicates(self):
        with self.assertRaises(ValueError):
            InMemoryVectorRetriever(
                [Evidence("x", SourceKind.SQL, "fixture")], scoring="lexical"
            )
        with self.assertRaises(ValueError):
            InMemoryVectorRetriever(
                [vector_doc("dup", "a"), vector_doc("dup", "b")], scoring="lexical"
            )

    def test_sql_filters_are_exact(self):
        query = RetrievalQuery(text="water level", station_id="SYN-A")
        results = self.sql.retrieve(query, top_k=5)
        self.assertEqual(["sql-1"], [r.evidence_id for r in results])
        self.assertEqual("9.5", results[0].metadata["water_level_m"])
        time_query = RetrievalQuery(
            text="water level", start=T0 + timedelta(days=1)
        )
        self.assertEqual([], self.sql.retrieve(time_query))

    def test_graph_traversal_collects_neighbourhood_with_decay(self):
        results = self.graph.retrieve(
            RetrievalQuery(text="fixture station alpha", station_id="SYN-A"),
            top_k=5,
        )
        ids = [r.evidence_id for r in results]
        self.assertIn("graph-1", ids)  # seed node evidence
        self.assertIn("graph-3", ids)  # edge evidence
        self.assertIn("graph-2", ids)  # one-hop neighbour evidence
        self.assertTrue(all(r.source_kind is SourceKind.GRAPH for r in results))
        by_id = {r.evidence_id: r for r in results}
        self.assertGreater(by_id["graph-1"].score, by_id["graph-2"].score)

    def test_graph_unknown_references_raise(self):
        with self.assertRaises(ValueError):
            InMemoryGraphRetriever(
                nodes=[GraphNode("a", "Station", "alpha")],
                edges=[GraphEdge("a", "missing", "located_in")],
                evidence=[],
            )


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.vector, self.sql, self.graph = make_components()
        self.configs = build_all_configurations(
            vector=self.vector, sql=self.sql, graph=self.graph
        )

    def test_four_configurations_return_expected_kinds(self):
        query = RetrievalQuery(text="fixture station alpha water level",
                               station_id="SYN-A")
        kinds = {
            config: {e.source_kind for e in retriever.retrieve(query, top_k=10)}
            for config, retriever in self.configs.items()
        }
        self.assertEqual({SourceKind.VECTOR}, kinds[RetrievalConfig.A_VECTOR])
        self.assertEqual(
            {SourceKind.VECTOR, SourceKind.SQL},
            kinds[RetrievalConfig.B_VECTOR_SQL],
        )
        self.assertEqual(
            {SourceKind.VECTOR, SourceKind.GRAPH},
            kinds[RetrievalConfig.C_VECTOR_GRAPH],
        )
        self.assertEqual(
            {SourceKind.VECTOR, SourceKind.SQL, SourceKind.GRAPH},
            kinds[RetrievalConfig.D_FULL_HYBRID],
        )

    def test_missing_component_raises(self):
        with self.assertRaises(ValueError):
            build_retriever(RetrievalConfig.B_VECTOR_SQL, vector=self.vector)
        with self.assertRaises(ValueError):
            build_retriever(RetrievalConfig.D_FULL_HYBRID,
                            vector=self.vector, sql=self.sql)

    def test_merge_deduplicates_and_preserves_provenance(self):
        from_sql = Evidence("shared", SourceKind.SQL, "fixture", score=0.4,
                            title="SQL copy")
        from_graph = Evidence("shared", SourceKind.GRAPH, "fixture", score=0.9,
                              title="Graph copy", url="https://example.invalid/x")
        merged = merge_evidence([[from_sql], [from_graph]], top_k=5)
        self.assertEqual(1, len(merged))
        self.assertEqual(SourceKind.GRAPH, merged[0].source_kind)
        self.assertEqual("sql", merged[0].metadata["also_retrieved_via"])
        self.assertEqual("https://example.invalid/x", merged[0].url)


class AnswerTests(unittest.TestCase):
    def test_extractive_answer_cites_every_line(self):
        evidence = [
            vector_doc("vec-1", "Fixture level is rising.").with_score(0.9),
            Evidence("sql-1", SourceKind.SQL, "Fixture record value 9.5.",
                     station_id="SYN-A", score=0.8),
        ]
        answer = ExtractiveAnswerComposer().compose("What is happening?", evidence)
        self.assertTrue(answer.sufficient)
        self.assertIn("[E1]", answer.text)
        self.assertIn("[E2]", answer.text)
        self.assertEqual(("vec-1", "sql-1"), answer.cited_evidence_ids)
        self.assertEqual([], validate_citations(answer.text, evidence))

    def test_insufficient_evidence_when_none_or_below_threshold(self):
        composer = ExtractiveAnswerComposer(min_score=0.5)
        empty = composer.compose("Question?", [])
        self.assertFalse(empty.sufficient)
        self.assertEqual(INSUFFICIENT_EVIDENCE_TEXT, empty.text)
        self.assertEqual((), empty.citations)
        weak = composer.compose(
            "Question?", [vector_doc("vec-1", "fixture").with_score(0.2)]
        )
        self.assertFalse(weak.sufficient)

    def test_validate_citations_flags_bad_references(self):
        evidence = [vector_doc("vec-1", "fixture")]
        self.assertTrue(validate_citations("Claim [E2].", evidence))
        self.assertTrue(validate_citations("Uncited claim.", evidence))
        self.assertEqual(
            [], validate_citations(INSUFFICIENT_EVIDENCE_TEXT, evidence)
        )


def benchmark_items():
    """Synthetic fixture benchmark (harness arithmetic only)."""
    return [
        BenchmarkItem(
            item_id="q1",
            question="fixture station alpha water level",
            question_type=QuestionType.STATION,
            reference_answer="Fixture station alpha water level record",
            gold_evidence_ids=("sql-1",),
            station_id="SYN-A",
        ),
        BenchmarkItem(
            item_id="q2",
            question="fixture station alpha district",
            question_type=QuestionType.MULTI_HOP,
            reference_answer="fixture multi-hop reference",
            gold_evidence_ids=("graph-1", "graph-3"),
            multi_hop=True,
            station_id="SYN-A",
        ),
        BenchmarkItem(
            item_id="q3",
            question="zzqq unrelated fixture tokens",
            question_type=QuestionType.INSUFFICIENT_EVIDENCE,
            reference_answer=INSUFFICIENT_EVIDENCE_TEXT,
            gold_evidence_ids=(),
        ),
    ]


class BenchmarkTests(unittest.TestCase):
    def test_schema_validation(self):
        with self.assertRaises(ValueError):
            BenchmarkItem(
                item_id="bad", question="q?", question_type=QuestionType.FACTUAL,
                reference_answer="a", gold_evidence_ids=(),
            )
        with self.assertRaises(ValueError):
            BenchmarkItem(
                item_id="bad2", question="q?",
                question_type=QuestionType.MULTI_HOP, reference_answer="a",
                gold_evidence_ids=("only-one",), multi_hop=True,
            )
        items = benchmark_items()
        with self.assertRaises(ValueError):
            validate_benchmark(items + [items[0]])

    def test_normalize_answer(self):
        self.assertEqual("level 9 5 m", normalize_answer("Level: 9.5 m [E1]"))

    def test_harness_metrics_with_fake_timer_and_manual_labels(self):
        vector, sql, graph = make_components()
        configs = build_all_configurations(vector=vector, sql=sql, graph=graph)
        ticks = iter([float(i) for i in range(100)])  # 1s per item, deterministic
        results = evaluate_configurations(
            configs,
            benchmark_items(),
            manual_labels={"q1": True, "q2": False, "q3": True},
            timer=lambda: next(ticks),
        )
        self.assertEqual(set(RetrievalConfig), set(results))
        hybrid = results[RetrievalConfig.D_FULL_HYBRID]
        self.assertAlmostEqual(2 / 3, hybrid.answer_accuracy)
        self.assertAlmostEqual(0.0, hybrid.multi_hop_accuracy)
        self.assertAlmostEqual(1.0, hybrid.mean_latency_seconds)
        self.assertAlmostEqual(3.0, hybrid.total_latency_seconds)
        # q1 gold sql-1 is retrieved+cited by B and D but not by A.
        self.assertGreater(
            results[RetrievalConfig.B_VECTOR_SQL].retrieval_recall,
            results[RetrievalConfig.A_VECTOR].retrieval_recall,
        )
        for result in results.values():
            self.assertEqual(3, len(result.items))
            for item in result.items:
                self.assertTrue(0.0 <= item.retrieval_precision <= 1.0)
                self.assertTrue(0.0 <= item.citation_correctness <= 1.0)

    def test_exact_match_answer_correctness_without_manual_labels(self):
        vector, sql, graph = make_components()
        retriever = build_retriever(
            RetrievalConfig.B_VECTOR_SQL, vector=vector, sql=sql
        )
        # Composer output is extractive with a header, so exact match is
        # strict: this documents that manual labels are the defensible route.
        result = evaluate_retriever(retriever, benchmark_items()[:1])
        self.assertEqual(0.0, result.answer_accuracy)
        self.assertIsNone(result.multi_hop_accuracy)


if __name__ == "__main__":
    unittest.main()
