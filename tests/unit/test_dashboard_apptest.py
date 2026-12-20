"""Streamlit AppTest smoke tests for the dashboard.

Skipped (not failed) when Streamlit is not installed, so the pure
unit suite still runs in a bare environment. When Streamlit *is*
installed these render the real app headlessly: the default honest
empty state, the station-table branch from the committed EA sample
snapshot (replayed, never live), and the rainfall/prediction/graph/
RAG branches against clearly labelled synthetic records.

This verifies dashboard rendering only. Kafka/PostgreSQL/Neo4j/Docker
integration is unverified here; see docs/DOCKER_INTEGRATION_RUNBOOK.md.
The same checks are runnable standalone via scripts/smoke_dashboard.py.
"""

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

try:
    import streamlit  # noqa: F401
    from streamlit.testing.v1 import AppTest
except ImportError:  # pragma: no cover - bare environment
    AppTest = None


def _load_smoke_module():
    spec = importlib.util.spec_from_file_location(
        "smoke_dashboard", ROOT / "scripts" / "smoke_dashboard.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(AppTest is not None, "Streamlit not installed")
class DashboardAppTestSmoke(unittest.TestCase):
    def setUp(self):
        self.smoke = _load_smoke_module()
        self.smoke.FAILURES.clear()

    def tearDown(self):
        self.assertEqual(self.smoke.FAILURES, [])

    def test_default_app_renders_honest_empty_state(self):
        self.smoke.smoke_default_app(AppTest)

    def test_derived_sample_snapshot_renders_as_replay(self):
        self.smoke.smoke_derived_sample(AppTest)

    def test_synthetic_branches_render(self):
        self.smoke.smoke_synthetic_branches(AppTest)


if __name__ == "__main__":
    unittest.main()
