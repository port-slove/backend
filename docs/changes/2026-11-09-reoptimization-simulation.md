# 변경 기록: 모의 운항 조건 재계산

## 변경 사항
- 동일 모의 선박의 이전·변경 입력을 같은 시각의 JIT 예시 산식에 적용하고 변경 필드와 두 결과를 반환한다. 관측·수신 시각이 역행하거나 선박이 다르면 거절한다.
- 변경 후 미검증·불가능 상태는 그대로 보류·불가능으로 반환한다. 자동 이벤트 구독, 상태 저장, 실제 전송은 포함하지 않는다.

## 반영 문서
- OpenAPI, API 안내, 데이터 계약, 아키텍처, README, 하네스 안내와 작업 계획을 갱신했다. DB와 실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 모의 재계산과 시간대 검사를 포함한 16개 검사 통과. `python3 -m unittest discover -s tests/harness`: 51개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이므로 Git diff 문서 검사는 미실행. 실제 공급자 및 외부 이벤트 연계는 미검증이다.
