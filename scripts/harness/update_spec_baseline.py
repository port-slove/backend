#!/usr/bin/env python3
"""Explicit, auditable update of the specification baseline; human review still required."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from check import ROOT, check_csv


def update(root: Path, reason: str) -> int:
    if len(reason.strip()) < 5:
        print('FAIL: --reason에 변경 이유/승인 근거를 적어야 함(5자 이상)', file=sys.stderr)
        return 1
    rows, digest, errors = check_csv(root / 'docs/product/feature-spec.csv')
    if errors:
        for err in errors:
            print(f'FAIL: {err}', file=sys.stderr)
        return 1
    baseline_file = root / 'docs/product/spec-baseline.json'
    try:
        old = json.loads(baseline_file.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError):
        print('FAIL: 기존 기준선 파일이 없거나 손상됨', file=sys.stderr)
        return 1
    if not isinstance(old, dict) or not isinstance(old.get('sha256'), str):
        print('FAIL: 기존 기준선 구조 오류', file=sys.stderr)
        return 1
    if old['sha256'] == digest and old.get('row_count') == len(rows):
        print('SKIP: 변경된 명세서가 없음. 기준선과 로그 유지.')
        return 0
    new = {'schema_version': 1, 'sha256': digest, 'row_count': len(rows)}
    baseline_file.write_text(json.dumps(new, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    log = root / 'docs/product/spec-changes.md'
    now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    with log.open('a', encoding='utf-8') as f:
        f.write(f'\n## {now} — 기준선 갱신\n\n'
                f'- 변경 사유/승인 근거(입력자 기록): {reason.strip()}\n'
                f'- 기존 해시: `{old["sha256"]}` / {old.get("row_count", "?")}개\n'
                f'- 변경 해시: `{digest}` / {len(rows)}개\n'
                '- 승인 여부: 사람이 변경 diff와 근거를 검토해야 함(스크립트가 승인하지 않음)\n')
    print(f'PASS: 명세 기준선 갱신 ({len(rows)}개). CSV+기준선+로그를 함께 리뷰해야 함.')
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--reason', required=True)
    args = parser.parse_args()
    sys.exit(update(args.root.resolve(), args.reason))
