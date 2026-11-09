import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.timeline_simulation import TimelineInput, build_timeline


class TimelineSimulationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.data = dict(observed_at=self.now, received_at=self.now, view="12h", segments=[])

    def segment(self, segment_id, start, end, kind="scheduled", berth="A"):
        return dict(segment_id=segment_id, berth_id=berth, ship_id=segment_id, kind=kind,
                    starts_at=self.now + timedelta(hours=start), ends_at=self.now + timedelta(hours=end))

    def build(self, **changes):
        return build_timeline(TimelineInput(**{**self.data, **changes}), self.now)

    def test_window_clips_visible_but_preserves_original_interval(self):
        result = self.build(segments=[self.segment("A", -1, 1), self.segment("B", 11, 13),
                                      self.segment("C", 12, 14)])
        self.assertEqual(len(result.items), 2)
        self.assertEqual(result.items[0].visible_starts_at, self.now)
        self.assertEqual(result.items[0].segment.starts_at, self.now - timedelta(hours=1))
        self.assertEqual(result.items[1].visible_ends_at, self.now + timedelta(hours=12))

    def test_conflicts_exclude_waiting_and_touching_intervals(self):
        segments = [self.segment("A", 1, 3, "loading"), self.segment("B", 2, 4),
                    self.segment("C", 3, 5, "waiting"), self.segment("D", 4, 6)]
        result = self.build(segments=segments)
        self.assertEqual([entry.segment_ids for entry in result.conflicts], [("A", "B")])

    def test_today_uses_korean_midnight_and_48h_uses_now(self):
        result = self.build(view="today")
        self.assertEqual(result.window_starts_at, datetime(2025, 12, 31, 15, tzinfo=timezone.utc))
        self.assertEqual(result.window_ends_at, datetime(2026, 1, 1, 15, tzinfo=timezone.utc))
        self.assertEqual(self.build(view="48h").window_ends_at, self.now + timedelta(hours=48))

    def test_invalid_intervals_duplicate_ids_and_future_snapshot(self):
        with self.assertRaises(ValidationError):
            self.build(segments=[self.segment("A", 1, 1)])
        segment = self.segment("A", 1, 2)
        with self.assertRaises(ValidationError):
            self.build(segments=[segment, segment])
        result = self.build(received_at=self.now + timedelta(seconds=1))
        self.assertEqual((result.status, result.reason), ("unavailable", "received_in_future"))

    def test_http_is_simulation_only(self):
        now = datetime.now(timezone.utc) - timedelta(seconds=1)
        body = {**self.data, "observed_at": now.isoformat(), "received_at": now.isoformat()}
        response = TestClient(app).post("/v1/simulation/berth-timeline", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["source_mode"], "simulation")
        self.assertEqual(response.json()["items"], [])


if __name__ == "__main__":
    unittest.main()
