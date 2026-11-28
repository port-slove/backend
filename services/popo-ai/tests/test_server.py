"""HTTP contract tests for the popo-ai service (uses the tiny test checkpoint)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_engine import write_tiny_checkpoint  # noqa: E402

_TMP = tempfile.TemporaryDirectory()
_CKPT = Path(_TMP.name) / "tiny.pt"
write_tiny_checkpoint(_CKPT)
os.environ["MODEL_PATH"] = str(_CKPT)
os.environ["CPU_THREADS"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402


def packet(ts: str, lon: float = 129.0) -> dict:
    return {
        "mmsi": "440100777",
        "timestamp": ts,
        "lat": 35.0,
        "lon": lon,
        "sog": 10.0,
        "cog": 90.0,
        "vessel_type": 70,
    }


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(server.app)
        server.engine.reset()

    def test_health_reports_counters(self):
        body = self.client.get("/health").json()
        self.assertEqual(body["status"], "ok")
        self.assertIn("accepted_total", body)
        self.assertIn("rejected_total", body)
        self.assertIn("max_vessels", body)

    def test_predict_returns_accepted_flag_and_rejects_out_of_order(self):
        first = self.client.post("/predict", json=packet("2026-11-25T06:00:00+00:00")).json()
        self.assertTrue(first["accepted"])
        late = self.client.post("/predict", json=packet("2026-11-25T05:59:00+00:00")).json()
        self.assertFalse(late["accepted"])
        self.assertEqual(late["reason"], "out_of_order")
        self.assertIsNone(late["alert_level"])

    def test_invalid_coordinates_are_rejected_by_schema(self):
        bad = packet("2026-11-25T06:00:00+00:00")
        bad["lat"] = 95.0
        self.assertEqual(self.client.post("/predict", json=bad).status_code, 422)


if __name__ == "__main__":
    unittest.main()
