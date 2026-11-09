import unittest
from datetime import datetime, timedelta, timezone

from app.marine_collection import CollectionError, MarineCollector
from app.marine_observation import normalize_kma_observation


class MarineCollectorTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.observation = normalize_kma_observation(
            station_id="station-1",
            observed_at_kst=self.now.astimezone(timezone(timedelta(hours=9))),
            received_at=self.now,
            wind_direction_deg=76,
            wind_speed_mps=5,
            significant_wave_height_m=0.75,
        )

    def test_collects_immediately_and_at_ten_minute_boundary(self):
        calls = []

        def fetch():
            calls.append(1)
            return self.observation

        collector = MarineCollector(fetch)
        self.assertEqual(collector.collect_if_due(self.now).status, "available")
        self.assertIsNone(collector.collect_if_due(self.now + timedelta(minutes=9, seconds=59)))
        self.assertEqual(collector.collect_if_due(self.now + timedelta(minutes=10)).observation, self.observation)
        self.assertEqual(len(calls), 2)

    def test_failed_attempt_clears_current_value_and_waits_for_next_interval(self):
        outcomes = iter([self.observation, CollectionError(), self.observation])

        def fetch():
            value = next(outcomes)
            if isinstance(value, Exception):
                raise value
            return value

        collector = MarineCollector(fetch)
        collector.collect_if_due(self.now)
        result = collector.collect_if_due(self.now + timedelta(minutes=10))
        self.assertEqual((result.status, result.observation), ("unavailable", None))
        self.assertIsNone(collector.collect_if_due(self.now + timedelta(minutes=11)))
        self.assertEqual(collector.collect_if_due(self.now + timedelta(minutes=20)).status, "available")

    def test_invalid_provider_output_and_clock_errors(self):
        collector = MarineCollector(lambda: None)
        self.assertEqual(collector.collect_if_due(self.now).status, "unavailable")
        with self.assertRaises(ValueError):
            collector.collect_if_due(self.now - timedelta(seconds=1))
        with self.assertRaises(ValueError):
            collector.collect_if_due(datetime(2026, 1, 1))


if __name__ == "__main__":
    unittest.main()
