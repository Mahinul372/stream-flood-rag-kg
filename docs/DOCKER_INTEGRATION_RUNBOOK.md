# Docker integration runbook

Exact steps to verify the full stack on a Docker-capable machine, and
the template for recording what actually happened. Until a run is
recorded with this template, service integration (Kafka,
PostgreSQL/PostGIS/pgvector, dbt, Neo4j, Streamlit, Docker) is
**unverified**: the authoring VM has no Docker, so everything below
the static checks has not been executed there. Do not report any step
as passed from static validation alone.

What *has* been verified without Docker (2026-12-20, authoring VM):
the Streamlit dashboard renders headlessly via AppTest and a headless
`streamlit run` health check — `scripts/smoke_dashboard.py --server`,
16/16 checks (Streamlit 1.68.0, pandas 2.3.3, Python 3.12.3). That
covers dashboard rendering only, against the honest empty state, the
committed EA sample snapshot replayed as `historical_replay`, and
labelled synthetic branch-coverage records. It is not service
integration evidence.

## Known gaps to expect (not surprises)

- The `ingestion` and `consumer` Compose services are profile-gated
  placeholders: they print an explicit message and exit 2. Nothing is
  ingested or consumed until their entry points are wired.
- The dashboard is not wired to Postgres/Neo4j/Kafka yet; it starts in
  the honest empty state even with the stack up. A healthy dashboard
  container therefore proves serving, not data flow.
- Compose auto-runs only `docker/postgres/init/01_extensions.sql`
  (PostGIS + pgvector extensions) on first database initialisation.
  The warehouse migrations in `warehouse/migrations/` are **not**
  applied automatically; step 5 applies them manually.
- `warehouse/profiles.yml.example` defaults the dbt database name to
  `stream_flood`, while Compose creates `flood_rag`. Set
  `WAREHOUSE_PGDATABASE` to match `POSTGRES_DB` (step 6).
- `docker/postgres/Dockerfile` installs the Debian package
  `postgresql-${PG_MAJOR}-pgvector` on `postgis/postgis:16-3.4`; the
  package name resolving on first build is itself a check (step 3).

## Prerequisites

- Docker Engine + Compose v2 (`docker --version`,
  `docker compose version`), ~4 GB free RAM, ports 5432, 7474, 7687,
  8501, 9092 free on 127.0.0.1 (or override the `*_HOST_PORT` vars).
- A clean checkout of this repo. No EA/NRFA credentials are needed:
  EA data is Open Government Licence; raw NRFA data stays in the
  gitignored local cache and must never enter an image or volume.

## Steps

Run from the repo root. Record every command's outcome in the
template at the end, including failures verbatim.

### 1. Configure secrets locally

```bash
cp .env.example .env
# Edit .env: set POSTGRES_PASSWORD and NEO4J_PASSWORD to local-only
# values you choose. Compose fails fast (${VAR:? ...}) if they are
# unset. Never commit .env.
```

### 2. Validate the Compose file

```bash
docker compose config --quiet && echo COMPOSE-CONFIG-OK
docker compose config --services   # expect: kafka postgres neo4j dashboard
```

(`ingestion`/`consumer` appear only with `--profile workers`.)

### 3. Build images

```bash
docker compose build
```

Checks: `requirements.txt` installs cleanly on `python:3.12-slim`
(dashboard image) and the pgvector package resolves (postgres image).
Then pin the resolved versions back into `requirements.txt` bounds as
its header instructs, in a separate reviewed change.

### 4. Start the stack and wait for health

```bash
docker compose up -d
docker compose ps            # all four services; health: healthy
docker compose logs --tail=50 kafka postgres neo4j dashboard
```

Healthchecks: Kafka topic list, `pg_isready`, Neo4j HTTP 7474,
dashboard `/_stcore/health`. Give Kafka/Neo4j their full
`start_period` + retries before declaring failure.

### 5. Verify PostgreSQL/PostGIS/pgvector and apply migrations

```bash
docker compose exec postgres psql -U flood_rag -d flood_rag \
  -c '\dx'   # expect postgis and vector extensions from init script

for f in warehouse/migrations/0*.sql; do
  echo "== $f"
  docker compose exec -T postgres psql -U flood_rag -d flood_rag \
    -v ON_ERROR_STOP=1 < "$f" || break
done

docker compose exec postgres psql -U flood_rag -d flood_rag \
  -c '\dn' -c '\dt bronze.*' -c '\dt silver.*' -c '\dt gold.*'
```

(Adjust `-U`/`-d` if you changed `POSTGRES_USER`/`POSTGRES_DB`.)
Re-running a migration should fail or no-op cleanly — record which;
idempotency is unverified until observed.

### 6. Verify dbt against the warehouse

