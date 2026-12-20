"""Ingestion worker: bounded EA fetch -> Kafka envelopes.

Modes:
  live   fetch latest readings for the 5 prediction-reach stations and
         current Severn warnings from the EA API (OGL, no key).
  sample replay the committed EA sample snapshot, labelled
         historical_replay (never live).
Publishes one combined river_observation per station/instant (flow +
level together where both exist) and flood_report per warning.
Also publishes one deliberately malformed message to dead_letter only
when --probe-malformed is passed (integration evidence, labelled).
"""
from __future__ import annotations
import argparse, json, os, sys
from datetime import datetime, timezone
from pathlib import Path

from common.events import DataMode, EventEnvelope
from ingestion.ea_realtime import (EARealtimeClient, SOURCE,
                                   reading_to_envelope, warning_to_envelope)
from ingestion.severn import EA_OGL_LICENCE, RIVER_NAME, SEVERN_STATIONS
from streaming.topics import (DEAD_LETTER, FLOOD_REPORTS,
                              RAINFALL_OBSERVATIONS, RIVER_OBSERVATIONS)
from workers.thresholds import THRESHOLDS_BY_EA_ID

ROOT = Path(__file__).resolve().parents[1]

def _producer(bootstrap):
    from confluent_kafka import Producer
    return Producer({"bootstrap.servers": bootstrap, "acks": "all",
                     "enable.idempotence": True})

def ensure_topics(bootstrap):
    """Create all pipeline topics explicitly.

    Auto-creation only creates topics that receive a message, so
    flood_reports would not exist on a quiet day with no Severn
    warnings; downstream consumers/smoke checks expect it present.
    """
    from confluent_kafka.admin import AdminClient, NewTopic
    admin = AdminClient({"bootstrap.servers": bootstrap})
    topics = [RIVER_OBSERVATIONS, RAINFALL_OBSERVATIONS,
              FLOOD_REPORTS, DEAD_LETTER]
    futures = admin.create_topics(
        [NewTopic(t, num_partitions=1, replication_factor=1)
         for t in topics])
    for topic, future in futures.items():
        try:
            future.result(timeout=30)
        except Exception as exc:  # already exists is fine
            if "already exists" not in str(exc).lower():
                raise RuntimeError(f"creating topic {topic}: {exc}") from exc

def _send(producer, topic, key, value):
    errors = []
    def cb(err, _msg):
        if err: errors.append(str(err))
    producer.produce(topic, key=key.encode(), value=value.encode(), callback=cb)
    producer.poll(0)
    return errors

def combined_envelope(station, readings, *, ingested_at, mode, source_url):
    flow = next((r for r in readings if r.parameter == "flow" and r.value is not None), None)
    level = next((r for r in readings if r.parameter == "level" and r.value is not None), None)
    if flow is None and level is None:
        return None
    observed = max(r.observed_at for r in (flow, level) if r)
    th = THRESHOLDS_BY_EA_ID.get(station.ea_realtime_id, {})
    payload = {
        "station_id": station.ea_realtime_id, "station_name": station.name,
        "river_name": RIVER_NAME, "latitude": station.latitude,
        "longitude": station.longitude, "is_tidal": station.tidal,
        "flow_m3s": flow.value if flow else None,
        "water_level_m": level.value if level else None,
        "datum": level.unit if level else None,
        "bankfull_flow_m3s": th.get("bankfull"),
        "qmed_flow_m3s": th.get("qmed"), "q05_flow_m3s": th.get("q05"),
        "quality_flag": "ok",
    }
    payload = {k: v for k, v in payload.items() if v is not None}
    return EventEnvelope(
        source=SOURCE,
        source_record_id=f"{station.ea_realtime_id}:{observed.isoformat()}",
        event_type="river_observation", observed_at=observed,
        ingested_at=max(ingested_at, observed), data_mode=mode,
        payload=payload,
        provenance=(f"{SOURCE} station {station.ea_realtime_id} latest readings"
                    + (" | historical replay; not live data"
                       if mode is DataMode.HISTORICAL_REPLAY else "")),
        source_url=source_url, licence_note=EA_OGL_LICENCE)

