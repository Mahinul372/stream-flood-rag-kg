#!/usr/bin/env python3
"""Validate Phase 1 audit artifacts without external services.

The checks intentionally verify documentation integrity and claim discipline.
They do not claim that credential-gated FFWC, NASA, or ReliefWeb services work.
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
    "data_source_inventory.csv",
    "data/sample/README.md",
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
    "ffwc_api",
    "ffwc_bulletins",
    "ffwc_station_page",
    "nasa_imerg_final",
    "nasa_imerg_late",
    "nasa_imerg_early",
    "reliefweb_reports",
    "hdx_catalogue",
}
JAMUNA_STATION_IDS = [
    "SW46.9R",
    "SW46.9L",
    "SW46.5",
    "SW15J",
    "SW49A",
    "SW48",
    "SW49",
    "SW50",
    "SW50.3",
    "SW50.6",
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
    sample_readme = read_text("data/sample/README.md")

    if not readme.startswith(f"# {TITLE}\n"):
        errors.append("README title is not the exact required project title")

    for phrase in [
        "Jamuna River Basin",
        "Phase 1 data audit complete",
        "conditional go",
        "does **not** yet contain verified FFWC ingestion",
        "Historical replay will always be labelled as replay",
    ]:
        if phrase not in readme:
            errors.append(f"README is missing required status phrase: {phrase!r}")

    for station_id in JAMUNA_STATION_IDS:
        if station_id not in audit:
            errors.append(f"DATA_AUDIT.md is missing Jamuna station ID: {station_id}")

    for phrase in [
        "Developer Documentation: (Link will be provided upon registration)",
        "No numeric IMERG sample was downloaded",
        "pre-approved `appname`",
        "Prediction remains gated",
        "Manufacturing positives",
        "2025-09-30",
        "date.original",
    ]:
        if phrase not in audit:
            errors.append(f"DATA_AUDIT.md is missing evidence phrase: {phrase!r}")

    if "Phase 1 data audit complete" not in progress:
        errors.append("PROGRESS.md does not record Phase 1 completion")
    if "Prediction implementation gated" not in progress:
        errors.append("PROGRESS.md does not record the prediction gate")
    if "No redistributable numeric source sample" not in sample_readme:
        errors.append("Sample README does not explain the absent numeric sample")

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

    combined = "\n".join([readme, audit, progress, sample_readme]).lower()
    for claim in FORBIDDEN_CLAIMS:
        if claim in combined:
            errors.append(f"Unsupported Phase 1 claim found: {claim!r}")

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
    print(f"- Jamuna station IDs checked: {len(JAMUNA_STATION_IDS)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
