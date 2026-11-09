#!/usr/bin/env python3
"""Validate POPO document structure and changed-source/document sync.

A passing gate proves machine-checkable evidence, NOT semantic correctness.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[2]
REQUIRED_DOCS = (
    'docs/README.md', 'docs/api/README.md', 'docs/api/openapi.json',
    'docs/db/ERD.md', 'docs/db/schema.dbml', 'docs/architecture/ARCHITECTURE.md',
    'docs/simulation/SIMULATION.md', 'docs/harness/DOCS_SYNC.md',
    'docs/changes/README.md', 'docs/changes/TEMPLATE.md',
    'config/docs-sync.json', 'config/doc-exporters.json',
)
LOG_PREFIX = 'docs/changes/'
LOG_NON_ENTRIES = {f'{LOG_PREFIX}README.md', f'{LOG_PREFIX}TEMPLATE.md'}
VALID_CATEGORIES = {'api', 'database', 'simulation', 'runtime', 'harness', 'other'}


def load_json(path: Path, errors: list[str]) -> Any:
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        errors.append(f'{path.as_posix()}: JSON 읽기/형식 오류: {exc}')
        return None


def normalize_path(path: str) -> str | None:
    p = path.strip().replace('\\', '/')
    if not p or p.startswith('/') or p.startswith('../'):
        return None
    parts = p.split('/')
    if any(x in ('.', '..', '') for x in parts):
        return None
    return p


def validate_config(root: Path, errors: list[str]) -> tuple[dict[str, Any], dict[str, Any]]:
    conf = load_json(root / 'config/docs-sync.json', errors)
    exp = load_json(root / 'config/doc-exporters.json', errors)
    default: dict[str, Any] = {'rules': [], 'code_extensions': [], 'code_ignored_prefixes': []}
    if not isinstance(conf, dict) or conf.get('schema_version') != 1:
        errors.append('docs-sync 설정: schema_version=1 객체 필요')
        conf = default
    else:
        for k in ('rules', 'code_extensions', 'code_ignored_prefixes'):
            if not isinstance(conf.get(k), list):
                errors.append(f'docs-sync 설정: {k} 배열 필요')
                conf = default
                break
        ids: set[str] = set()
        for i, rule in enumerate(conf['rules']):
            if (not isinstance(rule, dict) or not isinstance(rule.get('id'), str)
                    or rule['id'] in ids or rule['id'] not in VALID_CATEGORIES
                    or not isinstance(rule.get('patterns'), list)
                    or not isinstance(rule.get('required_docs'), list)
                    or not isinstance(rule.get('review_docs'), list)
                    or not all(isinstance(x, str) and x for k in ('patterns', 'required_docs', 'review_docs') for x in rule[k])):
                errors.append(f'docs-sync 설정: rules[{i}] 형식 또는 id 오류')
                continue
            ids.add(rule['id'])
            for doc in [*rule['required_docs'], *rule['review_docs']]:
                if normalize_path(doc) is None or not (root / doc).is_file():
                    errors.append(f'docs-sync 설정: {rule["id"]} 문서 누락/잘못된 경로: {doc}')
        if not {'api', 'database', 'simulation', 'runtime', 'harness'}.issubset(ids):
            errors.append('docs-sync 설정: 핵심 범주(api/database/simulation/runtime/harness) 누락')
        required_minimum = {'api': {'docs/api/openapi.json'},
                            'database': {'docs/db/schema.dbml', 'docs/db/ERD.md'},
                            'runtime': {'README.md', 'docs/engineering/stack-and-commands.md'},
                            'simulation': {'docs/simulation/SIMULATION.md'},
                            'harness': {'docs/harness/VALIDATION.md'}}
        for rule in conf['rules']:
            if isinstance(rule, dict) and rule.get('id') in required_minimum:
                if not rule.get('patterns') or not required_minimum[rule['id']].issubset(set(rule.get('required_docs', []))):
                    errors.append(f'docs-sync 설정: {rule["id"]} 감시 패턴 또는 필수 문서 축소 금지')
        if not all(isinstance(x, str) for x in conf['code_extensions'] + conf['code_ignored_prefixes']):
            errors.append('docs-sync 설정: 확장자/제외 접두사 문자열 필요')
    if not isinstance(exp, dict) or exp.get('schema_version') != 1 or not isinstance(exp.get('checks'), list):
        errors.append('doc-exporters 설정: schema_version=1 및 checks 배열 필요')
        exp = {'checks': []}
    used_categories: set[str] = set()
    for i, check in enumerate(exp['checks']):
        if not isinstance(check, dict):
            errors.append(f'doc-exporters checks[{i}]: 객체 필요')
            continue
        category = check.get('category')
        argv = check.get('argv')
        target = check.get('target')
        cwd = check.get('cwd', '.')
        fmt = check.get('format', 'text')
        if (category not in ('api', 'database') or category in used_categories
                or not isinstance(argv, list) or not argv
                or not all(isinstance(x, str) and x for x in argv)
                or not isinstance(target, str) or normalize_path(target) is None
                or not isinstance(cwd, str) or not isinstance(fmt, str)
                or fmt not in ('json', 'text')):
            errors.append(f'doc-exporters checks[{i}]: category/argv/target/cwd/format 오류')
            continue
        if (category == 'api' and target != 'docs/api/openapi.json') or (category == 'database' and target != 'docs/db/schema.dbml'):
            errors.append(f'doc-exporters checks[{i}]: 범주별 표준 snapshot 경로 필요')
        if not (root / cwd).resolve().is_relative_to(root.resolve()):
            errors.append(f'doc-exporters checks[{i}]: 저장소 외부 cwd 금지')
        used_categories.add(category)
    return conf, exp


def check_markdown_links(root: Path, errors: list[str]) -> None:
    # Check filesystem targets only; anchors and meaning require separate review.
    link_re = re.compile(r'!?\[[^\]]*\]\((?:<([^>]+)>|([^\s)]+))(?:\s+"[^"]*")?\)')
    for md in root.rglob('*.md'):
        if '.git' in md.parts or '__pycache__' in md.parts:
            continue
        try:
            text = md.read_text(encoding='utf-8')
        except (OSError, UnicodeError) as exc:
            errors.append(f'문서 읽기 실패: {md.relative_to(root)}: {exc}')
            continue
        # Ignore code fences, where URL-like markup might be examples.
        text = re.sub(r'(?ms)^\s*```[^\n]*\n.*?^\s*```\s*$', '', text)
        for match in link_re.finditer(text):
            url = unquote(match.group(1) or match.group(2))
            if not url or url.startswith(('#', '/', '//')) or re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:', url):
                continue
            file_name = url.split('#', 1)[0].split('?', 1)[0]
            if not file_name:
                continue
            candidate = (md.parent / file_name).resolve()
            if not candidate.is_relative_to(root.resolve()) or not candidate.exists():
                errors.append(f'Markdown 링크 깨짐: {md.relative_to(root)} → {url}')


def validate_openapi(root: Path, errors: list[str]) -> None:
    doc = load_json(root / 'docs/api/openapi.json', errors)
    if not isinstance(doc, dict):
        return
    if not isinstance(doc.get('openapi'), str) or not doc['openapi'].startswith('3.'):
        errors.append('OpenAPI 명세: openapi 3.x 버전 필요')
    info = doc.get('info')
    if not isinstance(info, dict) or not isinstance(info.get('title'), str) or not isinstance(info.get('version'), str):
        errors.append('OpenAPI 명세: info.title/version 필요')
    paths = doc.get('paths')
    if not isinstance(paths, dict):
        errors.append('OpenAPI 명세: paths 객체 필요')
        return
    seen: set[str] = set()
    for path, methods in paths.items():
        if not isinstance(path, str) or not path.startswith('/') or not isinstance(methods, dict):
            errors.append(f'OpenAPI 명세: 잘못된 경로/메서드 항목 {path}')
            continue
        for method, operation in methods.items():
            if method in ('parameters', 'summary', 'description', 'servers', '$ref') or method.startswith('x-'):
                continue
            if method not in ('get', 'put', 'post', 'delete', 'options', 'head', 'patch', 'trace') or not isinstance(operation, dict):
                errors.append(f'OpenAPI 명세: {path}의 잘못된 HTTP 메서드/내용: {method}')
                continue
            if not isinstance(operation.get('responses'), dict) or not operation['responses']:
                errors.append(f'OpenAPI 명세: {method.upper()} {path} 응답 정의 없음')
            ident = operation.get('operationId')
            if ident is not None:
                if not isinstance(ident, str) or ident in seen:
                    errors.append(f'OpenAPI 명세: 중복/잘못된 operationId {ident}')
                else:
                    seen.add(ident)


def source_and_rules(paths: set[str], conf: dict[str, Any]) -> tuple[set[str], set[str], set[str]]:
    code: set[str] = set()
    matched: set[str] = set()
    unclassified: set[str] = set()
    rules = [r for r in conf.get('rules', []) if isinstance(r, dict) and isinstance(r.get('patterns'), list)]
    for path in paths:
        if path.startswith(LOG_PREFIX):
            continue
        ids = {r['id'] for r in rules if any(fnmatch.fnmatchcase(path, p) for p in r['patterns'])}
        is_code = (Path(path).suffix in conf.get('code_extensions', [])
                   and not any(path.startswith(prefix) for prefix in conf.get('code_ignored_prefixes', [])))
        if is_code:
            code.add(path)
            if not ids:
                unclassified.add(path)
        matched.update(ids)
    return code, matched, unclassified


def parse_record(path: Path, errors: list[str]) -> tuple[set[str], dict[str, str]]:
    try:
        text = path.read_text(encoding='utf-8')
    except (OSError, UnicodeError) as exc:
        errors.append(f'변경 기록 읽기 실패: {path.name}: {exc}')
        return set(), {}
    sections: dict[str, str] = {}
    for m in re.finditer(r'(?m)^## (변경 사항|반영 문서|영향 없음|검증)\s*$', text):
        nxt = re.search(r'(?m)^## ', text[m.end():])
        stop = m.end() + nxt.start() if nxt else len(text)
        sections[m.group(1)] = text[m.end():stop].strip()
    for heading in ('변경 사항', '반영 문서', '영향 없음', '검증'):
        if heading not in sections:
            errors.append(f'변경 기록 {path.name}: ## {heading} 섹션 누락')
    for heading in ('변경 사항', '검증'):
        val = sections.get(heading, '')
        if len(re.sub(r'\s+', '', val)) < 14 or '<' in val and '>' in val:
            errors.append(f'변경 기록 {path.name}: {heading}에 실제 내용 필요')
    updated: set[str] = set()
    noimpact: dict[str, str] = {}
    for line in sections.get('반영 문서', '').splitlines():
        if not line.strip():
            continue
        m = re.fullmatch(r'\s*-\s+`([^`]+)`\s*:\s*(.+)\s*', line)
        if not m or len(m.group(2).strip()) < 6 or '<' in m.group(2):
            errors.append(f'변경 기록 {path.name}: 문서 반영은 `경로`: 실제 변경 내용 형식으로 작성')
            continue
        updated.add(m.group(1))
    for line in sections.get('영향 없음', '').splitlines():
        if not line.strip():
            continue
        m = re.fullmatch(r'\s*-\s+`([^`]+)`\s*:\s*(.+)\s*', line)
        if not m or len(m.group(2).strip()) < 15 or '<' in m.group(2):
            errors.append(f'변경 기록 {path.name}: 영향 없음은 `범주`: 구체적 근거 형식')
            continue
        if m.group(1) not in VALID_CATEGORIES:
            errors.append(f'변경 기록 {path.name}: 알 수 없는 범주 {m.group(1)}')
            continue
        noimpact[m.group(1)] = m.group(2)
    return updated, noimpact


def git_changed_paths(root: Path, base: str, head: str, errors: list[str]) -> set[str]:
    args = ['git', '-C', str(root), 'diff', '--name-only', '-z', '--diff-filter=ACDMRT', base, head]
    try:
        proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        errors.append(f'Git 변경 파일 조회 실패: {exc}')
        return set()
    if proc.returncode != 0:
        errors.append(f'Git 변경 파일 조회 실패: {proc.stderr.decode(errors="replace").strip()}')
        return set()
    return {p for p in proc.stdout.decode('utf-8', errors='replace').split('\0') if p}


def compare_exporters(root: Path, exp: dict[str, Any], categories: set[str], errors: list[str]) -> None:
    check_map = {c.get('category'): c for c in exp.get('checks', []) if isinstance(c, dict)}
    for category in sorted(categories & {'api', 'database'}):
        conf = check_map.get(category)
        if conf is None:
            errors.append(f'{category} 소스 변경: config/doc-exporters.json에 실제 계약/스키마 내보내기 명령 미등록')
            continue
        cwd = (root / conf.get('cwd', '.')).resolve()
        if not cwd.is_dir() or not cwd.is_relative_to(root.resolve()):
            errors.append(f'{category} 내보내기: 유효하지 않은 cwd')
            continue
        try:
            result = subprocess.run(conf['argv'], cwd=cwd, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, timeout=180, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            errors.append(f'{category} 내보내기 실패: {exc}')
            continue
        if result.returncode != 0:
            errors.append(f'{category} 내보내기 실패 (exit={result.returncode}): {result.stderr.decode(errors="replace")[-400:]}')
            continue
        expected_file = root / conf['target']
        try:
            expected = expected_file.read_bytes()
        except OSError as exc:
            errors.append(f'{category} 명세 읽기 실패: {exc}')
            continue
        actual = result.stdout
        if conf.get('format') == 'json':
            try:
                same = json.loads(actual) == json.loads(expected)
            except (ValueError, UnicodeError) as exc:
                errors.append(f'{category} 내보내기 JSON 형식 오류: {exc}')
                continue
        else:
            same = actual.replace(b'\r\n', b'\n').rstrip() == expected.replace(b'\r\n', b'\n').rstrip()
        if not same:
            errors.append(f'{category} 생성 결과와 {conf["target"]} 내용 불일치 — 명세 동기화 필요')


def evaluate_docs(root: Path, changed: set[str] | None = None, run_exporters: bool = False) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    info: list[str] = []
    for rel in REQUIRED_DOCS:
        if not (root / rel).is_file():
            errors.append(f'필수 문서/설정 누락: {rel}')
    if any(not (root / r).is_file() for r in ('config/docs-sync.json', 'config/doc-exporters.json')):
        return errors, info
    conf, exp = validate_config(root, errors)
    if (root / 'docs/api/openapi.json').is_file():
        validate_openapi(root, errors)
    check_markdown_links(root, errors)
    if changed is None:
        info.append('변경 diff 미제공: 문서 정적 검사만 수행, 코드↔문서 동시 수정은 검사하지 않음')
        return errors, info
    changed = {p for s in changed if (p := normalize_path(s)) is not None}
    code, cats, other = source_and_rules(changed, conf)
    requiring_record = bool(code or cats)
    if not requiring_record:
        info.append('규칙 적용 소스 변경 없음: 문서 정적 검사만 수행')
        return errors, info
    entries = sorted(p for p in changed if p.startswith(LOG_PREFIX) and p.endswith('.md') and p not in LOG_NON_ENTRIES)
    if not entries:
        errors.append('소스/설정 변경: docs/changes/YYYY-MM-DD-설명.md 변경 기록이 같은 diff에 필요')
        return errors, info
    documented: set[str] = set()
    noimpact: dict[str, str] = {}
    for entry in entries:
        if not (root / entry).is_file():
            errors.append(f'변경 기록 파일이 존재하지 않음: {entry}')
            continue
        updated, none = parse_record(root / entry, errors)
        documented |= updated
        for k in none:
            if k in noimpact and noimpact[k] != none[k]:
                errors.append(f'변경 기록의 {k} 영향 없음 근거가 서로 다름')
        noimpact.update(none)
    for doc in documented:
        if doc not in changed:
            errors.append(f'변경 기록에 적힌 문서가 실제 diff에서 변경되지 않음: {doc}')
        if not (root / doc).is_file():
            errors.append(f'변경 기록에 적힌 문서가 없음: {doc}')
        if doc.startswith(LOG_PREFIX):
            errors.append(f'변경 기록 자체를 문서 동기화 완료 근거로 사용할 수 없음: {doc}')
    rules = {r['id']: r for r in conf.get('rules', []) if isinstance(r, dict) and isinstance(r.get('id'), str)}
    for category in sorted(cats):
        required = set(rules[category]['required_docs'])
        current = required & changed
        if category in noimpact:
            if current:
                errors.append(f'{category}: 필수 문서 일부를 바꾸고 영향 없다고 선언할 수 없음')
            continue
        missing = sorted(required - changed)
        if missing:
            errors.append(f'{category} 소스 변경: 필수 문서 누락 ({", ".join(missing)}) 또는 실제 영향 없음의 구체적 근거 필요')
        for doc in sorted(required & changed):
            if doc not in documented:
                errors.append(f'{category}: 변경 문서가 변경 기록의 반영 문서에 없음: {doc}')
        optional_changed = set(rules[category].get('review_docs', [])) & changed
        for doc in sorted(optional_changed):
            if doc not in documented:
                errors.append(f'{category}: 변경된 검토 대상 문서를 변경 기록에 반영 필요: {doc}')
    if other and 'other' not in noimpact and not any(
        p in documented for p in changed if p.endswith(('.md', '.json', '.dbml')) and not p.startswith(LOG_PREFIX)
    ):
        errors.append('자동 분류되지 않은 코드 변경: 영향 문서 기록 또는 `other` 영향 없음 근거 필요 (' + ', '.join(sorted(other)[:5]) + ')')
    if run_exporters:
        compare_exporters(root, exp, cats, errors)
    elif cats & {'api', 'database'}:
        info.append('내보내기 비교 미실행: --run-exporters 옵션이 없으므로 실제 API/DB 스키마 일치 여부 미검증')
    return errors, info


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--base', help='Git 비교 시작 커밋')
    parser.add_argument('--head', default='HEAD', help='Git 비교 대상 커밋')
    parser.add_argument('--changed-files-file', type=Path, help='테스트/로컬용 변경 경로 목록 파일(줄 단위)')
    parser.add_argument('--run-exporters', action='store_true', help='API/DB 내보내기 비교까지 실행')
    args = parser.parse_args()
    root = args.root.resolve()
    errors: list[str] = []
    changed: set[str] | None = None
    if args.base and args.changed_files_file:
        errors.append('--base와 --changed-files-file을 동시에 지정할 수 없음')
    elif args.base:
        changed = git_changed_paths(root, args.base, args.head, errors)
    elif args.changed_files_file:
        try:
            changed = {x for x in args.changed_files_file.read_text(encoding='utf-8').splitlines() if x.strip()}
        except (OSError, UnicodeError) as exc:
            errors.append(f'변경 목록 읽기 실패: {exc}')
    if errors:
        for e in errors:
            print(f'FAIL: {e}', file=sys.stderr)
        return 1
    failures, info = evaluate_docs(root, changed, run_exporters=args.run_exporters)
    for line in info:
        print(f'INFO: {line}')
    if failures:
        for err in failures:
            print(f'FAIL: {err}', file=sys.stderr)
        return 1
    print('PASS: 문서 검사 (' + ('정적 검사 + 변경 동기화 게이트' if changed is not None else '정적 검사만') + ')')
    print('주의: 문서 의미·설명 최신성은 정적 검사로 보장되지 않음. 변경 기록의 영향 없음 선언은 리뷰 필요.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
