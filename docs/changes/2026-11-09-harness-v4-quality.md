# 변경 기록: 하네스 v4 Python·DB·보안 게이트

## 변경 사항
- Ruff lint, 앱 Python format, Bandit 보안 검사를 별도 필수 CI 단계로 추가했다.
- DB 코드 발견 시 Alembic 설정·리비전을 검사하고 로컬 테스트 DB에서 단일 head·upgrade·current·check를 실행하도록 게이트를 추가했다.
- CI에 도구 의존성과 안전한 PostgreSQL 테스트 서비스를 설정했다.
- 소스코드가 없는 상태의 SKIP과 도구 미설치 실패를 구분하고 회귀 테스트를 작성했다.

## 반영 문서
- `AGENTS.md`: Python 코드 품질과 DB·보안 필수 검사 기준을 추가했다.
- `README.md`: v4 실행 절차와 현재 검증 가능한 범위를 반영했다.
- `docs/engineering/CODING.md`: Python/ORM 구현·보안 규칙을 구체화했다.
- `docs/engineering/TESTING.md`: Ruff/Bandit/Alembic 검사 및 한계를 구체화했다.
- `docs/engineering/stack-and-commands.md`: 테스트 환경과 실행 명령을 추가했다.
- `docs/harness/WORKFLOW.md`: Python/DB 변경 시 검사 절차를 추가했다.
- `docs/harness/VALIDATION.md`: 새 검사기·CI 및 검증 한계를 추가했다.
- `docs/changes/README.md`: 보안 게이트 변경 기록 기준을 보완했다.
- `docs/engineering/decisions.md`: 품질 게이트 채택 결정을 기록했다.
- `CLAUDE.md`: Claude 작업 시 검증 의무를 명시했다.
- `docs/README.md`: 품질 및 보안 문서 위치를 안내했다.

## 영향 없음
- `api`: API 요청·응답 구조나 실제 API 소스코드는 변경하지 않았으므로 기존 OpenAPI 명세는 그대로 둔다.
- `database`: DB 모델·마이그레이션 구현은 아직 없고 검사 규칙만 추가했으므로 DBML과 ERD 구조를 변경하지 않는다.
- `simulation`: 선박 시뮬레이션 로직을 변경하지 않고 품질 검사만 추가했으므로 시뮬레이션 명세는 그대로 둔다.

## 검증
- 하네스 및 문서 구조 검사를 통과했고, 하네스 회귀 테스트 53건 통과. Ruff/Bandit 실패 전파·DB 구조 누락·잘못된 테스트 DB·마이그레이션 불일치 사례를 모의 실행으로 검증했다.
- Ruff/Bandit 바이너리는 로컬 환경에 미설치되어 이 환경에서는 실제 분석 실행을 검증하지 못했다. GitHub Actions에서 설치 후 실행하도록 설정했다.
- 애플리케이션 DB가 없어 실제 Alembic 마이그레이션 실행은 미검증이며 DB 소스가 생기면 필수 검사로 전환된다.
