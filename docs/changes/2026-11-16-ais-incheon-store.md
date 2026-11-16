# 변경 기록: 인천 기준 AIS 원본 관측 영속 저장

## 변경 사항
- `app/ais_store.py` 추가: 표준 `sqlite3`로 `ais_observations` 테이블을 만들고 AIS 원본 위치 관측을 저장한다. 원본은 `source=aisstream`, `source_mode=live`, 검증 전 `position_status`(unverified/invalid)와 사유 코드와 함께 기록한다.
- `app/ais_live.py`: 항만 프리셋 `PORT_BOXES`(incheon 기준, busan 보조)를 추가했다. 수신 프레임을 메모리 최근값에 반영하면서 저장소에도 기록한다. 저장 실패는 수집을 끊지 않고 `storage_error_count`로 계수한다.
- `app/api/main.py`: `POPO_AISSTREAM_PORT`로 항만을 고르고 `POPO_AISSTREAM_DB_PATH`(기본 `data/ais_observations.sqlite`)로 저장 파일을 지정한다. `POPO_AISSTREAM_BBOX`를 주면 항만 프리셋보다 우선한다. 저장소 초기화 실패는 `storage_unavailable` 상태로 남긴다.
- `.gitignore`에 `/data/` 추가.

## 가정 (미검증)
- 인천·부산 바운딩 박스는 항만 접근 해역을 감싸는 **근사 사각형**이다. 실제 항만 경계나 공식 구역이 아니다.
- `port_code`는 `custom`(BBOX 직접 지정)과 구분된다.
- AISStream 실제 연결과 수신량은 아직 확인하지 않았다. `docs/source/api.md`의 키는 실행 환경변수로만 전달하며 저장소·코드·로그에 기록하지 않는다.

## 범위 밖 (이번 변경에서 하지 않음)
- 과거 데이터 학습·보정(실시간 스트림만 있어 데이터 축적 후 진행).
- 검증·신뢰도·ETA 계산, 권고 생성.

## 반영 문서
- `docs/db/schema.dbml`, `docs/db/ERD.md`: `ais_observations` 테이블 추가.
- `README.md`: 항만 프리셋, 저장 경로, 가정 명시.
- `tasks/feature-coverage.md`: AIS 수집 행 상태 갱신.
- `docs/engineering/decisions.md`: 인천 기준 항만 결정 기록(2026-11-16).
- API 엔드포인트 변경 없음 → `docs/api/openapi.json` 영향 없음(라우트 시그니처 불변).

## 검증
- `tests/test_ais_store.py` 신규 7개 + `PortPresetTests` 2개, 기존 `tests/test_ais_live.py` 통과.
- 전체 앱 단위 테스트 169개 통과, 하네스 테스트 52개 통과.
- `ruff check .` 통과, `ruff format` 적용 후 검사 통과.
- `check_python_quality.py`: Ruff lint·format과 Bandit(`-ll -ii`) 통과. Bandit 저강도 지적 1건(`ais_live.py`의 기존 `except ...: pass`)은 기존 코드이며 게이트 기준 미만.
- `check_db.py`: 표준 `sqlite3`는 해당 스크립트가 탐지하지 않는다. 즉 **DB 게이트가 이 저장소를 검사하지 않는다.** 대신 단위 테스트에서 실제 임시 SQLite 파일로 스키마 생성·기록을 검증했다.
- 실제 AISStream 연결 스모크(인천 프리셋, 90초, 임시 DB): 구독 확인(`subscribed`), 메모리 최근값 13척, 원본 저장 14행, 저장 오류 0. 저장 좌표는 위도 37.44–37.50, 경도 126.59–126.61 범위로 인천항 주변에 분포했다. 실행용 키는 `docs/source/api.md`에서 프로세스 안에서만 읽었고 출력·저장하지 않았다.
- 스모크 샘플은 짧은 시간의 결과이며 수신 안정성, 장기 수신량, 항만 경계 적합성은 아직 검증하지 않았다.
