# Reproducible demo — River Severn flood intelligence

## Docker Compose

Prerequisites: Docker Engine + Compose v2, about 4 GB free RAM,
ports 5432, 7474, 7687, 8501 and 9092 free on 127.0.0.1.

```bash
cp .env.example .env
# Edit .env: set POSTGRES_PASSWORD and NEO4J_PASSWORD to local-only
# values. Never commit .env.
docker compose build
docker compose up -d
docker compose ps
```

Create the Kafka topics (single-node demo partitions):

```bash
for t in river_observations rainfall_observations flood_reports dead_letter; do
  docker compose exec kafka /opt/kafka/bin/kafka-topics.sh \
    --bootstrap-server localhost:9092 --create --if-not-exists \
    --topic "$t" --partitions 1 --replication-factor 1
done
```

Run the bounded live EA ingestion worker, then the consumer. The
optional flags prove duplicate handling and dead-letter routing with
one clearly labelled malformed probe:

```bash
docker compose --profile workers run --rm ingestion \
  python -m workers.ingestion --mode live --probe-malformed --duplicate-first
docker compose --profile workers run --rm consumer \
  python -m workers.consumer
docker compose --profile workers run --rm dbt \
  dbt build --project-dir warehouse --profiles-dir warehouse
```

Expected shape (counts vary with EA availability and current
warnings; on 2026-12-20 there were no Severn warnings):

- ingestion JSON: `river_observations` 6 (5 stations + 1 duplicate),
  `rainfall_observations` 1, `malformed_probe` 1, `flush_remaining` 0.
- consumer JSON: migrations 001–007, `received` 8, `inserted` 6,
  `duplicates` 1, `dead_lettered` 1 (first run; reruns insert fewer as duplicates grow), `neo4j_nodes` 112,
  `neo4j_edges` 227.
- dbt: `PASS=108 WARN=0 ERROR=0 SKIP=0 TOTAL=108`.

Load the pgvector evidence index and run the evidence smoke:

```bash
docker compose --profile workers run --rm \
  -e POSTGRES_HOST=postgres consumer \
  python scripts/load_pgvector_evidence.py
docker compose --profile workers run --rm \
  -e POSTGRES_HOST=postgres -e NEO4J_URI=bolt://neo4j:7687 \
  -e KAFKA_BOOTSTRAP_SERVERS=kafka:9092 \
  -e DASHBOARD_URL=http://dashboard:8501/_stcore/health \
  consumer python scripts/integration_smoke.py
```

Expected: 45 evidence chunks loaded; smoke JSON has
`"failures": []`, dashboard health `ok`, PostGIS/pgvector extensions,
5 silver stations/river rows, 14 threshold-history rows, 112 Neo4j
nodes / 227 edges, and Kafka message counts river 7, rainfall 1,
flood_reports 0, dead_letter 1 for the run above.

Open <http://127.0.0.1:8501/>. The station table reads
`gold.station_latest_observation`; graph relationships read Neo4j;
the offline-results section is labelled offline, and the live
prediction panel serves a calibrated probability (or an explicit
insufficient-data state) from the JSON logistic artifact. Try the Hybrid Graph-RAG box with:

> Which station is upstream of Bewdley?

A cited extractive answer or an explicit insufficient-evidence
refusal is correct behaviour; an uncited answer is a defect.

Sample replay instead of live EA fetch (labelled
`historical_replay`, never live):

```bash
docker compose --profile workers run --rm ingestion \
  python -m workers.ingestion --mode sample
docker compose --profile workers run --rm consumer \
  python -m workers.consumer
```

Teardown:

```bash
docker compose down        # keep volumes
docker compose down -v     # destroys Kafka/Postgres/Neo4j volumes
```
