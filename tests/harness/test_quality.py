"""Regression tests for Ruff, Bandit and Alembic fail-closed harness gates."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts/harness'))
from check_db import run as run_db, safe_test_db  # noqa: E402
from check_python_quality import run as run_quality  # noqa: E402


class QualityGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'config').mkdir()
        for name in ('python-quality.json', 'db-gates.json'):
            shutil.copyfile(ROOT / 'config' / name, self.root / 'config' / name)

    def test_quality_runs_ruff_and_bandit_before_app_exists(self) -> None:
        commands = []

        def fake(argv, **kwargs):
            commands.append(argv)
            return subprocess.CompletedProcess(argv, 0)

        self.assertEqual(run_quality(self.root, runner=fake), 0)
        self.assertEqual(len(commands), 2)
        self.assertEqual(commands[0][:2], ['ruff', 'check'])
        self.assertEqual(commands[1][:2], ['bandit', '-r'])

    def test_quality_includes_format_when_python_application_added(self) -> None:
        (self.root / 'backend').mkdir()
        (self.root / 'backend' / 'main.py').write_text('x = 1\n')
        commands = []

        def fake(argv, **kwargs):
            commands.append(argv)
            return subprocess.CompletedProcess(argv, 0)

        self.assertEqual(run_quality(self.root, runner=fake), 0)
        self.assertEqual(len(commands), 3)
        self.assertEqual(commands[1][:3], ['ruff', 'format', '--check'])
        self.assertIn('backend/main.py', commands[1])

    def test_quality_reports_tool_failure_without_silently_passing(self) -> None:
        def fake(argv, **kwargs):
            return subprocess.CompletedProcess(argv, 2 if argv[0] == 'bandit' else 0)

        self.assertEqual(run_quality(self.root, runner=fake), 1)

    def test_quality_fails_if_tool_missing(self) -> None:
        def fake(argv, **kwargs):
            raise FileNotFoundError('binary not found')

        self.assertEqual(run_quality(self.root, runner=fake), 1)

    def test_quality_does_not_allow_disabling_ruff_check(self) -> None:
        path = self.root / 'config/python-quality.json'
        data = json.loads(path.read_text())
        data['ruff_lint'] = ['python', '-c', 'pass']
        path.write_text(json.dumps(data))
        self.assertEqual(run_quality(self.root, runner=lambda *a, **k: None), 1)

    def test_db_skips_only_when_no_database_code(self) -> None:
        self.assertEqual(run_db(self.root, static_only=True), 0)
        self.assertEqual(run_db(self.root), 0)

    def add_model(self):
        (self.root / 'backend').mkdir(exist_ok=True)
        (self.root / 'backend' / 'models.py').write_text('from sqlalchemy import Column\n')

    def add_alembic(self, env_text='import os\nurl = os.getenv("POPO_TEST_DATABASE_URL")\n'):
        self.add_model()
        (self.root / 'backend' / 'alembic.ini').write_text('[alembic]\nscript_location = migrations\n')
        mig = self.root / 'backend' / 'migrations'
        (mig / 'versions').mkdir(parents=True)
        (mig / 'env.py').write_text(env_text)
        (mig / 'versions' / '0001_initial.py').write_text('revision = "0001"\n')

    def test_db_model_without_alembic_fails(self) -> None:
        self.add_model()
        self.assertEqual(run_db(self.root, static_only=True), 1)

    def test_db_migration_structure_passes_static_check(self) -> None:
        self.add_alembic()
        self.assertEqual(run_db(self.root, static_only=True), 0)

    def test_db_requires_versions(self) -> None:
        self.add_alembic()
        (self.root / 'backend/migrations/versions/0001_initial.py').unlink()
        self.assertEqual(run_db(self.root, static_only=True), 1)

    def test_db_requires_env_test_url_support(self) -> None:
        self.add_alembic(env_text='url = "production"\n')
        self.assertEqual(run_db(self.root, static_only=True), 1)

    def test_db_refuses_execution_even_with_test_url_in_env_file(self) -> None:
        self.add_alembic(env_text='# POPO_TEST_DATABASE_URL\nurl = "production"\n')
        self.assertEqual(run_db(self.root), 1)

    def test_db_rejects_nonlocal_or_non_test_database(self) -> None:
        self.assertFalse(safe_test_db('postgresql://u:p@database.example/production'))
        self.assertFalse(safe_test_db('postgresql://u:p@localhost/production'))
        self.assertTrue(safe_test_db('postgresql://u:p@localhost/popo_test'))


if __name__ == '__main__':
    unittest.main()

# Check the CI wiring as well as command runners, so a changed workflow cannot
# silently remove a mandatory quality gate while leaving unit tests green.
class CIWiringTests(unittest.TestCase):
    def test_ci_runs_all_required_quality_gates(self) -> None:
        text = (ROOT / '.github/workflows/harness.yml').read_text(encoding='utf-8')
        for item in ('config/harness-requirements.txt', 'scripts/harness/check_python_quality.py',
                     'scripts/harness/check_db.py', 'scripts/harness/check_docs.py'):
            self.assertIn(item, text)

    def test_ruff_and_bandit_scan_configuration_are_required(self) -> None:
        obj = json.loads((ROOT / 'config/python-quality.json').read_text())
        self.assertEqual(obj['ruff_lint'], ['ruff', 'check', '.'])
        self.assertEqual(obj['ruff_format'], ['ruff', 'format', '--check'])
        self.assertIn('-ll', obj['bandit'])
        self.assertIn('-ii', obj['bandit'])
