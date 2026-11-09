"""Contract and document sync checks without requiring application source."""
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
from check_docs import evaluate_docs, git_changed_paths  # noqa: E402

RECORD = 'docs/changes/2026-11-09-example.md'


def note(updated: dict[str, str] | None = None, noimpact: dict[str, str] | None = None) -> str:
    updates = '\n'.join(f'- `{k}`: {v}' for k, v in (updated or {}).items())
    no = '\n'.join(f'- `{k}`: {v}' for k, v in (noimpact or {}).items())
    return ('# 변경 기록: 정상 변경 작업\n\n## 변경 사항\n'
            '- 선박 모니터링 계약과 시연 흐름을 변경하여 관련 검증도 수정했다.\n\n'
            f'## 반영 문서\n{updates}\n\n## 영향 없음\n{no}\n\n'
            '## 검증\n- 명세 스냅샷과 변경 동기화 검사를 실제로 실행했다.\n')


class DocsTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'repo'
        shutil.copytree(ROOT, self.root, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '.git', '.venv', 'source'))

    def add(self, rel: str, contents: str = 'pass\n') -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding='utf-8')

    def record(self, updated: dict[str, str] | None = None, noimpact: dict[str, str] | None = None) -> None:
        self.add(RECORD, note(updated, noimpact))

    def errors(self, changed: set[str], exporters: bool = False) -> list[str]:
        return evaluate_docs(self.root, changed, run_exporters=exporters)[0]

    def test_static_documents_pass_without_application(self) -> None:
        self.assertEqual(evaluate_docs(self.root)[0], [])
        info = evaluate_docs(self.root)[1]
        self.assertTrue(any('diff 미제공' in x for x in info))

    def test_missing_doc_detected(self) -> None:
        (self.root / 'docs/db/ERD.md').unlink()
        self.assertTrue(any('ERD.md' in x for x in evaluate_docs(self.root)[0]))

    def test_broken_markdown_link_detected(self) -> None:
        self.add('docs/broken.md', '# 참조\n[missing](not-here.md)\n')
        self.assertTrue(any('링크 깨짐' in x for x in evaluate_docs(self.root)[0]))

    def test_external_and_anchor_links_are_allowed(self) -> None:
        self.add('docs/refs.md', '[outside](https://example.com) [anchor](#head)\n')
        self.assertEqual(evaluate_docs(self.root)[0], [])

    def test_invalid_openapi_shape_detected(self) -> None:
        self.add('docs/api/openapi.json', '{"openapi":"3.1.0","info":{"title":"a","version":"1"},"paths":{"/ships":{"get":{}}}}')
        self.assertTrue(any('응답 정의 없음' in x for x in evaluate_docs(self.root)[0]))

    def test_api_change_without_record_fails(self) -> None:
        self.add('backend/api/vessels.py')
        errors = self.errors({'backend/api/vessels.py'})
        self.assertTrue(any('변경 기록' in x for x in errors))

    def test_api_change_without_spec_fails(self) -> None:
        self.add('backend/api/vessels.py')
        self.record()
        errors = self.errors({'backend/api/vessels.py', RECORD})
        self.assertTrue(any('docs/api/openapi.json' in x for x in errors))

    def test_api_changed_and_recorded_needs_exporter(self) -> None:
        (self.root / 'config/doc-exporters.json').write_text(json.dumps({'schema_version': 1, 'checks': []}))
        self.add('backend/api/vessels.py')
        self.record({'docs/api/openapi.json': '요청 응답 계약의 변경 내용을 명세에 반영했다.'})
        changed = {'backend/api/vessels.py', RECORD, 'docs/api/openapi.json'}
        self.assertEqual(self.errors(changed), [])
        self.assertTrue(any('내보내기 명령 미등록' in e for e in self.errors(changed, exporters=True)))

    def test_api_exporter_detects_real_drift(self) -> None:
        self.add('backend/api/vessels.py')
        self.record({'docs/api/openapi.json': 'API 응답 구조와 상태코드 변경을 명세에 반영했다.'})
        changed = {'backend/api/vessels.py', RECORD, 'docs/api/openapi.json'}
        config_path = self.root / 'config/doc-exporters.json'
        config = json.loads(config_path.read_text())
        config['checks'] = [{
            'category': 'api', 'target': 'docs/api/openapi.json', 'format': 'json',
            'argv': [sys.executable, '-c', 'print("{\\"openapi\\":\\"3.1.0\\",\\"info\\":{},\\"paths\\":{}}")'],
        }]
        config_path.write_text(json.dumps(config))
        self.assertTrue(any('내용 불일치' in x for x in self.errors(changed, True)))
        config['checks'][0]['argv'] = [sys.executable, '-c',
            'from pathlib import Path; print(Path("docs/api/openapi.json").read_text())']
        config_path.write_text(json.dumps(config))
        self.assertEqual(self.errors(changed, True), [])

    def test_db_schema_requires_both_documents(self) -> None:
        self.add('backend/models/vessel.py')
        self.record({'docs/db/schema.dbml': '신규 선박 모델과 관계를 DBML에 반영했다.'})
        changed = {'backend/models/vessel.py', RECORD, 'docs/db/schema.dbml'}
        self.assertTrue(any('docs/db/ERD.md' in x for x in self.errors(changed)))

    def test_simulation_module_requires_simulation_document(self) -> None:
        self.add('app/example_simulation.py')
        self.record()
        errors = self.errors({'app/example_simulation.py', RECORD})
        self.assertTrue(any('docs/simulation/SIMULATION.md' in error for error in errors))

    def test_db_noimpact_requires_reason_and_exporter(self) -> None:
        self.add('backend/models/vessel.py')
        self.record(noimpact={'database': '컬럼, 테이블, 제약은 유지하고 메서드의 내부 연산만 정리했다.'})
        changed = {'backend/models/vessel.py', RECORD}
        self.assertEqual(self.errors(changed), [])
        self.assertTrue(any('내보내기 명령 미등록' in x for x in self.errors(changed, True)))

    def test_noimpact_reason_cannot_be_placeholder(self) -> None:
        self.add('backend/api/vessels.py')
        self.record(noimpact={'api': '없음'})
        errors = self.errors({'backend/api/vessels.py', RECORD})
        self.assertTrue(any('구체적 근거' in e for e in errors))
        self.assertTrue(any('openapi.json' in e for e in errors))

    def test_cannot_claim_partial_db_docs_and_noimpact(self) -> None:
        self.add('backend/models/vessel.py')
        self.record({'docs/db/schema.dbml': '선박 모델의 스키마 구조를 수정했다.'},
                    {'database': '테이블 제약의 변경은 없고 내부 속성 변경만 수행했다.'})
        errors = self.errors({'backend/models/vessel.py', RECORD, 'docs/db/schema.dbml'})
        self.assertTrue(any('일부를 바꾸고' in e for e in errors))

    def test_config_update_requires_validation_doc(self) -> None:
        self.record()
        errors = self.errors({'config/app-checks.json', RECORD})
        self.assertTrue(any('docs/harness/VALIDATION.md' in e for e in errors))

    def test_runtime_update_requires_readme_and_commands(self) -> None:
        self.record({'README.md': '설치 및 실행 명령을 실제 설정에 맞춰 수정했다.'})
        errors = self.errors({'requirements.txt', RECORD, 'README.md'})
        self.assertTrue(any('docs/engineering/stack-and-commands.md' in e for e in errors))

    def test_unclassified_code_requires_document_or_justification(self) -> None:
        self.record()
        self.assertTrue(any('자동 분류되지 않은 코드' in e for e in self.errors({'backend/core/eta.py', RECORD})))
        self.record(noimpact={'other': '내부 구현만 정리하고 API, DB, 기능 동작과 사용자 설명은 유지했다.'})
        self.assertEqual(self.errors({'backend/core/eta.py', RECORD}), [])

    def test_recorded_but_unchanged_file_detected(self) -> None:
        self.record({'docs/api/openapi.json': '기존 응답 정의를 최신 버전으로 수정했다.'})
        errors = self.errors({'backend/core/eta.py', RECORD})
        self.assertTrue(any('실제 diff에서 변경되지 않음' in x for x in errors))

    def test_git_diff_names_are_read_from_commits(self) -> None:
        subprocess.run(['git', 'init', '-q', str(self.root)], check=True)
        subprocess.run(['git', '-C', str(self.root), 'config', 'user.email', 'harness@example.invalid'], check=True)
        subprocess.run(['git', '-C', str(self.root), 'config', 'user.name', 'Harness Test'], check=True)
        subprocess.run(['git', '-C', str(self.root), 'add', '-A'], check=True)
        subprocess.run(['git', '-C', str(self.root), 'commit', '-qm', 'first'], check=True)
        base = subprocess.check_output(['git', '-C', str(self.root), 'rev-parse', 'HEAD'], text=True).strip()
        self.add('backend/core/eta.py')
        subprocess.run(['git', '-C', str(self.root), 'add', '-A'], check=True)
        subprocess.run(['git', '-C', str(self.root), 'commit', '-qm', 'second'], check=True)
        errors: list[str] = []
        result = git_changed_paths(self.root, base, 'HEAD', errors)
        self.assertEqual(errors, [])
        self.assertIn('backend/core/eta.py', result)


if __name__ == '__main__':
    unittest.main()
