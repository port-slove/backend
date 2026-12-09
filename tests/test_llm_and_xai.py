import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.ais_simulation import AisStreamPosition
from app.ais_store import AisObservationStore
from app.api.llm_routes import register_llm_routes
from app.api.main import create_app
from app.llm_client import LlmGatewayClient

UTC = timezone.utc


class LlmAndXaiTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Path(self._tmp.name) / "xai.sqlite"
        self.now = datetime(2026, 12, 9, 3, 0, tzinfo=UTC)
        store = AisObservationStore(self.db)
        for idx, (lat, lon, sog, cog) in enumerate(
            [(37.40, 126.50, 12.0, 90.0), (37.49, 126.62, 42.0, 175.0)]
        ):
            t = self.now - timedelta(minutes=10 - idx * 9)
            rep = AisStreamPosition.model_validate(
                {
                    "MessageType": "PositionReport",
                    "MetaData": {
                        "MMSI": 440100001,
                        "time_utc": t.strftime("%Y-%m-%d %H:%M:%S.000000000 +0000 UTC"),
                    },
                    "Message": {
                        "PositionReport": {
                            "UserID": 440100001,
                            "Valid": True,
                            "Latitude": lat,
                            "Longitude": lon,
                            "Sog": sog,
                            "Cog": cog,
                            "Timestamp": 10,
                        }
                    },
                }
            )
            store.insert(
                port_code="incheon",
                received_at=t,
                report=rep,
                position_status="unverified",
                reason_codes=["position_not_independently_verified"],
            )

        self.app = create_app(
            clock=lambda: self.now,
            ais_db_path=str(self.db),
            auth_secret="test-secret",
        )
        self.client = TestClient(self.app)

    def tearDown(self):
        self._tmp.cleanup()

    def test_vessel_xai_returns_four_signals(self):
        res = self.client.get("/v1/ops/vessels/440100001/xai")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["mmsi"], 440100001)
        self.assertEqual(sum(item["pct"] for item in body["contributions"]), 100)
        self.assertEqual(len(body["step_timeline"]), 31)
        self.assertIn("radius_m", body["prediction_ellipse"])
        self.assertTrue(body["prediction_ellipse"]["outside_95_ci"])
        self.assertEqual(sum(item["weight_pct"] for item in body["attention_weights"]), 100)

    def test_llm_endpoints_work_in_fallback_and_live_gateway_mode(self):
        brief = self.client.post("/v1/llm/reliability-briefing", json={"mmsi": 440100001})
        self.assertEqual(brief.status_code, 200)
        self.assertEqual(brief.json()["source_mode"], "fallback")
        self.assertIn("440100001", brief.json()["briefing"])

        draft = self.client.post(
            "/v1/llm/action-draft",
            json={"mmsi": 440100001, "action_type": "vts_radio"},
        )
        self.assertEqual(draft.status_code, 200)
        self.assertIn("VHF", draft.json()["draft"])

        copilot = self.client.post(
            "/v1/llm/captain-copilot",
            json={"question": "11.2노트로 가면 어때요?", "proposed_speed_kn": 11.2},
        )
        self.assertEqual(copilot.status_code, 200)
        self.assertIn("11.2", copilot.json()["answer"])

        report = self.client.post("/v1/llm/shift-report", json={"shift_label": "야간 교대"})
        self.assertEqual(report.status_code, 200)
        self.assertIn("야간 교대", report.json()["report"])

        nl_filter = self.client.post("/v1/llm/vessel-filter", json={"query": "신뢰도 80점 이하 이상 선박"})
        self.assertEqual(nl_filter.status_code, 200)
        self.assertEqual(nl_filter.json()["status"], "verification_required")
        self.assertEqual(nl_filter.json()["max_score"], 80)

    def test_live_gateway_client_calls_chat_completions(self):
        captured: list[dict] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(
                {
                    "url": str(request.url),
                    "auth": request.headers.get("authorization"),
                    "body": json.loads(request.content.decode("utf-8")),
                }
            )
            return httpx.Response(
                200,
                json={
                    "model": "claude-sonnet-5-5",
                    "choices": [{"message": {"content": "실제 게이트웨이 응답입니다."}}],
                },
            )

        gateway = LlmGatewayClient(
            base_url="https://gateway.aitestbed.kr/v1",
            api_key="team-secret-key",
            model="claude-sonnet-5-5",
            transport=httpx.MockTransport(handler),
        )
        from fastapi import FastAPI

        mini = FastAPI()
        register_llm_routes(mini, db_path=lambda: str(self.db), clock=lambda: self.now, llm_client=gateway)
        mini_client = TestClient(mini)
        res = mini_client.post("/v1/llm/reliability-briefing", json={"mmsi": 440100001})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["source_mode"], "live")
        self.assertEqual(res.json()["briefing"], "실제 게이트웨이 응답입니다.")
        self.assertEqual(captured[0]["url"], "https://gateway.aitestbed.kr/v1/chat/completions")
        self.assertEqual(captured[0]["auth"], "Bearer team-secret-key")
        self.assertEqual(captured[0]["body"]["model"], "claude-sonnet-5-5")
