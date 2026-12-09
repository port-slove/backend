import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.ais_simulation import AisStreamPosition
from app.ais_store import AisObservationStore
from app.api.main import create_app
from app.mvp_jit_simulation import calculate_jit

UTC = timezone.utc
T0 = datetime(2026, 11, 16, 1, 0, tzinfo=UTC)
NOW = T0 + timedelta(minutes=10)


def report(mmsi, minutes, lat, lon, sog):
    prov = (T0 + timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S.000000000 +0000 UTC")
    return AisStreamPosition.model_validate(
        {
            "MessageType": "PositionReport",
            "MetaData": {"MMSI": mmsi, "time_utc": prov},
            "Message": {
                "PositionReport": {
                    "UserID": mmsi,
                    "Valid": True,
                    "Latitude": lat,
                    "Longitude": lon,
                    "Sog": sog,
                    "Cog": 180.0,
                    "Timestamp": 10,
                }
            },
        }
    )


class MvpApiTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Path(self._tmp.name) / "nested" / "ais.sqlite"  # parent dir is created on demand
        self.store = AisObservationStore(self.db)
        self._seed()
        self.app = create_app(clock=lambda: NOW, ais_db_path=str(self.db))
        self.client = TestClient(self.app)

    def tearDown(self):
        self._tmp.cleanup()

    def _insert(self, rep, minutes, mmsi):
        self.store.insert(
            port_code="incheon",
            received_at=T0 + timedelta(minutes=minutes),
            report=rep,
            position_status="unverified",
            reason_codes=["position_not_independently_verified"],
        )

    def _seed(self):
        # good vessel: 24 nm north of the reference point, steady 12 kn toward it
        self._insert(report(111111111, 0, 37.85, 126.60, 12.0), 0, 111111111)
        self._insert(report(111111111, 10, 37.85 - 2 / 60, 126.60, 12.0), 10, 111111111)
        # alert vessel: 48 nm jump in one hour
        self._insert(report(222222222, 0, 37.60, 126.60, 48.0), 0, 222222222)
        self._insert(report(222222222, 60, 36.80, 126.60, 48.0), 60, 222222222)

    def _row_count(self):
        with closing(sqlite3.connect(self.db)) as conn:
            return conn.execute("SELECT COUNT(*) FROM ais_observations").fetchone()[0]

    def test_recent_observations_limit_each_vessel_and_break_time_ties_by_id(self):
        self._insert(report(111111111, 10, 37.7, 126.60, 12.0), 10, 111111111)
        rows = self.store.recent_observations("incheon", 1)
        self.assertEqual([row.mmsi for row in rows], [111111111, 222222222])
        self.assertEqual(rows[0].latitude, 37.7)
        self.assertEqual(self.store.recent_observations("busan", 1), [])

    def test_jit_paginates_all_eligible_vessels_and_only_calculates_requested_page(self):
        for mmsi in range(300000000, 300000017):
            self._insert(report(mmsi, 10, 37.50, 126.60, 12.0), 10, mmsi)
        for mmsi, minutes, speed in [(400000001, -21, 12), (400000002, 10, 2.9), (400000003, 11, 12)]:
            self._insert(report(mmsi, minutes, 37.50, 126.60, speed), minutes, mmsi)

        with patch("app.mvp_jit_simulation.calculate_jit", wraps=calculate_jit) as calculate:
            url = "/v1/mvp/jit-recommendations"
            results = []
            for page, size in [(1, 6), (2, 6), (3, 6), (4, 6)]:
                response = self.client.get(url, params={"page": page, "page_size": size})
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                self.assertEqual(result["total"], 18)
                self.assertEqual(result["has_next"], page < 3)
                self.assertEqual(len(result["items"]), 6 if page <= 3 else 0)
                self.assertEqual(calculate.call_count, min(page, 3) * 6)
                results.extend(result["items"])

        self.assertEqual({item["mmsi"] for item in results}, {111111111, *range(300000000, 300000017)})
        self.assertEqual(
            [item["mmsi"] for item in results if item["mmsi"] >= 300000000], list(range(300000000, 300000017))
        )
        self.assertEqual(len({item["mmsi"] for item in results}), 18)
        for item in results:
            self.assertIsNotNone(item["target_eta"])
            self.assertEqual(item["ais_position_status"], "unverified")
            self.assertEqual(item["operational_recommendation_status"], "held")
            self.assertEqual(item["jit"]["source_mode"], "simulation")
        self.assertIsNone(self.store.latest_run("incheon"))

    def test_jit_pagination_handles_empty_port_and_invalid_bounds(self):
        url = "/v1/mvp/jit-recommendations"
        response = self.client.get(url, params={"port": "busan"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["items"], [])
        self.assertEqual(response.json()["total"], 0)
        for params in ({"page": 0}, {"page_size": 0}, {"page_size": 51}):
            self.assertEqual(self.client.get(url, params=params).status_code, 422)

    def test_vessels_view_reports_reliability_and_live_mode(self):
        body = self.client.get("/v1/mvp/vessels", params={"port": "incheon"}).json()
        by_mmsi = {v["mmsi"]: v for v in body["vessels"]}
        self.assertEqual(body["data_status"], "ok")
        self.assertEqual(by_mmsi[111111111]["reliability"]["status"], "ok")
        self.assertEqual(by_mmsi[111111111]["source_mode"], "live")
        self.assertEqual(by_mmsi[111111111]["map_state"], "under_way")
        self.assertEqual(by_mmsi[222222222]["reliability"]["status"], "alert")
        self.assertEqual(by_mmsi[222222222]["map_state"], "verification_required")
        self.assertEqual(by_mmsi[111111111]["freshness"], "fresh")
        self.assertIn("assumptions", body)

    def test_alerts_sorted_by_severity_with_reasons(self):
        body = self.client.get("/v1/mvp/alerts", params={"port": "incheon"}).json()
        self.assertEqual([a["mmsi"] for a in body["alerts"]], [222222222])
        alert = body["alerts"][0]
        self.assertEqual(alert["severity"], "high")
        self.assertTrue(alert["anomaly"])
        self.assertIn("impossible_speed", {r["code"] for r in alert["reasons"]})

    def test_stale_observations_are_flagged_without_changing_score(self):
        late = TestClient(create_app(clock=lambda: NOW + timedelta(hours=2), ais_db_path=str(self.db)))
        body = late.get("/v1/mvp/vessels", params={"port": "incheon"}).json()
        vessel = next(v for v in body["vessels"] if v["mmsi"] == 111111111)
        self.assertEqual(vessel["freshness"], "stale")
        self.assertEqual(vessel["reliability"]["score"], 100)

    def test_recommendations_hold_alert_and_advise_clean_vessel(self):
        payload = {
            "port": "incheon",
            "berths": [{"berth_id": "B1", "available_at_utc": (T0 + timedelta(hours=3)).isoformat()}],
            "vessels": [
                {
                    "mmsi": 111111111,
                    "berth_id": "B1",
                    "min_speed_kn": 5,
                    "max_speed_kn": 16,
                    "ref_speed_kn": 12,
                    "ref_fuel_t_per_h": 2,
                },
                {
                    "mmsi": 222222222,
                    "berth_id": "B1",
                    "min_speed_kn": 5,
                    "max_speed_kn": 16,
                    "ref_speed_kn": 12,
                    "ref_fuel_t_per_h": 2,
                },
            ],
        }
        before = self._row_count()
        body = self.client.post("/v1/mvp/recommendations", json=payload).json()
        self.assertEqual(self._row_count(), before)  # raw observations untouched
        plans = {p["mmsi"]: p for p in body["plans"]}
        self.assertEqual(plans[111111111]["status"], "advised")
        self.assertEqual(plans[111111111]["berth_source"], "simulation")
        self.assertIsNotNone(plans[111111111]["eta_utc"])
        self.assertNotEqual(plans[111111111]["eta_utc"], plans[111111111]["target_eta_utc"])
        self.assertEqual((plans[222222222]["status"], plans[222222222]["reason"]), ("held", "alert"))
        self.assertEqual(body["berth_timeline"][0]["source"], "simulation")
        self.assertIsNotNone(body["run_id"])

    def test_recommendation_is_deterministic_for_same_inputs(self):
        payload = {
            "port": "incheon",
            "now_utc": NOW.isoformat(),
            "berths": [{"berth_id": "B1", "available_at_utc": (T0 + timedelta(hours=3)).isoformat()}],
            "vessels": [
                {
                    "mmsi": 111111111,
                    "berth_id": "B1",
                    "min_speed_kn": 5,
                    "max_speed_kn": 16,
                    "ref_speed_kn": 12,
                    "ref_fuel_t_per_h": 2,
                }
            ],
        }
        first = self.client.post("/v1/mvp/recommendations", json=payload).json()
        second = self.client.post("/v1/mvp/recommendations", json=payload).json()
        self.assertEqual(first["plans"], second["plans"])
        self.assertEqual(first["berth_timeline"], second["berth_timeline"])

    def test_missing_spec_and_unknown_vessel_are_explicit(self):
        payload = {
            "port": "incheon",
            "berths": [{"berth_id": "B1", "available_at_utc": (T0 + timedelta(hours=3)).isoformat()}],
            "vessels": [
                {"mmsi": 111111111, "berth_id": "B1"},
                {
                    "mmsi": 999999999,
                    "berth_id": "B1",
                    "min_speed_kn": 5,
                    "max_speed_kn": 16,
                    "ref_speed_kn": 12,
                    "ref_fuel_t_per_h": 2,
                },
            ],
        }
        plans = {
            p["mmsi"]: p for p in self.client.post("/v1/mvp/recommendations", json=payload).json()["plans"]
        }
        self.assertEqual(plans[111111111]["status"], "spec_missing")
        self.assertEqual(plans[999999999]["status"], "no_observation")

    def test_kpis_before_and_after_a_run(self):
        empty = self.client.get("/v1/mvp/kpis", params={"port": "busan"}).json()
        self.assertEqual(empty["data_status"], "no_recommendation_run")
        self.assertIsNone(empty["fuel_saved_t"])
        self.assertEqual(empty["approaching_vessel_count"], 0)

        payload = {
            "port": "incheon",
            "berths": [{"berth_id": "B1", "available_at_utc": (T0 + timedelta(hours=3)).isoformat()}],
            "vessels": [
                {
                    "mmsi": 111111111,
                    "berth_id": "B1",
                    "min_speed_kn": 5,
                    "max_speed_kn": 16,
                    "ref_speed_kn": 12,
                    "ref_fuel_t_per_h": 2,
                }
            ],
        }
        self.client.post("/v1/mvp/recommendations", json=payload)
        kpi = self.client.get("/v1/mvp/kpis", params={"port": "incheon"}).json()
        self.assertEqual(kpi["data_status"], "ok")
        self.assertEqual(kpi["advised_count"], 1)
        self.assertGreater(kpi["fuel_saved_t"], 0)
        self.assertIsNone(kpi["acceptance_rate"])
        self.assertEqual(kpi["acceptance_rate_reason"], "no_transmission_in_mvp")
        self.assertEqual(kpi["alert_count"], 1)
        self.assertGreaterEqual(kpi["approaching_vessel_count"], 1)

    def test_empty_port_reports_no_observations(self):
        body = self.client.get("/v1/mvp/vessels", params={"port": "busan"}).json()
        self.assertEqual(body["data_status"], "no_observations")
        self.assertEqual(body["vessels"], [])

    def test_invalid_inputs_are_rejected(self):
        base = {"port": "incheon", "berths": [], "vessels": []}
        self.assertEqual(
            self.client.post("/v1/mvp/recommendations", json={**base, "port": "osaka"}).status_code, 422
        )
        naive = {**base, "berths": [{"berth_id": "B1", "available_at_utc": "2026-11-16T03:00:00"}]}
        self.assertEqual(self.client.post("/v1/mvp/recommendations", json=naive).status_code, 422)
        swapped = {
            **base,
            "vessels": [
                {"mmsi": 1, "min_speed_kn": 9, "max_speed_kn": 5, "ref_speed_kn": 12, "ref_fuel_t_per_h": 2}
            ],
        }
        self.assertEqual(self.client.post("/v1/mvp/recommendations", json=swapped).status_code, 422)
        dup = {
            **base,
            "berths": [
                {"berth_id": "B1", "available_at_utc": T0.isoformat()},
                {"berth_id": "B1", "available_at_utc": T0.isoformat()},
            ],
        }
        self.assertEqual(self.client.post("/v1/mvp/recommendations", json=dup).status_code, 422)

    def test_run_is_persisted_with_input_and_result(self):
        payload = {"port": "incheon", "berths": [], "vessels": [{"mmsi": 111111111}]}
        body = self.client.post("/v1/mvp/recommendations", json=payload).json()
        stored = self.store.latest_run("incheon")
        self.assertEqual(stored["run_id"], body["run_id"])
        self.assertEqual(stored["result"]["plans"][0]["status"], "berth_unavailable")
        with closing(sqlite3.connect(self.db)) as conn:
            row = conn.execute("SELECT input_json FROM mvp_recommendation_runs").fetchone()
        self.assertEqual(json.loads(row[0])["port"], "incheon")


if __name__ == "__main__":
    unittest.main()
