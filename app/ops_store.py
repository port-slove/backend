"""SQLite persistence for berth timeline and recommendation dispatch/response lifecycle."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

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

    def ensure_seeded(self, now: datetime) -> None:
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

            rec_count = conn.execute("SELECT COUNT(*) FROM recommendation_dispatches").fetchone()[0]
            if rec_count == 0:
                base_ts = now.astimezone(timezone.utc)
                from datetime import timedelta

                def ts(mins_ago: int) -> str:
                    return (base_ts - timedelta(minutes=mins_ago)).isoformat()

                conn.executemany(
                    """
                    INSERT INTO recommendation_dispatches (
                        mmsi, vessel_name, imo, berth, current_speed_kn, recommended_speed_kn,
                        eta, target_eta, distance_nm, fuel_saved_t, co2_saved_t,
                        status, note, owner_name, sender_org, sent_at_utc, responded_at_utc, response_minutes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            440100004,
                            "BADA LINK",
                            "IMO 9842103",
                            "4부두 A2",
                            12.4,
                            10.8,
                            "17:20",
                            "17:45",
                            18.5,
                            4.2,
                            13.1,
                            "pending",
                            "선박 응답 대기 중",
                            "항만총괄관리자",
                            "인천항만공사 VTS",
                            ts(8),
                            None,
                            None,
                        ),
                        (
                            440100003,
                            "HANBIT PIONEER",
                            "IMO 9711204",
                            "3부두 B2",
                            13.6,
                            11.6,
                            "16:05",
                            "16:30",
                            24.0,
                            6.8,
                            21.2,
                            "accepted",
                            "—",
                            "항만총괄관리자",
                            "인천항만공사 VTS",
                            ts(19),
                            ts(15),
                            4,
                        ),
                        (
                            440100002,
                            "GEUMJEONG 7",
                            "IMO 9655190",
                            "4부두 A1",
                            15.0,
                            11.6,
                            "18:10",
                            "18:30",
                            31.2,
                            9.5,
                            29.6,
                            "rejected",
                            "기관 점검으로 감속 불가",
                            "항만총괄관리자",
                            "인천항만공사 VTS",
                            ts(32),
                            ts(26),
                            6,
                        ),
                        (
                            440100005,
                            "NURI TRADER",
                            "IMO 9580442",
                            "3부두 B3",
                            11.8,
                            11.8,
                            "19:00",
                            "19:20",
                            19.4,
                            3.1,
                            9.7,
                            "accepted",
                            "—",
                            "항만총괄관리자",
                            "인천항만공사 VTS",
                            ts(48),
                            ts(45),
                            3,
                        ),
                        (
                            440100001,
                            "SEOHAE STAR",
                            "IMO 9901122",
                            "3부두 B1",
                            14.2,
                            11.0,
                            "16:40",
                            "17:10",
                            22.1,
                            0.0,
                            0.0,
                            "held",
                            "신뢰도 40점 미만 자동 보류",
                            "시스템",
                            "인천항만공사 VTS",
                            ts(65),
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

    def list_dispatches(self) -> list[DispatchRecord]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM recommendation_dispatches ORDER BY sent_at_utc DESC, id DESC"
            ).fetchall()
        return [self._to_dispatch(r) for r in rows]

    def get_captain_dispatch(self, vessel_mmsi: int | None) -> DispatchRecord | None:
        with closing(self._connect()) as conn:
            if vessel_mmsi is not None:
                row = conn.execute(
                    "SELECT * FROM recommendation_dispatches WHERE mmsi = ? ORDER BY sent_at_utc DESC, id DESC LIMIT 1",
                    (vessel_mmsi,),
                ).fetchone()
                if row is not None:
                    return self._to_dispatch(row)
            row = conn.execute(
                "SELECT * FROM recommendation_dispatches WHERE status != 'held' ORDER BY sent_at_utc DESC, id DESC LIMIT 1"
            ).fetchone()
        return self._to_dispatch(row) if row is not None else None

    def respond_dispatch(
        self,
        dispatch_id: int,
        *,
        status: Literal["accepted", "adjustment_requested", "rejected"],
        note: str | None,
        now: datetime,
    ) -> DispatchRecord | None:
        now_utc = now.astimezone(timezone.utc)
        with closing(self._connect()) as conn, conn:
            existing = conn.execute(
                "SELECT * FROM recommendation_dispatches WHERE id = ?", (dispatch_id,)
            ).fetchone()
            if existing is None:
                return None
            sent_at = datetime.fromisoformat(str(existing["sent_at_utc"]))
            diff_min = max(1, round((now_utc - sent_at).total_seconds() / 60))
            resolved_note = (note or "").strip() or "—"
            conn.execute(
                """
                UPDATE recommendation_dispatches
                SET status = ?, note = ?, responded_at_utc = ?, response_minutes = ?
                WHERE id = ?
                """,
                (status, resolved_note, now_utc.isoformat(), diff_min, dispatch_id),
            )
            # Also reflect acceptance status in berth_schedules if matching MMSI
            tone_map = {
                "accepted": ("수용", "success"),
                "adjustment_requested": ("조정 요청", "warning"),
                "rejected": ("수용 불가", "error"),
            }
            label, tone = tone_map[status]
            conn.execute(
                "UPDATE berth_schedules SET acceptance_label = ?, acceptance_tone = ? WHERE mmsi = ?",
                (label, tone, str(existing["mmsi"])),
            )
            updated = conn.execute(
                "SELECT * FROM recommendation_dispatches WHERE id = ?", (dispatch_id,)
            ).fetchone()
        return self._to_dispatch(updated) if updated is not None else None
