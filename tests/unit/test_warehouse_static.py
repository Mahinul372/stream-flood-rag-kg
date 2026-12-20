"""Static tests for the warehouse slice (migrations + dbt artifacts).

These verify required Severn objects/constraints and the audit's
honesty rules textually; live execution evidence is in the runbook.
"""

from __future__ import annotations

import re
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WAREHOUSE = ROOT / "warehouse"
sys.path.insert(0, str(ROOT))

from warehouse import validation  # noqa: E402


def read_tree(*parts: str, suffix: str) -> dict[str, str]:
    base = WAREHOUSE.joinpath(*parts)
    return {p.name: p.read_text(encoding="utf-8")
            for p in sorted(base.glob(f"*{suffix}"))}


class MigrationStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.migrations = read_tree("migrations", suffix=".sql")
        cls.sql = "\n".join(cls.migrations.values())
        cls.sql_lower = cls.sql.lower()

    def test_migrations_are_ordered_and_present(self) -> None:
        self.assertEqual(
            ["001_extensions_schemas.sql", "002_provenance_and_bronze.sql",
             "003_silver.sql", "004_gold.sql", "005_indexes.sql",
             "006_dbt_incremental_compatibility.sql",
             "007_pgvector_evidence_chunks.sql"],
            sorted(self.migrations))

    def test_extensions_and_schemas(self) -> None:
        for ext in ("postgis", "vector", "pgcrypto", "pg_trgm"):
            self.assertIn(f"create extension if not exists {ext}", self.sql_lower)
        for schema in ("bronze", "silver", "gold"):
            self.assertIn(f"create schema if not exists {schema}", self.sql_lower)

    def test_required_tables_and_views(self) -> None:
        for obj in (
            "bronze.sources", "bronze.ingestion_batches",
            "bronze.river_observations_raw", "bronze.rainfall_raw",
            "bronze.flood_reports_raw", "bronze.station_snapshots_raw",
            "silver.stations", "silver.threshold_history",
            "silver.river_observations", "silver.rainfall_observations",
            "silver.flood_reports",
            "gold.station_daily_summary", "gold.document_chunks",
            "gold.prediction_runs", "gold.predictions",
            "gold.rag_evaluation_runs", "gold.rag_evaluation_results",
        ):
            self.assertIn(f"create table if not exists {obj}", self.sql_lower, obj)
        for view in ("gold.station_latest_observation",
                     "gold.feature_ready_station_observations"):
            self.assertIn(f"create or replace view {view}", self.sql_lower, view)

    def test_bronze_raw_payload_timestamps_and_mode(self) -> None:
        for token in ("raw_payload", "jsonb", "payload_hash", "source_observed_at",
                      "source_published_at", "ingested_at", "ingestion_mode",
                      "'synthetic_test'", "'historical_replay'", "quarantine_reason",
                      "kafka_offset"):
            self.assertIn(token, self.sql_lower)

    def test_silver_constraints(self) -> None:
        for token in (
            "latitude >= -90", "longitude <= 180",          # valid coords if present
            "(latitude is null) = (longitude is null)",     # coordinate pair
            "coordinate_evidence",                          # provenanced coords
            "accumulation_mm >= 0", "rate_mm_per_hr >= 0",  # non-negative rainfall
            "period_end > period_start",                    # timestamp check
            "available_at >= period_end",                   # latency check
            "'maod', 'station_datum', 'unknown'",           # datum domain
            "threshold_type in ('bankfull', 'qmed', 'q05')",  # threshold history
            "threshold_flow_m3s > 0",
            "is_label_grade", "effective_from",
            "above_bankfull", "above_qmed",                 # exceedance flags
            "is_tidal", "in_prediction_scope",              # tidal scope
            "water_day",                                    # source day label
            "missing_at_source",                            # missing stays missing
            "timezone_confirmed", "observed_at_original",   # timezone honesty
            "matching_method",                              # rainfall match method
            "relevance_evidence",                           # derived Severn relevance
            "severn_relevance",
        ):
            self.assertIn(token, self.sql_lower, token)

    def test_unique_source_record_and_event(self) -> None:
        self.assertIn("uq_silver_river_source_record", self.sql_lower)
        self.assertIn("uq_silver_river_event", self.sql_lower)
        self.assertIn("uq_silver_rainfall_source_record", self.sql_lower)
        self.assertIn("uq_silver_reports_external", self.sql_lower)
        self.assertIn("nulls not distinct", self.sql_lower)

    def test_gold_chunks_predictions_rag(self) -> None:
        for token in ("vector(384)", "embedding_model", "citation_source_org",
                      "citation_url", "feature_cutoff_at <= issue_at",
                      "target_water_day = issue_water_day + 1",
                      "next_water_day_bankfull_exceedance",
                      "next_water_day_qmed_exceedance",
                      "probability_exceedance >= 0",
                      "'vector_rag'", "'hybrid_graph_rag'",
                      "jsonb_array_length(citations) > 0"):
            self.assertIn(token, self.sql_lower, token)
        # Random row splitting is prohibited: it must not be an allowed value.
        self.assertNotIn("'random'", self.sql_lower)

    def test_spatial_and_vector_indexes(self) -> None:
        self.assertIn("using gist (geom)", self.sql_lower)
        self.assertIn("using gist (grid_geom)", self.sql_lower)
        self.assertIn("using hnsw (embedding vector_cosine_ops)", self.sql_lower)

    def test_leakage_and_synthetic_guards_in_gold(self) -> None:
        gold = self.migrations["004_gold.sql"].lower()
        self.assertIn("available_at <= o.observed_at", gold)
        self.assertIn("f.water_day = o.water_day + 1", gold)
        self.assertIn("label_next_water_day_bankfull_exceeded", gold)
        self.assertIn("label_next_water_day_qmed_exceeded", gold)
        self.assertIn("ingestion_mode <> 'synthetic_test'", gold)

    def test_no_seed_data_or_invented_facts(self) -> None:
        # No INSERT anywhere in migrations: no seeded stations/coords/history.
        self.assertNotRegex(self.sql_lower, r"\binsert\s+into\b")
        # No audited station name or threshold value baked in as seed
        # data: thresholds enter dated, with provenance, at ingest.
        for seed in ("341.471", "bankfull 420", "460"):
            self.assertNotIn(seed, self.sql)
        # No endpoint URL baked into migrations.
        self.assertNotRegex(self.sql_lower, r"https?://")


class DbtStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.project = (WAREHOUSE / "dbt_project.yml").read_text(encoding="utf-8")
        cls.profiles = (WAREHOUSE / "profiles.yml.example").read_text(encoding="utf-8")
        cls.models = {}
        for layer in ("bronze", "silver", "gold"):
            for name, text in read_tree("models", layer, suffix=".sql").items():
                cls.models[f"{layer}/{name}"] = text
        cls.schema_yml = "\n".join(
            text for layer in ("bronze", "silver", "gold")
            for text in read_tree("models", layer, suffix=".yml").values())
        cls.sources_yml = (WAREHOUSE / "models/bronze/_sources.yml").read_text(
            encoding="utf-8")
        cls.singular = read_tree("tests", suffix=".sql")

    def test_project_and_profiles(self) -> None:
        self.assertIn("name: stream_flood_rag_kg_warehouse", self.project)
        self.assertIn("embedding_dimension: 384", self.project)
        self.assertIn("env_var('WAREHOUSE_PGPASSWORD')", self.profiles)
        # No literal credential in the example profile.
        self.assertRegex(
            self.profiles,
            r'password:\s*"\{\{\s*env_var\(\'WAREHOUSE_PGPASSWORD\'\)\s*\}\}"')

    def test_bronze_models_reference_sources(self) -> None:
        for name in ("river_observations_raw", "rainfall_raw",
                     "flood_reports_raw", "station_snapshots_raw"):
            self.assertIn(f"name: {name}", self.sources_yml)
        for key, text in self.models.items():
            if "/stg_" in key:
                self.assertIn("source('bronze',", text, key)

    def test_silver_and_gold_models_reference_upstream(self) -> None:
        for key, text in self.models.items():
            if key.startswith(("silver/", "gold/")):
                self.assertIn("ref('", text, key)

    def test_schema_tests_present(self) -> None:
        for token in ("unique", "not_null", "relationships", "accepted_values",
                      "non_negative", "within_range"):
            self.assertIn(token, self.schema_yml + self.sources_yml, token)
        macros = (WAREHOUSE / "macros/test_non_negative.sql").read_text(
            encoding="utf-8")
        self.assertIn("{% test non_negative", macros)
        self.assertIn("{% test within_range", macros)

    def test_singular_tests_cover_required_checks(self) -> None:
        expected = {
            "assert_no_duplicate_river_events.sql",
            "assert_no_duplicate_source_records.sql",
            "assert_station_coordinates_valid_and_provenanced.sql",
            "assert_rainfall_non_negative_and_period_valid.sql",
            "assert_observation_timestamps_sane.sql",
            "assert_referential_integrity.sql",
            "assert_no_synthetic_rows_in_gold.sql",
            "assert_label_grade_thresholds_are_dated.sql",
            "assert_tidal_stations_out_of_prediction_scope.sql",
            "assert_relevant_reports_have_evidence.sql",
        }
        self.assertTrue(expected.issubset(self.singular.keys()))
        joined = "\n".join(self.singular.values()).lower()
        for token in ("having count(*) > 1", "latitude", "accumulation_mm < 0",
                      "ingested_at < observed_at", "left join",
                      "synthetic_test"):
            self.assertIn(token, joined, token)

    def test_threshold_history_model_expands_threshold_types(self) -> None:
        model = self.models["silver/threshold_history.sql"]
        for token in ("'bankfull'", "'qmed'", "'q05'", "threshold_flow_m3s",
                      "false as is_label_grade"):
            self.assertIn(token, model, token)

    def test_no_guessed_endpoint_in_dbt_artifacts(self) -> None:
        everything = "\n".join([*self.models.values(), self.schema_yml,
                                self.sources_yml, self.project])
        self.assertNotRegex(everything.lower(), r"https?://")


