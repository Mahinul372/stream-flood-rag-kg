"""Unit tests for gated source adapters and historical replay.

ALL fixtures are SYNTHETIC unit-test data only. The adapter tests assert
the Phase 1 audit gates: no endpoint/auth/schema is guessed, and fetch
raises AccessNotConfigured naming the exact blockers.
"""

import unittest
from datetime import datetime, timedelta, timezone

from common.events import DataMode, EventEnvelope
from common.validation import ValidationError
from ingestion.interfaces import (
    AccessNotConfigured,
    FFWCAdapter,
    NASAIMERGAdapter,
    ReliefWebAdapter,
    SourceAdapter,
)
from ingestion.replay import replay_event, replay_events, replay_json_lines

UTC = timezone.utc
OBSERVED = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
PUBLISHED = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
INGESTED = datetime(2026, 1, 1, 11, 0, tzinfo=UTC)
REPLAY_AT = datetime(2026, 6, 1, 0, 0, tzinfo=UTC)


def synthetic_event(data_mode=DataMode.SYNTHETIC_TEST, **overrides):
    kwargs = dict(
        source="synthetic_test_source",
        source_record_id="synthetic-record-1",
        event_type="river_observation",
        observed_at=OBSERVED,
        published_at=PUBLISHED,
        ingested_at=INGESTED,
        data_mode=data_mode,
        payload={
            "station_id": "SYNTHETIC-STATION-1",
            "water_level_m": 1.25, "danger_level_m": 2.5, "datum": "mMSL",
        },
        provenance="SYNTHETIC unit-test fixture only; not real data",
        licence_note="synthetic fixture; no licence applies",
    )
    kwargs.update(overrides)
    return EventEnvelope(**kwargs)


def delayed_event(**overrides):
    """A non-synthetic-labelled fixture shape for replay mechanics only.

    Still invented test data; it merely avoids the word 'synthetic' so the
    replay path (which refuses synthetic input) can be exercised.
    """
    kwargs = dict(
        source="unit_test_source",
        data_mode=DataMode.DELAYED,
        provenance="unit-test fixture provenance",
        licence_note="unit-test fixture",
    )
    kwargs.update(overrides)
    return synthetic_event(**kwargs)


class TestGatedAdapters(unittest.TestCase):
    def test_all_adapters_raise_with_blockers(self):
        for adapter_cls in (FFWCAdapter, NASAIMERGAdapter, ReliefWebAdapter):
            adapter = adapter_cls()
            self.assertIsInstance(adapter, SourceAdapter)
            with self.assertRaises(AccessNotConfigured) as ctx:
                adapter.fetch()
            self.assertEqual(ctx.exception.source, adapter.source_name)
            self.assertTrue(ctx.exception.blockers)
            for blocker in adapter.blockers:
                self.assertIn(blocker, str(ctx.exception))

    def test_ffwc_blockers_name_registration_gate(self):
        joined = " ".join(FFWCAdapter.blockers)
        self.assertIn("registration", joined)
        self.assertIn("endpoint", joined)
        self.assertIn("authentication", joined)
        self.assertIn("timezone", joined)
        self.assertIn("licence", joined)

    def test_nasa_blockers_name_earthdata_gate(self):
        joined = " ".join(NASAIMERGAdapter.blockers)
        self.assertIn("Earthdata Login", joined)
        self.assertIn("GESDISC", joined)
        self.assertIn("no numeric IMERG sample", joined)

    def test_reliefweb_blockers_name_appname_gate(self):
        joined = " ".join(ReliefWebAdapter.blockers)
        self.assertIn("appname", joined)
        self.assertIn("redistribution restricted", joined)


class TestReplay(unittest.TestCase):
    def test_replay_relabels_and_preserves_identity_and_times(self):
        original = delayed_event()
        replayed = replay_event(original, ingested_at=REPLAY_AT)
        self.assertEqual(replayed.data_mode, DataMode.HISTORICAL_REPLAY)
        self.assertEqual(replayed.event_id, original.event_id)
        self.assertEqual(replayed.observed_at, OBSERVED)
        self.assertEqual(replayed.published_at, PUBLISHED)
        self.assertEqual(replayed.ingested_at, REPLAY_AT)
        self.assertIn("historical replay; not live data", replayed.provenance)
        # Original is untouched (frozen envelope).
        self.assertEqual(original.data_mode, DataMode.DELAYED)
        self.assertEqual(original.ingested_at, INGESTED)

    def test_replay_is_idempotent_in_provenance_note(self):
        once = replay_event(delayed_event(), ingested_at=REPLAY_AT)
        twice = replay_event(once, ingested_at=REPLAY_AT + timedelta(days=1))
        self.assertEqual(twice.provenance.count("historical replay"), 1)

    def test_replay_rejects_synthetic_and_non_historical_times(self):
        with self.assertRaises(ValidationError):
            replay_event(synthetic_event(), ingested_at=REPLAY_AT)
        with self.assertRaises(ValidationError):  # ingestion not after observation
            replay_event(delayed_event(), ingested_at=OBSERVED)
        with self.assertRaises(ValidationError):  # naive ingestion time
            replay_event(delayed_event(), ingested_at=datetime(2026, 6, 1))

    def test_replay_iterator_and_json_lines(self):
        events = [delayed_event(source_record_id="unit-test-record-1"),
                  delayed_event(source_record_id="unit-test-record-2")]
        replayed = list(replay_events(events, ingested_at=REPLAY_AT))
        self.assertEqual([e.source_record_id for e in replayed],
                         ["unit-test-record-1", "unit-test-record-2"])
        self.assertTrue(all(e.data_mode is DataMode.HISTORICAL_REPLAY
                            for e in replayed))

        lines = [events[0].to_json(), "", events[1].to_json()]
        from_lines = list(replay_json_lines(lines, ingested_at=REPLAY_AT))
        self.assertEqual(len(from_lines), 2)
        with self.assertRaises(ValidationError):
            list(replay_json_lines(["{not json"], ingested_at=REPLAY_AT))


if __name__ == "__main__":
    unittest.main()
