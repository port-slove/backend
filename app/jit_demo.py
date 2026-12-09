"""Seed mock rows only: POPO_JIT_DEMO_DB=/path/to/demo.sqlite python -m app.jit_demo."""

import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from app.jit_simulation import JitInput, JitResult, calculate_jit


class DemoItem(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    mmsi: int
    vessel_name: str
    sog_kn: float
    jit: JitResult
    status: Literal["ready", "pending", "accepted", "rejected"]


class DemoConfigurationError(ValueError):
    pass


def configured_path(auth_db: str | Path) -> Path | None:
    value = os.environ.get("POPO_JIT_DEMO_DB", "").strip()
    if not value:
        return None
    path, auth = Path(value).resolve(), Path(auth_db).resolve()
    if path == auth or (path.exists() and auth.exists() and path.samefile(auth)):
        raise DemoConfigurationError("POPO_JIT_DEMO_DB must be separate from the auth/operations DB")
    return path


def seed_demo(*, now: datetime | None = None, auth_db: str | Path | None = None) -> None:
    """Insert the five missing scenarios. Existing approvals and responses survive reseeding."""
    path = configured_path(
        auth_db or os.environ.get("POPO_AISSTREAM_DB_PATH") or "data/ais_observations.sqlite"
    )
    if path is None:
        raise DemoConfigurationError("Set POPO_JIT_DEMO_DB before seeding")
    now = now or datetime.now(timezone.utc)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name NOT IN "
            "('demo_jit_scenarios','sqlite_sequence') LIMIT 1"
        ).fetchone():
            raise DemoConfigurationError("Seed requires a dedicated demo database")
        conn.execute("""CREATE TABLE IF NOT EXISTS demo_jit_scenarios (
            mmsi INTEGER PRIMARY KEY, captain_email TEXT NOT NULL UNIQUE, vessel_name TEXT NOT NULL,
            jit_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'ready'
                CHECK (status IN ('ready','pending','accepted','rejected'))
        )""")
        names = ("HANBIT PIONEER", "SEAWAY EXPRESS", "OCEAN GRACE", "NURI TRADER", "DONGBANG 3")
        for n, vessel_name in enumerate(names, 1):
            mmsi = 990000000 + n
            speed = 11.0 + n
            inputs = JitInput(
                ship_id=str(mmsi),
                position_status="verified",
                observed_at=now,
                received_at=now,
                berth_available_at=now + timedelta(hours=5),
                distance_nm=speed * 4,
                current_speed_kn=speed,
                min_speed_kn=6,
                max_speed_kn=20,
                wind_speed_mps=5,
                wind_incidence_deg=90,
                wave_height_m=0.75,
                current_along_track_kn=0.58,
                fuel_reference_speed_kn=speed,
                fuel_reference_t_per_hour=10,
                anchorage_fuel_t_per_hour=0.5,
                co2_t_per_fuel_t=3.114,
            )
            jit = calculate_jit(inputs, now)
            if jit.status != "available":
                raise ValueError(f"Unavailable mock scenario {mmsi}: {jit.reason}")
            conn.execute(
                """INSERT INTO demo_jit_scenarios (mmsi,captain_email,vessel_name,jit_json)
                         VALUES (?,?,?,?) ON CONFLICT(mmsi) DO NOTHING""",
                (mmsi, f"test{n}@example.test", vessel_name, jit.model_dump_json()),
            )


def item(row: sqlite3.Row) -> DemoItem:
    jit = JitResult.model_validate_json(row["jit_json"])
    return DemoItem(
        mmsi=row["mmsi"],
        vessel_name=row["vessel_name"],
        sog_kn=jit.inputs.current_speed_kn,
        jit=jit,
        status=row["status"],
    )


if __name__ == "__main__":
    seed_demo()
