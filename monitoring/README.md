# Monitoring — River Severn pipeline

Pure, deterministic helpers for streaming-pipeline monitoring. Nothing
here probes Kafka/PostgreSQL/Neo4j or claims a pipeline is running; the
functions compute over caller-supplied samples and records only.
Synthetic numbers appear only in unit tests, labelled as unit-test
fixtures.

## Metrics (`metrics.py`)

- `percentile(values, p)` — linear interpolation; `None` on empty input.
- `latency_summary(samples_ms)` — count/mean/min/max/p50/p95/p99.
- `throughput_per_second(count, window_seconds)` and
  `throughput_from_timestamps(timestamps)` (`None` when undefined).
- `bucket_counts(timestamps, bucket_seconds=..., start=...)` —
  deterministic fixed-width buckets; pre-start timestamps raise.
- `consumer_lag({partition: (log_end, committed)})` — per-partition,
  total, and max lag. Inconsistent offsets raise instead of being
  clamped, so the failure stays visible.
- `duplicate_rate`, `malformed_rate`, `message_quality_summary` —
  rates are `None` on a zero denominator; overlapping counters raise.

## Failure-recovery scenarios (`reliability.py`)

`default_recovery_scenarios()` defines six scenarios to execute later on
a Docker-capable integration environment: Kafka broker restart,
consumer restart/rebalance, PostgreSQL unavailable, Neo4j unavailable,
duplicate redelivery, and malformed-message quarantine. **None has been
run** — Docker and the services are unavailable in the VM, so service
integration is unverified — so
every definition is `status="not_run"`.

`evaluate_recovery(...)` applies deterministic checks (recovered,
recovery-time limit, no data loss / count mismatch, duplicate limit) to
one executed run's measurements. `ScenarioRecord` refuses a pass/fail
without an observed-behaviour description, and `summarise_scenarios`
reports `pass_rate=None` when nothing has executed.

Tests: `tests/unit/test_monitoring.py`.
