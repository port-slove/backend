import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.vessel_history_simulation import VesselHistoryInput, query_vessel_history


class VesselHistoryTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.details = dict(ship_id="S", ship_type="container", length_m=100.0, draft_m=8.0,
                            mmsi=None, observed_at=self.now, received_at=self.now)
        self.sample = dict(observed_at=self.now - timedelta(hours=1), received_at=self.now - timedelta(hours=1),
                           latitude_deg=35.0, longitude_deg=129.0, provider_valid=True, sog_kn=4.0)
        self.data = dict(details=self.details, starts_at=self.now - timedelta(hours=2), ends_at=self.now,
                         observations=[self.sample])

    def query(self, **changes):
        return query_vessel_history(VesselHistoryInput(**{**self.data, **changes}), self.now)

    def test_sort_keeps_duplicate_observations_and_original_indices(self):
        old = {**self.sample, "observed_at": self.now - timedelta(hours=2),
               "received_at": self.now - timedelta(hours=2)}
        result = self.query(observations=[self.sample, old, self.sample])
        self.assertEqual([item.original_index for item in result.observations], [1, 0, 2])
        self.assertEqual(result.inputs.details.ship_id, "S")
        self.assertEqual((result.source_mode, result.recommendation_status), ("simulation", "held"))
        self.assertTrue(all(item.position_status == "unverified" for item in result.observations))

    def test_invalid_coordinates_and_provider_are_not_mappable(self):
        bad = {**self.sample, "latitude_deg": 91.0}
        invalid = {**self.sample, "provider_valid": False}
        result = self.query(observations=[bad, invalid])
        self.assertEqual([item.position_status for item in result.observations], ["invalid", "invalid"])
        self.assertFalse(any(item.position_available for item in result.observations))

    def test_window_and_future_input_are_explicit(self):
        self.assertEqual(self.query(starts_at=self.now - timedelta(hours=3)).reason, "outside_replay_horizon")
        future = {**self.sample, "received_at": self.now + timedelta(seconds=1)}
        self.assertEqual(self.query(observations=[future]).reason, "received_in_future")
        with self.assertRaises(ValidationError):
            self.query(starts_at=self.now, ends_at=self.now - timedelta(seconds=1))

    def test_http_endpoint_is_simulation_only(self):
        now = datetime.now(timezone.utc)
        body = {"details": {**self.details, "observed_at": (now - timedelta(seconds=1)).isoformat(),
                             "received_at": (now - timedelta(seconds=1)).isoformat()},
                "starts_at": (now - timedelta(hours=1)).isoformat(),
                "ends_at": (now - timedelta(seconds=1)).isoformat(), "observations": []}
        response = TestClient(app).post("/v1/simulation/vessel-history", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["source_mode"], "simulation")
        self.assertEqual(response.json()["observations"], [])


if __name__ == "__main__":
    unittest.main()
