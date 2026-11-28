"""AISStream opt-in subscriber (Real Producer). Valid messages are published to Redis Streams; nothing is judged here."""

import asyncio
import json
import logging
import secrets
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from math import isfinite
from typing import Literal

from pydantic import BaseModel, ValidationError

from app.ais_simulation import AisStreamPosition, inspect_position
from app.mvp_core import parse_provider_time
from app.realtime import encode_event

URL = "wss://stream.aisstream.io/v0/stream"
logger = logging.getLogger(__name__)

# minLat,minLon,maxLat,maxLon. Assumed approximate approach areas, not verified port boundaries.
# Incheon is the MVP reference port; Busan is the secondary port.
PORT_BOXES: dict[str, str] = {
    "incheon": "36.9,125.9,37.8,126.9",
    "busan": "34.8,128.8,35.4,129.4",
}


class LivePosition(BaseModel):
    """Read model returned by the API. Built from the Redis snapshot, never from collector memory."""

    source_mode: Literal["live"] = "live"
    source: Literal["aisstream"] = "aisstream"
    received_at: datetime
    observed_at: datetime | None = None
    position_status: Literal["invalid", "unverified"]
    reason_codes: list[str]
    recommendation_status: Literal["held"] = "held"
    berth_assignment_status: Literal["held"] = "held"
    raw: AisStreamPosition


def parse_box(value: str) -> list[list[float]]:
    try:
        coords = [float(part) for part in value.split(",")]
    except ValueError:
        raise ValueError("invalid AIS bounding box") from None
    if (
        len(coords) != 4
        or not all(isfinite(n) for n in coords)
        or not -90 <= coords[0] < coords[2] <= 90
        or not -180 <= coords[1] < coords[3] <= 180
    ):
        raise ValueError("invalid AIS bounding box")
    return [coords[:2], coords[2:]]


def _frame_kind(frame: str | bytes) -> str:
    """Message type only, so the log never carries payload content."""
    try:
        message = json.loads(frame)
    except (ValueError, UnicodeDecodeError):
        return "unparseable"
    if isinstance(message, dict):
        return str(message.get("MessageType", "unknown"))
    return "non-object"


Publisher = Callable[[dict[str, str]], Awaitable[None]]
# Live Korean-waters traffic normally arrives every few seconds. A silent socket is treated as dead and reconnected.
IDLE_TIMEOUT_SECONDS = 120.0


async def _frames_with_idle_timeout(socket, idle_seconds: float):
    """Yield frames from the socket; raise TimeoutError when nothing arrives for idle_seconds."""
    iterator = socket.__aiter__()
    while True:
        try:
            frame = await asyncio.wait_for(iterator.__anext__(), timeout=idle_seconds)
        except StopAsyncIteration:
            return
        yield frame


class AisLiveCollector:
    def __init__(
        self, key: str, box: list[list[float]], connect, publish: Publisher, port_code: str = "incheon"
    ):
        self._key = key
        self._box = box
        self._connect = connect
        self._publish = publish
        self._port_code = port_code
        self.status = "connecting"
        self.publish_error_count = 0

    async def ingest(self, frame: str | bytes, received_at: datetime) -> None:
        try:
            message = json.loads(frame)
            if not isinstance(message, dict):
                return
            if message.get("MessageType") == "SubscriptionConfirmation":
                self.status = "subscribed"
                return
            report = AisStreamPosition.model_validate(message)
            inspected = inspect_position(report, received_at)
            # A valid position already proves the subscription is live, even if the confirmation frame was missed.
            self.status = "subscribed"
        except (ValueError, ValidationError, UnicodeDecodeError):
            return
        pos = report.Message.PositionReport
        observed_at = parse_provider_time(report.MetaData.get("time_utc"))
        fields = encode_event(
            mmsi=pos.UserID,
            port_code=self._port_code,
            received_at=inspected.received_at,
            observed_at=observed_at,
            lat=pos.Latitude,
            lon=pos.Longitude,
            sog=pos.Sog,
            cog=pos.Cog,
            position_status=inspected.position_status,
            reason_codes=inspected.reason_codes,
            raw=message,
        )
        try:
            await self._publish(fields)
        except Exception:
            # Keep the live stream running; count the loss so it is visible in status.
            self.publish_error_count += 1
            logger.warning("AIS event publish failed; event not queued")

    async def run(self) -> None:
        delay = 1.0
        attempt = 0
        while True:
            attempt += 1
            self.status = "connecting"
            started = time.monotonic()
            first_position_logged = False
            try:
                # Measured from the server: DNS/TCP/TLS finish in ~0.5s, but AISStream sometimes answers the WebSocket upgrade after 11-29s. 60s avoids reconnect loops.
                async with self._connect(
                    URL, compression="deflate", open_timeout=60, max_size=1_000_000
                ) as socket:
                    logger.warning(
                        "AISStream attempt %d: handshake ok after %.1fs", attempt, time.monotonic() - started
                    )
                    await socket.send(
                        json.dumps(
                            {
                                "APIKey": self._key,
                                "BoundingBoxes": [self._box],
                                "FilterMessageTypes": ["PositionReport"],
                            }
                        )
                    )
                    logger.warning("AISStream attempt %d: subscription sent", attempt)
                    async for frame in _frames_with_idle_timeout(socket, IDLE_TIMEOUT_SECONDS):
                        if not first_position_logged:
                            kind = _frame_kind(frame)
                            logger.warning(
                                "AISStream attempt %d: first frame %s after %.1fs",
                                attempt,
                                kind,
                                time.monotonic() - started,
                            )
                        await self.ingest(frame, datetime.now(timezone.utc))
                        if self.status == "subscribed" and not first_position_logged:
                            first_position_logged = True
                            logger.warning(
                                "AISStream attempt %d: subscribed, first valid position after %.1fs",
                                attempt,
                                time.monotonic() - started,
                            )
                        if self.status == "subscribed":
                            delay = 1.0
            except (OSError, TimeoutError, ValueError) as exc:
                # Only the exception type: messages can contain connection details.
                logger.warning(
                    "AISStream attempt %d ended after %.1fs with %s; reconnecting",
                    attempt,
                    time.monotonic() - started,
                    type(exc).__name__,
                )
            except Exception as exc:
                logger.warning(
                    "AISStream attempt %d failed after %.1fs with %s; reconnecting",
                    attempt,
                    time.monotonic() - started,
                    type(exc).__name__,
                )
            self.status = "disconnected"
            await asyncio.sleep(delay + secrets.randbelow(251) * delay / 1000)
            delay = min(delay * 2, 60.0)
