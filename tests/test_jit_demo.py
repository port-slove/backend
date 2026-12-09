import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api.main import create_app
from app.auth import DEFAULT_ADMIN_PASSWORD, UserStore
from app.jit_demo import DemoConfigurationError, seed_demo

NOW = datetime(2026, 12, 9, 10, tzinfo=timezone.utc)
LIST = "/v1/demo/jit"
CAPTAIN = "/v1/demo/captain"
MMSI = 990000001
APPROVE = f"{LIST}/{MMSI}/approve"
RESPOND = f"{CAPTAIN}/respond"


class DemoJitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "ops.sqlite"
        self.demo = Path(tmp.name) / "demo.sqlite"
        env = patch.dict(os.environ, POPO_JIT_DEMO_DB=str(self.demo), POPO_AUTH_SECRET="")
        env.start()
        self.addCleanup(env.stop)
        self.app = create_app(ais_db_path=str(self.db), clock=lambda: NOW, auth_secret="test-demo-only")
        self.users = UserStore(self.db)
        self.admin = self.login("admin@example.test", role="admin")

    def login(self, email, *, role="captain", password="demo-test-password", mmsi=None):
        user = self.users.create_user(email=email, role=role, password=password, name="test")
        if mmsi is not None:
            self.users.update_role(user.id, role="captain", vessel_mmsi=mmsi)
        client = TestClient(self.app)
        login = client.post("/v1/auth/login", json={"email": email, "password": password})
        self.assertEqual(login.status_code, 200, login.text)
        return client

    def seed(self):
        seed_demo(now=NOW, auth_db=self.db)

    def test_opt_in_and_isolation(self):
        self.assertEqual(self.admin.get(LIST).json(), {"items": []})
        self.assertFalse(self.demo.exists())
        self.seed()
        items = self.admin.get(LIST).json()["items"]
        self.assertEqual([i["mmsi"] for i in items], list(range(MMSI, MMSI + 5)))
        for i in items:
            self.assertEqual(i["source_mode"], "simulation")
            self.assertEqual(i["status"], "ready")
            self.assertEqual(i["jit"]["status"], "available")
            self.assertIsNotNone(i["jit"]["recommended_speed_kn"])
        self.assertEqual(len(self.users.list_users()), 1)
        with closing(sqlite3.connect(self.demo)) as conn:
            self.assertEqual(
                conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(),
                [("demo_jit_scenarios",)],
            )
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertFalse(
                conn.execute("SELECT 1 FROM sqlite_master WHERE name='demo_jit_scenarios'").fetchone()
            )
        with patch.dict(os.environ, POPO_JIT_DEMO_DB=str(self.db)):
            with self.assertRaises(DemoConfigurationError):
                self.seed()
            self.assertEqual(self.admin.post(APPROVE).status_code, 503)

    def test_approval_and_response_cycle(self):
        self.seed()
        captain = self.login("test1@example.test", mmsi=MMSI)
        self.assertEqual(captain.get(CAPTAIN).json(), {"item": None})
        self.assertEqual(captain.post(RESPOND, json={"action": "reject"}).status_code, 409)
        for action, expected in [("reject", "rejected"), ("accept", "accepted")]:
            approved = self.admin.post(APPROVE).json()
            self.assertEqual(approved["status"], "pending")
            self.assertEqual(captain.get(CAPTAIN).json()["item"], approved)
            res = captain.post(RESPOND, json={"action": action})
            self.assertEqual(res.json()["status"], expected)
            self.assertEqual(captain.post(RESPOND, json={"action": action}).status_code, 409)
            self.seed()
            self.assertEqual(self.admin.get(LIST).json()["items"][0], res.json())

    def test_authorization_and_exact_binding(self):
        self.seed()
        self.assertEqual(TestClient(self.app).get(LIST).status_code, 401)
        weak = self.login("weak@example.test", role="admin", password=DEFAULT_ADMIN_PASSWORD)
        self.assertEqual(weak.post(APPROVE).status_code, 403)
        self.assertEqual(self.admin.post(APPROVE).status_code, 200)
        claimed = self.login("test1@example.test")
        victim = self.users.get_by_email("test1@example.test")
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("UPDATE users SET vessel_mmsi=? WHERE id=?", (MMSI, victim.id))
        wrong_email = self.login("someone@example.test", mmsi=MMSI)
        wrong_mmsi = self.login("test2@example.test", mmsi=MMSI)
        for client in (claimed, wrong_email, wrong_mmsi, self.admin):
            self.assertEqual(client.get(CAPTAIN).json(), {"item": None})
            self.assertIn(client.post(RESPOND, json={"action": "accept"}).status_code, (403, 404))
        self.assertEqual(wrong_email.get(LIST).status_code, 403)
        self.assertEqual(wrong_email.post(APPROVE).status_code, 403)
        self.assertEqual(self.admin.get(LIST).json()["items"][0]["status"], "pending")
        unconfigured = TestClient(create_app(ais_db_path=str(self.db), clock=lambda: NOW))
        self.assertEqual(unconfigured.post(APPROVE).status_code, 503)
