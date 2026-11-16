import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from app.ais_live import PORT_BOXES, AisLiveCollector, parse_box
from app.ais_store import AisObservationStore


def _report(mmsi=123456789, lat=37.45, lon=126.6, valid=True):
    return {
        "MessageType": "PositionReport",
        "MetaData": {"MMSI": mmsi, "time_utc": "2026-11-16 01:02:03.000000000 +0000 UTC"},
        "Message": {
            "PositionReport": {
                "UserID": mmsi,
                "Valid": valid,
                "Latitude": lat,
                "Longitude": lon,
                "Sog": 7.5,
                "Cog": 81.0,
                "Timestamp": 10,
            }
        },
    }


class AisObservationStoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "ais.sqlite"
        self.store = AisObservationStore(self.db_path)
        self.now = datetime(2026, 11, 16, 10, 0, tzinfo=timezone(timedelta(hours=9)))

    def tearDown(self):
        self._tmp.cleanup()

    def _rows(self):
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(r) for r in conn.execute("SELECT * FROM ais_observations ORDER BY id")]

    def test_collector_persists_raw_observation_in_utc_with_live_mode(self):
        collector = AisLiveCollector(
            "fake-key", parse_box(PORT_BOXES["incheon"]), None, store=self.store, port_code="incheon"
        )
        collector.ingest(json.dumps(_report()), self.now)
        rows = self._rows()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["port_code"], "incheon")
        self.assertEqual(row["mmsi"], 123456789)
        self.assertEqual(row["received_at_utc"], "2026-11-16T01:00:00+00:00")
        self.assertEqual((row["latitude"], row["longitude"]), (37.45, 126.6))
        self.assertEqual((row["sog_kn"], row["cog_deg"]), (7.5, 81.0))
        self.assertEqual(row["provider_valid"], 1)
        self.assertEqual(row["position_status"], "unverified")
        self.assertEqual(json.loads(row["reason_codes"]), ["position_not_independently_verified"])
        self.assertEqual((row["source"], row["source_mode"]), ("aisstream", "live"))
        self.assertEqual(row["provider_time_utc"], "2026-11-16 01:02:03.000000000 +0000 UTC")

    def test_invalid_and_non_position_frames_are_not_persisted(self):
        collector = AisLiveCollector(
            "fake-key", parse_box(PORT_BOXES["incheon"]), None, store=self.store, port_code="incheon"
        )
        collector.ingest(json.dumps({"MessageType": "SubscriptionConfirmation"}), self.now)
        collector.ingest(b"not json", self.now)
        collector.ingest(json.dumps({"MessageType": "PositionReport", "MetaData": {}}), self.now)
        self.assertEqual(self.store.count(), 0)

    def test_out_of_range_but_schema_valid_position_is_stored_as_invalid(self):
        collector = AisLiveCollector(
            "fake-key", parse_box(PORT_BOXES["incheon"]), None, store=self.store, port_code="incheon"
        )
        collector.ingest(json.dumps(_report(lat=91.0)), self.now)
        rows = self._rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["position_status"], "invalid")

    def test_storage_failure_keeps_live_snapshot_and_counts_loss(self):
        collector = AisLiveCollector(
            "fake-key", parse_box(PORT_BOXES["incheon"]), None, store=self.store, port_code="incheon"
        )
        with patch.object(self.store, "insert", side_effect=sqlite3.OperationalError("disk I/O")):
            collector.ingest(json.dumps(_report()), self.now)
        self.assertIn(123456789, collector.records)
        self.assertEqual(collector.storage_error_count, 1)
        self.assertEqual(self.store.count(), 0)

    def test_naive_received_time_is_rejected_without_writing(self):
        with self.assertRaises(ValueError):
            self.store.insert(
                port_code="incheon",
                received_at=datetime(2026, 11, 16),
                report=_parsed(),
                position_status="unverified",
                reason_codes=[],
            )
        self.assertEqual(self.store.count(), 0)

    def test_count_separates_ports(self):
        collector_a = AisLiveCollector(
            "k", parse_box(PORT_BOXES["incheon"]), None, store=self.store, port_code="incheon"
        )
        collector_b = AisLiveCollector(
            "k", parse_box(PORT_BOXES["busan"]), None, store=self.store, port_code="busan"
        )
        collector_a.ingest(json.dumps(_report(mmsi=111111111)), self.now)
        collector_b.ingest(json.dumps(_report(mmsi=222222222, lat=35.1, lon=129.0)), self.now)
        self.assertEqual(self.store.count("incheon"), 1)
        self.assertEqual(self.store.count("busan"), 1)
        self.assertEqual(self.store.count(), 2)

    def test_schema_creation_is_idempotent(self):
        AisObservationStore(self.db_path)
        AisObservationStore(self.db_path)
        self.assertEqual(self.store.count(), 0)


def _parsed():
    from app.ais_simulation import AisStreamPosition

    return AisStreamPosition.model_validate(_report())


class PortPresetTests(unittest.TestCase):
    def test_port_presets_are_valid_bounding_boxes(self):
        for code, box in PORT_BOXES.items():
            with self.subTest(port=code):
                parsed = parse_box(box)
                self.assertLess(parsed[0][0], parsed[1][0])
                self.assertLess(parsed[0][1], parsed[1][1])

    def test_incheon_is_reference_port_and_contains_incheon_coordinates(self):
        (min_lat, min_lon), (max_lat, max_lon) = parse_box(PORT_BOXES["incheon"])
        self.assertTrue(min_lat <= 37.45 <= max_lat)
        self.assertTrue(min_lon <= 126.6 <= max_lon)


if __name__ == "__main__":
    unittest.main()
