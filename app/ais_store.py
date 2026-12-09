"""SQLite storage for raw live AIS position observations.

Rows are raw provider observations. They are never overwritten by validation,
reliability, or recommendation results, which belong in separate tables.
"""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from app.ais_simulation import AisStreamPosition
from app.mvp_core import Observation, parse_provider_time

SCHEMA = """
CREATE TABLE IF NOT EXISTS ais_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    port_code TEXT NOT NULL,
    mmsi INTEGER NOT NULL,
    received_at_utc TEXT NOT NULL,
    provider_time_utc TEXT,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    sog_kn REAL NOT NULL,
    cog_deg REAL NOT NULL,
    provider_valid INTEGER NOT NULL,
    position_status TEXT NOT NULL,
    reason_codes TEXT NOT NULL,
    source TEXT NOT NULL,
    source_mode TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ais_observations_port_mmsi_time
    ON ais_observations (port_code, mmsi, received_at_utc);
CREATE TABLE IF NOT EXISTS mvp_recommendation_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    port_code TEXT NOT NULL,
    evaluated_at_utc TEXT NOT NULL,
    input_json TEXT NOT NULL,
    result_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_mvp_recommendation_runs_port_time
    ON mvp_recommendation_runs (port_code, evaluated_at_utc);
"""


class AisObservationStore:
    def __init__(self, path: str | Path):
        self._path = str(path)
        Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, timeout=10)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def insert(
        self,
        *,
        port_code: str,
        received_at: datetime,
        report: AisStreamPosition,
        position_status: str,
        reason_codes: list[str],
    ) -> None:
        if received_at.tzinfo is None or received_at.utcoffset() is None:
            raise ValueError("received_at must have a timezone")
        pos = report.Message.PositionReport
        provider_time = report.MetaData.get("time_utc")
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO ais_observations (
                    port_code, mmsi, received_at_utc, provider_time_utc,
                    latitude, longitude, sog_kn, cog_deg, provider_valid,
                    position_status, reason_codes, source, source_mode
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'aisstream', 'live')
                """,
                (
                    port_code,
                    pos.UserID,
                    received_at.astimezone(timezone.utc).isoformat(),
                    provider_time if isinstance(provider_time, str) else None,
                    pos.Latitude,
                    pos.Longitude,
                    pos.Sog,
                    pos.Cog,
                    int(pos.Valid),
                    position_status,
                    json.dumps(reason_codes, ensure_ascii=False),
                ),
            )

    def count(self, port_code: str | None = None) -> int:
        with closing(self._connect()) as conn:
            if port_code is None:
                row = conn.execute("SELECT COUNT(*) FROM ais_observations").fetchone()
            else:
                row = conn.execute(
                    "SELECT COUNT(*) FROM ais_observations WHERE port_code = ?", (port_code,)
                ).fetchone()
        return int(row[0])

    def recent_observations(self, port_code: str, limit_per_vessel: int) -> list[Observation]:
        """Read only the newest observations per vessel, then return them in arrival order."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                WITH RECURSIVE vessels(mmsi) AS (
                    SELECT MIN(mmsi) FROM ais_observations WHERE port_code = :port
                    UNION ALL
                    SELECT (
                        SELECT MIN(mmsi) FROM ais_observations
                        WHERE port_code = :port AND mmsi > vessels.mmsi
                    )
                    FROM vessels WHERE mmsi IS NOT NULL
                )
                SELECT id, ais_observations.mmsi, received_at_utc, provider_time_utc, latitude, longitude,
                       sog_kn, cog_deg, provider_valid, position_status, reason_codes
                FROM vessels CROSS JOIN ais_observations
                WHERE ais_observations.id IN (
                    SELECT id FROM ais_observations AS recent
                    WHERE recent.port_code = :port AND recent.mmsi = vessels.mmsi
                    ORDER BY recent.received_at_utc DESC, recent.id DESC
                    LIMIT :limit_per_vessel
                )
                ORDER BY ais_observations.mmsi, received_at_utc, id
                """,
                {"port": port_code, "limit_per_vessel": limit_per_vessel},
            ).fetchall()
        out = []
        for r in rows:
            out.append(
                Observation(
                    id=r[0],
                    mmsi=r[1],
                    received_at=datetime.fromisoformat(r[2]),
                    provider_time=parse_provider_time(r[3]),
                    latitude=r[4],
                    longitude=r[5],
                    sog_kn=r[6],
                    cog_deg=r[7],
                    provider_valid=bool(r[8]),
                    position_status=r[9],
                    reason_codes=tuple(json.loads(r[10])),
                )
            )
        return out

    def save_run(self, *, port_code: str, evaluated_at: datetime, input_json: str, result_json: str) -> int:
        if evaluated_at.tzinfo is None or evaluated_at.utcoffset() is None:
            raise ValueError("evaluated_at must have a timezone")
        with closing(self._connect()) as conn, conn:
            cur = conn.execute(
                """
                INSERT INTO mvp_recommendation_runs (port_code, evaluated_at_utc, input_json, result_json)
                VALUES (?, ?, ?, ?)
                """,
                (port_code, evaluated_at.astimezone(timezone.utc).isoformat(), input_json, result_json),
            )
            return int(cur.lastrowid)

    def latest_run(self, port_code: str) -> dict | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT run_id, evaluated_at_utc, result_json FROM mvp_recommendation_runs
                WHERE port_code = ? ORDER BY run_id DESC LIMIT 1
                """,
                (port_code,),
            ).fetchone()
        if row is None:
            return None
        return {"run_id": row[0], "evaluated_at_utc": row[1], "result": json.loads(row[2])}