class ValidationHelperTests(unittest.TestCase):
    """Synthetic unit-test fixtures only -- no real station/history values."""

    def test_missing_markers_become_none_never_zero(self) -> None:
        for raw in (None, "", "-", "  -  ", "null"):
            self.assertIsNone(validation.parse_optional_level(raw))
        self.assertEqual(1.5, validation.parse_optional_level("1.5"))

    def test_coordinates_require_pair_range_and_evidence(self) -> None:
        validation.validate_coordinates(None, None, None)
        with self.assertRaises(ValueError):
            validation.validate_coordinates(0.0, None, "synthetic evidence")
        with self.assertRaises(ValueError):
            validation.validate_coordinates(91.0, 0.0, "synthetic evidence")
        with self.assertRaises(ValueError):
            validation.validate_coordinates(0.0, 0.0, None)  # unprovenanced

    def test_rainfall_rules(self) -> None:
        validation.validate_rainfall(0.0, None)
        with self.assertRaises(ValueError):
            validation.validate_rainfall(-0.1, None)
        with self.assertRaises(ValueError):
            validation.validate_rainfall(None, None)
        self.assertEqual(2.0, validation.half_hourly_accumulation_mm(4.0))

    def test_timestamp_and_datum_rules(self) -> None:
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)  # synthetic fixture
        validation.validate_observation_times(now, now + timedelta(hours=1), "live")
        with self.assertRaises(ValueError):
            validation.validate_observation_times(
                now, now - timedelta(hours=1), "live")
        with self.assertRaises(ValueError):
            validation.validate_observation_times(
                now.replace(tzinfo=None), now, "historical_replay")
        self.assertIsNone(validation.above_threshold(None, 100.0))
        self.assertIsNone(validation.above_threshold(100.0, None))
        self.assertTrue(validation.above_threshold(100.0, 100.0))
        self.assertFalse(validation.above_threshold(99.0, 100.0))
        self.assertEqual(-10.0, validation.margin_to_threshold_m3s(110.0, 100.0))
        validation.validate_threshold("bankfull", 100.0)
        with self.assertRaises(ValueError):
            validation.validate_threshold("bankfull", 0)
        with self.assertRaises(ValueError):
            validation.validate_threshold("unknown_type", 100.0)
        # Tidal or unclassified stations are out of prediction scope.
        self.assertTrue(validation.in_prediction_scope(False))
        self.assertFalse(validation.in_prediction_scope(True))
        self.assertFalse(validation.in_prediction_scope(None))


if __name__ == "__main__":
    unittest.main()
