import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.api.main import app
from app.vessel_details_simulation import VesselDetailsInput, analyze_vessel


class VesselDetailsTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, 2, tzinfo=timezone.utc)
        self.first = dict(observed_at=self.now - timedelta(hours=1), received_at=self.now - timedelta(hours=1),
                          latitude_deg=0.0, longitude_deg=0.0, provider_valid=True, sog_kn=5.0)
        self.latest = dict(observed_at=self.now, received_at=self.now, latitude_deg=0.0, longitude_deg=0.1,
                           provider_valid=True, sog_kn=5.0)
        self.track = dict(ship_id="S", max_speed_kn=10.0, samples=[self.first, self.latest])
        self.data = dict(analysis={"track": self.track, "radar": None}, navigation_state="sailing")

    def analyze(self, **changes):
        return analyze_vessel(VesselDetailsInput(**{**self.data, **changes}), self.now)

    def test_details_and_map_share_the_same_snapshot_and_remain_held(self):
        result = self.analyze()
        self.assertEqual(result.status, "available")
        self.assertEqual(result.map_item.vessel.ship_id, result.analysis.inputs.track.ship_id)
        self.assertEqual(result.map_item.vessel.observed_at, result.analysis.inputs.track.samples[-1].observed_at)
        self.assertEqual(result.computed_at, result.analysis.computed_at)
        self.assertEqual((result.map_item.display_state, result.recommendation_status), ("needs_verification", "held"))
        self.assertEqual(result.map_item.vessel.reliability_score, result.analysis.reliability.score)

    def test_confirmed_anomaly_and_missing_evidence(self):
        fast = {**self.track, "max_speed_kn": 1.0}
        result = self.analyze(analysis={"track": fast, "radar": None})
        self.assertEqual((result.map_item.alert_status, result.map_item.marker_hint), ("alert", "red_diamond"))
        one = {**self.track, "samples": [self.latest]}
        result = self.analyze(analysis={"track": one, "radar": None})
        self.assertEqual((result.analysis.reliability.score, result.map_item.alert_status), (None, "unknown"))

    def test_invalid_coordinates_are_not_mapped_and_future_input_is_unavailable(self):
        invalid = {**self.latest, "latitude_deg": 91.0}
        result = self.analyze(analysis={"track": {**self.track, "samples": [self.first, invalid]}, "radar": None})
        self.assertFalse(result.map_item.position_available)
        self.assertIsNone(result.map_item.vessel.latitude_deg)
        self.assertEqual(result.map_item.alert_status, "alert")
        future = {**self.latest, "received_at": self.now + timedelta(seconds=1)}
        result = self.analyze(analysis={"track": {**self.track, "samples": [future]}, "radar": None})
        self.assertEqual((result.status, result.map_item), ("unavailable", None))

    def test_http_is_simulation(self):
        now = datetime.now(timezone.utc) - timedelta(seconds=1)
        sample = {**self.latest, "observed_at": now.isoformat(), "received_at": now.isoformat()}
        body = {"analysis": {"track": {**self.track, "samples": [sample]}, "radar": None},
                "navigation_state": "sailing"}
        response = TestClient(app).post("/v1/simulation/vessel-details", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["source_mode"], "simulation")


if __name__ == "__main__":
    unittest.main()
