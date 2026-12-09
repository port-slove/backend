"""Operations health summary: backend, Redis, popo-ai, the link between them, workers, and AIS input.

Each component reports ok / degraded / unavailable plus a short reason. Nothing here judges vessels.
"""

import asyncio
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import redis.asyncio as redis

from app.realtime import EVENTS_STREAM, GROUP_ANALYSIS, GROUP_STATE

FRESH_EVENT_SECONDS = 120.0
PROBE_TIMEOUT_SECONDS = 1.0
WINDOW = timedelta(minutes=15)
MAX_PENDING = 50  # unacknowledged entries per worker before it is considered behind
MAX_FAILURE_RATIO = 0.10  # share of non-ok judgments in the window before the link is degraded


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


async def ai_probe(base_url: str) -> dict[str, Any]:
    """Probe popo-ai's /health and measure the round trip. Returns a raw result for later rules."""
    started = time.monotonic()
    try:
        async with httpx.AsyncClient(base_url=base_url, timeout=PROBE_TIMEOUT_SECONDS) as client:
            response = await client.get("/health")
    except httpx.HTTPError:
        return {"reachable": False, "reason": "popo-ai health request failed"}
    round_trip_ms = round((time.monotonic() - started) * 1000.0, 1)
    if response.status_code != 200:
        return {"reachable": False, "reason": f"popo-ai returned {response.status_code}"}
    try:
        body = response.json()
    except ValueError:
        return {"reachable": False, "reason": "popo-ai health returned invalid JSON"}
    if not isinstance(body, dict) or not isinstance(body.get("model"), str) or not body["model"]:
        return {"reachable": False, "reason": "popo-ai health response did not identify a model"}
    return {
        "reachable": True,
        "round_trip_ms": round_trip_ms,
        "model": body.get("model"),
        "warning_threshold_nll": body.get("warning_threshold_nll"),
        "tracked_vessels": body.get("tracked_vessels"),
        "accepted_total": body.get("accepted_total"),
        "rejected_total": body.get("rejected_total"),
    }


def ai_component(probe: dict[str, Any]) -> dict[str, Any]:
    if not probe["reachable"]:
        return component("unavailable", probe["reason"])
    details = {k: v for k, v in probe.items() if k not in {"reachable", "reason"}}
    return component("ok", "popo-ai health ok", **details)


def ai_link_component(probe: dict[str, Any], summary: dict[str, Any] | None, now: datetime) -> dict[str, Any]:
    """Backend -> popo-ai connection: reachable now, and judgments actually succeeding in the window."""
    if not probe["reachable"]:
        return component("unavailable", "popo-ai not reachable from backend")
    if summary is None:
        return component("degraded", "judgment history unavailable")
    counts = summary["counts"]
    total = sum(counts.values())
    if total == 0:
        return component("degraded", "reachable, but no judgments in window", **_link_details(summary, now))
    ok = counts.get("ok", 0)
    failed = total - ok
    if ok == 0:
        return component(
            "unavailable", "reachable, but no successful judgment in window", **_link_details(summary, now)
        )
    if failed / total > MAX_FAILURE_RATIO:
        return component("degraded", "many judgments failed in window", **_link_details(summary, now))
    return component("ok", "judgments succeeding", **_link_details(summary, now))


def _link_details(summary: dict[str, Any], now: datetime) -> dict[str, Any]:
    last = summary.get("last_computed_at_utc")
    age = None
    if last:
        age = round(max(0.0, now.timestamp() - datetime.fromisoformat(last).timestamp()), 1)
    return {
        "counts": summary["counts"],
        "ok_latency_ms_p95": summary.get("ok_latency_ms_p95"),
        "last_judgment_age_seconds": age,
    }


def ais_component(status: str, publish_errors: int | None) -> dict[str, Any]:
    if status == "subscribed":
        state, reason = "ok", "subscribed"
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
    event_ms = int(entries[0][0].split("-")[0])
    age = max(0.0, now.timestamp() - event_ms / 1000.0)
    if age > FRESH_EVENT_SECONDS:
        return component("degraded", "last event is stale", age_seconds=round(age, 1))
    return component("ok", "fresh", age_seconds=round(age, 1))


async def workers_component(client: redis.Redis | None) -> dict[str, Any]:
    """State Consumer and Analytics Worker: are their consumer groups attached and caught up?"""
    if client is None:
        return component("unavailable", "redis not configured", workers={})
    try:
        groups = await client.xinfo_groups(EVENTS_STREAM)
        last = await client.xrevrange(EVENTS_STREAM, count=1)
    except Exception:
        return component("unavailable", "stream group read failed", workers={})
    return workers_from_groups(groups, last[0][0] if last else None)


def workers_from_groups(groups: list[dict[str, Any]], last_entry_id: str | None) -> dict[str, Any]:
    by_name = {g["name"]: g for g in groups}
    workers: dict[str, Any] = {}
    states: list[str] = []
    for name in (GROUP_STATE, GROUP_ANALYSIS):
        group = by_name.get(name)
        if group is None:
            workers[name] = {"state": "unavailable", "reason": "consumer group missing"}
            states.append("unavailable")
            continue
        pending = int(group.get("pending", 0))
        delivered = group.get("last-delivered-id")
        behind = last_entry_id is not None and delivered != last_entry_id
        if pending > MAX_PENDING:
            state, reason = "degraded", f"{pending} unacknowledged entries"
        elif behind:
            state, reason = "degraded", "has undelivered entries"
        else:
            state, reason = "ok", "caught up"
        workers[name] = {"state": state, "reason": reason, "pending": pending, "behind": behind}
        states.append(state)
    return component(_worst(states), "worker groups", workers=workers)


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
    *, now: datetime, backend_started: datetime, components: dict[str, dict[str, Any]]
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
    last_event, redis_state, workers, probe = await asyncio.gather(
        last_event_component(redis_client, now),
        redis_component(redis_client),
        workers_component(redis_client),
        ai_probe(ai_base_url),
    )
    components = {
        "backend": component("ok", "serving requests"),
        "redis": redis_state,
        "workers": workers,
        "popo_ai": ai_component(probe),
        "ai_link": ai_link_component(probe, history_summary, now),
        "ais_subscription": ais_component(ais_status, publish_errors),
        "last_event": last_event,
        "judgment_pipeline": pipeline_component(history_summary),
    }
    return build_summary(now=now, backend_started=backend_started, components=components)
