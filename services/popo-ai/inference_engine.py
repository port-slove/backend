#!/usr/bin/env python3
"""Self-contained 2-tier AIS real-time anomaly inference engine (CPU-friendly for Rocky Linux 8.10, 2 vCPU / 4GB RAM).

Dependencies: torch (CPU-only), numpy. Zero dependency on pandas/sklearn/training scripts.
Combines:
- Layer 1 (CRITICAL): Deterministic physical rules (teleportation, SOG spikes, severe speed mismatch)
- Layer 2 (WARNING) : B200-trained 12-layer Causal Trajectory Transformer (location-agnostic -> works in Korean waters)
"""

import math
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

KNOT_TO_MPS = 1852.0 / 3600.0
METERS_PER_DEG_LAT = 111_132.0
# Same-vessel packets closer than this are rejected (not judged) so duplicates never reset a track.
MIN_PACKET_INTERVAL_S = 1.0

REASON_KO = {
    "out_of_order": "시각 역전 입력 (판정 제외, 궤적 유지)",
    "too_close": "동일 시각 근접 중복 입력 (판정 제외, 궤적 유지)",
    "teleport_speed": "비정상 순간이동 감지 (실제 이동속도 60kt 초과)",
    "stationary_sog_spike": "정지 상태 고속 스파이크 (실제 정지 중 SOG 25kt 이상 보고)",
    "severe_bracket_mismatch": "속도-위치 심각 불일치 (보고 속도 구간 20kt 이상 이탈)",
    "sustained_sog_mismatch": "정지 중 속도계 오류 의심 (실제 정지 상태이나 SOG 10kt 이상)",
    "trajectory_anomaly": "비정상 항적 패턴 감지 (AI 예측 궤적과 큰 괴리)",
    "normal": "정상 운항",
}


class CausalBlock(nn.Module):
    def __init__(self, d_model: int, n_heads: int, dropout: float):
        super().__init__()
        self.n_heads = n_heads
        self.head_dim = d_model // n_heads
        self.norm1 = nn.LayerNorm(d_model)
        self.qkv = nn.Linear(d_model, 3 * d_model, bias=False)
        self.proj = nn.Linear(d_model, d_model, bias=False)
        self.attn_drop = dropout
        self.resid_drop = nn.Dropout(dropout)

        self.norm2 = nn.LayerNorm(d_model)
        hidden = int(d_model * 8 / 3)
        hidden = ((hidden + 63) // 64) * 64
        self.w12 = nn.Linear(d_model, 2 * hidden, bias=False)
        self.w3 = nn.Linear(hidden, d_model, bias=False)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        B, T, C = x.shape
        h = self.norm1(x)
        qkv = self.qkv(h).view(B, T, 3, self.n_heads, self.head_dim)
        q, k, v = qkv.unbind(dim=2)
        q, k, v = q.transpose(1, 2), k.transpose(1, 2), v.transpose(1, 2)
        y = F.scaled_dot_product_attention(q, k, v, dropout_p=0.0, is_causal=True)
        y = y.transpose(1, 2).contiguous().view(B, T, C)
        x = x + self.resid_drop(self.proj(y))
        u, g = self.w12(self.norm2(x)).chunk(2, dim=-1)
        x = x + self.resid_drop(self.w3(F.silu(g) * u))
        return x


class AISTrajectoryTransformer(nn.Module):
    def __init__(
        self,
        in_dim: int,
        target_dim: int,
        vt_vocab_size: int,
        seq_len: int,
        d_model: int = 512,
        n_heads: int = 8,
        n_layers: int = 12,
        dropout: float = 0.1,
    ):
        super().__init__()
        self.seq_len = seq_len
        self.target_dim = target_dim
        self.in_proj = nn.Linear(in_dim, d_model)
        self.vt_emb = nn.Embedding(vt_vocab_size, d_model)
        self.pos_emb = nn.Parameter(torch.randn(1, seq_len, d_model) * 0.02)
        self.drop = nn.Dropout(dropout)
        self.blocks = nn.ModuleList([CausalBlock(d_model, n_heads, dropout) for _ in range(n_layers)])
        self.final_norm = nn.LayerNorm(d_model)
        self.head = nn.Linear(d_model, 2 * target_dim)

    def forward(self, x: torch.Tensor, vt_id: torch.Tensor):
        B, T, _ = x.shape
        h = self.in_proj(x) + self.vt_emb(vt_id).unsqueeze(1) + self.pos_emb[:, :T, :]
        h = self.drop(h)
        for blk in self.blocks:
            h = blk(h)
        mu, log_var = self.head(self.final_norm(h)).chunk(2, dim=-1)
        log_var = torch.clamp(log_var, min=-4.5, max=3.0)
        return mu, log_var


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rlat1, rlat2 = math.radians(lat1), math.radians(lat2)
    dlon = math.radians(((lon2 - lon1 + 180.0) % 360.0) - 180.0)
    a = math.sin((rlat2 - rlat1) / 2.0) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2.0) ** 2
    return 2.0 * 6_371_008.8 * math.asin(min(1.0, math.sqrt(max(0.0, a))))


