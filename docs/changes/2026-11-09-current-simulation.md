# 변경 기록: 모의 항로 방향 조류 반영

## 변경 사항
- ETA·JIT 예시 입력에 필수 `current_along_track_kn`을 추가하고 항로 방향 성분을 대지 진행속도에 더한다. 순방향은 양수, 역방향은 음수며, 유효 진행속도 0 이하는 비가용이다. 값이 없으면 0으로 대체하지 않는다.
- 모형 버전을 `example-eta-v2`, `example-jit-v2`로 갱신했다. 값은 호출자가 제공한 모의 성분이며 조류 실제 관측이나 방향 벡터 변환은 구현하지 않았다.

## 반영 문서
- OpenAPI, API 가이드, 데이터 계약, 사용자 결정, JIT 작업 계획과 관련 테스트를 갱신했다. DB와 외부 연동은 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 순·역조류, 조류 누락, 유효 진행속도 경계와 기존 회귀를 포함한 20개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사와 실제 조류 검증은 미실행이다.
