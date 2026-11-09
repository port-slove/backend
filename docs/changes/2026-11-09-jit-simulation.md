# 변경 기록: JIT 예시 계산 API

## 변경 사항
- 사용자가 승인한 시뮬레이션 전용 예시 산식으로 ETA, 선석 기준 목표시각, 권고속도 및 동일 조건의 연료·CO₂ 비교를 추가했다.
- 입력된 시뮬레이션 위치 상태가 미검증이거나 유효하지 않으면 보류한다. 목표시각·속도가 불가능하거나 계산이 불가능한 경우 실패 사유를 표시한다. 손실과 CO₂ 계수는 실제 운항 모델이나 CII 공식이 아니다.
- 각 결과에는 모의 출처, 예시 산식 버전, 모든 입력 및 계산시각을 포함한다. 실제 전송·배정·DB 변경은 없다.
- 관측시각의 거리·모의 대수속력으로 계산시각까지 동일 조건을 가정해 잔여 거리를 계산한다. 이미 도착한 것으로 추정되는 오래된 관측은 비가용이다.

## 반영 문서
- OpenAPI, API 가이드, 데이터 계약, 아키텍처, README, 하네스 안내와 작업 계획. DB·항로 시뮬레이터는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: JIT 수치·경계·HTTP 테스트를 포함한 14개 검사 통과. `python3 -m unittest discover -s tests/harness`: 51개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드는 없어 `check_db.py` 생략. 초기 커밋이 없어 Git diff 문서 검사는 미실행. 실제 모델 정확도와 외부 연동은 미검증이다.
