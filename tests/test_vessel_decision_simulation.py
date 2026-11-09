import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.vessel_decision_simulation import VesselDecisionInput, simulate_decision


class VesselDecisionTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.navigation = dict(ship_id="S", position_status="verified", observed_at=self.now,
                               received_at=self.now, distance_nm=100.0, current_speed_kn=20.0,
                               wind_speed_mps=0.0, wind_incidence_deg=0.0, wave_height_m=0.0,
                               current_along_track_kn=0.0)
        self.berth = dict(berth_id="A", available_at=self.now + timedelta(hours=8), max_length_m=200.0,
                          max_draft_m=10.0, allowed_ship_types=["container"])
        self.data = dict(navigation=self.navigation, ship_type="container", length_m=100.0, draft_m=8.0,
                         candidates=[self.berth], min_speed_kn=5.0, max_speed_kn=22.0,
                         fuel_reference_speed_kn=10.0, fuel_reference_t_per_hour=10.0,
                         anchorage_fuel_t_per_hour=1.0, co2_t_per_fuel_t=3.0)

    def simulate(self, **changes):
        return simulate_decision(VesselDecisionInput(**{**self.data, **changes}), self.now)

    def test_one_snapshot_flows_from_eta_through_berth_to_jit(self):
        result = self.simulate()
        self.assertEqual(result.status, "available")
        self.assertEqual(result.eta_result.eta, self.now + timedelta(hours=5))
        self.assertEqual(result.berth_result.recommended_berth_id, "A")
        self.assertEqual(result.berth_result.target_eta, self.now + timedelta(hours=8))
        self.assertEqual(result.jit_result.target_eta, result.berth_result.target_eta)
        self.assertEqual(result.jit_result.eta, result.eta_result.eta)
        self.assertAlmostEqual(result.jit_result.recommended_speed_kn, 12.5)
        self.assertEqual(result.source_mode, "simulation")

    def test_unverified_position_stops_downstream_and_missing_berth_stops_jit(self):
        held = self.simulate(navigation={**self.navigation, "position_status": "unverified"})
        self.assertEqual((held.status, held.berth_result, held.jit_result), ("held", None, None))
        missing = self.simulate(candidates=[])
        self.assertEqual((missing.status, missing.reason, missing.jit_result),
                         ("unavailable", "no_compatible_berth", None))

    def test_infeasible_speed_propagates_without_clamping(self):
        late = {**self.berth, "available_at": self.now + timedelta(hours=25)}
        result = self.simulate(candidates=[late])
        self.assertEqual((result.status, result.reason), ("infeasible", "required_speed_outside_limits"))
        self.assertIsNone(result.jit_result.recommended_speed_kn)

    def test_invalid_limits_and_duplicate_candidates_rejected(self):
        with self.assertRaises(ValidationError):
            self.simulate(min_speed_kn=25.0)
        with self.assertRaises(ValidationError):
            self.simulate(candidates=[self.berth, self.berth])

    def test_http_response_uses_one_simulated_snapshot(self):
        now = datetime.now(timezone.utc)
        body = {**self.data, "navigation": {**self.navigation, "observed_at": (now - timedelta(seconds=2)).isoformat(),
                                           "received_at": (now - timedelta(seconds=1)).isoformat()},
                "candidates": [{**self.berth, "available_at": (now + timedelta(hours=8)).isoformat()}]}
        response = TestClient(app).post("/v1/simulation/vessel-decision", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result["source_mode"], "simulation")
        self.assertEqual(result["eta_result"]["eta"], result["jit_result"]["eta"])
        self.assertEqual(result["berth_result"]["target_eta"], result["jit_result"]["target_eta"])


if __name__ == "__main__":
    unittest.main()
