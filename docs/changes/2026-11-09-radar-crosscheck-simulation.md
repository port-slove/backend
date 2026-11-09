# 변경 기록: 모의 AIS·레이더 교차 비교

## 변경 사항
- 입력된 모의 AIS·레이더 관측 쌍의 구면 근사 거리와 관측시각 차이를 호출자 지정 모의 한도와 비교한다. 시각 차이 초과는 판정 불가이며 일치하더라도 위치 미검증과 권고·배정 보류를 유지한다.
- 실제 레이더 수집, 자동 객체 매칭, 실운영 위치 검증 및 외부 전송은 구현하지 않았다.

## 반영 문서
- OpenAPI, API 가이드, 데이터 계약, 아키텍처, 시뮬레이션, README, 하네스 안내, 기능 추적과 작업 계획을 갱신했다. DB·실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 모의 거리·시각 경계 및 보류 검사를 포함한 23개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사와 실제 센서 검증은 미실행이다.
