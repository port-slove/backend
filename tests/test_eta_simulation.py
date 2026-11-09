import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.eta_simulation import EtaInput, calculate_eta
from app.jit_simulation import JitInput, calculate_jit


class EtaSimulationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.data = dict(ship_id="S", position_status="verified", observed_at=self.now, received_at=self.now,
                         distance_nm=100.0, current_speed_kn=20.0, wind_speed_mps=0.0, wind_incidence_deg=0.0,
                         wave_height_m=0.0,
                         current_along_track_kn=0.0)

    def test_eta_without_any_berth_and_consistent_with_jit(self):
        data = EtaInput(**self.data)
        eta = calculate_eta(data, self.now)
        jit = JitInput(**self.data, berth_available_at=self.now + timedelta(hours=10), min_speed_kn=5.0,
                       max_speed_kn=22.0, fuel_reference_speed_kn=10.0, fuel_reference_t_per_hour=10.0,
                       anchorage_fuel_t_per_hour=1.0, co2_t_per_fuel_t=3.0)
        self.assertEqual(eta.eta, self.now + timedelta(hours=5))
        self.assertEqual(eta.eta, calculate_jit(jit, self.now).eta)
        self.assertEqual(eta.source_mode, "simulation")

    def test_stale_unverified_and_future_receipt_are_not_presented_as_eta(self):
        stale = calculate_eta(EtaInput(**self.data), self.now + timedelta(hours=5))
        self.assertEqual((stale.status, stale.reason, stale.eta),
                         ("unavailable", "arrival_or_observation_outdated", None))
        held = calculate_eta(EtaInput(**{**self.data, "position_status": "unverified"}), self.now)
        self.assertEqual((held.status, held.eta), ("held", None))
        future = calculate_eta(EtaInput(**{**self.data, "received_at": self.now + timedelta(seconds=1)}), self.now)
        self.assertEqual(future.reason, "received_in_future")

    def test_http_uses_example_estimate(self):
        now = datetime.now(timezone.utc) - timedelta(seconds=1)
        body = {**self.data, "observed_at": now.isoformat(), "received_at": now.isoformat()}
        response = TestClient(app).post("/v1/simulation/eta", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["source_mode"], response.json()["kind"]),
                         ("simulation", "example_estimate"))

    def test_signed_current_changes_eta_and_no_forward_progress_is_unavailable(self):
        favorable = calculate_eta(EtaInput(**{**self.data, "current_along_track_kn": 5.0}), self.now)
        opposing = calculate_eta(EtaInput(**{**self.data, "current_along_track_kn": -20.0}), self.now)
        self.assertEqual(favorable.eta, self.now + timedelta(hours=4))
        self.assertEqual((opposing.status, opposing.reason, opposing.eta),
                         ("unavailable", "no_forward_progress", None))
        without_current = {key: value for key, value in self.data.items() if key != "current_along_track_kn"}
        with self.assertRaises(ValidationError):
            EtaInput(**without_current)

    def test_headwind_and_tailwind_are_distinct_in_example_model(self):
        head = calculate_eta(EtaInput(**{**self.data, "wind_speed_mps": 10.0, "wind_incidence_deg": 0.0}), self.now)
        tail = calculate_eta(EtaInput(**{**self.data, "wind_speed_mps": 10.0, "wind_incidence_deg": 180.0}), self.now)
        self.assertGreater(head.eta, tail.eta)
        self.assertEqual(tail.weather_speed_loss_fraction, 0)


if __name__ == "__main__":
    unittest.main()
