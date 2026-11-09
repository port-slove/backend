"""Exact small-instance total-wait scheduling for explicitly simulated vessels."""

from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.berth_simulation import BerthCandidate, Positive


class ArrivalVessel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    ship_id: str = Field(min_length=1)
    ship_type: str = Field(min_length=1)
    length_m: Positive
    draft_m: Positive
    position_status: Literal["verified", "unverified", "invalid"]
    eta: AwareDatetime = Field(strict=False)
    service_minutes: int = Field(ge=1, le=10080)

    @field_validator("ship_id", "ship_type")
    @classmethod
    def identifier_is_trimmed(cls, value):
        if not value.strip() or value != value.strip():
            raise ValueError("identifier must be nonempty and trimmed")
        return value

    @field_validator("eta", mode="before")
    @classmethod
    def timestamp_is_text_or_datetime(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        return value

    @field_validator("eta")
    @classmethod
    def normalize_timestamp(cls, value):
        return value.astimezone(timezone.utc)


class ArrivalOrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    observed_at: AwareDatetime = Field(strict=False)
    received_at: AwareDatetime = Field(strict=False)
    vessels: list[ArrivalVessel] = Field(min_length=1, max_length=6)
    berths: list[BerthCandidate] = Field(min_length=1, max_length=3)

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
        ship_ids = [vessel.ship_id for vessel in self.vessels]
        berth_ids = [berth.berth_id for berth in self.berths]
        if len(ship_ids) != len(set(ship_ids)) or len(berth_ids) != len(set(berth_ids)):
            raise ValueError("ship and berth identifiers must be unique")
        return self


class PlannedCall(BaseModel):
    ship_id: str
    berth_id: str
    eta: datetime
    starts_at: datetime
    ends_at: datetime
    wait_hours: float


class ArrivalOrderResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["example_plan"] = "example_plan"
    model_version: Literal["example-arrival-order-v1"] = "example-arrival-order-v1"
    status: Literal["available", "held", "unavailable", "infeasible"]
    reason: str | None = None
    computed_at: datetime
    inputs: ArrivalOrderInput
    held_ship_ids: list[str] = Field(default_factory=list)
    incompatible_ship_ids: list[str] = Field(default_factory=list)
    total_wait_hours: float | None = None
    calls: list[PlannedCall] = Field(default_factory=list)


def wait_us(start: datetime, eta: datetime) -> int:
    delta = start - eta
    return (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds


def optimize_arrival_order(data: ArrivalOrderInput, now: datetime) -> ArrivalOrderResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "inputs": data}
    if data.received_at > now:
        return ArrivalOrderResult(status="unavailable", reason="received_in_future", **base)
    held = sorted(ship.ship_id for ship in data.vessels if ship.position_status != "verified")
    if held:
        return ArrivalOrderResult(status="held", reason="position_not_verified", held_ship_ids=held, **base)
    if any(ship.eta < now for ship in data.vessels):
        return ArrivalOrderResult(status="unavailable", reason="eta_in_past", **base)
    ships = sorted(data.vessels, key=lambda ship: ship.ship_id)
    berths = sorted(data.berths, key=lambda berth: berth.berth_id)
    compatible = [
        [
            index
            for index, berth in enumerate(berths)
            if ship.ship_type in berth.allowed_ship_types
            and ship.length_m <= berth.max_length_m
            and ship.draft_m <= berth.max_draft_m
        ]
        for ship in ships
    ]
    incompatible = [ship.ship_id for ship, options in zip(ships, compatible) if not options]
    if incompatible:
        return ArrivalOrderResult(
            status="infeasible", reason="no_compatible_berth", incompatible_ship_ids=incompatible, **base
        )

    best_wait: int | None = None
    best_key: tuple | None = None
    best_calls: list[PlannedCall] = []
    free_at = [berth.available_at for berth in berths]

    def search(mask: int, total: int, calls: list[PlannedCall]) -> None:
        nonlocal best_wait, best_key, best_calls
        if best_wait is not None:
            bound = sum(
                min(wait_us(max(ships[i].eta, free_at[j]), ships[i].eta) for j in compatible[i])
                for i in range(len(ships))
                if not mask & (1 << i)
            )
            if total + bound > best_wait:
                return
        if mask == (1 << len(ships)) - 1:
            ordered = sorted(calls, key=lambda call: (call.starts_at, call.berth_id, call.ship_id))
            key = tuple((call.starts_at, call.berth_id, call.ship_id) for call in ordered)
            if best_wait is None or total < best_wait or (total == best_wait and key < best_key):
                best_wait, best_key, best_calls = total, key, ordered
            return
        for index, ship in enumerate(ships):
            if mask & (1 << index):
                continue
            for berth_index in compatible[index]:
                previous_free = free_at[berth_index]
                start = max(ship.eta, previous_free)
                end = start + timedelta(minutes=ship.service_minutes)
                delay = wait_us(start, ship.eta)
                free_at[berth_index] = end
                calls.append(
                    PlannedCall(
                        ship_id=ship.ship_id,
                        berth_id=berths[berth_index].berth_id,
                        eta=ship.eta,
                        starts_at=start,
                        ends_at=end,
                        wait_hours=delay / 3_600_000_000,
                    )
                )
                search(mask | (1 << index), total + delay, calls)
                calls.pop()
                free_at[berth_index] = previous_free

    try:
        search(0, 0, [])
    except OverflowError:
        return ArrivalOrderResult(status="unavailable", reason="calculation_out_of_range", **base)
    return ArrivalOrderResult(
        status="available", total_wait_hours=best_wait / 3_600_000_000, calls=best_calls, **base
    )
