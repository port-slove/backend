import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.fleet_simulation import FleetInput, generate_fleet
from app.track_simulation import TrackInput


class FleetSimulationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.ship = dict(ship_id="S1", departure_port_id="A", via_port_ids=["B"], destination_port_id="C",
                         started_at=self.now, min_speed_kn=10.0, max_speed_kn=20.0,
                         route=[dict(latitude_deg=0.0, longitude_deg=0.0, port_id="A"),
                                dict(latitude_deg=0.0, longitude_deg=0.1, port_id="B"),
                                dict(latitude_deg=0.0, longitude_deg=0.2, port_id="C")])

    def generate(self, ships=None, seed=7, now=None):
        return generate_fleet(FleetInput(seed=seed, ships=ships or [self.ship]), now or self.now)

    def test_seed_reproducibility_and_order_independence(self):
        other = {**self.ship, "ship_id": "S2"}
        first = self.generate(ships=[self.ship, other])
        again = self.generate(ships=[other, self.ship], now=self.now + timedelta(seconds=1))
        self.assertEqual(first.ships, again.ships)
        self.assertNotEqual(first.ships[0].speed_kn, first.ships[1].speed_kn)
        self.assertNotEqual(first.ships[0].speed_kn, self.generate(seed=8).ships[0].speed_kn)
        self.assertEqual(first.source_mode, "simulation")

    def test_fixed_route_timing_and_speed_validation(self):
        result = self.generate()
        ship = result.ships[0]
        self.assertEqual([point.port_id for point in ship.waypoints], ["A", "B", "C"])
        self.assertTrue(all(a.at < b.at for a, b in zip(ship.waypoints, ship.waypoints[1:])))
        self.assertEqual((ship.geography_status, ship.position_status, ship.recommendation_status),
                         ("unverified", "unverified", "held"))
        TrackInput(ship_id=ship.ship_id, departure_port_id=ship.departure_port_id,
                   via_port_ids=ship.via_port_ids, destination_port_id=ship.destination_port_id,
                   max_speed_kn=ship.speed_kn, observed_at=self.now, received_at=self.now,
                   query_at=self.now, waypoints=ship.waypoints)

    def test_duplicate_ships_invalid_route_and_equivalent_longitudes(self):
        with self.assertRaises(ValidationError):
            self.generate(ships=[self.ship, self.ship])
        with self.assertRaises(ValidationError):
            self.generate(ships=[{**self.ship, "via_port_ids": []}])
        route = [dict(latitude_deg=0.0, longitude_deg=180.0, port_id="A"),
                 dict(latitude_deg=0.0, longitude_deg=-180.0, port_id="C")]
        result = self.generate(ships=[{**self.ship, "via_port_ids": [], "route": route}])
        self.assertEqual((result.status, result.reason), ("unavailable", "route_time_below_resolution"))

    def test_fixed_speed_route_does_not_exceed_its_own_speed_bound(self):
        result = self.generate(ships=[{**self.ship, "min_speed_kn": 10.0, "max_speed_kn": 10.0}])
        ship = result.ships[0]
        TrackInput(ship_id=ship.ship_id, departure_port_id=ship.departure_port_id,
                   via_port_ids=ship.via_port_ids, destination_port_id=ship.destination_port_id,
                   max_speed_kn=10.0, observed_at=self.now, received_at=self.now,
                   query_at=self.now, waypoints=ship.waypoints)

    def test_http_is_simulated_and_unverified(self):
        body = {"seed": 7, "ships": [{**self.ship, "started_at": self.now.isoformat()}]}
        response = TestClient(app).post("/v1/simulation/fleet", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["ships"][0]["geography_status"], "unverified")


if __name__ == "__main__":
    unittest.main()
