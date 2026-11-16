# 데이터베이스 / ERD 명세서

**상태: 구현 중 (SQLite, 표준 `sqlite3`).** 현재 테이블은 `ais_observations`(원본 관측)와 `mvp_recommendation_runs`(권고 계산 실행 결과)다. 구조는 [`schema.dbml`](schema.dbml)을 따른다.

## 관리 기준
- 테이블·컬럼·자료형·인덱스·관계를 바꾸면 **ERD.md와 schema.dbml을 함께 수정**한다.
- 원본 관측/검증/예측/권고와 실제 승인·전송 상태는 혼동하지 않는다. 관련 규칙은 [불변조건](../engineering/invariants.md) 참조.
- 현재 스키마는 `CREATE TABLE IF NOT EXISTS`로 생성한다. 마이그레이션 도구(Alembic)는 아직 도입하지 않았다. 스키마를 바꾸는 시점에 도입 여부를 결정한다.
- 저장 파일은 `POPO_AISSTREAM_DB_PATH`(미설정 시 `data/ais_observations.sqlite`)이며 `.gitignore`로 제외된다.

## 현재 엔티티

### ais_observations (AIS 원본 위치 관측)
- 역할: AISStream에서 수신한 PositionReport를 **가공 없이** 저장한다. 검증 결과는 `position_status`/`reason_codes`로만 함께 기록한다.
- 항만 구분: `port_code` (`incheon` 기준, `busan` 보조, `custom`은 BBOX 직접 지정).
- 시각: `received_at_utc`는 서버 수신 시각(UTC). 공급자 관측 시각은 `provider_time_utc` 원문으로만 보관한다.
- 단위: 속력 kn, 방위 deg, 좌표 deg.

### mvp_recommendation_runs (권고 계산 실행 결과)
- 역할: `POST /v1/mvp/recommendations` 한 번의 요청과 결과를 그대로 남긴다. 권고 상태는 `advised` 등 계산 결과이며, 전송·승인·수용 상태가 아니다.
- 원본 관측 테이블은 갱신하지 않는다. 신뢰도 점수와 경고는 저장하지 않고 관측에서 매번 계산한다.
- 선석 가용시각은 요청 입력이며 `source=simulation`으로 결과에 표시된다.

## 관계 및 제약
- 외래키 없음. 두 테이블은 관계가 없다(실행 결과는 관측 데이터 이후 시점의 요청 스냅샷이다).
- 중복 허용: 같은 MMSI가 여러 번 수신되면 행이 여러 개 생긴다.
- 인덱스: `(port_code, mmsi, received_at_utc)`, `(port_code, evaluated_at_utc)`.

## 마이그레이션 이력
- 2026-11-16: `ais_observations` 최초 생성.
- 2026-11-16: `mvp_recommendation_runs` 추가.
