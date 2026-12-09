import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api.auth_routes import AUTH_COOKIE_NAME
from app.api.main import create_app
from app.auth import DEFAULT_ADMIN_EMAIL, DEFAULT_TOKEN_TTL_SECONDS
from app.auth import DEFAULT_ADMIN_PASSWORD, UserStore
from app.bootstrap_admin import bootstrap

UTC = timezone.utc


class AuthApiTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Path(self._tmp.name) / "auth.sqlite"
        self.now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
        self.app = create_app(
            clock=lambda: self.now,
            ais_db_path=str(self.db),
            auth_secret="test-secret-key",
        )
        self.client = TestClient(self.app)
        self.admin_password = "integration-admin-password"
        env = patch.dict(
            "os.environ",
            {"POPO_ADMIN_EMAIL": DEFAULT_ADMIN_EMAIL, "POPO_ADMIN_PASSWORD": self.admin_password},
        )
        env.start()
        self.addCleanup(env.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def test_signup_always_creates_captain_and_ignores_role_override(self):
        res = self.client.post(
            "/v1/auth/signup",
            json={
                "email": "Captain@Port.kr",
                "password": "password123",
                "name": "김선장",
                "role": "admin",
                "vessel_mmsi": 440123456,
            },
        )
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertEqual(body["token_type"], "bearer")
        self.assertTrue(body["access_token"])
        self.assertEqual(body["user"]["email"], "captain@port.kr")
        self.assertEqual(body["user"]["name"], "김선장")
        self.assertEqual(body["user"]["role"], "captain")
        self.assertEqual(body["user"]["vessel_mmsi"], 440123456)
        self.assertIn(AUTH_COOKIE_NAME, res.cookies)

    def test_signup_duplicate_email_returns_409(self):
        payload = {
            "email": "user@port.kr",
            "password": "password123",
            "name": "사용자",
        }
        first = self.client.post("/v1/auth/signup", json=payload)
        self.assertEqual(first.status_code, 201)

        second = self.client.post("/v1/auth/signup", json=payload)
        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.json()["code"], "EMAIL_ALREADY_EXISTS")

    def test_seed_bootstrap_unlocks_admin_once(self):
        store = UserStore(self.db)
        admin = store.ensure_default_admin(password=DEFAULT_ADMIN_PASSWORD)
        bootstrap(self.db, admin.email, self.admin_password)
        with self.assertRaises(ValueError):
            bootstrap(self.db, admin.email, "different-password")
        def login(password):
            return self.client.post("/v1/auth/login", json={"email": admin.email, "password": password})

        self.assertEqual(login(DEFAULT_ADMIN_PASSWORD).status_code, 401)
        self.assertEqual(login(self.admin_password).status_code, 200)
        result = self.client.patch(f"/v1/auth/users/{admin.id}/role", json={"role": "admin"})
        self.assertEqual(result.status_code, 200)

    def test_default_admin_login_and_role_management(self):
        # Sign up a captain
        cap_res = self.client.post(
            "/v1/auth/signup",
            json={
                "email": "mate@port.kr",
                "password": "password123",
                "name": "이항해사",
                "vessel_mmsi": 440111222,
            },
        )
        self.assertEqual(cap_res.status_code, 201)
        captain_id = cap_res.json()["user"]["id"]

        # Captain cannot list users or change roles
        forbidden_list = self.client.get("/v1/auth/users")
        self.assertEqual(forbidden_list.status_code, 403)
        forbidden_patch = self.client.patch(
            f"/v1/auth/users/{captain_id}/role",
            json={"role": "admin"},
        )
        self.assertEqual(forbidden_patch.status_code, 403)

        # Log in as bootstrapped admin
        self.client.cookies.clear()
        admin_login = self.client.post(
            "/v1/auth/login",
            json={"email": DEFAULT_ADMIN_EMAIL, "password": self.admin_password},
        )
        self.assertEqual(admin_login.status_code, 200)
        admin_user = admin_login.json()["user"]
        self.assertEqual(admin_user["role"], "admin")

        # Admin lists users
        users_res = self.client.get("/v1/auth/users")
        self.assertEqual(users_res.status_code, 200)
        emails = {u["email"] for u in users_res.json()}
        self.assertIn(DEFAULT_ADMIN_EMAIL, emails)
        self.assertIn("mate@port.kr", emails)

        # Admin approves captain vessel binding
        bound = self.client.patch(
            f"/v1/auth/users/{captain_id}/role",
            json={"role": "captain", "vessel_mmsi": 440111222},
        )
        self.assertEqual(bound.status_code, 200)
        self.assertEqual(bound.json()["vessel_mmsi"], 440111222)

        # Admin promotes captain -> admin
        promoted = self.client.patch(
            f"/v1/auth/users/{captain_id}/role",
            json={"role": "admin"},
        )
        self.assertEqual(promoted.status_code, 200)
        self.assertEqual(promoted.json()["role"], "admin")
        self.assertIsNone(promoted.json()["vessel_mmsi"])

        # Switching admin back to captain restores their bound MMSI
        restored = self.client.patch(
            f"/v1/auth/users/{captain_id}/role",
            json={"role": "captain"},
        )
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(restored.json()["role"], "captain")
        self.assertEqual(restored.json()["vessel_mmsi"], 440111222)

        # Admin cannot demote themselves
        self_demote = self.client.patch(
            f"/v1/auth/users/{admin_user['id']}/role",
            json={"role": "captain"},
        )
        self.assertEqual(self_demote.status_code, 400)
        self.assertEqual(self_demote.json()["code"], "CANNOT_DEMOTE_SELF")

    def test_login_and_me_via_cookie_and_bearer(self):
        self.client.post(
            "/v1/auth/signup",
            json={
                "email": "ops@port.kr",
                "password": "password123",
                "name": "김선장",
            },
        )
        self.client.cookies.clear()

        bad = self.client.post(
            "/v1/auth/login",
            json={"email": "ops@port.kr", "password": "wrong-password"},
        )
        self.assertEqual(bad.status_code, 401)
        self.assertEqual(bad.json()["code"], "INVALID_CREDENTIALS")

        ok = self.client.post(
            "/v1/auth/login",
            json={"email": "ops@port.kr", "password": "password123"},
        )
        self.assertEqual(ok.status_code, 200)
        token = ok.json()["access_token"]

        me_cookie = self.client.get("/v1/auth/me")
        self.assertEqual(me_cookie.status_code, 200)
        self.assertEqual(me_cookie.json()["email"], "ops@port.kr")

        self.client.cookies.clear()
        me_unauth = self.client.get("/v1/auth/me")
        self.assertEqual(me_unauth.status_code, 401)

        me_bearer = self.client.get(
            "/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(me_bearer.status_code, 200)
        self.assertEqual(me_bearer.json()["role"], "captain")

    def test_expired_token_and_logout(self):
        res = self.client.post(
            "/v1/auth/signup",
            json={
                "email": "exp@port.kr",
                "password": "password123",
                "name": "테스트",
            },
        )
        token = res.json()["access_token"]

        logout_res = self.client.post("/v1/auth/logout")
        self.assertEqual(logout_res.status_code, 200)

        self.now = self.now + timedelta(seconds=DEFAULT_TOKEN_TTL_SECONDS + 1)
        expired = self.client.get(
            "/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(expired.status_code, 401)
        self.assertEqual(expired.json()["code"], "INVALID_TOKEN")
