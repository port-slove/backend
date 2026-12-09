"""Authentication API routes: signup, login, logout, current user, and admin role management."""

from datetime import datetime
from typing import Callable, Literal

from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from app.auth import (
    DEFAULT_TOKEN_TTL_SECONDS,
    DuplicateEmailError,
    Role,
    TokenError,
    UserRecord,
    UserStore,
    create_access_token,
    decode_access_token,
    get_auth_secret,
    get_operational_auth_secret,
    DEFAULT_ADMIN_PASSWORD,
    verify_password,
)

AUTH_COOKIE_NAME = "popo_access_token"


class SignupRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=80)
    vessel_mmsi: int | None = Field(default=None, ge=100000000, le=999999999)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if "@" not in normalized or "." not in normalized.split("@", 1)[1]:
            raise ValueError("올바른 이메일 형식이 아닙니다.")
        return normalized

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("이름을 입력해주세요.")
        return stripped


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class UpdateRoleRequest(BaseModel):
    role: Role
    vessel_mmsi: int | None = Field(default=None, ge=100000000, le=999999999)


class UserOut(BaseModel):
    id: int
    email: str
    name: str
    role: Role
    vessel_mmsi: int | None = None
    created_at_utc: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserOut


class LogoutResponse(BaseModel):
    status: Literal["ok"] = "ok"


def _to_user_out(user: UserRecord) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        name=user.name,
        role=user.role,
        vessel_mmsi=user.vessel_mmsi,
        created_at_utc=user.created_at_utc,
    )


def _auth_error(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"code": code, "message": message})


def _extract_token(request: Request) -> str | None:
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    cookie_token = request.cookies.get(AUTH_COOKIE_NAME, "").strip()
    return cookie_token or None


def resolve_authenticated_user(
    request: Request, *, db_path: Callable[[], str], secret: str, now: datetime
) -> tuple[UserRecord | None, JSONResponse | None]:
    token = _extract_token(request)
    if not token:
        return None, _auth_error(401, "UNAUTHENTICATED", "로그인이 필요합니다.")
    try:
        payload = decode_access_token(token, secret=secret, now=now)
        user_id = int(str(payload["sub"]))
    except (TokenError, ValueError):
        return None, _auth_error(401, "INVALID_TOKEN", "인증 토큰이 유효하지 않거나 만료되었습니다.")

    user = UserStore(db_path()).get_by_id(user_id)
    if user is None:
        return None, _auth_error(401, "USER_NOT_FOUND", "사용자를 찾을 수 없습니다.")
    return user, None


def _set_auth_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        max_age=DEFAULT_TOKEN_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        path="/",
    )


def register_auth_routes(
    app: FastAPI,
    *,
    db_path: Callable[[], str],
    clock: Callable[[], datetime],
    auth_secret: str | None = None,
) -> None:
    def get_store() -> UserStore:
        store = UserStore(db_path())
        store.ensure_default_admin(created_at=clock())
        return store

    def secret() -> str:
        return get_auth_secret(auth_secret)

    def resolve_user(request: Request) -> tuple[UserRecord | None, JSONResponse | None]:
        return resolve_authenticated_user(request, db_path=db_path, secret=secret(), now=clock())

    def require_admin(request: Request) -> tuple[UserRecord | None, JSONResponse | None]:
        user, err = resolve_user(request)
        if err is not None:
            return None, err
        assert user is not None
        if user.role != "admin":
            return None, _auth_error(
                status.HTTP_403_FORBIDDEN,
                "FORBIDDEN",
                "항만관리자 권한이 필요합니다.",
            )
        return user, None

    @app.post(
        "/v1/auth/signup",
        response_model=AuthResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["auth"],
    )
    def signup(body: SignupRequest, response: Response):
        store = get_store()
        try:
            user = store.create_user(
                email=body.email,
                password=body.password,
                name=body.name,
                role="captain",
                vessel_mmsi=body.vessel_mmsi,
                created_at=clock(),
            )
        except DuplicateEmailError:
            return _auth_error(
                status.HTTP_409_CONFLICT,
                "EMAIL_ALREADY_EXISTS",
                "이미 가입된 이메일입니다.",
            )

        token = create_access_token(
            user_id=user.id,
            email=user.email,
            role=user.role,
            secret=secret(),
            now=clock(),
        )
        _set_auth_cookie(response, token)
        return AuthResponse(access_token=token, user=_to_user_out(user))

    @app.post("/v1/auth/login", response_model=AuthResponse, tags=["auth"])
    def login(body: LoginRequest, response: Response):
        store = get_store()
        user = store.get_by_email(body.email)
        if user is None or not verify_password(body.password, user.password_hash):
            return _auth_error(
                status.HTTP_401_UNAUTHORIZED,
                "INVALID_CREDENTIALS",
                "이메일 또는 비밀번호가 올바르지 않습니다.",
            )

        token = create_access_token(
            user_id=user.id,
            email=user.email,
            role=user.role,
            secret=secret(),
            now=clock(),
        )
        _set_auth_cookie(response, token)
        return AuthResponse(access_token=token, user=_to_user_out(user))

    @app.post("/v1/auth/logout", response_model=LogoutResponse, tags=["auth"])
    def logout(response: Response) -> LogoutResponse:
        response.delete_cookie(key=AUTH_COOKIE_NAME, path="/")
        return LogoutResponse()

    @app.get("/v1/auth/me", response_model=UserOut, tags=["auth"])
    def me(request: Request):
        user, err = resolve_user(request)
        if err is not None:
            return err
        assert user is not None
        return _to_user_out(user)

    @app.get("/v1/auth/users", response_model=list[UserOut], tags=["auth"])
    def list_users(request: Request):
        _, err = require_admin(request)
        if err is not None:
            return err
        return [_to_user_out(u) for u in get_store().list_users()]

    @app.patch("/v1/auth/users/{user_id}/role", response_model=UserOut, tags=["auth"])
    def update_user_role(user_id: int, body: UpdateRoleRequest, request: Request):
        admin_user, err = require_admin(request)
        if err is not None:
            return err
        assert admin_user is not None
        if get_operational_auth_secret(auth_secret) is None:
            return _auth_error(503, "AUTH_NOT_CONFIGURED", "운영 인증 키가 설정되어 있지 않습니다.")
        if verify_password(DEFAULT_ADMIN_PASSWORD, admin_user.password_hash):
            return _auth_error(403, "DEFAULT_ADMIN_PASSWORD", "기본 관리자 비밀번호를 변경해야 합니다.")

        if user_id == admin_user.id and body.role != "admin":
            return _auth_error(
                status.HTTP_400_BAD_REQUEST,
                "CANNOT_DEMOTE_SELF",
                "현재 로그인한 관리자 계정의 권한은 해제할 수 없습니다.",
            )

        updated = get_store().update_role(
            user_id,
            role=body.role,
            vessel_mmsi=body.vessel_mmsi,
        )
        if updated is None:
            return _auth_error(
                status.HTTP_404_NOT_FOUND,
                "USER_NOT_FOUND",
                "사용자를 찾을 수 없습니다.",
            )
        return _to_user_out(updated)
