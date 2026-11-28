#!/usr/bin/env python3
"""Lightweight FastAPI real-time AIS anomaly detection server for Rocky Linux 8.10 (2 vCPU / 4GB RAM).

Run:
  MODEL_PATH=./transformer_b200.pt uvicorn server:app --host 0.0.0.0 --port 8000
"""

import os
from pathlib import Path
from typing import Optional

from fastapi import FastAPI
from pydantic import BaseModel, Field

from inference_engine import AISAnomalyEngine

MODEL_PATH = Path(os.environ.get("MODEL_PATH", Path(__file__).parent / "transformer_b200.pt"))
CPU_THREADS = int(os.environ.get("CPU_THREADS", "2"))

app = FastAPI(title="AIS 2-Tier Anomaly Detection API", version="2.0")
engine = AISAnomalyEngine(checkpoint_path=MODEL_PATH, cpu_threads=CPU_THREADS)


class AISPacket(BaseModel):
    mmsi: str = Field(..., examples=["440100001"])
    timestamp: str = Field(..., examples=["2026-11-25T06:00:00+00:00"])
    lat: float = Field(..., ge=-90.0, le=90.0, examples=[35.0512])
    lon: float = Field(..., ge=-180.0, le=180.0, examples=[129.0543])
    sog: float = Field(0.0, examples=[14.0])
    cog: Optional[float] = Field(None, examples=[85.0])
    vessel_type: int = Field(-1, examples=[70])


class AISBatchRequest(BaseModel):
    packets: list[AISPacket]


@app.get("/health")
def health():
    return {
        "status": "ok",
        "model": str(MODEL_PATH.name),
        "tracked_vessels": len(engine.tracks),
        "max_vessels": engine.max_vessels,
        "accepted_total": engine.accepted_count,
        "rejected_total": engine.rejected_count,
        "warning_threshold_nll": round(engine.threshold_nll, 4),
        "cpu_threads": CPU_THREADS,
    }


@app.post("/predict")
def predict(pkt: AISPacket):
    return engine.predict_one(
        mmsi=pkt.mmsi,
        timestamp=pkt.timestamp,
        lat=pkt.lat,
        lon=pkt.lon,
        sog=pkt.sog,
        cog=pkt.cog,
        vessel_type=pkt.vessel_type,
    )


@app.post("/predict_batch")
def predict_batch(req: AISBatchRequest):
    results = [
        engine.predict_one(
            mmsi=p.mmsi,
            timestamp=p.timestamp,
            lat=p.lat,
            lon=p.lon,
            sog=p.sog,
            cog=p.cog,
            vessel_type=p.vessel_type,
        )
        for p in req.packets
    ]
    return {"count": len(results), "results": results}


@app.post("/reset")
def reset(mmsi: Optional[str] = None):
    engine.reset(mmsi=mmsi)
    return {"status": "reset_ok", "mmsi": mmsi, "tracked_vessels": len(engine.tracks)}
