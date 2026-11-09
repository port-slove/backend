import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.berth_simulation import BerthInput, recommend_berth


class BerthSimulationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.data = dict(
            ship_id="SIM-1", ship_type="container", length_m=100.0, draft_m=8.0,
            position_status="verified", observed_at=self.now, received_at=self.now,
            eta=self.now + timedelta(hours=5),
            candidates=[
                dict(berth_id="B", available_at=self.now + timedelta(hours=7),
                     max_length_m=150.0, max_draft_m=10.0, allowed_ship_types=["container"]),
                dict(berth_id="A", available_at=self.now + timedelta(hours=6),
                     max_length_m=100.0, max_draft_m=8.0, allowed_ship_types=["container"]),
            ],
        )

    def recommend(self, **changes):
        return recommend_berth(BerthInput(**{**self.data, **changes}), self.now)

    def test_selects_shortest_wait_and_reports_target(self):
        result = self.recommend()
        self.assertEqual((result.status, result.recommended_berth_id), ("available", "A"))
        self.assertEqual(result.waiting_hours, 1)
        self.assertEqual(result.target_eta, self.now + timedelta(hours=6))
        self.assertEqual(result.source_mode, "simulation")

    def test_tie_is_stable_and_early_berth_has_zero_wait(self):
        candidates = [{**x, "available_at": self.now} for x in self.data["candidates"]]
        result = self.recommend(candidates=candidates)
        self.assertEqual((result.recommended_berth_id, result.waiting_hours), ("A", 0))
        self.assertEqual(result.target_eta, self.data["eta"])

    def test_incompatible_and_no_candidates(self):
        candidate = {**self.data["candidates"][0], "max_length_m": 50.0, "max_draft_m": 4.0,
                     "allowed_ship_types": ["tanker"]}
        result = self.recommend(candidates=[candidate])
        self.assertEqual((result.status, result.reason), ("unavailable", "no_compatible_berth"))
        self.assertEqual(result.options[0].reason_codes,
                         ["ship_type_incompatible", "length_exceeds_limit", "draft_exceeds_limit"])
        self.assertEqual(self.recommend(candidates=[]).reason, "no_compatible_berth")

    def test_unverified_and_past_eta(self):
        held = self.recommend(position_status="unverified")
        self.assertEqual((held.status, held.reason, held.recommended_berth_id),
                         ("held", "position_not_verified", None))
        self.assertEqual(self.recommend(eta=self.now - timedelta(seconds=1)).reason, "eta_in_past")

    def test_duplicate_berths_and_time_order_rejected(self):
        with self.assertRaises(ValidationError):
            self.recommend(candidates=[self.data["candidates"][0]] * 2)
        with self.assertRaises(ValidationError):
            self.recommend(observed_at=self.now + timedelta(seconds=1))

    def test_http_is_simulation_only(self):
        now = datetime.now(timezone.utc)
        body = {**self.data, "observed_at": (now - timedelta(seconds=2)).isoformat(),
                "received_at": (now - timedelta(seconds=1)).isoformat(),
                "eta": (now + timedelta(hours=5)).isoformat(),
                "candidates": [{**x, "available_at": (now + timedelta(hours=6)).isoformat()}
                               for x in self.data["candidates"]]}
        response = TestClient(app).post("/v1/simulation/berth-recommendation", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["source_mode"], response.json()["recommended_berth_id"]),
                         ("simulation", "A"))


if __name__ == "__main__":
    unittest.main()
