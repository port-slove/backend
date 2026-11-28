"""State Consumer: Redis Streams -> Snapshot (latest state) and raw AIS observation store."""

import asyncio
import json
import logging
import sqlite3
from datetime import datetime, timezone

import redis.asyncio as redis

from app.ais_simulation import AisStreamPosition
from app.realtime import GROUP_STATE, STATE_KEY, ack, decode_event, ensure_group, read_group

logger = logging.getLogger(__name__)
CONSUMER_NAME = "state-1"


def snapshot_mapping(event: dict) -> dict[str, str]:
    """Flat string fields for the latest-state hash. Missing values are empty strings, never guesses."""
    observed = event["observed_at"]
    return {
        "mmsi": str(event["mmsi"]),
        "port_code": event["port_code"],
        "lat": repr(event["lat"]),
        "lon": repr(event["lon"]),
        "sog": repr(event["sog"]),
        "cog": repr(event["cog"]),
        "observed_at": observed.isoformat() if observed else "",
        "received_at": event["received_at"].isoformat(),
        "position_status": event["position_status"],
        "reason_codes": ",".join(event["reason_codes"]),
        "raw": json.dumps(event["raw"], separators=(",", ":")),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


async def process_entries(client: redis.Redis, store, entries: list[tuple[str, dict[str, str]]]) -> int:
    handled = 0
    for entry_id, fields in entries:
        event = decode_event(fields)
        await client.hset(STATE_KEY.format(mmsi=event["mmsi"]), mapping=snapshot_mapping(event))
        if store is not None:
            try:
                report = AisStreamPosition.model_validate(event["raw"])
                await asyncio.to_thread(
                    store.insert,
                    port_code=event["port_code"],
                    received_at=event["received_at"],
                    report=report,
                    position_status=event["position_status"],
                    reason_codes=event["reason_codes"],
                )
            except (sqlite3.Error, ValueError):
                logger.warning("raw AIS observation storage failed; snapshot still updated")
        await ack(client, GROUP_STATE, entry_id)
        handled += 1
    return handled


async def run(client: redis.Redis, store=None) -> None:
    await ensure_group(client, GROUP_STATE)
    while True:
        entries = await read_group(client, GROUP_STATE, CONSUMER_NAME)
        await process_entries(client, store, entries)
