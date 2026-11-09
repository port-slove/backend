import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.api.main import app
from app.reliability_simulation import ReliabilityInput, score_reliability


class ReliabilitySimulationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.data = dict(ship_id="SIM-1", observed_at=self.now, received_at=self.now,
                         coordinate_valid=True, provider_valid=True, position_jump=False,
                         speed_anomaly=False, radar_match=None)

    def score(self, now=None, **changes):
        return score_reliability(ReliabilityInput(**{**self.data, **changes}), now or self.now)

    def test_identical_evidence_does_not_gain_points_over_time(self):
        first = self.score(speed_anomaly=True)
        later = self.score(now=self.now + timedelta(hours=2), speed_anomaly=True)
        self.assertEqual((first.score, later.score), (75, 75))
        self.assertEqual([(x.reason, x.points) for x in first.deductions], [("speed_anomaly", 25)])
        self.assertEqual(first.position_status, "unverified")
        self.assertEqual((first.recommendation_status, first.berth_assignment_status), ("held", "held"))

    def test_threshold_and_jump_alert(self):
        self.assertEqual(self.score(coordinate_valid=False).score, 40)
        self.assertFalse(self.score(coordinate_valid=False).alert)
        self.assertTrue(self.score(coordinate_valid=False, speed_anomaly=True).alert)
        self.assertTrue(self.score(position_jump=True).alert)

    def test_radar_none_is_not_evidence_and_all_deductions_floor_at_zero(self):
        self.assertEqual(self.score().score, 100)
        result = self.score(coordinate_valid=False, provider_valid=False, position_jump=True,
                            speed_anomaly=True, radar_match=False)
        self.assertEqual(result.score, 0)
        self.assertEqual(len(result.deductions), 5)
        self.assertTrue(result.alert)

    def test_future_receipt_is_unavailable(self):
        result = self.score(received_at=self.now + timedelta(seconds=1))
        self.assertEqual((result.status, result.reason, result.score), ("unavailable", "received_in_future", None))

    def test_missing_evidence_is_unavailable(self):
        result = self.score(position_jump=None)
        self.assertEqual((result.status, result.reason, result.score, result.alert),
                         ("unavailable", "insufficient_evidence", None, None))

    def test_http_response_marks_example(self):
        now = datetime.now(timezone.utc) - timedelta(seconds=1)
        body = {**self.data, "observed_at": now.isoformat(), "received_at": now.isoformat()}
        response = TestClient(app).post("/v1/simulation/reliability", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["source_mode"], response.json()["kind"]),
                         ("simulation", "example_estimate"))


if __name__ == "__main__":
    unittest.main()
