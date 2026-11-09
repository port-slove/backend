import unittest

from fastapi.testclient import TestClient

from app.api.main import app


class KmaSimulationApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_sea_observation_converts_kst_and_marks_simulation(self):
        data = {"TP": "BUOY", "STN_ID": 123, "STN_KO": "test", "TM": "202601010900",
                "WH": 0.75, "WD": 76, "WS": 5}
        response = self.client.post("/v1/simulation/sea-observation", json=data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["observed_at"], "2026-01-01T00:00:00Z")
        self.assertEqual(response.json()["source_mode"], "simulation")
        self.assertEqual(response.json()["data_kind"], "observation")

    def test_buoy_keeps_both_sensor_values_and_wave_period(self):
        data = {"STN": 123, "TM": "202601010900", "WD1": 45, "WD2": 50,
                "WS1": 5, "WS2": None, "WH_SIG": 0.75, "WP": 5.5}
        response = self.client.post("/v1/simulation/buoy-observation", json=data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["WP"], 5.5)
        self.assertIsNone(response.json()["data"]["WS2"])
        self.assertEqual(response.json()["data"]["WD2"], 50)

    def test_forecast_is_not_reported_as_observation(self):
        data = {"regId": "12B20100", "tmFc": "202601010900", "numEf": 1,
                "ws1": 4, "ws2": 8, "wh1": 1, "wh2": 2}
        result = self.client.post("/v1/simulation/sea-forecast", json=data).json()
        self.assertEqual((result["data_kind"], result["source_mode"]), ("forecast", "simulation"))
        self.assertIsNone(result["observed_at"])
        self.assertEqual(result["data"]["regId"], "12B20100")

    def test_small_zone_utc_and_horizon(self):
        data = {"tma_fc": "2025012500", "tma_ef": "2025012609", "Lzone": 1, "Szone": 1,
                "lat_lb": 34, "lon_lb": 128, "lat_lt": 35, "lon_lt": 128,
                "lat_rt": 35, "lon_rt": 129, "lat_rb": 34, "lon_rb": 129,
                "wh_sig": 2, "wvprd_max": 6}
        response = self.client.post("/v1/simulation/small-zone-forecast", json=data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["forecast_valid_at"], "2025-01-26T09:00:00Z")
        for valid in ("2025012400", "2025012501", "2025012900"):
            with self.subTest(valid=valid):
                self.assertEqual(self.client.post("/v1/simulation/small-zone-forecast",
                                                 json={**data, "tma_ef": valid}).status_code, 422)

    def test_sea_forecast_page_preserves_response_metadata(self):
        item = {"regId": "12B20100", "tmFc": "202601010900", "numEf": 1}
        data = {"resultCode": "00", "resultMsg": "OK", "numOfRows": 10, "pageNo": 1,
                "totalCount": 1, "dataType": "JSON", "items": [item]}
        response = self.client.post("/v1/simulation/sea-forecast-page", json=data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["totalCount"], 1)
        self.assertEqual(response.json()["data"]["items"][0]["regId"], "12B20100")
        self.assertEqual(self.client.post("/v1/simulation/sea-forecast-page",
                                          json={**data, "totalCount": 0}).status_code, 422)

    def test_invalid_and_unknown_fields_are_rejected(self):
        data = {"TP": "BUOY", "STN_ID": 123, "STN_KO": "test", "TM": "202601010900",
                "WH": 0.75, "WD": 361, "WS": 5}
        self.assertEqual(self.client.post("/v1/simulation/sea-observation", json=data).status_code, 422)
        self.assertEqual(self.client.post("/v1/simulation/sea-observation",
                                          json={**data, "WD": 0, "extra": 1}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
