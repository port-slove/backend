# 변경 기록: 외부 API 없는 모의 기능 진행

## 변경 사항
- 기상·조류, AIS·레이더, 모의 경고·지도·항적, ETA·JIT, 선석·하역·입항 순서와 KPI의 요청 내 모의 계산을 추가하거나 연결했다. 각 세부 공식·한계는 해당 변경 기록과 API 가이드를 따른다.
- 전체 31개 기능의 부분 구현과 미구현 항목은 `tasks/feature-coverage.md`에 추적한다. 실제 상태 저장, 자동 수집·전파, 실측 데이터와 실제 지도·운영 동작은 완성되지 않았다.

## 반영 문서
- `docs/api/openapi.json`, API 안내, 데이터 계약·아키텍처·시뮬레이션, README, 하네스 안내, 결정 및 기능·작업 기록을 각 변경에서 갱신했다. 실제 DB 모델·마이그레이션은 없어 ERD/DBML은 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 -m unittest discover -s tests -p 'test_*.py'`: 150개 통과. `python3 scripts/harness/run_app_checks.py`: 34개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷과 Bandit 통과. `check.py --strict-baseline`, 정적 `check_docs.py`, 설정된 OpenAPI 생성물 비교 통과. `check_db.py`는 DB 코드가 없어 생략.
- 최초 커밋 전이라 Git diff 문서 검사는 미실행이다. 실행 환경의 Docker 소켓 및 로컬 포트 바인딩 거부로 격리 DB와 실제 소켓 서버는 검증하지 못했다. 테스트 클라이언트에서 Starlette의 httpx 관련 사용 중단 예정 경고가 발생했다. 해상 지리·실제 모델 정확도는 미검증이다.
