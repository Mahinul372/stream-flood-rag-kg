"""Severn ingestion tests: fake transport, no network."""

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from common.events import DataMode
from ingestion.ea_hydrology import EAHydrologyClient, parse_daily_reading
from ingestion.ea_realtime import (
    EARealtimeClient,
    parse_warning,
    reading_to_envelope,
    warning_to_envelope,
)
from ingestion.http_client import BoundedHttpClient, HttpError, build_url
from ingestion.nrfa import (
    LicenceGuardError,
    NRFAClient,
    assert_nrfa_cache_dir,
    parse_thresholds,
    parse_time_series,
)
from ingestion.records import dedupe_records
from ingestion.severn import STATIONS_BY_KEY

NOW = datetime(2026, 12, 20, 9, 30, tzinfo=timezone.utc)


def fake_client(payloads, **kwargs):
    """BoundedHttpClient whose transport serves payloads by URL substring."""
    calls = []

    def transport(url, headers, timeout, max_bytes):
        calls.append(url)
        for needle, payload in payloads.items():
            if needle in url:
                if isinstance(payload, tuple):
                    return payload
                return 200, json.dumps(payload).encode()
        return 404, b"not found"

    client = BoundedHttpClient(transport=transport, now=lambda: NOW,
                               sleep=lambda _: None, **kwargs)
    client.calls = calls  # type: ignore[attr-defined]
    return client


def test_build_url_flags_and_encoding():
    url = build_url("https://environment.data.gov.uk/flood-monitoring",
                    "id/stations.json",
                    {"riverName": "River Severn", "_limit": 100, "latest": True,
                     "skip": None})
    assert "riverName=River%20Severn" in url
    assert "_limit=100" in url and "latest" in url and "skip" not in url


def test_http_client_rejects_non_allowlisted_host():
    client = fake_client({})
    with pytest.raises(HttpError):
        client.get("https://example.com/data.json")


def test_http_client_retries_then_succeeds():
    attempts = {"n": 0}

    def transport(url, headers, timeout, max_bytes):
        attempts["n"] += 1
        if attempts["n"] < 3:
            return 503, b"busy"
        return 200, b'{"items": []}'

    client = BoundedHttpClient(transport=transport, now=lambda: NOW,
                               sleep=lambda _: None)
    response = client.get(
        "https://environment.data.gov.uk/flood-monitoring/id/floods.json")
    assert response.status == 200 and attempts["n"] == 3


def test_http_client_no_retry_on_400_and_size_cap():
    client = fake_client({"floods": (400, b"bad")})
    with pytest.raises(HttpError):
        client.get("https://environment.data.gov.uk/flood-monitoring/id/floods.json")
    assert len(client.calls) == 1
    big = fake_client({"floods": {"items": ["x" * 5000]}}, max_bytes=100)
    with pytest.raises(HttpError):
        big.get("https://environment.data.gov.uk/flood-monitoring/id/floods.json")


def test_http_cache_roundtrip(tmp_path):
    client = fake_client({"floods": {"items": []}},
                         cache_dir=tmp_path / "data" / "cache", cache_ttl_days=1)
    url = "https://environment.data.gov.uk/flood-monitoring/id/floods.json"
    first = client.get(url)
    second = client.get(url)
    assert not first.from_cache and second.from_cache
    assert len(client.calls) == 1
    assert second.sha256 == first.sha256


