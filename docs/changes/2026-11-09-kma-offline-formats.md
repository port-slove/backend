# 변경 기록: 외부 호출 없는 기상 입력 형식

## 변경 사항
- 제공된 해양기상종합관측·상세 부이 관측·해상예보·소해구 예측 필드를 각각 검증하는 시뮬레이션 POST API를 추가했다. 관측과 예측은 서로 다른 `data_kind`이고 출처는 항상 `simulation`이다.
- 해상예보 응답 메타데이터와 항목을 보존하는 별도 모의 페이지 입력도 지원한다. 실제 공급자 응답의 중첩 구조는 확인하지 않았다.
- KST 관측시각과 UTC 소해구 예측시각을 UTC로 제공하고, 해상예보의 시간대가 명시되지 않은 발표시각은 원문만 보존한다. 선박 위치의 실제 관측으로 추정하지 않는다.
- 외부 API 호출, 저장, 자동 수집, 선박 운항 위험도 계산이나 조류 데이터는 이 변경에 포함되지 않는다. 제공자별 음수 결측 코드는 확정되지 않아 거부한다.

## 반영 문서
- OpenAPI 스냅샷과 API 안내, 데이터 계약, 아키텍처, README, 작업 기록, 하네스 검사 설명을 갱신했다. DB 스키마와 시뮬레이터 항로 동작은 변경하지 않았다.

## 검증
- `PATH="$PWD/.venv/bin:$PATH" python3 scripts/harness/run_app_checks.py`: 시뮬레이션 계약 테스트를 포함한 7개 검사 통과. `python3 -m unittest discover -s tests/harness`: 51개 통과.
- 같은 가상환경 PATH에서 `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과.
- `python3 scripts/harness/check.py --strict-baseline`, `python3 scripts/harness/check_docs.py`: 통과. 저장된 OpenAPI는 앱 검사에서 실제 생성물과 일치함을 확인했다.
- `python3 scripts/harness/check_db.py`: DB 미구현으로 생략. 첫 커밋 전이므로 Git diff 문서 동기화 검사와 외부 API 실연동 검증은 미실행이다. Starlette TestClient의 httpx 지원 중단 예정 경고가 발생했다.
