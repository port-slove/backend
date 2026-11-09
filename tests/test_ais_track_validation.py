import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.ais_track_validation import AisTrackInput, validate_ais_track
from app.api.main import app


class AisTrackValidationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, 2, tzinfo=timezone.utc)
        self.first = dict(observed_at=self.now - timedelta(hours=1), received_at=self.now - timedelta(hours=1),
                          latitude_deg=0.0, longitude_deg=0.0, provider_valid=True)
        self.second = dict(observed_at=self.now, received_at=self.now, latitude_deg=0.0, longitude_deg=0.1,
                           provider_valid=True)
        self.base = dict(ship_id="SIM", max_speed_kn=10.0, samples=[self.first, self.second])

    def check(self, **changes):
        return validate_ais_track(AisTrackInput(**{**self.base, **changes}), self.now)

    def test_normal_minimum_speed_does_not_verify_position(self):
        result = self.check()
        self.assertFalse(result.has_anomaly)
        self.assertGreater(result.checks[1].speed_from_previous_kn, 6)
        self.assertLess(result.checks[1].speed_from_previous_kn, 6.1)
        self.assertEqual((result.source_mode, result.position_status, result.recommendation_status),
                         ("simulation", "unverified", "held"))
        self.assertEqual(result.inputs.samples[0].latitude_deg, self.first["latitude_deg"])

    def test_impossible_speed_duplicate_and_conflict_are_distinct(self):
        self.assertIn("minimum_speed_exceeds_limit", self.check(max_speed_kn=1.0).checks[1].reason_codes)
        duplicate = self.check(samples=[self.first, self.first])
        self.assertEqual(duplicate.checks[1].reason_codes, ["duplicate_observation"])
        self.assertFalse(duplicate.has_anomaly)
        conflict = self.check(samples=[self.first, {**self.first, "longitude_deg": 1.0}])
        self.assertIn("conflicting_same_time", conflict.checks[1].reason_codes)
        self.assertTrue(conflict.has_anomaly)

    def test_out_of_order_unavailable_and_invalid_source(self):
        reversed_data = self.check(samples=[self.second, self.first])
        self.assertIn("timestamp_out_of_order", reversed_data.checks[1].reason_codes)
        self.assertIn("receipt_out_of_order", reversed_data.checks[1].reason_codes)
        missing = self.check(samples=[self.first, {**self.second, "latitude_deg": 91.0}])
        self.assertIn("position_unavailable", missing.checks[1].reason_codes)
        self.assertIsNone(missing.checks[1].speed_from_previous_kn)
        invalid = self.check(samples=[{**self.first, "provider_valid": False}, self.second])
        self.assertIn("provider_marked_invalid", invalid.checks[0].reason_codes)
        self.assertIsNone(invalid.checks[1].speed_from_previous_kn)

    def test_future_receipt_is_unavailable(self):
        result = self.check(samples=[{**self.second, "received_at": self.now + timedelta(seconds=1)}])
        self.assertEqual((result.status, result.reason, result.has_anomaly),
                         ("unavailable", "received_in_future", None))

    def test_http_endpoint_uses_simulation(self):
        now = datetime.now(timezone.utc) - timedelta(seconds=1)
        record = {**self.first, "observed_at": now.isoformat(), "received_at": now.isoformat()}
        response = TestClient(app).post("/v1/simulation/ais-track-validation",
                                       json={"ship_id": "SIM", "max_speed_kn": 10.0, "samples": [record]})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["source_mode"], response.json()["position_status"]),
                         ("simulation", "unverified"))


if __name__ == "__main__":
    unittest.main()
