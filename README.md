# POPO MVP — Codex + Claude Code 하네스 v4

**용도:** POPO 개발·테스트·문서 동기화 규칙과 초기 앱. 기능명세서 원본 CSV는 유지한다. 현재 기상 관측 정규화·수집 주기 판단과 조회 API가 구현되어 있으며 실제 외부 API 연결·주기 실행기는 아직 없다. DB/ERD는 구현 전 자리표시자다.

초기 도메인 테스트: `python3 -m unittest discover -s tests -p 'test_marine*.py' -v`. 이는 전체 앱 검사나 외부 API 통합 검사를 대신하지 않는다.

가상환경에서 `python -m pip install -r requirements.txt` 후 `python -m uvicorn app.api.main:app --reload`로 서버를 실행한다. `POPO_KMA_API_KEY`와 `POPO_KMA_STATION_ID`를 서버 환경변수로 설정하면 기상청 단일 관측 지점을 10분마다 조회한다. 미설정 시 `GET /v1/marine-observation`은 비가용을 반환한다. 응답은 EUC-KR 인코딩의 쉼표 구분 표이며, 2026-11-22 실제 응답 샘플 형식에 맞춰 파싱한다. 결측값 규칙은 공식 활용가이드 확인 전까지 샘플 기준 가정이다. 키는 환경변수로만 제공하고 저장소에 기록하지 않는다. API 계약은 [API 가이드](docs/api/README.md)를 참조한다.

실시간 AIS 파이프라인은 Redis Streams가 필요하다. 설정은 `POPO_REDIS_URL`(기본 `redis://127.0.0.1:6379/0`)이며 Redis는 `127.0.0.1`에만 열고 `maxmemory 512mb`, `maxmemory-policy noeviction`으로 운영한다. 판정은 `popo-ai`(`services/popo-ai/`)의 `/predict`를 `POPO_AI_URL`(기본 `http://127.0.0.1:8000`)로 호출한다. 모델 파일(`transformer_b200.pt`)은 저장소에 없으며 서버 `/home/popo/ai_engine`에 해시로 검증해 둔다. Redis 테스트는 `POPO_TEST_REDIS_URL`(기본 `redis://127.0.0.1:6380/15`, DB 15를 비운다)에 연결할 수 있을 때만 실행되고, 없으면 건너뛴다.

