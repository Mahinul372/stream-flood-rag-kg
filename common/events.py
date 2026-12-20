"""Canonical event envelope shared by every source.

Source-agnostic and stdlib-only. Three timestamps are kept distinct and
never collapsed: `observed_at` (when the phenomenon was observed / the
report's subject time), `published_at` (when the source published it,
optional), and `ingested_at` (when this system ingested it). Historical
replay is always labelled `historical_replay`, never `live`.

`event_id` is deterministic identity: SHA-256 over
(source, source_record_id, event_type, observed_at-in-UTC). It excludes
payload, provenance, data_mode, and ingested_at, so the same source
record re-delivered, re-ingested, or replayed keeps one identity and
deduplication can recognise it. A corrected payload for the same record
therefore shares the id; correction handling is a downstream versioning
concern, not silently a new event.
"""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Mapping, Protocol, runtime_checkable

from common.validation import (
    ValidationError,
    format_timestamp_utc,
    parse_timestamp,
    require_aware_datetime,
    require_mapping,
    require_nonempty_str,
    require_url,
    validate_payload,
)

SCHEMA_VERSION = "1.0"

# An event claiming to be live but ingested more than this long after
# observation is treated as replay/stale data mislabelled as live.
# This is a labelling guard, not a claim about any source's cadence
# (a labelling guard only; it asserts nothing about source cadence).
LIVE_MAX_INGESTION_LAG = timedelta(hours=24)


class DataMode(str, Enum):
    LIVE = "live"
    DELAYED = "delayed"
    HISTORICAL_REPLAY = "historical_replay"
    SYNTHETIC_TEST = "synthetic_test"


EVENT_TYPES = frozenset({"river_observation", "rainfall_observation", "flood_report"})


