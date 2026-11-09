# 변경 기록: 기상 관측 조회 API

## 변경 사항
- `GET /v1/marine-observation`에서 관측 결과·출처·시각·단위와 공급자 미설정/실패 상태를 전달한다. 실제 외부 공급자와 주기 실행기는 미구현이며 기본 앱은 비가용을 반환한다.
- FastAPI OpenAPI 생성기, 서버 의존성, 앱 검사 명령과 CI 설치를 등록했다. 수집 결과가 실패하면 이전 관측을 노출하지 않는 HTTP 통합 테스트를 추가했다.

## 반영 문서
- `docs/api/openapi.json`, `docs/api/README.md`, 데이터 계약, 아키텍처, README, 실행 환경, 하네스 검증과 작업 기록을 갱신했다.
- DB 스키마와 시뮬레이션 동작은 도입하거나 변경하지 않아 관련 문서는 영향이 없다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷과 Bandit 통과.
- `python3 scripts/harness/run_app_checks.py`: 5개 검사 통과. `python3 -m unittest discover -s tests/harness`: 51개 통과.
- `python3 scripts/harness/check.py --strict-baseline`, `python3 scripts/harness/check_docs.py`: 통과. 실제 FastAPI OpenAPI 생성물과 저장된 JSON도 비교하여 일치했다.
- `python3 scripts/harness/check_db.py`: DB 코드가 없어 생략. 첫 커밋 전이므로 Git diff 기반 문서 검사와 외부 실데이터, 주기 실행기 및 UI 검증은 미실행이다. FastAPI 테스트에서 Starlette의 httpx 지원 중단 예정 경고가 출력됐다.
