# 변경 기록: 인천 기준 MVP 수직 흐름

## 변경 사항
- `app/mvp_core.py`(신규): AIS 단독 규칙 검증(위치 없음·범위 밖·공급자 무효·중복·시각 역행·시각 없음), 항적 이상(1시간 이내 연속 관측의 35 kn 초과, SOG 불일치), 100점 감점식 신뢰도(기준 40점). 순수 함수.
- `app/mvp_recommend.py`(신규): ETA(현재 SOG), Target ETA = max(ETA, 선석 가용시각), 필요 속도, 최대·최소 범위 밖은 클램프 없이 `infeasible`·`review`, 3제곱 법칙 연료 비교와 CO₂ 환산, 선석 타임라인. 순수 함수.
- `app/mvp_recommend.py`·`app/api/mvp_routes.py`: 최신 관측이 무효이거나 경고 상태면 권고를 `held`로 보류.
- `app/ais_store.py`: `mvp_recommendation_runs` 테이블, 항만별 관측 조회, 실행 결과 저장·최신 조회 추가. 원본 관측 테이블은 변경하지 않음.
- `app/api/mvp_routes.py`(신규) + `app/api/main.py`: `GET /v1/mvp/vessels`, `GET /v1/mvp/alerts`, `GET /v1/mvp/kpis`, `POST /v1/mvp/recommendations`. `create_app(ais_db_path=...)` 매개변수 추가.
- `docs/api/openapi.json`: `scripts.export_openapi`로 재생성.

## 가정 (제품 확인 대기)
- `tasks/mvp-vertical-flow.md`의 A1–A14. 감점값, 35 kn·15 kn 기준, CO₂ 3.114, 기준점, 30분 신선도, 3제곱 연료 법칙 등 모두 설계 가정이다.
- 검증 통과는 **AIS 단독 규칙 검증**이다. 레이더 교차검증이 없으므로 "독립 검증"이라고 부르지 않는다.

## 범위 밖
- 지도·운영 화면(이 저장소에 프론트엔드 없음), 권고 전송·승인, 실제 선석 배정, 기상 보정, 실제 BPA 선석 연동, 학습·보정.

## 반영 문서
- `docs/api/README.md`: MVP 엔드포인트 항목 추가.
- `docs/api/openapi.json`: 재생성.
- `docs/db/schema.dbml`, `docs/db/ERD.md`: `mvp_recommendation_runs` 추가.
- `README.md`: MVP 흐름 설명과 화면 부재 명시.
- `tasks/feature-coverage.md`: MVP 범위 15개 행 갱신.
- `tasks/mvp-vertical-flow.md`: 수용 기준·가정·실행 결과.
- `docs/engineering/decisions.md`: 가정 A1–A14 제안 기록(미결 항목 포함).
- `docs/engineering/invariants.md`: 변경 없음. 기존 불변조건을 테스트로 확인했다.

## 검증
- `tests/test_mvp_core.py` 26개(검증·이상·신뢰도·권고·타임라인), `tests/test_mvp_api.py` 10개(API·저장·결정성·입력 거절·원본 행 불변), `tests/test_ais_store.py`·`tests/test_ais_live.py` 기존 테스트 통과.
- 전체 앱 단위 테스트 205개 통과, 하네스 테스트 52개 통과.
- `ruff check .`, 신규·수정 앱 파일 `ruff format --check` 통과.
- `check_python_quality.py`: Ruff lint·format, Bandit 통과.
- `check_docs.py`, `check_docs.py --base HEAD --run-exporters`: 통과.
- `run_app_checks.py`: 36개 실행 통과.
- `check_db.py --static-only`: SKIP. ORM/Alembic 코드가 없어 탐지되지 않음. 표준 sqlite3 저장은 게이트 대상이 아니므로 임시 DB 테스트로 검증.
- 실데이터 확인: 인천 스모크 수집 DB(13척, 90초)에 `/v1/mvp/vessels`, `/alerts`, `/kpis` 실행. 13척 모두 항내 정지·감점 없음·경고 0건.
- 참고: `tests/harness/*.py`는 기존부터 Ruff 포맷이 맞지 않는 상태이며 이번 변경과 무관하다.
