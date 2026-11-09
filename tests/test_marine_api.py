import json
import unittest
from threading import Event
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.api.main import app, create_app
from app.marine_collection import CollectionError, CollectionResult, MarineCollector
from app.marine_observation import normalize_kma_observation


class MarineApiTests(unittest.TestCase):
    def test_configured_provider_runs_in_lifespan_without_exposing_key(self):
        called = Event()
        now = datetime.now(timezone.utc)
        observation = normalize_kma_observation(
            station_id="22101", observed_at_kst=now.astimezone(timezone(timedelta(hours=9))), received_at=now,
            wind_direction_deg=76, wind_speed_mps=5, significant_wave_height_m=1,
        )

        def fetch(station, key):
            self.assertEqual((station, key), ("22101", "test-secret"))
            called.set()
            return observation

        with patch.dict("os.environ", {"POPO_KMA_API_KEY": "test-secret", "POPO_KMA_STATION_ID": "22101"}), \
             patch("app.api.main.fetch_observation", fetch):
            with TestClient(create_app()) as client:
                self.assertTrue(called.wait(2))
                response = client.get("/v1/marine-observation")
                self.assertEqual(response.json()["status"], "available")
                self.assertEqual(response.json()["observation"]["source_mode"], "live")
                self.assertNotIn("test-secret", response.text)

    def test_unconfigured_provider_is_explicitly_unavailable(self):
        response = TestClient(app).get("/v1/marine-observation")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "status": "unavailable", "attempted_at": None, "observation": None, "reason": "not_configured",
            "freshness": "not_assessed"
        })

    def test_failed_collection_does_not_return_an_observation(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        application = create_app(lambda: CollectionResult("unavailable", now, None))
        data = TestClient(application).get("/v1/marine-observation").json()
        self.assertEqual((data["status"], data["reason"], data["observation"]),
                         ("unavailable", "collection_failed", None))
        self.assertEqual(datetime.fromisoformat(data["attempted_at"].replace("Z", "+00:00")), now)

    def test_observation_preserves_source_times_units_and_missing_values(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        observation = normalize_kma_observation(
            station_id="A", observed_at_kst=now.astimezone(timezone(timedelta(hours=9))), received_at=now,
            wind_direction_deg=76, wind_speed_mps=5, significant_wave_height_m=None,
        )
        application = create_app(lambda: CollectionResult("available", now, observation), clock=lambda: now)
        data = TestClient(application).get("/v1/marine-observation").json()
        self.assertEqual(data["status"], "available")
        self.assertEqual(data["observation"]["source_mode"], "live")
        self.assertEqual(data["observation"]["source"], "kma_marine_observation")
        self.assertEqual(data["observation"]["wind_speed_mps"], 5)
        self.assertIsNone(data["observation"]["significant_wave_height_m"])
        self.assertEqual(datetime.fromisoformat(data["observation"]["observed_at"].replace("Z", "+00:00")), now)

    def test_openapi_snapshot_matches_application(self):
        snapshot = Path("docs/api/openapi.json")
        self.assertEqual(json.loads(snapshot.read_text()), app.openapi())

    def test_collection_failure_reaches_http_without_stale_observation(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        observation = normalize_kma_observation(
            station_id="A", observed_at_kst=now.astimezone(timezone(timedelta(hours=9))), received_at=now,
            wind_direction_deg=76, wind_speed_mps=5, significant_wave_height_m=None,
        )
        outcomes = iter([observation, CollectionError()])

        def fetch():
            result = next(outcomes)
            if isinstance(result, Exception):
                raise result
            return result

        collector = MarineCollector(fetch)
        clock = [now]
        client = TestClient(create_app(lambda: collector.last_result, clock=lambda: clock[0]))
        collector.collect_if_due(now)
        self.assertEqual(client.get("/v1/marine-observation").json()["status"], "available")
        clock[0] = now + timedelta(minutes=10)
        collector.collect_if_due(clock[0])
        response = client.get("/v1/marine-observation").json()
        self.assertEqual(response["status"], "unavailable")
        self.assertIsNone(response["observation"])

    def test_overdue_collection_or_future_attempt_never_returns_old_observation(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        observation = normalize_kma_observation(
            station_id="A", observed_at_kst=now.astimezone(timezone(timedelta(hours=9))), received_at=now,
            wind_direction_deg=76, wind_speed_mps=5, significant_wave_height_m=None,
        )
        for delta, reason in [(timedelta(minutes=10), "collection_overdue"),
                              (timedelta(seconds=-1), "invalid_collection_time")]:
            application = create_app(lambda: CollectionResult("available", now, observation), clock=lambda: now + delta)
            data = TestClient(application).get("/v1/marine-observation").json()
            self.assertEqual((data["status"], data["reason"], data["observation"]), ("unavailable", reason, None))
            self.assertEqual(data["freshness"], "not_assessed")


if __name__ == "__main__":
    unittest.main()