제공된 기상 관측·예보 형식을 외부 API 없이 시험할 수 있는 시뮬레이션 입력 경로도 제공한다. 입력은 보관되지 않는다.
사용자 제공 모의 관측 목록에서 지점별 마지막 관측을 조회할 수 있으며 10분 간격은 수집 주기 안내다.
모의 조류 방향·속도와 계획 침로로 ETA/JIT에 넣을 항로 방향 성분을 계산할 수 있다.
동일 관측시각의 모의 조류를 ETA→선석→JIT 흐름에 연결할 수 있다.
인천 기준 MVP 흐름(`/v1/mvp/vessels`, `/alerts`, `/kpis`, `POST /v1/mvp/recommendations`)은 저장된 실제 AIS 원본을 검증·계산한다. 선석 가용시각과 선박 제원은 요청 입력(simulation)이며 권고는 전송하지 않는다. 지도·운영 화면은 이 저장소에 없다. AISStream 위치 메시지 형태의 모의 입력도 기본 좌표 검사와 검증 전 보류 상태를 확인할 수 있다. 서버에 `POPO_AISSTREAM_API_KEY`와 `POPO_AISSTREAM_PORT`(`incheon` 기준 항만 / `busan` 보조 항만)를 설정하면 실제 AISStream 구독을 시도하고, 수신한 위치 관측을 SQLite(`POPO_AISSTREAM_DB_PATH`, 기본 `data/ais_observations.sqlite`)에 저장한다. 직접 지정이 필요하면 `POPO_AISSTREAM_BBOX`(남위,서경,북위,동경 순 십진수 좌표)가 항만 프리셋보다 우선한다. 항만 바운딩 박스는 근사값이며 실제 항만 경계로 검증되지 않았다. 저장된 위치는 모두 미검증 원본이며 실연결은 아직 확인되지 않았다. "인천항 기준" 결과는 인천항 데이터에 한정해 설명하며 다른 항만에 일반화하지 않는다.
전체 관측시각이 있는 모의 항적의 중복·시간 역행·속도 이상을 별도로 비교할 수 있다.
사용자가 지정한 모의 AIS·레이더 관측 쌍은 거리와 시간 기준으로 비교할 수 있다. 실제 센서 매칭이나 위치 인증은 아니다.
모의 레이더 객체 목록을 입력할 수 있지만 실제 레이더 공급자 연결이나 자동 선박 매칭은 없다.
동일 모의 관측의 항적·레이더 비교 결과를 예시 신뢰도에 연결할 수 있으며 점수에 필요한 근거가 없으면 비가용으로 표시한다.
모의 경고 후보의 신뢰도·항적 조건과 입력된 심각도에 따른 목록 및 지도 표시 힌트를 계산한다.
사용자가 지정한 모의 조건으로 JIT 예시 ETA·속도·절감량을 계산할 수 있다. 산식은 검증된 실제 운항 모델이 아니다.
선석 입력 없이 모의 현재 속도 기준 ETA를 별도로 조회할 수 있다.
모의 증거를 입력하면 예시 AIS 신뢰도 점수와 감점 내역을 계산한다. 실제 AIS 이상 탐지나 위치 검증을 대신하지 않는다.
모의 선박·선석 조건의 단일 선박 추천을 시험할 수 있다. 실제 선석 배정은 변경하지 않는다.
모의 VSR 해역·속도·제한속도 비교도 제공하며 공식 해역이나 규정 판정은 수행하지 않는다.
운영 지표는 모의 스냅샷을 전달해 계산하며, 응답의 5분 갱신 간격은 클라이언트 안내다. 운영 지표에 실제 데이터 자동 연결은 아직 없다.
선석 타임라인은 모의 입력을 오늘·12시간·48시간 범위로 조회하고 겹친 점유를 표시한다.
모의 운항 조건 변경 전후의 JIT 계산 결과를 비교할 수 있다. 이벤트가 발생할 때 자동으로 실행되지는 않는다.
사용자가 입력한 모의 경로점의 과거·미래 시각을 보간할 수 있다. 실제 항로·육지 통과 여부가 검증되지 않은 결과다.
선박별로 입력한 모의 항로에 seed 기반 속도와 시각을 재현 가능하게 부여할 수 있다. 자동 항로 생성·육지 검증은 없다.
지도 UI에 전달할 모의 선박 상태·경고 힌트를 만들 수 있다. 실제 지도 화면은 아직 없다.
단일 모의 선박의 항적 분석과 같은 스냅샷의 지도 상태를 함께 조회할 수 있다.
요청에 포함된 모의 선박 제원과 과거 2시간 항적을 시간순으로 조회할 수 있다. 실제 저장 이력 조회는 아직 없다.
단일 모의 선박의 ETA → 선석 추천 → JIT 예시를 한 요청에서 연결할 수 있다.
모의 하역 이력과 현재 진행률로 미보정 종료시각을 추정할 수 있다. 실제 항만 이력 기반 정확도는 아직 검증하지 않았다.
모의 하역 예측의 선박별 권고 영향과 소규모 선박·선석의 총 대기시간 최소 입항 순서를 계산할 수 있다. 실제 스케줄은 바뀌지 않는다.

## 적용

1. 기존 저장소의 `AGENTS.md`, `CLAUDE.md`, `.claude/settings.json`, CI와 코드 구성을 확인하고 병합 전 diff를 검토한다. 기존 파일을 무조건 덮어쓰지 않는다.
2. 에이전트는 `AGENTS.md`와 [문서 동기화 정책](docs/harness/DOCS_SYNC.md), [코드 규칙](docs/engineering/CODING.md), [테스트 규칙](docs/engineering/TESTING.md)을 따른다.
3. [문서 색인](docs/README.md)과 [API 명세](docs/api/README.md), [ERD](docs/db/ERD.md), [시뮬레이션](docs/simulation/SIMULATION.md)을 확인한다. 미구현 API와 DB 테이블을 가정으로 확정하지 않는다.
4. 새 기능을 추가하면 `config/app-checks.json`의 검사와 `config/docs-sync.json` 감시 경로를 확인한다. DB를 구현하면 `config/doc-exporters.json`에 DB 스키마 내보내기 명령을 추가한다.
5. 기능명세서의 요약이 누락된 기능도 정상 개발 대상이다. [MVP 범위](docs/product/MVP_SCOPE.md)는 미승인 제안이며 기능 제거를 뜻하지 않는다.

## 변경 시 필수 문서 동기화

| 바뀐 내용 | 함께 확인하고 갱신할 문서 |
|---|---|
| API 라우트/요청·응답·오류 | [`docs/api/openapi.json`](docs/api/openapi.json), [API 가이드](docs/api/README.md), 데이터 계약·테스트 |
| DB 테이블/컬럼/관계/마이그레이션 | [`docs/db/schema.dbml`](docs/db/schema.dbml) + [ERD](docs/db/ERD.md), DB 테스트 |
| 시뮬레이터 동작/계수/항로 | [시뮬레이터](docs/simulation/SIMULATION.md) 및 불변조건·회귀 테스트 |
| 실행/설치/환경 변수/의존성 | **이 README** + [실행 환경](docs/engineering/stack-and-commands.md) |
| 개발 규칙/훅/CI | [검증 규칙](docs/harness/VALIDATION.md), 개발 절차·README |
| 그 외 기능·사용자 동작 | 영향받은 기능/아키텍처/설명 Markdown, 관련 테스트 |

