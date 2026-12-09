# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""a12-98 (review ERRDB-96 E-22 / E-23 / E-28 / E-29 / E-30 / E-31): the generated error catalogue follows the pinned database.

1) docs/ERROR_CODES.md carries EVERY database record (all groups, the own VPN codes too) and every VPN-XXX-NNN code in it is a record
   of the database (both directions);
2) the generated page rows (router/error_rows_db.inc.js) are what router/errdb_build.py writes from the database (checked with node when
   it is on the machine) and every row of it is a database alias with the database title;
3) retired codes (never emitted, kept for old journals) use the one status mechanism, never the old `deprecated`;
4) no two different database codes share a Russian or an English title (own VPN codes excepted: their table is generated from ov_codes)."""
import json
from pathlib import Path
import re
import shutil
import sys
import unittest

ROUTER = Path(__file__).resolve().parent.parent
REPO = ROUTER.parent
sys.path.insert(0, str(ROUTER))
sys.path.insert(0, str(REPO/'scripts'))
import errdb_build  # noqa: E402
import vendor_errors  # noqa: E402

NODE = shutil.which('node')


def records():
    return vendor_errors.entries()


class ErrorCodesDocTest(unittest.TestCase):
    def test_every_database_record_is_in_the_catalogue_and_nothing_else(self):
        text = (REPO/'docs/ERROR_CODES.md').read_text(encoding='utf-8')
        listed = set(re.findall(r'\[(VPN-[A-Z]+-\d{3})\]\(https://homensai\.github\.io/ERROR-DATABASE/errors/', text))
        known = {r['code'] for r in records()}
        self.assertEqual(sorted(known - listed), [], 'database records missing from docs/ERROR_CODES.md: run python scripts/sync-documentation.py')
        self.assertEqual(sorted(listed - known), [], 'codes of docs/ERROR_CODES.md that the database does not have')
        for code in set(re.findall(r'\bVPN-[A-Z]+-\d{3}\b', text)):
            self.assertIn(code, known, code)

    def test_every_emitted_code_is_in_the_catalogue(self):
        text = (REPO/'docs/ERROR_CODES.md').read_text(encoding='utf-8')
        index = vendor_errors.by_alias()
        families = sorted(((a[:-1], r) for a, r in index.items() if a.endswith('*')), key=lambda x: -len(x[0]))
        emitted = json.loads((ROUTER/'tests/errdb_router_codes.json').read_text(encoding='utf-8'))
        for code in emitted:
            rec = index.get(code) or next((r for f, r in families if code.startswith(f)), None)
            self.assertIsNotNone(rec, code)
            self.assertIn('[%s](' % rec['code'], text, code)

    def test_generated_page_rows_follow_the_database(self):
        source = (ROUTER/errdb_build.DBROWS).read_text(encoding='utf-8')
        by_alias = vendor_errors.by_alias()
        titles = json.loads(re.search(r'^var ERROR_DB_TITLES=(\{.*\});$', source, re.M).group(1))
        rows = json.loads('[' + re.search(r'^var ERROR_DB_ROWS=\[\n(.*)\n\];$', source, re.M | re.S).group(1) + ']')
        for alias, (en, ru) in titles.items():
            rec = by_alias[alias]
            self.assertNotEqual(rec.get('status'), 'superseded', alias)
            self.assertEqual((en, ru), (' '.join(rec['title']['en'].split()), ' '.join(rec['title']['ru'].split())), alias)
        self.assertGreater(len(rows), 100)
        seen = set()
        for row in rows:
            self.assertEqual(len(row), 8, row[0])
            self.assertNotIn(row[0], seen)
            seen.add(row[0])
            rec = by_alias[row[0]]
            self.assertFalse(rec['code'].startswith('VPN-OWN-'), row[0])
            self.assertEqual(row[2], ' '.join(rec['title']['en'].split()))
            self.assertEqual(row[3], ' '.join(rec['title']['ru'].split()))

    @unittest.skipUnless(NODE, 'node is needed to build the page catalogue')
    def test_the_generated_file_is_current(self):
        self.assertEqual((ROUTER/errdb_build.DBROWS).read_text(encoding='utf-8'), errdb_build.db_rows_source(),
                         'run python router/errdb_build.py')

    def test_retired_codes_use_one_status_mechanism(self):
        retired = [r for r in records() if r.get('status') == 'retired']
        self.assertGreaterEqual(len(retired), 15)
        for rec in retired:
            self.assertNotIn('deprecated', rec, rec['code'])
            self.assertTrue(rec.get('retired_since'), rec['code'])
            for lang in ('ru', 'en', 'uk', 'de'):
                self.assertTrue(rec['retired_reason'].get(lang), rec['code'])
        self.assertTrue(all('deprecated' not in r for r in records()))
        by_code = {r['code']: r for r in records()}
        self.assertEqual(by_code['VPN-SET-103']['status'], 'retired')

    def test_no_two_codes_share_a_title(self):
        for lang in ('ru', 'en'):
            seen = {}
            for rec in records():
                if rec['code'].startswith('VPN-OWN-'):
                    continue
                title = rec['title'][lang]
                self.assertNotIn(title, seen, '%s and %s share the %s title %r' % (seen.get(title), rec['code'], lang, title))
                seen[title] = rec['code']




class ErrdbBuildNoNode(unittest.TestCase):
    """errdb_build.py without node: a clear message, exit code 2, and no file is written (compute first, write at the end)."""

    def test_missing_node_writes_nothing(self):
        from unittest import mock
        import io
        paths = [ROUTER/'files'/errdb_build.TABLE, ROUTER/errdb_build.ROWS, ROUTER/errdb_build.DBROWS]
        before = [p.read_bytes() for p in paths]
        err = io.StringIO()
        with mock.patch.object(errdb_build.subprocess, 'run', side_effect=FileNotFoundError('node')), \
                mock.patch.object(errdb_build.sys, 'stderr', err):
            self.assertEqual(errdb_build.main(), 2)
        self.assertIn('ERRDB-NODE-MISSING', err.getvalue())
        self.assertEqual(before, [p.read_bytes() for p in paths])

if __name__ == '__main__':
    unittest.main()
