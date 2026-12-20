"""Streaming topics, producer/consumer protocols, retry, dead-letter.

In-memory fakes only; no Kafka broker is contacted (Docker/Kafka are
unavailable in the audit VM, DATA_AUDIT.md section 8).
"""

from streaming.consumer import (
    ConsumeResult,
    ConsumeStatus,
    Consumer,
    ConsumerMetrics,
    EventHandler,
)
from streaming.dead_letter import (
    DeadLetterRecord,
    DeadLetterSink,
    InMemoryDeadLetterSink,
)
from streaming.producer import (
    InMemoryProducer,
    Producer,
    ProducerMetrics,
    publish_with_retry,
)
from streaming.retry import RetryPolicy, retry_call
from streaming.topics import (
    ALL_TOPICS,
    DEAD_LETTER,
    EVENT_TYPE_BY_TOPIC,
    FLOOD_REPORTS,
    RAINFALL_OBSERVATIONS,
    RIVER_OBSERVATIONS,
    SOURCE_TOPICS,
    TOPIC_BY_EVENT_TYPE,
    topic_for_event_type,
    validate_topic,
)

__all__ = [
    "ALL_TOPICS",
    "DEAD_LETTER",
    "EVENT_TYPE_BY_TOPIC",
    "FLOOD_REPORTS",
    "RAINFALL_OBSERVATIONS",
    "RIVER_OBSERVATIONS",
    "SOURCE_TOPICS",
    "TOPIC_BY_EVENT_TYPE",
    "ConsumeResult",
    "ConsumeStatus",
    "Consumer",
    "ConsumerMetrics",
    "DeadLetterRecord",
    "DeadLetterSink",
    "EventHandler",
    "InMemoryDeadLetterSink",
    "InMemoryProducer",
    "Producer",
    "ProducerMetrics",
    "RetryPolicy",
    "publish_with_retry",
    "retry_call",
    "topic_for_event_type",
    "validate_topic",
]