def compute_event_id(source: str, source_record_id: str, event_type: str,
                     observed_at: datetime) -> str:
    identity = json.dumps(
        {
            "source": source,
            "source_record_id": source_record_id,
            "event_type": event_type,
            "observed_at": format_timestamp_utc(observed_at),
        },
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return "evt_" + hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _check_json_serializable(value: Any, path: str = "payload") -> None:
    if value is None or isinstance(value, (str, bool)):
        return
    if isinstance(value, int):
        return
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValidationError(f"{path} contains a non-finite number")
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValidationError(f"{path} keys must be strings")
            _check_json_serializable(item, f"{path}.{key}")
        return
    if isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _check_json_serializable(item, f"{path}[{index}]")
        return
    raise ValidationError(f"{path} contains non-JSON value of type {type(value).__name__}")


@dataclass(frozen=True)
class EventEnvelope:
    source: str
    source_record_id: str
    event_type: str
    observed_at: datetime
    ingested_at: datetime
    data_mode: DataMode
    payload: Mapping[str, Any]
    provenance: str
    licence_note: str
    published_at: datetime | None = None
    source_url: str | None = None
    schema_version: str = SCHEMA_VERSION
    event_id: str = field(default="")  # computed/verified in __post_init__

    def __post_init__(self) -> None:
        if self.schema_version != SCHEMA_VERSION:
            raise ValidationError(
                f"unsupported schema_version {self.schema_version!r}; expected {SCHEMA_VERSION!r}"
            )
        require_nonempty_str(self.source, "source")
        require_nonempty_str(self.source_record_id, "source_record_id")
        if self.event_type not in EVENT_TYPES:
            raise ValidationError(f"unknown event_type {self.event_type!r}")
        observed = require_aware_datetime(self.observed_at, "observed_at")
        ingested = require_aware_datetime(self.ingested_at, "ingested_at")
        published = (require_aware_datetime(self.published_at, "published_at")
                     if self.published_at is not None else None)
        # Normalise string inputs (payload timestamps stay as supplied).
        object.__setattr__(self, "observed_at", observed)
        object.__setattr__(self, "ingested_at", ingested)
        object.__setattr__(self, "published_at", published)
        try:
            mode = DataMode(self.data_mode)
        except ValueError as exc:
            raise ValidationError(f"unknown data_mode {self.data_mode!r}") from exc
        object.__setattr__(self, "data_mode", mode)
        require_nonempty_str(self.provenance, "provenance")
        require_nonempty_str(self.licence_note, "licence_note")
        if self.source_url is not None:
            require_url(self.source_url, "source_url")
        require_mapping(self.payload, "payload")
        _check_json_serializable(self.payload)
        validate_payload(self.event_type, self.payload)

        # Distinct-time ordering: observation <= publication <= ingestion.
        if published is not None and published < observed:
            raise ValidationError("published_at must not precede observed_at")
        if ingested < observed:
            raise ValidationError("ingested_at must not precede observed_at")
        if published is not None and ingested < published:
            raise ValidationError("ingested_at must not precede published_at")

        # Labelling guards: replay/synthetic must never pass as live/real.
        provenance_lower = self.provenance.lower()
        looks_synthetic = "synthetic" in provenance_lower or "synthetic" in self.source.lower()
        looks_replay = "replay" in provenance_lower
        if mode is DataMode.SYNTHETIC_TEST and not looks_synthetic:
            raise ValidationError(
                "synthetic_test events must say 'synthetic' in source or provenance"
            )
        if mode is not DataMode.SYNTHETIC_TEST and looks_synthetic:
            raise ValidationError(
                "synthetic-labelled data must use data_mode=synthetic_test, "
                f"not {mode.value}"
            )
        if mode is DataMode.LIVE:
            if looks_replay:
                raise ValidationError("replay data must not be labelled live")
            if ingested - observed > LIVE_MAX_INGESTION_LAG:
                raise ValidationError(
                    "event labelled live but ingested "
                    f"{ingested - observed} after observation "
                    f"(> {LIVE_MAX_INGESTION_LAG}); label it delayed or "
                    "historical_replay instead"
                )
        if mode is DataMode.HISTORICAL_REPLAY and ingested <= observed:
            raise ValidationError(
                "historical_replay requires ingested_at strictly after observed_at"
            )

        # Flood reports: envelope publication time must match the payload's.
        if self.event_type == "flood_report":
            payload_published = require_aware_datetime(
                self.payload["published_at"], "payload.published_at")
            if published is None:
                object.__setattr__(self, "published_at", payload_published)
            elif published != payload_published:
                raise ValidationError(
                    "envelope published_at must match payload published_at for flood_report"
                )

        expected_id = compute_event_id(self.source, self.source_record_id,
                                       self.event_type, observed)
        if self.event_id:
            if self.event_id != expected_id:
                raise ValidationError(
                    "event_id does not match deterministic identity hash"
                )
        else:
            object.__setattr__(self, "event_id", expected_id)

    # -- canonical JSON -------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "event_id": self.event_id,
            "source": self.source,
            "source_record_id": self.source_record_id,
            "event_type": self.event_type,
            "observed_at": format_timestamp_utc(self.observed_at),
            "published_at": (format_timestamp_utc(self.published_at)
                             if self.published_at is not None else None),
            "ingested_at": format_timestamp_utc(self.ingested_at),
            "data_mode": self.data_mode.value,
            "payload": dict(self.payload),
            "provenance": self.provenance,
            "source_url": self.source_url,
            "licence_note": self.licence_note,
        }

    def to_json(self) -> str:
        """Canonical JSON: sorted keys, compact separators, UTC timestamps."""
        return json.dumps(self.to_dict(), sort_keys=True,
                          separators=(",", ":"), ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "EventEnvelope":
        require_mapping(data, "envelope")
        required = ("schema_version", "event_id", "source", "source_record_id",
                    "event_type", "observed_at", "ingested_at", "data_mode",
                    "payload", "provenance", "licence_note")
        missing = [name for name in required if data.get(name) is None]
        if missing:
            raise ValidationError(f"envelope missing required field(s): {', '.join(missing)}")
        published_raw = data.get("published_at")
        return cls(
            schema_version=data["schema_version"],
            event_id=data["event_id"],
            source=data["source"],
            source_record_id=data["source_record_id"],
            event_type=data["event_type"],
            observed_at=parse_timestamp(data["observed_at"], "observed_at")
            if isinstance(data["observed_at"], str) else data["observed_at"],
            published_at=parse_timestamp(published_raw, "published_at")
            if isinstance(published_raw, str) else published_raw,
            ingested_at=parse_timestamp(data["ingested_at"], "ingested_at")
            if isinstance(data["ingested_at"], str) else data["ingested_at"],
            data_mode=data["data_mode"],
            payload=data["payload"],
            provenance=data["provenance"],
            source_url=data.get("source_url"),
            licence_note=data["licence_note"],
        )

    @classmethod
    def from_json(cls, text: str | bytes) -> "EventEnvelope":
        if isinstance(text, bytes):
            try:
                text = text.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValidationError("envelope bytes are not valid UTF-8") from exc
        if not isinstance(text, str) or not text.strip():
            raise ValidationError("envelope JSON must be a non-empty string")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"malformed envelope JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise ValidationError("envelope JSON must be an object")
        return cls.from_dict(data)


@runtime_checkable
class DedupStore(Protocol):
    """Deduplication by deterministic event_id."""

    def contains(self, event_id: str) -> bool: ...
    def add(self, event_id: str) -> None: ...
    def seen_or_add(self, event_id: str) -> bool:
        """Atomically record; return True if it was already present."""
        ...


class InMemoryDedupStore:
    """Process-local dedup store. Share one instance across consumer
    restarts to preserve exactly-once handler effect at handler level;
    it does not survive process loss (that needs durable storage)."""

    def __init__(self, event_ids=()) -> None:
        self._ids: set[str] = set(event_ids)
        self._lock = threading.Lock()

    def contains(self, event_id: str) -> bool:
        with self._lock:
            return event_id in self._ids

    def add(self, event_id: str) -> None:
        with self._lock:
            self._ids.add(event_id)

    def seen_or_add(self, event_id: str) -> bool:
        with self._lock:
            if event_id in self._ids:
                return True
            self._ids.add(event_id)
            return False

    def clear(self) -> None:
        with self._lock:
            self._ids.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._ids)

    def __contains__(self, event_id: str) -> bool:
        return self.contains(event_id)