def test_ea_stations_and_readings_parsing_and_labelling():
    stations_payload = {"items": [{
        "notation": "2001", "label": "Bewdley", "riverName": "River Severn",
        "lat": 52.38, "long": -2.32,
        "status": "http://environment.data.gov.uk/flood-monitoring/def/core/statusActive",
        "measures": [{"notation": "2001-level-stage-i-15_min-mASD",
                      "parameter": "level", "qualifier": "Stage",
                      "unitName": "mASD"}],
    }]}
    readings_payload = {"items": [
        {"measure": "http://environment.data.gov.uk/flood-monitoring/id/measures/2001-level-stage-i-15_min-mASD",
         "dateTime": "2026-12-20T09:00:00Z", "value": 1.808},
        {"measure": "http://environment.data.gov.uk/flood-monitoring/id/measures/2001-flow--i-15_min-m3_s",
         "dateTime": "2026-12-20T09:00:00Z", "value": 112.061},
        # duplicate of the first: must be deduped
        {"measure": "http://environment.data.gov.uk/flood-monitoring/id/measures/2001-level-stage-i-15_min-mASD",
         "dateTime": "2026-12-20T09:00:00Z", "value": 1.808},
    ]}
    client = EARealtimeClient(fake_client({
        "id/stations.json": stations_payload,
        "readings.json": readings_payload,
    }))
    stations, _ = client.stations()
    assert stations[0].station_id == "2001" and stations[0].status == "Active"
    readings, _ = client.readings("2001", latest=True)
    assert len(readings) == 2
    level = next(r for r in readings if r.parameter == "level")
    assert level.unit == "mASD" and level.data_mode is DataMode.LIVE
    envelope = reading_to_envelope(level, station_name="Bewdley")
    assert envelope.payload["water_level_m"] == 1.808
    assert envelope.payload["datum"] == "mASD"
    flow = next(r for r in readings if r.parameter == "flow")
    with pytest.raises(ValueError):
        reading_to_envelope(flow)


def test_ea_old_readings_are_replay_not_live():
    payload = {"items": [{
        "measure": "http://x/id/measures/2001-level-stage-i-15_min-mASD",
        "dateTime": "2024-02-01T09:00:00Z", "value": 2.0}]}
    client = EARealtimeClient(fake_client({"readings.json": payload}))
    readings, _ = client.readings(
        "2001", latest=False,
        since=datetime(2024, 2, 1, tzinfo=timezone.utc))
    assert readings[0].data_mode is DataMode.HISTORICAL_REPLAY
    envelope = reading_to_envelope(readings[0])
    assert envelope.data_mode is DataMode.HISTORICAL_REPLAY
    assert "not live" in envelope.provenance


def test_warning_parsing_naive_times_and_envelope():
    warning = parse_warning({
        "@id": "http://environment.data.gov.uk/flood-monitoring/id/floods/031FWFSE550",
        "description": "River Severn at Apperley and The Leigh",
        "severity": "Flood warning", "severityLevel": 2, "isTidal": False,
        "floodAreaID": "031FWFSE550",
        "floodArea": {"riverOrSea": "River Severn", "county": "Gloucestershire"},
        "message": "Flooding is expected.",
        "timeRaised": "2026-12-19T09:47:34",
        "timeSeverityChanged": "2026-12-17T18:04:00",
        "timeMessageChanged": "2026-12-19T09:47:00",
    })
    assert warning.observed_at < warning.published_at
    assert "UTC" in warning.timezone_assumed
    envelope = warning_to_envelope(warning, ingested_at=NOW)
    assert envelope.event_type == "flood_report"
    assert envelope.payload["source_organization"] == "Environment Agency"


def test_flood_areas_exact_filter_and_tidal_flag():
    payload = {"items": [{
        "notation": "031FWFSE545", "label": "River Severn at Deerhurst",
        "riverOrSea": "River Severn", "county": "Gloucestershire",
        "lat": 51.97, "long": -2.19,
        "polygon": "http://environment.data.gov.uk/flood-monitoring/id/floodAreas/031FWFSE545/polygon",
    }]}
    client = EARealtimeClient(fake_client({"floodAreas.json": payload}))
    areas, _ = client.flood_areas()
    assert len(areas) == 1 and not areas[0].is_tidal_estuary
    assert "riverOrSea=River%20Severn" in client.http.calls[0]


