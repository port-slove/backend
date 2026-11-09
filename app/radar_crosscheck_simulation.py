"""Compare user-provided simulated AIS/radar positions; this is not real verification."""

from datetime import datetime, timezone
from math import asin, cos, radians, sin, sqrt
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
EARTH_RADIUS_NM = 3440.065


class SensorPosition(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    latitude_deg: Latitude
    longitude_deg: Longitude
    observed_at: AwareDatetime = Field(strict=False)
    received_at: AwareDatetime = Field(strict=False)

    @field_validator("observed_at", "received_at", mode="before")
    @classmethod
    def timestamp_is_text_or_datetime(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        return value

    @field_validator("observed_at", "received_at")
    @classmethod
    def normalize_timestamp(cls, value):
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def ordered_times(self):
        if self.observed_at > self.received_at:
            raise ValueError("observed_at must not be after received_at")
        return self


class CrosscheckInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    ship_id: str = Field(min_length=1)
    ais: SensorPosition
    radar: SensorPosition
    max_distance_nm: NonNegative
    max_time_difference_seconds: NonNegative

    @field_validator("ship_id")
    @classmethod
    def ship_is_trimmed(cls, value):
        if not value.strip() or value != value.strip():
            raise ValueError("ship_id must be nonempty and trimmed")
        return value


class CrosscheckResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["example_estimate"] = "example_estimate"
    model_version: Literal["example-radar-crosscheck-v1"] = "example-radar-crosscheck-v1"
    status: Literal["match", "mismatch", "inconclusive", "unavailable"]
    reason: str | None = None
    computed_at: datetime
    inputs: CrosscheckInput
    time_difference_seconds: float | None = None
    distance_nm: float | None = None
    position_status: Literal["unverified"] = "unverified"
    recommendation_status: Literal["held"] = "held"
    berth_assignment_status: Literal["held"] = "held"


def crosscheck(data: CrosscheckInput, now: datetime) -> CrosscheckResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "inputs": data}
    if data.ais.received_at > now or data.radar.received_at > now:
        return CrosscheckResult(status="unavailable", reason="received_in_future", **base)
    difference = abs((data.ais.observed_at - data.radar.observed_at).total_seconds())
    if difference > data.max_time_difference_seconds:
        return CrosscheckResult(
            status="inconclusive",
            reason="observation_times_too_far_apart",
            time_difference_seconds=difference,
            **base,
        )
    lat1, lat2 = radians(data.ais.latitude_deg), radians(data.radar.latitude_deg)
    dlat = lat2 - lat1
    dlon = radians(data.radar.longitude_deg - data.ais.longitude_deg)
    h = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    distance = 2 * EARTH_RADIUS_NM * asin(sqrt(min(1, max(0, h))))
    return CrosscheckResult(
        status="match" if distance <= data.max_distance_nm else "mismatch",
        time_difference_seconds=difference,
        distance_nm=distance,
        **base,
    )
