# 변경 기록: 모의 입항 순서 최적화

## 변경 사항
- 사용자 결정에 따라 작은 모의 선박·선석 문제에서 총 대기시간을 최소화하는 순서와 적합 선석을 전수 탐색한다. 선석 중복 점유를 막고 미래 선박을 위해 대기하는 순서도 고려한다.
- 모의 하역시간은 입력된 고정값이고 6척·3선석 제한이 있다. 미검증 선박은 계획 전체를 보류하며 실제 배정·전송을 하지 않는다.

## 반영 문서
- OpenAPI, API 안내, 데이터 계약, 아키텍처, 시뮬레이션, README, 하네스 안내, 사용자 결정·기능 추적·작업 계획을 갱신했다. DB와 실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 유휴가 유리한 순서·다선석 제약·보류 검사를 포함한 26개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과. 6척·3선석의 동일 조건 모의 사례는 총 대기 3시간, 약 1.15초를 기록했다(성능 보장은 아님).
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사와 실제 항만 최적성 검증은 미실행이다.
