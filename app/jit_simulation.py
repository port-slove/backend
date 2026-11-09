"""Explicitly non-operational example calculations for JIT simulations."""

from datetime import datetime, timezone
from math import isfinite
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.eta_simulation import estimate_navigation

Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Finite = Annotated[float, Field(allow_inf_nan=False)]
WindAngle = Annotated[float, Field(ge=0, le=180, allow_inf_nan=False)]


class JitInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    ship_id: str = Field(min_length=1)
    position_status: Literal["verified", "unverified", "invalid"]
    observed_at: AwareDatetime = Field(strict=False)
    received_at: AwareDatetime = Field(strict=False)
    berth_available_at: AwareDatetime = Field(strict=False)
    distance_nm: Positive = Field(description="Remaining route distance at observed_at, in nautical miles")
    current_speed_kn: Positive = Field(description="Simulated through-water speed at observed_at, in knots")
    min_speed_kn: Positive
    max_speed_kn: Positive
    wind_speed_mps: NonNegative
    wind_incidence_deg: WindAngle = Field(
        description="Wind-from angle relative to course: 0 headwind, 180 tailwind"
    )
    wave_height_m: NonNegative
    current_along_track_kn: Finite = Field(description="Signed simulated current along the route, in knots")
    fuel_reference_speed_kn: Positive
    fuel_reference_t_per_hour: NonNegative
    anchorage_fuel_t_per_hour: NonNegative
    co2_t_per_fuel_t: NonNegative

    @field_validator("observed_at", "received_at", "berth_available_at", mode="before")
    @classmethod
    def timestamp_must_be_text_or_datetime(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        return value

    @field_validator("observed_at", "received_at", "berth_available_at")
    @classmethod
    def normalize_timestamp(cls, value):
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_constraints(self):
        if self.observed_at > self.received_at:
            raise ValueError("observed_at must not be after received_at")
        if self.min_speed_kn > self.max_speed_kn:
            raise ValueError("min_speed_kn must not exceed max_speed_kn")
        return self


class JitResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["example_estimate"] = "example_estimate"
    model_version: Literal["example-jit-v3"] = "example-jit-v3"
    status: Literal["held", "infeasible", "unavailable", "available"]
    reason: str | None = None
    computed_at: datetime
    inputs: JitInput
    weather_speed_loss_fraction: float | None = None
    distance_remaining_nm: float | None = None
    eta: datetime | None = None
    target_eta: datetime | None = None
    recommended_speed_kn: float | None = None
    current_wait_hours: float | None = None
    recommended_wait_hours: float | None = None
    current_fuel_t: float | None = None
    recommended_fuel_t: float | None = None
    fuel_saved_t: float | None = None
    co2_saved_t: float | None = None


def calculate_jit(data: JitInput, now: datetime) -> JitResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "inputs": data}
    if data.received_at > now:
        return JitResult(status="unavailable", reason="received_in_future", **base)
    if data.position_status != "verified":
        return JitResult(status="held", reason="position_not_verified", **base)
    if not data.min_speed_kn <= data.current_speed_kn <= data.max_speed_kn:
        return JitResult(status="unavailable", reason="current_speed_outside_limits", **base)
    target = data.berth_available_at.astimezone(timezone.utc)
    if target <= now:
        return JitResult(status="infeasible", reason="target_time_elapsed", target_eta=target, **base)
    navigation = estimate_navigation(data, now)
    if navigation.status != "available":
        return JitResult(status=navigation.status, reason=navigation.reason, **base)
    try:
        loss = navigation.loss
        speed_factor = 1 - loss
        remaining = navigation.remaining_nm
        current_hours = navigation.remaining_hours
        eta = navigation.eta
        target_hours = (target - now).total_seconds() / 3600
        recommended = (remaining / target_hours - data.current_along_track_kn) / speed_factor
        if not isfinite(recommended):
            raise OverflowError
        if not data.min_speed_kn <= recommended <= data.max_speed_kn:
            return JitResult(
                status="infeasible",
                reason="required_speed_outside_limits",
                target_eta=target,
                eta=eta,
                weather_speed_loss_fraction=loss,
                distance_remaining_nm=remaining,
                **base,
            )
        current_wait = max(0.0, (target - eta).total_seconds() / 3600)
        current_rate = (
            data.fuel_reference_t_per_hour * (data.current_speed_kn / data.fuel_reference_speed_kn) ** 3
        )
        recommended_rate = data.fuel_reference_t_per_hour * (recommended / data.fuel_reference_speed_kn) ** 3
        current_fuel = current_rate * current_hours + data.anchorage_fuel_t_per_hour * current_wait
        recommended_fuel = recommended_rate * target_hours
        saved = current_fuel - recommended_fuel
        co2_saved = saved * data.co2_t_per_fuel_t
        if not all(isfinite(value) for value in (current_fuel, recommended_fuel, saved, co2_saved)):
            raise OverflowError
    except (OverflowError, ZeroDivisionError):
        return JitResult(status="unavailable", reason="calculation_out_of_range", **base)
    return JitResult(
        status="available",
        computed_at=now,
        inputs=data,
        eta=eta,
        target_eta=target,
        weather_speed_loss_fraction=loss,
        distance_remaining_nm=remaining,
        recommended_speed_kn=recommended,
        current_wait_hours=current_wait,
        recommended_wait_hours=0,
        current_fuel_t=current_fuel,
        recommended_fuel_t=recommended_fuel,
        fuel_saved_t=saved,
        co2_saved_t=co2_saved,
    )
