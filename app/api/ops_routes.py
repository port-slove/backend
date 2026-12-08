"""Dynamic operational API routes: berth timeline, recommendation history, and captain responses."""

from datetime import datetime, timedelta, timezone
from typing import Callable, Literal

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.api.auth_routes import _extract_token
from app.auth import TokenError, UserStore, decode_access_token, get_auth_secret
from app.ops_store import DispatchRecord, OpsStore

KST = timezone(timedelta(hours=9))

STATUS_KO: dict[str, str] = {
    "accepted": "수용",
    "adjustment_requested": "조정 요청",
    "rejected": "수용 불가",
    "held": "자동 보류",
    "pending": "미응답",
}


class CaptainRespondRequest(BaseModel):
    option: Literal["accept", "adjust", "reject"]
    note: str | None = Field(default=None, max_length=200)


def _format_kst_hhmm(iso_str: str) -> str:
    dt = datetime.fromisoformat(iso_str).astimezone(KST)
    return dt.strftime("%H:%M")


def _to_history_row(rec: DispatchRecord) -> dict:
    speed_text = (
        f"{rec.current_speed_kn:.1f} kn 유지"
        if abs(rec.current_speed_kn - rec.recommended_speed_kn) < 0.05
        else f"{rec.current_speed_kn:.1f} → {rec.recommended_speed_kn:.1f} kn"
    )
    if rec.status == "held":
        speed_text = "—"
    return {
        "id": rec.id,
        "sent_at": _format_kst_hhmm(rec.sent_at_utc),
        "sent_at_utc": rec.sent_at_utc,
        "name": rec.vessel_name,
        "mmsi": rec.mmsi,
        "recommendation": speed_text,
        "target_eta": "—" if rec.status == "held" else rec.target_eta,
        "result": STATUS_KO[rec.status],
        "response": f"{rec.response_minutes}분" if rec.response_minutes is not None else "—",
        "owner": rec.owner_name,
        "note": rec.note,
    }


def register_ops_routes(
    app: FastAPI,
    *,
    db_path: Callable[[], str],
    clock: Callable[[], datetime],
    auth_secret: str | None = None,
) -> None:
    def get_ops() -> OpsStore:
        store = OpsStore(db_path())
        store.ensure_seeded(clock())
        return store

    def current_user_mmsi(request: Request) -> int | None:
        token = _extract_token(request)
        if not token:
            return None
        try:
            payload = decode_access_token(token, secret=get_auth_secret(auth_secret), now=clock())
            user_id = int(str(payload["sub"]))
        except (TokenError, ValueError):
            return None
        user = UserStore(db_path()).get_by_id(user_id)
        return user.vessel_mmsi if user else None

    @app.get("/v1/ops/berth-timeline", tags=["ops"])
    def get_berth_timeline():
        return {"berths": get_ops().get_berth_timeline()}

    @app.get("/v1/ops/recommendations/history", tags=["ops"])
    def get_recommendation_history():
        records = get_ops().list_dispatches()
        total = len(records)
        accepted = sum(1 for r in records if r.status == "accepted")
        adjusted = sum(1 for r in records if r.status == "adjustment_requested")
        rejected = sum(1 for r in records if r.status == "rejected")
        pending = sum(1 for r in records if r.status == "pending")
        resp_mins = [r.response_minutes for r in records if r.response_minutes is not None]
        avg_min = round(sum(resp_mins) / len(resp_mins)) if resp_mins else 0
        fuel_total = sum(r.fuel_saved_t for r in records if r.status == "accepted")
        co2_total = sum(r.co2_saved_t for r in records if r.status == "accepted")
        accept_rate = round((accepted / total) * 100) if total > 0 else 0

        stats = [
            {"label": "보낸 권고", "value": str(total), "unit": "건"},
            {"label": "수용", "value": str(accepted), "unit": "건", "sub": f"{accept_rate}%"},
            {"label": "조정 요청", "value": str(adjusted), "unit": "건"},
            {"label": "수용 불가", "value": str(rejected), "unit": "건"},
            {"label": "미응답", "value": str(pending), "unit": "건"},
            {"label": "평균 응답", "value": f"{avg_min}분" if resp_mins else "—"},
            {
                "label": "절감 연료",
                "value": f"{fuel_total:.1f}",
                "unit": "t",
                "sub": f"CO₂ {co2_total:.1f}t",
            },
        ]
        return {"stats": stats, "rows": [_to_history_row(r) for r in records]}

    @app.get("/v1/ops/captain/recommendation", tags=["ops"])
    def get_captain_recommendation(request: Request):
        ops = get_ops()
        mmsi = current_user_mmsi(request)
        active = ops.get_captain_dispatch(mmsi)
        all_rows = ops.list_dispatches()
        if active is None:
            return {"recommendation": None, "history": []}

        history = [
            {
                "time": _format_kst_hhmm(r.sent_at_utc),
                "label": f"{r.recommended_speed_kn:.1f} kn · {r.target_eta} · {STATUS_KO[r.status]}",
            }
            for r in all_rows[:5]
        ]

        return {
            "recommendation": {
                "id": active.id,
                "vessel_name": active.vessel_name,
                "imo": active.imo,
                "mmsi": active.mmsi,
                "berth": active.berth,
                "sender": {"org": active.sender_org, "person": active.owner_name},
                "received_at": _format_kst_hhmm(active.sent_at_utc),
                "recommended_speed": f"{active.recommended_speed_kn:.1f} kn",
                "current_speed": f"{active.current_speed_kn:.1f} kn",
                "speed_delta": f"{active.recommended_speed_kn - active.current_speed_kn:+.1f} kn",
                "target_eta": active.target_eta,
                "current_eta": active.eta,
                "distance_nm": f"{active.distance_nm:.1f} NM",
                "fuel_saved": f"{active.fuel_saved_t:.1f} t",
                "co2_saved": f"{active.co2_saved_t:.1f} t",
                "status": active.status,
                "note": active.note,
            },
            "history": history,
        }

    @app.post("/v1/ops/captain/recommendations/{dispatch_id}/respond", tags=["ops"])
    def respond_captain_recommendation(
        dispatch_id: int,
        body: CaptainRespondRequest,
    ):
        status_map: dict[str, Literal["accepted", "adjustment_requested", "rejected"]] = {
            "accept": "accepted",
            "adjust": "adjustment_requested",
            "reject": "rejected",
        }
        updated = get_ops().respond_dispatch(
            dispatch_id,
            status=status_map[body.option],
            note=body.note,
            now=clock(),
        )
        if updated is None:
            return JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content={"code": "DISPATCH_NOT_FOUND", "message": "권고 내역을 찾을 수 없습니다."},
            )
        return {
            "id": updated.id,
            "status": updated.status,
            "result_label": STATUS_KO[updated.status],
            "responded_at": _format_kst_hhmm(updated.responded_at_utc or updated.sent_at_utc),
            "note": updated.note,
        }
