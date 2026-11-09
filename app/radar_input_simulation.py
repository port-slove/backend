"""Accept caller-supplied radar-like simulation objects without live collection."""

from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
Speed = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Direction = Annotated[float, Field(ge=0, le=360, allow_inf_nan=False)]


class RadarObject(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    sensor_id: str = Field(min_length=1)
    object_id: str = Field(min_length=1)
    observed_at: AwareDatetime = Field(strict=False)
    received_at: AwareDatetime = Field(strict=False)
    latitude_deg: Latitude | None
    longitude_deg: Longitude | None
    speed_kn: Speed | None
    course_deg: Direction | None

    @field_validator("sensor_id", "object_id")
    @classmethod
    def identifier_is_trimmed(cls, value):
        if not value.strip() or value != value.strip():
            raise ValueError("identifier must be nonempty and trimmed")
        return value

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
    def validate_snapshot(self):
        if self.observed_at > self.received_at:
            raise ValueError("observed_at must not be after received_at")
        if (self.latitude_deg is None) != (self.longitude_deg is None):
            raise ValueError("latitude and longitude must both be present or absent")
        return self


class RadarBatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    objects: list[RadarObject] = Field(max_length=5000)


class RadarItem(BaseModel):
    original_index: int
    object: RadarObject
    position_available: bool
    position_status: Literal["unverified", "unavailable"]
    ship_association: Literal["unknown"] = "unknown"


class RadarBatchResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    status: Literal["available", "unavailable"]
    reason: str | None = None
    computed_at: datetime
    inputs: RadarBatchInput
    objects: list[RadarItem] = Field(default_factory=list)


def ingest_radar_batch(data: RadarBatchInput, now: datetime) -> RadarBatchResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "inputs": data}
    if any(item.received_at > now for item in data.objects):
        return RadarBatchResult(status="unavailable", reason="received_in_future", **base)
    objects = [
        RadarItem(
            original_index=index,
            object=item,
            position_available=item.latitude_deg is not None,
            position_status="unverified" if item.latitude_deg is not None else "unavailable",
        )
        for index, item in enumerate(data.objects)
    ]
    return RadarBatchResult(status="available", objects=objects, **base)
