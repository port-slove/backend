import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.cargo_prediction_simulation import CargoPredictionInput, predict_cargo_completion


class CargoPredictionTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.history = [dict(history_id=str(i), ship_id="OTHER", ship_type="container", berth_id="A",
                             cargo_type="container-cargo", ship_length_m=100.0, draft_m=8.0,
                             handled_t=rate * 2, handling_hours=2.0, completed_at=self.now - timedelta(days=1))
                        for i, rate in enumerate((10.0, 10.0, 1000.0))]
        self.data = dict(ship_id="SIM", ship_type="container", berth_id="A", cargo_type="container-cargo",
                         ship_length_m=100.0, draft_m=8.0, total_cargo_t=100.0, handled_t=20.0,
                         started_at=self.now - timedelta(hours=2), observed_at=self.now, received_at=self.now,
                         scheduled_completion_at=self.now + timedelta(hours=6), history=self.history)

    def calculate(self, **changes):
        return predict_cargo_completion(CargoPredictionInput(**{**self.data, **changes}), self.now)

    def test_weighted_median_resists_synthetic_outlier_and_blends_progress(self):
        result = self.calculate()
        self.assertEqual(result.status, "available")
        self.assertEqual(result.historical_weighted_median_t_per_hour, 10)
        self.assertEqual(result.observed_average_t_per_hour, 10)
        self.assertEqual(result.estimated_rate_t_per_hour, 10)
        self.assertEqual(result.estimated_completion_at, self.now + timedelta(hours=8))
        self.assertEqual((result.delayed_against_schedule, result.delay_hours), (True, 2))
        synthetic_simple_mean = (10 + 10 + 1000) / 3
        self.assertLess(abs(result.estimated_rate_t_per_hour - 10), abs(synthetic_simple_mean - 10))
        self.assertEqual(result.source_mode, "simulation")

    def test_recent_same_ship_has_more_weight_than_old_different_ships(self):
        records = [{**self.history[0], "history_id": "old1", "completed_at": self.now - timedelta(days=90)},
                   {**self.history[1], "history_id": "old2", "completed_at": self.now - timedelta(days=90)},
                   {**self.history[2], "history_id": "recent", "ship_id": "SIM", "handled_t": 40.0,
                    "completed_at": self.now}]
        result = self.calculate(history=records, handled_t=0.0, started_at=self.now)
        self.assertEqual(result.historical_weighted_median_t_per_hour, 20)
        self.assertAlmostEqual(result.effective_sample_size, 2)

    def test_history_selection_and_concentration_are_explicit(self):
        self.assertEqual(self.calculate(history=self.history[:2]).reason, "insufficient_history")
        incompatible = [{**x, "berth_id": "OTHER"} for x in self.history]
        self.assertEqual(self.calculate(history=incompatible).compatible_history_count, 0)
        concentrated = [{**self.history[0], "completed_at": self.now - timedelta(days=1000)},
                        {**self.history[1], "completed_at": self.now - timedelta(days=1000)},
                        {**self.history[2], "ship_id": "SIM", "completed_at": self.now}]
        self.assertEqual(self.calculate(history=concentrated).reason, "insufficient_effective_history")

    def test_completion_does_not_invent_the_actual_completion_time(self):
        result = self.calculate(handled_t=100.0, history=[])
        self.assertEqual((result.status, result.reason, result.estimated_completion_at),
                         ("completed", "completion_time_unknown", None))

    def test_future_history_progress_and_outdated_observation(self):
        future = [{**self.history[0], "completed_at": self.now + timedelta(seconds=1)}]
        with self.assertRaises(ValidationError):
            self.calculate(history=future)
        with self.assertRaises(ValidationError):
            self.calculate(handled_t=101.0)
        data = CargoPredictionInput(**self.data)
        result = predict_cargo_completion(data, self.now + timedelta(hours=9))
        self.assertEqual((result.status, result.reason), ("unavailable", "observation_outdated"))

    def test_http_contract_is_uncalibrated_simulation(self):
        now = datetime.now(timezone.utc)
        history = [{**row, "completed_at": (now - timedelta(days=1)).isoformat()} for row in self.history]
        body = {**self.data, "started_at": (now - timedelta(hours=2)).isoformat(),
                "observed_at": (now - timedelta(seconds=2)).isoformat(),
                "received_at": (now - timedelta(seconds=1)).isoformat(),
                "scheduled_completion_at": (now + timedelta(hours=6)).isoformat(), "history": history}
        response = TestClient(app).post("/v1/simulation/cargo-prediction", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["source_mode"], response.json()["kind"]),
                         ("simulation", "uncalibrated_example_estimate"))


if __name__ == "__main__":
    unittest.main()
