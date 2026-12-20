# Acceptance-criteria audit — 2026-12-20

Verdict rule (Mahi): the project is only "done" when the whole
project meets the original completion bar. Anything incomplete is
stated plainly below; on that rule the project is **not done yet**
because exact Docker/Apache-Kafka deployment remains unverified
(see Docker Compose row), even though the full stack ran together
in the authoring VM with documented sandbox deviations.

| Criterion | Verdict | Evidence |
|---|---|---|
| Working end-to-end app | Passed (sandbox deviations) | EA live-bounded ingestion → Kafka API topics → consumer → Postgres bronze/silver/gold via dbt → Neo4j graph → dashboard health/data, 2026-12-20; `docs/DOCKER_INTEGRATION_RUNBOOK.md` |
| Verified data audit | Passed | `DATA_AUDIT.md`, `data_source_inventory.csv`; EA OGL, NRFA derived-only, 64 exact River Severn flood areas |
| Kafka pipeline | Passed via Kafka API; Apache broker incomplete in sandbox | Topics river 7 / rainfall 1 / flood_reports 0 / dead_letter 1 messages; duplicate counted once, malformed probe dead-lettered. Redpanda v24.2.7 in sandbox because Apache Kafka 3.9 OOMs there; main Compose keeps Apache Kafka |
| PostgreSQL/PostGIS warehouse + dbt tests | Passed | PostgreSQL 16.4, PostGIS 3.4.3, pgvector 1.0.0; migrations 001–007; dbt `PASS=108 WARN=0 ERROR=0`; bronze river 5, rainfall 1, snapshots 5; silver stations 5, river 6, thresholds 14; gold latest/feature-ready 5, evidence chunks 45. Gold daily summary is 0 because live EA events carry no source water-day label and none is guessed |
| Neo4j graph | Passed | Neo4j 5.26.35 + APOC 5.26.35; 112 nodes / 227 edges loaded by consumer MERGE; sample Cypher in smoke output |
| Evaluated prediction | Passed offline; live serving incomplete | 51,138 rows; primary test AP GB 0.987 / logistic 0.960 / persistence 0.812; calibration, event-blocked, station-held-out in `results/prediction/`. No trained artifact or live probability is served, and the dashboard says so |
| Four RAG configurations + Hybrid Graph-RAG interface | Passed with stated limits | 40-question benchmark accuracy vector 0.625, +SQL 0.725, +graph 0.825, full hybrid 0.925; refusal 7/8; dashboard question box with cited extractive answers. Vector = BM25 lexical; pgvector index = hashing embedder; semantic embeddings incomplete |
| Streamlit dashboard | Passed | Container health `ok`; reads Postgres latest observations + Neo4j relationships; RAG box; offline results labelled; headless smoke in `scripts/smoke_dashboard.py` |
| Docker Compose deployment | Incomplete | Compose stack ran via Podman/podman-compose + host-network override in the sandbox. Exact Docker Engine run, Apache Kafka broker, bridge networking, and the repo `docker/postgres/Dockerfile` apt build were not verified in this VM |
| Unit/integration tests | Passed | Unit suite + validators + env-gated live-stack integration tests; exact counts in `PROGRESS.md` / runbook |
| Evaluation report | Passed | `REPORT.md`, `results/prediction/`, `results/rag/` with negative findings preserved |
| Architecture diagram | Passed | `docs/architecture.svg`, embedded in `README.md`; Mermaid in `docs/ARCHITECTURE.md` |
| Comprehensive README | Passed | Question/data/status/results, architecture, ports, demo, tests, troubleshooting, licence, honest verification status |
| Reproducible demo instructions | Passed | `docs/DEMO.md` with expected outputs for Docker and sandbox routes |

## Remaining incomplete items

1. Exact Docker Engine + bridge-network + Apache Kafka + repo
   Postgres Dockerfile verification on a normal Docker machine.
2. Live prediction serving (trained artifact + inference path) —
   deliberately not fabricated; offline evaluation only.
3. Semantic embedding retrieval — BM25/hash-lexical only today.
4. IMERG rainfall validation — optional ablation, not validated.
5. One insufficient-evidence RAG case (severn-40) still answered
   wrongly; refusal is 7/8, not 8/8.
