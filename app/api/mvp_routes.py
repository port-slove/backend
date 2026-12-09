"""MVP vertical-flow API: vessel reliability view, alerts, KPIs, recommendations.

All results are derived from stored raw AIS observations plus explicit simulation inputs.
Berth availability and vessel specifications come only from the request and are
marked as simulation. Nothing is transmitted or approved here.
"""

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Callable, Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator

from app.ais_store import AisObservationStore
from app.mvp_core import Observation, evaluate_track, haversine_nm
from app.mvp_jit_simulation import JitPage, example_for_vessel
from app.mvp_recommend import ARRIVAL_RADIUS_NM, PORT_REFERENCE, VesselSpec, berth_timeline, plan_vessel

Port = Literal["incheon", "busan"]
WINDOW_PER_VESSEL = 50  # most recent observations evaluated per MMSI
FRESHNESS = timedelta(minutes=30)  # A14: older latest observation is "stale"
STATIONARY_KN = 0.5

ASSUMPTIONS = [
    "A1-A4: 항적 이상·감점·경고 기준은 설계 가정이며 공식 기준이 아니다.",
    "A5: 신뢰도는 AIS 단독 규칙 검증이며 레이더 교차검증을 포함하지 않는다.",
    "A6: 항만 기준점은 근사값이며 항만 경계가 아니다.",
    "A9-A10: 연료는 3제곱 법칙 가정, CO2는 3.114 tCO2/t 가정으로 환산한다.",
    "A11: 선석 가용시각은 요청 입력(simulation)이다.",
    "A12: 권고 전송·승인·수용률은 범위 밖이므로 수용률은 null이다.",
    "A13: 기상 보정은 입력이 없어 적용하지 않았다.",
    "A14: 최신 관측이 30분 넘게 지났으면 stale로 표시하며 점수는 바꾸지 않는다.",
]


class BerthIn(BaseModel):
    berth_id: str = Field(min_length=1, max_length=40)
    available_at_utc: datetime

    @field_validator("available_at_utc")
    @classmethod
    def _aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None or v.utcoffset() is None:
            raise ValueError("available_at_utc must include a timezone")
        return v


class VesselSpecIn(BaseModel):
    mmsi: int = Field(ge=1, le=999999999)
    berth_id: str | None = Field(default=None, max_length=40)
    min_speed_kn: float | None = Field(default=None, gt=0, le=60)
    max_speed_kn: float | None = Field(default=None, gt=0, le=60)
    ref_speed_kn: float | None = Field(default=None, gt=0, le=60)
    ref_fuel_t_per_h: float | None = Field(default=None, gt=0, le=1000)

    @model_validator(mode="after")
    def _speed_order(self):
        if self.min_speed_kn is not None and self.max_speed_kn is not None:
            if self.min_speed_kn > self.max_speed_kn:
                raise ValueError("min_speed_kn must be <= max_speed_kn")
        return self

    def to_spec(self) -> VesselSpec | None:
        values = (self.min_speed_kn, self.max_speed_kn, self.ref_speed_kn, self.ref_fuel_t_per_h)
        if any(v is None for v in values):
            return None
        return VesselSpec(*values)


class RecommendationRequest(BaseModel):
    port: Port
    now_utc: datetime | None = None
    berths: list[BerthIn] = Field(default_factory=list, max_length=50)
    vessels: list[VesselSpecIn] = Field(default_factory=list, max_length=500)

    @field_validator("now_utc")
    @classmethod
    def _aware_now(cls, v: datetime | None) -> datetime | None:
        if v is not None and (v.tzinfo is None or v.utcoffset() is None):
            raise ValueError("now_utc must include a timezone")
        return v


def _map_state(evaluation: dict, latest: Observation) -> str:
    if evaluation["status"] == "alert":
        return "verification_required"
    if latest.sog_kn < STATIONARY_KN:
        return "stationary"
    return "under_way"


def _snapshot(store: AisObservationStore, port: str, now: datetime) -> list[dict]:
    grouped: dict[int, list[Observation]] = defaultdict(list)
    for obs in store.recent_observations(port, WINDOW_PER_VESSEL):
        grouped[obs.mmsi].append(obs)
    ref_lat, ref_lon = PORT_REFERENCE[port]
    rows = []
    for mmsi, window in sorted(grouped.items()):
        latest = window[-1]
        evaluation = evaluate_track(window)
        distance = haversine_nm(latest.latitude, latest.longitude, ref_lat, ref_lon)
        rows.append(
            {
                "mmsi": mmsi,
                "port_code": port,
                "source_mode": "live",
                "position": {"latitude": latest.latitude, "longitude": latest.longitude},
                "sog_kn": latest.sog_kn,
                "cog_deg": latest.cog_deg,
                "received_at_utc": latest.received_at.isoformat(),
                "freshness": "stale" if now - latest.received_at > FRESHNESS else "fresh",
                "distance_to_port_nm": round(distance, 3),
                "map_state": _map_state(evaluation, latest),
                "reliability": evaluation,
                "_latest": latest,
            }
        )
    return rows


def _public(row: dict) -> dict:
    return {k: v for k, v in row.items() if not k.startswith("_")}


