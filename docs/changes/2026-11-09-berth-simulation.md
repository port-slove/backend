# 변경 기록: 선석 추천 시뮬레이션

## 변경 사항
- 모의 단일 선박의 ETA·선종·제원과 후보 선석의 조건·가용시각을 비교해 대기가 가장 짧은 선석을 추천하고 Target ETA를 산출한다. 동률은 선석 ID 순서로 결정한다.
- 미검증 위치는 보류하며 과거 ETA, 적합 후보 없음, 중복 선석은 비가용 또는 입력 오류로 처리한다. 실배정, 선석 점유, 다선박 경합은 변경하거나 계산하지 않는다.

## 반영 문서
- OpenAPI, API 안내, 데이터 계약, 아키텍처, README, 검증 안내와 작업 기록을 갱신했다. DB와 시뮬레이터 항로는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 선석 조건·보류·동률 테스트를 포함한 14개 검사 통과. `python3 -m unittest discover -s tests/harness`: 51개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드는 없어 `check_db.py` 생략. 초기 커밋이 없어 Git diff 문서 검사와 실제 선석 검증은 미실행.
