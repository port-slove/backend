# 변경 기록: VSR 모의 비교

## 변경 사항
- 호출자가 제공한 모의 해역 포함 여부와 속도·제한속도를 비교한다. 미검증 위치는 보류한다.
- 공식 VSR 경계·제한속도 조회, 실제 규정 판정 및 외부 전송은 포함하지 않는다.

## 반영 문서
- OpenAPI, API 안내, 데이터 계약, 아키텍처, README, 하네스 안내와 작업 계획을 갱신했다. DB와 항로 시뮬레이터는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: VSR 경계·보류 테스트를 포함한 14개 검사 통과. `python3 -m unittest discover -s tests/harness`: 51개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드는 없어 `check_db.py` 생략. 초기 커밋이 없어 Git diff 문서 검사와 공식 VSR 규정 검증은 미실행.
