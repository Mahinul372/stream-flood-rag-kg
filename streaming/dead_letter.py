"""Dead-letter sink for malformed or unprocessable messages.

The raw message is preserved verbatim for inspection/repair; nothing is
silently dropped and no field is invented to make a bad message pass.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable

from common.validation import require_aware_datetime


@dataclass(frozen=True)
class DeadLetterRecord:
    raw: str
    reason: str
    error_type: str
    topic: str | None = None
    event_id: str | None = None
    received_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.received_at is not None:
            require_aware_datetime(self.received_at, "received_at")


@runtime_checkable
class DeadLetterSink(Protocol):
    def send(self, record: DeadLetterRecord) -> None: ...


class InMemoryDeadLetterSink:
    """Process-local sink; share across consumer restarts in tests."""

    def __init__(self) -> None:
        self._records: list[DeadLetterRecord] = []
        self._lock = threading.Lock()

    def send(self, record: DeadLetterRecord) -> None:
        with self._lock:
            self._records.append(record)

    @property
    def records(self) -> tuple[DeadLetterRecord, ...]:
        with self._lock:
            return tuple(self._records)

    def __len__(self) -> int:
        with self._lock:
            return len(self._records)
