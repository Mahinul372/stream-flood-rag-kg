"""Environment Agency real-time flood-monitoring API client.

Official reference: https://environment.data.gov.uk/flood-monitoring/doc/reference
Base: https://environment.data.gov.uk/flood-monitoring
Open Government Licence v3, no registration.  Attribution required:
"this uses Environment Agency flood and river level data from the
real-time data API (Beta)".

Endpoints used (all documented there):
  GET /id/stations.json?riverName=...&_limit=...
  GET /id/stations/{id}.json
  GET /id/stations/{id}/readings.json?latest | ?since=...&_limit=...
  GET /id/floods.json?_limit=...           (warnings/alerts in force)
  GET /id/floodAreas.json?riverOrSea=...&_limit=...

All calls are bounded: explicit ``_limit`` (capped), one request at a
time, response-size cap and retries in ``BoundedHttpClient``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping

from common.events import DataMode, EventEnvelope
from ingestion.http_client import BoundedHttpClient, HttpResponse, build_url
from ingestion.records import (
    FloodAreaRecord,
    FloodWarningRecord,
    Provenance,
    ReadingRecord,
    StationRecord,
    dedupe_records,
)
from ingestion.severn import EA_OGL_LICENCE, RIVER_NAME

BASE_URL = "https://environment.data.gov.uk/flood-monitoring"
SOURCE = "ea_flood_monitoring_realtime"
MAX_LIMIT = 1000
MAX_FLOOD_AREA_LIMIT = 10000


def _provenance(response: HttpResponse) -> Provenance:
    return Provenance(
        source=SOURCE, source_url=response.url,
        fetched_at=response.fetched_at, licence_note=EA_OGL_LICENCE,
        from_cache=response.from_cache, response_sha256=response.sha256,
    )


def _items(payload: object, url: str) -> list[Mapping[str, Any]]:
    if not isinstance(payload, Mapping) or "items" not in payload:
        raise ValueError(f"EA response from {url} has no 'items'")
    items = payload["items"]
    if isinstance(items, Mapping):
        return [items]
    if not isinstance(items, list):
        raise ValueError(f"EA response from {url}: 'items' is not a list/object")
    return items


def _parse_utc(text: str) -> datetime:
    parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _parse_naive_as_utc(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _status_label(status: object) -> str | None:
    if not status:
        return None
    text = str(status)
    # e.g. http://environment.data.gov.uk/flood-monitoring/def/core/statusActive
    tail = text.rstrip("/").rsplit("/", 1)[-1]
    return tail.removeprefix("status") or tail


def parse_station(item: Mapping[str, Any], provenance: Provenance | None = None) -> StationRecord:
    measures = item.get("measures") or []
    if isinstance(measures, Mapping):
        measures = [measures]
    return StationRecord(
        station_id=str(item.get("notation") or item.get("stationReference") or ""),
        name=str(item.get("label") or ""),
        river_name=item.get("riverName"),
        latitude=item.get("lat"),
        longitude=item.get("long"),
        status=_status_label(item.get("status")),
        measures=tuple(measures),
        extra={
            key: item[key] for key in (
                "catchmentName", "town", "eaAreaName", "wiskiID", "RLOIid",
                "dateOpened", "stageScale",
            ) if key in item
        },
        provenance=provenance,
    )


def parse_reading(item: Mapping[str, Any], *, station_id: str,
                  measures_by_id: Mapping[str, Mapping[str, Any]] | None = None,
                  fetched_at: datetime | None = None,
                  provenance: Provenance | None = None) -> ReadingRecord:
    measure_url = str(item.get("measure") or "")
    measure_id = measure_url.rstrip("/").rsplit("/", 1)[-1]
    measure = (measures_by_id or {}).get(measure_id, {})
    observed = _parse_utc(str(item["dateTime"]))
    # Labelling: only call it live if it was fetched promptly after
    # observation; a `since=` backfill is historical replay.
    if fetched_at is None:
        mode = DataMode.DELAYED
    elif fetched_at - observed <= timedelta(hours=2):
        mode = DataMode.LIVE
    elif fetched_at - observed <= timedelta(hours=24):
        mode = DataMode.DELAYED
    else:
        mode = DataMode.HISTORICAL_REPLAY
    value = item.get("value")
    return ReadingRecord(
        station_id=station_id,
        measure_id=measure_id,
        parameter=str(measure.get("parameter") or _parameter_from_measure_id(measure_id)),
        qualifier=str(measure.get("qualifier") or ""),
        unit=str(measure.get("unitName") or _unit_from_measure_id(measure_id)),
        observed_at=observed,
        value=float(value) if value is not None else None,
        data_mode=mode,
        provenance=provenance,
    )


def _parameter_from_measure_id(measure_id: str) -> str:
    for token in ("level", "flow", "rainfall"):
        if f"-{token}-" in measure_id:
            return token
    return "unknown"


def _unit_from_measure_id(measure_id: str) -> str:
    tail = measure_id.rsplit("-", 1)[-1]
    return {"m3_s": "m3/s", "mASD": "mASD", "mAOD": "mAOD", "mm": "mm"}.get(tail, tail)


def parse_warning(item: Mapping[str, Any],
                  provenance: Provenance | None = None) -> FloodWarningRecord:
    flood_area = item.get("floodArea") or {}
    raised = _parse_naive_as_utc(item.get("timeRaised"))
    severity_changed = _parse_naive_as_utc(item.get("timeSeverityChanged"))
    message_changed = _parse_naive_as_utc(item.get("timeMessageChanged"))
    observed_candidates = [t for t in (severity_changed, raised) if t is not None]
    published_candidates = [t for t in (raised, message_changed) if t is not None]
    observed = min(observed_candidates) if observed_candidates else None
    published = max(published_candidates) if published_candidates else None
    if observed is not None and published is not None and published < observed:
        published = observed
    warning_id = str(item.get("@id") or "").rstrip("/").rsplit("/", 1)[-1]
    return FloodWarningRecord(
        warning_id=warning_id or str(item.get("floodAreaID") or ""),
        flood_area_id=str(item.get("floodAreaID") or flood_area.get("notation") or ""),
        description=str(item.get("description") or ""),
        severity=str(item.get("severity") or ""),
        severity_level=item.get("severityLevel"),
        is_tidal=item.get("isTidal"),
        river_or_sea=flood_area.get("riverOrSea"),
        county=flood_area.get("county"),
        message=item.get("message"),
        time_raised_raw=item.get("timeRaised"),
        time_severity_changed_raw=item.get("timeSeverityChanged"),
        time_message_changed_raw=item.get("timeMessageChanged"),
        observed_at=observed,
        published_at=published,
        provenance=provenance,
    )


def parse_flood_area(item: Mapping[str, Any],
                     provenance: Provenance | None = None) -> FloodAreaRecord:
    return FloodAreaRecord(
        flood_area_id=str(item.get("notation") or item.get("fwdCode") or ""),
        label=str(item.get("label") or ""),
        river_or_sea=item.get("riverOrSea"),
        county=item.get("county"),
        description=item.get("description"),
        latitude=item.get("lat"),
        longitude=item.get("long"),
        polygon_url=item.get("polygon"),
        provenance=provenance,
    )


class EARealtimeClient:
    """Bounded client; every method issues at most one HTTP request."""

    def __init__(self, http: BoundedHttpClient | None = None) -> None:
        self.http = http or BoundedHttpClient()

    def stations(self, *, river_name: str = RIVER_NAME,
                 limit: int = 100) -> tuple[list[StationRecord], HttpResponse]:
        limit = _bounded_limit(limit, MAX_LIMIT)
        url = build_url(BASE_URL, "id/stations.json",
                        {"riverName": river_name, "_limit": limit})
        payload, response = self.http.get_json(url)
        provenance = _provenance(response)
        return [parse_station(item, provenance) for item in _items(payload, url)], response

    def station(self, station_id: str) -> tuple[StationRecord, HttpResponse]:
        url = build_url(BASE_URL, f"id/stations/{station_id}.json")
        payload, response = self.http.get_json(url)
        items = _items(payload, url)
        if not items:
            raise ValueError(f"EA station {station_id} not found")
        return parse_station(items[0], _provenance(response)), response

    def readings(self, station_id: str, *, latest: bool = True,
                 since: datetime | None = None,
                 limit: int = 500) -> tuple[list[ReadingRecord], HttpResponse]:
        """Latest reading per measure, or a bounded ``since`` backfill.

        Backfilled readings older than 24h at fetch time are labelled
        ``historical_replay`` by the parser, never ``live``.
        """
        if latest and since is not None:
            raise ValueError("pass either latest=True or since=..., not both")
        params: dict[str, object] = {"_limit": _bounded_limit(limit, MAX_LIMIT)}
        if latest:
            params["latest"] = True
        if since is not None:
            if since.tzinfo is None:
                raise ValueError("since must be timezone-aware")
            params["since"] = since.astimezone(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ")
            params["_sorted"] = True
        url = build_url(BASE_URL, f"id/stations/{station_id}/readings.json", params)
        payload, response = self.http.get_json(url)
        provenance = _provenance(response)
        records = [
            parse_reading(item, station_id=station_id,
                          fetched_at=response.fetched_at, provenance=provenance)
            for item in _items(payload, url)
        ]
        unique, _ = dedupe_records(records)
        return unique, response

    def warnings(self, *, limit: int = MAX_LIMIT,
                 river_or_sea_contains: str | None = None,
                 ) -> tuple[list[FloodWarningRecord], HttpResponse]:
        """Warnings/alerts currently in force (all England, bounded).

        The API filters warnings by county/severity/geo only, so a
        river filter is applied client-side and stated as such.
        """
        url = build_url(BASE_URL, "id/floods.json",
                        {"_limit": _bounded_limit(limit, MAX_LIMIT)})
        payload, response = self.http.get_json(url)
        provenance = _provenance(response)
        records = [parse_warning(item, provenance) for item in _items(payload, url)]
        if river_or_sea_contains:
            needle = river_or_sea_contains.lower()
            records = [r for r in records
                       if needle in (r.river_or_sea or "").lower()
                       or needle in r.description.lower()]
        return records, response

    def flood_areas(self, *, river_or_sea: str = RIVER_NAME,
                    limit: int = 200) -> tuple[list[FloodAreaRecord], HttpResponse]:
        """Flood areas whose ``riverOrSea`` exactly equals the query.

        Note (verified 2026-12-20): exact ``River Severn`` returns 64
        areas; a further 3 non-tidal areas list ``River Severn, ...``
        and 18 list ``Severn Estuary`` (tidal, excluded from scope).
        Those variants only appear in the full list, so they are not
        silently merged here.
        """
        url = build_url(BASE_URL, "id/floodAreas.json", {
            "riverOrSea": river_or_sea,
            "_limit": _bounded_limit(limit, MAX_FLOOD_AREA_LIMIT),
        })
        payload, response = self.http.get_json(url)
        provenance = _provenance(response)
        return [parse_flood_area(item, provenance)
                for item in _items(payload, url)], response


def _bounded_limit(limit: int, maximum: int) -> int:
    if limit <= 0:
        raise ValueError("limit must be positive")
    return min(int(limit), maximum)


def reading_to_envelope(record: ReadingRecord, *, station_name: str = "",
                        ingested_at: datetime | None = None) -> EventEnvelope:
    """Convert a level reading to the shared ``common.events`` envelope.

    The shared contract's ``river_observation`` payload requires
    ``water_level_m`` and a ``datum``; flow-only readings therefore
    stay as :class:`ReadingRecord` rather than being forced into a
    level field.  Rainfall readings map to ``rainfall_observation``.
    """
    if record.value is None:
        raise ValueError("missing reading value cannot become an envelope")
    ingested = ingested_at or (record.provenance.fetched_at
                               if record.provenance else datetime.now(timezone.utc))
    provenance_text = (
        f"{SOURCE} station {record.station_id} measure {record.measure_id}"
        + (" | historical replay; not live data"
           if record.data_mode is DataMode.HISTORICAL_REPLAY else "")
    )
    common = dict(
        source=SOURCE,
        source_record_id=f"{record.station_id}:{record.measure_id}",
        observed_at=record.observed_at,
        ingested_at=max(ingested, record.observed_at),
        data_mode=record.data_mode,
        provenance=provenance_text,
        source_url=record.provenance.source_url if record.provenance else None,
        licence_note=EA_OGL_LICENCE,
    )
    if record.parameter == "level":
        return EventEnvelope(
            event_type="river_observation",
            payload={
                "station_id": record.station_id,
                "station_name": station_name or record.station_id,
                "river_name": RIVER_NAME,
                "water_level_m": record.value,
                "datum": record.unit,
                "measure_id": record.measure_id,
                "qualifier": record.qualifier,
                "quality": record.quality,
            },
            **common,
        )
    if record.parameter == "rainfall":
        return EventEnvelope(
            event_type="rainfall_observation",
            payload={
                "station_id": record.station_id,
                "value": record.value,
                "unit": "mm",
                "product": "EA real-time rainfall",
                "run": record.measure_id,
                "accumulation_period_hours": 0.25,
                "quality": record.quality,
            },
            **common,
        )
    raise ValueError(
        f"parameter {record.parameter!r} has no shared envelope payload; "
        "keep it as a ReadingRecord")


def warning_to_envelope(record: FloodWarningRecord, *,
                        ingested_at: datetime | None = None) -> EventEnvelope:
    """Convert a warning to a ``flood_report`` envelope (citation-grade)."""
    if record.observed_at is None or record.published_at is None:
        raise ValueError("warning without timestamps cannot become an envelope")
    ingested = ingested_at or (record.provenance.fetched_at
                               if record.provenance else datetime.now(timezone.utc))
    return EventEnvelope(
        source=SOURCE,
        source_record_id=f"floods/{record.warning_id}",
        event_type="flood_report",
        observed_at=record.observed_at,
        published_at=record.published_at,
        ingested_at=max(ingested, record.published_at),
        data_mode=DataMode.DELAYED,
        payload={
            "title": record.description or record.flood_area_id,
            "source_organization": "Environment Agency",
            "original_url": (
                f"https://environment.data.gov.uk/flood-monitoring/id/floods/"
                f"{record.warning_id}"),
            "published_at": record.published_at.isoformat(),
            "summary": record.message,
            "severity": record.severity,
            "severity_level": record.severity_level,
            "is_tidal": record.is_tidal,
            "flood_area_id": record.flood_area_id,
            "river_or_sea": record.river_or_sea,
            "timezone_assumed": record.timezone_assumed,
        },
        provenance=f"{SOURCE} flood warning {record.warning_id}",
        source_url=record.provenance.source_url if record.provenance else None,
        licence_note=EA_OGL_LICENCE,
    )
