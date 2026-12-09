# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""Закрепление базы ошибок HomenSAI/ERROR-DATABASE в Auto VPN (вариант «как в Rent», решение владельца 15.11.2026).

Копирует нужные файлы выпуска базы (`dist/` после `python tools/build_dist.py` в клоне базы) в `vendor/errors/` и пишет
`errors.lock`: версию и коммит базы, SHA-256 каждого файла (архитектура базы §7.1). Обновление — только явной командой:

    python scripts/vendor_errors.py --dist ../ERROR-DATABASE/dist --commit <sha коммита базы>   # закрепить выпуск
    python scripts/vendor_errors.py --check                                                       # сверить lock

Внутри продукта прежние коды (SYSTEM-001, PAIR-…) не переименовываются: соответствие «прежний код -> код базы»
берётся из поля `aliases` закреплённых файлов (переходный период базы §12).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / 'vendor' / 'errors'
DATABASE = 'HomenSAI/Error-database'
SITE = 'https://homensai.github.io/ERROR-DATABASE/errors/'
CODE = re.compile(r'^[A-Z]+-[A-Z0-9]{2,8}-[0-9]{3}$')
NUMBER = re.compile(r'^[0-9]{3}-[0-9]{3}-[0-9]{3}$')


def manifest(vendor: Path = VENDOR) -> dict:
    return dict(json.loads((vendor / 'errors.manifest.json').read_text(encoding='utf-8')))


def wanted_files(vendor: Path = VENDOR) -> list:
    namespaces = manifest(vendor)['namespaces']
    if not isinstance(namespaces, list) or 'COMMON' not in namespaces:
        raise ValueError('errors.manifest.json: namespaces — список, COMMON обязателен')
    return sorted('errors.%s.json' % ns for ns in namespaces)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lock(vendor: Path = VENDOR) -> dict:
    return dict(json.loads((vendor / 'errors.lock').read_text(encoding='utf-8')))


def check(vendor: Path = VENDOR) -> list:
    """Что не сходится с `errors.lock` (пусто — всё на месте)."""
    data = lock(vendor)
    problems = []
    if data.get('database') != DATABASE:
        problems.append('errors.lock: чужая база %r' % data.get('database'))
    files = data.get('files', {})
    for name in wanted_files(vendor):
        if name not in files:
            problems.append('%s: нет в errors.lock' % name)
        elif not (vendor / name).is_file():
            problems.append('%s: файла нет' % name)
        elif sha256_file(vendor / name) != files[name]:
            problems.append('%s: SHA-256 не совпадает с errors.lock' % name)
        else:
            body = json.loads((vendor / name).read_text(encoding='utf-8'))
            if body.get('version') != data.get('version'):
                problems.append('%s: версия %s ≠ %s в errors.lock' % (name, body.get('version'), data.get('version')))
    for name in sorted(set(files) - set(wanted_files(vendor))):
        problems.append('%s: закреплён в errors.lock, но не нужен по манифесту' % name)
    return problems


def entries(vendor: Path = VENDOR, namespace: str = 'VPN') -> list:
    """Записи пространства из закреплённого файла; при несовпадении SHA-256 с lock — ошибка (подменённый файл не читается)."""
    problems = check(vendor)
    if problems:
        raise ValueError('; '.join(problems))
    return list(json.loads((vendor / ('errors.%s.json' % namespace)).read_text(encoding='utf-8'))['codes'])


def by_alias(vendor: Path = VENDOR, namespace: str = 'VPN') -> dict:
    """Прежний код продукта -> запись базы (через `aliases`)."""
    index = {}
    for raw in entries(vendor, namespace):
        for alias in raw.get('aliases', []):
            if alias in index:
                raise ValueError('%s: прежний код у двух записей базы (%s, %s)' % (alias, index[alias]['code'], raw['code']))
            index[alias] = raw
    return index


def vendor_from(dist: Path, commit: str, vendor: Path = VENDOR) -> dict:
    version = ''
    for name in wanted_files(vendor):
        source = dist / name
        body = json.loads(source.read_text(encoding='utf-8'))
        if body.get('database') != DATABASE:
            raise SystemExit('%s: это не выпуск %s' % (source, DATABASE))
        version = version or str(body['version'])
        if body['version'] != version:
            raise SystemExit('%s: версии файлов выпуска различаются' % source)
        shutil.copyfile(source, vendor / name)
    data = {'database': DATABASE, 'version': version, 'commit': commit,
            'files': {n: sha256_file(vendor / n) for n in wanted_files(vendor)}}
    (vendor / 'errors.lock').write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    return data


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or '').splitlines()[0])
    parser.add_argument('--dist', type=Path, help='папка dist/ выпуска ERROR-DATABASE')
    parser.add_argument('--commit', default='', help='коммит базы, из которого собран dist/')
    parser.add_argument('--check', action='store_true', help='только сверить errors.lock')
    args = parser.parse_args(argv)
    if args.dist and not args.check:
        if not re.fullmatch(r'[0-9a-f]{40}', args.commit):
            raise SystemExit('--commit: полный SHA коммита базы (40 hex)')
        data = vendor_from(args.dist, args.commit)
        print('закреплён выпуск %s (%s): %s' % (data['version'], data['commit'][:10], ', '.join(data['files'])))
    problems = check()
    for line in problems:
        print(line, file=sys.stderr)
    return 1 if problems else 0


if __name__ == '__main__':
    raise SystemExit(main())
