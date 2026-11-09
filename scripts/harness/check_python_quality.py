#!/usr/bin/env python3
"""Ruff and Bandit quality gates. Requires installed binaries; never silently skips missing tools."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
REQUIRED = ('ruff_lint', 'ruff_format', 'bandit')


def load_config(root: Path) -> dict[str, Any]:
    config = json.loads((root / 'config/python-quality.json').read_text(encoding='utf-8'))
    if not isinstance(config, dict) or config.get('schema_version') != 1:
        raise ValueError('python-quality.json: schema_version=1 객체 필요')
    for key in REQUIRED:
        val = config.get(key)
        if not isinstance(val, list) or not val or not all(isinstance(arg, str) and arg for arg in val):
            raise ValueError(f'python-quality.json: {key}는 유효한 명령 배열이어야 함')
    for key in ('application_paths', 'python_extensions'):
        val = config.get(key)
        if not isinstance(val, list) or not val or not all(isinstance(s, str) and s for s in val):
            raise ValueError(f'python-quality.json: {key}는 문자열 배열이어야 함')
    if config['ruff_lint'][:2] != ['ruff', 'check'] or config['ruff_format'][:3] != ['ruff', 'format', '--check']:
        raise ValueError('Ruff 검사 명령(check / format --check)은 필수이며 변경 금지')
    if config['bandit'][:2] != ['bandit', '-r'] or '-ll' not in config['bandit'] or '-ii' not in config['bandit']:
        raise ValueError('Bandit 재귀 검사와 중간 이상 위험/신뢰도 검사는 필수')
    return config


def app_python_files(root: Path, config: dict[str, Any]) -> list[Path]:
    extensions = set(config['python_extensions'])
    ignored = {'.venv', 'venv', 'node_modules', '.git', '__pycache__'}
    found: list[Path] = []
    for raw in config['application_paths']:
        target = Path(raw)
        if target.is_absolute() or '..' in target.parts:
            raise ValueError(f'저장소 외부 또는 상위 디렉터리 경로 불가: {raw}')
        path = root / target
        if path.is_file() and path.suffix in extensions:
            found.append(target)
        elif path.is_dir():
            found.extend(p.relative_to(root) for p in path.rglob('*')
                         if p.is_file() and p.suffix in extensions and not (set(p.relative_to(root).parts) & ignored))
    return sorted(set(found))


def run(root: Path, runner=subprocess.run) -> int:
    try:
        conf = load_config(root)
        app_files = app_python_files(root, conf)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f'FAIL: Python 품질 검사 설정 오류: {exc}', file=sys.stderr)
        return 1

    commands = [('Ruff lint', conf['ruff_lint'])]
    if app_files:
        # Scope formatting to application Python code until legacy harness scripts are reformatted.
        commands.append(('Ruff format', conf['ruff_format'] + [str(p) for p in app_files]))
    else:
        print('SKIP: 앱 Python 코드가 없어 Ruff format 대상 없음 (Ruff lint/Bandit은 전체 저장소 검사).')
    commands.append(('Bandit security', conf['bandit']))

    errors = 0
    for name, argv in commands:
        print(f'RUN: {name}: {" ".join(argv[:8])}', flush=True)
        try:
            result = runner(argv, cwd=root, timeout=180, check=False)
            if result.returncode != 0:
                print(f'FAIL: {name} (exit={result.returncode})', file=sys.stderr)
                errors += 1
            else:
                print(f'PASS: {name}', flush=True)
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(f'FAIL: {name} 실행 실패: {exc}', file=sys.stderr)
            errors += 1
    if errors:
        print(f'FAIL: Python 품질 게이트 {errors}개 실패', file=sys.stderr)
        return 1
    print(f'PASS: Python 품질 검사 {len(commands)}개 실행')
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args()
    return run(args.root.resolve())


if __name__ == '__main__':
    sys.exit(main())
