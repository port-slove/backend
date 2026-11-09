# 변경 기록: 모의 조류 항로 성분

## 변경 사항
- 사용자가 제공한 모의 조류 속도(m/s), 조류가 향하는 방향과 계획 침로로 항로 방향 성분(kn)을 계산한다. 순조류는 양수, 역조류는 음수이며 결측은 0으로 대체하지 않는다.
- 조류·침로는 모의값이며 실제 관측소·예보 연동이나 항로 전 구간의 유효성 검증은 하지 않는다.

## 반영 문서
- OpenAPI, API 가이드, 데이터 계약, 아키텍처, 시뮬레이션, README, 하네스 안내, 기능 추적 및 작업 계획을 갱신했다. DB·실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 조류 방향·단위·결측 경계를 포함한 31개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사와 실제 조류 관측 검증은 미실행이다.
