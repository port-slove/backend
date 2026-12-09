"""Dynamic operational API routes: berth timeline, recommendation history, and captain responses."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from typing import Callable, Literal
from uuid import UUID

from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.api.auth_routes import _auth_error, resolve_authenticated_user
from app.auth import DEFAULT_ADMIN_PASSWORD, Role, UserRecord, get_operational_auth_secret, verify_password
from app.ops_store import DispatchDraft, DispatchError, DispatchRecord, OpsStore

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


class DispatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    request_id: UUID
    source_mode: Literal["live"]
    port: Literal["incheon", "busan"] = "incheon"
    mmsi: int = Field(ge=100000000, le=999999999, strict=True)
    vessel_name: str | None = Field(default=None, max_length=120)
    imo: str | None = Field(default=None, max_length=24)
    berth: str | None = Field(default=None, max_length=40)
    current_speed_kn: float = Field(ge=0, le=60)
    recommended_speed_kn: float = Field(gt=0, le=60)
    eta: AwareDatetime
    target_eta: AwareDatetime
    distance_nm: float = Field(ge=0)
    fuel_saved_t: float
    co2_saved_t: float
    note: str | None = Field(default=None, max_length=200)

    @field_validator("eta", "target_eta")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def _target_after_eta(self):
        if self.target_eta < self.eta:
            raise ValueError("Target ETA must not precede current ETA")
        return self


@dataclass(frozen=True)
class DispatchReceipt:
    id: int
    mmsi: int
    status: str
    sent_at_utc: str
    target_eta_utc: str


DISPATCH_ERRORS = {
    "administrator_required": (403, "항만관리자 권한이 필요합니다."),
    "request_id_conflict": (409, "이 요청 ID는 다른 권고에 사용되었습니다."),
    "target_eta_elapsed": (409, "목표 도착 시각이 이미 지났습니다."),
    "verified_position_required": (409, "검증된 AIS 위치가 있어야 권고를 보낼 수 있습니다."),
    "fresh_position_required": (409, "최근 30분 이내의 AIS 위치가 필요합니다."),
    "already_responded": (409, "이미 응답한 권고입니다."),
}


def _dispatch_error(error: DispatchError) -> JSONResponse:
    key = str(error)
    status_code, message = DISPATCH_ERRORS[key]
    return _auth_error(status_code, key.upper(), message)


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
        "target_eta": "—" if rec.status == "held" else _format_kst_hhmm(rec.target_eta),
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
    def require_role(request: Request, role: Role) -> UserRecord | JSONResponse:
        secret = get_operational_auth_secret(auth_secret)
        if secret is None:
            return _auth_error(503, "AUTH_NOT_CONFIGURED", "운영 인증 키가 설정되어 있지 않습니다.")
        user, error = resolve_authenticated_user(request, db_path=db_path, secret=secret, now=clock())
        if error is not None:
            return error
        assert user is not None
        if user.role != role:
            return _auth_error(403, "FORBIDDEN", "이 작업에 필요한 권한이 없습니다.")
        if role == "admin" and verify_password(DEFAULT_ADMIN_PASSWORD, user.password_hash):
            return _auth_error(403, "DEFAULT_ADMIN_PASSWORD", "기본 관리자 비밀번호를 변경해야 합니다.")
        return user

    @app.get("/v1/ops/berth-timeline", tags=["ops"])
    def get_berth_timeline():
        store = OpsStore(db_path())
        store.ensure_berths_seeded()
        return {"berths": store.get_berth_timeline()}

    @app.post(
        "/v1/ops/recommendations",
        response_model=DispatchReceipt,
        status_code=201,
        responses={200: {"model": DispatchReceipt, "description": "Existing dispatch for the same request"}},
        tags=["ops"],
    )
    def dispatch_recommendation(body: DispatchRequest, request: Request, response: Response):
        user = require_role(request, "admin")
        if isinstance(user, JSONResponse):
            return user
        draft = DispatchDraft(
            **body.model_dump(exclude={"request_id", "source_mode"}),
            request_id=str(body.request_id),
            request_hash=sha256(body.model_dump_json().encode()).hexdigest(),
        )
        try:
            rec, created = OpsStore(db_path()).create_dispatch(draft, administrator_id=user.id, now=clock())
        except DispatchError as exc:
            return _dispatch_error(exc)
        response.status_code = 201 if created else 200
        return DispatchReceipt(rec.id, rec.mmsi, rec.status, rec.sent_at_utc, rec.target_eta)

    @app.get("/v1/ops/recommendations/history", tags=["ops"])
    def get_recommendation_history(request: Request, response: Response):
        user = require_role(request, "admin")
        if isinstance(user, JSONResponse):
            return user
        response.headers["Cache-Control"] = "no-store"
        records = OpsStore(db_path()).list_dispatches()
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
    def get_captain_recommendation(request: Request, response: Response):
        user = require_role(request, "captain")
        if isinstance(user, JSONResponse):
            return user
        response.headers["Cache-Control"] = "no-store"
        records = OpsStore(db_path()).list_dispatches(captain_id=user.id)
        if not records:
            return {"recommendation": None, "history": []}

        active, *previous = records
        history = [
            {
                "time": _format_kst_hhmm(r.sent_at_utc),
                "label": (
                    f"{r.recommended_speed_kn:.1f} kn · {_format_kst_hhmm(r.target_eta)} · {STATUS_KO[r.status]}"
                ),
            }
            for r in previous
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
                "target_eta": _format_kst_hhmm(active.target_eta),
                "target_eta_utc": active.target_eta,
                "current_eta": _format_kst_hhmm(active.eta),
                "current_eta_utc": active.eta,
                "received_at_utc": active.sent_at_utc,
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
        request: Request,
    ):
        user = require_role(request, "captain")
        if isinstance(user, JSONResponse):
            return user
        status_map: dict[str, Literal["accepted", "adjustment_requested", "rejected"]] = {
            "accept": "accepted",
            "adjust": "adjustment_requested",
            "reject": "rejected",
        }
        try:
            updated = OpsStore(db_path()).respond_dispatch(
                dispatch_id,
                captain_id=user.id,
                status=status_map[body.option],
                note=body.note,
                now=clock(),
            )
        except DispatchError as exc:
            return _dispatch_error(exc)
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
