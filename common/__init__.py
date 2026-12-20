"""River Severn event envelope and payload validation (stdlib only)."""

from common.events import (
    EVENT_TYPES,
    LIVE_MAX_INGESTION_LAG,
    SCHEMA_VERSION,
    DataMode,
    DedupStore,
    EventEnvelope,
    InMemoryDedupStore,
    compute_event_id,
)
from common.validation import (
    THRESHOLD_FLOW_FIELDS,
    ValidationError,
    accumulate_half_hourly_rates_mm,
    half_hourly_rate_to_accumulation_mm,
    parse_timestamp,
    validate_flood_report,
    validate_payload,
    validate_rainfall_observation,
    validate_river_observation,
)

__all__ = [
    "EVENT_TYPES",
    "LIVE_MAX_INGESTION_LAG",
    "SCHEMA_VERSION",
    "THRESHOLD_FLOW_FIELDS",
    "DataMode",
    "DedupStore",
    "EventEnvelope",
    "InMemoryDedupStore",
    "ValidationError",
    "accumulate_half_hourly_rates_mm",
    "compute_event_id",
    "half_hourly_rate_to_accumulation_mm",
    "parse_timestamp",
    "validate_flood_report",
    "validate_payload",
    "validate_rainfall_observation",
    "validate_river_observation",
]
