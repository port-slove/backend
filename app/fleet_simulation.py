"""Deterministic generated timing for caller-provided, geographically unverified routes."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
from math import ceil, isfinite
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.track_simulation import TrackPoint, interpolation_upper_bound_nm

Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class RoutePoint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    latitude_deg: Latitude
    longitude_deg: Longitude
    port_id: str | None = None

    @field_validator("port_id")
    @classmethod
    def port_is_trimmed(cls, value):
        if value is not None and (not value.strip() or value != value.strip()):
            raise ValueError("port_id must be nonempty and trimmed")
        return value


class FleetShip(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    ship_id: str = Field(min_length=1)
    departure_port_id: str = Field(min_length=1)
    via_port_ids: list[str] = Field(max_length=20)
    destination_port_id: str = Field(min_length=1)
    started_at: AwareDatetime = Field(strict=False)
    min_speed_kn: Positive
    max_speed_kn: Positive
    route: list[RoutePoint] = Field(min_length=2, max_length=100)

    @field_validator("ship_id", "departure_port_id", "destination_port_id")
    @classmethod
    def identifier_is_trimmed(cls, value):
        if not value.strip() or value != value.strip():
            raise ValueError("identifier must be nonempty and trimmed")
        return value

    @field_validator("started_at", mode="before")
    @classmethod
    def timestamp_is_text_or_datetime(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        return value

    @field_validator("started_at")
    @classmethod
    def normalize_timestamp(cls, value):
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_route(self):
        if self.min_speed_kn > self.max_speed_kn:
            raise ValueError("min_speed_kn must not exceed max_speed_kn")
        ports = [point.port_id for point in self.route if point.port_id is not None]
        if ports != [self.departure_port_id, *self.via_port_ids, self.destination_port_id]:
            raise ValueError("route port order must match the fixed route")
        if (
            self.route[0].port_id != self.departure_port_id
            or self.route[-1].port_id != self.destination_port_id
        ):
            raise ValueError("route must start and finish at the selected ports")
        for left, right in zip(self.route, self.route[1:]):
            if (left.latitude_deg, left.longitude_deg) == (right.latitude_deg, right.longitude_deg):
                raise ValueError("successive route points must differ")
        return self


class FleetInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    seed: int = Field(ge=-(2**63), le=2**63 - 1)
    ships: list[FleetShip] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique_ships(self):
        ids = [ship.ship_id for ship in self.ships]
        if len(ids) != len(set(ids)):
            raise ValueError("ship IDs must be unique")
        return self


class GeneratedShip(BaseModel):
    ship_id: str
    departure_port_id: str
    via_port_ids: list[str]
    destination_port_id: str
    speed_kn: float
    waypoints: list[TrackPoint]
    geography_status: Literal["unverified"] = "unverified"
    position_status: Literal["unverified"] = "unverified"
    recommendation_status: Literal["held"] = "held"


class FleetResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["unverified_example_scenario"] = "unverified_example_scenario"
    model_version: Literal["example-fleet-v1"] = "example-fleet-v1"
    status: Literal["available", "unavailable"]
    reason: str | None = None
    computed_at: datetime
    inputs: FleetInput
    ships: list[GeneratedShip] = Field(default_factory=list)


def generate_fleet(data: FleetInput, now: datetime) -> FleetResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "inputs": data}
    generated = []
    try:
        for ship in sorted(data.ships, key=lambda item: item.ship_id):
            key = f"{data.seed}:{ship.ship_id}".encode("utf-8")
            fraction = int.from_bytes(sha256(key).digest()[:8], "big") / (2**64 - 1)
            speed = ship.min_speed_kn + fraction * (ship.max_speed_kn - ship.min_speed_kn)
            if not isfinite(speed) or speed <= 0:
                raise OverflowError
            current = ship.started_at
            points = [TrackPoint(at=current, **ship.route[0].model_dump())]
            for point in ship.route[1:]:
                target = TrackPoint(at=current, **point.model_dump())
                distance = interpolation_upper_bound_nm(points[-1], target)
                duration_us = distance / speed * 3_600_000_000
                if not isfinite(duration_us):
                    raise OverflowError
                if duration_us < 1:
                    return FleetResult(status="unavailable", reason="route_time_below_resolution", **base)
                elapsed = timedelta(microseconds=ceil(duration_us) + 1)
                current += elapsed
                points.append(TrackPoint(at=current, **point.model_dump()))
            generated.append(
                GeneratedShip(
                    ship_id=ship.ship_id,
                    departure_port_id=ship.departure_port_id,
                    via_port_ids=ship.via_port_ids,
                    destination_port_id=ship.destination_port_id,
                    speed_kn=speed,
                    waypoints=points,
                )
            )
    except (ArithmeticError, ValueError):
        return FleetResult(status="unavailable", reason="calculation_out_of_range", **base)
    return FleetResult(status="available", ships=generated, **base)