코드 변경마다 [개별 변경 기록](docs/changes/README.md)을 작성하며, 문서 변경이 정말 필요 없다면 근거를 기록한다. 실제 영향이 없는 문서를 의미 없이 건드리지 않는다. Markdown의 내부 링크는 정적으로 검사하지만 설명의 의미는 별도 리뷰한다.

## 로컬 검사

```bash
python3 scripts/harness/check.py --strict-baseline
python3 scripts/harness/check_docs.py              # 정적 문서 검사만
python3 -m unittest discover -s tests/harness -v
python3 scripts/harness/run_app_checks.py           # 앱 소스가 없으면 SKIP
```

실제 Git 변경사항과 API·DB 생성물까지 확인하려면 비교할 커밋을 지정한다.

```bash
python3 scripts/harness/check_docs.py --base <비교할-Git-SHA> --head HEAD --run-exporters
```

`--base` 없이 `check_docs.py`를 실행하면 변경 파일의 문서 동기화 검증은 **수행되지 않는다.** GitHub Actions에서는 push/PR 비교 SHA를 제공해 검증한다. 최초 커밋은 비교할 이전 SHA가 없어 문서 구조만 검사하므로 초기 문서를 사람이 별도로 리뷰해야 한다.

기능명세 CSV를 수정할 때는 `python3 scripts/harness/update_spec_baseline.py --reason "승인 근거"`를 실행해 기준선과 변경 이력을 함께 리뷰한다.

## 검증 책임과 한계

- Codex와 Claude Code는 공통 지침을 따르며 `popo-feature`, `popo-review`, `popo-doc-sync` 스킬을 지원한다.
- Claude Code의 변경 후 훅은 문서·하네스 정적 오류를 피드백한다. **파일 편집 직후 훅이 모든 문서 동기화를 확정하는 것은 아니다.** GitHub Actions가 diff 기반 검사를 수행한다.
- GitHub Actions/브랜치 보호는 **실제 GitHub 저장소에 올리고 활성화해야** 자동 실행·필수 통과를 강제할 수 있다.
- 변경 기록과 문서 동기화 검사는 일부 기계적 근거일 뿐, 문서의 의미가 코드와 정확히 일치한다는 증명은 아니다. API·DB는 실제 내보내기 비교를, 문서 자연어는 코드 리뷰를 함께 적용한다.

## 참고
- Codex AGENTS.md: https://developers.openai.com/cookbook/examples/codex/iterating-development-workflows-with-codex
- Claude Code instructions: https://code.claude.com/docs/en/memory
- Claude Code hooks: https://code.claude.com/docs/en/hooks
- GitHub Actions Python: https://docs.github.com/en/actions/tutorials/build-and-test-code/python

## v4: Ruff · Bandit · Alembic

CI에서는 품질 도구를 설치한 다음 아래 검사를 실행한다.

```bash
python3 -m pip install -r config/harness-requirements.txt
python3 scripts/harness/check_python_quality.py  # ruff check ., 앱 Python 포맷, bandit
python3 scripts/harness/check_db.py --static-only # DB 구조만, DB 접속 없음
python3 scripts/harness/check_db.py               # DB 코드 존재 시 테스트 DB 검사
```

- Ruff 린트와 Bandit은 지금 존재하는 하네스 Python 코드부터 검사한다. 실제 앱 Python 파일이 생기면 `ruff format --check` 대상이 된다. 검사 도구가 미설치라면 자동으로 통과하지 않고 **FAIL**한다.
- DB 모델/마이그레이션이 없으면 Alembic은 **SKIP**한다. DB 코드가 생기면 안전한 격리 실행이 구현될 때까지 실제 DB 검사를 차단하고 FAIL한다.
- 현재 CI는 실제 DB를 기동하지 않는다. 격리된 DB 검사 구현이 필요하다. [스택·검증 명령](docs/engineering/stack-and-commands.md)을 참고한다.
- Ruff/Bandit/Alembic이 통과해도 애플리케이션 테스트, API·ERD 문서 동기화, 보안 설계 리뷰는 별도 필수다.

JIT 비교 대상 전체를 페이지로 조회하는 백엔드 API는 [JIT 권고 비교 페이지](docs/api/README.md#jit-권고-비교-페이지)를 참조한다.

관리자 권고 전송과 선장 응답의 인증·MMSI 승인·실제 AIS 검증 요구사항은 [운영 권고 API](docs/api/README.md#관리자-권고-전송과-선장-응답)를 참조한다.

기본 비밀번호로 잠긴 시드 관리자는 [운영자 부트스트랩](docs/engineering/stack-and-commands.md#시드-관리자-복구)으로 복구한다.
