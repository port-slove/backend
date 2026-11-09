"""Compose a simulated ship's AIS analysis and map hint from the same snapshot."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.ais_analysis_simulation import AisAnalysisInput, AisAnalysisResult, analyze_ais
from app.ais_track_validation import valid_coordinates
from app.vessel_map_simulation import MapItem, MapVessel, VesselMapInput, build_vessel_map


class VesselDetailsInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    analysis: AisAnalysisInput
    navigation_state: Literal["sailing", "expected_waiting", "anchored"]


class VesselDetailsResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["example_estimate"] = "example_estimate"
    status: Literal["available", "unavailable"]
    reason: str | None = None
    computed_at: datetime
    inputs: VesselDetailsInput
    analysis: AisAnalysisResult
    map_item: MapItem | None = None
    recommendation_status: Literal["held"] = "held"
    berth_assignment_status: Literal["held"] = "held"


def analyze_vessel(data: VesselDetailsInput, now: datetime) -> VesselDetailsResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    analysis = analyze_ais(data.analysis, now)
    base = {"computed_at": now, "inputs": data, "analysis": analysis}
    if analysis.status != "available":
        return VesselDetailsResult(status="unavailable", reason=analysis.reason, **base)
    latest = data.analysis.track.samples[-1]
    coordinates_valid = valid_coordinates(latest)
    vessel = MapVessel(
        ship_id=data.analysis.track.ship_id,
        observed_at=latest.observed_at,
        received_at=latest.received_at,
        latitude_deg=latest.latitude_deg if coordinates_valid else None,
        longitude_deg=latest.longitude_deg if coordinates_valid else None,
        position_status="unverified" if coordinates_valid and latest.provider_valid else "invalid",
        navigation_state=data.navigation_state,
        reliability_score=analysis.reliability.score if analysis.reliability else None,
        track_anomaly=analysis.track.has_anomaly,
    )
    mapped = build_vessel_map(VesselMapInput(vessels=[vessel]), now)
    return VesselDetailsResult(status="available", map_item=mapped.vessels[0], **base)
