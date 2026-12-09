"""Opt-in mock JIT workflow; no live observations, dispatches, or external sends."""

import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime
from typing import Callable, Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from app.api.auth_routes import _auth_error, resolve_authenticated_user
from app.auth import DEFAULT_ADMIN_PASSWORD, UserRecord, get_operational_auth_secret, verify_password
from app.jit_demo import DemoConfigurationError, DemoItem, configured_path, item


class DemoList(BaseModel):
    items: list[DemoItem]


class DemoCaptain(BaseModel):
    item: DemoItem | None


class DemoResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["accept", "reject"]


def register_demo_routes(
    app: FastAPI, *, db_path: Callable[[], str], clock: Callable[[], datetime], auth_secret: str | None
) -> None:
    def authenticate(request: Request, response: Response, *, admin: bool = False):
        response.headers["Cache-Control"] = "no-store"
        secret = get_operational_auth_secret(auth_secret)
        if not secret:
            return _auth_error(503, "AUTH_NOT_CONFIGURED", "A configured signing key is required.")
        user, error = resolve_authenticated_user(request, db_path=db_path, secret=secret, now=clock())
        if error is not None:
            return error
        assert user is not None
        if admin and (user.role != "admin" or verify_password(DEFAULT_ADMIN_PASSWORD, user.password_hash)):
            return _auth_error(403, "FORBIDDEN", "A non-default administrator login is required.")
        return user

    @contextmanager
    def scenarios():
        try:
            path = configured_path(db_path())
        except DemoConfigurationError as exc:
            raise HTTPException(503, "Invalid demo configuration") from exc
        if path is None or not path.is_file():
            yield None
            return
        # Never create or seed databases from requests.
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as conn, conn:
            conn.row_factory = sqlite3.Row
            seeded = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='demo_jit_scenarios'"
            ).fetchone()
            yield conn if seeded else None

    def bound(user: UserRecord) -> bool:
        if user.role != "captain" or user.vessel_mmsi is None:
            return False
        with closing(sqlite3.connect(db_path())) as conn:
            return (
                conn.execute(
                    "SELECT 1 FROM captain_vessel_bindings WHERE user_id=? AND mmsi=?",
                    (user.id, user.vessel_mmsi),
                ).fetchone()
                is not None
            )

    @app.get("/v1/demo/jit", response_model=DemoList, tags=["demo"])
    def demo_jit(request: Request, response: Response):
        user = authenticate(request, response, admin=True)
        if isinstance(user, JSONResponse):
            return user
        with scenarios() as conn:
            rows = conn.execute("SELECT * FROM demo_jit_scenarios ORDER BY mmsi") if conn else []
            return DemoList(items=[item(row) for row in rows])

    @app.post("/v1/demo/jit/{mmsi}/approve", response_model=DemoItem, tags=["demo"])
    def approve(mmsi: int, request: Request, response: Response):
        user = authenticate(request, response, admin=True)
        if isinstance(user, JSONResponse):
            return user
        with scenarios() as conn:
            if conn is not None:
                updated = conn.execute("UPDATE demo_jit_scenarios SET status='pending' WHERE mmsi=?", (mmsi,))
                if updated.rowcount:
                    return item(
                        conn.execute("SELECT * FROM demo_jit_scenarios WHERE mmsi=?", (mmsi,)).fetchone()
                    )
            raise HTTPException(404, "No such demo vessel")

    @app.get("/v1/demo/captain", response_model=DemoCaptain, tags=["demo"])
    def captain(request: Request, response: Response):
        user = authenticate(request, response)
        if isinstance(user, JSONResponse):
            return user
        if bound(user):
            with scenarios() as conn:
                if conn is not None:
                    row = conn.execute(
                        "SELECT * FROM demo_jit_scenarios WHERE captain_email=? AND mmsi=? "
                        "AND status!='ready'",
                        (user.email, user.vessel_mmsi),
                    ).fetchone()
                    if row is not None:
                        return DemoCaptain(item=item(row))
        return DemoCaptain(item=None)

    @app.post("/v1/demo/captain/respond", response_model=DemoItem, tags=["demo"])
    def respond(body: DemoResponse, request: Request, response: Response):
        user = authenticate(request, response)
        if isinstance(user, JSONResponse):
            return user
        if not bound(user):
            raise HTTPException(403, "Bound demo captain required")
        with scenarios() as conn:
            if conn is not None:
                status = "accepted" if body.action == "accept" else "rejected"
                owner = (user.email, user.vessel_mmsi)
                updated = conn.execute(
                    "UPDATE demo_jit_scenarios SET status=? WHERE captain_email=? AND mmsi=? "
                    "AND status='pending'",
                    (status, *owner),
                )
                if updated.rowcount:
                    return item(
                        conn.execute(
                            "SELECT * FROM demo_jit_scenarios WHERE mmsi=?", (user.vessel_mmsi,)
                        ).fetchone()
                    )
                if conn.execute(
                    "SELECT 1 FROM demo_jit_scenarios WHERE captain_email=? AND mmsi=?", owner
                ).fetchone():
                    raise HTTPException(409, "No pending mock approval")
            raise HTTPException(404, "No demo recommendation")
