#!/usr/bin/env python3
"""Alembic migration checks, restricted to an explicitly local disposable test DB."""
from __future__ import annotations

import argparse
import configparser
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
IMPORT_RE = re.compile(r'(?m)^\s*(?:from\s+(?:sqlalchemy|sqlmodel)\b|import\s+(?:sqlalchemy|sqlmodel)\b)')


def discover_db(root: Path, conf: dict) -> bool:
    ignored = set(conf['ignored_directories'])
    for path in root.rglob('*.py'):
        rel = path.relative_to(root)
        if set(rel.parts) & ignored:
            continue
        if path.name in conf['model_file_names'] or set(rel.parts[:-1]) & set(conf['model_folder_names']):
            return True
        try:
            if IMPORT_RE.search(path.read_text(encoding='utf-8')):
                return True
        except (OSError, UnicodeError):
            continue
    return any((root / c).is_file() for c in conf['alembic_configs'])


def read_migration_location(ini: Path) -> Path:
    cfg = configparser.ConfigParser(interpolation=None)
    if not cfg.read(ini, encoding='utf-8') or not cfg.has_section('alembic'):
        raise ValueError('alembic.ini [alembic] 섹션 누락')
    location = cfg.get('alembic', 'script_location', fallback='')
    if not location or location.startswith(('package:', 'python:')):
        raise ValueError('alembic.ini script_location은 실제 저장소 디렉터리여야 함')
    location = location.replace('%(here)s', str(ini.parent))
    path = Path(location)
    return path.resolve() if path.is_absolute() else (ini.parent / path).resolve()


def safe_test_db(url: str) -> bool:
    try:
        parts = urlsplit(url)
        return (parts.scheme.split('+')[0] == 'postgresql'
                and parts.hostname in ('localhost', '127.0.0.1', '::1')
                and parts.path.lstrip('/').endswith('_test')
                and len(parts.path.lstrip('/')) > len('_test'))
    except ValueError:
        return False


def run(root: Path, static_only: bool = False) -> int:
    root = root.resolve()
    try:
        conf = json.loads((root / 'config/db-gates.json').read_text(encoding='utf-8'))
        if not isinstance(conf, dict) or conf.get('schema_version') != 1:
            raise ValueError('db-gates.json schema_version=1 필요')
        if any(not isinstance(conf.get(k), list) or not conf[k] or
               not all(isinstance(x, str) and x for x in conf[k])
               for k in ('alembic_configs', 'model_file_names', 'model_folder_names', 'ignored_directories')):
            raise ValueError('db-gates.json 경로/감지 설정 오류')
        env_key = conf.get('test_url_env')
        if env_key != 'POPO_TEST_DATABASE_URL':
            raise ValueError('테스트 DB URL 환경변수는 POPO_TEST_DATABASE_URL이어야 함')
        if not discover_db(root, conf):
            print('SKIP: DB 모델/마이그레이션 없음. Alembic은 앱 DB 구현 후 필수 실행.')
            return 0
        ini_paths = [root / p for p in conf['alembic_configs'] if (root / p).is_file()]
        if len(ini_paths) != 1:
            raise ValueError(f'Alembic 설정이 정확히 1개여야 함 (현재 {len(ini_paths)}개)')
        ini = ini_paths[0]
        location = read_migration_location(ini)
        if not location.is_relative_to(root) or not location.is_dir():
            raise ValueError('Alembic script_location이 저장소 내 디렉터리가 아님')
        env_file = location / 'env.py'
        if not env_file.is_file():
            raise ValueError('Alembic env.py 누락')
        if 'POPO_TEST_DATABASE_URL' not in env_file.read_text(encoding='utf-8'):
            raise ValueError('Alembic env.py는 POPO_TEST_DATABASE_URL을 테스트 시 우선 사용하도록 구성해야 함')
        versions = list((location / 'versions').glob('*.py')) if (location / 'versions').is_dir() else []
        if not versions:
            raise ValueError('마이그레이션 리비전 없음: migrations/versions/*.py 필요')
        print('PASS: Alembic 설정·마이그레이션 구조 검사')
        if static_only:
            print('SKIP: --static-only, DB 명령은 실행하지 않음')
            return 0
        # Alembic env.py is arbitrary code: an advertised test URL cannot prove
        # which database it will actually connect to. Fail closed until an
        # independently isolated execution environment is implemented.
        raise ValueError('안전한 격리 실행 환경 미구현: Alembic DB 명령을 실행하지 않음')
    except (OSError, ValueError, UnicodeError, json.JSONDecodeError) as exc:
        print(f'FAIL: DB 검사: {exc}', file=sys.stderr)
        return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--static-only', action='store_true')
    args = parser.parse_args()
    return run(args.root.resolve(), static_only=args.static_only)


if __name__ == '__main__':
    sys.exit(main())
