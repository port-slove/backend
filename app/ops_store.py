"""SQLite persistence for berth timeline and recommendation dispatch/response lifecycle."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from app.ais_store import AisObservationStore
from app.auth import UserStore

DispatchStatus = Literal["accepted", "adjustment_requested", "rejected", "held", "pending"]

OPS_SCHEMA = """
CREATE TABLE IF NOT EXISTS berth_schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    berth TEXT NOT NULL UNIQUE,
    state TEXT NOT NULL,
    available_at TEXT,
    planned_at TEXT,
    progress INTEGER NOT NULL,
    delayed INTEGER NOT NULL DEFAULT 0,
    vessel_order INTEGER,
    vessel_name TEXT,
    mmsi TEXT,
    speed_text TEXT,
    eta TEXT,
    target_eta TEXT,
    acceptance_label TEXT,
    acceptance_tone TEXT
);

CREATE TABLE IF NOT EXISTS recommendation_dispatches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mmsi INTEGER NOT NULL,
    vessel_name TEXT NOT NULL,
    imo TEXT NOT NULL DEFAULT 'IMO 9842103',
    berth TEXT NOT NULL,
    current_speed_kn REAL NOT NULL,
    recommended_speed_kn REAL NOT NULL,
    eta TEXT NOT NULL,
    target_eta TEXT NOT NULL,
    distance_nm REAL NOT NULL DEFAULT 18.5,
    fuel_saved_t REAL NOT NULL DEFAULT 0.0,
    co2_saved_t REAL NOT NULL DEFAULT 0.0,
    status TEXT NOT NULL CHECK (status IN ('accepted', 'adjustment_requested', 'rejected', 'held', 'pending')),
    note TEXT NOT NULL DEFAULT '—',
    owner_name TEXT NOT NULL DEFAULT '항만총괄관리자',
    sender_org TEXT NOT NULL DEFAULT '인천항만공사 VTS',
    sent_at_utc TEXT NOT NULL,
    responded_at_utc TEXT,
    response_minutes INTEGER
);
CREATE INDEX IF NOT EXISTS ix_rec_dispatches_mmsi_time
    ON recommendation_dispatches (mmsi, sent_at_utc DESC);
