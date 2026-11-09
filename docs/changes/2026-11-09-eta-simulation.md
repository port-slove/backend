# 변경 기록: 선석 독립 ETA 예시

## 변경 사항
- 선석 가용시각 없이 모의 현재 항해 기준 ETA를 계산하는 API를 추가했다. JIT와 동일한 예시 기상 보정과 잔여 거리 계산을 사용한다.
- 미검증 위치는 보류, 미래 수신·오래된 관측·수치 범위 초과는 비가용이다. 실제 관측과 최적화 데이터를 연결하지 않는다.

## 반영 문서
- OpenAPI, API 가이드, 데이터 계약, 아키텍처, README, 하네스 안내와 시뮬레이터 규칙을 갱신했다. DB·실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: ETA·JIT 일치, 시간 경계와 보류 검사를 포함한 18개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`, 정적 `check_docs.py` 통과. `check_db.py`는 DB 코드가 없어 생략. 최초 커밋 전이라 Git diff 문서 검사는 미실행이다.
