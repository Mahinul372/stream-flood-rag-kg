"""River Severn ingestion: EA real-time, EA Hydrology and NRFA clients."""

from ingestion.ea_hydrology import EAHydrologyClient
from ingestion.ea_realtime import EARealtimeClient
from ingestion.http_client import BoundedHttpClient, HttpError, HttpResponse
from ingestion.interfaces import AccessNotConfigured, SourceAdapter
from ingestion.nrfa import NRFAClient, StationThresholds
from ingestion.records import (
    DailyRecord,
    FloodAreaRecord,
    FloodWarningRecord,
    Provenance,
    ReadingRecord,
    StationRecord,
    dedupe_records,
)
from ingestion.replay import (
    REPLAY_PROVENANCE_NOTE,
    replay_event,
    replay_events,
    replay_json_lines,
)
from ingestion.severn import SEVERN_STATIONS, SevernStation

__all__ = [
    "SEVERN_STATIONS",
    "AccessNotConfigured",
    "BoundedHttpClient",
    "DailyRecord",
    "EAHydrologyClient",
    "EARealtimeClient",
    "FloodAreaRecord",
    "FloodWarningRecord",
    "HttpError",
    "HttpResponse",
    "NRFAClient",
    "Provenance",
    "REPLAY_PROVENANCE_NOTE",
    "ReadingRecord",
    "SevernStation",
    "SourceAdapter",
    "StationRecord",
    "StationThresholds",
    "dedupe_records",
    "replay_event",
    "replay_events",
    "replay_json_lines",
]