CREATE TABLE IF NOT EXISTS recommendation_dispatch_approvals (
    dispatch_id INTEGER PRIMARY KEY REFERENCES recommendation_dispatches(id),
    approved_by_user_id INTEGER NOT NULL REFERENCES users(id),
    ais_observation_id INTEGER NOT NULL REFERENCES ais_observations(id),
    request_id TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    UNIQUE (approved_by_user_id, request_id)
);
"""


@dataclass(frozen=True)
class DispatchRecord:
    id: int
    mmsi: int
    vessel_name: str
    imo: str
    berth: str
    current_speed_kn: float
    recommended_speed_kn: float
    eta: str
    target_eta: str
    distance_nm: float
    fuel_saved_t: float
    co2_saved_t: float
    status: DispatchStatus
    note: str
    owner_name: str
    sender_org: str
    sent_at_utc: str
    responded_at_utc: str | None
    response_minutes: int | None


@dataclass(frozen=True)
class DispatchDraft:
    port: str
    mmsi: int
    vessel_name: str | None
    imo: str | None
    berth: str | None
    current_speed_kn: float
    recommended_speed_kn: float
    eta: datetime
    target_eta: datetime
    distance_nm: float
    fuel_saved_t: float
    co2_saved_t: float
    note: str | None
    request_id: str
    request_hash: str


class DispatchError(Exception):
    """Dispatch could not be created or updated."""


class OpsStore:
    def __init__(self, path: str | Path):
        self._path = str(path)
        Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.executescript(OPS_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def ensure_berths_seeded(self) -> None:
        with closing(self._connect()) as conn, conn:
            berth_count = conn.execute("SELECT COUNT(*) FROM berth_schedules").fetchone()[0]
            if berth_count == 0:
                conn.executemany(
                    """
                    INSERT INTO berth_schedules (
                        berth, state, available_at, planned_at, progress, delayed,
                        vessel_order, vessel_name, mmsi, speed_text, eta, target_eta,
                        acceptance_label, acceptance_tone
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            "3부두 B1",
                            "하역 중",
                            "15:30",
                            None,
                            82,
                            0,
                            2,
                            "SEOHAE STAR",
                            "440100001",
                            "—",
                            "16:40",
                            "17:10",
                            "보류",
                            "error",
                        ),
                        (
                            "3부두 B2",
                            "지연 예측",
                            "16:30",
                            "15:45",
                            64,
                            1,
                            1,
                            "HANBIT PIONEER",
                            "440100003",
                            "13.6 → 11.6 kn",
                            "16:05",
                            "16:30",
                            "수용",
                            "success",
                        ),
                        (
                            "3부두 B3",
                            "하역 중",
                            "18:40",
                            None,
                            45,
                            0,
                            None,
                            None,
                            None,
                            None,
                            None,
                            None,
                            None,
                            None,
                        ),
                        (
                            "4부두 A1",
                            "하역 중",
                            "18:30",
                            None,
                            70,
                            0,
                            4,
                            "GEUMJEONG 7",
                            "440100002",
                            "15.0 → 11.6 kn",
                            "18:10",
                            "18:30",
                            "수용",
                            "success",
                        ),
                        (
                            "4부두 A2",
                            "하역 중",
                            "17:20",
                            None,
                            91,
                            0,
                            3,
                            "BADA LINK",
                            "440100004",
                            "12.4 → 10.8 kn",
                            "17:20",
                            "17:45",
                            "응답 대기",
                            "neutral",
                        ),
                        (
                            "4부두 A3",
                            "비어 있음",
                            None,
                            None,
                            100,
                            0,
                            None,
                            None,
                            None,
                            None,
                            None,
                            None,
                            None,
                            None,
                        ),
                    ],
                )

    def get_berth_timeline(self) -> list[dict]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT * FROM berth_schedules ORDER BY id ASC").fetchall()
        items: list[dict] = []
        for r in rows:
            item: dict = {
                "berth": r["berth"],
                "state": r["state"],
                "available_at": r["available_at"],
                "planned_at": r["planned_at"],
                "progress": int(r["progress"]),
                "delayed": bool(r["delayed"]),
                "vessel": None,
            }
            if r["vessel_name"] is not None:
                item["vessel"] = {
                    "order": int(r["vessel_order"] or 1),
                    "vessel_name": r["vessel_name"],
                    "mmsi": r["mmsi"],
                    "speed": r["speed_text"] or "—",
                    "eta": r["eta"] or "—",
                    "target_eta": r["target_eta"] or "—",
                    "acceptance": {
                        "label": r["acceptance_label"] or "응답 대기",
                        "tone": r["acceptance_tone"] or "neutral",
                    },
                }
            items.append(item)
        return items

    @staticmethod
    def _to_dispatch(row: sqlite3.Row) -> DispatchRecord:
        return DispatchRecord(
            id=int(row["id"]),
            mmsi=int(row["mmsi"]),
            vessel_name=str(row["vessel_name"]),
            imo=str(row["imo"]),
            berth=str(row["berth"]),
            current_speed_kn=float(row["current_speed_kn"]),
            recommended_speed_kn=float(row["recommended_speed_kn"]),
            eta=str(row["eta"]),
            target_eta=str(row["target_eta"]),
            distance_nm=float(row["distance_nm"]),
            fuel_saved_t=float(row["fuel_saved_t"]),
            co2_saved_t=float(row["co2_saved_t"]),
            status=str(row["status"]),  # type: ignore[arg-type]
            note=str(row["note"]),
            owner_name=str(row["owner_name"]),
            sender_org=str(row["sender_org"]),
            sent_at_utc=str(row["sent_at_utc"]),
            responded_at_utc=str(row["responded_at_utc"]) if row["responded_at_utc"] else None,
            response_minutes=int(row["response_minutes"]) if row["response_minutes"] is not None else None,
        )

    def create_dispatch(
        self, draft: DispatchDraft, *, administrator_id: int, now: datetime
    ) -> tuple[DispatchRecord, bool]:
        # Existing SQLite databases get the new tables via CREATE TABLE IF NOT EXISTS.
        UserStore(self._path)
        AisObservationStore(self._path)
        now = now.astimezone(timezone.utc)
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            admin = conn.execute(
                "SELECT name FROM users WHERE id = ? AND role = 'admin'", (administrator_id,)
            ).fetchone()
            if admin is None:
                raise DispatchError("administrator_required")

            prior = conn.execute(
                """
                SELECT d.*, a.request_hash FROM recommendation_dispatches d
                JOIN recommendation_dispatch_approvals a ON a.dispatch_id = d.id
                WHERE a.approved_by_user_id = ? AND a.request_id = ?
                """,
                (administrator_id, draft.request_id),
            ).fetchone()
            if prior is not None:
                if prior["request_hash"] != draft.request_hash:
                    raise DispatchError("request_id_conflict")
                return self._to_dispatch(prior), False

            if draft.target_eta <= now:
                raise DispatchError("target_eta_elapsed")
            observation = conn.execute(
                """
                SELECT id, received_at_utc, position_status, provider_valid
                FROM ais_observations
                WHERE port_code = ? AND mmsi = ? AND source_mode = 'live'
                ORDER BY received_at_utc DESC, id DESC LIMIT 1
                """,
                (draft.port, draft.mmsi),
            ).fetchone()
            if (
                observation is None
                or observation["position_status"] != "verified"
                or not observation["provider_valid"]
            ):
                raise DispatchError("verified_position_required")
            received_at = datetime.fromisoformat(observation["received_at_utc"])
            if not now - timedelta(minutes=30) <= received_at <= now:
                raise DispatchError("fresh_position_required")
            cursor = conn.execute(
                """
                INSERT INTO recommendation_dispatches (
                    mmsi, vessel_name, imo, berth, current_speed_kn, recommended_speed_kn,
                    eta, target_eta, distance_nm, fuel_saved_t, co2_saved_t,
                    status, note, owner_name, sender_org, sent_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)
                """,
                (
                    draft.mmsi,
                    draft.vessel_name or f"MMSI {draft.mmsi}",
                    draft.imo or "—",
                    draft.berth or "—",
                    draft.current_speed_kn,
                    draft.recommended_speed_kn,
                    draft.eta.isoformat(),
                    draft.target_eta.isoformat(),
                    draft.distance_nm,
                    draft.fuel_saved_t,
                    draft.co2_saved_t,
                    draft.note or "—",
                    admin["name"],
                    "항만 운영",
                    now.isoformat(),
                ),
            )
            conn.execute(
                """
                INSERT INTO recommendation_dispatch_approvals (
                    dispatch_id, approved_by_user_id, ais_observation_id, request_id, request_hash
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (cursor.lastrowid, administrator_id, observation["id"], draft.request_id, draft.request_hash),
            )
            row = conn.execute(
                "SELECT * FROM recommendation_dispatches WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return self._to_dispatch(row), True

    def list_dispatches(self, *, captain_id: int | None = None) -> list[DispatchRecord]:
        with closing(self._connect()) as conn:
            if captain_id is None:
                rows = conn.execute(
                    """
                    SELECT d.* FROM recommendation_dispatches d
                    JOIN recommendation_dispatch_approvals a ON a.dispatch_id = d.id
                    ORDER BY d.sent_at_utc DESC, d.id DESC
                    """
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT d.* FROM recommendation_dispatches d
                    JOIN recommendation_dispatch_approvals a ON a.dispatch_id = d.id
                    JOIN captain_vessel_bindings b ON b.mmsi = d.mmsi
                    JOIN users u ON u.id = b.user_id AND u.vessel_mmsi = b.mmsi
                    WHERE u.id = ? AND u.role = 'captain'
                    ORDER BY d.sent_at_utc DESC, d.id DESC LIMIT 6
                    """,
                    (captain_id,),
                ).fetchall()
        return [self._to_dispatch(r) for r in rows]

    def respond_dispatch(
        self,
        dispatch_id: int,
        *,
        captain_id: int,
        status: Literal["accepted", "adjustment_requested", "rejected"],
        note: str | None,
        now: datetime,
    ) -> DispatchRecord | None:
        now_utc = now.astimezone(timezone.utc)
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                """
                SELECT d.* FROM recommendation_dispatches d
                JOIN recommendation_dispatch_approvals a ON a.dispatch_id = d.id
                JOIN captain_vessel_bindings b ON b.mmsi = d.mmsi
                JOIN users u ON u.id = b.user_id AND u.vessel_mmsi = b.mmsi
                WHERE d.id = ? AND u.id = ? AND u.role = 'captain'
                """,
                (dispatch_id, captain_id),
            ).fetchone()
            if existing is None:
                return None
            if existing["status"] != "pending":
                raise DispatchError("already_responded")
            sent_at = datetime.fromisoformat(str(existing["sent_at_utc"]))
            diff_min = max(0, round((now_utc - sent_at).total_seconds() / 60))
            conn.execute(
                """
                UPDATE recommendation_dispatches
                SET status = ?, note = ?, responded_at_utc = ?, response_minutes = ?
                WHERE id = ?
                """,
                (status, note or existing["note"], now_utc.isoformat(), diff_min, dispatch_id),
            )
            updated = conn.execute(
                "SELECT * FROM recommendation_dispatches WHERE id = ?", (dispatch_id,)
            ).fetchone()
        return self._to_dispatch(updated)
