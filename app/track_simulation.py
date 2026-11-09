"""Interpolate supplied simulation waypoints without claiming navigable geography."""

from datetime import datetime, timedelta, timezone
from math import hypot, radians
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
EARTH_RADIUS_NM = 3440.065


class TrackPoint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    at: AwareDatetime = Field(strict=False)
    latitude_deg: Latitude
    longitude_deg: Longitude
    port_id: str | None = None

    @field_validator("at", mode="before")
    @classmethod
    def timestamp_is_text_or_datetime(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        return value

    @field_validator("at")
    @classmethod
    def normalize_timestamp(cls, value):
        return value.astimezone(timezone.utc)

    @field_validator("port_id")
    @classmethod
    def port_is_trimmed(cls, value):
        if value is not None and (not value.strip() or value != value.strip()):
            raise ValueError("port_id must be nonempty and trimmed")
        return value


def interpolation_upper_bound_nm(left: TrackPoint, right: TrackPoint) -> float:
    """Conservative spherical upper bound for linear latitude/longitude interpolation."""
    dlat = radians(right.latitude_deg - left.latitude_deg)
    dlon = radians((right.longitude_deg - left.longitude_deg + 180) % 360 - 180)
    return EARTH_RADIUS_NM * hypot(dlat, dlon)


class TrackInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    ship_id: str = Field(min_length=1)
    departure_port_id: str = Field(min_length=1)
    via_port_ids: list[str] = Field(max_length=20)
    destination_port_id: str = Field(min_length=1)
    max_speed_kn: Positive
    observed_at: AwareDatetime = Field(strict=False)
    received_at: AwareDatetime = Field(strict=False)
    query_at: AwareDatetime = Field(strict=False)
    waypoints: list[TrackPoint] = Field(min_length=2, max_length=500)

    @field_validator("observed_at", "received_at", "query_at", mode="before")
    @classmethod
    def timestamp_is_text_or_datetime(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        return value

    @field_validator("observed_at", "received_at", "query_at")
    @classmethod
    def normalize_timestamp(cls, value):
        return value.astimezone(timezone.utc)

    @field_validator("ship_id", "departure_port_id", "destination_port_id")
    @classmethod
    def identifier_is_trimmed(cls, value):
        if not value.strip() or value != value.strip():
            raise ValueError("identifier must be nonempty and trimmed")
        return value

    @model_validator(mode="after")
    def validate_route(self):
        if self.observed_at > self.received_at:
            raise ValueError("observed_at must not be after received_at")
        ports = [point.port_id for point in self.waypoints if point.port_id is not None]
        if ports != [self.departure_port_id, *self.via_port_ids, self.destination_port_id]:
            raise ValueError("waypoint port order must match the fixed route")
        if (
            self.waypoints[0].port_id != self.departure_port_id
            or self.waypoints[-1].port_id != self.destination_port_id
        ):
            raise ValueError("route must start and finish at the selected ports")
        for left, right in zip(self.waypoints, self.waypoints[1:]):
            seconds = (right.at - left.at).total_seconds()
            if seconds <= 0:
                raise ValueError("waypoint times must strictly increase")
            if interpolation_upper_bound_nm(left, right) / (seconds / 3600) > self.max_speed_kn:
                raise ValueError("interpolation speed bound exceeds the simulated vessel limit")
        return self


class TrackResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    status: Literal["available", "unavailable"]
    reason: str | None = None
    geography_status: Literal["unverified"] = "unverified"
    position_status: Literal["unverified"] = "unverified"
    recommendation_status: Literal["held"] = "held"
    computed_at: datetime
    inputs: TrackInput
    latitude_deg: float | None = None
    longitude_deg: float | None = None
    position_kind: Literal["simulation_history", "simulation_prediction"] | None = None


def sample_track(data: TrackInput, now: datetime) -> TrackResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "inputs": data}
    if data.received_at > now:
        return TrackResult(status="unavailable", reason="received_in_future", **base)
    if not now - timedelta(hours=2) <= data.query_at <= now + timedelta(hours=6):
        return TrackResult(status="unavailable", reason="outside_view_horizon", **base)
    if not data.waypoints[0].at <= data.query_at <= data.waypoints[-1].at:
        return TrackResult(status="unavailable", reason="outside_supplied_route", **base)
    for left, right in zip(data.waypoints, data.waypoints[1:]):
        if left.at <= data.query_at <= right.at:
            fraction = (data.query_at - left.at).total_seconds() / (right.at - left.at).total_seconds()
            latitude = left.latitude_deg + (right.latitude_deg - left.latitude_deg) * fraction
            delta_lon = (right.longitude_deg - left.longitude_deg + 180) % 360 - 180
            longitude = (left.longitude_deg + delta_lon * fraction + 180) % 360 - 180
            return TrackResult(
                status="available",
                latitude_deg=latitude,
                longitude_deg=longitude,
                position_kind="simulation_history" if data.query_at < now else "simulation_prediction",
                **base,
            )
    return TrackResult(status="unavailable", reason="outside_supplied_route", **base)
