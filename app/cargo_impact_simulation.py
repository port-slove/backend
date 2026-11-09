"""Propagate an example cargo prediction to caller-provided simulated JIT snapshots."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.cargo_prediction_simulation import (
    CargoPredictionInput,
    CargoPredictionResult,
    predict_cargo_completion,
)
from app.jit_simulation import JitInput
from app.reoptimization_simulation import ReoptimizationInput, ReoptimizationResult, reoptimize


class AssignedVessel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    berth_id: str
    previous: JitInput


class CargoImpactInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    cargo: CargoPredictionInput
    affected_vessels: list[AssignedVessel] = Field(max_length=500)

    @model_validator(mode="after")
    def validate_assignments(self):
        ids = [item.previous.ship_id for item in self.affected_vessels]
        if len(ids) != len(set(ids)):
            raise ValueError("affected ship identifiers must be unique")
        if any(item.berth_id != self.cargo.berth_id for item in self.affected_vessels):
            raise ValueError("affected ships must be assigned to the simulated cargo berth")
        return self


class CargoImpactResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["uncalibrated_example_estimate"] = "uncalibrated_example_estimate"
    status: Literal["available", "unavailable"]
    reason: str | None = None
    computed_at: datetime
    inputs: CargoImpactInput
    cargo_prediction: CargoPredictionResult
    impacts: list[ReoptimizationResult]


def calculate_cargo_impact(data: CargoImpactInput, now: datetime) -> CargoImpactResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    cargo = predict_cargo_completion(data.cargo, now)
    base = {"computed_at": now, "inputs": data, "cargo_prediction": cargo}
    if cargo.status != "available" or cargo.estimated_completion_at is None:
        return CargoImpactResult(
            status="unavailable", reason="cargo_prediction_unavailable", impacts=[], **base
        )
    impacts = []
    for vessel in data.affected_vessels:
        updated = vessel.previous.model_copy(update={"berth_available_at": cargo.estimated_completion_at})
        impacts.append(reoptimize(ReoptimizationInput(previous=vessel.previous, updated=updated), now))
    return CargoImpactResult(status="available", impacts=impacts, **base)
