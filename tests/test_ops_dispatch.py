import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from app.ais_store import AisObservationStore
from app.api.main import create_app
from app.auth import DEFAULT_ADMIN_PASSWORD, UserStore

NOW = datetime(2026, 12, 9, 10, tzinfo=timezone.utc)
MMSI = 440123456
SEND = "/v1/ops/recommendations"
RECEIVE = "/v1/ops/captain/recommendation"
HISTORY = "/v1/ops/recommendations/history"


class OpsDispatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = str(Path(tmp.name) / "ops.sqlite")
        self.app = create_app(ais_db_path=self.db, clock=lambda: NOW, auth_secret="test-dispatch-secret")
        self.users = UserStore(self.db)
        AisObservationStore(self.db)
        self.admin = self.client("admin", role="admin")
        self.captain = self.client("captain")
        self.other = self.client("other")
        self.link(self.captain, MMSI)
        self.link(self.other, MMSI + 1)
        self.add_observation(MMSI)
        self.add_observation(MMSI + 1)
        self.body = {
            "request_id": str(uuid4()),
            "source_mode": "live",
            "mmsi": MMSI,
            "current_speed_kn": 12,
            "recommended_speed_kn": 10.5,
            "eta": (NOW + timedelta(hours=1)).isoformat(),
            "target_eta": (NOW + timedelta(hours=2)).isoformat(),
            "distance_nm": 14,
            "fuel_saved_t": 1.2,
            "co2_saved_t": 3.7,
        }

    def add_observation(self, mmsi, status="verified", at=NOW):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute(
                """
                INSERT INTO ais_observations (
                    port_code, mmsi, received_at_utc, latitude, longitude, sog_kn, cog_deg,
                    provider_valid, position_status, reason_codes, source, source_mode
                ) VALUES ('incheon', ?, ?, 37.5, 126.5, 12, 90, 1, ?, '[]', 'aisstream', 'live')
                """,
                (mmsi, at.isoformat(), status),
            )

    def client(self, name, *, role="captain", password="test-fixture-password"):
        email = f"{name}@example.test"
        self.users.create_user(email=email, password=password, name=name, role=role, created_at=NOW)
        client = TestClient(self.app)
        login = client.post("/v1/auth/login", json={"email": email, "password": password})
        self.assertEqual(login.status_code, 200)
        return client

    def link(self, client, mmsi):
        user_id = client.get("/v1/auth/me").json()["id"]
        response = self.admin.patch(
            f"/v1/auth/users/{user_id}/role", json={"role": "captain", "vessel_mmsi": mmsi}
        )
        self.assertEqual(response.status_code, 200, response.text)

    def test_dispatch_receives_and_records_a_single_captain_response(self):
        res = self.admin.post(SEND, json={**self.body, "request_id": str(uuid4())})
        self.assertEqual(res.status_code, 201, res.text)
        older_id = res.json()["id"]
        res = self.admin.post(SEND, json={**self.body, "mmsi": MMSI + 1, "request_id": str(uuid4())})
        self.assertEqual(res.status_code, 201, res.text)
        other_id = res.json()["id"]
        res = self.admin.post(SEND, json=self.body)
        self.assertEqual(res.status_code, 201, res.text)
        newest = res.json()["id"]
        self.assertGreater(newest, older_id)

        received = self.captain.get(RECEIVE).json()
        self.assertEqual(received["recommendation"]["id"], newest)
        self.assertEqual(received["recommendation"]["target_eta_utc"], self.body["target_eta"])
        self.assertEqual(received["recommendation"]["sender"]["person"], "admin")
        self.assertEqual(received["recommendation"]["status"], "pending")
        self.assertEqual(len(received["history"]), 1)
        self.assertEqual(self.other.get(RECEIVE).json()["recommendation"]["id"], other_id)

        response_url = f"/v1/ops/captain/recommendations/{newest}/respond"
        res = self.captain.post(response_url, json={"option": "reject", "note": "test"})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["status"], "rejected")
        self.assertEqual(self.captain.post(response_url, json={"option": "accept"}).status_code, 409)
        self.assertEqual(self.admin.get(HISTORY).json()["rows"][0]["result"], "수용 불가")
        accepted = self.other.post(
            f"/v1/ops/captain/recommendations/{other_id}/respond", json={"option": "accept"}
        )
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertEqual(self.other.get(RECEIVE).json()["recommendation"]["status"], "accepted")
        stats = self.admin.get(HISTORY).json()["stats"]
        self.assertEqual(next(row["sub"] for row in stats if row["label"] == "수용"), "33%")

    def test_dispatch_retries_do_not_create_another_row(self):
        first = self.admin.post(SEND, json=self.body)
        again = self.admin.post(SEND, json=self.body)
        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(again.status_code, 200, again.text)
        self.assertEqual(first.json(), again.json())
        conflict = self.admin.post(SEND, json={**self.body, "recommended_speed_kn": 11})
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(len(self.admin.get(HISTORY).json()["rows"]), 1)

    def test_access_requires_login_role_and_admin_approved_binding(self):
        anonymous = TestClient(self.app)
        self.assertEqual(anonymous.get(RECEIVE).status_code, 401)
        self.assertEqual(anonymous.post(SEND, json=self.body).status_code, 401)
        self.assertEqual(self.captain.post(SEND, json=self.body).status_code, 403)
        self.assertEqual(self.captain.get(HISTORY).status_code, 403)
        self.assertEqual(self.admin.get(RECEIVE).status_code, 403)

        claimant = TestClient(self.app)
        signup = claimant.post(
            "/v1/auth/signup",
            json={
                "email": "claim@example.test",
                "password": "fixture-only-password",
                "name": "claim",
                "vessel_mmsi": MMSI,
            },
        )
        self.assertEqual(signup.status_code, 201)
        res = self.admin.post(SEND, json=self.body)
        self.assertEqual(res.status_code, 201, res.text)
        dispatch_id = res.json()["id"]
        response_url = f"/v1/ops/captain/recommendations/{dispatch_id}/respond"
        self.assertIsNone(claimant.get(RECEIVE).json()["recommendation"])
        for client, expected in [(anonymous, 401), (self.admin, 403), (self.other, 404), (claimant, 404)]:
            self.assertEqual(client.post(response_url, json={"option": "accept"}).status_code, expected)

        self.link(self.captain, MMSI + 1)
        self.assertIsNone(self.captain.get(RECEIVE).json()["recommendation"])
        self.assertEqual(self.captain.post(response_url, json={"option": "accept"}).status_code, 404)

    def test_blocks_unverified_stale_and_invalid_dispatches(self):
        self.add_observation(MMSI, status="unverified")
        self.add_observation(MMSI + 2, at=NOW - timedelta(minutes=31))
        for mmsi, code in [(MMSI, "VERIFIED_POSITION_REQUIRED"), (MMSI + 2, "FRESH_POSITION_REQUIRED")]:
            res = self.admin.post(SEND, json={**self.body, "mmsi": mmsi})
            self.assertEqual(res.status_code, 409, res.text)
            self.assertEqual(res.json()["code"], code)
        expired = self.admin.post(
            SEND, json={**self.body, "eta": NOW.isoformat(), "target_eta": NOW.isoformat()}
        )
        self.assertEqual(expired.status_code, 409)
        self.assertEqual(expired.json()["code"], "TARGET_ETA_ELAPSED")
        reversed_eta = self.admin.post(SEND, json={**self.body, "target_eta": NOW.isoformat()})
        self.assertEqual(reversed_eta.status_code, 422)
        invalid = self.admin.post(SEND, json={**self.body, "target_eta": "2026-12-09T11:00:00"})
        self.assertEqual(invalid.status_code, 422)
        simulated = self.admin.post(SEND, json={**self.body, "source_mode": "simulation"})
        self.assertEqual(simulated.status_code, 422)
        self.assertEqual(self.admin.get(HISTORY).json()["rows"], [])

    def test_demo_rows_are_not_exposed_or_counted(self):
        self.assertEqual(self.admin.get(HISTORY).json()["rows"], [])
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute(
                """
                INSERT INTO recommendation_dispatches
                (mmsi, vessel_name, berth, current_speed_kn, recommended_speed_kn, eta, target_eta, status, sent_at_utc)
                VALUES (?, 'example', 'B1', 12, 10, '18:10', '18:30', 'pending', ?)
                """,
                (MMSI, NOW.isoformat()),
            )
        self.assertIsNone(self.captain.get(RECEIVE).json()["recommendation"])
        self.assertEqual(self.admin.get(HISTORY).json()["rows"], [])

    def test_default_admin_cannot_send_or_approve_a_binding(self):
        default_admin = self.client("default", role="admin", password=DEFAULT_ADMIN_PASSWORD)
        res = default_admin.post(SEND, json=self.body)
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.json()["code"], "DEFAULT_ADMIN_PASSWORD")
        captain_id = self.captain.get("/v1/auth/me").json()["id"]
        self.assertEqual(
            default_admin.patch(
                f"/v1/auth/users/{captain_id}/role", json={"role": "captain", "vessel_mmsi": MMSI}
            ).status_code,
            403,
        )
