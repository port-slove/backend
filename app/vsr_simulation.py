"""Compare supplied simulation values without asserting an official VSR rule."""

from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class VsrInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    ship_id: str = Field(min_length=1)
    zone_id: str = Field(min_length=1)
    position_status: Literal["verified", "unverified", "invalid"]
    observed_at: AwareDatetime = Field(strict=False)
    received_at: AwareDatetime = Field(strict=False)
    inside_zone: bool
    speed_kn: NonNegative
    limit_kn: NonNegative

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


class VsrResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["example_estimate"] = "example_estimate"
    model_version: Literal["example-vsr-v1"] = "example-vsr-v1"
    status: Literal["held", "unavailable", "outside", "compliant", "exceeded"]
    reason: str | None = None
    computed_at: datetime
    inputs: VsrInput


def check_vsr(data: VsrInput, now: datetime) -> VsrResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "inputs": data}
    if data.received_at > now:
        return VsrResult(status="unavailable", reason="received_in_future", **base)
    if data.position_status != "verified":
        return VsrResult(status="held", reason="position_not_verified", **base)
    if not data.inside_zone:
        return VsrResult(status="outside", **base)
    return VsrResult(status="exceeded" if data.speed_kn > data.limit_kn else "compliant", **base)
