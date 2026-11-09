import unittest
from datetime import datetime, timedelta, timezone

from app.marine_observation import normalize_kma_observation


class MarineObservationTests(unittest.TestCase):
    def setUp(self):
        self.values = {
            "station_id": "station-1",
            "observed_at_kst": datetime(2026, 1, 1, 9, tzinfo=timezone(timedelta(hours=9))),
            "received_at": datetime(2026, 1, 1, 0, 1, tzinfo=timezone.utc),
            "wind_direction_deg": 76,
            "wind_speed_mps": 5,
            "significant_wave_height_m": 0.75,
        }

    def test_normalizes_timestamps_and_preserves_units_and_source(self):
        result = normalize_kma_observation(**self.values)
        self.assertEqual(result.observed_at, datetime(2026, 1, 1, tzinfo=timezone.utc))
        self.assertEqual(result.received_at, self.values["received_at"])
        self.assertEqual((result.wind_direction_deg, result.wind_speed_mps), (76, 5))
        self.assertEqual(result.significant_wave_height_m, 0.75)
        self.assertEqual((result.source, result.source_mode), ("kma_marine_observation", "live"))

    def test_unavailable_values_remain_unavailable(self):
        self.values.update(wind_direction_deg=None, wind_speed_mps=None, significant_wave_height_m=None)
        result = normalize_kma_observation(**self.values)
        self.assertIsNone(result.wind_speed_mps)
        self.assertIsNone(result.significant_wave_height_m)
        self.assertIsNone(result.wind_direction_deg)

    def test_invalid_values_rejected(self):
        for field, value in [("wind_direction_deg", 361), ("wind_speed_mps", -1),
                             ("wind_speed_mps", float("nan")), ("significant_wave_height_m", True)]:
            with self.subTest(field=field, value=value):
                values = {**self.values, field: value}
                with self.assertRaises(ValueError):
                    normalize_kma_observation(**values)

    def test_missing_station_or_bad_times_rejected(self):
        for changes in [
            {"station_id": " "},
            {"observed_at_kst": datetime(2026, 1, 1, 9)},
            {"received_at": datetime(2026, 1, 1)},
            {"received_at": datetime(2025, 12, 31, 23, tzinfo=timezone.utc)},
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                normalize_kma_observation(**{**self.values, **changes})


if __name__ == "__main__":
    unittest.main()
