# 문서 동기화 정책 — Codex / Claude Code 공통

## 원칙

**코드 변경과 문서 갱신은 하나의 작업**이다. 기능 동작, API 계약, DB 스키마, 설정, 배포, 시뮬레이션 규칙 등이 바뀌면 영향받는 문서를 코드와 같은 변경 묶음에 갱신한다. README 및 모든 Markdown 파일은 실제 구현과 어긋난 내용을 두지 않는다. 코드가 없거나 근거가 불충분하면 확정된 구조를 지어내지 않고 '미구현/가정'으로 표시한다.

**무조건 모든 문서를 수정한다는 뜻은 아니다.** 변경으로 인해 실제로 문서가 달라져야 하는 곳만 갱신한다. 변경 대상 파일이 문서에 영향을 주지 않는 경우 `docs/changes/` 기록에 `영향 없음`의 구체적 근거를 남긴다. 단순히 스크립트를 통과시키려고 의미 없는 문구를 추가하지 않는다.

## 단일 기준(동일한 사실을 여러 곳에 중복 정의하지 않기)

| 사실 | 기준 문서 | 연관 문서/검증 |
|---|---|---|
| HTTP API·스키마·상태 코드 | [OpenAPI](../api/openapi.json) | [API 사용 가이드](../api/README.md), [데이터 계약](../engineering/contracts.md), API 계약 테스트 |
| DB 테이블·컬럼·FK·관계 | [DBML](../db/schema.dbml) | [ERD](../db/ERD.md), 마이그레이션, DB 통합 테스트 |
| 설계·데이터 흐름 | [아키텍처](../architecture/ARCHITECTURE.md) | [기능명세](../product/feature-spec.csv), [불변조건](../engineering/invariants.md) |
| 시뮬레이션 모델 | [시뮬레이터](../simulation/SIMULATION.md) | [불변조건](../engineering/invariants.md), 고정 seed 회귀 테스트 |
| 실행·설치·환경 변수 | 루트 [README](../../README.md) | [실행 환경](../engineering/stack-and-commands.md), CI |
| 기능 요구사항/변경 | [기능명세](../product/feature-spec.csv) | [MVP 범위](../product/MVP_SCOPE.md), 작업 기록 및 테스트 |
| 하네스 동작 | [검증 경로](VALIDATION.md) | [작업 절차](WORKFLOW.md), 루트 README |

## 에이전트가 반드시 할 일

1. **작업 시작 전:** 영향 가능성이 있는 코드·문서·명세 및 [문서 동기화 설정](../../config/docs-sync.json)을 읽는다. 관련 구현이 없다면 기본 명세를 추정해서 작성하지 않는다.
2. **작업 중:** API·DB·시뮬레이션·실행 명령 변경을 발견하면 즉시 관련 문서와 계약/회귀 테스트를 함께 수정한다. 다른 문서에 동일 사실이 있으면 찾아서 갱신하거나 기준 문서 링크로 치환한다.
3. **작업 완료 전:** `docs/changes/YYYY-MM-DD-설명.md`에 변경 기능·수정 내용·수정 문서·영향 없는 범주의 근거·검증 결과를 기록한다. [템플릿](../changes/TEMPLATE.md) 사용.
4. **자동 검사:** `python3 scripts/harness/check_docs.py`(정적 구조·링크 확인), Git 변경 범위를 알면 `python3 scripts/harness/check_docs.py --base <비교할 커밋> --head HEAD --run-exporters`(변경 동기화 및 실제 명세 스냅샷 비교) 실행. `<비교할 커밋>`은 실제 Git SHA/브랜치 기준으로 대체한다.
5. **완료 보고:** 코드 변경, 함께 갱신된 문서, 의도적으로 미변경한 문서와 근거, 실행/미실행 검사를 구분한다. 자동 검사 통과를 문서 내용의 실제 진실성 증명이라고 표현하지 않는다.

## 코드/문서 변경 영향표

- API 라우트·요청/응답 계약 → `docs/api/openapi.json` 우선. API 가이드, 데이터 계약, 프론트 소비자, 계약 테스트 영향 검토
- DB 모델·마이그레이션/스키마 → `docs/db/schema.dbml` + `docs/db/ERD.md` 동기화, DB 테스트·API 영향 검토
- 시뮬레이션 로직 → `docs/simulation/SIMULATION.md`, [불변조건](../engineering/invariants.md) 및 데이터 출처 표시 영향 검토
- Docker/의존성/환경 변수/실행법 → 루트 `README.md` + `docs/engineering/stack-and-commands.md` 동기화
- 하네스/CI/스킬/검사 규칙 → `docs/harness/VALIDATION.md` 동기화 및 루트 README/WORKFLOW 검토
- 나머지 코드 → 사용자 기능·운영·계산/의사결정에 영향을 주는 문서를 탐색해 반영. 영향이 없으면 구체적 이유 기록

## 자동 검증이 **보장하는 것과 보장하지 못하는 것**

- 하네스 구조·필수 문서 존재·Markdown 상대경로 링크·OpenAPI 기본 형식 일부를 정적으로 검사한다.
- Git 변경 경로에 따라 필수 문서 변경 여부를 확인하고, 변경 기록의 수정 항목이 실제 diff에 포함되었는지 확인한다. 문서 수정 없는 변경은 `영향 없음`의 정당화 기록을 요구한다.
- API/DB 코드를 변경하면 `config/doc-exporters.json`의 **실제 생성 명령** 실행을 요구하며, 생성 결과가 기준 명세와 동일한지 확인한다. 소스가 없으므로 현재는 설정이 비어 있다. API/DB 구현 시 반드시 생성기부터 연결해야 한다.
- 정적 검사만으로 **문서 간 의미적 모순, 구현과 자연어 설명의 일치, DB 모델과 데이터 보존 정책의 적절성, 리뷰용 영향 없음 근거의 진실성은 판단하지 못한다.** 인적 리뷰와 실제 테스트가 필요하다.
- Git 기반 동기화 검사는 `--base`가 없으면 자동 수행되지 않는다. CI는 비교 커밋을 제공한다. 새 저장소 최초 커밋은 비교할 이전 커밋이 없으므로 구조 검사만 가능하며 최초 문서 기준선을 별도 리뷰한다.

## 새 경로 추가 시

소스 폴더 구조가 달라져 `config/docs-sync.json`의 패턴에 걸리지 않는 경우, 관련 패턴을 추가하고 회귀 테스트를 갱신한다. 인식하지 못한 일반 코드 변경도 변경 기록을 요구한다. **코드 위치를 바꿔 검사를 회피하지 않는다.**
