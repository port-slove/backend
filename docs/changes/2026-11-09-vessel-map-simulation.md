# 변경 기록: 모의 선박 지도 스냅샷

## 변경 사항
- 모의 선박의 항해·대기 예상·묘박·위치 미검증 표시 상태와 경고 힌트를 반환한다. 좌표 결측과 경고 근거 부족을 정상 위치나 정상 판정으로 바꾸지 않는다.
- 입력된 위치 검증 상태는 모의값이며 실제 AIS·레이더 검증, 지도 UI·타일 및 외부 수집은 미구현이다.

## 반영 문서
- OpenAPI, API 안내, 데이터 계약, 아키텍처, 시뮬레이션, README, 하네스 안내, 기능 추적과 작업 계획을 갱신했다. DB·실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 모의 지도 상태·좌표 결측·경고 힌트를 포함한 31개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사와 실제 지도 렌더링은 미실행이다.
