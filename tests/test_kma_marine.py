import io
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from app.kma_marine import CollectionError, decode_observation, fetch_observation

# 2026-11-22에 실제 기상청 해양관측 API가 반환한 형식(EUC-KR, 쉼표 구분)을 그대로 옮긴 샘플이다.
REAL_HEADER = (
    "#  1. TP      : 관측지점 종류 (B:BUOY, C:파고BUOY, D:표준BUOY, L:등표, N:해양기상관측, F:기상부이, G:파랑계, J:등대1호)\n"
    "#           TM       STN                   STN           LON           LAT     WH   WD     WS     WS     TW     TA      PA     HM\n"
    "#          KST        ID                    KO           deg           deg      m  deg    m/s    GST      C      C     hPa      %\n"
)
REAL_ROWS = (
    "B, 202611221400,    21229,               울릉도, 131.11440000,  37.45540000,   1.6, 280,   5.0,   8.8,  18.0,   7.6, 1027.0,  46.0, ,=\n"
    "B, 202611221400,    22101,               흑산도, 126.01880000,  37.23610000,   0.4, 169,   2.9,   5.1,  15.6,   4.9, 1029.5,  61.0, ,=\n"
    "B, 202611221400,    22188,                 영덕, 128.22500000,  34.39170000,   0.4, 305,   4.2,   7.7,  17.1,   8.1, 1029.5,  50.0, 0000000000000000100   ,=\n"
)
REAL_SAMPLE = REAL_HEADER + REAL_ROWS


class KmaMarineTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 22, 6, 0, tzinfo=timezone.utc)

    def test_real_response_row_is_normalized_from_kst(self):
        value = decode_observation(REAL_SAMPLE, "22101", self.now)
        self.assertEqual(value.observed_at, datetime(2026, 11, 22, 5, 0, tzinfo=timezone.utc))
        self.assertEqual(
            (value.station_id, value.wind_direction_deg, value.wind_speed_mps), ("22101", 169, 2.9)
        )
        self.assertEqual(value.significant_wave_height_m, 0.4)
        self.assertEqual(value.source_mode, "live")

    def test_other_station_row_is_selected_by_station_id(self):
        value = decode_observation(REAL_SAMPLE, "22188", self.now)
        self.assertEqual((value.station_id, value.wind_direction_deg), ("22188", 305))

    def test_empty_measurement_field_becomes_unavailable(self):
        text = REAL_HEADER + "B, 202611221400, 22101, 흑산도, 126.0, 37.2, , , , , , , , , ,=\n"
        value = decode_observation(text, "22101", self.now)
        self.assertIsNone(value.wind_direction_deg)
        self.assertIsNone(value.wind_speed_mps)
        self.assertIsNone(value.significant_wave_height_m)

    def test_unknown_layout_missing_station_and_invalid_value_fail_closed(self):
        row = "B, 202611221400, 22101, 흑산도, 126.0, 37.2, 0.4, 169, 2.9, 5.1, 15.6, 4.9, 1029.5, 61.0, ,="
        for text, station in [
            ("provider error", "22101"),
            ("B, 202611221400, 22101", "22101"),
            (REAL_HEADER + row, "999999"),
            (REAL_HEADER + row.replace(", 0.4,", ", -99,"), "22101"),
            (REAL_HEADER + row.replace("202611221400", "202611231400"), "22101"),
            (REAL_HEADER + row.replace("202611221400", "bad-time"), "22101"),
        ]:
            with self.subTest(text=text, station=station), self.assertRaises(CollectionError):
                decode_observation(text, station, self.now)

    def test_transport_failure_does_not_echo_secret(self):
        with patch("app.kma_marine.HTTPSConnection", side_effect=OSError("test-key")):
            with self.assertRaises(CollectionError) as error:
                fetch_observation("22101", "test-key", clock=lambda: self.now)
        self.assertNotIn("test-key", str(error.exception))
        self.assertIsNone(error.exception.__cause__)
        self.assertTrue(error.exception.__suppress_context__)

    def test_mocked_fetch_decodes_cp949_response(self):
        connection = MagicMock()
        response = io.BytesIO(REAL_SAMPLE.encode("cp949"))
        response.status = 200
        connection.getresponse.return_value = response
        with patch("app.kma_marine.HTTPSConnection", return_value=connection):
            value = fetch_observation("22101", "test-key", clock=lambda: self.now)
        self.assertEqual(value.station_id, "22101")
        self.assertEqual(value.wind_speed_mps, 2.9)

    def test_non_cp949_bytes_fail_as_provider_request_failure(self):
        connection = MagicMock()
        response = io.BytesIO(b"\xff\xfe\xfd")
        response.status = 200
        connection.getresponse.return_value = response
        with patch("app.kma_marine.HTTPSConnection", return_value=connection):
            with self.assertRaises(CollectionError):
                fetch_observation("22101", "test-key", clock=lambda: self.now)

    def test_oversized_response_is_rejected(self):
        connection = MagicMock()
        response = io.BytesIO(b"x" * 1_000_001)
        response.status = 200
        connection.getresponse.return_value = response
        with patch("app.kma_marine.HTTPSConnection", return_value=connection):
            with self.assertRaises(CollectionError):
                fetch_observation("22101", "test-key", clock=lambda: self.now)


if __name__ == "__main__":
    unittest.main()
