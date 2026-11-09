"""AISStream opt-in subscriber with bounded, explicitly unverified live snapshots."""

import asyncio
import json
import secrets
from collections import OrderedDict
from datetime import datetime, timezone
from math import isfinite
from typing import Literal

from pydantic import BaseModel, ValidationError

from app.ais_simulation import AisStreamPosition, inspect_position

URL = "wss://stream.aisstream.io/v0/stream"


class LivePosition(BaseModel):
    source_mode: Literal["live"] = "live"
    source: Literal["aisstream"] = "aisstream"
    received_at: datetime
    observed_at: None = None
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


class AisLiveCollector:
    def __init__(self, key: str, box: list[list[float]], connect):
        self._key = key
        self._box = box
        self._connect = connect
        self.status = "connecting"
        self.records: OrderedDict[int, LivePosition] = OrderedDict()

    def ingest(self, frame: str | bytes, received_at: datetime) -> None:
        try:
            message = json.loads(frame)
            if not isinstance(message, dict):
                return
            if message.get("MessageType") == "SubscriptionConfirmation":
                self.status = "subscribed"
                return
            report = AisStreamPosition.model_validate(message)
            inspected = inspect_position(report, received_at)
        except (ValueError, ValidationError, UnicodeDecodeError):
            return
        pos = LivePosition(
            received_at=inspected.received_at,
            position_status=inspected.position_status,
            reason_codes=inspected.reason_codes,
            raw=report,
        )
        mmsi = report.Message.PositionReport.UserID
        self.records.pop(mmsi, None)
        self.records[mmsi] = pos
        if len(self.records) > 1000:
            self.records.popitem(last=False)

    async def run(self) -> None:
        delay = 1.0
        while True:
            self.status = "connecting"
            try:
                async with self._connect(
                    URL, compression="deflate", open_timeout=10, max_size=1_000_000
                ) as socket:
                    await socket.send(
                        json.dumps(
                            {
                                "APIKey": self._key,
                                "BoundingBoxes": [self._box],
                                "FilterMessageTypes": ["PositionReport"],
                            }
                        )
                    )
                    async for frame in socket:
                        self.ingest(frame, datetime.now(timezone.utc))
                        if self.status == "subscribed":
                            delay = 1.0
            except (OSError, TimeoutError, ValueError):
                pass
            except Exception:
                # Provider exceptions can contain connection details; never log them.
                pass
            self.status = "disconnected"
            await asyncio.sleep(delay + secrets.randbelow(251) * delay / 1000)
            delay = min(delay * 2, 60.0)
