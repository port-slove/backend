# 변경 기록: 선석 타임라인 시뮬레이션

## 변경 사항
- 모의 하역·접안 예정·대기 구간의 오늘·12시간·48시간 보기를 계산한다. 원본 시간을 유지하고 표시 범위에 맞춘 시간을 함께 반환한다.
- 같은 선석의 하역·접안 예정 구간이 겹치면 충돌을 표시한다. 대기는 선석 점유가 아니며 자동 배정 변경을 하지 않는다.

## 반영 문서
- OpenAPI, API 안내, 데이터 계약, 아키텍처, README, 하네스 안내와 작업 계획을 갱신했다. DB와 실제 선석 배정은 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 타임라인 경계·충돌 테스트를 포함한 14개 검사 통과. `python3 -m unittest discover -s tests/harness`: 51개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드는 없어 `check_db.py` 생략. 초기 커밋이 없어 Git diff 문서 검사와 실제 선석 스케줄 검증은 미실행.
