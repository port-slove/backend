"""Page of independent JIT examples using AIS candidates and simulated assumptions."""

from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel

from app.jit_simulation import JitInput, JitResult, calculate_jit
from app.mvp_core import Observation


class JitPageItem(BaseModel):
    mmsi: int
    ais_source_mode: Literal["live"] = "live"
    ais_observed_at_utc: datetime | None
    ais_received_at_utc: datetime
    ais_position_status: str
    distance_to_port_nm: float
    sog_kn: float
    operational_recommendation_status: Literal["held"] = "held"
    target_eta: datetime | None = None
    status: Literal["available", "held", "unavailable", "infeasible"]
    reason: str | None = None
    jit: JitResult | None = None


class JitPage(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    port: Literal["incheon", "busan"]
    evaluated_at_utc: datetime
    page: int
    page_size: int
    total: int
    has_next: bool
    items: list[JitPageItem]


def example_for_vessel(obs: Observation, distance_nm: float, now: datetime) -> JitPageItem:
    base = {
        "mmsi": obs.mmsi,
        "ais_observed_at_utc": obs.provider_time,
        "ais_received_at_utc": obs.received_at,
        "ais_position_status": obs.position_status,
        "distance_to_port_nm": distance_nm,
        "sog_kn": obs.sog_kn,
    }
    if distance_nm <= 0:
        return JitPageItem(status="unavailable", reason="no_remaining_distance", **base)

    # Mirror the existing comparison scenario. It uses the AIS distance and SOG
    # as inputs to a new synthetic voyage at now, with no real berth assignment.
    speed_kn = obs.sog_kn
    result = calculate_jit(
        JitInput(
            ship_id=f"MMSI {obs.mmsi}",
            position_status="verified",  # assumed for the synthetic voyage only
            observed_at=now,
            received_at=now,
            berth_available_at=now + timedelta(hours=1.3 * distance_nm / speed_kn),
            distance_nm=distance_nm,
            current_speed_kn=speed_kn,
            min_speed_kn=max(3, int(speed_kn * 0.5 + 0.5)),
            max_speed_kn=int(speed_kn * 1.3 + 0.5) + 2,
            wind_speed_mps=5,
            wind_incidence_deg=90,
            wave_height_m=0.75,
            current_along_track_kn=0.58,
            fuel_reference_speed_kn=speed_kn,
            fuel_reference_t_per_hour=10,
            anchorage_fuel_t_per_hour=0.5,
            co2_t_per_fuel_t=3.114,
        ),
        now,
    )
    return JitPageItem(
        status=result.status,
        reason=result.reason,
        target_eta=result.target_eta,
        jit=result,
        **base,
    )
