import io
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from app.kma_marine import CollectionError, decode_observation, fetch_observation


class KmaMarineTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, 0, 1, tzinfo=timezone.utc)
        # Synthetic data exercises the documented field names, not a real KMA response sample.
        self.sample = "# TP STN_ID STN_KO TM WH WD WS\nBUOY 123 test 202601010900 0.75 76 5\n"

    def test_documented_fields_and_kst_are_normalized(self):
        value = decode_observation(self.sample, "123", self.now)
        self.assertEqual(value.observed_at, datetime(2026, 1, 1, tzinfo=timezone.utc))
        self.assertEqual((value.station_id, value.wind_direction_deg, value.wind_speed_mps), ("123", 76, 5))
        self.assertEqual(value.significant_wave_height_m, 0.75)

    def test_unknown_layout_missing_station_and_invalid_value_fail_closed(self):
        for text, station in [
            ("provider error", "123"),
            (self.sample, "999"),
            (self.sample.replace("0.75", "-99"), "123"),
            (self.sample.replace("202601010900", "202601020900"), "123"),
        ]:
            with self.subTest(text=text, station=station), self.assertRaises(CollectionError):
                decode_observation(text, station, self.now)

    def test_transport_failure_does_not_echo_secret(self):
        with patch("app.kma_marine.HTTPSConnection", side_effect=OSError("test-key")):
            with self.assertRaises(CollectionError) as error:
                fetch_observation("123", "test-key", clock=lambda: self.now)
        self.assertNotIn("test-key", str(error.exception))
        self.assertIsNone(error.exception.__cause__)
        self.assertTrue(error.exception.__suppress_context__)

    def test_mocked_fetch_and_oversized_response(self):
        connection = MagicMock()
        response = io.BytesIO(self.sample.encode())
        response.status = 200
        connection.getresponse.return_value = response
        with patch("app.kma_marine.HTTPSConnection", return_value=connection):
            value = fetch_observation("123", "test-key", clock=lambda: self.now)
        self.assertEqual(value.station_id, "123")
        response = io.BytesIO(b"x" * 1_000_001)
        response.status = 200
        connection.getresponse.return_value = response
        with patch("app.kma_marine.HTTPSConnection", return_value=connection):
            with self.assertRaises(CollectionError):
                fetch_observation("123", "test-key", clock=lambda: self.now)


if __name__ == "__main__":
    unittest.main()
