# Acceptance-criteria audit — 2026-12-20

Verdict rule (Mahi): the project is only "done" when the whole
project meets the original completion bar. On that rule the project
is **not done yet**: every gap that could be closed in the authoring
VM has been closed (Apache Kafka end-to-end, live prediction
serving, semantic embeddings, 8/8 RAG refusal), but exact Docker
Engine container/bridge execution is blocked by the sandbox itself
(setns/netlink EPERM) and still needs a normal Docker machine.
IMERG is an optional ablation under the Severn adaptation and is
not part of the completion bar (see below).

| Criterion | Verdict | Evidence |
|---|---|---|
| Working end-to-end app | Passed (sandbox deviations) | EA live ingestion → Apache Kafka 3.9.0 topics → consumer → Postgres bronze/silver/gold via dbt → Neo4j graph → dashboard health/data + live prediction panel, 2026-12-20; `docs/DOCKER_INTEGRATION_RUNBOOK.md` |
| Verified data audit | Passed | `DATA_AUDIT.md`, `data_source_inventory.csv`; EA OGL, NRFA derived-only, 64 exact River Severn flood areas |
| Kafka pipeline | Passed (Apache broker, sandbox networking) | Apache Kafka 3.9.0 KRaft in the stack (host networking + IPv4-stack override; root cause of the earlier "OOM" was sandbox IPv6 TCP interception, not heap). Ingestion sent river 6/rainfall 1/malformed probe 1; consumer received 8, inserted 5, duplicates 2, dead-lettered 1; topics river 17/rainfall 3/flood_reports 0/dead_letter 1 messages at smoke; integration smoke failures [] |
| PostgreSQL/PostGIS warehouse + dbt tests | Passed | PostgreSQL 16.4, PostGIS 3.4.3, pgvector 1.0.0 in the recorded stack; migrations 001–007; dbt `PASS=108 WARN=0 ERROR=0`. Repo Dockerfile base was broken everywhere (PGDG dropped bullseye) and is fixed to `postgis/postgis:16-3.7`; exact apt RUN verified in chroot (PostgreSQL 16.16/PostGIS 3.7.0/pgvector 1.0.0), exact image build still sandbox-blocked |
| Neo4j graph | Passed | Neo4j 5.26.35 + APOC 5.26.35; 112 nodes / 227 edges loaded by consumer MERGE |
| Evaluated prediction + live serving | Passed | Offline: 51,138 rows; primary test AP GB 0.987 / logistic 0.960 / persistence 0.812; calibration, event-blocked, station-held-out. Serving: JSON logistic artifact `severn-primary-logistic-1.0.0` (train+validation refit, validation-selected threshold/Platt), EA real-time feature builder with availability timestamps + leakage guard, dashboard probability/threshold/version/freshness, insufficient-data state (Haw Bridge level-only, stale Hydrology, empty warehouse daily summary). Bewdley example 2026-12-20: calibrated probability 1.67e-9 vs threshold 0.3727 |
| Four RAG configurations + Hybrid Graph-RAG interface | Passed | 40-question benchmark, refusal 8/8 in every config and both vector models. BM25 accuracy vector 0.650, +SQL 0.750, +graph 0.850, full hybrid 0.950. Semantic MiniLM (fastembed ONNX, 384-d) integrated and pgvector index rebuilt semantic (45/45 chunks); semantic accuracy 0.625/0.775/0.800/0.900 — honestly worse in hybrid, so BM25 stays default |
| Streamlit dashboard | Passed | Health `ok`; reads Postgres + Neo4j; RAG box; live prediction panel; headless smoke 16/16 |
| Docker Compose deployment | Incomplete (sandbox-blocked) | Compose stack runs via Podman/podman-compose + host-network override; main Compose validates with Docker Compose 2.40.3 `config -q`; Docker Engine 29.1.3 daemon runs in the VM but container start fails setns EPERM and bridge creation fails netlink EPERM. Exact Docker container/bridge run + exact Postgres Dockerfile `docker build` need a normal Docker machine |
| Unit/integration tests | Passed | 228 unit tests + 26 subtests; validators; dashboard smoke; integration smoke failures []; 4 live-stack integration tests OK |
| Evaluation report | Passed | `REPORT.md`, `results/prediction/`, `results/rag/` with negative findings preserved |
| Architecture diagram | Passed | `docs/architecture.svg`, embedded in `README.md`; Mermaid in `docs/ARCHITECTURE.md` |
| Comprehensive README | Passed | Question/data/status/results, architecture, ports, demo, tests, troubleshooting, licence, honest verification status |
| Reproducible demo instructions | Passed | `docs/DEMO.md` with expected outputs for Docker and sandbox routes |

## Remaining incomplete items

1. Exact Docker Engine container run + bridge networking + exact
   `docker build` of `docker/postgres/Dockerfile` on a normal Docker
   machine. This is the only completion-bar item left; everything
   else above is verified. External resource needed: any ordinary
   Docker host (Mahi's PC or a cloud VM) running `docs/DEMO.md`
   Route A and recording the runbook template.
2. IMERG rainfall validation — optional ablation only under the
   Severn adaptation (EA gauges + NRFA catchment rainfall are the
   primary sources, `DATA_AUDIT.md` §1.5/§5/§9); not required by
   the completion bar. No Earthdata credentials exist in the VM and
   none were invented; closing it needs Mahi's Earthdata access
   outside the repo.
