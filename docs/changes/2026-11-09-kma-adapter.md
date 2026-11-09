# 변경 기록: 기상청 관측 어댑터 초안

## 변경 사항
- 기상청 해양관측 주소의 지정 지점을 HTTPS로 조회하고 풍향·풍속·유의파고를 기존 모델로 정규화하는 어댑터 초안을 추가했다. 요청의 인증키는 오류 메시지에 포함하지 않는다.
- 공식 문서에서 확인한 필드명이 있는 공백 구분 표를 가정하며, 실제 응답 형식과 결측 코드가 확인되지 않아 미지의 형식과 음수는 실패로 처리한다. 서버에는 연결하지 않았고 실제 수집이 시작되지 않는다.

## 반영 문서
- 작업 계획, 아키텍처와 하네스 검증 설명을 갱신했다. HTTP API, DB, 시뮬레이션의 외부 계약이나 스키마는 변하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/check_python_quality.py`: Ruff lint·format과 Bandit 통과.
- `python3 scripts/harness/run_app_checks.py`: 어댑터의 가짜 응답 검사를 포함해 6개 검사 통과. `python3 -m unittest discover -s tests/harness`: 51개 통과.
- `python3 scripts/harness/check.py --strict-baseline`, `python3 scripts/harness/check_docs.py`: 통과. `python3 scripts/harness/check_db.py`: DB 코드가 없어 생략.
- 실제 공급자 호출 및 응답 형식은 미검증이다. 첫 커밋 전이므로 Git diff 기반 문서 동기화 검사도 미실행이다.
