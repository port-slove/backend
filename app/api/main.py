"""Marine observation API. A collection provider has not yet been connected."""

import asyncio
import json
import os
import sqlite3
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Callable, Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.ais_simulation import AisSimulationResult, AisStreamPosition, inspect_position
from app import analytics_worker, state_consumer
from app.ai_analysis_history import AiAnalysisHistory
from app.ai_client import DEFAULT_AI_URL, AiClient
from app.ais_live import PORT_BOXES, AisLiveCollector, LivePosition, parse_box
from app.api.auth_routes import register_auth_routes
from app.api.demo_routes import register_demo_routes
from app.api.llm_routes import register_llm_routes
from app.api.mvp_routes import register_mvp_routes
from app.api.ops_routes import register_ops_routes
from app.ais_store import AisObservationStore
from app import ops_health
from app.ops_page import OPS_PAGE
from app.realtime import ANALYSIS_KEY, DEFAULT_REDIS_URL, STATE_KEY, make_client, publish, supervise
from app.ais_analysis_simulation import AisAnalysisInput, AisAnalysisResult, analyze_ais
from app.ais_track_validation import AisTrackInput, AisTrackResult, validate_ais_track
from app.alerts_simulation import AlertsInput, AlertsResult, build_alerts
from app.arrival_order_simulation import ArrivalOrderInput, ArrivalOrderResult, optimize_arrival_order
from app.berth_simulation import BerthInput, BerthResult, recommend_berth
from app.cargo_impact_simulation import CargoImpactInput, CargoImpactResult, calculate_cargo_impact
from app.current_decision_simulation import CurrentDecisionInput, CurrentDecisionResult, decide_with_current
from app.cargo_prediction_simulation import (
    CargoPredictionInput,
    CargoPredictionResult,
    predict_cargo_completion,
)
from app.eta_simulation import EtaInput, EtaResult, calculate_eta
from app.fleet_simulation import FleetInput, FleetResult, generate_fleet
from app.jit_simulation import JitInput, JitResult, calculate_jit
from app.kpi_simulation import KpiInput, KpiResult, calculate_kpis
from app.kma_schemas import (
    BuoyObservation,
    SeaForecast,
    SeaForecastPage,
    SeaObservation,
    SimulationResult,
    SmallZoneForecast,
    parse_time,
)
from app.kma_marine import fetch_observation
from app.marine_collection import INTERVAL, CollectionResult, MarineCollector
from app.marine_observation import KST
from app.marine_series_simulation import MarineSeriesInput, MarineSeriesResult, latest_simulated_observation
from app.ocean_current_simulation import CurrentInput, CurrentResult, project_current
from app.operations_simulation import IncidentInput, OperationResult, RecommendationInput, simulate_operation
from app.radar_crosscheck_simulation import CrosscheckInput, CrosscheckResult, crosscheck
from app.radar_input_simulation import RadarBatchInput, RadarBatchResult, ingest_radar_batch
from app.reliability_simulation import ReliabilityInput, ReliabilityResult, score_reliability
from app.reoptimization_simulation import ReoptimizationInput, ReoptimizationResult, reoptimize
from app.timeline_simulation import TimelineInput, TimelineResult, build_timeline
from app.track_simulation import TrackInput, TrackResult, sample_track
from app.vsr_simulation import VsrInput, VsrResult, check_vsr
from app.vessel_decision_simulation import VesselDecisionInput, VesselDecisionResult, simulate_decision
from app.vessel_details_simulation import VesselDetailsInput, VesselDetailsResult, analyze_vessel
from app.vessel_history_simulation import VesselHistoryInput, VesselHistoryResult, query_vessel_history
from app.vessel_map_simulation import VesselMapInput, VesselMapResult, build_vessel_map


class ObservationResponse(BaseModel):
    station_id: str
    observed_at: datetime
    received_at: datetime
    source: Literal["kma_marine_observation"]
    source_mode: Literal["live"]
    wind_direction_deg: float | None = Field(description="Wind direction in degrees")
    wind_speed_mps: float | None = Field(description="Wind speed in metres per second")
    significant_wave_height_m: float | None = Field(description="Significant wave height in metres")


