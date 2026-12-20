# End-to-end evidence

The end-to-end run is recorded in
`../../docs/DOCKER_INTEGRATION_RUNBOOK.md` and audited in
`../../ACCEPTANCE.md`: EA ingestion → Kafka API → consumer →
Postgres/dbt → Neo4j → dashboard, 2026-12-20, via Podman in the
authoring VM with labelled sandbox deviations. Exact Docker
Engine/bridge/Apache-Kafka verification remains incomplete, so the
project is not called done on that criterion.
