"""Unit tests for the event envelope and payload validators.

ALL fixtures are SYNTHETIC unit-test data only: invented station ids,
values, products, and example.invalid URLs. Nothing here is a real
station, observation, report, or result.
"""

import unittest
from datetime import datetime, timedelta, timezone

from common.events import DataMode, EventEnvelope, InMemoryDedupStore, compute_event_id
from common.validation import (
    ValidationError,
    accumulate_half_hourly_rates_mm,
    half_hourly_rate_to_accumulation_mm,
    validate_flood_report,
    validate_rainfall_observation,
    validate_river_observation,
)

UTC = timezone.utc
OBSERVED = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)      # synthetic instant
PUBLISHED = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)    # synthetic instant
INGESTED = datetime(2026, 1, 1, 11, 0, tzinfo=UTC)     # synthetic instant


def synthetic_river_payload(**overrides):
    payload = {
        "station_id": "SYNTHETIC-STATION-1",
        "station_name": "Synthetic Station One",
        "flow_m3s": 100.0,
        "water_level_m": 1.25,
        "datum": "station_datum",
        "bankfull_flow_m3s": 200.0,
        "qmed_flow_m3s": 150.0,
        "q05_flow_m3s": 90.0,
        "water_day": "2026-01-01",
        "is_tidal": False,
    }
    payload |= overrides
    return payload


def synthetic_river_event(**overrides):
    kwargs = dict(
        source="synthetic_test_source",
        source_record_id="synthetic-record-1",
        event_type="river_observation",
        observed_at=OBSERVED,
        published_at=PUBLISHED,
        ingested_at=INGESTED,
        data_mode=DataMode.SYNTHETIC_TEST,
        payload=synthetic_river_payload(),
        provenance="SYNTHETIC unit-test fixture only; not real data",
        licence_note="synthetic fixture; no licence applies",
    )
    kwargs |= overrides
    return EventEnvelope(**kwargs)


class TestEnvelope(unittest.TestCase):
    def test_deterministic_event_id_ignores_ingestion_and_payload(self):
        a = synthetic_river_event()
        b = synthetic_river_event(
            ingested_at=INGESTED + timedelta(days=30),
            payload=synthetic_river_payload(water_level_m=9.99),
        )
        self.assertEqual(a.event_id, b.event_id)
        self.assertEqual(
            a.event_id,
            compute_event_id("synthetic_test_source", "synthetic-record-1",
                             "river_observation", OBSERVED),
        )
        different = synthetic_river_event(source_record_id="synthetic-record-2")
        self.assertNotEqual(a.event_id, different.event_id)

    def test_tampered_event_id_rejected(self):
        with self.assertRaises(ValidationError):
            synthetic_river_event(event_id="evt_" + "0" * 64)

    def test_canonical_json_round_trip(self):
        event = synthetic_river_event()
        text = event.to_json()
        self.assertEqual(text, event.to_json())  # deterministic
        self.assertLess(text.index('"data_mode"'), text.index('"event_id"'))  # sorted
        restored = EventEnvelope.from_json(text)
        self.assertEqual(restored.event_id, event.event_id)
        self.assertEqual(restored.to_json(), text)
        self.assertEqual(restored.data_mode, DataMode.SYNTHETIC_TEST)
        self.assertEqual(restored.observed_at, OBSERVED)
        self.assertEqual(restored.published_at, PUBLISHED)
        self.assertEqual(restored.ingested_at, INGESTED)

    def test_timestamps_canonicalised_to_utc(self):
        plus_six = timezone(timedelta(hours=6))
        event = synthetic_river_event(observed_at=OBSERVED.astimezone(plus_six))
        self.assertIn('"observed_at":"2026-01-01T09:00:00+00:00"', event.to_json())

    def test_naive_timestamps_rejected(self):
        with self.assertRaises(ValidationError):
            synthetic_river_event(observed_at=datetime(2026, 1, 1, 9, 0))
        data = synthetic_river_event().to_dict()
        data["ingested_at"] = "2026-01-01T11:00:00"  # no offset
        with self.assertRaises(ValidationError):
            EventEnvelope.from_dict(data)

    def test_time_ordering_enforced(self):
        with self.assertRaises(ValidationError):  # published before observed
            synthetic_river_event(published_at=OBSERVED - timedelta(hours=1))
        with self.assertRaises(ValidationError):  # ingested before published
            synthetic_river_event(ingested_at=PUBLISHED - timedelta(minutes=1))

    def test_replay_mislabelled_live_rejected(self):
        # Stale ingestion claimed as live.
        with self.assertRaises(ValidationError):
            synthetic_river_event(
                source="some_source", data_mode=DataMode.LIVE,
                provenance="historical records",
                ingested_at=OBSERVED + timedelta(days=7),
            )
        # Provenance admits replay but mode says live.
        with self.assertRaises(ValidationError):
            synthetic_river_event(
                source="some_source", data_mode=DataMode.LIVE,
                provenance="historical replay batch",
            )

    def test_synthetic_cannot_pass_as_real_and_vice_versa(self):
        with self.assertRaises(ValidationError):
            synthetic_river_event(data_mode=DataMode.DELAYED)
        with self.assertRaises(ValidationError):
            synthetic_river_event(source="some_source",
                                  provenance="ordinary provenance")

    def test_missing_envelope_fields_rejected(self):
        data = synthetic_river_event().to_dict()
        del data["licence_note"]
        with self.assertRaises(ValidationError):
            EventEnvelope.from_dict(data)
        with self.assertRaises(ValidationError):
            EventEnvelope.from_json("{not json")
        with self.assertRaises(ValidationError):
            EventEnvelope.from_json('["not", "an", "object"]')


