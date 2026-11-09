# 변경 기록: AIS 모의 위치 입력

## 변경 사항
- AISStream PositionReport 형태의 모의 메시지 입력, 원문 보존, 좌표 범위·미제공 코드 및 공급자 유효성 표시의 기본 검사를 추가했다.
- 좌표가 정상 범위여도 위치는 독립 검증 전이며 권고와 선석 배정은 보류로 반환한다. AIS 메시지의 초 필드만으로 전체 관측시각을 추측하지 않는다.
- 실제 AIS 수집, 기록 저장, 항적 이상 탐지, 신뢰도 점수 및 실제 배정/전송은 미구현이다.

## 반영 문서
- OpenAPI, API 가이드, 데이터 계약, 아키텍처, README, 하네스 검사 안내와 작업 계획을 갱신했다. DB와 시뮬레이터 항로 동작은 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: AIS HTTP 테스트를 포함해 14개 검사 통과. `python3 -m unittest discover -s tests/harness`: 51개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드는 없어 `check_db.py` 생략. 초기 커밋이 없어 Git diff 문서 검사는 미실행.
