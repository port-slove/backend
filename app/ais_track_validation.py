"""Simulation-only AIS sample comparison; original observations are retained."""

from datetime import datetime, timezone
from math import asin, cos, radians, sin, sqrt
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

Finite = Annotated[float, Field(allow_inf_nan=False)]
Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
ReportedSpeed = Annotated[float, Field(ge=0, le=102.3, allow_inf_nan=False)]
EARTH_RADIUS_NM = 3440.065


class AisSample(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    observed_at: AwareDatetime = Field(strict=False)
    received_at: AwareDatetime = Field(strict=False)
    latitude_deg: Finite
    longitude_deg: Finite
    provider_valid: bool
    sog_kn: ReportedSpeed | None = None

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


class AisTrackInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    ship_id: str = Field(min_length=1)
    max_speed_kn: Positive
    samples: list[AisSample] = Field(min_length=1, max_length=5000)

    @field_validator("ship_id")
    @classmethod
    def ship_is_trimmed(cls, value):
        if not value.strip() or value != value.strip():
            raise ValueError("ship_id must be nonempty and trimmed")
        return value


class SampleCheck(BaseModel):
    sample_index: int
    reason_codes: list[str]
    speed_from_previous_kn: float | None = None
    anomaly: bool


class AisTrackResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["example_estimate"] = "example_estimate"
    model_version: Literal["example-ais-track-v1"] = "example-ais-track-v1"
    status: Literal["available", "unavailable"]
    reason: str | None = None
    computed_at: datetime
    inputs: AisTrackInput
    checks: list[SampleCheck] = Field(default_factory=list)
    has_anomaly: bool | None = None
    position_status: Literal["unverified"] = "unverified"
    recommendation_status: Literal["held"] = "held"
    berth_assignment_status: Literal["held"] = "held"


def valid_coordinates(sample: AisSample) -> bool:
    return -90 <= sample.latitude_deg <= 90 and -180 <= sample.longitude_deg <= 180


def distance_nm(a: AisSample, b: AisSample) -> float:
    lat1, lat2 = radians(a.latitude_deg), radians(b.latitude_deg)
    dlat = lat2 - lat1
    dlon = radians(b.longitude_deg - a.longitude_deg)
    h = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_NM * asin(sqrt(min(1, max(0, h))))


def validate_ais_track(data: AisTrackInput, now: datetime) -> AisTrackResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "inputs": data}
    if any(sample.received_at > now for sample in data.samples):
        return AisTrackResult(status="unavailable", reason="received_in_future", **base)
    checks = []
    for index, sample in enumerate(data.samples):
        reasons = []
        speed = None
        if sample.latitude_deg == 91 or sample.longitude_deg == 181:
            reasons.append("position_unavailable")
        if (not -90 <= sample.latitude_deg <= 90 and sample.latitude_deg != 91) or (
            not -180 <= sample.longitude_deg <= 180 and sample.longitude_deg != 181
        ):
            reasons.append("position_out_of_range")
        if not sample.provider_valid:
            reasons.append("provider_marked_invalid")
        if sample.provider_valid and sample.sog_kn is not None and sample.sog_kn != 102.3:
            if sample.sog_kn > data.max_speed_kn:
                reasons.append("reported_speed_exceeds_limit")
        if index:
            previous = data.samples[index - 1]
            if sample.received_at < previous.received_at:
                reasons.append("receipt_out_of_order")
            seconds = (sample.observed_at - previous.observed_at).total_seconds()
            if seconds < 0:
                reasons.append("timestamp_out_of_order")
            elif seconds == 0:
                if (
                    sample.latitude_deg == previous.latitude_deg
                    and sample.longitude_deg == previous.longitude_deg
                    and sample.provider_valid == previous.provider_valid
                    and sample.sog_kn == previous.sog_kn
                ):
                    reasons.append("duplicate_observation")
                else:
                    reasons.append("conflicting_same_time")
            elif (
                valid_coordinates(previous)
                and valid_coordinates(sample)
                and previous.provider_valid
                and sample.provider_valid
            ):
                speed = distance_nm(previous, sample) / (seconds / 3600)
                if speed > data.max_speed_kn:
                    reasons.append("minimum_speed_exceeds_limit")
        checks.append(
            SampleCheck(
                sample_index=index,
                reason_codes=reasons,
                speed_from_previous_kn=speed,
                anomaly=any(reason != "duplicate_observation" for reason in reasons),
            )
        )
    return AisTrackResult(
        status="available", checks=checks, has_anomaly=any(c.anomaly for c in checks), **base
    )
