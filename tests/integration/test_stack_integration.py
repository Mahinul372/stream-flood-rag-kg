"""Env-gated live-stack integration tests (unittest + pytest runnable).

Run only against a running Compose stack, e.g. inside the app image:
  SEVERN_INTEGRATION=1 POSTGRES_PASSWORD=... NEO4J_PASSWORD=... \
  KAFKA_BOOTSTRAP_SERVERS=127.0.0.1:19092 \
  python3 -m unittest tests.integration.test_stack_integration -v
Skipped (not passed) when the stack is not configured.
"""
import os
import unittest
import urllib.request


@unittest.skipUnless(os.environ.get("SEVERN_INTEGRATION") == "1",
                     "SEVERN_INTEGRATION=1 not set; live stack not configured")
class StackIntegrationTests(unittest.TestCase):
    def test_dashboard_health(self):
        url = os.environ.get("DASHBOARD_URL",
                             "http://127.0.0.1:8501/_stcore/health")
        with urllib.request.urlopen(url, timeout=10) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(r.read().decode().strip(), "ok")

    def test_postgres_extensions_and_bronze(self):
        import psycopg
        conn = psycopg.connect(
            host=os.environ.get("POSTGRES_HOST", "localhost"),
            port=int(os.environ.get("POSTGRES_PORT", "5432")),
            dbname=os.environ.get("POSTGRES_DB", "flood_rag"),
            user=os.environ.get("POSTGRES_USER", "flood_rag"),
            password=os.environ["POSTGRES_PASSWORD"])
        ext = {r[0] for r in conn.execute(
            "SELECT extname FROM pg_extension").fetchall()}
        self.assertTrue({"postgis", "vector"} <= ext)
        n = conn.execute(
            "SELECT count(*) FROM bronze.river_observations_raw").fetchone()[0]
        self.assertGreaterEqual(n, 1)
        latest = conn.execute(
            "SELECT count(*) FROM gold.station_latest_observation").fetchone()[0]
        self.assertGreaterEqual(latest, 1)
        conn.close()

    def test_neo4j_graph_counts(self):
        from neo4j import GraphDatabase
        driver = GraphDatabase.driver(
            os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
            auth=(os.environ.get("NEO4J_USER", "neo4j"),
                  os.environ["NEO4J_PASSWORD"]))
        with driver.session() as s:
            self.assertGreaterEqual(
                s.run("MATCH (n) RETURN count(n) AS c").single()["c"], 112)
            self.assertGreaterEqual(
                s.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"],
                227)
        driver.close()

    def test_kafka_topics(self):
        from confluent_kafka.admin import AdminClient
        admin = AdminClient({"bootstrap.servers":
            os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")})
        topics = set(admin.list_topics(timeout=15).topics)
        self.assertTrue({"river_observations", "rainfall_observations",
                         "flood_reports", "dead_letter"} <= topics)


if __name__ == "__main__":
    unittest.main()