def register_mvp_routes(
    application: FastAPI,
    *,
    db_path: Callable[[], str],
    clock: Callable[[], datetime],
) -> None:
    def store() -> AisObservationStore:
        path = db_path()
        return AisObservationStore(path)

    @application.get("/v1/mvp/vessels")
    def mvp_vessels(port: Port = Query("incheon")):
        now = clock()
        rows = _snapshot(store(), port, now)
        return {
            "port": port,
            "evaluated_at_utc": now.isoformat(),
            "data_status": "ok" if rows else "no_observations",
            "vessels": [_public(r) for r in rows],
            "assumptions": ASSUMPTIONS,
        }

    @application.get("/v1/mvp/jit-recommendations", response_model=JitPage)
    def mvp_jit_recommendations(
        port: Port = Query("incheon"),
        page: int = Query(1, ge=1),
        page_size: int = Query(10, ge=1, le=50),
    ) -> JitPage:
        now = clock().astimezone(timezone.utc)
        candidates = [
            row
            for row in _snapshot(store(), port, now)
            if row["map_state"] == "under_way"
            and row["freshness"] == "fresh"
            and row["sog_kn"] >= 3
            and row["_latest"].provider_valid
            and row["_latest"].position_status != "invalid"
            and row["_latest"].received_at <= now
        ]
        candidates.sort(key=lambda row: (row["distance_to_port_nm"], row["mmsi"]))
        first = (page - 1) * page_size
        items = [
            example_for_vessel(row["_latest"], row["distance_to_port_nm"], now)
            for row in candidates[first : first + page_size]
        ]
        return JitPage(
            port=port,
            evaluated_at_utc=now,
            page=page,
            page_size=page_size,
            total=len(candidates),
            has_next=first + page_size < len(candidates),
            items=items,
        )

    @application.get("/v1/mvp/alerts")
    def mvp_alerts(port: Port = Query("incheon")):
        now = clock()
        rows = _snapshot(store(), port, now)
        alerts = []
        for r in rows:
            rel = r["reliability"]
            if rel["status"] != "alert":
                continue
            severity = "high" if rel["anomaly"] or rel["score"] < 20 else "medium"
            alerts.append(
                {
                    "mmsi": r["mmsi"],
                    "severity": severity,
                    "score": rel["score"],
                    "anomaly": rel["anomaly"],
                    "reasons": rel["reasons"],
                    "received_at_utc": r["received_at_utc"],
                    "action": "verification_required",
                }
            )
        order = {"high": 0, "medium": 1}
        alerts.sort(key=lambda a: (order[a["severity"]], a["score"], a["mmsi"]))
        return {"port": port, "evaluated_at_utc": now.isoformat(), "alerts": alerts}

    @application.get("/v1/mvp/kpis")
    def mvp_kpis(port: Port = Query("incheon")):
        now = clock()
        db = store()
        rows = _snapshot(db, port, now)
        approaching = [
            r for r in rows if r["distance_to_port_nm"] <= ARRIVAL_RADIUS_NM and r["freshness"] == "fresh"
        ]
        run = db.latest_run(port)
        kpi = {
            "port": port,
            "evaluated_at_utc": now.isoformat(),
            "approaching_vessel_count": len(approaching),
            "stationary_approaching_count": sum(1 for r in approaching if r["sog_kn"] < STATIONARY_KN),
            "alert_count": sum(1 for r in rows if r["reliability"]["status"] == "alert"),
            "acceptance_rate": None,
            "acceptance_rate_reason": "no_transmission_in_mvp",
            "recommendation_run_id": None,
            "advised_count": None,
            "held_count": None,
            "average_wait_hours_current": None,
            "fuel_saved_t": None,
            "co2_saved_tco2": None,
            "data_status": "no_recommendation_run" if run is None else "ok",
            "assumptions": ASSUMPTIONS,
        }
        if run is not None:
            plans = run["result"]["plans"]
            advised = [p for p in plans if p["status"] == "advised"]
            waits = [p["wait_hours_current"] for p in plans if p["wait_hours_current"] is not None]
            kpi.update(
                {
                    "recommendation_run_id": run["run_id"],
                    "advised_count": len(advised),
                    "held_count": sum(1 for p in plans if p["status"] == "held"),
                    "average_wait_hours_current": round(sum(waits) / len(waits), 3) if waits else None,
                    "fuel_saved_t": round(sum(p["fuel_saved_t"] for p in advised), 4),
                    "co2_saved_tco2": round(sum(p["co2_saved_tco2"] for p in advised), 4),
                }
            )
        return kpi

    @application.post("/v1/mvp/recommendations")
    def mvp_recommendations(body: RecommendationRequest):
        now = body.now_utc or clock()
        db = store()
        rows = {r["mmsi"]: r for r in _snapshot(db, body.port, now)}
        berths = {b.berth_id: b.available_at_utc for b in body.berths}
        if len(berths) != len(body.berths):
            raise HTTPException(status_code=422, detail="duplicate berth_id")
        plans = []
        for vessel in body.vessels:
            row = rows.get(vessel.mmsi)
            latest = row["_latest"] if row is not None else None
            evaluation = row["reliability"] if row is not None else {"status": "no_data"}
            plan = plan_vessel(
                now=now,
                port_code=body.port,
                latest=latest,
                evaluation=evaluation,
                spec=vessel.to_spec(),
                berth_id=vessel.berth_id if vessel.berth_id in berths else None,
                berth_available_at=berths.get(vessel.berth_id),
            )
            plan["mmsi"] = vessel.mmsi
            plans.append(plan)
        timeline = berth_timeline([{"berth_id": k, "available_at_utc": v} for k, v in berths.items()], plans)
        result = {
            "port": body.port,
            "evaluated_at_utc": now.isoformat(),
            "plans": plans,
            "berth_timeline": timeline,
            "assumptions": ASSUMPTIONS,
        }
        run_id = db.save_run(
            port_code=body.port,
            evaluated_at=now,
            input_json=json.dumps(body.model_dump(mode="json"), ensure_ascii=False, sort_keys=True),
            result_json=json.dumps(result, ensure_ascii=False, sort_keys=True),
        )
        return {"run_id": run_id, **result}
