"""Analytics Worker 4-1 (AIS 신뢰도 검증 + 이상 탐지). One event at a time, in stream order.

Each live packet is judged as it arrives (no batching). Results are written to Redis · Results
(real:analysis:{mmsi}) and to the SQLite history. Failures are recorded as states, never as NORMAL.
"""

import asyncio
import logging
import time
from datetime import datetime, timezone

import redis.asyncio as redis

from app.ai_analysis_history import AiAnalysisHistory
from app.ai_client import AiClient, AiUnavailable
from app.realtime import ANALYSIS_KEY, GROUP_ANALYSIS, ack, decode_event, ensure_group, read_group

logger = logging.getLogger(__name__)
CONSUMER_NAME = "analytics-1"
MODEL_NAME = "transformer_b200.pt"
PURGE_EVERY = 1000


def build_packet(event: dict) -> dict:
    """Map a live event to the popo-ai /predict contract. vessel_type is not in PositionReport -> -1."""
    when = event["observed_at"] or event["received_at"]
    return {
        "mmsi": str(event["mmsi"]),
        "timestamp": when.isoformat(),
        "lat": event["lat"],
        "lon": event["lon"],
        "sog": event["sog"],
        "cog": event["cog"],
        "vessel_type": -1,
    }


def _result_row(event: dict, status: str, started: float, computed_at: datetime, body: dict | None) -> dict:
    body = body or {}
    return {
        "mmsi": str(event["mmsi"]),
        "port_code": event["port_code"],
        "observed_at_utc": event["observed_at"].isoformat() if event["observed_at"] else None,
        "received_at_utc": event["received_at"].isoformat(),
        "computed_at_utc": computed_at.isoformat(),
        "latency_ms": round((time.monotonic() - started) * 1000.0, 3),
        "status": status,
        "alert_level": body.get("alert_level"),
        "reason": body.get("reason") or (None if status == "ok" else status),
        "nll_score": body.get("nll_score"),
        "pred_next_lat": body.get("pred_next_lat"),
        "pred_next_lon": body.get("pred_next_lon"),
        "model": MODEL_NAME,
    }


def _redis_mapping(row: dict, body: dict | None) -> dict[str, str]:
    body = body or {}
    mapping = {
        "status": row["status"],
        "alert_level": row["alert_level"] or "",
        "reason": row["reason"] or "",
        "reason_ko": body.get("reason_ko") or "",
        "accepted": str(body.get("accepted", "")).lower(),
        "nll_score": "" if row["nll_score"] is None else repr(row["nll_score"]),
        "pred_next_lat": "" if row["pred_next_lat"] is None else repr(row["pred_next_lat"]),
        "pred_next_lon": "" if row["pred_next_lon"] is None else repr(row["pred_next_lon"]),
        "observed_at": row["observed_at_utc"] or "",
        "computed_at": row["computed_at_utc"],
        "latency_ms": repr(row["latency_ms"]),
        "model": MODEL_NAME,
        "source_mode": "live",
    }
    return mapping


async def judge(event: dict, ai: AiClient) -> tuple[str, dict | None]:
    """Return (status, popo-ai body). Invalid positions are not sent to the model."""
    if event["position_status"] == "invalid":
        return "not_judged_invalid_position", None
    try:
        body = await ai.predict(build_packet(event))
    except AiUnavailable:
        return "unavailable", None
    except ValueError:
        return "rejected_input", None
    if body.get("accepted") is False:
        return "not_judged_" + str(body.get("reason")), body
    return "ok", body


async def process_entries(
    client: redis.Redis, ai: AiClient, history: AiAnalysisHistory | None, entries, counter: list[int]
) -> int:
    handled = 0
    for entry_id, fields in entries:
        started = time.monotonic()
        event = decode_event(fields)
        status, body = await judge(event, ai)
        computed_at = datetime.now(timezone.utc)
        row = _result_row(event, status, started, computed_at, body)
        await client.hset(ANALYSIS_KEY.format(mmsi=event["mmsi"]), mapping=_redis_mapping(row, body))
        if history is not None:
            try:
                await asyncio.to_thread(history.insert, row)
            except Exception:
                logger.warning("AI analysis history write failed; Redis result still recorded")
        await ack(client, GROUP_ANALYSIS, entry_id)
        counter[0] += 1
        handled += 1
        if history is not None and counter[0] % PURGE_EVERY == 0:
            await asyncio.to_thread(history.purge_expired, computed_at)
    return handled


async def run(client: redis.Redis, ai: AiClient, history: AiAnalysisHistory | None = None) -> None:
    await ensure_group(client, GROUP_ANALYSIS)
    counter = [0]
    while True:
        entries = await read_group(client, GROUP_ANALYSIS, CONSUMER_NAME)
        await process_entries(client, ai, history, entries, counter)
