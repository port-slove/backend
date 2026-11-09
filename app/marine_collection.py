"""Collection cycle for marine observations, independent of provider I/O."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Literal

from app.marine_observation import MarineObservation

INTERVAL = timedelta(minutes=10)


class CollectionError(Exception):
    """Provider data is unavailable or invalid, without exposing provider details."""


@dataclass(frozen=True)
class CollectionResult:
    status: Literal["available", "unavailable"]
    attempted_at: datetime
    observation: MarineObservation | None


class MarineCollector:
    """Run at most one attempt per interval using a caller-provided clock."""

    def __init__(self, fetch: Callable[[], MarineObservation]):
        self._fetch = fetch
        self.last_result: CollectionResult | None = None

    def collect_if_due(self, now: datetime) -> CollectionResult | None:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("now must be timezone-aware")
        now = now.astimezone(timezone.utc)
        if self.last_result is not None:
            elapsed = now - self.last_result.attempted_at
            if elapsed < timedelta(0):
                raise ValueError("clock moved backwards")
            if elapsed < INTERVAL:
                return None
        try:
            observation = self._fetch()
            if not isinstance(observation, MarineObservation):
                raise CollectionError("invalid observation")
        except CollectionError:
            result = CollectionResult("unavailable", now, None)
        else:
            result = CollectionResult("available", now, observation)
        self.last_result = result
        return result
