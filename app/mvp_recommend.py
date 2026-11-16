"""MVP ETA, Target ETA, advised speed, JIT comparison, and berth timeline (pure functions).

Units: distance nm, speed kn, time h, fuel t, CO2 tCO2. Times UTC.
Assumptions A5-A13 are listed in tasks/mvp-vertical-flow.md.
ETA (current speed) and Target ETA (berth availability) are separate fields.
Infeasible or unverified cases are reported as statuses, never clamped to a number.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from app.mvp_core import Observation, haversine_nm

STATIONARY_KN = 0.5
ARRIVAL_RADIUS_NM = 30.0  # A6
CO2_PER_FUEL_T = 3.114  # A10
PORT_REFERENCE: dict[str, tuple[float, float]] = {  # A6, approximate reference points
    "incheon": (37.45, 126.60),
    "busan": (35.10, 129.04),
}


@dataclass(frozen=True)
class VesselSpec:
    min_speed_kn: float
    max_speed_kn: float
    ref_speed_kn: float
    ref_fuel_t_per_h: float

    def fuel_rate_t_per_h(self, speed_kn: float) -> float:
        # A9: cubic law from a reference point
        return self.ref_fuel_t_per_h * (speed_kn / self.ref_speed_kn) ** 3


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def plan_vessel(
    *,
    now: datetime,
    port_code: str,
    latest: Observation | None,
    evaluation: dict,
    spec: VesselSpec | None,
    berth_id: str | None,
    berth_available_at: datetime | None,
) -> dict:
    ref_lat, ref_lon = PORT_REFERENCE[port_code]
    plan: dict = {
        "mmsi": latest.mmsi if latest is not None else None,
        "berth_id": berth_id,
        "berth_available_at_utc": _iso(berth_available_at),
        "berth_source": "simulation" if berth_available_at is not None else None,
        "distance_to_port_nm": None,
        "eta_utc": None,
        "target_eta_utc": None,
        "required_speed_kn": None,
        "advised_speed_kn": None,
        "wait_hours_current": None,
        "fuel_current_t": None,
        "fuel_advised_t": None,
        "fuel_saved_t": None,
        "co2_saved_tco2": None,
        "status": None,
        "reason": None,
    }
    if latest is None:
        plan["status"], plan["reason"] = "no_observation", "no_stored_observation"
        return plan
    if evaluation["status"] != "ok":
        # A4: alert or no_data -> hold. Reliability is AIS-only (A5).
        plan["status"], plan["reason"] = "held", evaluation["status"]
        return plan
    if latest.position_status == "invalid":
        plan["status"], plan["reason"] = "held", "latest_position_invalid"
        return plan

    dist = haversine_nm(latest.latitude, latest.longitude, ref_lat, ref_lon)
    plan["distance_to_port_nm"] = round(dist, 3)
    if latest.sog_kn < STATIONARY_KN:
        plan["status"], plan["reason"] = "eta_unavailable", "vessel_stationary"
        return plan
    if berth_id is None or berth_available_at is None:
        plan["status"], plan["reason"] = "berth_unavailable", "no_berth_availability"
        return plan
    if spec is None:
        plan["status"], plan["reason"] = "spec_missing", "vessel_spec_required"
        return plan

    eta = now + timedelta(hours=dist / latest.sog_kn)
    target = max(eta, berth_available_at)
    plan["eta_utc"] = _iso(eta)
    plan["target_eta_utc"] = _iso(target)
    plan["wait_hours_current"] = round(max(0.0, (berth_available_at - eta).total_seconds() / 3600), 3)

    hours_left = (target - now).total_seconds() / 3600
    if hours_left <= 0:
        plan["status"], plan["reason"] = "infeasible", "target_in_past"
        return plan
    required = dist / hours_left
    plan["required_speed_kn"] = round(required, 3)
    if required > spec.max_speed_kn:
        # Not clamped: the target cannot be met at any allowed speed.
        plan["status"], plan["reason"] = "infeasible", "exceeds_max_speed"
        return plan
    if required < spec.min_speed_kn:
        # Would need to slow below the minimum: anchor and wait instead. Human review.
        plan["status"], plan["reason"] = "review", "below_min_speed_wait_at_anchorage"
        return plan

    fuel_current = spec.fuel_rate_t_per_h(latest.sog_kn) * (dist / latest.sog_kn)
    fuel_advised = spec.fuel_rate_t_per_h(required) * (dist / required)
    saved = fuel_current - fuel_advised
    plan.update(
        {
            "advised_speed_kn": round(required, 3),
            "fuel_current_t": round(fuel_current, 4),
            "fuel_advised_t": round(fuel_advised, 4),
            "fuel_saved_t": round(saved, 4),
            "co2_saved_tco2": round(saved * CO2_PER_FUEL_T, 4),
            "status": "advised",
            "reason": None,
        }
    )
    return plan


def berth_timeline(berths: list[dict], plans: list[dict]) -> list[dict]:
    """Per berth: availability point, current-scenario waits, planned target arrivals."""
    out = []
    for berth in berths:
        bid = berth["berth_id"]
        mine = [p for p in plans if p["berth_id"] == bid]
        waits = [
            {
                "mmsi": p["mmsi"],
                "start_utc": p["eta_utc"],
                "end_utc": p["berth_available_at_utc"],
            }
            for p in mine
            if p["eta_utc"] is not None and p["wait_hours_current"] and p["wait_hours_current"] > 0
        ]
        arrivals = [
            {"mmsi": p["mmsi"], "target_eta_utc": p["target_eta_utc"], "status": p["status"]}
            for p in mine
            if p["target_eta_utc"] is not None
        ]
        out.append(
            {
                "berth_id": bid,
                "source": "simulation",
                "available_from_utc": berth["available_at_utc"].isoformat(),
                "anticipated_waits": waits,
                "planned_arrivals": arrivals,
            }
        )
    return out
