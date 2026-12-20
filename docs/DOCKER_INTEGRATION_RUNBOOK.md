# Docker / container integration runbook and results record

## Recorded run — 2026-12-20 (authoring VM, Podman sandbox)

- Machine: Ubuntu 24.04.5 LTS VM, 4 CPUs, 7.8 GiB RAM, mapped-root
  user namespace (`uid_map 0 131072 65536`), no `/dev/fuse`.
- Runtime: Podman 4.9.3, podman-compose 1.0.6, crun 1.14.1 with a
  `--no-new-keyring` wrapper (`keyctl` blocked), VFS storage under
  `~/podman-vfs`, cgroupfs manager. Setup script:
  `scripts/setup_sandbox_podman.sh`.
- Why not plain Docker/bridge networking: bridge netns creation is
  blocked (netavark/ioctl EPERM), pasta is rootless-only, overlay
  needs fuse-overlayfs. Host networking works, so
  `docker-compose.hostnet.yml` overrides networking/ports/memory
  limits (`mem_limit: "0"` because cgroup `memory.max` is absent;
  JVM heap caps still apply).
- Kafka deviation: Apache Kafka 3.9.0 OOMs in this sandbox
  (`OutOfMemoryError` in `NetworkReceive` controller/broker
  channels, heap 320m–1536m and standalone default heap all fail).
  Redpanda v24.2.7 provided the Kafka API on 127.0.0.1:19092.
  Main `docker-compose.yml` keeps Apache Kafka KRaft for normal
  Docker machines; exact Apache-broker verification is incomplete.
- Postgres deviation: repo `docker/postgres/Dockerfile` apt build
  fails in Buildah here (volume chown EPERM in mapped-root userns).
  Sandbox image `localhost/stream-flood-rag-kg_postgres:latest`
  (1.24 GB) = `postgis/postgis:16-3.4` + extracted
  `postgresql-16-pgvector` package files + baked init scripts.
  Exact repo Dockerfile build remains incomplete.
- App image: `localhost/stream-flood-rag-kg_dashboard:latest`
  (1.28 GB), built from repo `Dockerfile` with proxy CA mounted for
  pip in the sandbox. Python 3.12; Streamlit 1.68.0, pandas 2.3.3,
  dbt-postgres 1.11.0, neo4j driver 5.28.8 (resolved in image).
- Healthchecks report `unhealthy` in the sandbox because
  healthcheck exec (setns) is blocked; external probes below are
  the health evidence. Do not claim Compose health status from
  this run.

### Evidence table

| Step | Result | Evidence |
|---|---|---|
| Runtime install | Pass | Podman 4.9.3 + podman-compose 1.0.6 via Azure Ubuntu mirror (default mirror dead); Alpine host-network smoke passed |
| Stack up | Pass with deviations | Redpanda, Postgres, Neo4j, dashboard containers Up; ports 19092/5432/7474/7687/8501 listening |
| Dashboard health | Pass | `GET /_stcore/health` → `ok`; Neo4j HTTP 200 |
| Kafka topics | Pass | river_observations, rainfall_observations, flood_reports, dead_letter created; final message counts 7/1/0/1 |
| Ingestion (live EA) | Pass | `{"mode":"live","sent":{"river_observations":6,"rainfall_observations":1,"malformed_probe":1},"flush_remaining":0,"errors":[]}` — 5 stations + duplicate-first + rainfall gauge 1413 + labelled malformed probe; 0 Severn warnings |
| Consumer | Pass | migrations 001–007; first run `received 8, inserted 6, duplicates 1, dead_lettered 1`; after Kafka-volume fix + rerun `received 8, inserted 2, duplicates 5, dead_lettered 1` (unchanged EA readings deduped); Neo4j 112 nodes / 227 edges |
| Postgres extensions | Pass | postgis 3.4.3, vector 1.0.0, pgcrypto 1.3, pg_trgm 1.6; PostgreSQL 16.4 |
| Warehouse counts | Pass | bronze river 5, rainfall 1, reports 0, snapshots 5; silver stations 5, river 5, rainfall 1, thresholds 14; gold latest 5, feature-ready 5, daily 0 (no source water-day label; none guessed), evidence chunks 45 |
| Latest rows | Pass | Bewdley flow 112.14 m3/s level 1.801 m; Montford 80.086/3.024 (12:15 UTC rerun); Buildwas 111.693/2.271; Saxons Lode 0.0/2.132 as returned by EA; Haw Bridge flow null/2.859; mode `delayed`, datum `station_datum` |
| dbt build | Pass | `PASS=108 WARN=0 ERROR=0 SKIP=0 TOTAL=108` (6 incremental models, 7 views, 95 data tests) after fixes below |
| Neo4j | Pass | 112 nodes, 227 edges, APOC 5.26.35; sample `RiverStation-[:STATION_ON_RIVER]->River` |
| pgvector | Pass (lexical) | 45 corpus chunks loaded to `gold.evidence_chunks` vector(384) + HNSW; cosine query returned top-5. Hashing embedder, not semantic |
| Integration smoke/tests | Pass | `scripts/integration_smoke.py` failures []; env-gated `tests/integration` against live stack |
| Exact Docker/Apache/Postgres-Dockerfile | Incomplete | Not verified in this VM; see deviations above |

### Defects found and fixed during the run

1. Worker placeholders replaced with real `workers/ingestion.py` /
   `workers/consumer.py`; Compose worker + dbt services wired.
2. Dashboard wired to Postgres/Neo4j + Hybrid Graph-RAG box +
   offline-results section; stale unverified copy removed.
3. dbt schema-name macro, env-only `warehouse/profiles.yml`,
   bronze datum mapping, threshold-history compatibility view.
4. dbt incremental vs migration-owned columns: `on_schema_change:
   ignore`, deterministic surrogate IDs, model-computed
   geom/exceedance flags, migration 006 dropping generated
   expressions, station-snapshot unique index + dedupe, FK-ordering
   `depends_on` refs, and MERGE incremental strategy (delete+insert
   violated FKs on re-runs).
5. Migration 007 `gold.evidence_chunks` pgvector table + loader.
6. Rainfall ingestion path (EA gauge 1413) added; duplicate and
   malformed handling proven end to end.

### Claim supported

The full stack runs together and moves real EA data through
Kafka-API topics into Postgres/dbt/Neo4j/dashboard in the sandbox
with the deviations above. It does **not** yet support an exact
Docker Engine / bridge-network / Apache Kafka / repo-Postgres-
Dockerfile deployment claim. Acceptance audit: `../ACCEPTANCE.md`.
Demo instructions: `DEMO.md`.

## Normal Docker route (to close the remaining gap)

Follow `DEMO.md` Route A on a Docker-capable machine and record:
Docker/Compose versions, image sizes, `docker compose ps` health,
topic creation, ingestion/consumer JSON, dbt PASS count, smoke JSON,
dashboard screenshot/transcription, and teardown choice. Leave no
field as an unexamined pass.
