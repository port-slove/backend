import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.ocean_current_simulation import CurrentInput, project_current


class OceanCurrentTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.data = dict(station_id="S", observed_at=self.now, received_at=self.now, speed_mps=1.0,
                         direction_deg=0.0, direction_convention="towards", course_deg=0.0)

    def calculate(self, **changes):
        return project_current(CurrentInput(**{**self.data, **changes}), self.now)

    def test_forward_reverse_and_cross_current(self):
        self.assertAlmostEqual(self.calculate().current_along_track_kn, 3600 / 1852)
        self.assertAlmostEqual(self.calculate(direction_deg=180.0).current_along_track_kn, -3600 / 1852)
        self.assertAlmostEqual(self.calculate(direction_deg=90.0).current_along_track_kn, 0)
        self.assertAlmostEqual(self.calculate(direction_deg=360.0).current_along_track_kn, 3600 / 1852)

    def test_missing_values_are_not_replaced_with_zero(self):
        for field in ("speed_mps", "direction_deg", "course_deg"):
            with self.subTest(field=field):
                result = self.calculate(**{field: None})
                self.assertEqual((result.status, result.reason, result.current_along_track_kn),
                                 ("unavailable", "insufficient_input", None))

    def test_invalid_convention_future_time_and_overflow(self):
        with self.assertRaises(ValidationError):
            self.calculate(direction_convention="from")
        self.assertEqual(self.calculate(received_at=self.now + timedelta(seconds=1)).reason, "received_in_future")
        self.assertEqual(self.calculate(speed_mps=1e308).reason, "calculation_out_of_range")

    def test_http_is_simulation(self):
        now = datetime.now(timezone.utc) - timedelta(seconds=1)
        body = {**self.data, "observed_at": now.isoformat(), "received_at": now.isoformat()}
        response = TestClient(app).post("/v1/simulation/ocean-current", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["source_mode"], "simulation")


if __name__ == "__main__":
    unittest.main()
