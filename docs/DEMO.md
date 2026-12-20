# Reproducible demo — River Severn flood intelligence

Two routes are documented. Route A is the normal deployment route.
Route B is the restricted authoring-VM route that produced the
2026-12-20 evidence; its deviations are labelled, not hidden.

## Route A — Docker Compose (normal machine)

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
  `duplicates` 1, `dead_lettered` 1, `neo4j_nodes` 112,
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

## Route B — authoring VM sandbox (Podman, host networking)

This VM blocks bridge network namespaces and `keyctl` and has no
`/dev/fuse`. The evidence run used Podman + podman-compose, host
networking, a sandbox-equivalent Postgres image (Buildah volume
chown fails in the mapped-root user namespace), and Apache Kafka
3.9.0 with the sandbox IPv4-stack override
(`docker-compose.apache-kafka.yml`; the earlier apparent OOM was
sandbox IPv6 TCP interception). The main `docker-compose.yml`
keeps bridge networking for normal Docker machines.

```bash
sh scripts/setup_sandbox_podman.sh
cp .env.example .env   # fill local secrets; never commit .env
podman-compose -f docker-compose.yml -f docker-compose.hostnet.yml \
  -f docker-compose.apache-kafka.yml \
  up -d kafka postgres neo4j dashboard
COMPOSE_PROFILES=workers podman-compose \
  -f docker-compose.yml -f docker-compose.hostnet.yml \
  run --rm --no-deps ingestion \
  python3 -m workers.ingestion --mode live --probe-malformed --duplicate-first
COMPOSE_PROFILES=workers podman-compose \
  -f docker-compose.yml -f docker-compose.hostnet.yml \
  run --rm --no-deps consumer python3 -m workers.consumer
COMPOSE_PROFILES=workers podman-compose \
  -f docker-compose.yml -f docker-compose.hostnet.yml \
  run --rm --no-deps dbt \
  dbt build --project-dir warehouse --profiles-dir warehouse
```

In this sandbox the ingestion container also needs the egress-proxy
CA at `sandbox-ca.pem` (gitignored) and current proxy variables in
the local `.env`; see `docker-compose.hostnet.yml`. Container
healthchecks report `unhealthy` in the sandbox because healthcheck
exec is blocked there; external probes (dashboard `/_stcore/health`,
Neo4j HTTP 200, `scripts/integration_smoke.py`) are the evidence.

## What the demo does not claim

- Live prediction uses a logistic artifact trained on
  train+validation; it is not an operational flood warning, and
  thresholds do not transfer to unseen stations without local
  validation.
- RAG vector retrieval defaults to sparse BM25 (best hybrid
  accuracy); semantic MiniLM embeddings are integrated and the
  pgvector index is semantic, with honestly worse hybrid accuracy
  (0.900 vs 0.950) on the 40-question benchmark.
- Raw NRFA data is never in Git or an image; only derived thresholds
  with citation are published. Data from the UK National River Flow
  Archive.
- EA data is Open Government Licence; this uses Environment Agency
  flood and river level data from the real-time data API (Beta).
