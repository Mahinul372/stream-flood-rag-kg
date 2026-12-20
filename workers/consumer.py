"""Consumer worker: Kafka -> Postgres bronze (+ station snapshots),
dead-letter topic for malformed/duplicate handling evidence, and
Neo4j seed-graph load. Applies warehouse migrations idempotently.
Dedupe is by deterministic event_id stored as bronze source_record_id
(unique index), so redelivery is a counted duplicate, never a second row.
"""
from __future__ import annotations
import argparse, hashlib, json, os, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from common.events import EventEnvelope
from streaming.topics import DEAD_LETTER, FLOOD_REPORTS, RAINFALL_OBSERVATIONS, RIVER_OBSERVATIONS
from workers.thresholds import NRFA_ACKNOWLEDGEMENT, THRESHOLDS_BY_EA_ID

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ID = "ea_flood_monitoring_realtime"

def pg_conn():
    import psycopg
    return psycopg.connect(
        host=os.environ.get("POSTGRES_HOST", "localhost"),
        port=int(os.environ.get("POSTGRES_PORT", "5432")),
        dbname=os.environ.get("POSTGRES_DB", "flood_rag"),
        user=os.environ.get("POSTGRES_USER", "flood_rag"),
        password=os.environ["POSTGRES_PASSWORD"], autocommit=True)

def apply_migrations(conn):
    applied = []
    for path in sorted((ROOT / "warehouse/migrations").glob("0*.sql")):
        conn.execute(path.read_text(encoding="utf-8"))
        applied.append(path.name)
    return applied

def ensure_source(conn):
    conn.execute(
        """INSERT INTO bronze.sources(source_id,source_name,publisher,source_type,
           homepage_url,licence_status,attribution_text,access_gate_status,access_notes)
           VALUES(%s,%s,'Environment Agency','river_observation',
           'https://environment.data.gov.uk/flood-monitoring','open_with_attribution',
           'this uses Environment Agency flood and river level data from the real-time data API (Beta)',
           'not_required','OGL; no key. NRFA derived thresholds: '||%s)
           ON CONFLICT(source_id) DO NOTHING""",
        (SOURCE_ID, "EA real-time flood monitoring", NRFA_ACKNOWLEDGEMENT))

def _hash(text): return hashlib.sha256(text.encode()).hexdigest()

def load_river(conn, env: EventEnvelope, topic, partition, offset):
    p = env.payload
    # station snapshot first (silver.stations FK via dbt)
    th = THRESHOLDS_BY_EA_ID.get(p["station_id"], {})
    snap = {"station_id": p["station_id"], "station_name": p.get("station_name"),
            "latitude": p.get("latitude"), "longitude": p.get("longitude"),
            "thresholds_m3s": th, "threshold_source": NRFA_ACKNOWLEDGEMENT}
    conn.execute(
        """INSERT INTO bronze.station_snapshots_raw(source_id,source_record_id,raw_payload,
           payload_hash,station_id_raw,station_name_raw,river_name_raw,latitude_raw,
           longitude_raw,is_tidal_raw,bankfull_flow_raw,qmed_flow_raw,q05_flow_raw,
           snapshot_at_raw,source_observed_at,ingested_at,ingestion_mode,processing_status)
           VALUES(%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'accepted')
           ON CONFLICT DO NOTHING""",
        (SOURCE_ID, f"station:{p['station_id']}:{env.observed_at.date().isoformat()}",
         json.dumps(snap), _hash(json.dumps(snap, sort_keys=True)),
         p["station_id"], p.get("station_name"), p.get("river_name"),
         str(p["latitude"]) if p.get("latitude") is not None else None,
         str(p["longitude"]) if p.get("longitude") is not None else None,
         str(p.get("is_tidal", False)).lower(),
         str(th["bankfull"]) if th.get("bankfull") else None,
         str(th["qmed"]) if th.get("qmed") else None,
         str(th["q05"]) if th.get("q05") else None,
         env.observed_at.isoformat(), env.observed_at, env.ingested_at,
         env.data_mode.value))
    cur = conn.execute(
        """INSERT INTO bronze.river_observations_raw(source_id,source_record_id,raw_payload,
           payload_hash,station_id_raw,station_name_raw,river_name_raw,flow_raw,
           water_level_raw,datum_raw,observed_at_raw,source_observed_at,source_published_at,
           ingested_at,ingestion_mode,kafka_topic,kafka_partition,kafka_offset,processing_status)
           VALUES(%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'accepted')
           ON CONFLICT DO NOTHING""",
        (SOURCE_ID, env.event_id, env.to_json(), _hash(env.to_json()),
         p["station_id"], p.get("station_name"), p.get("river_name"),
         str(p["flow_m3s"]) if p.get("flow_m3s") is not None else None,
         str(p["water_level_m"]) if p.get("water_level_m") is not None else None,
         p.get("datum"), env.observed_at.isoformat(), env.observed_at,
         env.published_at, env.ingested_at, env.data_mode.value,
         topic, partition, offset))
    return cur.rowcount

def load_report(conn, env: EventEnvelope):
    p = env.payload
    cur = conn.execute(
        """INSERT INTO bronze.flood_reports_raw(source_id,source_record_id,raw_payload,
           payload_hash,title_raw,source_org_raw,canonical_url_raw,original_url_raw,
           flood_area_id_raw,warning_severity_raw,published_at_raw,source_published_at,
           ingested_at,ingestion_mode,processing_status)
           VALUES(%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'accepted')
           ON CONFLICT DO NOTHING""",
        (SOURCE_ID, env.event_id, env.to_json(), _hash(env.to_json()),
         p.get("title"), p.get("source_organization"), p.get("canonical_url"),
         p.get("original_url"), p.get("flood_area_id"), p.get("severity"),
         p.get("published_at"), env.published_at, env.ingested_at,
         env.data_mode.value))
    return cur.rowcount

