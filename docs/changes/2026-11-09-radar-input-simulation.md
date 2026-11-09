# 변경 기록: 모의 레이더 객체 입력

## 변경 사항
- 사용자 제공 모의 센서·객체 ID, 시각, 좌표, 선택적 속도·침로를 순서대로 보존한다. 좌표 결측은 비가용이며 객체와 선박의 연결은 미확정이다.
- 실제 레이더 공급자 스키마·실시간 수집·자동 매칭·저장은 미구현이다.

## 반영 문서
- OpenAPI, API 가이드, 데이터 계약, 아키텍처, 시뮬레이션, README, 하네스 안내, 기능 추적과 작업 계획을 갱신했다. DB·실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 모의 레이더 입력·순서·결측·시각 검사를 포함한 34개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`, 정적 `check_docs.py`, 설정된 OpenAPI 생성물 비교 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사와 실제 레이더 연동 검증은 미실행이다.
