"""Historical replay: relabel, never disguise.

Replayed records keep their original observed_at/published_at and their
deterministic event_id, get a fresh ingested_at, and are forced to
data_mode=historical_replay with an explicit provenance note. Synthetic
test data cannot be laundered into historical data through replay.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Iterable, Iterator

from common.events import DataMode, EventEnvelope
from common.validation import ValidationError, require_aware_datetime

REPLAY_PROVENANCE_NOTE = "historical replay; not live data"


def replay_event(event: EventEnvelope, *, ingested_at: datetime) -> EventEnvelope:
    ingested = require_aware_datetime(ingested_at, "ingested_at")
    if event.data_mode is DataMode.SYNTHETIC_TEST:
        raise ValidationError(
            "synthetic_test events cannot be replayed as historical data"
        )
    if ingested <= event.observed_at:
        raise ValidationError(
            "replay ingested_at must be strictly after the original observed_at"
        )
    provenance = event.provenance
    if REPLAY_PROVENANCE_NOTE not in provenance:
        provenance = f"{provenance} | {REPLAY_PROVENANCE_NOTE}"
    # Envelope validation re-checks ordering (incl. published_at) and the
    # replay labelling guards; event_id identity is preserved.
    return replace(
        event,
        data_mode=DataMode.HISTORICAL_REPLAY,
        ingested_at=ingested,
        provenance=provenance,
    )


def replay_events(events: Iterable[EventEnvelope], *,
                  ingested_at: datetime) -> Iterator[EventEnvelope]:
    """Yield replay-labelled copies in input order (deterministic)."""
    ingested = require_aware_datetime(ingested_at, "ingested_at")
    for event in events:
        yield replay_event(event, ingested_at=ingested)


def replay_json_lines(lines: Iterable[str], *,
                      ingested_at: datetime) -> Iterator[EventEnvelope]:
    """Replay canonical-JSON envelope lines; blank lines are skipped.

    Malformed lines raise ValidationError (callers route them to a
    dead-letter sink rather than silently dropping them).
    """
    for line in lines:
        if not line.strip():
            continue
        yield replay_event(EventEnvelope.from_json(line), ingested_at=ingested_at)
