# Integration tests

Real Kafka, PostgreSQL/PostGIS/pgvector, dbt, Neo4j, Streamlit, and Docker
integration tests are **blocked in the current VM** because those services and
Docker are unavailable, and FFWC/NASA/ReliefWeb access is credential-gated.

Unit and contract tests under `tests/unit/` use dependency-injected fakes and
clearly labelled synthetic fixtures. They must not be reported as live-service
integration evidence.
