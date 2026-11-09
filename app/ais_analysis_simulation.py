"""Link simulated track evidence, optional radar comparison and example scoring."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from app.ais_track_validation import AisTrackInput, AisTrackResult, valid_coordinates, validate_ais_track
from app.radar_crosscheck_simulation import CrosscheckInput, CrosscheckResult, crosscheck
from app.reliability_simulation import ReliabilityInput, ReliabilityResult, score_reliability


class AisAnalysisInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    track: AisTrackInput
    radar: CrosscheckInput | None = None

    @model_validator(mode="after")
    def same_snapshot(self):
        if self.radar is None:
            return self
        latest = self.track.samples[-1]
        ais = self.radar.ais
        if (
            self.radar.ship_id != self.track.ship_id
            or ais.latitude_deg != latest.latitude_deg
            or ais.longitude_deg != latest.longitude_deg
            or ais.observed_at != latest.observed_at
            or ais.received_at != latest.received_at
        ):
            raise ValueError("radar AIS observation must match the last track sample and ship")
        return self


class AisAnalysisResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    kind: Literal["example_estimate"] = "example_estimate"
    status: Literal["available", "unavailable"]
    reason: str | None = None
    computed_at: datetime
    inputs: AisAnalysisInput
    track: AisTrackResult
    radar: CrosscheckResult | None = None
    reliability: ReliabilityResult | None = None
    alert: bool | None = None
    position_status: Literal["unverified"] = "unverified"
    recommendation_status: Literal["held"] = "held"
    berth_assignment_status: Literal["held"] = "held"


def analyze_ais(data: AisAnalysisInput, now: datetime) -> AisAnalysisResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    track = validate_ais_track(data.track, now)
    base = {"computed_at": now, "inputs": data, "track": track}
    if track.status != "available":
        return AisAnalysisResult(status="unavailable", reason=track.reason, **base)
    radar = crosscheck(data.radar, now) if data.radar is not None else None
    if radar is not None and radar.status == "unavailable":
        return AisAnalysisResult(status="unavailable", reason=radar.reason, radar=radar, **base)
    latest = data.track.samples[-1]
    latest_check = track.checks[-1]
    radar_match = None if radar is None or radar.status == "inconclusive" else radar.status == "match"
    jump = (
        None
        if latest_check.speed_from_previous_kn is None
        else "minimum_speed_exceeds_limit" in latest_check.reason_codes
    )
    speed_unknown = (
        not latest.provider_valid
        or latest.sog_kn is None
        or latest.sog_kn == 102.3
        or (latest.sog_kn == 102.2 and data.track.max_speed_kn >= 102.2)
    )
    reported_speed_anomaly = None if speed_unknown else latest.sog_kn > data.track.max_speed_kn
    evidence = ReliabilityInput(
        ship_id=data.track.ship_id,
        observed_at=latest.observed_at,
        received_at=latest.received_at,
        coordinate_valid=valid_coordinates(latest),
        provider_valid=latest.provider_valid,
        position_jump=jump,
        speed_anomaly=reported_speed_anomaly,
        radar_match=radar_match,
    )
    reliability = score_reliability(evidence, now)
    return AisAnalysisResult(
        status="available",
        radar=radar,
        reliability=reliability,
        alert=True if track.has_anomaly else reliability.alert,
        **base,
    )
