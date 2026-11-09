import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.kpi_simulation import KpiInput, calculate_kpis


class KpiSimulationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.data = dict(observed_at=self.now, received_at=self.now, vessels=[], recommendations=[],
                         savings_complete=False, estimated_savings=[])

    def calculate(self, **changes):
        return calculate_kpis(KpiInput(**{**self.data, **changes}), self.now)

    def test_sent_denominator_includes_pending_and_excludes_draft(self):
        statuses = ["accepted"] * 6 + ["rejected"] * 2 + ["pending"] * 2 + ["draft", "approved"]
        recommendations = [dict(recommendation_id=str(i), status=status,
                                sent_at=None if status in {"draft", "approved"} else self.now)
                           for i, status in enumerate(statuses)]
        result = self.calculate(recommendations=recommendations)
        self.assertEqual((result.sent_count, result.accepted_count, result.acceptance_percent), (10, 6, 60))
        self.assertIsNone(self.calculate().acceptance_percent)

    def test_ship_counts_and_missing_wait(self):
        vessels = [dict(ship_id="A", state="approaching", anchored_at=None, requires_attention=True),
                   dict(ship_id="B", state="anchored", anchored_at=self.now - timedelta(hours=2),
                        requires_attention=False)]
        result = self.calculate(vessels=vessels)
        self.assertEqual((result.approaching_count, result.anchored_count, result.attention_count), (1, 1, 1))
        self.assertEqual(result.average_anchored_wait_hours, 2)
        vessels[1]["anchored_at"] = None
        self.assertIsNone(self.calculate(vessels=vessels).average_anchored_wait_hours)

    def test_today_is_kst_and_estimated_negative_savings_preserved(self):
        savings = [dict(event_id="A", occurred_at=datetime(2025, 12, 31, 14, 59, tzinfo=timezone.utc),
                        fuel_saved_t=100.0, co2_saved_t=300.0),
                   dict(event_id="B", occurred_at=datetime(2025, 12, 31, 15, 0, tzinfo=timezone.utc),
                        fuel_saved_t=-2.0, co2_saved_t=-6.0)]
        result = self.calculate(savings_complete=True, estimated_savings=savings)
        self.assertEqual((result.estimated_fuel_saved_today_t, result.estimated_co2_saved_today_t), (-2, -6))
        self.assertIsNone(self.calculate(estimated_savings=savings).estimated_fuel_saved_today_t)

    def test_duplicate_and_future_events_are_not_silently_counted(self):
        record = dict(recommendation_id="A", status="pending", sent_at=self.now)
        with self.assertRaises(ValidationError):
            self.calculate(recommendations=[record, record])
        future = self.calculate(recommendations=[{**record, "sent_at": self.now + timedelta(seconds=1)}])
        self.assertEqual((future.status, future.reason), ("unavailable", "input_time_in_future"))

    def test_overflow_is_unavailable(self):
        savings = [dict(event_id=str(i), occurred_at=self.now, fuel_saved_t=1e308, co2_saved_t=0.0)
                   for i in range(2)]
        self.assertEqual(self.calculate(savings_complete=True, estimated_savings=savings).reason,
                         "calculation_out_of_range")

    def test_http_contract_marks_simulated_and_five_minute_interval(self):
        now = datetime.now(timezone.utc) - timedelta(seconds=1)
        body = {**self.data, "observed_at": now.isoformat(), "received_at": now.isoformat()}
        response = TestClient(app).post("/v1/simulation/kpis", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["source_mode"], response.json()["refresh_interval_seconds"]),
                         ("simulation", 300))
        self.assertIsNone(response.json()["estimated_fuel_saved_today_t"])


if __name__ == "__main__":
    unittest.main()
