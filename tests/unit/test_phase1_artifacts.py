"""Unit tests for the River Severn Phase 1 audit artifacts."""

from __future__ import annotations

import csv
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VALIDATOR_PATH = ROOT / "scripts" / "validate_phase1.py"
SPEC = importlib.util.spec_from_file_location("validate_phase1", VALIDATOR_PATH)
assert SPEC is not None and SPEC.loader is not None
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)


class Phase1ArtifactTests(unittest.TestCase):
    def test_validator_passes(self) -> None:
        self.assertEqual([], VALIDATOR.validate())

    def test_readme_title_is_exact(self) -> None:
        first_line = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(f"# {VALIDATOR.TITLE}", first_line)

    def test_inventory_has_unique_required_sources(self) -> None:
        with (ROOT / "data_source_inventory.csv").open(
            newline="", encoding="utf-8"
        ) as handle:
            rows = list(csv.DictReader(handle))
        source_ids = [row["source_id"] for row in rows]
        self.assertEqual(len(source_ids), len(set(source_ids)))
        self.assertTrue(VALIDATOR.REQUIRED_SOURCE_IDS.issubset(source_ids))

    def test_audit_states_all_audited_severn_facts(self) -> None:
        audit = (ROOT / "DATA_AUDIT.md").read_text(encoding="utf-8")
        for fact in VALIDATOR.REQUIRED_FACTS:
            with self.subTest(fact=fact):
                self.assertIn(fact, audit)

    def test_result_placeholders_are_clearly_marked(self) -> None:
        for name in ("README.md", "DATA_AUDIT.md", "REPORT.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            with self.subTest(file=name):
                self.assertIn("Prediction results (real data", text)
                self.assertIn("RAG results (2026-12-20)", text)

    def test_no_unsupported_performance_claims(self) -> None:
        combined = "\n".join(
            (ROOT / path).read_text(encoding="utf-8").lower()
            for path in VALIDATOR.REQUIRED_FILES
            if path.endswith(".md")
        )
        for claim in VALIDATOR.FORBIDDEN_CLAIMS:
            with self.subTest(claim=claim):
                self.assertNotIn(claim, combined)


if __name__ == "__main__":
    unittest.main()
