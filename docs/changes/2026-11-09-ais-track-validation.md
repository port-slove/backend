# 변경 기록: 모의 AIS 항적 비교

## 변경 사항
- 전체 관측·수신 시각이 제공된 모의 관측 목록의 원본 순서를 유지하고 중복, 동일 시각 상충, 관측·수신 역행, 좌표 결측, 공급자 오류와 모의 최대속도를 초과하는 구면 최단속도를 구분한다.
- 속도는 두 점 사이의 예시 근사이며 실제 항로·육지 통과 검증이 아니다. 정상으로 분류된 입력도 실제 위치 검증으로 간주하지 않고 권고·선석 배정을 보류한다.

## 반영 문서
- OpenAPI, API 안내, 데이터 계약, 아키텍처, 시뮬레이션, README, 하네스 설정·안내와 작업 기록을 갱신했다. DB와 실제 수집 데이터는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: AIS 항적 정상·속도·중복·역행·결측 경로를 포함한 20개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사와 실측 항적 검증은 미실행이다.
