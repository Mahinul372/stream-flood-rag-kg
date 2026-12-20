"""Static deployment tests (exact Docker run not claimed).

The temporary tree built in ``ValidatorTests`` is a SYNTHETIC UNIT-TEST
FIXTURE ONLY, assembled from this slice's real deployment files plus
minimal placeholder SQL/Cypher so the validator can be exercised
deterministically regardless of other slices' progress.
"""

import importlib.util
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


def load_validator():
    spec = importlib.util.spec_from_file_location(
        "validate_static", ROOT / "scripts" / "validate_static.py",
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve via sys.modules
    spec.loader.exec_module(module)
    return module


@unittest.skipIf(yaml is None, "PyYAML unavailable")
class ComposeStructureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
        cls.services = cls.compose["services"]

    def test_expected_services_present(self):
        for name in ("kafka", "postgres", "neo4j", "dashboard", "ingestion", "consumer"):
            self.assertIn(name, self.services)

    def test_kafka_is_kraft_single_node(self):
        env = self.services["kafka"]["environment"]
        self.assertEqual(env["KAFKA_PROCESS_ROLES"], "broker,controller")
        self.assertIn("KAFKA_CONTROLLER_QUORUM_VOTERS", env)
        self.assertNotIn("KAFKA_ZOOKEEPER_CONNECT", env)
        # Without KAFKA_LOG_DIRS the image defaults log.dirs to
        # /tmp/kafka-logs and the kafka_data volume stays empty.
        self.assertEqual(env["KAFKA_LOG_DIRS"], "/var/lib/kafka/data")
        self.assertIn(
            "kafka_data:/var/lib/kafka/data",
            self.services["kafka"]["volumes"],
        )

    def test_apache_kafka_sandbox_override_forces_ipv4(self):
        # Sandbox intercepts IPv6/v4-mapped TCP with a banner whose
        # first 4 bytes Kafka reads as a 1.8 GB response length.
        override = yaml.safe_load(
            (ROOT / "docker-compose.apache-kafka.yml").read_text()
        )
        env = override["services"]["kafka"]["environment"]
        self.assertIn("preferIPv4Stack=true", env["KAFKA_OPTS"])
        self.assertEqual(env["KAFKA_LOG_DIRS"], "/var/lib/kafka/data")

    def test_healthchecks_on_long_running_services(self):
        for name in ("kafka", "postgres", "neo4j", "dashboard"):
            self.assertIn("healthcheck", self.services[name], name)
            self.assertIn("test", self.services[name]["healthcheck"], name)

    def test_persistent_volumes_declared_and_used(self):
        declared = set(self.compose["volumes"])
        for volume in ("kafka_data", "postgres_data", "neo4j_data", "neo4j_logs"):
            self.assertIn(volume, declared)
        used = " ".join(
            str(v)
            for service in self.services.values()
            for v in service.get("volumes", [])
        )
        for volume in ("kafka_data", "postgres_data", "neo4j_data"):
            self.assertIn(volume, used)

    def test_workers_are_profile_gated_and_real(self):
        for name, module in (("ingestion", "workers.ingestion"),
                             ("consumer", "workers.consumer")):
            service = self.services[name]
            self.assertEqual(service["profiles"], ["workers"])
            command = " ".join(service["command"])
            self.assertIn(module, command)

    def test_no_hardcoded_secrets_in_compose(self):
        text = (ROOT / "docker-compose.yml").read_text()
        for line in text.splitlines():
            upper = line.upper()
            if "PASSWORD" in upper and ":" in line and "?" not in line:
                # Every password assignment must reference the environment.
                self.assertIn("${", line, line)

    def test_ports_bind_localhost_only(self):
        for name, service in self.services.items():
            for port in service.get("ports", []):
                self.assertTrue(str(port).startswith("127.0.0.1:"), f"{name}: {port}")


class DeploymentFileTests(unittest.TestCase):
    def test_dockerfile_non_root_and_honest_default(self):
        text = (ROOT / "Dockerfile").read_text()
        users = [line.split()[1] for line in text.splitlines() if line.startswith("USER ")]
        self.assertTrue(users)
        self.assertNotIn(users[-1], ("root", "0"))
        self.assertIn("streamlit", text)
        self.assertIn("Podman sandbox", text)  # honest verification scope

    def test_postgres_image_has_postgis_and_pgvector(self):
        text = (ROOT / "docker" / "postgres" / "Dockerfile").read_text().lower()
        self.assertIn("postgis", text)
        self.assertIn("pgvector", text)
        # 16-3.4 is bullseye-based and PGDG removed bullseye-pgdg,
        # so its apt-get update now 404s on any machine.
        self.assertIn("from postgis/postgis:16-3.7", text)
        self.assertNotIn("from postgis/postgis:16-3.4", text)
        init = (ROOT / "docker" / "postgres" / "init" / "01_extensions.sql").read_text()
        self.assertIn("CREATE EXTENSION IF NOT EXISTS postgis", init)
        self.assertIn("CREATE EXTENSION IF NOT EXISTS vector", init)

    def test_env_example_placeholders_and_coverage(self):
        values = {}
        for line in (ROOT / ".env.example").read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                values[key] = value
        for var in (
            "EA_FLOOD_MONITORING_BASE_URL", "EA_HYDROLOGY_BASE_URL",
            "SEVERN_DEFAULT_STATION_NAME", "NRFA_CACHE_DIR",
            "NASA_EARTHDATA_USERNAME", "NASA_EARTHDATA_PASSWORD",
            "POSTGRES_PASSWORD", "NEO4J_PASSWORD", "KAFKA_BOOTSTRAP_SERVERS",
        ):
            self.assertIn(var, values)
        # EA data is OGL (no key); default station is Bewdley; raw NRFA
        # cache is the gitignored local cache path.
        self.assertEqual(values["SEVERN_DEFAULT_STATION_NAME"], "Bewdley")
        self.assertEqual(values["NRFA_CACHE_DIR"], "data/cache/nrfa")
        self.assertIn("environment.data.gov.uk",
                      values["EA_FLOOD_MONITORING_BASE_URL"])
        self.assertIn("change-me", values["POSTGRES_PASSWORD"])
        self.assertIn("change-me", values["NEO4J_PASSWORD"])

    def test_gitignore_covers_cache_raw_nrfa_and_secrets(self):
        lines = {
            line.strip()
            for line in (ROOT / ".gitignore").read_text().splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        for pattern in ("data/cache/", "data/raw/", "nrfa_raw/", "raw_nrfa/",
                        ".venv/", "__pycache__/", ".env"):
            self.assertIn(pattern, lines)
        self.assertIn("!.env.example", lines)

    def test_requirements_cover_stack_with_bounds(self):
        text = (ROOT / "requirements.txt").read_text().lower()
        for package in (
            "confluent-kafka", "psycopg", "dbt-core", "dbt-postgres",
            "neo4j", "streamlit", "scikit-learn", "pyyaml",
        ):
            self.assertIn(package, text)
        for line in text.splitlines():
            line = line.split("#", 1)[0].strip()
            if line and not line.startswith("-"):
                self.assertRegex(line, r"[<>=~!]", line)
        self.assertTrue((ROOT / "requirements-dev.txt").exists())


class ValidatorTests(unittest.TestCase):
    def test_validator_passes_on_synthetic_fixture_tree(self):
        validator = load_validator()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for relative in (
                "docker-compose.yml", ".env.example", "Dockerfile",
                "requirements.txt", "requirements-dev.txt",
            ):
                shutil.copy(ROOT / relative, root / relative)
            (root / "docker" / "postgres").mkdir(parents=True)
            shutil.copy(
                ROOT / "docker" / "postgres" / "Dockerfile",
                root / "docker" / "postgres" / "Dockerfile",
            )
            # Synthetic unit-test fixtures only, to satisfy presence checks.
            (root / "warehouse").mkdir()
            (root / "warehouse" / "synthetic_unit_test.sql").write_text(
                "-- synthetic unit-test fixture only\nSELECT 1;\n"
            )
            (root / "knowledge_graph").mkdir()
            (root / "knowledge_graph" / "synthetic_unit_test.cypher").write_text(
                "// synthetic unit-test fixture only\nRETURN 1;\n"
            )
            (root / "module.py").write_text("# synthetic unit-test fixture\nVALUE = 1\n")
            report = validator.run_checks(root)
            self.assertEqual(report.failures, [], report.failures)
            self.assertTrue(report.ok)

    def test_validator_catches_fabricated_claim_and_secret(self):
        validator = load_validator()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for relative in (
                "docker-compose.yml", ".env.example", "Dockerfile",
                "requirements.txt", "requirements-dev.txt",
            ):
                shutil.copy(ROOT / relative, root / relative)
            # Built by concatenation so this test file itself does not
            # contain the forbidden literal patterns.
            (root / "bad.md").write_text(
                "The model " + "achieves great results.\n"
                + "pass" + "word = 'a-very-long-real-looking-value'\n"
            )
            report = validator.run_checks(root)
            joined = "\n".join(report.failures)
            self.assertIn("fabricated", joined)
            self.assertIn("secret", joined)

    def test_owned_slice_has_no_validator_failures_in_real_tree(self):
        """Other slices may still be landing; owned areas must be clean."""
        validator = load_validator()
        report = validator.run_checks(ROOT)
        owned_markers = (
            "docker-compose", "Dockerfile", ".env.example", "requirements",
            "dashboard/", "monitoring/", "compose", "postgres image",
        )
        owned_failures = [
            f for f in report.failures
            if any(marker in f for marker in owned_markers)
        ]
        self.assertEqual(owned_failures, [], owned_failures)


if __name__ == "__main__":
    unittest.main()
