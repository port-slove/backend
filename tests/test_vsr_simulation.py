import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.vsr_simulation import VsrInput, check_vsr


class VsrSimulationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.data = dict(ship_id="S", zone_id="Z", position_status="verified", observed_at=self.now,
                         received_at=self.now, inside_zone=True, speed_kn=12.0, limit_kn=12.0)

    def check(self, **changes):
        return check_vsr(VsrInput(**{**self.data, **changes}), self.now)

    def test_speed_boundary_and_excess(self):
        self.assertEqual(self.check().status, "compliant")
        self.assertEqual(self.check(speed_kn=12.01).status, "exceeded")
        self.assertEqual(self.check(inside_zone=False, speed_kn=20.0).status, "outside")

    def test_unverified_is_held_and_future_receipt_unavailable(self):
        self.assertEqual(self.check(position_status="unverified").status, "held")
        self.assertEqual(self.check(received_at=self.now + timedelta(seconds=1)).status, "unavailable")

    def test_invalid_numbers_and_time_order_rejected(self):
        with self.assertRaises(ValidationError):
            self.check(speed_kn=-1.0)
        with self.assertRaises(ValidationError):
            self.check(observed_at=self.now + timedelta(seconds=1))

    def test_http_response_is_explicitly_simulated(self):
        now = datetime.now(timezone.utc) - timedelta(seconds=1)
        body = {**self.data, "observed_at": now.isoformat(), "received_at": now.isoformat()}
        response = TestClient(app).post("/v1/simulation/vsr-check", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["source_mode"], response.json()["status"]), ("simulation", "compliant"))


if __name__ == "__main__":
    unittest.main()
