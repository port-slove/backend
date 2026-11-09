"""Regression tests for harness behavior, independent of POPO application source."""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts/harness'))
from check import check_csv, evaluate  # noqa: E402
from run_app_checks import run  # noqa: E402
from update_spec_baseline import update  # noqa: E402


def spec_path(root: Path) -> Path:
    return root / 'docs/product/feature-spec.csv'


def rewrite_csv(path: Path, data: list[dict[str, str]], columns: list[str]) -> None:
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(data)


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open('r', encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


class HarnessTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'repo'
        shutil.copytree(ROOT, self.root, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '.venv', '.git', 'source'))
        config_path = self.root / 'config/app-checks.json'
        config = json.loads(config_path.read_text())
        config['checks'] = []
        config_path.write_text(json.dumps(config))

    def test_original_spec_and_strict_checker_pass(self) -> None:
        rows, digest, errors = check_csv(spec_path(self.root))
        self.assertEqual(errors, [])
        self.assertEqual(len(rows), 31)
        self.assertEqual(len(digest), 64)
        self.assertEqual(evaluate(self.root, strict_baseline=True)[0], [])

    def test_missing_name_header_has_diagnostic_not_keyerror(self) -> None:
        columns, data = read_csv(spec_path(self.root))
        columns.remove('이름')
        rewrite_csv(spec_path(self.root), [{k: v for k, v in x.items() if k != '이름'} for x in data], columns)
        rows, _, errors = check_csv(spec_path(self.root))
        self.assertEqual(rows, [])
        self.assertTrue(any('필수 열 누락: 이름' in x for x in errors))
        self.assertTrue(any('필수 열 누락' in x for x in evaluate(self.root)[0]))

    def test_missing_summary_header_has_diagnostic(self) -> None:
        columns, data = read_csv(spec_path(self.root))
        columns.remove('요약')
        rewrite_csv(spec_path(self.root), [{k: v for k, v in x.items() if k != '요약'} for x in data], columns)
        self.assertTrue(any('요약' in x for x in check_csv(spec_path(self.root))[2]))

    def test_short_row_is_explained(self) -> None:
        spec_path(self.root).write_text('이름,요약,페이지\n항목,설명\n', encoding='utf-8')
        self.assertTrue(any('필드 부족' in x for x in check_csv(spec_path(self.root))[2]))

    def test_extra_row_field_is_explained(self) -> None:
        spec_path(self.root).write_text('이름,요약,페이지\n항목,설명,운영 현황,여분\n', encoding='utf-8')
        self.assertTrue(any('필드가 많음' in x for x in check_csv(spec_path(self.root))[2]))

    def test_unclosed_quote_is_explained(self) -> None:
        spec_path(self.root).write_text('이름,요약,페이지\n"항목,설명,운영 현황\n', encoding='utf-8')
        self.assertTrue(any('형식 오류' in x for x in check_csv(spec_path(self.root))[2]))

    def test_duplicate_names_and_blank_names_rejected(self) -> None:
        spec_path(self.root).write_text('이름,요약,페이지\nABC,,운영 현황\nABC,,지도\n,,지도\n', encoding='utf-8')
        errors = check_csv(spec_path(self.root))[2]
        self.assertTrue(any('중복 기능명' in x for x in errors))
        self.assertTrue(any('기능명 비어 있음' in x for x in errors))

    def test_empty_summary_is_valid(self) -> None:
        spec_path(self.root).write_text('이름,요약,페이지\n개발 기능,,데이터 연계\n', encoding='utf-8')
        self.assertEqual(check_csv(spec_path(self.root))[2], [])

    def test_function_count_not_fixed_and_update_baseline(self) -> None:
        columns, data = read_csv(spec_path(self.root))
        data.append({'이름': '추가 기능', '역할': '', '요약': '', '페이지': '지도 관제'})
        rewrite_csv(spec_path(self.root), data, columns)
        errors, warnings, count, _ = evaluate(self.root, strict_baseline=False)
        self.assertEqual(errors, [])
        self.assertTrue(warnings)
        self.assertEqual(count, 32)
        self.assertTrue(any('기준선 불일치' in x for x in evaluate(self.root, True)[0]))
        self.assertEqual(update(self.root, '새 기능 승인 후 명세 변경'), 0)
        self.assertEqual(evaluate(self.root, True)[0], [])
        self.assertIn('새 기능 승인 후 명세 변경', (self.root / 'docs/product/spec-changes.md').read_text())

    def test_no_reason_cannot_refresh_baseline(self) -> None:
        self.assertEqual(update(self.root, 'x'), 1)

    def test_missing_file_and_claude_import_detected(self) -> None:
        (self.root / 'docs/engineering/TESTING.md').unlink()
        (self.root / 'CLAUDE.md').write_text('# No import\n', encoding='utf-8')
        errors = evaluate(self.root)[0]
        self.assertTrue(any('필수 파일 누락' in x for x in errors))
        self.assertTrue(any('import 누락' in x for x in errors))

    def test_skill_drift_detected(self) -> None:
        with (self.root / '.claude/skills/popo-feature/SKILL.md').open('a') as f:
            f.write('Changed')
        self.assertTrue(any('스킬 불일치' in x for x in evaluate(self.root)[0]))

    def test_invalid_settings_json_detected(self) -> None:
        (self.root / '.claude/settings.json').write_text('not-json')
        self.assertTrue(any('JSON 형식 오류' in x for x in evaluate(self.root)[0]))

    def test_runner_without_app_skips_transparently(self) -> None:
        shutil.rmtree(self.root / 'app', ignore_errors=True)
        (self.root / 'requirements.txt').unlink(missing_ok=True)
        self.assertEqual(run(self.root), 0)

    def test_runner_detects_unconfigured_application(self) -> None:
        (self.root / 'backend').mkdir()
        self.assertEqual(run(self.root), 1)

    def test_runner_rejects_partial_gates(self) -> None:
        (self.root / 'backend').mkdir()
        path = self.root / 'config/app-checks.json'
        config = json.loads(path.read_text())
        config['checks'] = [{'name': 'lint', 'category': 'lint', 'argv': [sys.executable, '-c', 'pass']}]
        path.write_text(json.dumps(config))
        self.assertEqual(run(self.root), 1)

    def test_runner_executes_all_real_commands_and_propagates_failure(self) -> None:
        (self.root / 'backend').mkdir()
        path = self.root / 'config/app-checks.json'
        config = json.loads(path.read_text())
        config['checks'] = [
            {'name': category, 'category': category, 'argv': [sys.executable, '-c', 'pass']}
            for category in ('lint', 'unit', 'contract', 'integration')
        ]
        path.write_text(json.dumps(config))
        self.assertEqual(run(self.root), 0)
        config['checks'][-1]['argv'] = [sys.executable, '-c', 'import sys; sys.exit(3)']
        path.write_text(json.dumps(config))
        self.assertEqual(run(self.root), 1)

    def test_runner_rejects_outside_cwd(self) -> None:
        (self.root / 'backend').mkdir()
        path = self.root / 'config/app-checks.json'
        config = json.loads(path.read_text())
        config['checks'] = [
            {'name': 'test', 'category': 'unit', 'cwd': '..', 'argv': [sys.executable, '-c', 'pass']}
        ]
        path.write_text(json.dumps(config))
        self.assertEqual(run(self.root), 1)

    def test_claude_hook_gives_diagnostic_for_bad_csv(self) -> None:
        spec_path(self.root).write_text('이름,페이지\n항목,지도 관제\n', encoding='utf-8')
        env = {**os.environ, 'CLAUDE_PROJECT_DIR': str(self.root)}
        cmd = [sys.executable, str(self.root / 'scripts/harness/claude_hook.py')]
        result = subprocess.run(cmd, input=json.dumps({'tool_input': {'file_path': str(spec_path(self.root))}}),
                                text=True, capture_output=True, env=env, check=False)
        self.assertEqual(result.returncode, 2)
        self.assertIn('필수 열 누락', result.stderr)
        other = subprocess.run(cmd, input=json.dumps({'tool_input': {'file_path': 'backend/service.py'}}),
                               text=True, capture_output=True, env=env, check=False)
        self.assertEqual(other.returncode, 0)


if __name__ == '__main__':
    unittest.main()
