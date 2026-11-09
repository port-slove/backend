"""Prepare map display hints from caller-supplied simulated vessel snapshots."""

from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]


class MapVessel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    ship_id: str = Field(min_length=1)
    observed_at: AwareDatetime = Field(strict=False)
    received_at: AwareDatetime = Field(strict=False)
    latitude_deg: Latitude | None
    longitude_deg: Longitude | None
    position_status: Literal["verified", "unverified", "invalid"]
    navigation_state: Literal["sailing", "expected_waiting", "anchored"]
    reliability_score: int | None = Field(ge=0, le=100)
    track_anomaly: bool | None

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

    @field_validator("ship_id")
    @classmethod
    def ship_is_trimmed(cls, value):
        if not value.strip() or value != value.strip():
            raise ValueError("ship_id must be nonempty and trimmed")
        return value

    @model_validator(mode="after")
    def validate_snapshot(self):
        if self.observed_at > self.received_at:
            raise ValueError("observed_at must not be after received_at")
        if (self.latitude_deg is None) != (self.longitude_deg is None):
            raise ValueError("latitude and longitude must both be present or absent")
        return self


class VesselMapInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    vessels: list[MapVessel] = Field(max_length=5000)

    @model_validator(mode="after")
    def unique_ships(self):
        ids = [ship.ship_id for ship in self.vessels]
        if len(ids) != len(set(ids)):
            raise ValueError("ship_id must be unique")
        return self


class MapItem(BaseModel):
    vessel: MapVessel
    position_available: bool
    display_state: Literal["sailing", "expected_waiting", "anchored", "needs_verification"]
    alert_status: Literal["alert", "none", "unknown"]
    marker_hint: Literal["red_diamond"] | None


class VesselMapResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    status: Literal["available", "unavailable"]
    reason: str | None = None
    computed_at: datetime
    inputs: VesselMapInput
    vessels: list[MapItem] = Field(default_factory=list)


def build_vessel_map(data: VesselMapInput, now: datetime) -> VesselMapResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "inputs": data}
    if any(ship.received_at > now for ship in data.vessels):
        return VesselMapResult(status="unavailable", reason="received_in_future", **base)
    items = []
    for ship in data.vessels:
        flagged = (
            ship.reliability_score is not None and ship.reliability_score < 40
        ) or ship.track_anomaly is True
        unknown = ship.reliability_score is None or ship.track_anomaly is None
        status = "alert" if flagged else "unknown" if unknown else "none"
        items.append(
            MapItem(
                vessel=ship,
                position_available=ship.latitude_deg is not None,
                display_state=ship.navigation_state
                if ship.position_status == "verified"
                else "needs_verification",
                alert_status=status,
                marker_hint="red_diamond" if flagged else None,
            )
        )
    items.sort(key=lambda item: item.vessel.ship_id)
    return VesselMapResult(status="available", vessels=items, **base)
