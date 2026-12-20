"""Consumer handler-level semantics (no Kafka client is assumed).

Semantics, deliberately at-least-once with handler-level dedup:
- malformed JSON / missing fields / invalid payload -> dead-letter sink,
  handler never runs, raw message preserved;
- an event_id already in the dedup store -> duplicate, handler skipped;
- handler success -> event_id recorded in dedup store *after* success;
- handler failure -> bounded retry, then dead-letter; the id is NOT
  recorded, so a redelivery after a consumer restart (e.g. after the
  handler bug is fixed) can still be processed.
Restart = a new Consumer sharing the same dedup store and dead-letter
sink; already-processed events are recognised as duplicates.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Callable, Mapping, Protocol, runtime_checkable

from common.events import DedupStore, EventEnvelope, InMemoryDedupStore
from common.validation import ValidationError
from streaming.dead_letter import DeadLetterRecord, DeadLetterSink, InMemoryDeadLetterSink
from streaming.retry import RetryPolicy, retry_call
from streaming.topics import EVENT_TYPE_BY_TOPIC, validate_topic


@runtime_checkable
class EventHandler(Protocol):
    def __call__(self, event: EventEnvelope) -> None: ...


class ConsumeStatus(str, Enum):
    PROCESSED = "processed"
    DUPLICATE = "duplicate"
    DEAD_LETTERED = "dead_lettered"


@dataclass(frozen=True)
class ConsumeResult:
    status: ConsumeStatus
    event_id: str | None = None
    reason: str | None = None


@dataclass
class ConsumerMetrics:
    received: int = 0
    processed: int = 0
    duplicates: int = 0
    malformed: int = 0
    dead_lettered: int = 0
    handler_failures: int = 0
    retries: int = 0
    total_latency_seconds: float = 0.0
    last_latency_seconds: float = 0.0

    @property
    def average_latency_seconds(self) -> float:
        if self.processed == 0:
            return 0.0
        return self.total_latency_seconds / self.processed


class Consumer:
    def __init__(self, handler: EventHandler, *,
                 dedup_store: DedupStore | None = None,
                 dead_letter_sink: DeadLetterSink | None = None,
                 retry_policy: RetryPolicy | None = None,
                 sleeper: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic,
                 wall_clock: Callable[[], datetime] | None = None) -> None:
        self._handler = handler
        self.dedup_store = dedup_store if dedup_store is not None else InMemoryDedupStore()
        self.dead_letter_sink = (dead_letter_sink if dead_letter_sink is not None
                                 else InMemoryDeadLetterSink())
        self._retry_policy = retry_policy or RetryPolicy()
        self._sleeper = sleeper
        self._clock = clock
        self._wall_clock = wall_clock
        self.metrics = ConsumerMetrics()

    def _dead_letter(self, raw: str, reason: str, error: BaseException,
                     topic: str | None, event_id: str | None = None) -> ConsumeResult:
        self.dead_letter_sink.send(DeadLetterRecord(
            raw=raw, reason=reason, error_type=type(error).__name__,
            topic=topic, event_id=event_id,
            received_at=self._wall_clock() if self._wall_clock else None,
        ))
        self.metrics.dead_lettered += 1
        return ConsumeResult(ConsumeStatus.DEAD_LETTERED, event_id, reason)

    def handle(self, message: EventEnvelope | str | bytes | Mapping,
               *, topic: str | None = None) -> ConsumeResult:
        if topic is not None:
            validate_topic(topic)
        self.metrics.received += 1
        started = self._clock()

        # Parse / validate. Raw text is kept for the dead-letter record.
        if isinstance(message, EventEnvelope):
            event, raw = message, message.to_json()
        elif isinstance(message, Mapping):
            raw = repr(dict(message))
            try:
                event = EventEnvelope.from_dict(message)
            except ValidationError as exc:
                self.metrics.malformed += 1
                return self._dead_letter(raw, f"invalid envelope: {exc}", exc, topic)
        elif isinstance(message, (str, bytes)):
            raw = message.decode("utf-8", errors="replace") \
                if isinstance(message, bytes) else message
            try:
                event = EventEnvelope.from_json(message)
            except ValidationError as exc:
                self.metrics.malformed += 1
                return self._dead_letter(raw, f"malformed message: {exc}", exc, topic)
        else:
            error = ValidationError(f"unsupported message type {type(message).__name__}")
            self.metrics.malformed += 1
            return self._dead_letter(repr(message), str(error), error, topic)

        # Topic/event-type mismatch is a routing error, not processable.
        if topic is not None and EVENT_TYPE_BY_TOPIC.get(topic) != event.event_type:
            error = ValidationError(
                f"event_type {event.event_type!r} does not belong on topic {topic!r}")
            self.metrics.malformed += 1
            return self._dead_letter(raw, str(error), error, topic, event.event_id)

        if self.dedup_store.contains(event.event_id):
            self.metrics.duplicates += 1
            return ConsumeResult(ConsumeStatus.DUPLICATE, event.event_id,
                                 "event_id already processed")

        def _on_retry(attempt: int, exc: BaseException, delay: float) -> None:
            self.metrics.retries += 1

        try:
            retry_call(lambda: self._handler(event), self._retry_policy,
                       sleeper=self._sleeper, on_retry=_on_retry)
        except Exception as exc:  # handler failure after bounded retries
            self.metrics.handler_failures += 1
            return self._dead_letter(
                raw, f"handler failed after {self._retry_policy.max_attempts} "
                     f"attempt(s): {exc}", exc, topic, event.event_id)

        # Record only after success: restart redelivery of a failed event
        # can still be processed; redelivery of this one is a duplicate.
        self.dedup_store.add(event.event_id)
        latency = max(0.0, self._clock() - started)
        self.metrics.processed += 1
        self.metrics.total_latency_seconds += latency
        self.metrics.last_latency_seconds = latency
        return ConsumeResult(ConsumeStatus.PROCESSED, event.event_id)
