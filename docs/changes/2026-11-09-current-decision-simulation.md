# 변경 기록: 모의 조류와 선박 결정 연결

## 변경 사항
- 같은 관측시각의 모의 조류·운항 조건을 받아 조류 성분 → ETA → 선석 → JIT 예시를 같은 계산시각에 연결한다. 조류 결측이면 후속 결정을 만들지 않으며 미검증 위치는 보류한다.
- 관측소의 지리적 대표성·항로 전 구간의 조류는 검증하지 않는다. 실제 API, 배정과 전송은 실행하지 않는다.

## 반영 문서
- OpenAPI, API 가이드, 데이터 계약, 아키텍처, 시뮬레이션, README, 하네스 안내와 작업 계획을 갱신했다. DB·실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 조류 성분→선박 결정 및 시간 불일치·결측·보류를 포함한 31개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사는 미실행이다. 실제 조류 데이터와 공간 대표성은 미검증이다.
