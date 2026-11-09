# 변경 기록: 기상 관측 정규화 기반

## 변경 사항
- 기상·조류 정보 수집의 첫 단계로 기상청 관측 지점, 풍향·풍속·유의파고를 정규화한다. KST 관측과 수신 시각을 UTC로 변환하고 출처와 live 모드를 보존한다. 값이 없으면 None이며 잘못된 값과 미래 관측 시각은 거부한다.
- 공급자 응답의 결측 코드는 아직 해석하지 않는다. 실제 수집·주기 실행기·조류·API·화면·권고 보정은 미구현이다.
- 호출자가 실행하는 수집 서비스는 첫 호출과 직전 시도 10분 이후에만 공급자를 호출하며, 실패 시 이전 관측을 현재 성공값으로 반환하지 않는다. 백그라운드 실행기와 실제 공급자 연결은 아직 없다.

## 반영 문서
- README, 아키텍처, 실행 환경, 작업 기록: 초기 구현 범위와 한계를 명시했다.
- API·DB·시뮬레이션 문서: 외부 API 계약, DB 스키마, 시뮬레이터가 추가되거나 변경되지 않아 영향이 없다.

## 검증
- `python3 -m unittest discover -s tests -p 'test_marine*.py' -v`: 7개 통과.
- `python3 scripts/harness/check_docs.py`: 정적 문서 검사 통과. 최초 커밋 전으로 diff 검사는 미실행.
- `python3 scripts/harness/check.py --strict-baseline`: 스킬 복구 후 통과.
- `PATH="$PWD/.venv/bin:$PATH" python3 scripts/harness/check_python_quality.py`: Ruff 린트·포맷 및 Bandit 통과. 기존 미사용 import를 제거하고 테스트 임시 저장소에서 가상환경 복사를 제외했다.
- `python3 -m unittest discover -s tests/harness`: 51개 통과.
- `python3 scripts/harness/run_app_checks.py`: 앱 검사 명령 미등록으로 실패. 계약·통합 계층을 구현한 뒤 실제 검사 명령을 등록해야 한다.
- `python3 scripts/harness/check_db.py`: DB 코드가 없어 생략.
