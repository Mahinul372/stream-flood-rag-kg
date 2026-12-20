"""Environment Agency Hydrology API client (historic daily series).

Official reference: https://environment.data.gov.uk/hydrology/doc/reference
Base: https://environment.data.gov.uk/hydrology
Open Government Licence v3 ("OGL 3" in response metadata).

Endpoints used (documented there):
  GET /id/stations.json?search=...&_limit=...
  GET /id/stations/{guid}/measures.json?_limit=...
  GET /id/measures/{measure}/readings.json
        ?mineq-date=YYYY-MM-DD&maxeq-date=YYYY-MM-DD&_limit=...
        ?earliest | ?latest

Fair use: the docs ask for one request in flight and only the span
required.  Daily readings are therefore fetched in bounded chunks
(default at most 5 years / ~1,830 rows per request) sequentially.
Qualified readings carry ``quality`` (Good/Estimated/Suspect/
Unchecked/Missing), ``completeness`` (Complete/Incomplete) and
valid/invalid/missing counts; all are preserved.  A ``Missing``
reading has no value and becomes ``value=None``, never zero.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Mapping

from common.events import DataMode
from ingestion.http_client import BoundedHttpClient, HttpResponse, build_url
from ingestion.records import DailyRecord, Provenance, StationRecord, dedupe_records
from ingestion.severn import EA_OGL_LICENCE, STATIONS_BY_KEY, SevernStation

BASE_URL = "https://environment.data.gov.uk/hydrology"
SOURCE = "ea_hydrology"
MAX_CHUNK_DAYS = 5 * 366
MAX_LIMIT = 20000

SERIES_UNITS = {
    "flow_mean_daily": "m3/s",
    "flow_max_daily": "m3/s",
    "level_max_daily": "m",
    "level_min_daily": "m",
}


def _provenance(response: HttpResponse) -> Provenance:
    return Provenance(
        source=SOURCE, source_url=response.url,
        fetched_at=response.fetched_at, licence_note=EA_OGL_LICENCE,
        from_cache=response.from_cache, response_sha256=response.sha256,
    )


def _items(payload: object, url: str) -> list[Mapping[str, Any]]:
    if not isinstance(payload, Mapping) or "items" not in payload:
        raise ValueError(f"EA Hydrology response from {url} has no 'items'")
    items = payload["items"]
    if isinstance(items, Mapping):
        return [items]
    return list(items)


def parse_daily_reading(item: Mapping[str, Any], *, station_key: str,
                        series: str,
                        provenance: Provenance | None = None) -> DailyRecord:
    water_day = date.fromisoformat(str(item["date"])[:10])
    observed = None
    if item.get("dateTime"):
        # EA daily timestamps are naive GMT (water day starts 09:00 GMT).
        observed = datetime.fromisoformat(str(item["dateTime"])).replace(
            tzinfo=timezone.utc)
    value = item.get("value")
    quality = str(item.get("quality") or "not_reported")
    if quality == "Missing":
        value = None
    return DailyRecord(
        station_key=station_key,
        series=series,
        water_day=water_day,
        value=float(value) if value is not None else None,
        unit=SERIES_UNITS.get(series, ""),
        quality=quality,
        completeness=str(item.get("completeness") or "not_reported"),
        observed_at=observed,
        data_mode=DataMode.HISTORICAL_REPLAY,
        provenance=provenance,
    )


class EAHydrologyClient:
    def __init__(self, http: BoundedHttpClient | None = None) -> None:
        self.http = http or BoundedHttpClient()

    def search_stations(self, search: str, *, limit: int = 20,
                        ) -> tuple[list[StationRecord], HttpResponse]:
        url = build_url(BASE_URL, "id/stations.json",
                        {"search": search, "_limit": min(limit, 100)})
        payload, response = self.http.get_json(url)
        provenance = _provenance(response)
        records = []
        for item in _items(payload, url):
            status = item.get("status") or []
            label = None
            if isinstance(status, list) and status:
                label = status[0].get("label")
            records.append(StationRecord(
                station_id=str(item.get("notation") or ""),
                name=str(item.get("label") or ""),
                river_name=item.get("riverName"),
                latitude=item.get("lat"), longitude=item.get("long"),
                status=label,
                extra={key: item[key] for key in (
                    "wiskiID", "RLOIid", "nrfaStationID", "nrfaStationURL",
                    "catchmentArea", "dateOpened", "stationReference",
                ) if key in item},
                provenance=provenance,
            ))
        return records, response

    def measures(self, station_guid: str, *, limit: int = 100,
                 ) -> tuple[list[Mapping[str, Any]], HttpResponse]:
        url = build_url(BASE_URL, f"id/stations/{station_guid}/measures.json",
                        {"_limit": min(limit, 100)})
        payload, response = self.http.get_json(url)
        return _items(payload, url), response

    def daily_readings(self, station: SevernStation, series: str, *,
                       start: date, end: date,
                       chunk_days: int = MAX_CHUNK_DAYS,
                       ) -> tuple[list[DailyRecord], list[HttpResponse]]:
        """Daily readings for one station/series, chunked and deduped.

        ``start``/``end`` are inclusive water days.  The span must be
        explicit: there is deliberately no "fetch everything" mode.
        """
        if series not in SERIES_UNITS:
            raise ValueError(f"unknown series {series!r}; expected {sorted(SERIES_UNITS)}")
        if end < start:
            raise ValueError("end must not precede start")
        if chunk_days <= 0 or chunk_days > MAX_CHUNK_DAYS:
            raise ValueError(f"chunk_days must be within 1..{MAX_CHUNK_DAYS}")
        measure = station.hydrology_measure[series]
        records: list[DailyRecord] = []
        responses: list[HttpResponse] = []
        chunk_start = start
        while chunk_start <= end:
            chunk_end = min(end, chunk_start + timedelta(days=chunk_days - 1))
            expected = (chunk_end - chunk_start).days + 1
            url = build_url(
                BASE_URL, f"id/measures/{measure}/readings.json", {
                    "mineq-date": chunk_start.isoformat(),
                    "maxeq-date": chunk_end.isoformat(),
                    "_limit": min(expected + 10, MAX_LIMIT),
                })
            payload, response = self.http.get_json(url)
            responses.append(response)
            provenance = _provenance(response)
            for item in _items(payload, url):
                record = parse_daily_reading(
                    item, station_key=station.key, series=series,
                    provenance=provenance)
                if start <= record.water_day <= end:
                    records.append(record)
            chunk_start = chunk_end + timedelta(days=1)
        unique, _ = dedupe_records(records)
        unique.sort(key=lambda r: r.water_day)
        return unique, responses

    def earliest_latest(self, station: SevernStation, series: str,
                        ) -> tuple[DailyRecord | None, DailyRecord | None]:
        measure = station.hydrology_measure[series]
        out: list[DailyRecord | None] = []
        for flag in ("earliest", "latest"):
            url = build_url(BASE_URL, f"id/measures/{measure}/readings.json",
                            {flag: True, "_limit": 1})
            payload, response = self.http.get_json(url)
            items = _items(payload, url)
            out.append(parse_daily_reading(
                items[0], station_key=station.key, series=series,
                provenance=_provenance(response)) if items else None)
        return out[0], out[1]


def station_by_key(key: str) -> SevernStation:
    try:
        return STATIONS_BY_KEY[key]
    except KeyError as exc:
        raise ValueError(f"unknown Severn station key {key!r}") from exc
