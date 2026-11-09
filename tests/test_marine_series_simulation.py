import unittest
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.main import app
from app.marine_series_simulation import MarineSeriesInput, latest_simulated_observation


class MarineSeriesTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, 0, 20, tzinfo=timezone.utc)
        self.record = dict(TP="BUOY", STN_ID=123, STN_KO="example", TM="202601010900",
                           WH=0.5, WD=90.0, WS=5.0)
        self.data = dict(schema_name="sea_observation", station_id=123, query_at=self.now, records=[self.record])

    def query(self, **changes):
        return latest_simulated_observation(MarineSeriesInput(**{**self.data, **changes}), self.now)

    def test_latest_kst_station_and_future_filter(self):
        records = [self.record, {**self.record, "TM": "202601010910", "WH": 1.0},
                   {**self.record, "STN_ID": 999, "TM": "202601010919"},
                   {**self.record, "TM": "202601010930", "WH": 5.0}]
        result = self.query(records=records)
        self.assertEqual((result.status, result.source_mode, result.freshness),
                         ("available", "simulation", "not_assessed"))
        self.assertEqual(result.observed_at, datetime(2026, 1, 1, 0, 10, tzinfo=timezone.utc))
        self.assertEqual((result.age_seconds, result.record.WH, result.refresh_interval_seconds), (600, 1, 600))

    def test_duplicate_is_idempotent_but_conflict_is_unavailable(self):
        self.assertEqual(self.query(records=[self.record, self.record]).status, "available")
        conflict = self.query(records=[self.record, {**self.record, "WS": 9.0}])
        self.assertEqual((conflict.status, conflict.reason, conflict.record),
                         ("unavailable", "conflicting_observations", None))

    def test_no_station_and_buoy_format(self):
        self.assertEqual(self.query(station_id=999).reason, "no_observation")
        buoy = dict(STN=123, TM="202601010900", WD1=90.0, WS1=5.0, WH_SIG=0.5, WP=6.0)
        result = self.query(schema_name="buoy_observation", records=[buoy])
        self.assertEqual((result.status, result.record.WH_SIG, result.record.WP), ("available", 0.5, 6.0))
        with self.assertRaises(ValidationError):
            self.query(schema_name="sea_observation", records=[buoy])

    def test_http_is_only_simulation(self):
        body = {**self.data, "query_at": self.now.isoformat()}
        response = TestClient(app).post("/v1/simulation/marine-series", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["source_mode"], response.json()["freshness"]),
                         ("simulation", "not_assessed"))


if __name__ == "__main__":
    unittest.main()
