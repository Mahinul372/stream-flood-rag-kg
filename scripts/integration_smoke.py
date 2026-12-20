#!/usr/bin/env python3
"""Live-stack integration smoke: prints a JSON evidence table.

Checks dashboard health, PostgreSQL extensions + bronze/silver/gold
counts + pgvector evidence rows, Neo4j node/edge counts + APOC, and
Kafka topics with high-watermark offsets. Exit 1 if any check fails.
Credentials come from the environment only.
"""
from __future__ import annotations
import json, os, sys, urllib.request

RESULT = {"checks": {}, "failures": []}


def check(name, ok, detail):
    RESULT["checks"][name] = {"ok": bool(ok), "detail": detail}
    if not ok:
        RESULT["failures"].append(name)


def main() -> int:
    url = os.environ.get("DASHBOARD_URL", "http://127.0.0.1:8501/_stcore/health")
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            body = r.read().decode().strip()
        check("dashboard_health", r.status == 200 and body == "ok",
              {"status": r.status, "body": body})
    except Exception as exc:
        check("dashboard_health", False, str(exc))

    try:
        import psycopg
        conn = psycopg.connect(
            host=os.environ.get("POSTGRES_HOST", "localhost"),
            port=int(os.environ.get("POSTGRES_PORT", "5432")),
            dbname=os.environ.get("POSTGRES_DB", "flood_rag"),
            user=os.environ.get("POSTGRES_USER", "flood_rag"),
            password=os.environ["POSTGRES_PASSWORD"])
        ext = {r[0]: r[1] for r in conn.execute(
            "SELECT extname,extversion FROM pg_extension").fetchall()}
        check("postgres_extensions",
              {"postgis", "vector", "pgcrypto", "pg_trgm"} <= set(ext), ext)
        counts = {}
        for label, table in [
                ("bronze_river", "bronze.river_observations_raw"),
                ("bronze_rainfall", "bronze.rainfall_raw"),
                ("bronze_reports", "bronze.flood_reports_raw"),
                ("bronze_snapshots", "bronze.station_snapshots_raw"),
                ("silver_stations", "silver.stations"),
                ("silver_river", "silver.river_observations"),
                ("silver_rainfall", "silver.rainfall_observations"),
                ("silver_thresholds", "silver.threshold_history"),
                ("gold_latest", "gold.station_latest_observation"),
                ("gold_daily", "gold.station_daily_summary"),
                ("gold_feature_ready", "gold.feature_ready_station_observations"),
                ("gold_evidence_chunks", "gold.evidence_chunks")]:
            counts[label] = conn.execute(
                f"SELECT count(*) FROM {table}").fetchone()[0]
        check("postgres_counts", counts["bronze_river"] >= 1
              and counts["silver_stations"] >= 1
              and counts["silver_river"] >= 1
              and counts["gold_latest"] >= 1, counts)
        latest = conn.execute(
            """SELECT station_id,station_name,flow_m3s,water_level_m,datum,
                      observed_at,ingestion_mode
               FROM gold.station_latest_observation ORDER BY station_id"""
        ).fetchall()
        check("gold_latest_rows", len(latest) >= 1,
              [{"station_id": r[0], "station_name": r[1],
                "flow_m3s": float(r[2]) if r[2] is not None else None,
                "water_level_m": float(r[3]) if r[3] is not None else None,
                "datum": r[4], "observed_at": str(r[5]), "mode": r[6]}
               for r in latest])
        conn.close()
    except Exception as exc:
        check("postgres", False, str(exc))

    try:
        from neo4j import GraphDatabase
        driver = GraphDatabase.driver(
            os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
            auth=(os.environ.get("NEO4J_USER", "neo4j"),
                  os.environ["NEO4J_PASSWORD"]))
        with driver.session() as s:
            nodes = s.run("MATCH (n) RETURN count(n) AS c").single()["c"]
            edges = s.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
            sample = s.run(
                """MATCH (a)-[r]->(b) RETURN labels(a)[0] AS a,type(r) AS rel,
                          labels(b)[0] AS b LIMIT 3""").data()
            try:
                apoc = s.run("RETURN apoc.version() AS v").single()["v"]
            except Exception as exc:
                apoc = f"unavailable: {exc}"
        driver.close()
        check("neo4j_graph", nodes >= 112 and edges >= 227,
              {"nodes": nodes, "edges": edges, "apoc": apoc, "sample": sample})
    except Exception as exc:
        check("neo4j_graph", False, str(exc))

    try:
        from confluent_kafka import Consumer, TopicPartition
        from confluent_kafka.admin import AdminClient
        bootstrap = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
        admin = AdminClient({"bootstrap.servers": bootstrap})
        metadata = admin.list_topics(timeout=15)
        topics = sorted(metadata.topics)
        consumer = Consumer({"bootstrap.servers": bootstrap,
                             "group.id": "integration-smoke",
                             "enable.auto.commit": False})
        watermarks = {}
        for topic in ("river_observations", "rainfall_observations",
                      "flood_reports", "dead_letter"):
            partitions = sorted(metadata.topics[topic].partitions) \
                if topic in metadata.topics else [0]
            total_high = 0
            for partition in partitions:
                lo, hi = consumer.get_watermark_offsets(
                    TopicPartition(topic, partition), timeout=15,
                    cached=False)
                total_high += max(hi - lo, 0)
            watermarks[topic] = {"partitions": partitions,
                                 "messages": total_high}
        consumer.close()
        check("kafka_topics", {"river_observations", "rainfall_observations",
              "flood_reports", "dead_letter"} <= set(topics),
              {"topics": topics, "watermarks": watermarks})
    except Exception as exc:
        check("kafka_topics", False, str(exc))

    print(json.dumps(RESULT, indent=2, default=str))
    return 1 if RESULT["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