def parse_timestamp_utc(ts: Any) -> datetime:
    if isinstance(ts, datetime):
        return ts if ts.tzinfo is not None else ts.replace(tzinfo=timezone.utc)
    s = str(ts).strip()
    if s.endswith(" UTC"):
        s = s[:-4].strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


@dataclass
class TrackPoint:
    ts: datetime
    lat: float
    lon: float
    sog: float
    cog: Optional[float]
    vessel_type: int
    feature_vec: np.ndarray


class AISAnomalyEngine:
    """Stateful real-time 2-tier AIS anomaly detector for production backends."""

    def __init__(
        self,
        checkpoint_path: str | Path,
        cpu_threads: int = 2,
        warning_threshold_nll: Optional[float] = None,
        gap_seconds: float = 1800.0,
        max_vessels: int = 2000,
    ):
        torch.set_num_threads(max(1, int(cpu_threads)))
        # weights_only=True: the checkpoint holds only tensors and plain containers, so loading cannot run pickled code.
        ckpt = torch.load(str(checkpoint_path), map_location="cpu", weights_only=True)
        self.meta = ckpt["meta"]
        self.model_cfg = ckpt["model_cfg"]
        self.seq_len = int(self.meta["seq_len"])
        self.location_agnostic = bool(self.meta.get("location_agnostic", True))
        self.target_indices = list(self.meta["target_indices"])
        self.vt_vocab = {str(k): int(v) for k, v in self.meta["vt_vocab"].items()}
        self.threshold_nll = (
            float(warning_threshold_nll)
            if warning_threshold_nll is not None
            else float(ckpt["warning_threshold_nll"])
        )
        self.gap_seconds = float(gap_seconds)
        self.max_vessels = int(max_vessels)

        self.model = AISTrajectoryTransformer(**self.model_cfg)
        self.model.load_state_dict(ckpt["state_dict"])
        self.model.eval()

        # Per-MMSI rolling history of last seq_len TrackPoints
        self.tracks: dict[str, deque[TrackPoint]] = {}
        self.accepted_count = 0
        self.rejected_count = 0

    def reset(self, mmsi: Optional[str] = None) -> None:
        if mmsi is None:
            self.tracks.clear()
        else:
            self.tracks.pop(str(mmsi), None)

    def _check_layer1(
        self, dt: float, sog: float, sog_prev: float, calc_speed: float
    ) -> tuple[bool, str, float, float]:
        denom_v2 = max(sog, calc_speed, 5.0)
        speed_diff_v2 = abs(calc_speed - sog) / denom_v2
        sog_lo = min(sog_prev, sog)
        sog_hi = max(sog_prev, sog)
        bracket_err = max(0.0, calc_speed - sog_hi, sog_lo - calc_speed)

        if calc_speed > 60.0:
            return True, "teleport_speed", speed_diff_v2, bracket_err
        if sog >= 25.0 and calc_speed <= 3.0 and dt >= 30.0:
            return True, "stationary_sog_spike", speed_diff_v2, bracket_err
        if bracket_err >= 20.0 and speed_diff_v2 >= 0.5:
            return True, "severe_bracket_mismatch", speed_diff_v2, bracket_err
        if sog >= 10.0 and calc_speed <= 1.0 and bracket_err >= 10.0 and dt >= 30.0:
            return True, "sustained_sog_mismatch", speed_diff_v2, bracket_err
        return False, "", speed_diff_v2, bracket_err

    def _build_feature_vec(
        self,
        ts: datetime,
        lat: float,
        lon: float,
        sog: float,
        cog: Optional[float],
        prev: Optional[TrackPoint],
        dt: float,
        calc_speed: float,
    ) -> np.ndarray:
        cos_lat = math.cos(math.radians(lat))
        if prev is None:
            dlat_km = 0.0
            dlon_km = 0.0
            rot_clean = 0.0
        else:
            dlat_km = max(-10.0, min(10.0, (lat - prev.lat) * (METERS_PER_DEG_LAT / 1000.0)))
            dlon_km = max(-10.0, min(10.0, (lon - prev.lon) * (METERS_PER_DEG_LAT * cos_lat / 1000.0)))
            if cog is not None and prev.cog is not None and dt >= 1.0 and not (sog < 1.5 and calc_speed < 1.5):
                dcog = ((cog - prev.cog + 180.0) % 360.0) - 180.0
                rot_clean = max(-5.0, min(5.0, dcog / dt)) / 2.0
            else:
                rot_clean = 0.0

        sog_norm = max(0.0, min(60.0, sog)) / 30.0
        calc_norm = max(0.0, min(60.0, calc_speed)) / 30.0
        if cog is not None and 0.0 <= cog < 360.0:
            rad = math.radians(cog)
            sin_cog, cos_cog = math.sin(rad), math.cos(rad)
        else:
            sin_cog, cos_cog = 0.0, 0.0

        log_dt = math.log1p(max(1.0, min(1800.0, dt))) / 7.5
        hour_rad = 2.0 * math.pi * (ts.hour + ts.minute / 60.0) / 24.0
        sin_h, cos_h = math.sin(hour_rad), math.cos(hour_rad)

        vec = [dlat_km, dlon_km, sog_norm, calc_norm, sin_cog, cos_cog, rot_clean, log_dt, sin_h, cos_h]
        if not self.location_agnostic:
            st = self.meta["stats"]
            lat_n = (lat - st["lat_center"]) / max(st["lat_scale"], 1e-4)
            lon_n = (lon - st["lon_center"]) / max(st["lon_scale"], 1e-4)
            vec = [lat_n, lon_n] + vec
        return np.array(vec, dtype=np.float32)

    def _rejected(
        self, mmsi_str: str, ts: datetime, lat_f: float, lon_f: float, reason: str, track_points: int
    ) -> dict[str, Any]:
        """Response for a packet that was not judged. alert_level is null: no NORMAL is implied."""
        return {
            "accepted": False,
            "mmsi": mmsi_str,
            "timestamp": ts.isoformat(),
            "lat": lat_f,
            "lon": lon_f,
            "sog_kt": None,
            "calc_speed_kt": None,
            "delta_t_s": None,
            "delta_dist_m": None,
            "speed_bracket_err_kt": None,
            "alert_level": None,
            "reason": reason,
            "reason_ko": REASON_KO[reason],
            "nll_score": None,
            "threshold_nll": round(self.threshold_nll, 4),
            "pred_pos_err_m": None,
            "pred_next_lat": None,
            "pred_next_lon": None,
            "track_points": track_points,
        }

    def predict_one(
        self,
        mmsi: str,
        timestamp: Any,
        lat: float,
        lon: float,
        sog: float = 0.0,
        cog: Optional[float] = None,
        vessel_type: int = -1,
    ) -> dict[str, Any]:
        """Ingest one AIS observation for a vessel and return real-time anomaly assessment."""
        mmsi_str = str(mmsi).strip()
        ts = parse_timestamp_utc(timestamp)
        lat_f, lon_f = float(lat), float(lon)
        sog_f = float(sog) if (sog is not None and math.isfinite(float(sog)) and 0.0 <= float(sog) < 102.2) else 0.0
        cog_f = float(cog) if (cog is not None and math.isfinite(float(cog)) and 0.0 <= float(cog) < 360.0) else None
        vt_int = int(vessel_type) if vessel_type is not None else -1

        hist = self.tracks.get(mmsi_str)
        prev = hist[-1] if hist else None
        dt = (ts - prev.ts).total_seconds() if prev is not None else 60.0
        if prev is not None and dt < MIN_PACKET_INTERVAL_S:
            # Out-of-order (dt <= 0) or near-duplicate: reject without touching the track.
            self.rejected_count += 1
            reason = "out_of_order" if dt <= 0.0 else "too_close"
            return self._rejected(mmsi_str, ts, lat_f, lon_f, reason, len(hist))

        if hist is None:
            if len(self.tracks) >= self.max_vessels:
                # Evict oldest inserted vessel to cap memory on 4GB VMs
                self.tracks.pop(next(iter(self.tracks)))
            hist = deque(maxlen=self.seq_len)
            self.tracks[mmsi_str] = hist

        if prev is not None and dt > self.gap_seconds:
            # >30min gap -> start fresh segment
            hist.clear()
            prev = None
            dt = 60.0
        self.accepted_count += 1

        if prev is not None:
            dist_m = haversine_m(prev.lat, prev.lon, lat_f, lon_f)
            calc_speed = (dist_m / dt) / KNOT_TO_MPS
            l1_crit, l1_reason, speed_diff_v2, bracket_err = self._check_layer1(dt, sog_f, prev.sog, calc_speed)
        else:
            dist_m = 0.0
            calc_speed = sog_f
            l1_crit, l1_reason, _speed_diff_v2, bracket_err = False, "", 0.0, 0.0

        fvec = self._build_feature_vec(ts, lat_f, lon_f, sog_f, cog_f, prev, dt, calc_speed)
        hist.append(TrackPoint(ts, lat_f, lon_f, sog_f, cog_f, vt_int, fvec))

        nll_score: Optional[float] = None
        pred_pos_err_m: Optional[float] = None
        pred_next_lat: Optional[float] = None
        pred_next_lon: Optional[float] = None
        l2_warn = False

        if len(hist) >= 2:
            arr = np.stack([p.feature_vec for p in hist], axis=0)  # (L, D), L <= 32
            x_in = torch.from_numpy(arr[:-1]).unsqueeze(0)          # (1, L-1, D)
            x_tgt = torch.from_numpy(arr[1:, self.target_indices]).unsqueeze(0)
            vt_id = torch.tensor([self.vt_vocab.get(str(vt_int), 0)], dtype=torch.long)

            with torch.no_grad():
                mu, lv = self.model(x_in, vt_id)
                mu_f, lv_f, tgt_f = mu.float(), lv.float(), x_tgt.float()
                var_f = lv_f.exp()
                step_nll = (0.5 * (lv_f + (tgt_f - mu_f).pow(2) / var_f)).mean(dim=-1)  # (1, L-1)
                nll_score = float(step_nll[0, -min(4, step_nll.shape[1]) :].mean().item())
                dlat_err_m = (mu_f[0, -1, 0] - tgt_f[0, -1, 0]).item() * 1000.0
                dlon_err_m = (mu_f[0, -1, 1] - tgt_f[0, -1, 1]).item() * 1000.0
                pred_pos_err_m = float(math.hypot(dlat_err_m, dlon_err_m))

                # Also predict next position from full current window (up to 31 steps)
                x_full = torch.from_numpy(arr[-self.model_cfg["seq_len"] :]).unsqueeze(0)
                mu_next, _ = self.model(x_full, vt_id)
                next_dlat_km = float(mu_next[0, -1, 0].item())
                next_dlon_km = float(mu_next[0, -1, 1].item())
                cos_lat = max(0.1, math.cos(math.radians(lat_f)))
                pred_next_lat = round(lat_f + (next_dlat_km * 1000.0) / METERS_PER_DEG_LAT, 6)
                pred_next_lon = round(lon_f + (next_dlon_km * 1000.0) / (METERS_PER_DEG_LAT * cos_lat), 6)

            l2_warn = nll_score > self.threshold_nll

        if l1_crit:
            level = "CRITICAL"
            reason = l1_reason
        elif l2_warn:
            level = "WARNING"
            reason = "trajectory_anomaly"
        else:
            level = "NORMAL"
            reason = "normal"

        return {
            "accepted": True,
            "mmsi": mmsi_str,
            "timestamp": ts.isoformat(),
            "lat": lat_f,
            "lon": lon_f,
            "sog_kt": round(sog_f, 2),
            "calc_speed_kt": round(calc_speed, 2),
            "delta_t_s": round(dt, 1),
            "delta_dist_m": round(dist_m, 1),
            "speed_bracket_err_kt": round(bracket_err, 2),
            "alert_level": level,
            "reason": reason,
            "reason_ko": REASON_KO.get(reason, reason),
            "nll_score": round(nll_score, 4) if nll_score is not None else None,
            "threshold_nll": round(self.threshold_nll, 4),
            "pred_pos_err_m": round(pred_pos_err_m, 1) if pred_pos_err_m is not None else None,
            "pred_next_lat": pred_next_lat,
            "pred_next_lon": pred_next_lon,
            "track_points": len(hist),
        }
