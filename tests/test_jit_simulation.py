import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.api.main import app
from app.jit_simulation import JitInput, calculate_jit


class JitSimulationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.data = dict(
            ship_id="SIM-1", position_status="verified", observed_at=self.now, received_at=self.now,
            berth_available_at=self.now + timedelta(hours=10), distance_nm=100.0,
            current_speed_kn=20.0, min_speed_kn=5.0, max_speed_kn=22.0,
            wind_speed_mps=0.0, wind_incidence_deg=0.0, wave_height_m=0.0,
            current_along_track_kn=0.0, fuel_reference_speed_kn=10.0,
            fuel_reference_t_per_hour=10.0, anchorage_fuel_t_per_hour=1.0, co2_t_per_fuel_t=3.0,
        )

    def calculate(self, **changes):
        return calculate_jit(JitInput(**{**self.data, **changes}), self.now)

    def test_example_eta_speed_and_fuel_comparison(self):
        result = self.calculate()
        self.assertEqual(result.status, "available")
        self.assertEqual(result.source_mode, "simulation")
        self.assertEqual(result.eta, self.now + timedelta(hours=5))
        self.assertEqual(result.target_eta, self.now + timedelta(hours=10))
        self.assertAlmostEqual(result.recommended_speed_kn, 10)
        self.assertAlmostEqual(result.current_wait_hours, 5)
        self.assertAlmostEqual(result.current_fuel_t, 405)
        self.assertAlmostEqual(result.recommended_fuel_t, 100)
        self.assertAlmostEqual(result.fuel_saved_t, 305)
        self.assertAlmostEqual(result.co2_saved_t, 915)

    def test_unverified_and_infeasible_are_never_clamped(self):
        held = self.calculate(position_status="unverified")
        self.assertEqual((held.status, held.reason), ("held", "position_not_verified"))
        self.assertIsNone(held.recommended_speed_kn)
        invalid = self.calculate(berth_available_at=self.now + timedelta(hours=2))
        self.assertEqual((invalid.status, invalid.reason), ("infeasible", "required_speed_outside_limits"))
        self.assertIsNone(invalid.recommended_speed_kn)
        self.assertEqual(self.calculate(berth_available_at=self.now).reason, "target_time_elapsed")

    def test_weather_cap_and_negative_savings_are_preserved(self):
        weather = self.calculate(wind_speed_mps=100.0, wave_height_m=10.0,
                                 berth_available_at=self.now + timedelta(hours=15))
        self.assertEqual(weather.weather_speed_loss_fraction, 0.3)
        loss = self.calculate(anchorage_fuel_t_per_hour=0.0,
                              berth_available_at=self.now + timedelta(hours=4.8))
        self.assertEqual(loss.status, "available")
        self.assertLess(loss.fuel_saved_t, 0)

    def test_future_input_and_numeric_overflow_are_unavailable(self):
        future = self.calculate(received_at=self.now + timedelta(seconds=1))
        self.assertEqual(future.reason, "received_in_future")
        huge = self.calculate(distance_nm=1e300)
        self.assertEqual(huge.reason, "calculation_out_of_range")

    def test_http_simulation_contract(self):
        now = datetime.now(timezone.utc)
        body = {**self.data, "observed_at": (now - timedelta(seconds=2)).isoformat(),
                "received_at": (now - timedelta(seconds=1)).isoformat(),
                "berth_available_at": (now + timedelta(hours=10)).isoformat()}
        response = TestClient(app).post("/v1/simulation/jit", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["source_mode"], response.json()["kind"]),
                         ("simulation", "example_estimate"))

    def test_delayed_observation_uses_remaining_distance_at_computation_time(self):
        data = JitInput(**self.data)
        result = calculate_jit(data, self.now + timedelta(hours=2))
        self.assertEqual(result.status, "available")
        self.assertAlmostEqual(result.distance_remaining_nm, 60)
        self.assertEqual(result.eta, self.now + timedelta(hours=5))
        self.assertAlmostEqual(result.recommended_speed_kn, 7.5)
        outdated = calculate_jit(data, self.now + timedelta(hours=5))
        self.assertEqual((outdated.status, outdated.reason), ("unavailable", "arrival_or_observation_outdated"))

    def test_current_changes_required_speed_and_cannot_be_omitted(self):
        result = self.calculate(current_along_track_kn=2.0)
        self.assertAlmostEqual(result.recommended_speed_kn, 8.0)
        self.assertEqual(result.eta, self.now + timedelta(hours=100 / 22))
        opposing = self.calculate(current_along_track_kn=-20.0)
        self.assertEqual((opposing.status, opposing.reason), ("unavailable", "no_forward_progress"))


if __name__ == "__main__":
    unittest.main()
