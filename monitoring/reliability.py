"""Failure-recovery scenario definitions and deterministic checks.

The predefined scenarios are *definitions to be executed later* on a
Docker-capable integration environment. None of them has been run in the
audit VM (Docker/Kafka/PostgreSQL/Neo4j unavailable there), so every
definition carries ``status="not_run"`` and this module never reports a
recovery result that was not supplied by a real execution record.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Sequence, Tuple

__all__ = [
    "RecoveryCheck",
    "RecoveryEvaluation",
    "ScenarioDefinition",
    "ScenarioRecord",
    "ScenarioSummary",
    "default_recovery_scenarios",
    "evaluate_recovery",
    "summarise_scenarios",
]


@dataclass(frozen=True)
class ScenarioDefinition:
    """A failure scenario to execute later; not a result."""

    name: str
    component: str
    injected_failure: str
    expected_behaviour: str
    status: str = "not_run"


def default_recovery_scenarios() -> Tuple[ScenarioDefinition, ...]:
    """Scenario definitions for the future integration environment.

    All are ``not_run``: claiming any of these passed without executing
    them against real services would be fabrication.
    """
    return (
        ScenarioDefinition(
            "kafka_broker_restart", "kafka",
            "Restart the Kafka broker container during production.",
            "Producer retries without silent loss; consumer resumes from "
            "committed offsets; duplicates, if any, are detected by key.",
        ),
        ScenarioDefinition(
            "consumer_restart_rebalance", "consumer",
            "Kill and restart the consumer mid-batch.",
            "Uncommitted work is redelivered; idempotent writes prevent "
            "duplicate warehouse rows.",
        ),
        ScenarioDefinition(
            "postgres_unavailable", "postgres",
            "Stop PostgreSQL while the consumer is running.",
            "Consumer backs off and does not commit offsets for unwritten "
            "messages; recovery drains lag without data loss.",
        ),
        ScenarioDefinition(
            "neo4j_unavailable", "neo4j",
            "Stop Neo4j during graph synchronisation.",
            "Graph sync pauses/queues and resumes; warehouse data is "
            "unaffected; no partial relationships are presented as complete.",
        ),
        ScenarioDefinition(
            "duplicate_redelivery", "consumer",
            "Redeliver an already-processed batch.",
            "Duplicates are counted, deduplicated by natural key, and do "
            "not change gold-layer aggregates.",
        ),
        ScenarioDefinition(
            "malformed_message_quarantine", "consumer",
            "Publish malformed/schema-invalid messages.",
            "Malformed messages are quarantined with reasons, counted in "
            "the malformed rate, and never coerced (e.g. missing level "
            "never becomes zero).",
        ),
    )


@dataclass(frozen=True)
class ScenarioRecord:
    """Outcome of one actually-executed scenario run."""

    name: str
    component: str
    injected_failure: str
    expected_behaviour: str
    observed_behaviour: str
    passed: Optional[bool]  # None = not run / inconclusive
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    evidence_notes: str = ""

    def __post_init__(self) -> None:
        if self.passed is not None and not self.observed_behaviour.strip():
            raise ValueError(
                "a passed/failed record must describe observed behaviour; "
                "results without observations are not evidence"
            )
        if (
            self.started_at is not None
            and self.finished_at is not None
            and self.finished_at < self.started_at
        ):
            raise ValueError("finished_at precedes started_at")

    @property
    def status(self) -> str:
        if self.passed is None:
            return "not_run"
        return "passed" if self.passed else "failed"


@dataclass(frozen=True)
class RecoveryCheck:
    name: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class RecoveryEvaluation:
    scenario_name: str
    passed: bool
    checks: Tuple[RecoveryCheck, ...]


def evaluate_recovery(
    scenario_name: str,
    *,
    recovered: bool,
    recovery_seconds: Optional[float],
    max_recovery_seconds: float,
    messages_expected: int,
    messages_present_after_recovery: int,
    duplicates_after_recovery: int = 0,
    max_duplicates_allowed: int = 0,
) -> RecoveryEvaluation:
    """Deterministic pass/fail checks for one executed recovery scenario.

    Data loss is ``expected - present``; present > expected is treated
    as a failure (it indicates duplication/corruption), not a bonus.
    """
    if max_recovery_seconds <= 0:
        raise ValueError("max_recovery_seconds must be positive")
    if messages_expected < 0 or messages_present_after_recovery < 0:
        raise ValueError("message counts must be non-negative")
    if duplicates_after_recovery < 0 or max_duplicates_allowed < 0:
        raise ValueError("duplicate counts must be non-negative")

    checks = [
        RecoveryCheck(
            "recovered", bool(recovered),
            "service recovered" if recovered else "service did not recover",
        )
    ]
    if recovery_seconds is None:
        checks.append(
            RecoveryCheck("recovery_time", False, "recovery time not measured")
        )
    else:
        checks.append(
            RecoveryCheck(
                "recovery_time",
                0 <= recovery_seconds <= max_recovery_seconds,
                f"recovered in {recovery_seconds:g}s "
                f"(limit {max_recovery_seconds:g}s)",
            )
        )
    loss = messages_expected - messages_present_after_recovery
    checks.append(
        RecoveryCheck(
            "no_data_loss", loss == 0,
            "all expected messages present" if loss == 0
            else f"message count mismatch: expected {messages_expected}, "
                 f"present {messages_present_after_recovery}",
        )
    )
    checks.append(
        RecoveryCheck(
            "duplicates_within_limit",
            duplicates_after_recovery <= max_duplicates_allowed,
            f"{duplicates_after_recovery} duplicates after recovery "
            f"(limit {max_duplicates_allowed})",
        )
    )
    return RecoveryEvaluation(
        scenario_name=scenario_name,
        passed=all(c.passed for c in checks),
        checks=tuple(checks),
    )


@dataclass(frozen=True)
class ScenarioSummary:
    total: int
    passed: int
    failed: int
    not_run: int
    pass_rate: Optional[float]  # over executed scenarios only; None if none ran


def summarise_scenarios(records: Sequence[ScenarioRecord]) -> ScenarioSummary:
    passed = sum(1 for r in records if r.passed is True)
    failed = sum(1 for r in records if r.passed is False)
    not_run = sum(1 for r in records if r.passed is None)
    executed = passed + failed
    return ScenarioSummary(
        total=len(records),
        passed=passed,
        failed=failed,
        not_run=not_run,
        pass_rate=(passed / executed) if executed else None,
    )
