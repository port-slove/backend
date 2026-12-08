# 변경 기록: 인증 API · 역할 관리 및 동적 운영 API 추가

## 변경 사항
- `app/auth.py`, `app/api/auth_routes.py`: SQLite `users` 테이블, `scrypt` 비밀번호 해싱, HMAC-SHA256 JWT 발급/검증, 기본 관리자(`admin@port.kr`) 자동 시딩, `POST /v1/auth/signup`(기본 `captain` 고정), `POST /v1/auth/login`, `POST /v1/auth/logout`, `GET /v1/auth/me`, 관리자 전용 `GET /v1/auth/users`, `PATCH /v1/auth/users/{user_id}/role`을 추가했다.
- `app/ops_store.py`, `app/api/ops_routes.py`: SQLite `berth_schedules` / `recommendation_dispatches` 테이블 및 `GET /v1/ops/berth-timeline`, `GET /v1/ops/recommendations/history`, `GET /v1/ops/captain/recommendation`, `POST /v1/ops/captain/recommendations/{dispatch_id}/respond`를 추가했다.
- `app/api/main.py`: `register_auth_routes`, `register_ops_routes`를 등록했다.

## 반영 문서
- `docs/api/openapi.json`: `app.openapi()` 출력으로 인증 및 운영 엔드포인트 명세를 갱신했다.
- `docs/db/ERD.md`: `users` 테이블 추가 이력을 기록했다.
- `docs/db/schema.dbml`: `users` 테이블 스키마를 추가했다.

## 영향 없음
- `other`: `app/auth.py`와 `app/ops_store.py`는 인증·운영 API 라우트에서 직접 사용하는 SQLite 저장소 모듈로, 기존 AIS 파이프라인(`ais_live.py`, `state_consumer.py`, `analytics_worker.py`) 및 아키텍처 문서에는 영향을 주지 않는다.

## 검증
- `.venv/bin/python -m unittest discover -s tests -p "test_*.py"`: `tests/test_auth.py` 5건 포함 총 241건 중 232건 통과 (로컬 Redis 미기동 9건 스킵).
- `python scripts/harness/check_python_quality.py`: Ruff lint, Ruff format, Bandit 모두 통과.
