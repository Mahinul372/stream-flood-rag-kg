#!/usr/bin/env python3
"""Validate River Severn audit artifacts without external services.

The checks verify documentation integrity and claim discipline against
the audited facts in DATA_AUDIT.md. They do not claim that any live
service works beyond the recorded sandbox evidence: exact Docker
verification remains incomplete, and prediction/RAG metrics are the
committed offline results with their caveats.
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TITLE = (
    "An End-to-End Streaming Data Engineering and Hybrid Graph-RAG "
    "Framework for Evidence-Grounded River Flood Intelligence"
)
REQUIRED_FILES = [
    "README.md",
    "DATA_AUDIT.md",
    "PROGRESS.md",
    "REPORT.md",
    "data_source_inventory.csv",
    "docs/ARCHITECTURE.md",
    "docs/DATA_ACCESS_AND_LICENCES.md",
]
REQUIRED_INVENTORY_COLUMNS = {
    "source_id",
    "source_name",
    "category",
    "official_url",
    "access_status",
    "auth_required",
    "verified_fields",
    "temporal_coverage",
    "spatial_coverage",
    "sample_status",
    "licence_attribution",
    "project_use",
    "blocker",
    "next_action",
    "checked_date",
}
REQUIRED_SOURCE_IDS = {
    "ea_realtime_flood_monitoring",
    "ea_hydrology_archive",
    "ea_rainfall_gauges",
    "nrfa_thresholds",
    "nrfa_catchment_rainfall",
    "ea_historic_flood_warnings",
    "severn_flood_reports",
    "nasa_imerg_optional",
}
# Audited facts that must be stated consistently across the docs.
REQUIRED_FACTS = [
    "River Severn",
    "Montford",
    "Haw Bridge",
    "Gloucester-Sharpness",
    "Bewdley",
    "22",
    "20 active",
    "64 flood areas (exact riverOrSea=River Severn; 85 names contain Severn including tidal estuary)",
    "1921",
    "1970",
    "420",
    "341.471",
    "207",
    "460",
    "2006",
    "Open Government Licence",
    "next-water-day",
    "bankfull",
    "QMED",
]
FORBIDDEN_CLAIMS = [
    "live dashboard is available",
    "prediction model achieves",
    "hybrid graph-rag outperforms",
    "real-time data is flowing",
]


def read_text(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def validate() -> list[str]:
    errors: list[str] = []

    for relative_path in REQUIRED_FILES:
        if not (ROOT / relative_path).is_file():
            errors.append(f"Missing required file: {relative_path}")

    if errors:
        return errors

    readme = read_text("README.md")
    audit = read_text("DATA_AUDIT.md")
    progress = read_text("PROGRESS.md")
    report = read_text("REPORT.md")
    licences = read_text("docs/DATA_ACCESS_AND_LICENCES.md")

    if not readme.startswith(f"# {TITLE}\n"):
        errors.append("README title is not the exact required project title")

    for name, text in (("README.md", readme), ("DATA_AUDIT.md", audit),
                       ("REPORT.md", report)):
        for fact in REQUIRED_FACTS:
            if fact not in text:
                errors.append(f"{name} is missing audited fact: {fact!r}")

    for phrase in [
        "labelled as replay and never as live",
        "Prediction results (real data",
        "RAG results (2026-12-20)",
        "End-to-end stack ran together",
    ]:
        if phrase not in readme:
            errors.append(f"README is missing required status phrase: {phrase!r}")

    for phrase in [
        "redistribution is restricted",
        "not yet validated",
        "Prediction results (real data",
        "RAG results (2026-12-20)",
    ]:
        if phrase not in audit:
            errors.append(f"DATA_AUDIT.md is missing evidence phrase: {phrase!r}")

    if "Prediction results (real data" not in report:
        errors.append("REPORT.md prediction placeholder is missing")
    if "RAG results (2026-12-20)" not in report:
        errors.append("REPORT.md RAG placeholder is missing")
    if "go" not in progress.lower():
        errors.append("PROGRESS.md does not record the audit decision")
    for phrase in ["Open Government Licence", "NRFA", "IMERG"]:
        if phrase not in licences:
            errors.append(f"DATA_ACCESS_AND_LICENCES.md is missing: {phrase!r}")

    inventory_path = ROOT / "data_source_inventory.csv"
    with inventory_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        columns = set(reader.fieldnames or [])
        rows = list(reader)

    missing_columns = REQUIRED_INVENTORY_COLUMNS - columns
    if missing_columns:
        errors.append(
            "Inventory is missing columns: " + ", ".join(sorted(missing_columns))
        )

    source_ids = [row.get("source_id", "") for row in rows]
    if len(source_ids) != len(set(source_ids)):
        errors.append("Inventory source_id values are not unique")
    missing_sources = REQUIRED_SOURCE_IDS - set(source_ids)
    if missing_sources:
        errors.append(
            "Inventory is missing sources: " + ", ".join(sorted(missing_sources))
        )

    for row in rows:
        source_id = row.get("source_id", "<unknown>")
        for column in REQUIRED_INVENTORY_COLUMNS:
            if not (row.get(column) or "").strip():
                errors.append(f"Inventory row {source_id} has empty {column}")
        if not re.match(r"https?://", row.get("official_url", "")):
            errors.append(f"Inventory row {source_id} has a non-HTTP official_url")
        if row.get("checked_date") != "2026-12-20":
            errors.append(f"Inventory row {source_id} has an unexpected checked_date")

    combined = "\n".join([readme, audit, progress, report, licences]).lower()
    for claim in FORBIDDEN_CLAIMS:
        if claim in combined:
            errors.append(f"Unsupported claim found: {claim!r}")

    secret_patterns = [
        r"AKIA[0-9A-Z]{16}",
        r"ghp_[A-Za-z0-9]{20,}",
        r"sk-[A-Za-z0-9]{20,}",
        r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
    ]
    for pattern in secret_patterns:
        if re.search(pattern, combined):
            errors.append(f"Possible secret pattern found: {pattern}")

    return errors


def main() -> int:
    errors = validate()
    if errors:
        print("Phase 1 validation FAILED")
        for error in errors:
            print(f"- {error}")
        return 1

    print("Phase 1 validation PASSED")
    print(f"- Required files: {len(REQUIRED_FILES)}")
    print(f"- Inventory sources: {len(REQUIRED_SOURCE_IDS)}")
    print(f"- Audited Severn facts checked: {len(REQUIRED_FACTS)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
