# 변경 기록: 모의 기상 시계열 조회

## 변경 사항
- 요청 내 종합 또는 부이 모의 관측에서 지점·조회시각의 마지막 자료를 선택한다. 동일 시각 상충은 비가용이며 10분 주기와 경과 시간을 구분한다.
- 모의 출처만 사용하며 실제 공급자 연결, 신선도 판정, 주기 실행 및 저장은 포함하지 않는다.

## 반영 문서
- OpenAPI, API 가이드, 데이터 계약, 아키텍처, 시뮬레이션, README, 하네스 안내, 기능 추적·작업 계획을 갱신했다. DB·실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 모의 지점별 최신 관측·시간·중복·상충 검사를 포함한 31개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사와 실제 관측·10분 주기 실행 검증은 미실행이다.