class TestRiverPayload(unittest.TestCase):
    def test_valid_without_coordinates(self):
        validate_river_observation(synthetic_river_payload())

    def test_datum_required_for_levels(self):
        payload = synthetic_river_payload()
        del payload["datum"]
        with self.assertRaises(ValidationError):
            validate_river_observation(payload)

    def test_missing_measurement_never_becomes_zero(self):
        # Neither flow nor level: rejected, never treated as zero.
        with self.assertRaises(ValidationError):
            validate_river_observation(
                synthetic_river_payload(flow_m3s=None, water_level_m=None))
        # Sentinel strings are not numbers.
        for missing in ("-", "", "null"):
            with self.assertRaises(ValidationError, msg=repr(missing)):
                validate_river_observation(synthetic_river_payload(flow_m3s=missing))

    def test_flow_only_needs_no_datum_and_thresholds_positive(self):
        payload = synthetic_river_payload(water_level_m=None)
        del payload["datum"]
        validate_river_observation(payload)
        for field in ("bankfull_flow_m3s", "qmed_flow_m3s", "q05_flow_m3s"):
            with self.assertRaises(ValidationError, msg=field):
                validate_river_observation(synthetic_river_payload(**{field: 0}))
        with self.assertRaises(ValidationError):
            validate_river_observation(synthetic_river_payload(flow_m3s=-1.0))

    def test_coordinates_optional_but_paired_and_ranged(self):
        validate_river_observation(synthetic_river_payload(latitude=10.0, longitude=20.0))
        with self.assertRaises(ValidationError):
            validate_river_observation(synthetic_river_payload(latitude=10.0))
        with self.assertRaises(ValidationError):
            validate_river_observation(synthetic_river_payload(latitude=91.0, longitude=20.0))
        with self.assertRaises(ValidationError):
            validate_river_observation(synthetic_river_payload(latitude=10.0, longitude=-181.0))


