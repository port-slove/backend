"""Example evidence-based AIS score for simulation, not position verification."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator


class ReliabilityInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    ship_id: str = Field(min_length=1)
    observed_at: AwareDatetime = Field(strict=False)
    received_at: AwareDatetime = Field(strict=False)
    coordinate_valid: bool
    provider_valid: bool
    position_jump: bool | None
    speed_anomaly: bool | None
    radar_match: bool | None

    @field_validator("observed_at", "received_at", mode="before")
    @classmethod
    def validate_timestamp_type(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        return value

    @field_validator("observed_at", "received_at")
    @classmethod
    def normalize_timestamp(cls, value):
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_order(self):
        if self.observed_at > self.received_at:
            raise ValueError("observed_at must not be after received_at")
        return self


class Deduction(BaseModel):
    reason: str
    points: int


class ReliabilityResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["example_estimate"] = "example_estimate"
    model_version: Literal["example-reliability-v2"] = "example-reliability-v2"
    status: Literal["available", "unavailable"]
    reason: str | None = None
    computed_at: datetime
    inputs: ReliabilityInput
    score: int | None = None
    deductions: list[Deduction] = Field(default_factory=list)
    alert: bool | None = None
    position_status: Literal["unverified"] = "unverified"
    recommendation_status: Literal["held"] = "held"
    berth_assignment_status: Literal["held"] = "held"


def score_reliability(data: ReliabilityInput, now: datetime) -> ReliabilityResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    if data.received_at > now:
        return ReliabilityResult(
            status="unavailable", reason="received_in_future", computed_at=now, inputs=data
        )
    if data.position_jump is None or data.speed_anomaly is None:
        return ReliabilityResult(
            status="unavailable", reason="insufficient_evidence", computed_at=now, inputs=data
        )
    evidence = (
        (not data.coordinate_valid, "invalid_coordinate", 60),
        (not data.provider_valid, "provider_invalid", 40),
        (data.position_jump, "position_jump", 35),
        (data.speed_anomaly, "speed_anomaly", 25),
        (data.radar_match is False, "radar_mismatch", 40),
    )
    deductions = [Deduction(reason=reason, points=points) for applies, reason, points in evidence if applies]
    score = max(0, 100 - sum(item.points for item in deductions))
    return ReliabilityResult(
        status="available",
        computed_at=now,
        inputs=data,
        score=score,
        deductions=deductions,
        alert=score < 40 or data.position_jump,
    )
