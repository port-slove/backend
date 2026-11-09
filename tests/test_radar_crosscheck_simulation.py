import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.radar_crosscheck_simulation import CrosscheckInput, crosscheck


class RadarCrosscheckTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.position = dict(latitude_deg=0.0, longitude_deg=0.0, observed_at=self.now, received_at=self.now)
        self.data = dict(ship_id="S", ais=self.position, radar=self.position,
                         max_distance_nm=1.0, max_time_difference_seconds=60.0)

    def calculate(self, **changes):
        return crosscheck(CrosscheckInput(**{**self.data, **changes}), self.now)

    def test_match_does_not_independently_verify_position(self):
        result = self.calculate()
        self.assertEqual((result.status, result.distance_nm), ("match", 0))
        self.assertEqual((result.source_mode, result.position_status, result.recommendation_status),
                         ("simulation", "unverified", "held"))

    def test_distance_threshold_and_timestamp_boundary(self):
        radar = {**self.position, "longitude_deg": 0.1}
        mismatch = self.calculate(radar=radar)
        self.assertEqual(mismatch.status, "mismatch")
        self.assertGreater(mismatch.distance_nm, 6)
        self.assertEqual(self.calculate(radar=radar, max_distance_nm=mismatch.distance_nm).status, "match")
        boundary = {**self.position, "observed_at": self.now - timedelta(seconds=60)}
        self.assertEqual(self.calculate(radar=boundary).status, "match")
        outside = {**self.position, "observed_at": self.now - timedelta(seconds=61)}
        result = self.calculate(radar=outside)
        self.assertEqual((result.status, result.reason, result.distance_nm),
                         ("inconclusive", "observation_times_too_far_apart", None))

    def test_invalid_coordinate_and_future_receipt(self):
        with self.assertRaises(ValidationError):
            self.calculate(radar={**self.position, "latitude_deg": 91.0})
        result = self.calculate(radar={**self.position, "received_at": self.now + timedelta(seconds=1)})
        self.assertEqual((result.status, result.reason), ("unavailable", "received_in_future"))

    def test_http_response_is_simulation(self):
        now = datetime.now(timezone.utc) - timedelta(seconds=1)
        position = {**self.position, "observed_at": now.isoformat(), "received_at": now.isoformat()}
        body = {**self.data, "ais": position, "radar": position}
        response = TestClient(app).post("/v1/simulation/radar-crosscheck", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["source_mode"], response.json()["position_status"]),
                         ("simulation", "unverified"))


if __name__ == "__main__":
    unittest.main()
