# 변경 기록: 모의 AIS 분석 연결

## 변경 사항
- 같은 선박·마지막 관측의 모의 항적과 레이더 비교를 연결해 예시 신뢰도 근거와 경고를 계산한다. 시각 차이가 큰 레이더는 불일치로 감점하지 않는다.
- 단일 관측, 보고 속도 미제공·미가용, 판정할 수 없는 포화값 등으로 필요한 증거가 없으면 신뢰도를 정상으로 추정하지 않고 비가용으로 반환한다. 별도로 확인된 항적 이상은 경고한다. 위치 검증 및 권고·배정 상태는 보류를 유지한다.
- 데이터는 모의 입력이며 실제 AIS·레이더 수집, 자동 객체 매칭, 저장, 실제 운영 상태 변경은 하지 않는다.

## 반영 문서
- OpenAPI, API 가이드, 데이터 계약, 아키텍처, 시뮬레이션, README, 하네스 안내와 작업 계획을 갱신했다. DB·실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: AIS 스냅샷 일치·레이더·증거 부족을 포함한 23개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사와 실제 센서 데이터 검증은 미실행이다.
