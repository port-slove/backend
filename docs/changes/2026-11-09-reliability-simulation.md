# 변경 기록: 예시 AIS 신뢰도

## 변경 사항
- 사용자가 허용한 시뮬레이션 전용 예시 산식으로 모의 증거의 점수, 항목별 감점과 40점 경고를 계산한다. 시간 경과 가산은 없으며 위치 검증이나 권고·선석 배정을 실행하지 않는다.
- 실시간 AIS 항적 기반의 이상 탐지·레이더 교차검증은 구현하지 않았다. 입력한 증거는 모의값이며 실제 여부를 검증하지 않는다.

## 반영 문서
- OpenAPI, API 가이드, 데이터 계약, 아키텍처, README, 하네스 안내와 작업 계획을 갱신했다. DB와 시뮬레이터 항로는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 신뢰도·경고 테스트를 포함한 14개 검사 통과. `python3 -m unittest discover -s tests/harness`: 51개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드는 없어 `check_db.py` 생략. 초기 커밋이 없어 Git diff 문서 검사와 실제 관측 근거 검증은 미실행.
