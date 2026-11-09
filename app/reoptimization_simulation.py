"""Recompute example JIT results for two ordered simulation snapshots."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from app.jit_simulation import JitInput, JitResult, calculate_jit


class ReoptimizationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    previous: JitInput
    updated: JitInput

    @model_validator(mode="after")
    def validate_snapshots(self):
        if self.previous.ship_id != self.updated.ship_id:
            raise ValueError("snapshots must belong to the same simulated vessel")
        if (
            self.updated.observed_at < self.previous.observed_at
            or self.updated.received_at < self.previous.received_at
        ):
            raise ValueError("updated observation and receipt times must not move backwards")
        return self


class ReoptimizationResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["example_estimate"] = "example_estimate"
    computed_at: datetime
    changed_fields: list[str]
    previous: JitResult
    updated: JitResult


def reoptimize(data: ReoptimizationInput, now: datetime) -> ReoptimizationResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    before = data.previous.model_dump()
    after = data.updated.model_dump()
    changed = sorted(key for key in before if before[key] != after[key])
    return ReoptimizationResult(
        computed_at=now,
        changed_fields=changed,
        previous=calculate_jit(data.previous, now),
        updated=calculate_jit(data.updated, now),
    )
