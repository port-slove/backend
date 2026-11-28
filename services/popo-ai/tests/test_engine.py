"""Engine behaviour tests. Uses a tiny randomly initialised checkpoint with the production schema,
so the 147MB trained model is not needed in the repository."""

import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from inference_engine import AISAnomalyEngine, AISTrajectoryTransformer  # noqa: E402

BASE = datetime(2026, 11, 25, 6, 0, tzinfo=timezone.utc)
MODEL_CFG = {
    "in_dim": 10,
    "target_dim": 5,
    "vt_vocab_size": 49,
    "seq_len": 31,
    "d_model": 32,
    "n_heads": 4,
    "n_layers": 1,
    "dropout": 0.0,
}


def write_tiny_checkpoint(path: Path) -> None:
    torch.manual_seed(0)
    model = AISTrajectoryTransformer(**MODEL_CFG)
    ckpt = {
        "meta": {
            "seq_len": 31,
            "location_agnostic": True,
            "target_indices": [0, 1, 2, 3, 6],
            "vt_vocab": {"-1": 0, "70": 1},
        },
        "model_cfg": MODEL_CFG,
        "state_dict": model.state_dict(),
        "warning_threshold_nll": 1.2,
    }
    torch.save(ckpt, path)


class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.ckpt = Path(cls._tmp.name) / "tiny.pt"
        write_tiny_checkpoint(cls.ckpt)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def engine(self, **kwargs) -> AISAnomalyEngine:
        return AISAnomalyEngine(self.ckpt, cpu_threads=1, **kwargs)

    def send(self, eng, seconds, lat=35.0, lon=129.0, mmsi="440100001"):
        return eng.predict_one(
            mmsi=mmsi,
            timestamp=(BASE + timedelta(seconds=seconds)).isoformat(),
            lat=lat,
            lon=lon,
            sog=10.0,
            cog=90.0,
            vessel_type=70,
        )

    def test_in_order_packets_are_accepted_and_accumulate(self):
        eng = self.engine()
        first = self.send(eng, 0)
        second = self.send(eng, 60, lon=129.01)
        self.assertTrue(first["accepted"])
        self.assertTrue(second["accepted"])
        self.assertEqual(second["track_points"], 2)
        self.assertIn(second["alert_level"], {"NORMAL", "WARNING", "CRITICAL"})

    def test_out_of_order_packet_is_rejected_without_resetting_track(self):
        eng = self.engine()
        self.send(eng, 0)
        self.send(eng, 60, lon=129.01)
        late = self.send(eng, 30, lon=129.005)
        self.assertFalse(late["accepted"])
        self.assertEqual(late["reason"], "out_of_order")
        self.assertIsNone(late["alert_level"])
        self.assertEqual(late["track_points"], 2)
        self.assertEqual(len(eng.tracks["440100001"]), 2)

    def test_near_duplicate_within_one_second_is_rejected_without_resetting_track(self):
        eng = self.engine()
        self.send(eng, 0)
        self.send(eng, 60, lon=129.01)
        dup = self.send(eng, 60.5, lon=129.011)
        self.assertFalse(dup["accepted"])
        self.assertEqual(dup["reason"], "too_close")
        self.assertEqual(dup["track_points"], 2)

    def test_gap_longer_than_limit_starts_a_new_segment(self):
        eng = self.engine(gap_seconds=1800.0)
        self.send(eng, 0)
        self.send(eng, 60, lon=129.01)
        after_gap = self.send(eng, 60 + 3600, lon=129.02)
        self.assertTrue(after_gap["accepted"])
        self.assertEqual(after_gap["track_points"], 1)

    def test_vessel_count_is_capped(self):
        eng = self.engine(max_vessels=3)
        for i in range(5):
            self.send(eng, 0, mmsi=str(440100000 + i))
        self.assertLessEqual(len(eng.tracks), 3)

    def test_checkpoint_loads_with_weights_only(self):
        eng = self.engine()
        self.assertEqual(eng.seq_len, 31)
        self.assertEqual(eng.threshold_nll, 1.2)


if __name__ == "__main__":
    unittest.main()
