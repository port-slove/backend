# 변경 기록: 모의 하역 종료 예측

## 변경 사항
- 사용자가 요청한 연구 조사를 바탕으로 같은 선석·선종·화물의 최근성·제원·동일 선박 가중 중앙값과 현재 누적 처리량을 결합한 모의 예시 추정식을 추가했다. 이력 부족·편중·미래 이력·오래된 관측을 구분한다.
- 논문의 실증 모델을 복제한 것은 아니며 합성 데이터로만 동작을 검사했다. 실제 데이터 기반 정확도 개선은 미검증이다. 자동 선석 스케줄 변경·영향 선박 권고 전파는 하지 않는다.

## 반영 문서
- OpenAPI, API 안내·연구 근거, 데이터 계약, 아키텍처, 시뮬레이션, README, 하네스 안내, 사용자 결정, 기능 추적과 작업 계획을 갱신했다. DB·실제 외부 상태는 변경하지 않았다.

## 검증
- 가상환경 PATH에서 `python3 scripts/harness/run_app_checks.py`: 합성 이상치·이력 유사성·시간 경계·부족 근거를 포함한 26개 검사 통과. `python3 -m unittest discover -s tests/harness`: 52개 통과.
- `python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. `check.py --strict-baseline`과 정적 `check_docs.py` 통과. DB 코드가 없어 `check_db.py` 생략. 최초 커밋 전이라 Git diff 문서 검사와 실제 항만 이력에 대한 정확도 검증은 미실행이다.
