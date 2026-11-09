import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.track_simulation import TrackInput, sample_track


class TrackSimulationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.data = dict(
            ship_id="SIM-1", departure_port_id="A", via_port_ids=["B"], destination_port_id="C",
            max_speed_kn=20.0, observed_at=self.now, received_at=self.now, query_at=self.now,
            waypoints=[
                dict(at=self.now - timedelta(hours=1), latitude_deg=0.0, longitude_deg=0.0, port_id="A"),
                dict(at=self.now + timedelta(hours=1), latitude_deg=0.0, longitude_deg=0.1, port_id="B"),
                dict(at=self.now + timedelta(hours=3), latitude_deg=0.0, longitude_deg=0.2, port_id="C"),
            ],
        )

    def sample(self, **changes):
        return sample_track(TrackInput(**{**self.data, **changes}), self.now)

    def test_interpolation_preserves_fixed_route_and_is_unverified(self):
        result = self.sample()
        self.assertAlmostEqual(result.latitude_deg, 0)
        self.assertAlmostEqual(result.longitude_deg, 0.05)
        self.assertEqual((result.source_mode, result.geography_status, result.recommendation_status),
                         ("simulation", "unverified", "held"))
        self.assertEqual(result.inputs.via_port_ids, ["B"])
        self.assertEqual(self.sample().model_dump(), result.model_dump())

    def test_view_horizon_and_route_extent(self):
        self.assertEqual(self.sample(query_at=self.now + timedelta(hours=7)).reason, "outside_view_horizon")
        self.assertEqual(self.sample(query_at=self.now + timedelta(hours=4)).reason, "outside_supplied_route")
        history = self.sample(query_at=self.now - timedelta(minutes=30))
        self.assertEqual(history.position_kind, "simulation_history")

    def test_invalid_port_order_time_and_speed_rejected(self):
        with self.assertRaises(ValidationError):
            self.sample(via_port_ids=[])
        points = [dict(item) for item in self.data["waypoints"]]
        points[1]["at"] = points[0]["at"]
        with self.assertRaises(ValidationError):
            self.sample(waypoints=points)
        with self.assertRaises(ValidationError):
            self.sample(max_speed_kn=1.0)

    def test_antimeridian_takes_short_longitude_path(self):
        points = [dict(at=self.now - timedelta(hours=1), latitude_deg=0.0, longitude_deg=179.9, port_id="A"),
                  dict(at=self.now + timedelta(hours=1), latitude_deg=0.0, longitude_deg=-179.9, port_id="C")]
        result = self.sample(via_port_ids=[], waypoints=points)
        self.assertAlmostEqual(abs(result.longitude_deg), 180)

    def test_future_receipt_and_http(self):
        self.assertEqual(self.sample(received_at=self.now + timedelta(seconds=1)).reason, "received_in_future")
        now = datetime.now(timezone.utc)
        data = {**self.data, "observed_at": (now - timedelta(seconds=2)).isoformat(),
                "received_at": (now - timedelta(seconds=1)).isoformat(), "query_at": now.isoformat(),
                "waypoints": [{**point, "at": (now + timedelta(hours=2 * i - 1)).isoformat()}
                              for i, point in enumerate(self.data["waypoints"])]}
        response = TestClient(app).post("/v1/simulation/vessel-track", json=data)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["geography_status"], "unverified")


if __name__ == "__main__":
    unittest.main()
