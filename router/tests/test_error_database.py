# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""Подключение базы ошибок HomenSAI/ERROR-DATABASE (шаг 3/4, вариант «как в Rent», решение владельца 15.11.2026).

- закреплённые файлы vendor/errors совпадают с errors.lock (SHA-256, версия, коммит базы);
- каждый код каталога продукта (docs/ERROR_CODES.md) есть в базе как прежний код (aliases) ровно одной записи;
- цифровой код записи совпадает с вычисленным из номеров пространства и области (PPP-AAA-NNN);
- подменённый файл базы не читается.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import vendor_errors as v  # noqa: E402

CATALOG = ROOT / 'docs' / 'ERROR_CODES.md'


class LockTest(unittest.TestCase):
    def test_vendored_files_match_the_lock(self):
        self.assertEqual(v.check(), [])
        data = v.lock()
        self.assertEqual(data['database'], 'HomenSAI/Error-database')
        self.assertRegex(data['version'], r'^[0-9]+\.[0-9]+\.[0-9]+$')
        self.assertRegex(data['commit'], r'^[0-9a-f]{40}$')
        self.assertEqual(sorted(data['files']), ['errors.COMMON.json', 'errors.VPN.json'])

    def test_manifest_keeps_router_languages_and_transition(self):
        man = v.manifest()
        self.assertEqual(man['namespaces'], ['COMMON', 'VPN'])
        self.assertEqual(man['languages'], ['ru', 'en'])
        self.assertTrue(man['transition']['show_legacy_codes'])

    def test_a_changed_file_is_refused(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            for name in os.listdir(v.VENDOR):
                shutil.copyfile(v.VENDOR / name, tmp / name)
            body = (tmp / 'errors.COMMON.json').read_bytes()
            (tmp / 'errors.COMMON.json').write_bytes(body.replace(b'"format": 1', b'"format": 1 '))
            self.assertIn('errors.COMMON.json: SHA-256 не совпадает с errors.lock', v.check(tmp))
            with self.assertRaises(ValueError):
                v.entries(tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class CatalogCoverageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = v.by_alias()
        cls.codes = v.entries()
        body = json.loads((v.VENDOR / 'errors.VPN.json').read_text(encoding='utf-8'))
        cls.namespace = body['namespaces']['VPN']

    def test_every_catalog_code_is_in_the_database(self):
        # a12-70: a superseded code is a struck-out heading '## ~~CODE~~' (sync-documentation.py); it stays in the database
        # a12-98 E-28: a record without a former code is headed by its database code (checked by test_a1298_error_codes_doc.py)
        heads = [h.strip('~') for h in re.findall(r'^## (\S+)\s*$', CATALOG.read_text(encoding='utf-8'), re.M) if not re.fullmatch(r'~*VPN-[A-Z]+-\d{3}~*', h)]
        self.assertGreater(len(heads), 1000)
        missing = sorted(h for h in heads if h not in self.index)
        self.assertEqual(missing, [], 'коды каталога без записи в базе: добавить в базу (ветка vpn/<тема>)')

    def test_numeric_code_matches_the_database_numbers(self):
        self.assertEqual(self.namespace['number'], '005')
        for raw in self.codes:
            ns, area, num = raw['code'].split('-')
            self.assertEqual(ns, 'VPN')
            self.assertRegex(raw['number'], v.NUMBER)
            self.assertEqual(raw['number'], '%s-%s-%s' % (self.namespace['number'], self.namespace['area_numbers'][area], num),
                             raw['code'])
        numbers = [raw['number'] for raw in self.codes]
        self.assertEqual(len(numbers), len(set(numbers)))

    def test_well_known_former_codes(self):
        self.assertEqual(self.index['WAN-001']['code'], 'VPN-MON-051')
        self.assertEqual(self.index['WAN-001']['number'], '005-002-051')
        # SYSTEM-001 is split in the database: the catalogue meaning (firmware not supported) keeps the former code.
        self.assertEqual(self.index['SYSTEM-001']['code'], 'VPN-INST-163')
        self.assertEqual(self.index['SYSTEM-001']['number'], '005-003-163')


if __name__ == '__main__':
    unittest.main()
