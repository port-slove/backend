"""SQLite [설계] history for Analytics Worker results (이력·통계·학습용 데이터).

Stores judgments separately from raw observations. Rows older than the retention window are removed.
"""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

RETENTION_DAYS = 7

SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_analysis_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mmsi TEXT NOT NULL,
    port_code TEXT NOT NULL,
    observed_at_utc TEXT,
    received_at_utc TEXT NOT NULL,
    computed_at_utc TEXT NOT NULL,
    latency_ms REAL,
    status TEXT NOT NULL,
    alert_level TEXT,
    reason TEXT,
    nll_score REAL,
    pred_next_lat REAL,
    pred_next_lon REAL,
    model TEXT NOT NULL,
    source_mode TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ai_analysis_history_mmsi_time
    ON ai_analysis_history (mmsi, computed_at_utc);
"""


class AiAnalysisHistory:
    def __init__(self, path: str | Path):
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, timeout=10)
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def insert(self, row: dict) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO ai_analysis_history (
                    mmsi, port_code, observed_at_utc, received_at_utc, computed_at_utc, latency_ms,
                    status, alert_level, reason, nll_score, pred_next_lat, pred_next_lon, model, source_mode
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["mmsi"],
                    row["port_code"],
                    row.get("observed_at_utc"),
                    row["received_at_utc"],
                    row["computed_at_utc"],
                    row.get("latency_ms"),
                    row["status"],
                    row.get("alert_level"),
                    row.get("reason"),
                    row.get("nll_score"),
                    row.get("pred_next_lat"),
                    row.get("pred_next_lon"),
                    row["model"],
                    "live",
                ),
            )

    def purge_expired(self, now: datetime) -> int:
        cutoff = (now - timedelta(days=RETENTION_DAYS)).astimezone(timezone.utc).isoformat()
        with closing(self._connect()) as conn, conn:
            cur = conn.execute("DELETE FROM ai_analysis_history WHERE computed_at_utc < ?", (cutoff,))
            return cur.rowcount

    def recent(self, mmsi: str, limit: int = 50) -> list[dict]:
        with closing(self._connect()) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT mmsi, port_code, observed_at_utc, received_at_utc, computed_at_utc, latency_ms,
                       status, alert_level, reason, nll_score, pred_next_lat, pred_next_lon, model, source_mode
                FROM ai_analysis_history WHERE mmsi = ? ORDER BY computed_at_utc DESC LIMIT ?
                """,
                (mmsi, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def latest_per_vessel(self) -> list[dict]:
        with closing(self._connect()) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT h.mmsi, h.port_code, h.observed_at_utc, h.received_at_utc, h.computed_at_utc, h.latency_ms,
                       h.status, h.alert_level, h.reason, h.nll_score, h.pred_next_lat, h.pred_next_lon, h.model, h.source_mode
                FROM ai_analysis_history h
                INNER JOIN (
                    SELECT mmsi, MAX(id) AS max_id
                    FROM ai_analysis_history
                    GROUP BY mmsi
                ) latest ON h.id = latest.max_id
                ORDER BY h.computed_at_utc DESC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def summary(self, since: datetime) -> dict:
        """Counts by status and latency percentiles for rows computed at or after `since` (UTC)."""
        start = since.astimezone(timezone.utc).isoformat()
        with closing(self._connect()) as conn:
            counts = dict(
                conn.execute(
                    "SELECT status, COUNT(*) FROM ai_analysis_history WHERE computed_at_utc >= ? GROUP BY status",
                    (start,),
                ).fetchall()
            )
            latencies = sorted(
                row[0]
                for row in conn.execute(
                    "SELECT latency_ms FROM ai_analysis_history "
                    "WHERE computed_at_utc >= ? AND status = 'ok' AND latency_ms IS NOT NULL",
                    (start,),
                ).fetchall()
            )
            last = conn.execute("SELECT MAX(computed_at_utc) FROM ai_analysis_history").fetchone()[0]

        def pct(p: float) -> float | None:
            if not latencies:
                return None
            return latencies[min(len(latencies) - 1, round(p / 100 * (len(latencies) - 1)))]

        return {
            "window_start_utc": start,
            "counts": counts,
            "ok_latency_ms_p50": pct(50),
            "ok_latency_ms_p95": pct(95),
            "last_computed_at_utc": last,
        }