class MarineResponse(BaseModel):
    status: Literal["available", "unavailable"]
    attempted_at: datetime | None
    observation: ObservationResponse | None
    reason: (
        Literal["not_configured", "collection_failed", "collection_overdue", "invalid_collection_time"] | None
    )
    freshness: Literal["not_assessed"] = "not_assessed"


class LiveAisResponse(BaseModel):
    source_mode: Literal["live"] = "live"
    status: Literal[
        "not_configured",
        "invalid_configuration",
        "dependency_missing",
        "connecting",
        "subscribed",
        "disconnected",
        "storage_unavailable",
        "redis_unavailable",
    ]
    freshness: Literal["not_assessed"] = "not_assessed"
    positions: list[LivePosition] = Field(default_factory=list)


class AnalysisView(BaseModel):
    """Latest Analytics Worker result for one vessel (Redis · Results real:analysis:{mmsi})."""

    source_mode: Literal["live"] = "live"
    model: str
    mmsi: str
    status: str
    alert_level: Literal["NORMAL", "WARNING", "CRITICAL"] | None = None
    reason: str | None = None
    reason_ko: str | None = None
    accepted: bool | None = None
    nll_score: float | None = None
    pred_next_lat: float | None = None
    pred_next_lon: float | None = None
    observed_at: str | None = None
    computed_at: str
    latency_ms: float | None = None
    recommendation_status: Literal["held"] = "held"


class LiveAnalysisResponse(BaseModel):
    analyses: list[AnalysisView] = Field(default_factory=list)


DEFAULT_AIS_DB_PATH = "data/ais_observations.sqlite"


