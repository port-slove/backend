# 변경 기록: 하네스 안전성 및 구성 복구

## 변경 사항
- GitHub Actions, Claude 변경 후 훅 및 Claude 문서 동기화 스킬을 추가했다. Codex 스킬 위치는 실행 환경의 쓰기 제한으로 미복구 상태다.
- DB 검사에서 경로를 정규화하고 실제 연결 대상을 보장할 격리가 없으면 Alembic 실행을 차단한다.
- DB 구조 검사의 경로 및 실행 차단 회귀 테스트를 갱신했다. 빈 요약의 제품 동작은 사용자 지침에 따라 미정으로 취급한다.

## 반영 문서
- `AGENTS.md`, `docs/harness/WORKFLOW.md`, `docs/engineering/decisions.md`: 빈 요약과 DB 검사 기준을 명확히 했다.
- `README.md`, `docs/harness/VALIDATION.md`, `docs/engineering/CODING.md`, `docs/engineering/TESTING.md`, `docs/engineering/stack-and-commands.md`: 실제 DB 검사 차단과 검증 범위를 반영했다.

## 영향 없음
- `api`: 애플리케이션 API를 변경하지 않았다.
- `database`: 애플리케이션 모델과 스키마를 변경하지 않았으며 검사기만 수정했다.
- `simulation`: 시뮬레이션 코드와 동작을 변경하지 않았다.

## 검증
- 현재 작업 공간에서는 읽기 전용 `.agents` 아래 누락 스킬로 구조 검사 실패 및 테스트 51건 중 2건 실패.
- 임시 복사본에 Claude 스킬과 동일한 Codex 스킬을 추가했을 때 구조 검사와 51건 테스트 통과.
- 문서 정적 검사 통과. Ruff/Bandit은 미설치, 실제 DB·앱 검사 및 Git diff/원격 CI는 미검증.
