# POPO 문서 목차

- [MVP 범위](product/MVP_SCOPE.md) · [기능명세서 원본](product/feature-spec.csv)
- [API 명세서](api/README.md) · [OpenAPI](api/openapi.json)
- [DB/ERD 명세서](db/ERD.md) · [DBML](db/schema.dbml)
- [아키텍처](architecture/ARCHITECTURE.md) · [시뮬레이터](simulation/SIMULATION.md)
- [데이터 계약](engineering/contracts.md) · [코드 규칙](engineering/CODING.md) · [테스트 규칙](engineering/TESTING.md) · [도메인 불변조건](engineering/invariants.md)
- [결정 기록](engineering/decisions.md) · [실행 환경](engineering/stack-and-commands.md)
- [문서 동기화 정책](harness/DOCS_SYNC.md) · [자동 검사 한계](harness/VALIDATION.md) · [작업 절차](harness/WORKFLOW.md)
- [변경 기록 운영](changes/README.md)

새 문서가 생기면 목차와 관련 문서의 상대경로 링크를 동기화한다.

## Python/DB/보안 검사
- [테스트 및 품질 게이트](engineering/TESTING.md): Ruff, Bandit, Alembic 규칙
- [검증 경로와 한계](harness/VALIDATION.md): 도구 설치, DB 전용 테스트와 CI
