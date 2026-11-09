# 변경 기록: 모의 선박 상세 분석

## 변경 사항
- 단일 모의 선박의 항적·선택 레이더·예시 신뢰도 분석과 같은 마지막 관측에서 만든 지도 상태를 함께 반환한다. 미검증·좌표 오류·근거 부족을 그대로 표시한다.
- 실제 선박 검색·이력 저장·지도 렌더링·위치 인증·권고 전송은 포함하지 않는다.

## 반영 문서
- OpenAPI, API 안내, 데이터 계약, 아키텍처, 시뮬레이션, README, 하네스 안내, 기능 추적과 작업 계획을 갱신했다. DB·실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 모의 상세 분석과 지도 스냅샷 일치를 포함한 31개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사와 실제 센서·지도 검증은 미실행이다.
