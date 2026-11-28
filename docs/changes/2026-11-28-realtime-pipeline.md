# 변경 기록: 실시간 파이프라인 (Redis Streams)

## 변경 사항
- 다이어그램(`infra/popo_architecture_engineering.png`) 이름대로 실시간 파이프라인을 구현했다. `Real Producer` → Redis Streams `real:events:ais` → `State Consumer` → Snapshot `real:state:{mmsi}` 및 `Analytics Worker` 4-1(popo-ai `/predict`) → Redis · Results `real:analysis:{mmsi}` 및 SQLite 이력 `ai_analysis_history`.
- 판정은 메시지 1건마다 즉시 수행하며 배치하지 않는다. 같은 선박 메시지는 스트림 순서대로 처리한다.
- `GET /v1/ais/positions`는 메모리가 아니라 Redis 스냅샷에서 읽는다. 신규 `GET /v1/ais/analysis`(최신 판정), `GET /v1/ais/analysis/history`(SQLite 이력)를 추가했다.
- 상태 값 `storage_unavailable`(기존 코드가 쓰던 값, 계약에 누락돼 있었음)과 `redis_unavailable`을 계약에 추가했다.
- `popo-ai`가 응답하지 않거나 스키마를 거부하면 `unavailable`/`rejected_input`으로 기록하며 정상으로 바꾸지 않는다. 시각 역전·근접 중복은 `not_judged_*`로 기록한다.
- 기존 메모리 기반 수집 경로(`records`)와 수집기 안의 SQLite 직접 저장을 제거했다. 원본 관측 저장은 State Consumer가 수행한다.
- `redis==5.2.1`을 `requirements.txt`에 추가했다. 서버 Redis는 5.0.3이다.
- AISStream WebSocket 핸드셰이크 제한 시간을 10초에서 60초로 늘렸다. 서버에서 DNS·TCP·TLS는 약 0.5초인데 AISStream이 업그레이드 응답을 11~29초 뒤에 보내는 것을 확인했다(진단 로그의 `handshake ok after 29.2s`). 서버에서 TLS 핸드셰이크가 10초를 넘기는 경우가 확인됐고, 그 때문에 구독이 시작되지 않았다(수동 프로브로 실제 프레임 수신 확인).
- 워커 3개(`ais-producer`, `state-consumer`, `analytics-worker`)를 `supervise`로 감쌌다. 예외가 나면 지수 백오프(1초→최대 30초)로 재시작하며, 로그에는 예외 종류만 남긴다(예외 문구에는 연결 정보가 들어갈 수 있다).
- AISStream 연결 로그: 세션이 끝나면 예외 종류만 남긴다. 유효한 위치 메시지를 받으면 구독 상태를 `subscribed`로 바꾼다(구독 확인 프레임이 누락돼도 상태가 `connecting`에 머물지 않도록).
- AISStream 수신에 무응답 제한(120초)을 두었다. 프레임이 120초 동안 없으면 세션을 끊고 재연결한다. 서버 재시작 뒤 TCP는 열려 있는데 데이터가 오지 않는 상태가 관찰돼, 조용한 소켓을 장애로 취급하도록 했다.
- `popo-ai` 소스를 `services/popo-ai/`로 옮겨 저장소에서 관리한다. 모델 파일은 제외한다(`.gitignore`).

## 반영 문서
- `docs/db/ERD.md`: `ai_analysis_history` 엔티티, Redis 키 구조, 마이그레이션 이력을 추가했다.
- `docs/db/schema.dbml`: `ai_analysis_history` 테이블과 인덱스를 추가했다.
- `docs/api/README.md`: `/v1/ais/positions` 데이터 원천을 Redis로 바꾸고 `/v1/ais/analysis`, `/v1/ais/analysis/history`를 추가했다.
- `docs/api/openapi.json`: `export_openapi`로 다시 생성했다.
- `README.md`: Redis와 `popo-ai` 실행 설정, Redis 테스트 조건을 추가했다.
- `docs/engineering/stack-and-commands.md`: `redis` 의존성, Redis 설정, 백엔드와 popo-ai 테스트 명령을 추가했다.

## 영향 없음
- `harness`: 하네스 검사 파일과 CI 워크플로는 변경하지 않았다.

## 검증
- `python3 -m unittest discover -s tests -p 'test_*.py'`(`POPO_TEST_REDIS_URL=redis://127.0.0.1:6380/15`로 로컬 `redis-server` 사용): 218개 테스트 통과. Redis 파이프라인 테스트 14개는 실제 Redis에서 실행됐다.
- `services/popo-ai` 테스트(엔진 6개, HTTP 3개) 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff lint, Ruff format, Bandit 통과.
- 미검증: 서버 Redis(5.0.3)에 대한 파이프라인 통합 실행, 실제 AISStream 연결 후 지연 측정(목표 p95), 부하 테스트(60척 기준 평균 약 12건/초, 피크 약 40건/초 가정).

## 진단 로그 (운영 유지)
- `AISStream attempt N: handshake ok / subscription sent / first frame <MessageType> / subscribed, first valid position`은 연결 단계별 소요 시간을 남긴다. 메시지 내용과 키는 기록하지 않는다.
