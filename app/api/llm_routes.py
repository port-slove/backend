"""XAI and LLM operational copilot endpoints for POPO API."""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Callable, Literal

from fastapi import FastAPI
from pydantic import BaseModel, Field

from app.ais_store import AisObservationStore
from app.llm_client import LlmGatewayClient
from app.mvp_core import evaluate_track
from app.ops_store import OpsStore
from app.xai import build_vessel_xai

ActionType = Literal["vts_radio", "radar_override", "false_positive", "coast_guard"]


class BriefingRequest(BaseModel):
    mmsi: int = Field(ge=1, le=999999999)


class ActionDraftRequest(BaseModel):
    mmsi: int = Field(ge=1, le=999999999)
    action_type: ActionType


class CaptainCopilotRequest(BaseModel):
    dispatch_id: int | None = None
    question: str = Field(min_length=1, max_length=500)
    proposed_speed_kn: float | None = Field(default=None, gt=0, le=50)


class ShiftReportRequest(BaseModel):
    shift_label: str = Field(default="금일 교대 관제", max_length=60)


class VesselFilterRequest(BaseModel):
    query: str = Field(min_length=1, max_length=200)


def _extract_json_block(text: str) -> dict | None:
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def register_llm_routes(
    app: FastAPI,
    *,
    db_path: Callable[[], str],
    clock: Callable[[], datetime],
    llm_client: LlmGatewayClient | None = None,
) -> None:
    def get_llm() -> LlmGatewayClient:
        return llm_client or LlmGatewayClient()

    @app.get("/v1/ops/vessels/{mmsi}/xai", tags=["xai"])
    def get_vessel_xai(mmsi: int):
        return build_vessel_xai(mmsi, db_path=db_path())

    @app.post("/v1/llm/reliability-briefing", tags=["llm"])
    def generate_reliability_briefing(body: BriefingRequest):
        xai = build_vessel_xai(body.mmsi, db_path=db_path())
        store = AisObservationStore(db_path())
        obs = [o for o in store.recent_observations("incheon", 30) if o.mmsi == body.mmsi][-30:]
        if not obs:
            obs = [o for o in store.recent_observations("busan", 30) if o.mmsi == body.mmsi][-30:]
        eval_res = evaluate_track(obs) if obs else {"score": 100, "status": "ok", "reasons": []}

        top = xai["contributions"][0]
        ellipse = xai["prediction_ellipse"]
        spike_step = xai["spike_step"]
        spike_delta = xai["spike_delta"]

        if eval_res["status"] == "alert" or ellipse["outside_95_ci"]:
            default_action: ActionType = "vts_radio"
            action_label = "VTS 무선 확인 요청"
        else:
            default_action = "false_positive"
            action_label = "오탐 처리"

        fallback_briefing = (
            f"MMSI {body.mmsi} 선박은 신뢰도 {eval_res['score']}점이며, "
            f"{top['label']}({top['pct']}%) 요인이 가장 큽니다. "
            f"시점 {spike_step}분 부근 이상 변화(+{spike_delta})와 "
            f"예측 신뢰 반경({ellipse['radius_m']}m) 대비 {ellipse['deviation_m']}m 이탈을 고려해 "
            f"'{action_label}'을 우선 권고합니다."
        )

        llm = get_llm()
        result = llm.complete(
            system_prompt=(
                "너는 항만 VTS 관제 AI 어시스턴트다. 제공된 XAI 수치만 근거로 한국어 2문장 이내로 "
                "간결하고 명확한 이상 브리핑을 작성하라. 없는 숫자를 지어내지 마라."
            ),
            user_prompt=json.dumps(
                {"mmsi": body.mmsi, "reliability": eval_res, "xai": xai},
                ensure_ascii=False,
            ),
            fallback_text=fallback_briefing,
        )
        return {
            "mmsi": body.mmsi,
            "briefing": result.content,
            "recommended_action": default_action,
            "recommended_action_label": action_label,
            "source_mode": result.source_mode,
            "model": result.model,
        }

    @app.post("/v1/llm/action-draft", tags=["llm"])
    def generate_action_draft(body: ActionDraftRequest):
        xai = build_vessel_xai(body.mmsi, db_path=db_path())
        top = xai["contributions"][0]
        ellipse = xai["prediction_ellipse"]

        templates: dict[ActionType, str] = {
            "vts_radio": (
                f"[VTS VHF 교신 초안] MMSI {body.mmsi}, 인천 VTS입니다. "
                f"귀선 최근 항적에서 {top['label']}({top['pct']}%) 및 예측 범위 대비 "
                f"{ellipse['deviation_m']}m 이탈이 감지되었습니다. 현재 위치와 침로·속력을 재확인 바랍니다."
            ),
            "radar_override": (
                f"[레이더 대체 판단 메모] MMSI {body.mmsi} AIS 신호에서 {top['label']}({top['pct']}%) 이상이 "
                f"확인되어 레이더 추적 위치 기준으로 입항 권고를 재계산합니다."
            ),
            "false_positive": (
                f"[오탐 처리 메모] MMSI {body.mmsi} {top['label']}({top['pct']}%) 알람 확인 결과 "
                "정상 항로 내 일시적 변침으로 판단되어 경고를 종결합니다."
            ),
            "coast_guard": (
                f"[해양경찰 통보 초안] MMSI {body.mmsi} 선박이 AI 예측 신뢰 반경({ellipse['radius_m']}m)을 "
                f"{ellipse['deviation_m']}m 이탈({top['label']} {top['pct']}%)하여 비정상 항적으로 통보합니다."
            ),
        }
        fallback = templates[body.action_type]

        llm = get_llm()
        result = llm.complete(
            system_prompt=(
                "너는 항만 VTS 관제실 교신·보고서 작성 보조 AI다. "
                "선택된 조치 유형과 XAI 데이터를 바탕으로 실무에 바로 붙여넣을 수 있는 간결한 한국어 초안 1개를 작성하라."
            ),
            user_prompt=json.dumps(
                {"mmsi": body.mmsi, "action_type": body.action_type, "xai": xai},
                ensure_ascii=False,
            ),
            fallback_text=fallback,
        )
        return {
            "mmsi": body.mmsi,
            "action_type": body.action_type,
            "draft": result.content,
            "source_mode": result.source_mode,
            "model": result.model,
        }

    @app.post("/v1/llm/captain-copilot", tags=["llm"])
    def captain_copilot(body: CaptainCopilotRequest):
        ops = OpsStore(db_path())
        ops.ensure_berths_seeded()
        dispatches = ops.list_dispatches()
        dispatch = next(
            (d for d in dispatches if body.dispatch_id is None or d.id == body.dispatch_id),
            dispatches[0] if dispatches else None,
        )

        vessel_name = dispatch.vessel_name if dispatch else "인천항 입항 예정 선박"
        berth = dispatch.berth if dispatch else "B2"
        current_speed_kn = dispatch.current_speed_kn if dispatch else 14.0
        recommended_speed_kn = dispatch.recommended_speed_kn if dispatch else 11.8
        eta = dispatch.eta if dispatch else "14:20 KST"
        target_eta = dispatch.target_eta if dispatch else "15:00 KST"
        distance_nm = dispatch.distance_nm if dispatch else 18.5
        fuel_saved_t = dispatch.fuel_saved_t if dispatch else 2.4
        co2_saved_t = dispatch.co2_saved_t if dispatch else 7.5

        speed_note = ""
        if body.proposed_speed_kn is not None and body.proposed_speed_kn > 0 and recommended_speed_kn > 0:
            eta_hours = distance_nm / body.proposed_speed_kn
            rec_hours = distance_nm / recommended_speed_kn
            delta_min = round((eta_hours - rec_hours) * 60)
            speed_note = (
                f" 제안하신 {body.proposed_speed_kn:.1f} kn로 항해 시 권고 속도({recommended_speed_kn:.1f} kn) 대비 "
                f"도착 시각이 {delta_min:+d}분 변동됩니다."
            )

        fallback_answer = (
            f"{vessel_name}은 {berth} 선석 가용시각({target_eta})에 맞추기 위해 "
            f"{current_speed_kn:.1f} kn → {recommended_speed_kn:.1f} kn 감속이 권고되었습니다. "
            f"이를 수용하면 묘박 대기를 줄이고 연료 {fuel_saved_t:.1f} t(CO₂ {co2_saved_t:.1f} t)을 절감합니다."
            f"{speed_note}"
        )

        llm = get_llm()
        result = llm.complete(
            system_prompt=(
                "너는 선박 브리지(선장)를 지원하는 JIT 입항 코파일럿이다. "
                "제공된 선석 가용시각, 권고 속도, 연료·CO2 절감량을 근거로 선장의 질문에 한국어 2~3문장으로 명확히 답하라."
            ),
            user_prompt=json.dumps(
                {
                    "question": body.question,
                    "proposed_speed_kn": body.proposed_speed_kn,
                    "recommendation": {
                        "vessel_name": vessel_name,
                        "berth": berth,
                        "current_speed_kn": current_speed_kn,
                        "recommended_speed_kn": recommended_speed_kn,
                        "eta": eta,
                        "target_eta": target_eta,
                        "distance_nm": distance_nm,
                        "fuel_saved_t": fuel_saved_t,
                        "co2_saved_t": co2_saved_t,
                    },
                    "deterministic_note": speed_note.strip(),
                },
                ensure_ascii=False,
            ),
            fallback_text=fallback_answer,
        )
        return {
            "answer": result.content,
            "source_mode": result.source_mode,
            "model": result.model,
        }

    @app.post("/v1/llm/shift-report", tags=["llm"])
    def generate_shift_report(body: ShiftReportRequest):
        ops = OpsStore(db_path())
        ops.ensure_berths_seeded()
        records = ops.list_dispatches()

        total = len(records)
        accepted = sum(1 for r in records if r.status == "accepted")
        held = [r for r in records if r.status == "held"]
        pending = [r for r in records if r.status == "pending"]
        fuel_total = sum(r.fuel_saved_t for r in records if r.status == "accepted")
        co2_total = sum(r.co2_saved_t for r in records if r.status == "accepted")

        held_names = ", ".join(r.vessel_name for r in held) or "없음"
        pending_names = ", ".join(r.vessel_name for r in pending) or "없음"
        fallback_report = (
            f"### {body.shift_label} 인수인계 요약\n"
            f"- **총 발송 권고**: {total}건 (수용 {accepted}건)\n"
            f"- **누적 절감 성과**: 연료 {fuel_total:.1f} t · CO₂ {co2_total:.1f} t 감축\n"
            f"- **자동 보류 선박**: {held_names}\n"
            f"- **응답 대기 선박**: {pending_names}\n"
        )

        llm = get_llm()
        result = llm.complete(
            system_prompt=(
                "너는 항만 관제실 교대 인수인계 리포트를 작성하는 AI다. "
                "제공된 통계를 바탕으로 Markdown 형식의 간결한 인수인계 요약(제목 + 핵심 불릿 4개)을 작성하라."
            ),
            user_prompt=json.dumps(
                {
                    "shift_label": body.shift_label,
                    "total": total,
                    "accepted": accepted,
                    "fuel_saved_t": round(fuel_total, 1),
                    "co2_saved_t": round(co2_total, 1),
                    "held_vessels": [r.vessel_name for r in held],
                    "pending_vessels": [r.vessel_name for r in pending],
                },
                ensure_ascii=False,
            ),
            fallback_text=fallback_report,
        )
        return {
            "report": result.content,
            "source_mode": result.source_mode,
            "model": result.model,
        }

    @app.post("/v1/llm/vessel-filter", tags=["llm"])
    def parse_vessel_filter(body: VesselFilterRequest):
        q = body.query.strip()
        parsed_filter: dict[str, object] = {
            "status": "all",
            "max_score": None,
            "min_score": None,
            "keyword": "",
        }
        if any(word in q for word in ("검증", "이상", "경고", "위험")):
            parsed_filter["status"] = "verification_required"
        elif "묘박" in q or "정박" in q or "대기" in q:
            parsed_filter["status"] = "stationary"
        elif "항해" in q or "운항" in q:
            parsed_filter["status"] = "under_way"

        score_match = re.search(r"(\d{1,3})\s*점\s*(이하|미만)", q)
        if score_match:
            parsed_filter["max_score"] = int(score_match.group(1))
        min_match = re.search(r"(\d{1,3})\s*점\s*(이상|초과)", q)
        if min_match:
            parsed_filter["min_score"] = int(min_match.group(1))

        mmsi_match = re.search(r"\b(\d{9})\b", q)
        if mmsi_match:
            parsed_filter["keyword"] = mmsi_match.group(1)

        llm = get_llm()
        if llm.is_configured():
            result = llm.complete(
                system_prompt=(
                    "너는 선박 모니터링 검색 필터 파서다. 사용자 질의를 반드시 JSON 객체 1개로만 반환하라. "
                    '키: status ("all"|"under_way"|"stationary"|"verification_required"), '
                    "max_score (int|null), min_score (int|null), keyword (string)."
                ),
                user_prompt=q,
                fallback_text=json.dumps(parsed_filter, ensure_ascii=False),
                temperature=0.0,
            )
            extracted = _extract_json_block(result.content)
            if extracted is not None:
                for key in ("status", "max_score", "min_score", "keyword"):
                    if key in extracted:
                        parsed_filter[key] = extracted[key]
            source_mode = result.source_mode
            model = result.model
        else:
            source_mode = "fallback"
            model = llm.model

        return {
            **parsed_filter,
            "source_mode": source_mode,
            "model": model,
        }
