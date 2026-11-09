"""Normalize marine observations after a provider adapter has decoded them."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import isfinite


KST = timezone(timedelta(hours=9))


@dataclass(frozen=True)
class MarineObservation:
    station_id: str
    observed_at: datetime
    received_at: datetime
    wind_direction_deg: float | None
    wind_speed_mps: float | None
    significant_wave_height_m: float | None
    source: str = "kma_marine_observation"
    source_mode: str = "live"


def _measurement(value: object, name: str, upper: float | None = None) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise ValueError(f"{name} must be a number or None")
    result = float(value)
    if not isfinite(result) or result < 0 or (upper is not None and result > upper):
        raise ValueError(f"invalid {name}")
    return result


def normalize_kma_observation(
    *,
    station_id: str,
    observed_at_kst: datetime,
    received_at: datetime,
    wind_direction_deg: float | None,
    wind_speed_mps: float | None,
    significant_wave_height_m: float | None,
) -> MarineObservation:
    """Normalize decoded KMA fields; unavailable values must be passed as None.

    KMA's observation time is KST. Both timestamps must already be timezone-aware;
    the caller must interpret provider-specific missing-value codes before calling.
    """
    if not isinstance(station_id, str) or not station_id.strip():
        raise ValueError("station_id is required")
    if observed_at_kst.tzinfo is None or observed_at_kst.utcoffset() != timedelta(hours=9):
        raise ValueError("observed_at_kst must be timezone-aware KST")
    if received_at.tzinfo is None or received_at.utcoffset() is None:
        raise ValueError("received_at must be timezone-aware")
    observed_utc = observed_at_kst.astimezone(timezone.utc)
    received_utc = received_at.astimezone(timezone.utc)
    if observed_utc > received_utc:
        raise ValueError("observation cannot be later than receipt")
    return MarineObservation(
        station_id=station_id.strip(),
        observed_at=observed_utc,
        received_at=received_utc,
        wind_direction_deg=_measurement(wind_direction_deg, "wind_direction_deg", 360),
        wind_speed_mps=_measurement(wind_speed_mps, "wind_speed_mps"),
        significant_wave_height_m=_measurement(significant_wave_height_m, "significant_wave_height_m"),
    )
