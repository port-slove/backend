# 저장소 연동 시 기술 스택·명령 등록

현재 관측 정규화 코드와 FastAPI 조회 서버가 있다. Python 의존성은 `requirements.txt`에 명시하며 설치 후 `python -m uvicorn app.api.main:app --reload`로 실행한다. 실제 외부 공급자와 수집 실행기는 아직 연결되지 않았다.
기존 논의에서 백엔드는 FastAPI, 데이터 스트림은 Redis Streams, 실행 환경은 Docker Compose를 고려한다. 다른 프레임워크·폴더 구조는 단정하지 않는다.

## 소스 확장 시 할 일
1. 실제 manifest (`pyproject.toml`, `requirements.txt`, `package.json`, `compose.yaml` 등)와 실행 경로 확인.
2. 빌드/정적/단위/계약/통합 명령을 로컬에서 재현한 뒤 `config/app-checks.json`에 **명령 배열**로 입력. 쉘 파이프/리디렉션이 필요한 경우 저장소의 검증된 스크립트에 넣고 이 파일에서는 그 스크립트를 호출.
3. 통합 테스트 의존 서비스는 CI에서 안전한 테스트 전용 환경으로 기동. 외부 실제 AIS/VTS/해경/권고 전송 금지.
4. API 라우트와 DB 모델/마이그레이션 생성 경로에 맞춰 `config/docs-sync.json` 패턴을 수정한다. `config/doc-exporters.json`에 FastAPI OpenAPI 생성 명령과 DBML 스키마 출력 명령을 등록한다. 출력은 표준출력으로 전달하고 저장된 명세와 비교한다.
5. README의 설치·실행·환경 변수·구성요소 설명을 실제 저장소에 맞게 수정하고 `docs/architecture/ARCHITECTURE.md`, `docs/api/README.md`, `docs/db/ERD.md`에도 반영한다.
6. `python3 scripts/harness/run_app_checks.py`, `python3 scripts/harness/check_docs.py --base <비교 커밋> --run-exporters` 및 GitHub Actions 실행 결과 확인. 브랜치 보호에 CI 필수 체크 설정.

검사 명령이 없다고 테스트를 생략하는 것이 아니라, **앱 소스가 발견되면 설정 누락으로 실패**시키는 구조다. 감지 가능한 표준 경로 이외의 구조를 쓰면 `config/app-checks.json`의 `app_indicators`를 보완해야 한다.

## Python 정적 분석·보안·DB 검사 (v4)
```bash
python3 -m pip install -r config/harness-requirements.txt
python3 scripts/harness/check_python_quality.py
python3 scripts/harness/check_db.py --static-only
# DB 코드가 있으면 격리 실행 구현 전까지 FAIL (실제 DB에 접속하지 않음)
python3 scripts/harness/check_db.py
```
- DB 모델이 생기면 Alembic 구조와 안전하게 격리된 테스트 DB 검사가 필요하다. 현재 실제 DB 검사는 구현되지 않았다.
- `config/app-checks.json`의 lint/unit/contract/integration 설정은 기존대로 별도 연결한다. Ruff/Bandit/Alembic은 고정된 독립 게이트이므로 앱 테스트 명령을 빼더라도 생략되지 않는다.
- 애플리케이션 의존성은 실제 `requirements.txt`/`pyproject.toml`을 통해 CI 설치한다. 더 복잡한 설치·모노레포 구조라면 CI 설치 단계를 조정하고 명세와 README를 같이 갱신한다.

AISStream 수집은 `requirements.txt`의 websockets가 필요하다. 서버 환경변수 `POPO_AISSTREAM_API_KEY`와 `POPO_AISSTREAM_BBOX`를 모두 설정할 때만 구독을 시도한다. 좌표는 최소위도,최소경도,최대위도,최대경도다. 실제 공급자 연결은 아직 검증하지 않았다.

실시간 파이프라인은 `requirements.txt`의 `redis==5.2.1`(redis-py asyncio)과 Redis 서버가 필요하다. 서버 Redis는 Rocky 8.8 저장소의 5.0.3이며 `127.0.0.1`에만 연결한다. `POPO_REDIS_URL`로 주소를 바꾼다. 판정은 `POPO_AI_URL`(기본 `http://127.0.0.1:8000`)의 popo-ai `/predict`를 호출한다.

테스트 명령:
- 백엔드: `python -m unittest discover -s tests -p "test_*.py"`. Redis 파이프라인 테스트는 `POPO_TEST_REDIS_URL`(기본 `redis://127.0.0.1:6380/15`)에 연결될 때만 실행된다.
- popo-ai: `python -m unittest discover -s services/popo-ai/tests -p "test_*.py"`. torch와 numpy가 필요하다.

자동 배포: 백엔드는 main push 후 `Harness`가 통과하면 `.github/workflows/deploy.yml`이, 프론트는 프론트 저장소 CI가 통과하면 그 저장소의 `deploy.yml`이 SSH로 서버에 배포한다. 서버 준비는 root로 `bash scripts/deploy/install-ci-deploy.sh <서버 공인 주소>`를 한 번 실행하고, 출력된 값을 각 저장소의 GitHub Environment `production`에 등록한다. 서버 쪽 동작·복원 규칙은 `scripts/deploy/popo-deploy.sh`에 있다. 프론트 릴리스는 `/home/popo/releases/frontend/`에 최근 3개, 백엔드 백업은 `/home/popo/releases/backend/`에 최근 3개를 남긴다. 배포된 커밋은 각 위치의 `REVISION` 파일로 확인한다.

프론트 서버가 127.0.0.1:3001, 백엔드가 127.0.0.1:3000에서 실행되는 기존 Nginx 서버는 `scripts/deploy/frontend-nginx.sh`를 root로 실행해 연결할 수 있다. 스크립트는 기존 `/etc/nginx/conf.d/popo.conf`가 예상한 단일 `location /`을 포함할 때만 변경하고, 실패하면 백업을 복원한다. 실제 서버 적용과 접속 검증은 사용자 실행 결과를 확인해야 한다.

## 시드 관리자 복구

관리자가 이미 생성된 DB에서는 `POPO_ADMIN_PASSWORD` 변경만으로 해시가 갱신되지 않는다. 서비스를 중지하고 백업한 뒤, 백엔드 작업 디렉터리에서 서비스와 같은 `POPO_AISSTREAM_DB_PATH`, `POPO_ADMIN_EMAIL` 설정으로 `.venv/bin/python -m app.bootstrap_admin`을 실행한다. 프롬프트에 새 비밀번호(12~128자)를 입력한다. 지정한 기존 관리자만, 기본 비밀번호인 경우에만 변경한다. 기존 JWT가 권한을 얻지 않도록 **서비스를 다시 시작하기 전에** `POPO_AUTH_SECRET`도 새 난수로 교체한다. 모든 사용자가 다시 로그인해야 한다. 비밀번호는 HTTPS 또는 SSH 터널에서만 사용한다.

## 시연 JIT 선박 5척

서비스 계정으로 `POPO_JIT_DEMO_DB=/별도/시연.sqlite python -m app.jit_demo`를 실행하고 같은 환경 변수를 백엔드에 설정한다. 기존 로그인 DB에는 `test1@example.test`부터 `test5@example.test`까지 선장 계정과 990000001~990000005의 승인된 MMSI를 순서대로 연결한다. 시연 DB를 운영 AIS DB와 공유하지 않는다. 다시 시드해도 응답 상태는 보존한다.
