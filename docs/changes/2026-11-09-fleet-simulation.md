# 변경 기록: seed 기반 모의 선단

## 변경 사항
- 사용자 제공 선박별 출발·경유·도착항과 경로점에 seed·선박 ID 기반 속도와 구간별 시각을 부여한다. 입력 순서와 무관하게 선박별 결과가 재현되며 생성 경로는 기존 모의 위치 조회 계약을 따른다.
- 해상 경로·육지 통과는 검증하지 않으며 결과는 지리·위치 미검증과 권고 보류 상태다. 실제 위치나 정상 항로로 취급하지 않는다.

## 반영 문서
- OpenAPI, API 가이드, 데이터 계약, 아키텍처, 시뮬레이션, README, 하네스 안내, 기능 추적과 작업 계획을 갱신했다. DB·실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: seed 재현·선박 순서 독립·고정 경로·속도 경계를 포함한 34개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`, 정적 `check_docs.py`, 설정된 OpenAPI 생성물 비교 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사와 실제 지리·육지 검증은 미실행이다.
