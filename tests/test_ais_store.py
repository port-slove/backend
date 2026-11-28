import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.ais_live import PORT_BOXES, parse_box
from app.ais_simulation import AisStreamPosition, inspect_position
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


def _store_report(store, port_code, raw, received_at):
    """Store one raw report the same way the State Consumer does: status comes from inspect_position."""
    parsed = AisStreamPosition.model_validate(raw)
    inspected = inspect_position(parsed, received_at)
    store.insert(
        port_code=port_code,
        received_at=received_at,
        report=parsed,
        position_status=inspected.position_status,
        reason_codes=inspected.reason_codes,
    )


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

    def test_raw_observation_is_stored_in_utc_with_live_mode(self):
        _store_report(self.store, "incheon", _report(), self.now)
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

    def test_out_of_range_but_schema_valid_position_is_stored_as_invalid(self):
        _store_report(self.store, "incheon", _report(lat=91.0), self.now)
        rows = self._rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["position_status"], "invalid")

    def test_naive_received_time_is_rejected_without_writing(self):
        with self.assertRaises(ValueError):
            self.store.insert(
                port_code="incheon",
                received_at=datetime(2026, 11, 16),
                report=AisStreamPosition.model_validate(_report()),
                position_status="unverified",
                reason_codes=[],
            )
        self.assertEqual(self.store.count(), 0)

    def test_count_separates_ports(self):
        _store_report(self.store, "incheon", _report(mmsi=111111111), self.now)
        _store_report(self.store, "busan", _report(mmsi=222222222, lat=35.1, lon=129.0), self.now)
        self.assertEqual(self.store.count("incheon"), 1)
        self.assertEqual(self.store.count("busan"), 1)
        self.assertEqual(self.store.count(), 2)

    def test_schema_creation_is_idempotent(self):
        AisObservationStore(self.db_path)
        AisObservationStore(self.db_path)
        self.assertEqual(self.store.count(), 0)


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
