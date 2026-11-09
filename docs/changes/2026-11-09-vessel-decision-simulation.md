# 변경 기록: 단일 선박 모의 결정 흐름

## 변경 사항
- 하나의 모의 선박 스냅샷에서 ETA를 계산하고 선석 후보 비교와 선택된 목표시각 기반 JIT 예시 계산을 순서대로 연결했다. 각 단계는 같은 계산시각을 사용한다.
- 미검증 위치, 적합 선석 없음, 불가능한 권고는 정상값으로 대체하지 않는다. 실제 위치 검증·선석 배정·권고 전송은 수행하지 않는다.

## 반영 문서
- OpenAPI, API 가이드, 데이터 계약, 아키텍처, 시뮬레이션 규칙, README, 하네스 안내와 작업 계획을 갱신했다. DB·실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 모의 선박의 ETA→선석→JIT 연계와 실패 전파를 포함한 19개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사는 미실행이다. 실제 선박·선석·기상 검증은 수행하지 않았다.
