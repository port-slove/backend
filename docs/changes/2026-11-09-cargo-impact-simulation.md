# 변경 기록: 모의 하역 영향 재계산

## 변경 사항
- 모의 하역 예측의 종료시각을 같은 모의 선석에 배정된 각 모의 선박의 가용시각으로 전달하고 변경 전후 JIT 결과를 계산한다. 예측 실패·위치 미검증을 정상 권고로 바꾸지 않는다.
- 요청 내 예시 계산이며 실제 스케줄 저장·권고 변경·외부 전송이나 자동 이벤트 처리는 하지 않는다.

## 반영 문서
- OpenAPI, API 가이드, 데이터 계약, 아키텍처, 시뮬레이션, README, 하네스 안내와 작업 계획을 갱신했다. DB·실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 하역 지연→가용시각→권고 재계산과 미검증 보류를 포함한 26개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사와 실제 외부 이벤트 연계 검증은 미실행이다.
