# 변경 기록: 운영 상태 대시보드

## 변경 사항
- `GET /v1/ops/health`: 백엔드, Redis, popo-ai, AISStream 구독, 최근 수신 이벤트, 최근 15분 판정 파이프라인 상태를 `ok`/`degraded`/`unavailable`과 사유로 반환한다.
- `GET /ops`: 같은 데이터를 10초마다 갱신해 보여 주는 HTML 페이지(외부 자산 없음).
- 백엔드 ↔ popo-ai 연결(`ai_link`), popo-ai 세부 정보(`popo_ai`: 모델, 임계값, 왕복 시간), Redis 워커 상태(`workers`)를 추가했다. 워커는 소비자 그룹의 미확인 메시지 수와 마지막 전달 ID로 판단한다.
- `AiAnalysisHistory.summary()`: 시간 창 안의 상태별 건수와 `ok` 판정의 지연 p50·p95를 계산한다.

## 반영 문서
- `docs/api/README.md`: 두 엔드포인트와 접근 방법(SSH 터널)을 설명했다.
- `docs/api/openapi.json`: `export_openapi`로 다시 생성했다.

## 영향 없음
- `database`: 테이블과 컬럼은 바뀌지 않았다. 기존 이력 테이블을 읽기만 한다.

## 검증
- `python3 -m unittest discover -s tests -p 'test_*.py'`: 230개 중 Redis 테스트 9개는 로컬 Redis 미기동으로 건너뜀. 규칙, 이력 요약, 엔드포인트, 페이지 테스트 통과.
- 서버 배포 후 `/v1/ops/health`와 `/ops`를 확인할 예정이다.
