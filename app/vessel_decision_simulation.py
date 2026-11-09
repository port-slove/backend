"""Chain ETA, berth selection and JIT from one simulated vessel snapshot."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.berth_simulation import BerthCandidate, BerthInput, BerthResult, recommend_berth
from app.eta_simulation import EtaInput, EtaResult, calculate_eta
from app.jit_simulation import JitInput, JitResult, NonNegative, Positive, calculate_jit


class DecisionDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    ship_type: str = Field(min_length=1)
    length_m: Positive
    draft_m: Positive
    candidates: list[BerthCandidate]
    min_speed_kn: Positive
    max_speed_kn: Positive
    fuel_reference_speed_kn: Positive
    fuel_reference_t_per_hour: NonNegative
    anchorage_fuel_t_per_hour: NonNegative
    co2_t_per_fuel_t: NonNegative

    @field_validator("ship_type")
    @classmethod
    def validate_ship_type(cls, value):
        if not value.strip() or value != value.strip():
            raise ValueError("ship_type must be nonempty and trimmed")
        return value

    @model_validator(mode="after")
    def validate_constraints(self):
        if self.min_speed_kn > self.max_speed_kn:
            raise ValueError("min_speed_kn must not exceed max_speed_kn")
        ids = [candidate.berth_id for candidate in self.candidates]
        if len(ids) != len(set(ids)):
            raise ValueError("berth_id must be unique")
        return self


class VesselDecisionInput(DecisionDetails):
    navigation: EtaInput


class VesselDecisionResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["example_estimate"] = "example_estimate"
    status: Literal["held", "unavailable", "infeasible", "available"]
    reason: str | None = None
    computed_at: datetime
    inputs: VesselDecisionInput
    eta_result: EtaResult
    berth_result: BerthResult | None = None
    jit_result: JitResult | None = None


def simulate_decision(data: VesselDecisionInput, now: datetime) -> VesselDecisionResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    eta_result = calculate_eta(data.navigation, now)
    base = {"computed_at": now, "inputs": data, "eta_result": eta_result}
    if eta_result.status != "available":
        return VesselDecisionResult(status=eta_result.status, reason=eta_result.reason, **base)
    nav = data.navigation
    berth_input = BerthInput(
        ship_id=nav.ship_id,
        ship_type=data.ship_type,
        length_m=data.length_m,
        draft_m=data.draft_m,
        position_status=nav.position_status,
        observed_at=nav.observed_at,
        received_at=nav.received_at,
        eta=eta_result.eta,
        candidates=data.candidates,
    )
    berth = recommend_berth(berth_input, now)
    if berth.status != "available":
        return VesselDecisionResult(status=berth.status, reason=berth.reason, berth_result=berth, **base)
    jit_input = JitInput(
        **nav.model_dump(),
        berth_available_at=berth.target_eta,
        min_speed_kn=data.min_speed_kn,
        max_speed_kn=data.max_speed_kn,
        fuel_reference_speed_kn=data.fuel_reference_speed_kn,
        fuel_reference_t_per_hour=data.fuel_reference_t_per_hour,
        anchorage_fuel_t_per_hour=data.anchorage_fuel_t_per_hour,
        co2_t_per_fuel_t=data.co2_t_per_fuel_t,
    )
    jit = calculate_jit(jit_input, now)
    return VesselDecisionResult(
        status=jit.status, reason=jit.reason, berth_result=berth, jit_result=jit, **base
    )
