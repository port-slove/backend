# 변경 기록: AISStream 핸드셰이크 제한 60초 및 진단 로그

## 변경 사항
- AISStream WebSocket 핸드셰이크 제한 시간을 30초에서 60초로 늘렸다. 서버에서 DNS·TCP·TLS는 약 0.5초인데 AISStream이 업그레이드 응답을 11~29초 뒤에 보내는 것을 확인했다. 30초 제한이 경계여서 재연결이 반복됐다.
- 연결 단계별 진단 로그를 운영에 유지한다: `handshake ok`, `subscription sent`, `first frame <MessageType>`, `subscribed, first valid position`. 소요 시간과 메시지 종류만 기록하며 메시지 내용과 키는 기록하지 않는다.

## 반영 문서
- 없음. API, DB, 설정 항목과 명령은 바뀌지 않았다.

## 영향 없음
- `other`: 수집기의 내부 연결 제한 시간과 로그만 바뀌었다. 외부 계약, 저장 스키마, 환경 변수는 변하지 않는다.

## 검증
- `python3 -m unittest discover -s tests -p 'test_*.py'`: 223개 테스트 통과(로컬 Redis 미기동으로 Redis 테스트 9개 건너뜀. 서버 임시 Redis에서는 이전에 통과 확인).
- 서버 측정: DNS 0.003s, TCP 0.25s, TLS 0.5s, 업그레이드 응답 11.6s·15.0s·26.9s(세 번 측정, 임시 헤더 사용).
- 60초 제한 배포 후 재연결 동작은 아직 관찰하지 않았다.
