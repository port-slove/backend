"""Query caller-provided vessel details and historical simulation observations."""

from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.ais_track_validation import AisSample, valid_coordinates

Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class SimulatedVesselDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    ship_id: str = Field(min_length=1)
    ship_type: str = Field(min_length=1)
    length_m: Positive
    draft_m: Positive
    mmsi: int | None = Field(default=None, ge=1, le=999999999)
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

    @field_validator("ship_id", "ship_type")
    @classmethod
    def identifier_is_trimmed(cls, value):
        if not value.strip() or value != value.strip():
            raise ValueError("identifier must be nonempty and trimmed")
        return value

    @model_validator(mode="after")
    def ordered_times(self):
        if self.observed_at > self.received_at:
            raise ValueError("observed_at must not be after received_at")
        return self


class VesselHistoryInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    details: SimulatedVesselDetails
    starts_at: AwareDatetime = Field(strict=False)
    ends_at: AwareDatetime = Field(strict=False)
    observations: list[AisSample] = Field(max_length=5000)

    @field_validator("starts_at", "ends_at", mode="before")
    @classmethod
    def timestamp_is_text_or_datetime(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        return value

    @field_validator("starts_at", "ends_at")
    @classmethod
    def normalize_timestamp(cls, value):
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def ordered_window(self):
        if self.starts_at > self.ends_at:
            raise ValueError("starts_at must not be after ends_at")
        return self


class HistoricalObservation(BaseModel):
    original_index: int
    sample: AisSample
    position_status: Literal["unverified", "invalid"]
    position_available: bool


class VesselHistoryResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    status: Literal["available", "unavailable"]
    reason: str | None = None
    computed_at: datetime
    inputs: VesselHistoryInput
    observations: list[HistoricalObservation] = Field(default_factory=list)
    recommendation_status: Literal["held"] = "held"
    berth_assignment_status: Literal["held"] = "held"


def query_vessel_history(data: VesselHistoryInput, now: datetime) -> VesselHistoryResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "inputs": data}
    if data.details.received_at > now or any(sample.received_at > now for sample in data.observations):
        return VesselHistoryResult(status="unavailable", reason="received_in_future", **base)
    if data.starts_at < now - timedelta(hours=2) or data.ends_at > now:
        return VesselHistoryResult(status="unavailable", reason="outside_replay_horizon", **base)
    selected = [
        (index, sample)
        for index, sample in enumerate(data.observations)
        if data.starts_at <= sample.observed_at <= data.ends_at
    ]
    selected.sort(key=lambda item: (item[1].observed_at, item[0]))
    observations = [
        HistoricalObservation(
            original_index=index,
            sample=sample,
            position_status="unverified"
            if valid_coordinates(sample) and sample.provider_valid
            else "invalid",
            position_available=valid_coordinates(sample) and sample.provider_valid,
        )
        for index, sample in selected
    ]
    return VesselHistoryResult(status="available", observations=observations, **base)
