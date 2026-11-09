"""Aggregate explicitly supplied simulation snapshots for operational cards."""

from datetime import datetime, timedelta, timezone
from math import isfinite
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

KST = timezone(timedelta(hours=9))
Finite = Annotated[float, Field(allow_inf_nan=False)]


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    @field_validator("*", mode="before")
    @classmethod
    def reject_whitespace_identifiers(cls, value, info):
        if info.field_name in {"ship_id", "recommendation_id", "event_id"}:
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise ValueError("identifier must be nonempty and trimmed")
        if info.field_name.endswith("_at") and value is not None and not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        return value

    @field_validator("*", mode="after")
    @classmethod
    def normalize_timestamp(cls, value):
        return value.astimezone(timezone.utc) if isinstance(value, datetime) else value


class VesselSnapshot(StrictInput):
    ship_id: str
    state: Literal["approaching", "anchored", "other"]
    anchored_at: AwareDatetime | None = Field(default=None, strict=False)
    requires_attention: bool

    @model_validator(mode="after")
    def check_anchor_state(self):
        if self.state != "anchored" and self.anchored_at is not None:
            raise ValueError("anchored_at is only valid for anchored ships")
        return self


class RecommendationSnapshot(StrictInput):
    recommendation_id: str
    status: Literal["draft", "approved", "pending", "accepted", "rejected"]
    sent_at: AwareDatetime | None = Field(default=None, strict=False)

    @model_validator(mode="after")
    def check_sent_state(self):
        if (self.status in {"draft", "approved"}) != (self.sent_at is None):
            raise ValueError("draft and approved must be unsent; other statuses must be sent")
        return self


class EstimatedSaving(StrictInput):
    event_id: str
    occurred_at: AwareDatetime = Field(strict=False)
    fuel_saved_t: Finite
    co2_saved_t: Finite


class KpiInput(StrictInput):
    observed_at: AwareDatetime = Field(strict=False)
    received_at: AwareDatetime = Field(strict=False)
    vessels: list[VesselSnapshot]
    recommendations: list[RecommendationSnapshot]
    savings_complete: bool
    estimated_savings: list[EstimatedSaving]

    @model_validator(mode="after")
    def validate_snapshot(self):
        if self.observed_at > self.received_at:
            raise ValueError("observed_at must not be after received_at")
        for objects, key in (
            (self.vessels, "ship_id"),
            (self.recommendations, "recommendation_id"),
            (self.estimated_savings, "event_id"),
        ):
            ids = [getattr(obj, key) for obj in objects]
            if len(ids) != len(set(ids)):
                raise ValueError(f"duplicate {key}")
        return self


class KpiResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["example_estimate"] = "example_estimate"
    status: Literal["available", "unavailable"]
    reason: str | None = None
    computed_at: datetime
    inputs: KpiInput
    refresh_interval_seconds: Literal[300] = 300
    day_timezone: Literal["Asia/Seoul"] = "Asia/Seoul"
    approaching_count: int | None = None
    anchored_count: int | None = None
    average_anchored_wait_hours: float | None = None
    attention_count: int | None = None
    sent_count: int | None = None
    accepted_count: int | None = None
    acceptance_percent: float | None = None
    estimated_fuel_saved_today_t: float | None = None
    estimated_co2_saved_today_t: float | None = None


def calculate_kpis(data: KpiInput, now: datetime) -> KpiResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "inputs": data}
    event_times = [data.received_at]
    event_times.extend(item.anchored_at for item in data.vessels if item.anchored_at is not None)
    event_times.extend(item.sent_at for item in data.recommendations if item.sent_at is not None)
    event_times.extend(item.occurred_at for item in data.estimated_savings)
    if any(timestamp > now for timestamp in event_times):
        return KpiResult(status="unavailable", reason="input_time_in_future", **base)
    anchored = [vessel for vessel in data.vessels if vessel.state == "anchored"]
    wait = None
    if anchored and all(vessel.anchored_at is not None for vessel in anchored):
        wait = sum((now - vessel.anchored_at).total_seconds() / 3600 for vessel in anchored) / len(anchored)
    sent = [item for item in data.recommendations if item.status not in {"draft", "approved"}]
    accepted = sum(item.status == "accepted" for item in sent)
    today = now.astimezone(KST).date()
    savings = [item for item in data.estimated_savings if item.occurred_at.astimezone(KST).date() == today]
    fuel_sum = sum(item.fuel_saved_t for item in savings) if data.savings_complete else None
    co2_sum = sum(item.co2_saved_t for item in savings) if data.savings_complete else None
    if fuel_sum is not None and (not isfinite(fuel_sum) or not isfinite(co2_sum)):
        return KpiResult(status="unavailable", reason="calculation_out_of_range", **base)
    return KpiResult(
        status="available",
        **base,
        approaching_count=sum(item.state == "approaching" for item in data.vessels),
        anchored_count=len(anchored),
        average_anchored_wait_hours=wait,
        attention_count=sum(item.requires_attention for item in data.vessels),
        sent_count=len(sent),
        accepted_count=accepted,
        acceptance_percent=(accepted / len(sent) * 100) if sent else None,
        estimated_fuel_saved_today_t=fuel_sum,
        estimated_co2_saved_today_t=co2_sum,
    )
