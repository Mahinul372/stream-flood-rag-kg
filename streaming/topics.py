"""Kafka topic names (constants only; no broker is contacted here).

A single dead-letter topic is justified: malformed/poison messages from
any of the three source topics need one inspectable quarantine stream,
with the original topic recorded on each dead-letter record.
"""

from __future__ import annotations

from common.validation import ValidationError

RIVER_OBSERVATIONS = "river_observations"
RAINFALL_OBSERVATIONS = "rainfall_observations"
FLOOD_REPORTS = "flood_reports"
DEAD_LETTER = "dead_letter"

ALL_TOPICS = (RIVER_OBSERVATIONS, RAINFALL_OBSERVATIONS, FLOOD_REPORTS, DEAD_LETTER)
SOURCE_TOPICS = (RIVER_OBSERVATIONS, RAINFALL_OBSERVATIONS, FLOOD_REPORTS)

TOPIC_BY_EVENT_TYPE = {
    "river_observation": RIVER_OBSERVATIONS,
    "rainfall_observation": RAINFALL_OBSERVATIONS,
    "flood_report": FLOOD_REPORTS,
}

EVENT_TYPE_BY_TOPIC = {topic: event_type
                       for event_type, topic in TOPIC_BY_EVENT_TYPE.items()}


def topic_for_event_type(event_type: str) -> str:
    try:
        return TOPIC_BY_EVENT_TYPE[event_type]
    except KeyError as exc:
        raise ValidationError(f"no topic for event_type {event_type!r}") from exc


def validate_topic(topic: str) -> str:
    if topic not in ALL_TOPICS:
        raise ValidationError(f"unknown topic {topic!r}; expected one of {list(ALL_TOPICS)}")
    return topic
