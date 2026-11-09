import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.alerts_simulation import AlertsInput, build_alerts
from app.api.main import app


class AlertsSimulationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.item = dict(event_id="A", ship_id="S", score=39, track_anomaly=False, severity="low",
                         reason_codes=["low_score"], occurred_at=self.now, observed_at=self.now, received_at=self.now)

    def build(self, candidates):
        return build_alerts(AlertsInput(candidates=candidates), self.now)

    def test_threshold_and_unknown_evidence_are_distinct(self):
        candidates = [self.item, {**self.item, "event_id": "B", "score": 40},
                      {**self.item, "event_id": "C", "score": None},
                      {**self.item, "event_id": "D", "score": None, "track_anomaly": True}]
        result = self.build(candidates)
        self.assertEqual([item.candidate.event_id for item in result.attention], ["A", "D"])
        self.assertEqual([item.event_id for item in result.unresolved], ["C"])
        self.assertEqual(result.attention[0].marker_shape, "red_diamond")
        self.assertEqual(result.source_mode, "simulation")

    def test_severity_then_time_then_id_sorting(self):
        items = [self.item, {**self.item, "event_id": "C", "severity": "high"},
                 {**self.item, "event_id": "B", "severity": "high"}]
        self.assertEqual([entry.candidate.event_id for entry in self.build(items).attention], ["B", "C", "A"])

    def test_duplicate_and_future_inputs(self):
        with self.assertRaises(ValidationError):
            self.build([self.item, self.item])
        result = self.build([{**self.item, "occurred_at": self.now + timedelta(seconds=1)}])
        self.assertEqual((result.status, result.reason), ("unavailable", "input_time_in_future"))

    def test_http_endpoint_is_simulation_only(self):
        now = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        item = {**self.item, "occurred_at": now, "observed_at": now, "received_at": now}
        response = TestClient(app).post("/v1/simulation/alerts", json={"candidates": [item]})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["source_mode"], "simulation")
        self.assertEqual(response.json()["attention"][0]["marker_shape"], "red_diamond")


if __name__ == "__main__":
    unittest.main()
