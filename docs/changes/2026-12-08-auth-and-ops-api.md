# 2026-12-08 인증 API · 역할 관리 및 동적 운영 API 추가

- 배경: 프론트엔드 로그인·회원가입·역할 관리 및 대시보드/선장 포털의 실데이터 연동을 위해 사용자 인증과 동적 운영 엔드포인트가 필요했다.
- 변경:
  - `app/auth.py`, `app/api/auth_routes.py`: SQLite `users` 테이블, `scrypt` 비밀번호 해싱, HMAC-SHA256 JWT 발급/검증, 기본 관리자(`admin@port.kr`) 시딩, `POST /v1/auth/signup`(기본 `captain` 고정), `POST /v1/auth/login`, `POST /v1/auth/logout`, `GET /v1/auth/me`, 관리자 전용 `GET /v1/auth/users`, `PATCH /v1/auth/users/{user_id}/role` 추가.
  - `app/ops_store.py`, `app/api/ops_routes.py`: SQLite `berth_schedules` / `recommendation_dispatches` 테이블 및 `GET /v1/ops/berth-timeline`, `GET /v1/ops/recommendations/history`, `GET /v1/ops/captain/recommendation`, `POST /v1/ops/captain/recommendations/{dispatch_id}/respond` 추가.
  - `app/api/main.py`: 인증·운영 라우트 등록.
  - `docs/db/schema.dbml`, `docs/db/ERD.md`, `docs/api/openapi.json`: `users` 테이블 및 신규 엔드포인트 명세 반영.
  - `tests/test_auth.py`: 인증·역할 관리 단위 테스트 5건 추가.
- 검증:
  - `.venv/bin/python -m unittest discover -s tests -p "test_*.py"`: 241건 중 232건 통과 (Redis 미실행 9건 스킵).
  - `python scripts/harness/check_python_quality.py`: Ruff lint, Ruff format, Bandit 통과.
