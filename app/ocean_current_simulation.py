"""Project a supplied simulated current vector onto a supplied course."""

from datetime import datetime, timezone
from math import cos, isfinite, radians
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Direction = Annotated[float, Field(ge=0, le=360, allow_inf_nan=False)]


class CurrentInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    station_id: str = Field(min_length=1)
    observed_at: AwareDatetime = Field(strict=False)
    received_at: AwareDatetime = Field(strict=False)
    speed_mps: NonNegative | None
    direction_deg: Direction | None
    direction_convention: Literal["towards"]
    course_deg: Direction | None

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

    @field_validator("station_id")
    @classmethod
    def station_is_trimmed(cls, value):
        if not value.strip() or value != value.strip():
            raise ValueError("station_id must be nonempty and trimmed")
        return value

    @model_validator(mode="after")
    def ordered_times(self):
        if self.observed_at > self.received_at:
            raise ValueError("observed_at must not be after received_at")
        return self


class CurrentResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["example_estimate"] = "example_estimate"
    model_version: Literal["example-current-v1"] = "example-current-v1"
    status: Literal["available", "unavailable"]
    reason: str | None = None
    computed_at: datetime
    inputs: CurrentInput
    current_along_track_kn: float | None = None


def project_current(data: CurrentInput, now: datetime) -> CurrentResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "inputs": data}
    if data.received_at > now:
        return CurrentResult(status="unavailable", reason="received_in_future", **base)
    if data.speed_mps is None or data.direction_deg is None or data.course_deg is None:
        return CurrentResult(status="unavailable", reason="insufficient_input", **base)
    component = data.speed_mps * (3600 / 1852) * cos(radians(data.direction_deg - data.course_deg))
    if not isfinite(component):
        return CurrentResult(status="unavailable", reason="calculation_out_of_range", **base)
    return CurrentResult(status="available", current_along_track_kn=component, **base)