def load_rainfall(conn, env: EventEnvelope):
    p = env.payload
    period_end = env.observed_at
    period_start = period_end - timedelta(
        hours=float(p.get("accumulation_period_hours", 0.25)))
    cur = conn.execute(
        """INSERT INTO bronze.rainfall_raw(source_id,source_record_id,raw_payload,
           payload_hash,source_kind_raw,gauge_id_raw,product_short_name_raw,run_raw,
           period_start_raw,period_end_raw,accumulation_mm_raw,source_observed_at,
           source_available_at,ingested_at,ingestion_mode,processing_status)
           VALUES(%s,%s,%s::jsonb,%s,'ea_rain_gauge',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'accepted')
           ON CONFLICT DO NOTHING""",
        (SOURCE_ID, env.event_id, env.to_json(), _hash(env.to_json()),
         p.get("station_id"), p.get("product"), p.get("run"),
         period_start.isoformat(), period_end.isoformat(),
         str(p["value"]), env.observed_at, env.ingested_at,
         env.ingested_at, env.data_mode.value))
    return cur.rowcount

def load_graph():
    """MERGE seed graph into Neo4j; returns node/edge counts."""
    from neo4j import GraphDatabase
    from knowledge_graph.cypher import constraint_statements
    from knowledge_graph.seed import load_seed
    seed = load_seed()
    uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    driver = GraphDatabase.driver(uri, auth=(
        os.environ.get("NEO4J_USER", "neo4j"), os.environ["NEO4J_PASSWORD"]))
    id_props = {}
    with driver.session() as s:
        for stmt in constraint_statements():
            s.run(stmt)
        for node in seed["nodes"]:
            label, props = node["label"], dict(node["properties"])
            # identity property = first *_id-ish key present
            id_prop = next((k for k in props if k.endswith("_id")), None)
            if id_prop is None:
                id_prop = "key"; props["key"] = node["key"]
            id_props[node["key"]] = (label, id_prop, props[id_prop])
            s.run(f"MERGE (n:{label} {{{id_prop}: $id}}) SET n += $props",
                  id=props[id_prop], props=props)
        for edge in seed["edges"]:
            sl, sp, sv = id_props[edge["start_key"]]
            el, ep, ev = id_props[edge["end_key"]]
            props = dict(edge.get("properties", {}))
            prov = edge.get("provenance", {})
            props.update({f"provenance_{k}": v for k, v in prov.items()
                          if isinstance(v, (str, int, float, bool))})
            s.run(f"MATCH (a:{sl} {{{sp}: $sv}}) MATCH (b:{el} {{{ep}: $ev}}) "
                  f"MERGE (a)-[r:{edge['rel_type']}]->(b) SET r += $props",
                  sv=sv, ev=ev, props=props)
        nodes = s.run("MATCH (n) RETURN count(n) AS c").single()["c"]
        edges = s.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
    driver.close()
    return {"neo4j_nodes": nodes, "neo4j_edges": edges}

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-messages", type=int, default=50)
    ap.add_argument("--idle-seconds", type=float, default=15)
    ap.add_argument("--group", default="severn-warehouse-consumer")
    ap.add_argument("--skip-graph", action="store_true")
    args = ap.parse_args(argv)
    from confluent_kafka import Consumer, Producer
    bootstrap = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    conn = pg_conn()
    migrations = apply_migrations(conn)
    ensure_source(conn)
    consumer = Consumer({"bootstrap.servers": bootstrap, "group.id": args.group,
                         "auto.offset.reset": "earliest",
                         "enable.auto.commit": False})
    consumer.subscribe([RIVER_OBSERVATIONS, RAINFALL_OBSERVATIONS, FLOOD_REPORTS])
    dlq = Producer({"bootstrap.servers": bootstrap})
    counts = {"received": 0, "inserted": 0, "duplicates": 0, "dead_lettered": 0}
    deadline = time.time() + args.idle_seconds
    while counts["received"] < args.max_messages and time.time() < deadline:
        msg = consumer.poll(1.0)
        if msg is None: continue
        if msg.error(): continue
        counts["received"] += 1
        deadline = time.time() + args.idle_seconds
        raw = msg.value().decode("utf-8", "replace")
        try:
            env = EventEnvelope.from_json(raw)
            if env.event_type == "river_observation":
                n = load_river(conn, env, msg.topic(), msg.partition(), msg.offset())
            elif env.event_type == "flood_report":
                n = load_report(conn, env)
            elif env.event_type == "rainfall_observation":
                n = load_rainfall(conn, env)
            else:
                raise ValueError(f"unknown event_type {env.event_type}")
            counts["inserted" if n else "duplicates"] += 1
        except Exception as exc:  # malformed -> dead letter, raw preserved
            dlq.produce(DEAD_LETTER, key=(msg.key() or b""),
                        value=json.dumps({"original_topic": msg.topic(),
                                          "reason": str(exc)[:500],
                                          "raw": raw[:2000]}).encode())
            dlq.poll(0); counts["dead_lettered"] += 1
        consumer.commit(msg)
    dlq.flush(10); consumer.close()
    result = {"migrations": migrations, "counts": counts}
    if not args.skip_graph:
        result.update(load_graph())
    print(json.dumps(result))
    return 0

if __name__ == "__main__":
    sys.exit(main())
