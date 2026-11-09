# 변경 기록: 모의 선박 제원·과거 항적

## 변경 사항
- 요청 내 모의 선박 제원과 과거 2시간 관측을 시간순으로 반환하고 원래 입력 인덱스와 중복을 보존한다. 좌표 오류나 공급자 실패는 표시 불가능으로 구분한다.
- 실제 저장소 조회·지리 검증·지도 UI는 없으며, 모의 위치도 실제 검증으로 바꾸지 않고 권고·배정을 보류한다.

## 반영 문서
- OpenAPI, API 가이드, 데이터 계약, 아키텍처, 시뮬레이션, README, 하네스 안내, 기능 추적과 작업 계획을 갱신했다. DB·실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 과거 2시간 범위·정렬·중복·좌표 오류를 포함한 32개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사와 실제 저장 항적 검증은 미실행이다.
