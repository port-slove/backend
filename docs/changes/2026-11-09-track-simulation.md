# 변경 기록: 모의 경로 시각 조회

## 변경 사항
- 사용자 제공 모의 경로점의 과거 2시간·미래 6시간 내 위치를 선형 보간하고 입력된 출발·경유·도착 항만 순서와 보수적 근사 속도 상한을 확인한다.
- 해상 경로 데이터가 없어 실제 육지 통과나 항해 가능성을 검증하지 못한다. 결과는 항상 모의·위치 및 지리 미검증이며 권고를 보류한다. 지리 상태를 정상으로 판정하지 않는다.
- 기존 문서 동기화 설정이 `app/*simulation.py` 파일을 감지하지 못해 해당 경로와 기상 모의 스키마를 감시에 추가하고 회귀 테스트를 작성했다.

## 반영 문서
- OpenAPI, API 가이드, 데이터 계약, 아키텍처, 시뮬레이터 규칙, README, 하네스 안내, 기능 추적과 작업 계획을 갱신했다. DB·실제 항로 데이터는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 모의 경로 보간·항만 순서·속도·시간 경계 검사를 포함한 17개 검사 통과. `python3 -m unittest discover -s tests/harness`: 51개 통과.
- 문서 동기화 경로 변경 후 `python3 -m unittest discover -s tests/harness -p 'test_docs.py'`: 19개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사는 미실행이다. 실제 해상 경로와 육지 충돌은 검증하지 않았다.
