#!/usr/bin/env python3
"""Static validation for the whole repository tree. No Docker required.

Checks (failures exit non-zero; warnings do not):

* every Python file compiles;
* YAML files parse (when PyYAML is available; otherwise a warning);
* ``docker-compose.yml`` declares the expected services, healthchecks
  on long-running services, persistent volumes, and no hard-coded
  secrets (only ``${VAR}`` references / obvious placeholders);
* ``Dockerfile`` runs as a non-root user;
* ``.env.example`` lists the required variables with placeholder values
  only;
* ``requirements.txt`` covers the planned stack;
* SQL / Cypher artifacts exist for warehouse / knowledge-graph slices
  *when those directories exist* (other slices may still be landing,
  so a missing directory is a warning, an empty one is a failure);
* no fabricated-claim phrasing (invented metrics, "live data flowing",
  ingested-count claims) in code/docs. Patterns are deliberately narrow
  and negation-aware so honest audit text does not false-positive;
* no committed credential-shaped values outside obvious placeholders.

Usage: ``python3 scripts/validate_static.py [repo_root]``
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Sequence

EXPECTED_SERVICES = ("kafka", "postgres", "neo4j", "dashboard", "ingestion", "consumer")
HEALTHCHECK_SERVICES = ("kafka", "postgres", "neo4j", "dashboard")
EXPECTED_VOLUMES = ("kafka_data", "postgres_data", "neo4j_data")
REQUIRED_ENV_VARS = (
    "EA_FLOOD_MONITORING_BASE_URL", "EA_HYDROLOGY_BASE_URL",
    "SEVERN_DEFAULT_STATION_NAME", "NRFA_CACHE_DIR",
    "NASA_EARTHDATA_USERNAME", "NASA_EARTHDATA_PASSWORD",
    "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD",
    "NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD",
    "KAFKA_BOOTSTRAP_SERVERS",
)
REQUIRED_PACKAGES = (
    "confluent-kafka", "psycopg", "dbt-core", "dbt-postgres",
    "neo4j", "streamlit", "scikit-learn", "pyyaml",
)
PLACEHOLDER_MARKERS = (
    "change-me", "placeholder", "example", "synthetic", "unit-test",
    "unit_test", "dummy", "your-", "your_", "<", "${", "not-a-real",
    "redacted", "test", "fake", "mock",
)
SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", "node_modules"}

# Narrow fabricated-claim patterns. Each requires an affirmative claim
# shape (a number or an availability assertion), so sentences like
# "no live data" or "prediction is gated" do not match.
FABRICATED_PATTERNS = (
    (re.compile(r"\baccuracy\s+(of|is|:|=)\s*0?\.\d", re.I), "invented accuracy figure"),
    (re.compile(r"\b(F1|PR-AUC|ROC-AUC|RMSE|MAE)\s*(score\s*)?(of|is|:|=)\s*\d", re.I),
     "invented model metric"),
    (re.compile(r"\blive\s+(severn|ea|river|flood|station)\s+data\s+(is|are)\s+(now\s+)?"
                r"(available|flowing|streaming|being\s+ingested)", re.I),
     "claims live source data is flowing"),
    (re.compile(r"\b(successfully\s+)?ingested\s+\d[\d,]*\s+(reports|stations|observations|records)\b", re.I),
     "claims a specific ingested count"),
    (re.compile(r"\bmodel\s+(achieves|achieved|outperforms|outperformed)\b", re.I),
     "claims model performance"),
    (re.compile(r"\bdashboard\s+(shows|displays)\s+live\b", re.I),
     "claims dashboard shows live data"),
)
NEGATION = re.compile(r"\b(no|not|never|without|gated|unavailable|blocked)\b", re.I)

SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(password|passwd|api[_-]?key|secret|token)\b\s*[:=]\s*"
    r"['\"]?([^\s'\"#]+)"
)
PRIVATE_KEY = re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----")


@dataclass
class CheckReport:
    failures: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    passes: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failures


def _iter_files(root: Path, suffixes: Sequence[str]) -> List[Path]:
    found = []
    for path in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.is_file() and path.suffix.lower() in suffixes:
            found.append(path)
    return found


def _is_placeholder(value: str) -> bool:
    lowered = value.strip().strip("'\"").lower()
    if lowered in ("", "none", "null", "~"):
        return True
    return any(marker in lowered for marker in PLACEHOLDER_MARKERS)


def check_python_compiles(root: Path, report: CheckReport) -> None:
    files = _iter_files(root, (".py",))
    bad = []
    for path in files:
        try:
            compile(path.read_text(encoding="utf-8"), str(path), "exec")
        except (SyntaxError, UnicodeDecodeError) as exc:
            bad.append(f"{path.relative_to(root)}: {exc}")
    if bad:
        report.failures.append("Python compile failures: " + "; ".join(bad))
    else:
        report.passes.append(f"Python compiles ({len(files)} files)")


def _load_yaml(path: Path):
    import yaml  # local import: validator must work without PyYAML

    return yaml.safe_load(path.read_text(encoding="utf-8"))


def check_yaml(root: Path, report: CheckReport):
    """Parse YAML; return parsed compose mapping or None."""
    try:
        import yaml  # noqa: F401
    except ImportError:
        report.warnings.append("PyYAML unavailable; YAML parse checks skipped")
        return None
    compose = None
    for path in _iter_files(root, (".yml", ".yaml")):
        try:
            parsed = _load_yaml(path)
        except Exception as exc:  # yaml.YAMLError and friends
            report.failures.append(f"YAML parse failed for {path.relative_to(root)}: {exc}")
            continue
        if path.name in ("docker-compose.yml", "docker-compose.yaml") and path.parent == root:
            compose = parsed
    if compose is not None:
        report.passes.append("YAML files parse (including docker-compose.yml)")
    return compose


def check_compose(root: Path, compose, report: CheckReport) -> None:
    path = root / "docker-compose.yml"
    if not path.exists():
        report.failures.append("docker-compose.yml is missing")
        return
    text = path.read_text(encoding="utf-8")
    if compose is None:
        # Text-level fallback when PyYAML is unavailable.
        for service in EXPECTED_SERVICES:
            if not re.search(rf"(?m)^  {service}:", text):
                report.failures.append(f"compose service missing (text check): {service}")
        if text.count("healthcheck:") < len(HEALTHCHECK_SERVICES):
            report.failures.append("compose healthchecks missing (text check)")
        report.warnings.append("compose structure checked by text only (no PyYAML)")
    else:
        services = (compose or {}).get("services") or {}
        for service in EXPECTED_SERVICES:
            if service not in services:
                report.failures.append(f"compose service missing: {service}")
        for service in HEALTHCHECK_SERVICES:
            if service in services and "healthcheck" not in (services[service] or {}):
                report.failures.append(f"compose service lacks healthcheck: {service}")
        volumes = (compose or {}).get("volumes") or {}
        for volume in EXPECTED_VOLUMES:
            if volume not in volumes:
                report.failures.append(f"compose volume missing: {volume}")
        kafka_env = ((services.get("kafka") or {}).get("environment") or {})
        if "KAFKA_PROCESS_ROLES" not in kafka_env:
            report.failures.append("kafka service is not configured for KRaft")
        report.passes.append("compose services/healthchecks/volumes/KRaft present")
    # No hard-coded secrets in compose: secret-looking assignments must
    # be ${VAR} references or obvious placeholders.
    for match in SECRET_ASSIGNMENT.finditer(text):
        value = match.group(2)
        if not _is_placeholder(value):
            report.failures.append(
                f"possible hard-coded secret in docker-compose.yml: {match.group(0)[:60]}"
            )


def check_dockerfile(root: Path, report: CheckReport) -> None:
    path = root / "Dockerfile"
    if not path.exists():
        report.failures.append("Dockerfile is missing")
        return
    text = path.read_text(encoding="utf-8")
    users = re.findall(r"(?mi)^USER\s+(\S+)", text)
    if not users:
        report.failures.append("Dockerfile has no USER directive (would run as root)")
    elif users[-1] in ("root", "0"):
        report.failures.append("Dockerfile final USER is root")
    else:
        report.passes.append(f"Dockerfile runs as non-root USER {users[-1]}")
    postgres_dockerfile = root / "docker" / "postgres" / "Dockerfile"
    if postgres_dockerfile.exists():
        pg_text = postgres_dockerfile.read_text(encoding="utf-8")
        if "postgis" not in pg_text.lower() or "pgvector" not in pg_text.lower():
            report.failures.append(
                "docker/postgres/Dockerfile must provide PostGIS and pgvector"
            )
        else:
            report.passes.append("postgres image provides PostGIS + pgvector")


def check_env_example(root: Path, report: CheckReport) -> None:
    path = root / ".env.example"
    if not path.exists():
        report.failures.append(".env.example is missing")
        return
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    for var in REQUIRED_ENV_VARS:
        if var not in values:
            report.failures.append(f".env.example missing variable: {var}")
    for var, value in values.items():
        if re.search(r"(PASSWORD|API_KEY|TOKEN|SECRET)", var) and not _is_placeholder(value):
            report.failures.append(f".env.example {var} does not look like a placeholder")
    if not any("env.example" in f for f in report.failures):
        report.passes.append(".env.example complete with placeholder secrets only")


def check_requirements(root: Path, report: CheckReport) -> None:
    path = root / "requirements.txt"
    if not path.exists():
        report.failures.append("requirements.txt is missing")
        return
    names = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        name = re.split(r"[\[<>=!~;\s]", line, maxsplit=1)[0].strip().lower()
        names.add(name)
        if not re.search(r"[<>=~!]", line):
            report.warnings.append(f"requirements.txt entry without version bound: {line}")
    for package in REQUIRED_PACKAGES:
        if package not in names:
            report.failures.append(f"requirements.txt missing package: {package}")
    if not (root / "requirements-dev.txt").exists():
        report.failures.append("requirements-dev.txt is missing")
    else:
        report.passes.append("requirements cover Kafka/Postgres/dbt/Neo4j/Streamlit/sklearn/YAML")


def check_sql_cypher(root: Path, report: CheckReport) -> None:
    """SQL/Cypher presence, tolerant of slices still landing."""
    sql_files = _iter_files(root, (".sql",))
    cypher_files = _iter_files(root, (".cypher", ".cql"))
    warehouse = root / "warehouse"
    graph = root / "knowledge_graph"
    if warehouse.is_dir():
        if any(p.is_relative_to(warehouse) for p in sql_files):
            report.passes.append("warehouse SQL present")
        else:
            report.failures.append("warehouse/ exists but contains no .sql files")
    else:
        report.warnings.append("warehouse/ not present yet; SQL presence not checked")
    if graph.is_dir():
        embedded = False
        for path in _iter_files(graph, (".py",)):
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if re.search(r"\b(MERGE|MATCH|CREATE)\s*\(", text):
                embedded = True
                break
        if any(p.is_relative_to(graph) for p in cypher_files) or embedded:
            report.passes.append("knowledge-graph Cypher present")
        else:
            report.failures.append(
                "knowledge_graph/ exists but contains no .cypher files "
                "or embedded Cypher statements"
            )
    else:
        report.warnings.append("knowledge_graph/ not present yet; Cypher presence not checked")
    if sql_files:
        report.passes.append(f"SQL files found ({len(sql_files)})")
    if cypher_files:
        report.passes.append(f"Cypher files found ({len(cypher_files)})")


def check_no_fabricated_claims(root: Path, report: CheckReport) -> None:
    hits = []
    for path in _iter_files(root, (".py", ".md", ".yml", ".yaml", ".txt")):
        if path.name.startswith("validate_") and path.suffix == ".py":
            continue  # validators contain the forbidden patterns themselves
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(lines, start=1):
            for pattern, description in FABRICATED_PATTERNS:
                # Metrics cited to committed result records are evidence,
                # not fabricated claims.
                cited = ("REPORT.md" in line or "results/" in line
                         or "benchmark" in line.lower())
                if pattern.search(line) and not NEGATION.search(line) and not cited:
                    hits.append(
                        f"{path.relative_to(root)}:{number}: {description}: {line.strip()[:100]}"
                    )
    if hits:
        report.failures.append("possible fabricated claims:\n  " + "\n  ".join(hits))
    else:
        report.passes.append("no fabricated-claim phrasing found")


def check_no_committed_secrets(root: Path, report: CheckReport) -> None:
    hits = []
    for path in _iter_files(root, (".py", ".md", ".yml", ".yaml", ".txt", ".sql", ".cypher")):
        if path.name in ("validate_static.py",):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if PRIVATE_KEY.search(text):
            hits.append(f"{path.relative_to(root)}: private key material")
        for number, line in enumerate(text.splitlines(), start=1):
            for match in SECRET_ASSIGNMENT.finditer(line):
                value = match.group(2)
                # Env-var lookups and obvious placeholders are fine;
                # long literal values are not.
                if _is_placeholder(value) or len(value) < 12:
                    continue
                if "environ" in line or "getenv" in line:
                    continue
                if "\\" in value or "Regex" in line or "re.compile" in line:
                    continue  # regex pattern text, not a credential
                hits.append(
                    f"{path.relative_to(root)}:{number}: possible hard-coded "
                    f"{match.group(1)} value"
                )
    if hits:
        report.failures.append("possible committed secrets:\n  " + "\n  ".join(hits))
    else:
        report.passes.append("no committed credential-shaped values found")


def run_checks(root: Path) -> CheckReport:
    root = Path(root).resolve()
    report = CheckReport()
    if not root.is_dir():
        report.failures.append(f"repository root does not exist: {root}")
        return report
    check_python_compiles(root, report)
    compose = check_yaml(root, report)
    check_compose(root, compose, report)
    check_dockerfile(root, report)
    check_env_example(root, report)
    check_requirements(root, report)
    check_sql_cypher(root, report)
    check_no_fabricated_claims(root, report)
    check_no_committed_secrets(root, report)
    return report


def main(argv: Sequence[str] = ()) -> int:
    args = list(argv) or sys.argv[1:]
    root = Path(args[0]) if args else Path(__file__).resolve().parent.parent
    report = run_checks(root)
    for item in report.passes:
        print(f"PASS: {item}")
    for item in report.warnings:
        print(f"WARN: {item}")
    for item in report.failures:
        print(f"FAIL: {item}")
    if report.ok:
        print(f"Static validation PASSED ({len(report.passes)} checks, "
              f"{len(report.warnings)} warnings). "
              "Container execution evidence is in the runbook, not this script.")
        return 0
    print(f"Static validation FAILED ({len(report.failures)} failures).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
