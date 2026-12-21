# Integration tests

Env-gated live-stack tests in `test_stack_integration.py` (unittest,
also pytest-discoverable). They are skipped unless
`SEVERN_INTEGRATION=1` and credentials/endpoints are supplied, so a
skip is never reported as a pass.

Verified against the live stack (dashboard health, Postgres
extensions/bronze/gold counts, Neo4j 112/227, Kafka topics), with
exact Docker verification in GitHub Actions; see
`../../ACCEPTANCE.md`.
`scripts/integration_smoke.py` prints the fuller JSON evidence table.
