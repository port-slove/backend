import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.reoptimization_simulation import ReoptimizationInput, reoptimize


class ReoptimizationSimulationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.previous = dict(
            ship_id="SIM-1", position_status="verified", observed_at=self.now, received_at=self.now,
            berth_available_at=self.now + timedelta(hours=10), distance_nm=100.0,
            current_speed_kn=20.0, min_speed_kn=5.0, max_speed_kn=22.0,
            wind_speed_mps=0.0, wind_incidence_deg=0.0, wave_height_m=0.0,
            current_along_track_kn=0.0, fuel_reference_speed_kn=10.0,
            fuel_reference_t_per_hour=10.0, anchorage_fuel_t_per_hour=1.0, co2_t_per_fuel_t=3.0,
        )

    def calculate(self, **changes):
        request = ReoptimizationInput(previous=self.previous, updated={**self.previous, **changes})
        return reoptimize(request, self.now)

    def test_berth_delay_recalculates_target_and_speed(self):
        result = self.calculate(berth_available_at=self.now + timedelta(hours=15))
        self.assertEqual(result.changed_fields, ["berth_available_at"])
        self.assertEqual(result.previous.target_eta, self.now + timedelta(hours=10))
        self.assertEqual(result.updated.target_eta, self.now + timedelta(hours=15))
        self.assertLess(result.updated.recommended_speed_kn, result.previous.recommended_speed_kn)

    def test_changed_weather_and_unverified_position_do_not_reuse_old_advice(self):
        weather = self.calculate(wind_speed_mps=10.0)
        self.assertGreater(weather.updated.recommended_speed_kn, weather.previous.recommended_speed_kn)
        held = self.calculate(position_status="unverified")
        self.assertEqual(held.updated.status, "held")
        self.assertIsNone(held.updated.recommended_speed_kn)
        self.assertEqual(held.previous.status, "available")

    def test_unchanged_snapshot_and_infeasible_target(self):
        self.assertEqual(self.calculate().changed_fields, [])
        result = self.calculate(berth_available_at=self.now + timedelta(hours=2))
        self.assertEqual(result.updated.status, "infeasible")
        self.assertIsNone(result.updated.recommended_speed_kn)

    def test_different_ship_and_out_of_order_data_rejected(self):
        with self.assertRaises(ValidationError):
            self.calculate(ship_id="SIM-2")
        with self.assertRaises(ValidationError):
            self.calculate(observed_at=self.now - timedelta(seconds=1))

    def test_http_result_is_simulation(self):
        now = datetime.now(timezone.utc)
        data = {**self.previous, "observed_at": (now - timedelta(seconds=2)).isoformat(),
                "received_at": (now - timedelta(seconds=1)).isoformat(),
                "berth_available_at": (now + timedelta(hours=10)).isoformat()}
        response = TestClient(app).post("/v1/simulation/reoptimization", json={"previous": data, "updated": data})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["source_mode"], "simulation")
        self.assertEqual(response.json()["changed_fields"], [])


if __name__ == "__main__":
    unittest.main()
