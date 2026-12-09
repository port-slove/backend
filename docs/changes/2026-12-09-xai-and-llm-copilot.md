# 변경 기록: XAI 4종 분석 및 LLM 게이트웨이 코파일럿 API 추가

## 변경 사항
- `app/xai.py`: 선박별 AIS 관측 기반 XAI 4종(원인별 기여도 %, 31시점 이상 타임라인, 95% 예측 신뢰 반경 및 이탈 거리, Transformer Attention 집중 시점) 추출 모듈을 추가했다.
- `app/llm_client.py`: OpenAI 호환 `/chat/completions` 게이트웨이(`POPO_LLM_BASE_URL`, `POPO_LLM_API_KEY`, `POPO_LLM_MODEL`, 기본값 `https://gateway.aitestbed.kr/v1` / `claude-sonnet-5-5`) 클라이언트를 추가했다.
- `app/llm_client.py`: 프록시에서 504가 발생하기 전에 LLM 요청 실패를 처리할 수 있도록 기본 게이트웨이 타임아웃을 20초에서 6초로 줄였다.
- `app/api/llm_routes.py`, `app/api/main.py`: `GET /v1/ops/vessels/{mmsi}/xai`, `POST /v1/llm/reliability-briefing`, `POST /v1/llm/action-draft`, `POST /v1/llm/captain-copilot`, `POST /v1/llm/shift-report`, `POST /v1/llm/vessel-filter` 엔드포인트를 등록했다.

## 반영 문서
- `docs/api/openapi.json`: `app.openapi()` 출력으로 XAI 및 LLM 엔드포인트 명세를 갱신했다.

## 영향 없음
- `database`: 기존 SQLite 테이블 스키마는 변경하지 않고 조회만 수행한다.
- `other`: `app/xai.py`, `app/llm_client.py`는 신규 XAI/LLM 라우트 전용 보조 모듈로 기존 AIS 수집 파이프라인에 영향을 주지 않는다.

## 검증
- `.venv/bin/python -m unittest discover -s tests -p "test_*.py"`: `tests/test_llm_and_xai.py` 3건 포함 전체 단위 테스트 통과 (Redis 미실행 9건 스킵).
- `python scripts/harness/check_python_quality.py`: Ruff lint, Ruff format, Bandit 통과.
