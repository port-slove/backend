@AGENTS.md

# Claude Code 전용

공통 개발·테스트 규칙은 `AGENTS.md`만 수정한다. 관련 반복 작업은 `.claude/skills/`의 스킬을 사용한다.
`.claude/settings.json`의 변경 후 검사 훅은 문서 정적 검사를 수행하고 앱 소스 변경 시 동기화 절차를 안내한다. 단일 파일 편집 시점에 Git diff 전체를 검사할 수는 없으므로 완료 전 `check_docs.py --base <커밋> --run-exporters`를 실행한다. CI가 최종 게이트이며 실제 애플리케이션 테스트는 앱 검사 명령에서 실행한다.
문서 변경은 `docs/harness/DOCS_SYNC.md`의 절차를 따른다.

Python 코드 작업에서는 `python3 scripts/harness/check_python_quality.py`를 실행하고, DB 모델/마이그레이션을 바꾼 경우 `python3 scripts/harness/check_db.py`도 실행한다. 실행 도구 또는 테스트 DB가 없어 못 돌렸다면 통과로 표현하지 말고 원인을 기록한다.
