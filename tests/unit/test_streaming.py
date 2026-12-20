"""Unit tests for topics, producer/consumer, retry, dead-letter.

ALL fixtures are SYNTHETIC unit-test data only (see test_events.py).
No Kafka broker is contacted; in-memory fakes only.
"""

import unittest
from datetime import datetime, timedelta, timezone

from common.events import DataMode, EventEnvelope, InMemoryDedupStore
from common.validation import ValidationError
from streaming.consumer import ConsumeStatus, Consumer
from streaming.dead_letter import InMemoryDeadLetterSink
from streaming.producer import InMemoryProducer, publish_with_retry
from streaming.retry import RetryPolicy, retry_call
from streaming.topics import (
    DEAD_LETTER,
    FLOOD_REPORTS,
    RAINFALL_OBSERVATIONS,
    RIVER_OBSERVATIONS,
    topic_for_event_type,
    validate_topic,
)

UTC = timezone.utc
OBSERVED = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
INGESTED = datetime(2026, 1, 1, 11, 0, tzinfo=UTC)
WALL = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def synthetic_event(record_id="synthetic-record-1", event_type="river_observation"):
    payloads = {
        "river_observation": {
            "station_id": "SYNTHETIC-STATION-1",
            "flow_m3s": 100.0, "water_level_m": 1.25, "datum": "station_datum",
            "bankfull_flow_m3s": 200.0, "qmed_flow_m3s": 150.0,
        },
        "rainfall_observation": {
            "value": 4.0, "unit": "mm/hr",
            "product": "SYNTHETIC_PRODUCT", "run": "synthetic",
        },
        "flood_report": {
            "title": "Synthetic flood report (unit-test fixture)",
            "source_organization": "Synthetic Example Organisation",
            "original_url": "https://example.invalid/synthetic-report",
            "published_at": "2026-01-01T10:00:00+00:00",
        },
    }
    return EventEnvelope(
        source="synthetic_test_source",
        source_record_id=record_id,
        event_type=event_type,
        observed_at=OBSERVED,
        ingested_at=INGESTED,
        data_mode=DataMode.SYNTHETIC_TEST,
        payload=payloads[event_type],
        provenance="SYNTHETIC unit-test fixture only; not real data",
        licence_note="synthetic fixture; no licence applies",
    )


class FakeClock:
    """Deterministic monotonic clock: each call advances by `step`."""

    def __init__(self, step=0.25):
        self.now = 100.0
        self.step = step

    def __call__(self):
        value = self.now
        self.now += self.step
        return value


class TestTopics(unittest.TestCase):
    def test_topic_constants_and_routing(self):
        self.assertEqual(RIVER_OBSERVATIONS, "river_observations")
        self.assertEqual(RAINFALL_OBSERVATIONS, "rainfall_observations")
        self.assertEqual(FLOOD_REPORTS, "flood_reports")
        self.assertEqual(DEAD_LETTER, "dead_letter")
        self.assertEqual(topic_for_event_type("river_observation"), RIVER_OBSERVATIONS)
        self.assertEqual(topic_for_event_type("rainfall_observation"), RAINFALL_OBSERVATIONS)
        self.assertEqual(topic_for_event_type("flood_report"), FLOOD_REPORTS)
        with self.assertRaises(ValidationError):
            topic_for_event_type("unknown_type")
        with self.assertRaises(ValidationError):
            validate_topic("unknown_topic")


class TestProducer(unittest.TestCase):
    def test_publish_routes_and_records_metrics(self):
        producer = InMemoryProducer()
        topic = producer.publish_event(synthetic_event())
        self.assertEqual(topic, RIVER_OBSERVATIONS)
        producer.publish_event(synthetic_event("synthetic-record-2", "rainfall_observation"))
        self.assertEqual(producer.metrics.published, 2)
        self.assertEqual(producer.metrics.by_topic[RIVER_OBSERVATIONS], 1)
        self.assertEqual(len(producer.messages_on(RAINFALL_OBSERVATIONS)), 1)

    def test_wrong_topic_rejected(self):
        producer = InMemoryProducer()
        with self.assertRaises(ValidationError):
            producer.publish(FLOOD_REPORTS, synthetic_event())

    def test_publish_with_retry_recovers_from_injected_failures(self):
        producer = InMemoryProducer()
        producer.fail_next(2)
        delays = []
        topic = publish_with_retry(
            producer, synthetic_event(),
            policy=RetryPolicy(max_attempts=3, initial_delay_seconds=0.1),
            sleeper=delays.append,
        )
        self.assertEqual(topic, RIVER_OBSERVATIONS)
        self.assertEqual(delays, [0.1, 0.2])  # exponential, no real sleeping
        self.assertEqual(producer.metrics.published, 1)
        self.assertEqual(producer.metrics.failed, 2)

    def test_publish_with_retry_exhaustion_reraises(self):
        producer = InMemoryProducer()
        producer.fail_next(5)
        with self.assertRaises(RuntimeError):
            publish_with_retry(producer, synthetic_event(),
                               policy=RetryPolicy(max_attempts=2),
                               sleeper=lambda _: None)
        self.assertEqual(producer.metrics.published, 0)


class TestRetry(unittest.TestCase):
    def test_delay_schedule_capped(self):
        policy = RetryPolicy(max_attempts=5, initial_delay_seconds=1.0,
                             multiplier=3.0, max_delay_seconds=5.0)
        self.assertEqual([policy.delay_before_attempt(i) for i in (1, 2, 3)],
                         [1.0, 3.0, 5.0])
        with self.assertRaises(ValueError):
            RetryPolicy(max_attempts=0)

    def test_non_retryable_raises_immediately(self):
        calls = []

        def boom():
            calls.append(1)
            raise KeyError("synthetic")

        with self.assertRaises(KeyError):
            retry_call(boom, RetryPolicy(max_attempts=3),
                       sleeper=lambda _: None, retryable=(RuntimeError,))
        self.assertEqual(len(calls), 1)


