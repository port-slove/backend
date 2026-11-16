"""MVP AIS validation, track anomaly detection, and reliability scoring.

Pure functions only. Inputs are raw stored observations; outputs are derived
results that never overwrite the observations. All units: kn, nm, UTC.
Assumptions are listed in tasks/mvp-vertical-flow.md (A1-A5).
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from math import asin, cos, radians, sin, sqrt

RULE_VERSION = "mvp-reliability-v1"
EARTH_RADIUS_NM = 3440.065
MAX_PLAUSIBLE_SPEED_KN = 35.0  # A1
MAX_PAIR_GAP_HOURS = 1.0  # A1
SOG_MISMATCH_KN = 15.0  # A2
ALERT_SCORE_THRESHOLD = 40  # 명세: 신뢰도 기준 40점
ANOMALY_CODES = frozenset({"impossible_speed", "provider_time_reversal"})
PENALTIES: dict[str, int] = {  # A3, 한 종류당 한 번 감점
    "position_unavailable": 50,
    "position_out_of_range": 50,
    "provider_invalid": 30,
    "provider_time_reversal": 20,
    "impossible_speed": 40,
    "sog_mismatch": 15,
    "duplicate_observation": 10,
    "provider_time_missing": 5,
}


@dataclass(frozen=True)
class Observation:
    id: int
    mmsi: int
    received_at: datetime
    provider_time: datetime | None
    latitude: float
    longitude: float
    sog_kn: float
    cog_deg: float
    provider_valid: bool
    position_status: str
    reason_codes: tuple[str, ...]


def haversine_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = radians(lat1), radians(lat2)
    dp = p2 - p1
    dl = radians(lon2 - lon1)
    a = sin(dp / 2) ** 2 + cos(p1) * cos(p2) * sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_NM * asin(min(1.0, sqrt(a)))


def parse_provider_time(text: str | None) -> datetime | None:
    """Parse AISStream MetaData.time_utc, e.g. '2026-11-16 01:02:03.000000000 +0000 UTC'."""
    if not isinstance(text, str):
        return None
    try:
        return datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def evaluate_track(observations: list[Observation]) -> dict:
    """Score one vessel from its observations, sorted by received_at ascending.

    Deterministic: the same observations give the same result. Elapsed time alone
    never raises the score.
    """
    found: set[str] = set()
    prev_valid: Observation | None = None
    prev_any: Observation | None = None
    for obs in observations:
        codes = set(obs.reason_codes)
        for code in ("position_unavailable", "position_out_of_range"):
            if code in codes:
                found.add(code)
        if not obs.provider_valid:
            found.add("provider_invalid")
        if obs.provider_time is None:
            found.add("provider_time_missing")
        if prev_any is not None:
            if (
                obs.provider_time is not None
                and prev_any.provider_time is not None
                and obs.provider_time < prev_any.provider_time
            ):
                found.add("provider_time_reversal")
            if (
                obs.provider_time is not None
                and obs.provider_time == prev_any.provider_time
                and (obs.latitude, obs.longitude) == (prev_any.latitude, prev_any.longitude)
            ):
                found.add("duplicate_observation")
        if obs.position_status != "invalid" and prev_valid is not None:
            gap_h = (obs.received_at - prev_valid.received_at).total_seconds() / 3600
            if 0 < gap_h <= MAX_PAIR_GAP_HOURS:
                implied = (
                    haversine_nm(prev_valid.latitude, prev_valid.longitude, obs.latitude, obs.longitude)
                    / gap_h
                )
                if implied > MAX_PLAUSIBLE_SPEED_KN:
                    found.add("impossible_speed")
                if abs(obs.sog_kn - implied) > SOG_MISMATCH_KN:
                    found.add("sog_mismatch")
        if obs.position_status != "invalid":
            prev_valid = obs
        prev_any = obs

    reasons = [
        {"code": code, "points": PENALTIES[code]} for code in sorted(found, key=lambda c: (-PENALTIES[c], c))
    ]
    score = max(0, 100 - sum(r["points"] for r in reasons))
    anomaly = bool(found & ANOMALY_CODES)
    if not observations:
        status = "no_data"
    elif score < ALERT_SCORE_THRESHOLD or anomaly:
        status = "alert"
    else:
        status = "ok"
    return {
        "score": score,
        "status": status,
        "anomaly": anomaly,
        "reasons": reasons,
        "observation_count": len(observations),
        "rule_version": RULE_VERSION,
    }