dbt is in the dashboard image's requirements but has no Compose
service; run it from the host venv or a one-off container:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
mkdir -p ~/.dbt && cp warehouse/profiles.yml.example ~/.dbt/profiles.yml
export WAREHOUSE_PGHOST=localhost WAREHOUSE_PGPORT=5432
export WAREHOUSE_PGUSER=flood_rag WAREHOUSE_PGDATABASE=flood_rag
export WAREHOUSE_PGPASSWORD='<the POSTGRES_PASSWORD from your .env>'
.venv/bin/dbt debug --project-dir warehouse
.venv/bin/dbt parse --project-dir warehouse
.venv/bin/dbt build --project-dir warehouse   # models + warehouse/tests
```

Expect empty-source behaviour (no station seed data exists); record
exactly which models/tests pass, warn, or error on empty tables —
that distinction is a result, not a nuisance.

### 7. Verify Kafka

```bash
docker compose exec kafka /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server localhost:9092 --list
for t in river_observations rainfall_observations flood_reports dead_letter; do
  docker compose exec kafka /opt/kafka/bin/kafka-topics.sh \
    --bootstrap-server localhost:9092 --create --if-not-exists \
    --topic "$t" --partitions 1 --replication-factor 1
done
# Round-trip one clearly synthetic smoke message (not EA data):
echo '{"synthetic_smoke": true}' | docker compose exec -T kafka \
  /opt/kafka/bin/kafka-console-producer.sh \
  --bootstrap-server localhost:9092 --topic dead_letter
docker compose exec kafka /opt/kafka/bin/kafka-console-consumer.sh \
  --bootstrap-server localhost:9092 --topic dead_letter \
  --from-beginning --max-messages 1 --timeout-ms 10000
```

Topic names are the constants in `streaming/topics.py`. Delete the
synthetic message's topic afterwards if the volume will be reused for
real data, and record that you did.

### 8. Verify Neo4j

```bash
curl -sf http://127.0.0.1:7474/ >/dev/null && echo NEO4J-HTTP-OK
docker compose exec neo4j cypher-shell -u neo4j \
  -p '<the NEO4J_PASSWORD from your .env>' 'RETURN 1 AS ok;'
docker compose exec -T neo4j cypher-shell -u neo4j \
  -p '<the NEO4J_PASSWORD from your .env>' \
  < knowledge_graph/cypher/001_constraints_indexes.cypher
docker compose exec neo4j cypher-shell -u neo4j \
  -p '<the NEO4J_PASSWORD from your .env>' 'SHOW CONSTRAINTS;'
```

Also confirm the APOC plugin loaded (`NEO4J_PLUGINS: ["apoc"]`):
`RETURN apoc.version();` — record the result either way.
`002_merge_templates.cypher` / `003_queries.cypher` are templates and
read queries; do not run merge templates with placeholder parameters
against a graph you intend to keep.

### 9. Verify the dashboard container

```bash
curl -sf http://127.0.0.1:8501/_stcore/health && echo
docker compose exec dashboard python -m dashboard.app --help >/dev/null \
  && echo DASHBOARD-CLI-OK
```

Then open http://127.0.0.1:8501/ and confirm the honest empty state:
"No data" banner (not live), no station rows, prediction and RAG
unavailable, service-integration status shown as unverified. Screenshot
or transcribe the banner text into the results record.

### 10. Worker placeholders (expected failure)

```bash
docker compose --profile workers run --rm ingestion; echo "exit:$?"
docker compose --profile workers run --rm consumer;  echo "exit:$?"
```

Expected today: explicit "not wired" message, exit 2. Anything else
is a finding. Wiring real producer/consumer entry points is separate
work; only after that can end-to-end ingestion be claimed.

### 11. Teardown

```bash
docker compose down          # keep volumes
docker compose down -v       # only for a deliberately clean slate;
                             # destroys kafka/postgres/neo4j data
```

## Results template

Copy into the run record (e.g. `PROGRESS.md` entry or an issue) and
fill every field; leave nothing as an unexamined "pass".

```markdown
## Docker integration run — <YYYY-MM-DD HH:MM TZ>

- Machine / OS:
- Docker / Compose versions:
- Repo commit or snapshot date:
- .env deviations from .env.example (names only, never values):

| Step | Command | Result (pass/fail) | Evidence (key output lines) |
|---|---|---|---|
| 2 | docker compose config | | |
| 3 | docker compose build | | image sizes; pgvector package resolved? |
| 4 | docker compose up -d / ps | | health status per service; time to healthy |
| 5 | extensions + migrations 001-005 | | \dx output; per-file result; re-run behaviour |
| 6 | dbt debug/parse/build | | models/tests pass-warn-error counts on empty tables |
| 7 | Kafka topics + synthetic round-trip | | topic list; message consumed verbatim? |
| 8 | Neo4j auth + constraints + APOC | | SHOW CONSTRAINTS count; apoc.version() |
| 9 | Dashboard health + empty state | | health body; banner text observed |
| 10 | Worker placeholders | | expected exit 2 + message? |
| 11 | Teardown | | volumes kept or destroyed |

- Failures and exact error text:
- Deviations from this runbook and why:
- Follow-up fixes required before any deployment/integration claim:
- Claim now supported (be precise; e.g. "Compose stack builds and all
  four services reach healthy; ingestion/consumer still placeholders;
  dashboard not yet wired to services"):
```