def sample_envelopes():
    data = json.loads((ROOT / "data/sample/ea_bewdley_latest_readings.json")
                      .read_text(encoding="utf-8"))
    station = next(s for s in SEVERN_STATIONS if s.ea_realtime_id == "2001")
    class R: pass
    readings = []
    for item in data["readings"]:
        r = R(); r.parameter = item["parameter"]; r.value = item["value"]
        r.unit = item["unit"]
        r.observed_at = datetime.fromisoformat(item["observed_at"])
        readings.append(r)
    env = combined_envelope(station, readings,
                            ingested_at=datetime.now(timezone.utc),
                            mode=DataMode.HISTORICAL_REPLAY,
                            source_url=data["source_url"])
    return ([env] if env else []), [], []

def live_envelopes():
    client = EARealtimeClient()
    now = datetime.now(timezone.utc)
    envelopes = []
    for station in SEVERN_STATIONS:
        readings, response = client.readings(station.ea_realtime_id, latest=True)
        env = combined_envelope(station, readings, ingested_at=now,
                                mode=DataMode.DELAYED,
                                source_url=response.url)
        if env: envelopes.append(env)
    # EA rain gauge 1413 (52.325619,-2.226643), nearest returned to
    # Bewdley within 15 km on 2026-12-20; 15-minute tipping-bucket mm.
    rain_readings, _ = client.readings("1413", latest=True)
    rainfall = []
    for r in rain_readings:
        if r.parameter == "rainfall" and r.value is not None:
            rainfall.append(reading_to_envelope(r, ingested_at=now))
    warnings, _ = client.warnings(river_or_sea_contains="Severn")
    reports = []
    for w in warnings:
        try: reports.append(warning_to_envelope(w, ingested_at=now))
        except ValueError: pass
    return envelopes, reports, rainfall

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["live", "sample"], default="live")
    ap.add_argument("--probe-malformed", action="store_true")
    ap.add_argument("--duplicate-first", action="store_true",
                    help="republish first event to prove consumer dedupe")
    args = ap.parse_args(argv)
    bootstrap = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    river, reports, rainfall = (sample_envelopes() if args.mode == "sample"
                                else live_envelopes())
    ensure_topics(bootstrap)
    producer = _producer(bootstrap)
    errors, sent = [], {}
    for env in river:
        errors += _send(producer, RIVER_OBSERVATIONS, env.payload["station_id"], env.to_json())
        sent[RIVER_OBSERVATIONS] = sent.get(RIVER_OBSERVATIONS, 0) + 1
    if args.duplicate_first and river:
        errors += _send(producer, RIVER_OBSERVATIONS,
                        river[0].payload["station_id"], river[0].to_json())
        sent[RIVER_OBSERVATIONS] += 1
    for env in rainfall:
        errors += _send(producer, RAINFALL_OBSERVATIONS,
                        env.payload.get("station_id", "rainfall"), env.to_json())
        sent[RAINFALL_OBSERVATIONS] = sent.get(RAINFALL_OBSERVATIONS, 0) + 1
    for env in reports:
        errors += _send(producer, FLOOD_REPORTS, env.source_record_id, env.to_json())
        sent[FLOOD_REPORTS] = sent.get(FLOOD_REPORTS, 0) + 1
    if args.probe_malformed:
        errors += _send(producer, RIVER_OBSERVATIONS, "probe",
                        '{"synthetic_probe": "malformed on purpose for dead-letter evidence"}')
        sent["malformed_probe"] = 1
    remaining = producer.flush(30)
    print(json.dumps({"mode": args.mode, "sent": sent,
                      "river_events": [e.event_id for e in river],
                      "report_events": [e.event_id for e in reports],
                      "rainfall_events": [e.event_id for e in rainfall],
                      "flush_remaining": remaining, "errors": errors}))
    return 0 if remaining == 0 and not errors else 1

if __name__ == "__main__":
    sys.exit(main())