def test_hydrology_daily_parsing_quality_and_missing():
    record = parse_daily_reading(
        {"date": "2024-02-01", "dateTime": "2024-02-01T09:00:00",
         "value": 80.873, "quality": "Good", "completeness": "Complete"},
        station_key="bewdley", series="flow_mean_daily")
    assert record.water_day == date(2024, 2, 1) and record.value == 80.873
    assert record.data_mode is DataMode.HISTORICAL_REPLAY
    missing = parse_daily_reading(
        {"date": "2024-02-04", "quality": "Missing",
         "completeness": "Incomplete"},
        station_key="bewdley", series="flow_max_daily")
    assert missing.value is None  # never zero


def test_hydrology_chunking_is_bounded():
    payload = {"items": [{"date": "2020-01-01", "value": 10.0,
                          "quality": "Good", "completeness": "Complete"}]}
    http = fake_client({"readings.json": payload})
    client = EAHydrologyClient(http)
    records, responses = client.daily_readings(
        STATIONS_BY_KEY["bewdley"], "flow_mean_daily",
        start=date(2020, 1, 1), end=date(2029, 12, 31))
    assert len(responses) >= 2  # 10 years split into <=5-year chunks
    assert all("_limit=" in url for url in http.calls)
    with pytest.raises(ValueError):
        client.daily_readings(STATIONS_BY_KEY["bewdley"], "flow_mean_daily",
                              start=date(2020, 1, 2), end=date(2020, 1, 1))


def test_nrfa_licence_guard(tmp_path):
    with pytest.raises(LicenceGuardError):
        assert_nrfa_cache_dir(tmp_path / "data" / "sample")
    with pytest.raises(LicenceGuardError):
        NRFAClient(cache_dir=tmp_path / "data" / "cache" / "nrfa",
                   cache_ttl_days=31)
    ok = NRFAClient(cache_dir=tmp_path / "data" / "cache" / "nrfa",
                    http=fake_client({}, cache_dir=tmp_path / "data" / "cache" / "nrfa"))
    assert ok is not None


def test_nrfa_thresholds_and_primary_definition():
    thresholds = parse_thresholds({
        "id": 54032, "name": "Severn at Saxons Lode",
        "bankfull-flow": 340.0, "qmed": None, "gdf-q05-flow": 298.0})
    assert thresholds.station_key == "saxons_lode"
    assert thresholds.primary_threshold == 340.0  # bankfull alone
    bewdley = parse_thresholds({
        "id": 54001, "name": "Severn at Bewdley", "bankfull-flow": 420.0,
        "qmed": 341.471, "gdf-q05-flow": 207.0})
    assert bewdley.primary_threshold == 341.471


def test_nrfa_time_series_cursor_flags_and_bounds(tmp_path):
    payload = {
        "data-stream": ["2024-02-01", 80.87, "2024-02-02", [76.98, "estimated"],
                        "2024-02-04", 68.32],
    }
    records = parse_time_series(payload, nrfa_id=54001, data_type="gdf")
    assert [r.water_day.isoformat() for r in records] == [
        "2024-02-01", "2024-02-02", "2024-02-04"]  # gap stays a gap
    assert records[1].quality == "estimated"
    client = NRFAClient(
        cache_dir=tmp_path / "data" / "cache" / "nrfa",
        http=fake_client({"time-series": payload},
                         cache_dir=tmp_path / "data" / "cache" / "nrfa"))
    fetched, _ = client.time_series(54001, "cdr", start=date(2024, 2, 1),
                                    end=date(2024, 2, 10))
    assert len(fetched) == 3
    with pytest.raises(ValueError):
        client.time_series(54001, "gdf", start=date(1970, 1, 1),
                           end=date(2025, 1, 1))


def test_dedupe_records_counts_duplicates():
    payload = {"data-stream": ["2024-02-01", 1.0, "2024-02-01", 2.0]}
    records = parse_time_series(payload, nrfa_id=54001, data_type="gdf")
    # parse_time_series already dedupes; first value wins
    assert len(records) == 1 and records[0].value == 1.0
    unique, duplicates = dedupe_records(records + records)
    assert len(unique) == 1 and duplicates == 1
