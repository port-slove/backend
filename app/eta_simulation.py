"""Current-speed ETA example independent of target berth availability."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import cos, isfinite, radians
from typing import Annotated, Literal, Protocol

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Finite = Annotated[float, Field(allow_inf_nan=False)]
WindAngle = Annotated[float, Field(ge=0, le=180, allow_inf_nan=False)]


class NavigationParameters(Protocol):
    position_status: str
    observed_at: datetime
    received_at: datetime
    distance_nm: float
    current_speed_kn: float
    wind_speed_mps: float
    wind_incidence_deg: float
    wave_height_m: float
    current_along_track_kn: float


class NavigationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    ship_id: str = Field(min_length=1)
    position_status: Literal["verified", "unverified", "invalid"]
    observed_at: AwareDatetime = Field(strict=False)
    received_at: AwareDatetime = Field(strict=False)
    distance_nm: Positive = Field(description="Remaining route distance at observed_at, in nautical miles")
    current_speed_kn: Positive = Field(description="Simulated through-water speed at observed_at, in knots")
    wind_speed_mps: NonNegative
    wind_incidence_deg: WindAngle = Field(
        description="Wind-from angle relative to course: 0 headwind, 180 tailwind"
    )
    wave_height_m: NonNegative

    @field_validator("ship_id")
    @classmethod
    def validate_ship_id(cls, value):
        if not value.strip() or value != value.strip():
            raise ValueError("ship_id must be nonempty and trimmed")
        return value

    @field_validator("observed_at", "received_at", mode="before")
    @classmethod
    def timestamp_must_be_text_or_datetime(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        return value

    @field_validator("observed_at", "received_at")
    @classmethod
    def normalize_timestamp(cls, value):
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_times(self):
        if self.observed_at > self.received_at:
            raise ValueError("observed_at must not be after received_at")
        return self


class EtaInput(NavigationInput):
    current_along_track_kn: Finite = Field(description="Signed simulated current along the route, in knots")


@dataclass(frozen=True)
class NavigationEstimate:
    status: Literal["available", "held", "unavailable"]
    reason: str | None = None
    loss: float | None = None
    remaining_nm: float | None = None
    remaining_hours: float | None = None
    eta: datetime | None = None


def estimate_navigation(data: NavigationParameters, now: datetime) -> NavigationEstimate:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    if data.received_at > now:
        return NavigationEstimate(status="unavailable", reason="received_in_future")
    if data.position_status != "verified":
        return NavigationEstimate(status="held", reason="position_not_verified")
    try:
        headwind = data.wind_speed_mps * max(0, cos(radians(data.wind_incidence_deg)))
        loss = min(0.3, 0.005 * headwind + 0.02 * data.wave_height_m)
        effective_speed = data.current_speed_kn * (1 - loss) + data.current_along_track_kn
        if not isfinite(effective_speed):
            raise OverflowError
        if effective_speed <= 0:
            return NavigationEstimate(status="unavailable", reason="no_forward_progress")
        elapsed_hours = (now - data.observed_at.astimezone(timezone.utc)).total_seconds() / 3600
        remaining = data.distance_nm - effective_speed * elapsed_hours
        if not isfinite(remaining):
            raise OverflowError
        if remaining <= 0:
            return NavigationEstimate(status="unavailable", reason="arrival_or_observation_outdated")
        hours = remaining / effective_speed
        eta = now + timedelta(hours=hours)
    except (OverflowError, ZeroDivisionError):
        return NavigationEstimate(status="unavailable", reason="calculation_out_of_range")
    return NavigationEstimate(
        status="available", loss=loss, remaining_nm=remaining, remaining_hours=hours, eta=eta
    )


class EtaResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["example_estimate"] = "example_estimate"
    model_version: Literal["example-eta-v3"] = "example-eta-v3"
    status: Literal["held", "unavailable", "available"]
    reason: str | None = None
    computed_at: datetime
    inputs: EtaInput
    eta: datetime | None = None
    weather_speed_loss_fraction: float | None = None
    distance_remaining_nm: float | None = None


def calculate_eta(data: EtaInput, now: datetime) -> EtaResult:
    estimate = estimate_navigation(data, now)
    return EtaResult(
        computed_at=now.astimezone(timezone.utc),
        inputs=data,
        status=estimate.status,
        reason=estimate.reason,
        eta=estimate.eta,
        weather_speed_loss_fraction=estimate.loss,
        distance_remaining_nm=estimate.remaining_nm,
    )
