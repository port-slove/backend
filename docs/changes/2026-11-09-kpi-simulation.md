# 변경 기록: 모의 운영 지표

## 변경 사항
- 사용자 결정에 따라 응답 대기를 포함한 전송 건을 분모로 모의 수용률을 계산한다. 접근·묘박·확인 필요 건수, 모의 묘박 평균, 오늘의 연료·CO₂ 추정 절감량을 집계한다.
- 입력 완전성이 확인되지 않으면 모의 절감 총량을 null로 반환한다. 오늘은 한국시간 날짜이며 5분 간격은 안내일 뿐 자동 수집은 미구현이다. 실제 AIS, 권고 전송·수용 및 실측 절감량은 연결되지 않는다.

## 반영 문서
- OpenAPI, API 안내, 데이터 계약, 아키텍처, README, 하네스 안내, 사용자 결정과 작업 계획을 갱신했다. DB·시뮬레이터 항로는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 수용률·대기·당일 절감 테스트를 포함한 14개 검사 통과. `python3 -m unittest discover -s tests/harness`: 51개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드는 없어 `check_db.py` 생략. 초기 커밋이 없어 Git diff 문서 검사와 실제 지표 검증은 미실행.
