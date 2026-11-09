"""Build a simulated alert list without assigning operational severity."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


class AlertCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    event_id: str = Field(min_length=1)
    ship_id: str = Field(min_length=1)
    score: int | None = Field(ge=0, le=100)
    track_anomaly: bool | None
    severity: Literal["critical", "high", "medium", "low"]
    reason_codes: list[str] = Field(min_length=1)
    occurred_at: AwareDatetime = Field(strict=False)
    observed_at: AwareDatetime = Field(strict=False)
    received_at: AwareDatetime = Field(strict=False)

    @field_validator("occurred_at", "observed_at", "received_at", mode="before")
    @classmethod
    def timestamp_is_text_or_datetime(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        return value

    @field_validator("occurred_at", "observed_at", "received_at")
    @classmethod
    def normalize_timestamp(cls, value):
        return value.astimezone(timezone.utc)

    @field_validator("event_id", "ship_id")
    @classmethod
    def identifier_is_trimmed(cls, value):
        if not value.strip() or value != value.strip():
            raise ValueError("identifier must be nonempty and trimmed")
        return value

    @field_validator("reason_codes")
    @classmethod
    def validate_reasons(cls, value):
        if any(not reason.strip() or reason != reason.strip() for reason in value):
            raise ValueError("reason codes must be nonempty and trimmed")
        return value

    @model_validator(mode="after")
    def ordered_times(self):
        if self.observed_at > self.received_at:
            raise ValueError("observed_at must not be after received_at")
        return self


class AlertsInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    candidates: list[AlertCandidate] = Field(max_length=5000)

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [item.event_id for item in self.candidates]
        if len(ids) != len(set(ids)):
            raise ValueError("event_id must be unique")
        return self


class AlertItem(BaseModel):
    candidate: AlertCandidate
    marker_shape: Literal["red_diamond"] = "red_diamond"


class AlertsResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    status: Literal["available", "unavailable"]
    reason: str | None = None
    computed_at: datetime
    inputs: AlertsInput
    attention: list[AlertItem] = Field(default_factory=list)
    unresolved: list[AlertCandidate] = Field(default_factory=list)


def build_alerts(data: AlertsInput, now: datetime) -> AlertsResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "inputs": data}
    if any(item.received_at > now or item.occurred_at > now for item in data.candidates):
        return AlertsResult(status="unavailable", reason="input_time_in_future", **base)
    attention = []
    unresolved = []
    for item in data.candidates:
        flagged = (item.score is not None and item.score < 40) or item.track_anomaly is True
        if flagged:
            attention.append(AlertItem(candidate=item))
        elif item.score is None or item.track_anomaly is None:
            unresolved.append(item)

    def key(item):
        return (SEVERITY_ORDER[item.severity], item.occurred_at, item.event_id)

    attention.sort(key=lambda item: key(item.candidate))
    unresolved.sort(key=key)
    return AlertsResult(status="available", attention=attention, unresolved=unresolved, **base)
