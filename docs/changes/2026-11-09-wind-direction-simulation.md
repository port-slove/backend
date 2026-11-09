# 변경 기록: 모의 상대풍향 반영

## 변경 사항
- ETA·JIT에 항로 대비 바람이 불어오는 상대각을 필수 입력으로 추가한다. 예시 손실률은 정면풍 성분과 파고를 사용하며 후풍의 이득은 추정하지 않는다. 누락된 풍향을 임의로 채우지 않는다.
- 모형 버전은 `example-eta-v3`, `example-jit-v3`다. 예시 계수는 실제 선박 성능이나 검증된 기상 보정식이 아니다.

## 반영 문서
- OpenAPI, API 안내, 데이터 계약, 사용자 결정 및 JIT 작업 계획과 테스트를 갱신했다. DB와 실제 외부 연동은 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 정면풍·후풍 및 ETA·JIT 회귀를 포함한 23개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사와 실제 모델 정확도 검증은 미실행이다.
