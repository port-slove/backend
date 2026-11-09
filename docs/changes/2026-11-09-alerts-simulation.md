# 변경 기록: 모의 이상 항적 경고 목록

## 변경 사항
- 모의 신뢰도 40점 미만 또는 항적 이상 조건에 해당하는 후보를 호출자가 제공한 심각도 순으로 정렬하고 빨간 마름모 표시 힌트를 반환한다.
- 증거 부족 항목은 미확정으로 별도 표시한다. 심각도 산정, 실제 지도·관제 알림·외부 전송은 하지 않는다.

## 반영 문서
- OpenAPI, API 안내, 데이터 계약, 아키텍처, 시뮬레이션, README, 하네스 안내, 기능 추적과 작업 계획을 갱신했다. DB·실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 경고 경계·정렬·미확정 검사를 포함한 23개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사와 실제 관제 경고 검증은 미실행이다.
