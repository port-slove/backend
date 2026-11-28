"""Operations health summary: backend, Redis, popo-ai, AIS subscription, and judgment pipeline.

Each component reports ok / degraded / unavailable plus a short reason. Nothing here judges vessels.
"""

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import redis.asyncio as redis

from app.realtime import EVENTS_STREAM

FRESH_EVENT_SECONDS = 120.0
PROBE_TIMEOUT_SECONDS = 1.0
WINDOW = timedelta(minutes=15)


def _worst(states: list[str]) -> str:
    if "unavailable" in states:
        return "unavailable"
    if "degraded" in states:
        return "degraded"
    return "ok"


def component(state: str, reason: str, **details: Any) -> dict[str, Any]:
    return {"state": state, "reason": reason, **details}


async def redis_component(client: redis.Redis | None) -> dict[str, Any]:
    if client is None:
        return component("unavailable", "redis not configured")
    try:
        await asyncio.wait_for(client.ping(), PROBE_TIMEOUT_SECONDS)
    except Exception:
        return component("unavailable", "redis ping failed")
    return component("ok", "ping ok")


async def ai_component(base_url: str) -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(base_url=base_url, timeout=PROBE_TIMEOUT_SECONDS) as client:
            response = await client.get("/health")
    except httpx.HTTPError:
        return component("unavailable", "popo-ai health request failed")
    if response.status_code != 200:
        return component("unavailable", f"popo-ai returned {response.status_code}")
    body = response.json()
    return component(
        "ok",
        "health ok",
        tracked_vessels=body.get("tracked_vessels"),
        accepted_total=body.get("accepted_total"),
        rejected_total=body.get("rejected_total"),
    )


def ais_component(status: str, publish_errors: int | None) -> dict[str, Any]:
    if status == "subscribed":
        state, reason = "ok", "subscribed"
    elif status in {"not_configured"}:
        state, reason = "unavailable", "AISStream not configured"
    elif status in {"connecting", "disconnected"}:
        state, reason = "degraded", f"AISStream {status}"
    else:
        state, reason = "unavailable", f"AISStream {status}"
    return component(state, reason, status=status, publish_errors=publish_errors)


async def last_event_component(client: redis.Redis | None, now: datetime) -> dict[str, Any]:
    if client is None:
        return component("unavailable", "redis not configured", age_seconds=None)
    try:
        entries = await client.xrevrange(EVENTS_STREAM, count=1)
    except Exception:
        return component("unavailable", "stream read failed", age_seconds=None)
    if not entries:
        return component("degraded", "no events yet", age_seconds=None)
    entry_id = entries[0][0]
    event_ms = int(entry_id.split("-")[0])
    age = max(0.0, now.timestamp() - event_ms / 1000.0)
    if age > FRESH_EVENT_SECONDS:
        return component("degraded", "last event is stale", age_seconds=round(age, 1))
    return component("ok", "fresh", age_seconds=round(age, 1))


def pipeline_component(summary: dict[str, Any] | None) -> dict[str, Any]:
    if summary is None:
        return component("unavailable", "history unavailable")
    counts = summary["counts"]
    total = sum(counts.values())
    if total == 0:
        return component("degraded", "no judgments in window", **summary)
    ok = counts.get("ok", 0)
    if ok == 0:
        return component("unavailable", "no successful judgments in window", **summary)
    if ok < total:
        return component("degraded", "some judgments not completed", **summary)
    return component("ok", "judgments completing", **summary)


def build_summary(
    *,
    now: datetime,
    backend_started: datetime,
    components: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    overall = _worst([c["state"] for c in components.values()])
    return {
        "source_mode": "live",
        "generated_at_utc": now.astimezone(timezone.utc).isoformat(),
        "backend_started_utc": backend_started.astimezone(timezone.utc).isoformat(),
        "overall": overall,
        "components": components,
    }


async def collect(
    *,
    now: datetime,
    backend_started: datetime,
    redis_client: redis.Redis | None,
    ai_base_url: str,
    ais_status: str,
    publish_errors: int | None,
    history_summary: dict[str, Any] | None,
) -> dict[str, Any]:
    last_event, redis_state, ai_state = await asyncio.gather(
        last_event_component(redis_client, now),
        redis_component(redis_client),
        ai_component(ai_base_url),
    )
    components = {
        "backend": component("ok", "serving requests"),
        "redis": redis_state,
        "popo_ai": ai_state,
        "ais_subscription": ais_component(ais_status, publish_errors),
        "last_event": last_event,
        "judgment_pipeline": pipeline_component(history_summary),
    }
    return build_summary(now=now, backend_started=backend_started, components=components)
