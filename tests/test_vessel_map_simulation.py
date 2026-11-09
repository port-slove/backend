import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.vessel_map_simulation import VesselMapInput, build_vessel_map


class VesselMapTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.ship = dict(ship_id="S", observed_at=self.now, received_at=self.now, latitude_deg=35.0,
                         longitude_deg=129.0, position_status="verified", navigation_state="sailing",
                         reliability_score=40, track_anomaly=False)

    def build(self, ships):
        return build_vessel_map(VesselMapInput(vessels=ships), self.now)

    def test_position_state_and_red_marker_are_separate(self):
        ships = [self.ship, {**self.ship, "ship_id": "A", "position_status": "unverified", "reliability_score": 39},
                 {**self.ship, "ship_id": "B", "navigation_state": "anchored", "track_anomaly": True}]
        result = self.build(ships)
        self.assertEqual([item.vessel.ship_id for item in result.vessels], ["A", "B", "S"])
        self.assertEqual((result.vessels[0].display_state, result.vessels[0].marker_hint),
                         ("needs_verification", "red_diamond"))
        self.assertEqual((result.vessels[1].display_state, result.vessels[1].alert_status), ("anchored", "alert"))
        self.assertEqual((result.vessels[2].display_state, result.vessels[2].alert_status), ("sailing", "none"))

    def test_missing_position_and_unknown_alert_are_not_invented(self):
        ship = {**self.ship, "latitude_deg": None, "longitude_deg": None, "reliability_score": None}
        item = self.build([ship]).vessels[0]
        self.assertFalse(item.position_available)
        self.assertEqual(item.alert_status, "unknown")
        self.assertIsNone(item.marker_hint)

    def test_invalid_and_future_input(self):
        with self.assertRaises(ValidationError):
            self.build([{**self.ship, "latitude_deg": None}])
        with self.assertRaises(ValidationError):
            self.build([self.ship, self.ship])
        result = self.build([{**self.ship, "received_at": self.now + timedelta(seconds=1)}])
        self.assertEqual((result.status, result.reason, result.vessels), ("unavailable", "received_in_future", []))

    def test_http_output_is_simulation_only(self):
        now = datetime.now(timezone.utc) - timedelta(seconds=1)
        ship = {**self.ship, "observed_at": now.isoformat(), "received_at": now.isoformat()}
        response = TestClient(app).post("/v1/simulation/vessel-map", json={"vessels": [ship]})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["source_mode"], "simulation")


if __name__ == "__main__":
    unittest.main()
