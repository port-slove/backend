"""Uncalibrated, explicitly simulated cargo completion estimates."""

from datetime import datetime, timedelta, timezone
from math import exp, isfinite, log
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class CargoInputBase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    @field_validator("*", mode="before")
    @classmethod
    def validate_input_types(cls, value, info):
        if info.field_name.endswith("_at") and value is not None and not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        if info.field_name in {"history_id", "ship_id", "ship_type", "berth_id", "cargo_type"}:
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise ValueError("identifier must be nonempty and trimmed")
        return value

    @field_validator("*", mode="after")
    @classmethod
    def normalize_timestamp(cls, value):
        return value.astimezone(timezone.utc) if isinstance(value, datetime) else value


class CargoHistory(CargoInputBase):
    history_id: str
    ship_id: str
    ship_type: str
    berth_id: str
    cargo_type: str
    ship_length_m: Positive
    draft_m: Positive
    handled_t: Positive
    handling_hours: Positive
    completed_at: AwareDatetime = Field(strict=False)


class CargoPredictionInput(CargoInputBase):
    ship_id: str
    ship_type: str
    berth_id: str
    cargo_type: str
    ship_length_m: Positive
    draft_m: Positive
    total_cargo_t: Positive
    handled_t: NonNegative
    started_at: AwareDatetime = Field(strict=False)
    observed_at: AwareDatetime = Field(strict=False)
    received_at: AwareDatetime = Field(strict=False)
    scheduled_completion_at: AwareDatetime | None = Field(default=None, strict=False)
    history: list[CargoHistory] = Field(max_length=5000)

    @model_validator(mode="after")
    def validate_input(self):
        if self.handled_t > self.total_cargo_t:
            raise ValueError("handled cargo must not exceed total cargo")
        if self.started_at > self.observed_at or self.observed_at > self.received_at:
            raise ValueError("started_at, observed_at and received_at must be ordered")
        if self.handled_t > 0 and self.started_at == self.observed_at:
            raise ValueError("positive progress requires elapsed handling time")
        ids = [record.history_id for record in self.history]
        if len(ids) != len(set(ids)):
            raise ValueError("history IDs must be unique")
        if any(record.completed_at > self.observed_at for record in self.history):
            raise ValueError("history must be complete at the observation time")
        return self


class CargoPredictionResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["uncalibrated_example_estimate"] = "uncalibrated_example_estimate"
    model_version: Literal["example-cargo-v1"] = "example-cargo-v1"
    status: Literal["available", "completed", "unavailable"]
    reason: str | None = None
    computed_at: datetime
    inputs: CargoPredictionInput
    compatible_history_count: int | None = None
    effective_sample_size: float | None = None
    historical_weighted_median_t_per_hour: float | None = None
    observed_average_t_per_hour: float | None = None
    estimated_rate_t_per_hour: float | None = None
    remaining_cargo_t: float | None = None
    estimated_completion_at: datetime | None = None
    delayed_against_schedule: bool | None = None
    delay_hours: float | None = None


def predict_cargo_completion(data: CargoPredictionInput, now: datetime) -> CargoPredictionResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "inputs": data}
    if data.received_at > now:
        return CargoPredictionResult(status="unavailable", reason="received_in_future", **base)
    remaining = data.total_cargo_t - data.handled_t
    if remaining == 0:
        return CargoPredictionResult(
            status="completed",
            reason="completion_time_unknown",
            remaining_cargo_t=0,
            **base,
        )
    compatible = [
        item
        for item in data.history
        if item.berth_id == data.berth_id
        and item.ship_type == data.ship_type
        and item.cargo_type == data.cargo_type
    ]
    if len(compatible) < 3:
        return CargoPredictionResult(
            status="unavailable",
            reason="insufficient_history",
            compatible_history_count=len(compatible),
            **base,
        )
    try:
        weighted = []
        for item in compatible:
            age_days = (data.observed_at - item.completed_at).total_seconds() / 86400
            log_weight = (
                -log(2) * age_days / 90
                - abs(log(item.ship_length_m) - log(data.ship_length_m))
                - abs(log(item.draft_m) - log(data.draft_m))
                + (log(2) if item.ship_id == data.ship_id else 0)
            )
            rate = item.handled_t / item.handling_hours
            if not isfinite(rate) or rate <= 0:
                raise OverflowError
            weighted.append((rate, log_weight))
        max_log = max(weight for _, weight in weighted)
        values = sorted((rate, exp(weight - max_log)) for rate, weight in weighted)
        total_weight = sum(weight for _, weight in values)
        effective = total_weight**2 / sum(weight**2 for _, weight in values)
        if effective < 2:
            return CargoPredictionResult(
                status="unavailable",
                reason="insufficient_effective_history",
                compatible_history_count=len(compatible),
                effective_sample_size=effective,
                **base,
            )
        cumulative = 0.0
        historical_rate = values[-1][0]
        for rate, weight in values:
            cumulative += weight
            if cumulative >= total_weight / 2:
                historical_rate = rate
                break
        elapsed_hours = (data.observed_at - data.started_at).total_seconds() / 3600
        current_rate = data.handled_t / elapsed_hours if data.handled_t > 0 else None
        progress = data.handled_t / data.total_cargo_t
        rate = (
            historical_rate
            if current_rate is None
            else progress * current_rate + (1 - progress) * historical_rate
        )
        if not isfinite(rate) or rate <= 0:
            raise OverflowError
        completion = data.observed_at + timedelta(hours=remaining / rate)
        if completion <= now:
            return CargoPredictionResult(status="unavailable", reason="observation_outdated", **base)
        schedule = data.scheduled_completion_at
        delay = max(0.0, (completion - schedule).total_seconds() / 3600) if schedule is not None else None
    except (ArithmeticError, OverflowError, ValueError):
        return CargoPredictionResult(status="unavailable", reason="calculation_out_of_range", **base)
    return CargoPredictionResult(
        status="available",
        compatible_history_count=len(compatible),
        effective_sample_size=effective,
        historical_weighted_median_t_per_hour=historical_rate,
        observed_average_t_per_hour=current_rate,
        estimated_rate_t_per_hour=rate,
        remaining_cargo_t=remaining,
        estimated_completion_at=completion,
        delayed_against_schedule=(completion > schedule) if schedule is not None else None,
        delay_hours=delay,
        **base,
    )
