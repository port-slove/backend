"""Redis Streams plumbing for the real-time pipeline (diagram: Redis · event & state, Redis · Results).

Namespaces follow the architecture diagram: real:* is live data; sim:* belongs to the simulation producer
and is never read or written here.
"""

import asyncio
import json
import logging
from datetime import datetime

import redis.asyncio as redis
from redis.exceptions import ResponseError

EVENTS_STREAM = "real:events:ais"  # Real Producer -> Streams
STATE_KEY = "real:state:{mmsi}"  # Snapshot (latest state)
ANALYSIS_KEY = "real:analysis:{mmsi}"  # Redis · Results
GROUP_STATE = "state-consumer"  # State Consumer
GROUP_ANALYSIS = "analytics-worker"  # Analytics Worker
logger = logging.getLogger(__name__)
STREAM_MAXLEN = 200_000  # approximate cap; bounded memory on the 4-core VM
DEFAULT_REDIS_URL = "redis://127.0.0.1:6379/0"


def make_client(url: str) -> redis.Redis:
    return redis.from_url(url, decode_responses=True, socket_timeout=5)


async def ensure_group(client: redis.Redis, group: str) -> None:
    """Create the consumer group (and stream) once. Existing groups are left untouched."""
    try:
        await client.xgroup_create(EVENTS_STREAM, group, id="0", mkstream=True)
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


def encode_event(
    *,
    mmsi: int,
    port_code: str,
    received_at: datetime,
    observed_at: datetime | None,
    lat: float,
    lon: float,
    sog: float,
    cog: float,
    position_status: str,
    reason_codes: list[str],
    raw: dict,
) -> dict[str, str]:
    """Stream entries are flat string maps. Nested values are JSON-encoded."""
    return {
        "mmsi": str(mmsi),
        "port_code": port_code,
        "received_at": received_at.isoformat(),
        "observed_at": observed_at.isoformat() if observed_at else "",
        "lat": repr(float(lat)),
        "lon": repr(float(lon)),
        "sog": repr(float(sog)),
        "cog": repr(float(cog)),
        "position_status": position_status,
        "reason_codes": json.dumps(reason_codes),
        "raw": json.dumps(raw, separators=(",", ":")),
    }


def decode_event(fields: dict[str, str]) -> dict:
    return {
        "mmsi": int(fields["mmsi"]),
        "port_code": fields["port_code"],
        "received_at": datetime.fromisoformat(fields["received_at"]),
        "observed_at": datetime.fromisoformat(fields["observed_at"]) if fields["observed_at"] else None,
        "lat": float(fields["lat"]),
        "lon": float(fields["lon"]),
        "sog": float(fields["sog"]),
        "cog": float(fields["cog"]),
        "position_status": fields["position_status"],
        "reason_codes": json.loads(fields["reason_codes"]),
        "raw": json.loads(fields["raw"]),
    }


async def publish(client: redis.Redis, fields: dict[str, str]) -> str:
    return await client.xadd(EVENTS_STREAM, fields, maxlen=STREAM_MAXLEN, approximate=True)


async def read_group(
    client: redis.Redis, group: str, consumer: str, *, count: int = 100, block_ms: int = 1000
) -> list[tuple[str, dict[str, str]]]:
    """Read entries that this group has not seen yet. Each group receives every event."""
    response = await client.xreadgroup(group, consumer, {EVENTS_STREAM: ">"}, count=count, block=block_ms)
    if not response:
        return []
    _stream, entries = response[0]
    return entries


async def ack(client: redis.Redis, group: str, entry_id: str) -> None:
    await client.xack(EVENTS_STREAM, group, entry_id)


async def supervise(name: str, factory, *, base_delay: float = 1.0, max_delay: float = 30.0) -> None:
    """Run a long-lived worker and restart it after failures with exponential backoff.

    Only the exception type is logged: exception text can contain connection details or credentials.
    """
    delay = base_delay
    while True:
        try:
            await factory()
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("%s stopped with %s; restarting in %.1fs", name, type(exc).__name__, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, max_delay)
