import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.arrival_order_simulation import ArrivalOrderInput, optimize_arrival_order


class ArrivalOrderTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.berth = dict(berth_id="A", available_at=self.now, max_length_m=200.0, max_draft_m=10.0,
                          allowed_ship_types=["container", "tanker"])
        self.ship = dict(ship_id="A", ship_type="container", length_m=100.0, draft_m=8.0,
                         position_status="verified", eta=self.now, service_minutes=600)
        self.data = dict(observed_at=self.now, received_at=self.now, vessels=[self.ship], berths=[self.berth])

    def optimize(self, **changes):
        return optimize_arrival_order(ArrivalOrderInput(**{**self.data, **changes}), self.now)

    def test_exact_minimum_can_wait_for_shorter_future_vessel(self):
        second = {**self.ship, "ship_id": "B", "eta": self.now + timedelta(hours=1), "service_minutes": 60}
        result = self.optimize(vessels=[self.ship, second])
        self.assertEqual(result.status, "available")
        self.assertEqual([call.ship_id for call in result.calls], ["B", "A"])
        self.assertEqual(result.total_wait_hours, 2)
        self.assertEqual(result.calls[0].starts_at, self.now + timedelta(hours=1))
        self.assertEqual(result.calls[1].starts_at, self.now + timedelta(hours=2))
        self.assertEqual(result.calls[0].ends_at, result.calls[1].starts_at)

    def test_multi_berth_constraints_and_no_overlap(self):
        container_berth = {**self.berth, "berth_id": "B", "allowed_ship_types": ["container"]}
        tanker = {**self.ship, "ship_id": "T", "ship_type": "tanker", "service_minutes": 60}
        result = self.optimize(vessels=[self.ship, tanker], berths=[self.berth, container_berth])
        assignments = {call.ship_id: call.berth_id for call in result.calls}
        self.assertEqual(assignments, {"A": "B", "T": "A"})
        self.assertEqual(result.total_wait_hours, 0)
        for berth in ("A", "B"):
            calls = [call for call in result.calls if call.berth_id == berth]
            self.assertTrue(all(a.ends_at <= b.starts_at for a, b in zip(calls, calls[1:])))

    def test_two_berths_may_idle_to_reduce_total_wait(self):
        berths = [self.berth, {**self.berth, "berth_id": "B"}]
        vessels = [self.ship, {**self.ship, "ship_id": "B"},
                   {**self.ship, "ship_id": "C", "eta": self.now + timedelta(hours=1), "service_minutes": 60},
                   {**self.ship, "ship_id": "D", "eta": self.now + timedelta(hours=2), "service_minutes": 60}]
        result = self.optimize(vessels=vessels, berths=berths)
        self.assertEqual(result.total_wait_hours, 3)
        for berth_id in ("A", "B"):
            calls = [call for call in result.calls if call.berth_id == berth_id]
            self.assertTrue(all(a.ends_at <= b.starts_at for a, b in zip(calls, calls[1:])))

    def test_unverified_and_no_compatible_berth_stop_planning(self):
        held = self.optimize(vessels=[{**self.ship, "position_status": "unverified"}])
        self.assertEqual((held.status, held.held_ship_ids, held.calls), ("held", ["A"], []))
        incompatible = self.optimize(vessels=[{**self.ship, "draft_m": 11.0}])
        self.assertEqual((incompatible.status, incompatible.incompatible_ship_ids), ("infeasible", ["A"]))

    def test_older_eta_duplicate_and_size_limit_are_not_silently_accepted(self):
        self.assertEqual(self.optimize(vessels=[{**self.ship, "eta": self.now - timedelta(seconds=1)}]).reason,
                         "eta_in_past")
        with self.assertRaises(ValidationError):
            self.optimize(vessels=[self.ship, self.ship])
        with self.assertRaises(ValidationError):
            self.optimize(vessels=[{**self.ship, "ship_id": str(i)} for i in range(7)])

    def test_http_is_only_a_simulated_plan(self):
        now = datetime.now(timezone.utc)
        body = {"observed_at": (now - timedelta(seconds=2)).isoformat(),
                "received_at": (now - timedelta(seconds=1)).isoformat(),
                "vessels": [{**self.ship, "eta": (now + timedelta(hours=1)).isoformat()}],
                "berths": [{**self.berth, "available_at": now.isoformat()}]}
        response = TestClient(app).post("/v1/simulation/arrival-order", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["source_mode"], response.json()["kind"]), ("simulation", "example_plan"))


if __name__ == "__main__":
    unittest.main()
