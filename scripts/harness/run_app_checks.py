#!/usr/bin/env python3
"""Run configured application quality gates; fail closed when code exists without tests."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
CATEGORIES = {'lint', 'unit', 'contract', 'integration'}


def run(root: Path) -> int:
    config_path = root / 'config/app-checks.json'
    try:
        config = json.loads(config_path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f'FAIL: 앱 검사 설정을 읽지 못함: {exc}', file=sys.stderr)
        return 1
    if not isinstance(config, dict) or config.get('schema_version') != 1:
        print('FAIL: 앱 검사 설정의 schema_version은 1이어야 함', file=sys.stderr)
        return 1
    markers, checks = config.get('app_indicators'), config.get('checks')
    if not isinstance(markers, list) or not markers or not all(isinstance(x, str) and x for x in markers):
        print('FAIL: app_indicators는 비어 있지 않은 경로 목록이어야 함', file=sys.stderr)
        return 1
    if not isinstance(checks, list):
        print('FAIL: checks는 배열이어야 함', file=sys.stderr)
        return 1
    if any(Path(x).is_absolute() or '..' in Path(x).parts for x in markers):
        print('FAIL: 앱 코드 감지 경로는 저장소 내부 상대 경로여야 함', file=sys.stderr)
        return 1

    detected = [x for x in markers if (root / x).exists()]
    if not detected and not checks:
        print('SKIP: 현재 감지된 애플리케이션 소스 없음. 앱 테스트는 아직 수행되지 않았음.')
        return 0
    if detected and not checks:
        print(f'FAIL: 앱 소스 감지 ({", ".join(detected)}), 실행할 검사 명령이 등록되지 않음', file=sys.stderr)
        return 1
    categories = set()
    for i, check in enumerate(checks):
        if not isinstance(check, dict):
            print(f'FAIL: checks[{i}]는 JSON 객체여야 함', file=sys.stderr)
            return 1
        name = check.get('name')
        category = check.get('category')
        argv = check.get('argv')
        cwd = check.get('cwd', '.')
        timeout = check.get('timeout_seconds', 180)
        if (not isinstance(name, str) or not name.strip()
                or category not in CATEGORIES
                or not isinstance(argv, list) or not argv
                or not all(isinstance(x, str) and x for x in argv)
                or not isinstance(cwd, str)
                or not isinstance(timeout, int) or isinstance(timeout, bool)
                or not 1 <= timeout <= 600):
            print(f'FAIL: checks[{i}]에 name/category/argv/cwd/timeout 오류', file=sys.stderr)
            return 1
        workdir = (root / cwd).resolve()
        if not workdir.is_relative_to(root.resolve()) or not workdir.is_dir():
            print(f'FAIL: checks[{i}]의 cwd가 저장소 내부 디렉터리가 아님', file=sys.stderr)
            return 1
        categories.add(category)
    if detected and (missing := CATEGORIES - categories):
        print(f'FAIL: 필수 앱 검사 범주 누락: {", ".join(sorted(missing))}', file=sys.stderr)
        return 1

    failures = 0
    for check in checks:
        print(f'RUN: [{check["category"]}] {check["name"]}: {check["argv"]}', flush=True)
        try:
            proc = subprocess.run(check['argv'], cwd=root / check.get('cwd', '.'),
                                  timeout=check.get('timeout_seconds', 180), check=False)
            if proc.returncode != 0:
                print(f'FAIL: [{check["category"]}] {check["name"]}: exit {proc.returncode}', file=sys.stderr)
                failures += 1
            else:
                print(f'PASS: [{check["category"]}] {check["name"]}', flush=True)
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(f'FAIL: [{check["category"]}] {check["name"]}: {exc}', file=sys.stderr)
            failures += 1
    if failures:
        print(f'FAIL: 앱 검사 {failures}개 실패', file=sys.stderr)
        return 1
    print(f'PASS: 앱 검사 {len(checks)}개 실제 실행')
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args()
    return run(args.root.resolve())


if __name__ == '__main__':
    sys.exit(main())