def create_app(
    get_latest: Callable[[], CollectionResult | None] | None = None,
    clock: Callable[[], datetime] | None = None,
    ais_db_path: str | None = None,
    auth_secret: str | None = None,
) -> FastAPI:
    collector: MarineCollector | None = None
    ais_collector: AisLiveCollector | None = None
    ais_status = "not_configured"
    redis_client = None
    ai_client: AiClient | None = None

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        nonlocal collector, ais_collector, ais_status, redis_client, ai_client
        tasks = []
        key = os.environ.get("POPO_KMA_API_KEY", "").strip()
        station = os.environ.get("POPO_KMA_STATION_ID", "").strip()
        if get_latest is None and key and station:
            collector = MarineCollector(partial(fetch_observation, station, key))

            async def poll() -> None:
                while True:
                    await asyncio.to_thread(collector.collect_if_due, datetime.now(timezone.utc))
                    await asyncio.sleep(INTERVAL.total_seconds())

            tasks.append(asyncio.create_task(poll()))
        ais_key = os.environ.get("POPO_AISSTREAM_API_KEY", "").strip()
        ais_port = os.environ.get("POPO_AISSTREAM_PORT", "").strip().lower()
        box = os.environ.get("POPO_AISSTREAM_BBOX", "").strip() or PORT_BOXES.get(ais_port, "")
        if ais_key and box:
            try:
                bbox = parse_box(box)
                from websockets.asyncio.client import connect

                db_path = os.environ.get("POPO_AISSTREAM_DB_PATH", "").strip() or DEFAULT_AIS_DB_PATH
                Path(db_path).parent.mkdir(parents=True, exist_ok=True)
                store = AisObservationStore(db_path)
            except ValueError:
                ais_status = "invalid_configuration"
            except ImportError:
                ais_status = "dependency_missing"
            except sqlite3.Error:
                ais_status = "storage_unavailable"
            else:
                port_code = (
                    ais_port
                    if ais_port in PORT_BOXES and not os.environ.get("POPO_AISSTREAM_BBOX", "").strip()
                    else "custom"
                )
                redis_url = os.environ.get("POPO_REDIS_URL", "").strip() or DEFAULT_REDIS_URL
                ai_url = os.environ.get("POPO_AI_URL", "").strip() or DEFAULT_AI_URL
                redis_client = make_client(redis_url)
                ai_client = AiClient(ai_url)
                history = AiAnalysisHistory(db_path)
                ais_collector = AisLiveCollector(
                    ais_key,
                    bbox,
                    connect,
                    publish=partial(publish, redis_client),
                    port_code=port_code,
                )
                tasks.append(asyncio.create_task(supervise("ais-producer", ais_collector.run)))
                tasks.append(
                    asyncio.create_task(
                        supervise("state-consumer", partial(state_consumer.run, redis_client, store))
                    )
                )
                tasks.append(
                    asyncio.create_task(
                        supervise(
                            "analytics-worker",
                            partial(analytics_worker.run, redis_client, ai_client, history),
                        )
                    )
                )
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            for task in tasks:
                with suppress(asyncio.CancelledError):
                    await task
            if redis_client is not None:
                await redis_client.aclose()
            if ai_client is not None:
                await ai_client.aclose()

    application = FastAPI(title="POPO API", version="0.1.0", lifespan=lifespan)

    raw_cors = os.environ.get("POPO_CORS_ORIGINS", "").strip()
    cors_origins = (
        [origin.strip() for origin in raw_cors.split(",") if origin.strip()]
        if raw_cors
        else [
            "http://localhost:3000",
            "http://localhost:3001",
            "http://127.0.0.1:3000",
            "http://127.0.0.1:3001",
            "http://211.233.206.91",
            "https://211.233.206.91",
        ]
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def resolved_db_path() -> str:
        return ais_db_path or os.environ.get("POPO_AISSTREAM_DB_PATH", "").strip() or DEFAULT_AIS_DB_PATH

    resolved_clock = clock or (lambda: datetime.now(timezone.utc))
    register_auth_routes(
        application,
        db_path=resolved_db_path,
        clock=resolved_clock,
        auth_secret=auth_secret,
    )
    register_demo_routes(application, db_path=resolved_db_path, clock=resolved_clock, auth_secret=auth_secret)
    register_ops_routes(
        application,
        db_path=resolved_db_path,
        clock=resolved_clock,
        auth_secret=auth_secret,
    )
    register_llm_routes(
        application,
        db_path=resolved_db_path,
        clock=resolved_clock,
    )
    register_mvp_routes(
        application,
        db_path=resolved_db_path,
        clock=resolved_clock,
    )

    async def read_snapshots() -> list[LivePosition]:
        if redis_client is None:
            return []
        positions: list[LivePosition] = []
        async for key in redis_client.scan_iter(match=STATE_KEY.format(mmsi="*")):
            h = await redis_client.hgetall(key)
            if not h:
                continue
            positions.append(
                LivePosition(
                    received_at=datetime.fromisoformat(h["received_at"]),
                    observed_at=datetime.fromisoformat(h["observed_at"]) if h.get("observed_at") else None,
                    position_status=h["position_status"],
                    reason_codes=[code for code in h.get("reason_codes", "").split(",") if code],
                    raw=AisStreamPosition.model_validate(json.loads(h["raw"])),
                )
            )
        return positions

    def read_db_snapshots() -> list[LivePosition]:
        store = AisObservationStore(resolved_db_path())
        obs_list = store.recent_observations("incheon", 1)
        if not obs_list:
            obs_list = store.recent_observations("busan", 1)
        positions: list[LivePosition] = []
        for obs in obs_list:
            time_utc = (obs.provider_time or obs.received_at).strftime(
                "%Y-%m-%d %H:%M:%S.000000000 +0000 UTC"
            )
            positions.append(
                LivePosition(
                    received_at=obs.received_at,
                    observed_at=obs.provider_time,
                    position_status=(
                        obs.position_status
                        if obs.position_status in ("invalid", "unverified")
                        else "unverified"
                    ),
                    reason_codes=list(obs.reason_codes),
                    raw=AisStreamPosition.model_validate(
                        {
                            "MessageType": "PositionReport",
                            "MetaData": {
                                "MMSI": obs.mmsi,
                                "ShipName": f"VESSEL {obs.mmsi}",
                                "time_utc": time_utc,
                            },
                            "Message": {
                                "PositionReport": {
                                    "UserID": obs.mmsi,
                                    "Valid": obs.provider_valid,
                                    "Latitude": obs.latitude,
                                    "Longitude": obs.longitude,
                                    "Sog": obs.sog_kn,
                                    "Cog": obs.cog_deg,
                                    "Timestamp": 0,
                                }
                            },
                        }
                    ),
                )
            )
        return positions

    @application.get("/v1/ais/positions", response_model=LiveAisResponse)
    async def live_ais_positions() -> LiveAisResponse:
        if ais_collector is None:
            return LiveAisResponse(status=ais_status, positions=await asyncio.to_thread(read_db_snapshots))
        if redis_client is None:
            return LiveAisResponse(
                status="redis_unavailable",
                positions=await asyncio.to_thread(read_db_snapshots),
            )
        positions = await read_snapshots()
        if not positions:
            positions = await asyncio.to_thread(read_db_snapshots)
        return LiveAisResponse(status=ais_collector.status, positions=positions)

    @application.get("/v1/ais/analysis", response_model=LiveAnalysisResponse)
    async def live_ais_analysis() -> LiveAnalysisResponse:
        views: list[AnalysisView] = []
        if redis_client is not None:
            async for key in redis_client.scan_iter(match=ANALYSIS_KEY.format(mmsi="*")):
                h = await redis_client.hgetall(key)
                if not h:
                    continue
                views.append(
                    AnalysisView(
                        model=h["model"],
                        mmsi=key.rsplit(":", 1)[-1],
                        status=h["status"],
                        alert_level=h["alert_level"] or None,
                        reason=h["reason"] or None,
                        reason_ko=h["reason_ko"] or None,
                        accepted=None if h["accepted"] == "" else h["accepted"] == "true",
                        nll_score=float(h["nll_score"]) if h["nll_score"] else None,
                        pred_next_lat=float(h["pred_next_lat"]) if h["pred_next_lat"] else None,
                        pred_next_lon=float(h["pred_next_lon"]) if h["pred_next_lon"] else None,
                        observed_at=h["observed_at"] or None,
                        computed_at=h["computed_at"],
                        latency_ms=float(h["latency_ms"]) if h["latency_ms"] else None,
                    )
                )
        if not views:
            rows = await asyncio.to_thread(AiAnalysisHistory(resolved_db_path()).latest_per_vessel)
            for row in rows:
                alert = row.get("alert_level")
                views.append(
                    AnalysisView(
                        model=str(row.get("model") or "transformer"),
                        mmsi=str(row["mmsi"]),
                        status=str(row.get("status") or "ok"),
                        alert_level=alert,
                        reason=row.get("reason"),
                        reason_ko=row.get("reason"),
                        accepted=(alert == "normal") if alert else None,
                        nll_score=row.get("nll_score"),
                        pred_next_lat=row.get("pred_next_lat"),
                        pred_next_lon=row.get("pred_next_lon"),
                        observed_at=row.get("observed_at_utc"),
                        computed_at=str(row.get("computed_at_utc") or ""),
                        latency_ms=row.get("latency_ms"),
                    )
                )
        return LiveAnalysisResponse(analyses=views)

    @application.get("/v1/ais/analysis/history")
    async def live_ais_analysis_history(mmsi: str, limit: int = 50) -> dict:
        if not mmsi.isdigit() or not 1 <= limit <= 500:
            raise HTTPException(status_code=422, detail="invalid mmsi or limit")
        rows = await asyncio.to_thread(AiAnalysisHistory(resolved_db_path()).recent, mmsi, limit)
        return {"source_mode": "live", "mmsi": mmsi, "rows": rows}

    started_at = datetime.now(timezone.utc)

    @application.get("/v1/ops/health")
    async def ops_health_summary() -> dict:
        now = datetime.now(timezone.utc)
        history_summary = None
        try:
            history_summary = await asyncio.to_thread(
                AiAnalysisHistory(resolved_db_path()).summary, now - ops_health.WINDOW
            )
        except sqlite3.Error:
            history_summary = None
        ai_url = os.environ.get("POPO_AI_URL", "").strip() or DEFAULT_AI_URL
        return await ops_health.collect(
            now=now,
            backend_started=started_at,
            redis_client=redis_client,
            ai_base_url=ai_url,
            ais_status=ais_collector.status if ais_collector else ais_status,
            publish_errors=ais_collector.publish_error_count if ais_collector else None,
            history_summary=history_summary,
        )

    @application.get("/ops", response_class=HTMLResponse)
    def ops_page() -> str:
        return OPS_PAGE

    @application.get("/v1/ops/ping")
    def ops_ping() -> dict[str, Literal["popo-backend"]]:
        return {"service": "popo-backend"}

    @application.post("/v1/simulation/recommendation-record", response_model=OperationResult)
    def simulate_recommendation_record(data: RecommendationInput) -> OperationResult:
        try:
            return simulate_operation(data, datetime.now(timezone.utc))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @application.post("/v1/simulation/incident-record", response_model=OperationResult)
    def simulate_incident_record(data: IncidentInput) -> OperationResult:
        try:
            return simulate_operation(data, datetime.now(timezone.utc))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @application.post("/v1/simulation/ais-position", response_model=AisSimulationResult)
    def simulate_ais_position(report: AisStreamPosition) -> AisSimulationResult:
        return inspect_position(report, datetime.now(timezone.utc))

    @application.post("/v1/simulation/ais-track-validation", response_model=AisTrackResult)
    def simulate_ais_track_validation(data: AisTrackInput) -> AisTrackResult:
        return validate_ais_track(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/ais-analysis", response_model=AisAnalysisResult)
    def simulate_ais_analysis(data: AisAnalysisInput) -> AisAnalysisResult:
        return analyze_ais(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/alerts", response_model=AlertsResult)
    def simulate_alerts(data: AlertsInput) -> AlertsResult:
        return build_alerts(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/jit", response_model=JitResult)
    def simulate_jit(data: JitInput) -> JitResult:
        return calculate_jit(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/eta", response_model=EtaResult)
    def simulate_eta(data: EtaInput) -> EtaResult:
        return calculate_eta(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/reliability", response_model=ReliabilityResult)
    def simulate_reliability(data: ReliabilityInput) -> ReliabilityResult:
        return score_reliability(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/berth-recommendation", response_model=BerthResult)
    def simulate_berth_recommendation(data: BerthInput) -> BerthResult:
        return recommend_berth(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/vsr-check", response_model=VsrResult)
    def simulate_vsr_check(data: VsrInput) -> VsrResult:
        return check_vsr(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/kpis", response_model=KpiResult)
    def simulate_kpis(data: KpiInput) -> KpiResult:
        return calculate_kpis(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/berth-timeline", response_model=TimelineResult)
    def simulate_berth_timeline(data: TimelineInput) -> TimelineResult:
        return build_timeline(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/arrival-order", response_model=ArrivalOrderResult)
    def simulate_arrival_order(data: ArrivalOrderInput) -> ArrivalOrderResult:
        return optimize_arrival_order(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/reoptimization", response_model=ReoptimizationResult)
    def simulate_reoptimization(data: ReoptimizationInput) -> ReoptimizationResult:
        return reoptimize(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/vessel-track", response_model=TrackResult)
    def simulate_vessel_track(data: TrackInput) -> TrackResult:
        return sample_track(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/fleet", response_model=FleetResult)
    def simulate_fleet(data: FleetInput) -> FleetResult:
        return generate_fleet(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/vessel-map", response_model=VesselMapResult)
    def simulate_vessel_map(data: VesselMapInput) -> VesselMapResult:
        return build_vessel_map(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/vessel-details", response_model=VesselDetailsResult)
    def simulate_vessel_details(data: VesselDetailsInput) -> VesselDetailsResult:
        return analyze_vessel(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/vessel-history", response_model=VesselHistoryResult)
    def simulate_vessel_history(data: VesselHistoryInput) -> VesselHistoryResult:
        return query_vessel_history(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/vessel-decision", response_model=VesselDecisionResult)
    def simulate_vessel_decision(data: VesselDecisionInput) -> VesselDecisionResult:
        return simulate_decision(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/current-vessel-decision", response_model=CurrentDecisionResult)
    def simulate_current_vessel_decision(data: CurrentDecisionInput) -> CurrentDecisionResult:
        return decide_with_current(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/cargo-prediction", response_model=CargoPredictionResult)
    def simulate_cargo_prediction(data: CargoPredictionInput) -> CargoPredictionResult:
        return predict_cargo_completion(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/cargo-impact", response_model=CargoImpactResult)
    def simulate_cargo_impact(data: CargoImpactInput) -> CargoImpactResult:
        return calculate_cargo_impact(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/radar-crosscheck", response_model=CrosscheckResult)
    def simulate_radar_crosscheck(data: CrosscheckInput) -> CrosscheckResult:
        return crosscheck(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/radar-objects", response_model=RadarBatchResult)
    def simulate_radar_objects(data: RadarBatchInput) -> RadarBatchResult:
        return ingest_radar_batch(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/sea-observation", response_model=SimulationResult)
    def simulate_sea_observation(record: SeaObservation) -> SimulationResult:
        return SimulationResult(
            data_kind="observation",
            schema_name="sea_observation",
            observed_at=parse_time(record.TM, "%Y%m%d%H%M", KST),
            data=record.model_dump(),
        )

    @application.post("/v1/simulation/marine-series", response_model=MarineSeriesResult)
    def simulate_marine_series(data: MarineSeriesInput) -> MarineSeriesResult:
        return latest_simulated_observation(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/ocean-current", response_model=CurrentResult)
    def simulate_ocean_current(data: CurrentInput) -> CurrentResult:
        return project_current(data, datetime.now(timezone.utc))

    @application.post("/v1/simulation/buoy-observation", response_model=SimulationResult)
    def simulate_buoy_observation(record: BuoyObservation) -> SimulationResult:
        return SimulationResult(
            data_kind="observation",
            schema_name="buoy_observation",
            observed_at=parse_time(record.TM, "%Y%m%d%H%M", KST),
            data=record.model_dump(),
        )

    @application.post("/v1/simulation/sea-forecast", response_model=SimulationResult)
    def simulate_sea_forecast(record: SeaForecast) -> SimulationResult:
        return SimulationResult(data_kind="forecast", schema_name="sea_forecast", data=record.model_dump())

    @application.post("/v1/simulation/sea-forecast-page", response_model=SimulationResult)
    def simulate_sea_forecast_page(record: SeaForecastPage) -> SimulationResult:
        return SimulationResult(data_kind="forecast", schema_name="sea_forecast", data=record.model_dump())

    @application.post("/v1/simulation/small-zone-forecast", response_model=SimulationResult)
    def simulate_small_zone_forecast(record: SmallZoneForecast) -> SimulationResult:
        return SimulationResult(
            data_kind="forecast",
            schema_name="small_zone_forecast",
            forecast_issued_at=parse_time(record.tma_fc, "%Y%m%d%H", timezone.utc),
            forecast_valid_at=parse_time(record.tma_ef, "%Y%m%d%H", timezone.utc),
            data=record.model_dump(),
        )

    @application.get("/v1/marine-observation", response_model=MarineResponse)
    def get_marine_observation() -> MarineResponse:
        result = get_latest() if get_latest else collector.last_result if collector else None
        if result is None:
            return MarineResponse(
                status="unavailable", attempted_at=None, observation=None, reason="not_configured"
            )
        now = clock() if clock else datetime.now(timezone.utc)
        attempt = result.attempted_at
        if (
            now.tzinfo is None
            or now.utcoffset() is None
            or attempt.tzinfo is None
            or attempt.utcoffset() is None
            or attempt > now
        ):
            return MarineResponse(
                status="unavailable", attempted_at=None, observation=None, reason="invalid_collection_time"
            )
        if result.status != "available" or result.observation is None:
            return MarineResponse(
                status="unavailable",
                attempted_at=attempt,
                observation=None,
                reason="collection_failed",
            )
        if now - attempt >= INTERVAL:
            return MarineResponse(
                status="unavailable", attempted_at=attempt, observation=None, reason="collection_overdue"
            )
        return MarineResponse(
            status="available",
            attempted_at=result.attempted_at,
            observation=ObservationResponse.model_validate(result.observation, from_attributes=True),
            reason=None,
        )

    return application


app = create_app()
