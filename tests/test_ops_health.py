import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import ops_health
from app.ai_analysis_history import AiAnalysisHistory
from app.api.main import create_app

NOW = datetime(2026, 11, 29, 3, 0, tzinfo=timezone.utc)


class RuleTests(unittest.TestCase):
    def test_overall_is_worst_component(self):
        comps = {
            "a": ops_health.component("ok", "x"),
            "b": ops_health.component("degraded", "y"),
        }
        self.assertEqual(
            ops_health.build_summary(now=NOW, backend_started=NOW, components=comps)["overall"], "degraded"
        )
        comps["c"] = ops_health.component("unavailable", "z")
        self.assertEqual(
            ops_health.build_summary(now=NOW, backend_started=NOW, components=comps)["overall"], "unavailable"
        )

    def test_ais_states(self):
        self.assertEqual(ops_health.ais_component("subscribed", 0)["state"], "ok")
        self.assertEqual(ops_health.ais_component("connecting", 0)["state"], "degraded")
        self.assertEqual(ops_health.ais_component("disconnected", 0)["state"], "degraded")
        self.assertEqual(ops_health.ais_component("not_configured", None)["state"], "unavailable")
        self.assertEqual(ops_health.ais_component("redis_unavailable", None)["state"], "unavailable")

    def test_pipeline_states(self):
        self.assertEqual(ops_health.pipeline_component(None)["state"], "unavailable")
        empty = {
            "counts": {},
            "ok_latency_ms_p50": None,
            "ok_latency_ms_p95": None,
            "last_computed_at_utc": None,
        }
        self.assertEqual(ops_health.pipeline_component(empty)["state"], "degraded")
        all_ok = dict(empty, counts={"ok": 5})
        self.assertEqual(ops_health.pipeline_component(all_ok)["state"], "ok")
        mixed = dict(empty, counts={"ok": 3, "unavailable": 2})
        self.assertEqual(ops_health.pipeline_component(mixed)["state"], "degraded")
        none_ok = dict(empty, counts={"unavailable": 4})
        self.assertEqual(ops_health.pipeline_component(none_ok)["state"], "unavailable")

    def test_no_redis_means_last_event_unavailable(self):
        import asyncio

        result = asyncio.run(ops_health.last_event_component(None, NOW))
        self.assertEqual(result["state"], "unavailable")
        self.assertIsNone(result["age_seconds"])


class HistorySummaryTests(unittest.TestCase):
    def test_counts_and_p95_within_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = AiAnalysisHistory(Path(tmp) / "h.sqlite")
            base = NOW - timedelta(minutes=5)
            for i, (status, lat) in enumerate(
                [("ok", 10.0), ("ok", 20.0), ("ok", 40.0), ("unavailable", None)]
            ):
                history.insert(
                    {
                        "mmsi": "1",
                        "port_code": "incheon",
                        "received_at_utc": base.isoformat(),
                        "computed_at_utc": (base + timedelta(seconds=i)).isoformat(),
                        "latency_ms": lat,
                        "status": status,
                        "model": "m",
                    }
                )
            summary = history.summary(NOW - timedelta(minutes=15))
            self.assertEqual(summary["counts"], {"ok": 3, "unavailable": 1})
            self.assertEqual(summary["ok_latency_ms_p50"], 20.0)
            self.assertEqual(summary["ok_latency_ms_p95"], 40.0)
            old = history.summary(NOW + timedelta(minutes=1))
            self.assertEqual(old["counts"], {})


class OpsRouteTests(unittest.TestCase):
    def test_summary_reports_unconfigured_pipeline_without_secrets(self):
        env = {
            "POPO_AISSTREAM_API_KEY": "",
            "POPO_AISSTREAM_BBOX": "",
            "POPO_AI_URL": "http://127.0.0.1:9",
        }
        with patch.dict("os.environ", env), TestClient(create_app()) as client:
            body = client.get("/v1/ops/health").json()
        self.assertEqual(body["overall"], "unavailable")
        self.assertEqual(body["components"]["redis"]["state"], "unavailable")
        self.assertEqual(body["components"]["popo_ai"]["state"], "unavailable")
        self.assertEqual(body["components"]["ais_subscription"]["state"], "unavailable")
        self.assertEqual(body["components"]["backend"]["state"], "ok")
        self.assertNotIn("APIKey", str(body))

    def test_ops_page_is_html_and_reads_summary_endpoint(self):
        with TestClient(create_app()) as client:
            response = client.get("/ops")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        self.assertIn("/v1/ops/health", response.text)
        self.assertNotIn("http://", response.text)
        self.assertNotIn("https://", response.text)


if __name__ == "__main__":
    unittest.main()
