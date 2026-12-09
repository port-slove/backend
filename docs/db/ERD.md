# 데이터베이스 / ERD 명세서

**상태: 구현 중 (SQLite, 표준 `sqlite3`).** 주요 SQLite 테이블은 `ais_observations`(원본 관측), `mvp_recommendation_runs`(권고 계산 실행 결과), `ai_analysis_history`(실시간 판정 이력)다. 구조는 [`schema.dbml`](schema.dbml)을 따른다.

**실시간 상태는 Redis에 있으며 SQLite가 아니다.** 다이어그램 기준으로 `Redis · event & state`(Streams `real:events:ais`, Snapshot `real:state:{mmsi}`)와 `Redis · Results`(`real:analysis:{mmsi}`)를 쓴다. `sim:*` 네임스페이스는 시뮬레이션 전용이며 이 파이프라인이 읽거나 쓰지 않는다. Redis는 DB 스키마가 아니므로 `schema.dbml`에 넣지 않고 이 문서의 아래 절에서 키 구조를 관리한다.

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

### ai_analysis_history (실시간 판정 이력, SQLite [설계])
- 역할: Analytics Worker 4-1이 메시지 1건마다 내린 판정을 이력으로 남긴다. 이력·통계·학습용 데이터다.
- 판정 상태: `ok`, `unavailable`(popo-ai 응답 실패), `rejected_input`(스키마 거부), `not_judged_invalid_position`, `not_judged_out_of_order`, `not_judged_too_close`. `unavailable`과 `not_judged_*`는 `alert_level`이 NULL이며 정상으로 해석하지 않는다.
- 시각: `observed_at_utc`는 공급자 관측 시각(파싱 실패 시 NULL), `received_at_utc`는 서버 수신, `computed_at_utc`는 판정 시각, `latency_ms`는 처리 지연.
- 보관: 7일. Analytics Worker가 1,000건마다 오래된 행을 삭제한다.
- 출처: `source_mode`는 항상 `live`. 모델명은 `model`에 기록한다.

### 운영 권고와 MMSI 연결
- 기존 `recommendation_dispatches`에 권고와 응답을 저장한다. 새 `recommendation_dispatch_approvals` 레코드가 있는 권고만 운영 목록에 공개한다. 이전 데모 행은 보존한다.
- `captain_vessel_bindings`에는 관리자 역할 변경 API에서 승인한 MMSI를 저장한다. 계정의 현재 역할 및 MMSI와 일치할 때만 접근할 수 있다.
- 두 테이블은 첫 접근 시 기존 SQLite에 추가된다. 데이터 이전 없이 새 테이블이 비어 있는 상태에서 시작한다.

## Redis 키 구조 (실시간 파이프라인)
| 키 | 자료형 | 담당 | 내용 |
|---|---|---|---|
| `real:events:ais` | Stream | Real Producer → Streams | AISStream PositionReport 1건당 1 엔트리. 값은 문자열 맵이며 `raw`는 JSON 원문 |
| `real:state:{mmsi}` | Hash | State Consumer → Snapshot (latest state) | 선박별 최신 위치·상태·원문 JSON |
| `real:analysis:{mmsi}` | Hash | Analytics Worker → Redis · Results | 선박별 최신 판정 (`status`, `alert_level`, `reason`, `nll_score`, `latency_ms` 등) |

- 소비자 그룹: `state-consumer`(State Consumer), `analytics-worker`(Analytics Worker). 두 그룹은 같은 스트림을 각자 전부 읽는다.
- Stream은 `MAXLEN ~ 200000`으로 상한을 둔다. Redis는 `maxmemory 512mb`, `noeviction`으로 운영한다.
- `sim:events:*`, `sim:state:*`, `sim:analysis:*`는 이 파이프라인에서 생성하지 않는다.

## 관계 및 제약
- 승인된 선장 MMSI는 계정을 참조한다. 운영 권고 승인은 권고 행, 관리자 계정 및 승인에 사용된 AIS 관측을 참조한다. 모의 실행 결과는 별도로 관리한다.
- 중복 허용: 같은 MMSI가 여러 번 수신되면 `ais_observations`에 행이 여러 개 생긴다.
- 인덱스: `(port_code, mmsi, received_at_utc)`, `(port_code, evaluated_at_utc)`, `(mmsi, computed_at_utc)`.

## 마이그레이션 이력
- 2026-11-16: `ais_observations` 최초 생성.
- 2026-11-16: `mvp_recommendation_runs` 추가.
- 2026-11-28: `ai_analysis_history` 추가. Redis 키 구조 정의(Streams, state, analysis). 기존 `ais_observations`는 State Consumer가 채운다.
- 2026-12-08: `users` 추가 (`app/auth.py`). 회원가입/로그인/역할(`admin` | `captain`) 인증 저장용.
- 2026-12-09: `captain_vessel_bindings`, `recommendation_dispatch_approvals`를 추가했다.
