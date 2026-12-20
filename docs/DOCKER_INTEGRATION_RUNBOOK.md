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

## Infrastructure verification follow-up — 2026-12-20 (same VM)

The running Podman stack (Redpanda/Postgres/Neo4j/dashboard) was
kept up throughout, except the dashboard container was stopped
for the Kafka trials (pause is impossible: cgroup.freeze missing)
and restarted afterwards; dashboard health returned `ok`.

### Apache Kafka: root cause found, broker verified

- The NetworkReceive OOM was not heap sizing. strace of a native
  Kafka 3.9.0 run showed the controller-channel client reading
  the 4 bytes `muse` as the response length prefix
  (0x6d757365 = 1836413797), then trying to allocate that heap
  buffer (GC log: heap used 23 MB at OOM, Xmx 1g). Cause: the JVM
  connects via an IPv6/v4-mapped address and this sandbox
  intercepts such TCP connections with a banner beginning
  `muse: Other TCP connections is turned off ...` (reproduced
  with a plain Python dual-stack socket; IPv4 loopback is clean).
- Fix in-sandbox: `-Djava.net.preferIPv4Stack=true`
  (`KAFKA_OPTS`). With it, `apache/kafka:3.9.0` started under
  Podman host networking and produced/consumed a test message,
  both tuned (heap 64m/384m, dedupe buffer 4 MB, offsets/txn
  partitions 1, socket.request.max.bytes 1 MB) and main-Compose-
  like (heap 256m/768m, default buffers). It also started via
  podman-compose with `docker-compose.yml` +
  `docker-compose.hostnet.yml` + the new
  `docker-compose.apache-kafka.yml` (test project, ports remapped
  to 29092/29093 to avoid the running Redpanda; topic created,
  message produced and consumed, then torn down with volumes).
- Defect fixed in main Compose: `KAFKA_LOG_DIRS` was unset, so
  the image defaulted `log.dirs` to `/tmp/kafka-logs` and the
  `kafka_data:/var/lib/kafka/data` volume would have stayed
  empty. It is now set explicitly (deployment test covers it).
- Still unverified: Apache Kafka as part of the full stack run
  (the recorded end-to-end run used Redpanda) and on bridge
  networking.

### Postgres Dockerfile: base was broken everywhere, now fixed

- Existing sandbox image history confirms it is the alternative
  extracted-package image (COPY layers, no apt RUN), not a repo
  Dockerfile build.
- Exact `podman build -f docker/postgres/Dockerfile` still fails
  before the RUN step: Buildah cannot chown the base image
  VOLUME mountpoint in the mapped-root userns (EPERM), with both
  default and `--isolation=chroot`.
- Executing the exact apt RUN in a chroot of the mounted
  `postgis/postgis:16-3.4` rootfs showed it now fails on any
  machine: PGDG removed `bullseye-pgdg` (404, "does not have a
  Release file", apt exit 100); the upstream 16-3.4 tag is still
  the 2024 bullseye image (same digest as local).
- `docker/postgres/Dockerfile` base bumped to
  `postgis/postgis:16-3.7` (Debian trixie, PostgreSQL 16.16,
  PostGIS 3.7.0). The exact apt RUN then succeeded in the chroot
  equivalent (`postgresql-16-pgvector 1.0.0-1.pgdg13+1`), init
  scripts were copied, the image committed as
  `localhost/stream-flood-rag-kg_postgres:repo-test`, and a
  throwaway container on port 15432 initialised with extensions
  postgis 3.7.0 / postgis_topology 3.7.0 / vector 1.0.0; vector
  distance and `ST_MakePoint` queries returned correctly.
  Test container/volume were removed; the running stack still
  uses the older sandbox image (PostgreSQL 16.4 / PostGIS 3.4.3),
  so recorded stack results are unchanged. A fresh Docker build
  will now produce 16.16 / 3.7.0 — docs that quote versions must
  say which image they describe.
- Exact `docker build` / `podman build` of the file remains
  unverified (sandbox setns/volume-chown limits below).

### Docker Engine: daemon runs, containers and bridge blocked

- Installed from the Azure Ubuntu mirror: Docker 29.1.3,
  containerd 2.2.1, runc 1.3.4, Compose 2.40.3, buildx 0.30.1
  (services not auto-started; policy-rc.d). Also OpenJDK 21 and
  strace for the Kafka diagnosis. Dockerd was stopped and its
  data root removed afterwards.
- `dockerd --storage-driver=vfs --iptables=false --bridge=none`
  starts; `docker version`/`docker info` answer; images load
  (`podman save | docker load` for alpine and postgis:16-3.7);
  a COPY-only legacy-builder `docker build` succeeds.
- Container run fails in every mode tried: host networking
  (`failed to set into network namespace ... operation not
  permitted` creating the netlink handle), none/privileged/
  userns=host (runc `join container mntns: setns: operation not
  permitted`), crun runtime (crun 1.14: `unknown version
  specified` for containerd 2.2's OCI spec).
- Bridge networking fails: daemon with default bridge exits
  (`Failed to create bridge docker0 via netlink: operation not
  permitted`); `docker network create` likewise EPERM.
- Repo Postgres Dockerfile via Docker: legacy builder
  `--network=host` fails at RUN sandbox creation (netlink
  setns EPERM), `--network=none` and buildx `--network=host`
  fail at runc mntns setns EPERM.
- `docker compose -f docker-compose.yml config -q` passes and
  `--services` lists postgres/kafka/neo4j/dashboard (workers are
  profile-gated). The hostnet override combination is rejected
  by Docker Compose (`network_mode` + `networks` mutually
  exclusive); it remains a podman-compose-only sandbox route
  (`!reset` would fix Compose but breaks podman-compose 1.0.6).

### Remaining gap after this follow-up

Exact Docker Engine container run, bridge networking, and an
exact `docker build` of `docker/postgres/Dockerfile` still need
a normal Docker machine (Route A below). Apache Kafka itself is
no longer a blocker in this VM.


## Apache Kafka end-to-end stack run — 2026-12-20 (same VM)

The Redpanda container was replaced in the running stack by
`apache/kafka:3.9.0` via `docker-compose.apache-kafka.yml`
(host networking, heap 64m/384m, own `kafka_apache_data` volume).
Live EA ingestion (with `--probe-malformed --duplicate-first`)
sent river 6 / rainfall 1 / malformed probe 1; the consumer
received 8, inserted 5, duplicates 2, dead-lettered 1, Neo4j
112 nodes / 227 edges. A defect was fixed on the way: ingestion
now creates all four topics explicitly (`ensure_topics`), because
auto-creation never creates `flood_reports` on a quiet day.
`scripts/integration_smoke.py` then returned failures [] with
topic watermarks river 17 / rainfall 3 / flood_reports 0 /
dead_letter 1, and the 4 live-stack integration tests passed.
dbt build was re-run against the warehouse. The dashboard
container was recreated with current code mounted (image rebuild
in the sandbox fails at pip TLS through the egress proxy;
normal-machine builds use the repo Dockerfile) and
`PREDICTION_SERVING_SOURCE=ea_realtime`; health `ok`.
Stack left running: Apache Kafka, Postgres, Neo4j, dashboard.
