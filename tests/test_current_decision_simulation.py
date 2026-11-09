import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.current_decision_simulation import CurrentDecisionInput, decide_with_current


class CurrentDecisionTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.navigation = dict(ship_id="S", position_status="verified", observed_at=self.now, received_at=self.now,
                               distance_nm=100.0, current_speed_kn=20.0, wind_speed_mps=0.0,
                               wind_incidence_deg=0.0, wave_height_m=0.0)
        self.current = dict(station_id="SIM-STATION", observed_at=self.now, received_at=self.now,
                            speed_mps=1.0, direction_deg=0.0, direction_convention="towards", course_deg=0.0)
        self.berth = dict(berth_id="A", available_at=self.now + timedelta(hours=8), max_length_m=200.0,
                          max_draft_m=10.0, allowed_ship_types=["container"])
        self.data = dict(navigation=self.navigation, current=self.current, ship_type="container", length_m=100.0,
                         draft_m=8.0, candidates=[self.berth], min_speed_kn=5.0, max_speed_kn=22.0,
                         fuel_reference_speed_kn=10.0, fuel_reference_t_per_hour=10.0,
                         anchorage_fuel_t_per_hour=1.0, co2_t_per_fuel_t=3.0)

    def decide(self, **changes):
        return decide_with_current(CurrentDecisionInput(**{**self.data, **changes}), self.now)

    def test_current_component_flows_to_same_snapshot_eta_and_jit(self):
        result = self.decide()
        self.assertEqual(result.status, "available")
        self.assertAlmostEqual(result.current.current_along_track_kn, 3600 / 1852)
        self.assertEqual(result.decision.inputs.navigation.current_along_track_kn, result.current.current_along_track_kn)
        self.assertEqual(result.decision.eta_result.eta, result.decision.jit_result.eta)
        self.assertEqual(result.decision.berth_result.target_eta, result.decision.jit_result.target_eta)
        self.assertEqual(result.computed_at, result.current.computed_at)
        self.assertEqual(result.computed_at, result.decision.computed_at)

    def test_missing_current_and_unverified_position_do_not_create_advice(self):
        missing = self.decide(current={**self.current, "speed_mps": None})
        self.assertEqual((missing.status, missing.reason, missing.decision), ("unavailable", "current_unavailable", None))
        held = self.decide(navigation={**self.navigation, "position_status": "unverified"})
        self.assertEqual((held.status, held.decision.jit_result), ("held", None))

    def test_mismatched_observation_times_rejected(self):
        with self.assertRaises(ValidationError):
            self.decide(current={**self.current, "observed_at": self.now - timedelta(minutes=1)})

    def test_http_marks_simulation(self):
        now = datetime.now(timezone.utc)
        stamp = (now - timedelta(seconds=1)).isoformat()
        body = {**self.data, "navigation": {**self.navigation, "observed_at": stamp, "received_at": stamp},
                "current": {**self.current, "observed_at": stamp, "received_at": stamp},
                "candidates": [{**self.berth, "available_at": (now + timedelta(hours=8)).isoformat()}]}
        response = TestClient(app).post("/v1/simulation/current-vessel-decision", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["source_mode"], "simulation")


if __name__ == "__main__":
    unittest.main()
