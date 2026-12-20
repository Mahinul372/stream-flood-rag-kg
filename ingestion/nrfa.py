"""UK National River Flow Archive (NRFA) API client, licence-guarded.

Official guidance: https://nrfa.ceh.ac.uk/data/use-nrfa-data/nrfa-api
API reference:     https://nrfaapps.ceh.ac.uk/nrfa/nrfa-api.html
Base:              https://nrfaapps.ceh.ac.uk/nrfa/ws

Endpoints used (documented there):
  GET /station-info?station={id,...}&format=json-object&fields=...
  GET /time-series?station={id}&data-type={gdf|cdr}&format=json-object
        &start-date=YYYY-MM-DD&end-date=YYYY-MM-DD&flags=true

Licence guard (NRFA API terms, read 2026-12-20): the data may not be
made available for download or redistributed without prior agreement,
and caching is limited to a limited volume for at most 30 days.
Therefore this client:

* only caches under a ``data/cache`` directory (enforced), with a
  TTL of at most 30 days (enforced) -- raw NRFA responses are never
  written to ``data/sample``, ``data/processed`` or ``results``;
* requires explicit bounded date ranges for time series;
* carries the required acknowledgement in every provenance record:
  "Acknowledgement: Data from the UK National River Flow Archive".

Only small published station metadata (bankfull/QMED/Q05 thresholds)
is intended to leave the cache, as cited derived values in results.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

from common.events import DataMode
from ingestion.http_client import BoundedHttpClient, HttpResponse, build_url
from ingestion.records import DailyRecord, Provenance, dedupe_records
from ingestion.severn import NRFA_LICENCE_NOTE, STATIONS_BY_NRFA_ID

BASE_URL = "https://nrfaapps.ceh.ac.uk/nrfa/ws"
SOURCE = "nrfa"
MAX_CACHE_TTL_DAYS = 30.0
MAX_SERIES_DAYS = 40 * 366
DATA_TYPES = {
    "gdf": ("flow_mean_daily_nrfa", "m3/s"),   # gauged daily flow
    "cdr": ("catchment_rainfall_daily", "mm"),  # catchment daily rainfall
}
DEFAULT_FIELDS = "station-information,gdf-statistics,peak-flow-statistics"


class LicenceGuardError(RuntimeError):
    """A request would breach the NRFA licence guard."""


def assert_nrfa_cache_dir(cache_dir: Path | str | None) -> Path:
    """Raw NRFA data may only be cached under ``data/cache``."""
    if cache_dir is None:
        raise LicenceGuardError(
            "NRFA client requires a cache_dir under data/cache so raw "
            "responses stay out of committed paths")
    path = Path(cache_dir)
    parts = path.parts
    if "data" not in parts or "cache" not in parts:
        raise LicenceGuardError(
            f"NRFA cache_dir {path} is not under data/cache; refusing to "
            "store raw NRFA data in a committable location")
    for forbidden in ("sample", "processed", "results"):
        if forbidden in parts:
            raise LicenceGuardError(
                f"NRFA cache_dir {path} contains {forbidden!r}; refusing")
    return path


@dataclass(frozen=True)
class StationThresholds:
    """Published NRFA thresholds for one station (m3/s)."""

    nrfa_id: int
    station_key: str
    name: str
    bankfull_flow: float | None
    qmed_flow: float | None
    q05_flow: float | None
    catchment_area_km2: float | None = None
    gdf_start_date: str | None = None
    gdf_end_date: str | None = None
    provenance: Provenance | None = None

    @property
    def primary_threshold(self) -> float | None:
        """Lower of bankfull/QMED where both are published.

        Saxons Lode has no published QMED, so its primary threshold is
        bankfull alone.  The definition is stated wherever used.
        """
        values = [v for v in (self.bankfull_flow, self.qmed_flow) if v is not None]
        return min(values) if values else None

    def as_dict(self) -> dict[str, Any]:
        return {
            "nrfa_id": self.nrfa_id,
            "station_key": self.station_key,
            "name": self.name,
            "bankfull_flow_m3s": self.bankfull_flow,
            "qmed_flow_m3s": self.qmed_flow,
            "q05_flow_m3s": self.q05_flow,
            "primary_threshold_m3s": self.primary_threshold,
            "primary_threshold_definition": (
                "min(bankfull, QMED) where both published, else the "
                "published one"),
            "catchment_area_km2": self.catchment_area_km2,
            "gdf_start_date": self.gdf_start_date,
            "gdf_end_date": self.gdf_end_date,
        }


def _provenance(response: HttpResponse) -> Provenance:
    return Provenance(
        source=SOURCE, source_url=response.url,
        fetched_at=response.fetched_at, licence_note=NRFA_LICENCE_NOTE,
        from_cache=response.from_cache, response_sha256=response.sha256,
    )


def parse_thresholds(item: Mapping[str, Any],
                     provenance: Provenance | None = None) -> StationThresholds:
    nrfa_id = int(item["id"])
    station = STATIONS_BY_NRFA_ID.get(nrfa_id)
    return StationThresholds(
        nrfa_id=nrfa_id,
        station_key=station.key if station else str(nrfa_id),
        name=str(item.get("name") or ""),
        bankfull_flow=_optional_float(item.get("bankfull-flow")),
        qmed_flow=_optional_float(item.get("qmed")),
        q05_flow=_optional_float(item.get("gdf-q05-flow")),
        catchment_area_km2=_optional_float(item.get("catchment-area")),
        gdf_start_date=item.get("gdf-start-date"),
        gdf_end_date=item.get("gdf-end-date"),
        provenance=provenance,
    )


def _optional_float(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


def parse_time_series(payload: Mapping[str, Any], *, nrfa_id: int,
                      data_type: str,
                      provenance: Provenance | None = None) -> list[DailyRecord]:
    """Parse the NRFA ``data-stream`` cursor format.

    The stream alternates ISO date strings and values; a value may be
    ``[value, flag]`` when ``flags=true`` (estimated/suspect).  Dates
    are UTC water days.  Missing days are simply absent -- they are
    never filled with zero.
    """
    if data_type not in DATA_TYPES:
        raise ValueError(f"unsupported NRFA data-type {data_type!r}")
    series, unit = DATA_TYPES[data_type]
    station = STATIONS_BY_NRFA_ID.get(nrfa_id)
    station_key = station.key if station else str(nrfa_id)
    stream = payload.get("data-stream")
    if not isinstance(stream, list):
        raise ValueError("NRFA time-series payload has no data-stream list")
    records: list[DailyRecord] = []
    cursor: date | None = None
    for element in stream:
        if isinstance(element, str):
            cursor = date.fromisoformat(element[:10])
            continue
        if cursor is None:
            raise ValueError("NRFA data-stream value before any date")
        quality = "not_flagged"
        if isinstance(element, list):
            value, flag = element[0], (element[1] if len(element) > 1 else "")
            quality = str(flag) if flag else "not_flagged"
        else:
            value = element
        records.append(DailyRecord(
            station_key=station_key, series=series, water_day=cursor,
            value=float(value) if value is not None else None, unit=unit,
            quality=quality, completeness="not_reported",
            data_mode=DataMode.HISTORICAL_REPLAY, provenance=provenance,
        ))
        cursor = cursor + timedelta(days=1)
    unique, _ = dedupe_records(records)
    unique.sort(key=lambda r: r.water_day)
    return unique


class NRFAClient:
    """Bounded NRFA client; raw responses only ever land in data/cache."""

    def __init__(self, *, cache_dir: Path | str,
                 cache_ttl_days: float = MAX_CACHE_TTL_DAYS,
                 http: BoundedHttpClient | None = None) -> None:
        cache_path = assert_nrfa_cache_dir(cache_dir)
        if cache_ttl_days > MAX_CACHE_TTL_DAYS:
            raise LicenceGuardError(
                f"NRFA cache TTL {cache_ttl_days}d exceeds the 30-day "
                "licence limit")
        self.http = http or BoundedHttpClient(
            cache_dir=cache_path, cache_ttl_days=cache_ttl_days)
        # Even with an injected client, enforce the guard on its cache.
        if self.http.cache_dir is not None:
            assert_nrfa_cache_dir(self.http.cache_dir)

    def station_info(self, nrfa_ids: Sequence[int], *,
                     fields: str = DEFAULT_FIELDS,
                     ) -> tuple[list[Mapping[str, Any]], HttpResponse]:
        if not nrfa_ids or len(nrfa_ids) > 20:
            raise ValueError("station_info requires 1..20 station ids")
        url = build_url(BASE_URL, "station-info", {
            "station": ",".join(str(i) for i in nrfa_ids),
            "format": "json-object",
            "fields": fields,
        })
        payload, response = self.http.get_json(url)
        if not isinstance(payload, Mapping) or not isinstance(payload.get("data"), list):
            raise ValueError("NRFA station-info payload has no data list")
        return list(payload["data"]), response

    def thresholds(self, nrfa_ids: Sequence[int],
                   ) -> tuple[list[StationThresholds], HttpResponse]:
        items, response = self.station_info(nrfa_ids)
        provenance = _provenance(response)
        return [parse_thresholds(item, provenance) for item in items], response

    def time_series(self, nrfa_id: int, data_type: str, *,
                    start: date, end: date,
                    ) -> tuple[list[DailyRecord], HttpResponse]:
        """Gauged daily flow (``gdf``) or catchment daily rainfall (``cdr``).

        An explicit bounded range is required; there is no
        fetch-everything mode.  The raw response is cached only under
        ``data/cache`` (see module docstring).
        """
        if data_type not in DATA_TYPES:
            raise ValueError(
                f"unsupported NRFA data-type {data_type!r}; "
                f"expected {sorted(DATA_TYPES)}")
        if end < start:
            raise ValueError("end must not precede start")
        if (end - start).days + 1 > MAX_SERIES_DAYS:
            raise ValueError(
                f"NRFA time-series span exceeds {MAX_SERIES_DAYS} days; "
                "request a bounded range")
        url = build_url(BASE_URL, "time-series", {
            "station": nrfa_id,
            "data-type": data_type,
            "format": "json-object",
            "start-date": start.isoformat(),
            "end-date": end.isoformat(),
            "flags": "true",
        })
        payload, response = self.http.get_json(url)
        if not isinstance(payload, Mapping):
            raise ValueError("NRFA time-series payload is not an object")
        records = parse_time_series(
            payload, nrfa_id=nrfa_id, data_type=data_type,
            provenance=_provenance(response))
        return [r for r in records if start <= r.water_day <= end], response
