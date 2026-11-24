# 변경 기록: 기상청 해양관측 응답 파싱 수정

## 변경 사항
- 실제 응답 샘플(2026-11-22 서버 호출)이 EUC-KR 인코딩의 쉼표 구분 표인데, 어댑터는 UTF-8과 공백 구분만 처리해 `collection_failed`가 나왔다. 디코딩을 `cp949`로 바꾸고, 열 순서 `TP, TM, STN_ID, STN_KO, LON, LAT, WH, WD, WS, WS_GST, TW, TA, PA, HM`에 맞춰 지점 행을 파싱하도록 수정했다.
- 빈 측정값은 None(비가용)으로 처리하며, 음수·비정상 시각·형식 불일치·디코딩 실패는 기존과 같이 실패로 처리한다.

## 반영 문서
- `README.md`: 응답 형식(EUC-KR 쉼표 구분)과 샘플 기준 파싱 설명으로 "형식 미검증" 문장을 교체했다.
- `docs/api/README.md`: 관측 원본 형식, 지점 행 선택, 빈 값과 실패 규칙을 샘플 기준으로 설명하도록 갱신했다.

## 영향 없음
- `api`: `/v1/marine-observation`의 응답 필드, 타입, 상태값은 그대로다. 변경은 어댑터 내부 파싱이며 OpenAPI 계약(`docs/api/openapi.json`)은 갱신하지 않았다.

## 검증
- `python3 -m unittest discover -s tests -p 'test_*.py'`: 209개 테스트 통과. 실제 응답 샘플 기준 지점 선택, KST 변환, 빈 값, 실패 경로를 포함한다.
- `python3 scripts/harness/check_python_quality.py`: Ruff lint와 format, Bandit 통과.
- `python3 scripts/harness/check_docs.py --base origin/main --head HEAD --run-exporters`: 통과.
- 배포 서버에서 지점 `22101` 호출로 `status=available`, `source_mode=live` 확인.
- 미검증: 결측 표기 규칙(빈칸 외 특수값)은 공식 활용가이드가 없어 샘플 기준 가정이다.