class TestRainfallPayload(unittest.TestCase):
    def synthetic_rainfall(self, **overrides):
        payload = {"value": 4.0, "unit": "mm/hr",
                   "product": "SYNTHETIC_PRODUCT", "run": "synthetic"}
        payload |= overrides
        return payload

    def test_valid_and_explicit_unit_product_run(self):
        validate_rainfall_observation(self.synthetic_rainfall())
        for field in ("unit", "product", "run"):
            payload = self.synthetic_rainfall()
            del payload[field]
            with self.assertRaises(ValidationError, msg=field):
                validate_rainfall_observation(payload)

    def test_negative_and_unknown_unit_rejected(self):
        with self.assertRaises(ValidationError):
            validate_rainfall_observation(self.synthetic_rainfall(value=-0.1))
        with self.assertRaises(ValidationError):
            validate_rainfall_observation(self.synthetic_rainfall(unit="inches"))
        with self.assertRaises(ValidationError):  # accumulation needs its period
            validate_rainfall_observation(self.synthetic_rainfall(unit="mm"))
        validate_rainfall_observation(
            self.synthetic_rainfall(unit="mm", accumulation_period_hours=0.5))

    def test_half_hour_accumulation_conversion(self):
        # 4 mm/hr over half an hour is 2 mm, not 4 mm.
        self.assertEqual(half_hourly_rate_to_accumulation_mm(4.0), 2.0)
        self.assertEqual(accumulate_half_hourly_rates_mm([4.0, 2.0, 0.0]), 3.0)
        with self.assertRaises(ValidationError):
            half_hourly_rate_to_accumulation_mm(-1.0)


class TestFloodReportPayload(unittest.TestCase):
    def synthetic_report(self, **overrides):
        payload = {
            "title": "Synthetic flood report (unit-test fixture)",
            "source_organization": "Synthetic Example Organisation",
            "original_url": "https://example.invalid/synthetic-report",
            "published_at": "2026-01-01T10:00:00+00:00",
        }
        payload |= overrides
        return payload

    def test_required_citation_fields(self):
        validate_flood_report(self.synthetic_report())
        for field in ("title", "source_organization", "original_url", "published_at"):
            payload = self.synthetic_report()
            del payload[field]
            with self.assertRaises(ValidationError, msg=field):
                validate_flood_report(payload)
        with self.assertRaises(ValidationError):
            validate_flood_report(self.synthetic_report(original_url="not-a-url"))
        with self.assertRaises(ValidationError):  # naive publication time
            validate_flood_report(self.synthetic_report(published_at="2026-01-01T10:00:00"))

    def test_envelope_publication_time_matches_payload(self):
        event = EventEnvelope(
            source="synthetic_test_source",
            source_record_id="synthetic-report-1",
            event_type="flood_report",
            observed_at=OBSERVED,
            ingested_at=INGESTED,
            data_mode=DataMode.SYNTHETIC_TEST,
            payload=self.synthetic_report(),
            provenance="SYNTHETIC unit-test fixture only; not real data",
            licence_note="synthetic fixture; no licence applies",
        )
        self.assertEqual(event.published_at, PUBLISHED)  # filled from payload
        with self.assertRaises(ValidationError):
            EventEnvelope(
                source="synthetic_test_source",
                source_record_id="synthetic-report-1",
                event_type="flood_report",
                observed_at=OBSERVED,
                published_at=PUBLISHED + timedelta(hours=1),
                ingested_at=INGESTED + timedelta(hours=2),
                data_mode=DataMode.SYNTHETIC_TEST,
                payload=self.synthetic_report(),
                provenance="SYNTHETIC unit-test fixture only; not real data",
                licence_note="synthetic fixture; no licence applies",
            )


class TestDedupStore(unittest.TestCase):
    def test_seen_or_add(self):
        store = InMemoryDedupStore()
        self.assertFalse(store.seen_or_add("evt_a"))
        self.assertTrue(store.seen_or_add("evt_a"))
        self.assertIn("evt_a", store)
        self.assertEqual(len(store), 1)
        store.clear()
        self.assertEqual(len(store), 0)


if __name__ == "__main__":
    unittest.main()
