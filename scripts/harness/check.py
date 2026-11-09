#!/usr/bin/env python3
"""POPO harness structural checker. Not an application or semantic validator."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
REQUIRED = (
    'AGENTS.md', 'CLAUDE.md', 'README.md',
    'docs/product/feature-spec.csv', 'docs/product/spec-baseline.json',
    'docs/product/spec-changes.md', 'docs/product/MVP_SCOPE.md',
    'docs/engineering/invariants.md', 'docs/engineering/contracts.md',
    'docs/engineering/CODING.md', 'docs/engineering/TESTING.md',
    'docs/engineering/decisions.md', 'docs/engineering/stack-and-commands.md',
    'docs/harness/DOCS_SYNC.md', 'docs/api/README.md', 'docs/api/openapi.json',
    'docs/db/ERD.md', 'docs/db/schema.dbml', 'docs/simulation/SIMULATION.md',
    'docs/architecture/ARCHITECTURE.md', 'docs/README.md',
    'docs/changes/README.md', 'docs/changes/TEMPLATE.md',
    'docs/harness/WORKFLOW.md', 'docs/harness/VALIDATION.md', 'tasks/TEMPLATE.md',
    'config/app-checks.json', 'config/docs-sync.json', 'config/doc-exporters.json',
    'config/python-quality.json', 'config/db-gates.json', 'config/harness-requirements.txt',
    'ruff.toml', '.claude/settings.json', '.github/workflows/harness.yml',
    'scripts/harness/check.py', 'scripts/harness/claude_hook.py',
    'scripts/harness/run_app_checks.py', 'scripts/harness/update_spec_baseline.py', 'scripts/harness/check_docs.py',
    'scripts/harness/check_python_quality.py', 'scripts/harness/check_db.py',
    'tests/harness/test_harness.py', 'tests/harness/test_docs.py', 'tests/harness/test_quality.py',
    '.agents/skills/popo-feature/SKILL.md', '.agents/skills/popo-review/SKILL.md',
    '.agents/skills/popo-doc-sync/SKILL.md',
    '.claude/skills/popo-feature/SKILL.md', '.claude/skills/popo-review/SKILL.md',
    '.claude/skills/popo-doc-sync/SKILL.md',
)
COLUMNS = {'이름', '요약', '페이지'}
SKILLS = ('popo-feature', 'popo-review', 'popo-doc-sync')


def load_text(path: Path, errors: list[str]) -> str | None:
    try:
        return path.read_text(encoding='utf-8')
    except (OSError, UnicodeError) as exc:
        errors.append(f'{path.name} 읽기 실패: {exc}')
        return None


def check_csv(path: Path) -> tuple[list[dict[str, str]], str, list[str]]:
    """Check CSV completely, safely handling missing headers and short rows."""
    errors: list[str] = []
    try:
        raw = path.read_bytes()
        content = raw.decode('utf-8-sig')
    except (OSError, UnicodeError) as exc:
        return [], '', [f'명세 CSV 읽기/인코딩 실패: {exc}']
    digest = hashlib.sha256(raw).hexdigest()
    try:
        reader = csv.DictReader(io.StringIO(content, newline=''), restkey='__extra__',
                                restval=None, strict=True)
        header = reader.fieldnames or []
        if not header:
            return [], digest, ['명세 CSV 헤더가 비어 있음']
        if len(set(header)) != len(header):
            errors.append('명세 CSV 헤더 중복 발견')
        missing = sorted(COLUMNS - set(header))
        if missing:
            # Do not access missing keys, even if the file contains data rows.
            return [], digest, [*errors, f'명세 CSV 필수 열 누락: {", ".join(missing)}']
        rows: list[dict[str, str]] = []
        seen: set[str] = set()
        for line_no, row in enumerate(reader, start=2):
            if row.get('__extra__') is not None:
                errors.append(f'명세 CSV {line_no}행: 헤더보다 필드가 많음')
                continue
            absent = [col for col in header if row.get(col) is None]
            if absent:
                errors.append(f'명세 CSV {line_no}행: 필드 부족 ({", ".join(absent)})')
                continue
            # All required keys exist here and are strings.
            name = (row.get('이름') or '').strip()
            page = (row.get('페이지') or '').strip()
            if not name:
                errors.append(f'명세 CSV {line_no}행: 기능명 비어 있음')
            elif name in seen:
                errors.append(f'명세 CSV {line_no}행: 중복 기능명 ({name})')
            else:
                seen.add(name)
            if not page:
                errors.append(f'명세 CSV {line_no}행: 화면/페이지 비어 있음 ({name or "이름 없음"})')
            rows.append(row)  # type: ignore[arg-type]
        if not rows and not errors:
            errors.append('명세 CSV 기능 행이 없음')
        return rows, digest, errors
    except csv.Error as exc:
        errors.append(f'명세 CSV 형식 오류: {exc}')
        return [], digest, errors


def load_json(path: Path, errors: list[str], label: str) -> Any:
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        errors.append(f'{label} 읽기/JSON 형식 오류: {exc}')
        return None


def evaluate(root: Path, strict_baseline: bool = False) -> tuple[list[str], list[str], int, int]:
    errors: list[str] = []
    warnings: list[str] = []
    for name in REQUIRED:
        if not (root / name).is_file():
            errors.append(f'필수 파일 누락: {name}')

    rows: list[dict[str, str]] = []
    digest = ''
    spec = root / 'docs/product/feature-spec.csv'
    if spec.is_file():
        rows, digest, csv_errors = check_csv(spec)
        errors.extend(csv_errors)

    baseline_path = root / 'docs/product/spec-baseline.json'
    if baseline_path.is_file():
        baseline = load_json(baseline_path, errors, '기준선')
        if baseline is not None:
            if (not isinstance(baseline, dict) or baseline.get('schema_version') != 1
                    or not isinstance(baseline.get('sha256'), str)
                    or not re.fullmatch('[0-9a-f]{64}', baseline['sha256'])
                    or not isinstance(baseline.get('row_count'), int)
                    or isinstance(baseline.get('row_count'), bool)
                    or baseline['row_count'] < 1):
                errors.append('명세 기준선 구조 오류: schema_version, sha256, row_count 확인')
            elif digest and not any('명세 CSV' in e for e in errors):
                if baseline['sha256'] != digest or baseline['row_count'] != len(rows):
                    message = ('기능명세서 기준선 불일치: 의도된 변경이면 '
                               'update_spec_baseline.py --reason "승인 근거" 실행 후 검토')
                    (errors if strict_baseline else warnings).append(message)

    claude = root / 'CLAUDE.md'
    if claude.is_file():
        text = load_text(claude, errors)
        if text is not None and not re.search(r'(?m)^@AGENTS\.md\s*$', text):
            errors.append('CLAUDE.md: @AGENTS.md import 누락')

    for skill in SKILLS:
        left = root / f'.agents/skills/{skill}/SKILL.md'
        right = root / f'.claude/skills/{skill}/SKILL.md'
        if not left.is_file() or not right.is_file():
            continue
        a = load_text(left, errors)
        b = load_text(right, errors)
        if a is None or b is None:
            continue
        if a != b:
            errors.append(f'{skill}: Codex/Claude 스킬 불일치')
        if not a.startswith('---\n') or f'\nname: {skill}\n' not in a or '\ndescription:' not in a:
            errors.append(f'{skill}: SKILL.md 기본 frontmatter 형식 오류')

    settings_path = root / '.claude/settings.json'
    if settings_path.is_file():
        settings = load_json(settings_path, errors, 'Claude 설정')
        if settings is not None:
            if not isinstance(settings, dict):
                errors.append('Claude 설정: 최상위 JSON 객체가 아님')
            else:
                groups = settings.get('hooks', {}).get('PostToolUse', []) if isinstance(settings.get('hooks'), dict) else []
                try:
                    hooks = [h['command'] for g in groups for h in g['hooks'] if h.get('type') == 'command']
                except (TypeError, KeyError, AttributeError):
                    hooks = []
                if not any('scripts/harness/claude_hook.py' in x for x in hooks if isinstance(x, str)):
                    errors.append('Claude 설정: 하네스 변경 후 검사 훅 누락')

    workflow = root / '.github/workflows/harness.yml'
    if workflow.is_file():
        content = load_text(workflow, errors)
        if content is not None:
            for cmd in ('check.py --strict-baseline', 'unittest discover', 'run_app_checks.py', 'check_docs.py --base', '--run-exporters'):
                if cmd not in content:
                    errors.append(f'GitHub Actions: 명령 누락 ({cmd})')

    count = len(rows)
    summarized = sum(bool((r.get('요약') or '').strip()) for r in rows)
    return errors, warnings, count, summarized


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT, help='검사 대상 저장소 루트')
    parser.add_argument('--strict-baseline', action='store_true', help='명세 기준선 불일치 시 실패')
    args = parser.parse_args()
    errors, warnings, count, summarized = evaluate(args.root.resolve(), args.strict_baseline)
    for warning in warnings:
        print(f'WARN: {warning}', file=sys.stderr)
    if errors:
        for error in errors:
            print(f'FAIL: {error}', file=sys.stderr)
        print(f'FAIL: 구조 검사 실패 ({len(errors)}개 오류)', file=sys.stderr)
        return 1
    print(f'PASS: 하네스 구조 검사 (기능 {count}개, 요약 작성 {summarized}개, 미작성 {count - summarized}개)')
    print('범위: 파일/CSV/설정 일부의 구조 검사만 수행. 문서 의미·스킬 로딩·규칙 준수·앱 동작은 보증하지 않음.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
