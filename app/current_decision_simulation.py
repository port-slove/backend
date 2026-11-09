"""Chain a same-time simulated current observation into the vessel decision."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, model_validator

from app.eta_simulation import EtaInput, NavigationInput
from app.ocean_current_simulation import CurrentInput, CurrentResult, project_current
from app.vessel_decision_simulation import (
    DecisionDetails,
    VesselDecisionInput,
    VesselDecisionResult,
    simulate_decision,
)


class CurrentDecisionInput(DecisionDetails):
    navigation: NavigationInput
    current: CurrentInput

    @model_validator(mode="after")
    def same_observation_time(self):
        if self.navigation.observed_at != self.current.observed_at:
            raise ValueError("navigation and simulated current must share an observation time")
        return self


class CurrentDecisionResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["example_estimate"] = "example_estimate"
    status: Literal["held", "unavailable", "infeasible", "available"]
    reason: str | None = None
    computed_at: datetime
    inputs: CurrentDecisionInput
    current: CurrentResult
    decision: VesselDecisionResult | None = None


def decide_with_current(data: CurrentDecisionInput, now: datetime) -> CurrentDecisionResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    current = project_current(data.current, now)
    base = {"computed_at": now, "inputs": data, "current": current}
    if current.status != "available" or current.current_along_track_kn is None:
        return CurrentDecisionResult(status="unavailable", reason="current_unavailable", **base)
    navigation = EtaInput(
        **data.navigation.model_dump(), current_along_track_kn=current.current_along_track_kn
    )
    details = data.model_dump(exclude={"navigation", "current"})
    decision = simulate_decision(VesselDecisionInput(navigation=navigation, **details), now)
    return CurrentDecisionResult(status=decision.status, reason=decision.reason, decision=decision, **base)
