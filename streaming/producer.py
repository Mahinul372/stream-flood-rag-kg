"""Producer protocol and in-memory fake (no Kafka client is assumed).

A real Kafka producer can implement the same protocol later, once a
Docker-capable integration environment exists (audit section 8).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Callable, Protocol, runtime_checkable

from common.events import EventEnvelope
from common.validation import ValidationError
from streaming.retry import RetryPolicy, retry_call
from streaming.topics import topic_for_event_type, validate_topic


@runtime_checkable
class Producer(Protocol):
    def publish(self, topic: str, event: EventEnvelope) -> None: ...

    def publish_event(self, event: EventEnvelope) -> str:
        """Publish to the topic routed from event_type; return the topic."""
        ...


@dataclass
class ProducerMetrics:
    published: int = 0
    failed: int = 0
    by_topic: dict[str, int] = field(default_factory=dict)


class InMemoryProducer:
    """Records published (topic, event) pairs; can inject failures."""

    def __init__(self) -> None:
        self._messages: list[tuple[str, EventEnvelope]] = []
        self._failures_remaining = 0
        self._failure: BaseException = RuntimeError("injected producer failure")
        self._lock = threading.Lock()
        self.metrics = ProducerMetrics()

    def fail_next(self, count: int = 1,
                  error: BaseException | None = None) -> None:
        if count < 0:
            raise ValueError("count must be nonnegative")
        with self._lock:
            self._failures_remaining = count
            if error is not None:
                self._failure = error

    def publish(self, topic: str, event: EventEnvelope) -> None:
        validate_topic(topic)
        expected = topic_for_event_type(event.event_type)
        if topic != expected:
            raise ValidationError(
                f"event_type {event.event_type!r} belongs on topic "
                f"{expected!r}, not {topic!r}"
            )
        with self._lock:
            if self._failures_remaining > 0:
                self._failures_remaining -= 1
                self.metrics.failed += 1
                raise self._failure
            self._messages.append((topic, event))
            self.metrics.published += 1
            self.metrics.by_topic[topic] = self.metrics.by_topic.get(topic, 0) + 1

    def publish_event(self, event: EventEnvelope) -> str:
        topic = topic_for_event_type(event.event_type)
        self.publish(topic, event)
        return topic

    @property
    def messages(self) -> tuple[tuple[str, EventEnvelope], ...]:
        with self._lock:
            return tuple(self._messages)

    def messages_on(self, topic: str) -> tuple[EventEnvelope, ...]:
        validate_topic(topic)
        return tuple(event for name, event in self.messages if name == topic)


def publish_with_retry(producer: Producer, event: EventEnvelope, *,
                       policy: RetryPolicy | None = None,
                       sleeper: Callable[[float], None] | None = None) -> str:
    """Publish one event with bounded retry; returns the topic used."""
    kwargs = {} if sleeper is None else {"sleeper": sleeper}
    return retry_call(lambda: producer.publish_event(event), policy, **kwargs)
