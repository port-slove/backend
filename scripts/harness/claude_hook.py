#!/usr/bin/env python3
"""PostToolUse: local structure feedback and documentation-sync reminder.

This is not a substitute for the git-diff CI gate.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
WATCH_ROOTS = ('docs/', 'scripts/harness/', '.agents/skills/', '.claude/skills/',
               '.github/workflows/', 'tasks/', 'config/')
WATCH_FILES = {'AGENTS.md', 'CLAUDE.md', 'README.md', '.claude/settings.json'}


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (ValueError, UnicodeError):
        return 0
    path_str = payload.get('tool_input', {}).get('file_path') if isinstance(payload, dict) else None
    if not isinstance(path_str, str) or not path_str:
        return 0
    root = Path(os.environ.get('CLAUDE_PROJECT_DIR') or ROOT).resolve()
    candidate = Path(path_str)
    candidate = (candidate if candidate.is_absolute() else root / candidate).resolve()
    try:
        rel = candidate.relative_to(root).as_posix()
    except ValueError:
        return 0
    watched = rel in WATCH_FILES or any(rel.startswith(prefix) for prefix in WATCH_ROOTS)
    # Source changes can affect docs even when a file is outside a recognized subtree.
    if not watched:
        if candidate.suffix in ('.py', '.js', '.ts', '.tsx', '.jsx', '.sql', '.prisma'):
            print('POPO 문서 동기화: API/ERD/README/관련 Markdown 및 docs/changes 기록을 확인하고 CI 변경 diff 검사를 실행하세요.', file=sys.stderr)
        return 0
    for name, args in (
        ('하네스 구조', ['check.py']),
        ('문서 정적 검사', ['check_docs.py']),
    ):
        cmd = [sys.executable, str(root / 'scripts/harness' / args[0]), '--root', str(root)]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(f'POPO {name} 실행 실패: {exc}', file=sys.stderr)
            return 2
        if result.returncode != 0:
            print(f'POPO {name} 실패: 수정 필요', file=sys.stderr)
            print(result.stderr or result.stdout, file=sys.stderr)
            return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
