import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.radar_input_simulation import RadarBatchInput, ingest_radar_batch


class RadarInputTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.item = dict(sensor_id="RADAR-SIM", object_id="O", observed_at=self.now, received_at=self.now,
                         latitude_deg=35.0, longitude_deg=129.0, speed_kn=2.0, course_deg=90.0)

    def ingest(self, objects):
        return ingest_radar_batch(RadarBatchInput(objects=objects), self.now)

    def test_preserves_original_order_and_does_not_match_ship(self):
        result = self.ingest([self.item, self.item])
        self.assertEqual([item.original_index for item in result.objects], [0, 1])
        self.assertEqual(result.objects[0].object.speed_kn, 2)
        self.assertEqual((result.source_mode, result.objects[0].position_status,
                          result.objects[0].ship_association), ("simulation", "unverified", "unknown"))

    def test_missing_measurements_are_not_zeroed(self):
        missing = {**self.item, "latitude_deg": None, "longitude_deg": None, "speed_kn": None, "course_deg": None}
        item = self.ingest([missing]).objects[0]
        self.assertEqual((item.position_available, item.position_status), (False, "unavailable"))
        self.assertIsNone(item.object.speed_kn)
        with self.assertRaises(ValidationError):
            self.ingest([{**self.item, "latitude_deg": None}])

    def test_future_and_time_order(self):
        future = self.ingest([{**self.item, "received_at": self.now + timedelta(seconds=1)}])
        self.assertEqual((future.status, future.reason, future.objects), ("unavailable", "received_in_future", []))
        with self.assertRaises(ValidationError):
            self.ingest([{**self.item, "observed_at": self.now + timedelta(seconds=1)}])

    def test_http_is_simulation_only(self):
        now = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        item = {**self.item, "observed_at": now, "received_at": now}
        response = TestClient(app).post("/v1/simulation/radar-objects", json={"objects": [item]})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["source_mode"], "simulation")


if __name__ == "__main__":
    unittest.main()