class TestConsumer(unittest.TestCase):
    def make_consumer(self, handler, **kwargs):
        kwargs.setdefault("sleeper", lambda _: None)
        kwargs.setdefault("clock", FakeClock())
        kwargs.setdefault("wall_clock", lambda: WALL)
        return Consumer(handler, **kwargs)

    def test_processes_valid_message_and_metrics_latency(self):
        seen = []
        consumer = self.make_consumer(seen.append)
        result = consumer.handle(synthetic_event().to_json(), topic=RIVER_OBSERVATIONS)
        self.assertEqual(result.status, ConsumeStatus.PROCESSED)
        self.assertEqual(len(seen), 1)
        self.assertEqual(consumer.metrics.processed, 1)
        self.assertEqual(consumer.metrics.last_latency_seconds, 0.25)
        self.assertEqual(consumer.metrics.average_latency_seconds, 0.25)

    def test_duplicate_skips_handler(self):
        seen = []
        consumer = self.make_consumer(seen.append)
        event = synthetic_event()
        self.assertEqual(consumer.handle(event).status, ConsumeStatus.PROCESSED)
        self.assertEqual(consumer.handle(event.to_json()).status, ConsumeStatus.DUPLICATE)
        self.assertEqual(len(seen), 1)
        self.assertEqual(consumer.metrics.duplicates, 1)

    def test_malformed_and_missing_field_go_to_dead_letter(self):
        seen = []
        sink = InMemoryDeadLetterSink()
        consumer = self.make_consumer(seen.append, dead_letter_sink=sink)
        result = consumer.handle("{not json", topic=RIVER_OBSERVATIONS)
        self.assertEqual(result.status, ConsumeStatus.DEAD_LETTERED)
        data = synthetic_event().to_dict()
        del data["payload"]
        result = consumer.handle(data, topic=RIVER_OBSERVATIONS)
        self.assertEqual(result.status, ConsumeStatus.DEAD_LETTERED)
        self.assertEqual(seen, [])
        self.assertEqual(len(sink), 2)
        self.assertEqual(sink.records[0].raw, "{not json")  # raw preserved
        self.assertEqual(sink.records[0].topic, RIVER_OBSERVATIONS)
        self.assertEqual(sink.records[0].received_at, WALL)
        self.assertEqual(consumer.metrics.malformed, 2)
        self.assertEqual(consumer.metrics.dead_lettered, 2)

    def test_topic_mismatch_dead_lettered(self):
        sink = InMemoryDeadLetterSink()
        consumer = self.make_consumer(lambda e: None, dead_letter_sink=sink)
        result = consumer.handle(synthetic_event(), topic=FLOOD_REPORTS)
        self.assertEqual(result.status, ConsumeStatus.DEAD_LETTERED)
        self.assertEqual(len(sink), 1)

    def test_handler_failure_retries_then_dead_letters(self):
        attempts = []

        def always_fails(event):
            attempts.append(event.event_id)
            raise RuntimeError("synthetic handler failure")

        sink = InMemoryDeadLetterSink()
        delays = []
        consumer = self.make_consumer(
            always_fails, dead_letter_sink=sink, sleeper=delays.append,
            retry_policy=RetryPolicy(max_attempts=3, initial_delay_seconds=0.1),
        )
        result = consumer.handle(synthetic_event())
        self.assertEqual(result.status, ConsumeStatus.DEAD_LETTERED)
        self.assertEqual(len(attempts), 3)
        self.assertEqual(delays, [0.1, 0.2])
        self.assertEqual(consumer.metrics.handler_failures, 1)
        self.assertEqual(consumer.metrics.retries, 2)
        self.assertEqual(len(sink), 1)

    def test_restart_semantics_shared_dedup_store(self):
        dedup = InMemoryDedupStore()
        sink = InMemoryDeadLetterSink()
        seen = []
        first = self.make_consumer(seen.append, dedup_store=dedup,
                                   dead_letter_sink=sink)
        event = synthetic_event()
        self.assertEqual(first.handle(event).status, ConsumeStatus.PROCESSED)

        # "Restart": new consumer, same dedup store -> redelivery is duplicate.
        restarted = self.make_consumer(seen.append, dedup_store=dedup,
                                       dead_letter_sink=sink)
        self.assertEqual(restarted.handle(event.to_json()).status,
                         ConsumeStatus.DUPLICATE)
        self.assertEqual(len(seen), 1)

    def test_failed_event_can_be_reprocessed_after_restart(self):
        dedup = InMemoryDedupStore()
        sink = InMemoryDeadLetterSink()

        def broken(event):
            raise RuntimeError("synthetic handler failure")

        first = self.make_consumer(broken, dedup_store=dedup, dead_letter_sink=sink,
                                   retry_policy=RetryPolicy(max_attempts=1))
        event = synthetic_event()
        self.assertEqual(first.handle(event).status, ConsumeStatus.DEAD_LETTERED)
        self.assertNotIn(event.event_id, dedup)  # not marked: redeliverable

        seen = []
        restarted = self.make_consumer(seen.append, dedup_store=dedup,
                                       dead_letter_sink=sink)
        self.assertEqual(restarted.handle(event).status, ConsumeStatus.PROCESSED)
        self.assertEqual(len(seen), 1)


if __name__ == "__main__":
    unittest.main()
