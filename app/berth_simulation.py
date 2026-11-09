"""Single-vessel berth recommendations over explicitly simulated inputs."""

from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class BerthCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    berth_id: str = Field(min_length=1)
    available_at: AwareDatetime = Field(strict=False)
    max_length_m: Positive
    max_draft_m: Positive
    allowed_ship_types: list[str] = Field(min_length=1)

    @field_validator("available_at", mode="before")
    @classmethod
    def validate_timestamp_type(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        return value

    @field_validator("available_at")
    @classmethod
    def normalize_available_at(cls, value):
        return value.astimezone(timezone.utc)

    @field_validator("berth_id")
    @classmethod
    def validate_identifier(cls, value):
        if value != value.strip() or not value:
            raise ValueError("berth_id must be nonempty and trimmed")
        return value

    @field_validator("allowed_ship_types")
    @classmethod
    def validate_types(cls, value):
        if any(not name or name != name.strip() for name in value):
            raise ValueError("ship types must be nonempty and trimmed")
        return value


class BerthInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    ship_id: str = Field(min_length=1)
    ship_type: str = Field(min_length=1)
    length_m: Positive
    draft_m: Positive
    position_status: Literal["verified", "unverified", "invalid"]
    observed_at: AwareDatetime = Field(strict=False)
    received_at: AwareDatetime = Field(strict=False)
    eta: AwareDatetime = Field(strict=False)
    candidates: list[BerthCandidate]

    @field_validator("observed_at", "received_at", "eta", mode="before")
    @classmethod
    def validate_timestamp_type(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        return value

    @field_validator("observed_at", "received_at", "eta")
    @classmethod
    def normalize_timestamp(cls, value):
        return value.astimezone(timezone.utc)

    @field_validator("ship_id", "ship_type")
    @classmethod
    def validate_identifier(cls, value):
        if value != value.strip() or not value:
            raise ValueError("identifier must be nonempty and trimmed")
        return value

    @model_validator(mode="after")
    def unique_berths(self):
        if self.observed_at > self.received_at:
            raise ValueError("observed_at must not be after received_at")
        ids = [candidate.berth_id for candidate in self.candidates]
        if len(ids) != len(set(ids)):
            raise ValueError("berth_id must be unique")
        return self


class BerthOption(BaseModel):
    berth_id: str
    compatible: bool
    reason_codes: list[str]
    waiting_hours: float | None = None
    target_eta: datetime | None = None


class BerthResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["example_estimate"] = "example_estimate"
    model_version: Literal["example-berth-v1"] = "example-berth-v1"
    status: Literal["held", "unavailable", "available"]
    reason: str | None = None
    computed_at: datetime
    inputs: BerthInput
    options: list[BerthOption] = Field(default_factory=list)
    recommended_berth_id: str | None = None
    target_eta: datetime | None = None
    waiting_hours: float | None = None


def recommend_berth(data: BerthInput, now: datetime) -> BerthResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "inputs": data}
    if data.received_at > now:
        return BerthResult(status="unavailable", reason="received_in_future", **base)
    if data.position_status != "verified":
        return BerthResult(status="held", reason="position_not_verified", **base)
    eta = data.eta.astimezone(timezone.utc)
    if eta < now:
        return BerthResult(status="unavailable", reason="eta_in_past", **base)
    options = []
    for candidate in data.candidates:
        reasons = []
        if data.ship_type not in candidate.allowed_ship_types:
            reasons.append("ship_type_incompatible")
        if data.length_m > candidate.max_length_m:
            reasons.append("length_exceeds_limit")
        if data.draft_m > candidate.max_draft_m:
            reasons.append("draft_exceeds_limit")
        if reasons:
            options.append(BerthOption(berth_id=candidate.berth_id, compatible=False, reason_codes=reasons))
            continue
        target = max(eta, candidate.available_at.astimezone(timezone.utc))
        options.append(
            BerthOption(
                berth_id=candidate.berth_id,
                compatible=True,
                reason_codes=[],
                target_eta=target,
                waiting_hours=(target - eta).total_seconds() / 3600,
            )
        )
    compatible = [option for option in options if option.compatible]
    if not compatible:
        return BerthResult(status="unavailable", reason="no_compatible_berth", options=options, **base)
    best = min(compatible, key=lambda option: (option.waiting_hours, option.berth_id))
    return BerthResult(
        status="available",
        options=options,
        recommended_berth_id=best.berth_id,
        target_eta=best.target_eta,
        waiting_hours=best.waiting_hours,
        **base,
    )
