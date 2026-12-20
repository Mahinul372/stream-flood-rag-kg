# Integration tests

Real Kafka, PostgreSQL/PostGIS/pgvector, dbt, Neo4j, Streamlit and
Docker integration tests are **not run in the current VM** because
Docker and those services are unavailable there; service integration
for the River Severn stack is unverified.

Unit and contract tests under `tests/unit/` use dependency-injected
fakes and clearly labelled synthetic fixtures. They must not be
reported as live-service integration evidence. Integration tests
belong here once a Docker-capable environment is available, with
results recorded in `../../PROGRESS.md`.
