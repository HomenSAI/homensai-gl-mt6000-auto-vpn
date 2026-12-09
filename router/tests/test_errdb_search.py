# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""a12-111 (owner 01.12.2026): the whole error database in the package, read on demand.

1) errdb-full.txt is built from the pinned database (vendor/errors) - every record, one line each, RU/EN/UK/DE, the status, the
   replacement, the reason; errdb_build --check fails on a stale file; the package build refuses it;
2) the daemon side never keeps the table: lookup / title / superseded / record read the file per answer (errdb.py and the Lua twin),
   a bounded cache of answers only; the answers equal the full parse for every former code, family member and unknown code;
3) record(): a database code, a numeric code or a former code gives the whole record (UK/DE fall back to EN);
4) one source: docs/ERROR_CODES.md names every record of the file with the same database code and numeric code, the Telegram
   titles of errdb.txt are the titles of the file;
5) every record has its offline anchor err-<CODE> on the page (node test_errdb_search_ui.js) - here: codes are anchor-safe.
"""
import atexit
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TESTS = Path(__file__).resolve().parent
ROUTER = TESTS.parent
REPO = ROUTER.parent
LIB = ROUTER/'files/usr/lib/homensai-vpn'
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(ROUTER))
sys.path.insert(0, str(REPO/'scripts'))
import errdb  # noqa: E402
import errdb_build  # noqa: E402

TABLE = ROUTER/'files'/errdb_build.TABLE
FULL = ROUTER/'files'/errdb_build.FULL
LUA = shutil.which('lua5.1')
DB = json.loads((REPO/'vendor/errors/errors.VPN.json').read_text(encoding='utf-8'))
BY_CODE = {c['code']: c for c in DB['codes']}
# the readers scan the file per answer: they read local copies (a bind-mounted checkout of Docker Desktop makes every pass slow;
# the router reads its own flash). The shipped files themselves are compared byte for byte in FullFileTest.
_LOCAL = tempfile.mkdtemp()
atexit.register(shutil.rmtree, _LOCAL, True)
LTABLE = shutil.copyfile(str(TABLE), os.path.join(_LOCAL, 'errdb.txt'))
LFULL = shutil.copyfile(str(FULL), os.path.join(_LOCAL, 'errdb-full.txt'))


def rows():
    return errdb_build.parse_full(FULL.read_text(encoding='utf-8'))


class FullFileTest(unittest.TestCase):
    def test_the_shipped_file_is_built_from_the_locked_database(self):
        self.assertEqual(FULL.read_bytes(), errdb_build.build_full())

    def test_every_record_once_with_all_fields(self):
        got = rows()
        self.assertEqual(len(got), len(DB['codes']))
        self.assertEqual(sorted(r['code'] for r in got), sorted(c['code'] for c in DB['codes']))
        self.assertEqual(len({r['number'] for r in got}), len(got))
        by = {c['code']: c for c in DB['codes']}
        for r in got:
            raw = by[r['code']]
            self.assertEqual(r['number'], raw['number'])
            self.assertEqual(r['status'], raw.get('status') or 'active')
            self.assertEqual(r['aliases'].split(',') if r['aliases'] else [], raw.get('aliases', []))
            for k in ('title', 'cause', 'action'):
                for lang in ('ru', 'en'):
                    self.assertEqual(r['%s_%s' % (k, lang)], raw[k][lang], (r['code'], k, lang))
                for lang in ('uk', 'de'):
                    self.assertEqual(r['%s_%s' % (k, lang)] or raw[k]['en'], raw[k][lang], (r['code'], k, lang))
            if r['status'] == 'superseded':
                self.assertEqual(r['by'], raw['superseded_by'])
                self.assertEqual((r['reason_ru'], r['reason_en']), (raw['superseded_reason']['ru'], raw['superseded_reason']['en']))
                self.assertIn(r['by'], by)
            if r['status'] == 'retired':
                self.assertEqual(r['reason_ru'], raw['retired_reason']['ru'])

    def test_escaping_round_trip_in_one_pass(self):
        # Nano a12-111 D1: a backslash followed by 'n' must stay a backslash + 'n' (one left-to-right pass, as Lua and the page)
        for text in ('C:\\new', 'a\\\\nb', 'line1\nline2', 'x\\', '\\n\n\\\\'):
            enc = errdb_build._field(text)
            self.assertNotIn('\n', enc)
            self.assertEqual(errdb_build._unfield(enc), text, text)
            self.assertEqual(errdb.unescape(enc), text, text)

    def test_header_and_languages(self):
        head = FULL.read_text(encoding='utf-8').split('\n')[:3]
        lock = json.loads((REPO/'vendor/errors/errors.lock').read_text(encoding='utf-8'))
        self.assertTrue(head[0].startswith('# '))
        self.assertEqual(head[1].split(' ')[1], lock['version'])
        self.assertEqual(head[2], 'l ru en uk de')

    def test_codes_are_anchor_safe_and_no_former_code_looks_like_a_database_code(self):
        for r in rows():
            self.assertRegex(r['code'], r'^VPN-[A-Z]+-\d{3}$')
            self.assertRegex(r['number'], r'^\d{3}-\d{3}-\d{3}$')
        for c in DB['codes']:
            for a in c.get('aliases', []):
                self.assertFalse(errdb._db_shape(a), a)
                self.assertRegex(a, r'^[A-Z0-9][A-Z0-9_-]*\*?$', a)  # the page anchors / #err- links need no escaping

    def test_check_mode_fails_on_a_stale_file(self):
        # the page catalogue part needs node (qa/export_documentation.js): its generated file is taken as current here
        current = (ROUTER/errdb_build.DBROWS).read_text(encoding='utf-8')
        with mock.patch.object(errdb_build, 'db_rows_source', lambda: current):
            self.assertEqual(errdb_build.main(['--check']), 0)
            with tempfile.TemporaryDirectory() as tmp:
                # a copy of the router tree root with one changed record line: --check reports it and writes nothing
                root = Path(tmp)
                (root/'files'/errdb_build.FULL).parent.mkdir(parents=True)
                stale = FULL.read_bytes().replace(b'\tactive\t', b'\tretired\t', 1)
                (root/'files'/errdb_build.FULL).write_bytes(stale)
                (root/'files'/errdb_build.TABLE).write_bytes(TABLE.read_bytes())
                for name in (errdb_build.ROWS, errdb_build.DBROWS):
                    shutil.copy(str(ROUTER/name), str(root/name))
                with mock.patch.object(errdb_build, 'ROOT', root):
                    self.assertEqual(errdb_build.main(['--check']), 1)
                self.assertEqual((root/'files'/errdb_build.FULL).read_bytes(), stale)


class OnDemandTest(unittest.TestCase):
    """The daemon readers keep nothing but a bounded cache of answers; the answers equal the full parse."""

    def setUp(self):
        errdb._hits.clear()
        errdb._cache.clear()

    def test_lookup_never_builds_the_table(self):
        for code in ('WAN-001', 'PAIR-SOMETHING-NEW', 'NOT-A-CODE', 'WG-SERVER-NO-ANSWER', 'OWN-OFF'):
            errdb.lookup(code, LTABLE)
            errdb.code_line(code, 'ru', LTABLE)
            errdb.record(code, LTABLE, LFULL)
        self.assertEqual(errdb._cache, {}, 'the full parse is never built by the lookups')
        for i in range(errdb.CACHE * 3):
            errdb.lookup('NOT-A-CODE-%d' % i, LTABLE)
        self.assertLessEqual(len(errdb._hits), errdb.CACHE)

    def test_answers_equal_the_full_parse(self):
        t = errdb.parse(TABLE.read_text(encoding='utf-8'))
        codes = list(t['exact']) + [s + '*' for s, _ in t['family']] + [s + 'X-NEW' for s, _ in t['family']] + ['', 'NOT-A-CODE', 'X*']
        for code in codes:
            want = (t['exact'].get(code) or next((f for s, f in t['family'] if code.startswith(s)), None)) if code else None
            self.assertEqual(errdb.lookup(code, LTABLE), want, code)
        for code, row in t['titles'].items():
            self.assertEqual(errdb.title(code, 'ru', LTABLE), row['ru'])
            self.assertEqual(errdb.title(code, 'en', LTABLE), row['en'])
        for code, row in t['sup'].items():
            self.assertEqual(errdb.superseded(code, LTABLE)['by'], row['by'])

    def test_available(self):
        self.assertTrue(errdb.available(LTABLE))
        self.assertFalse(errdb.available('/nonexistent/errdb.txt'))
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp)/'t.txt'
            empty.write_text('# x\nn VPN 005\na PAIR 001 \n', encoding='utf-8')
            self.assertFalse(errdb.available(str(empty)))

    def test_record_by_database_numeric_and_former_code(self):
        a = errdb.record('VPN-MON-051', LTABLE, LFULL)
        self.assertEqual(a['number'], '005-002-051')
        self.assertEqual(a['url'], errdb.SITE + 'VPN-MON-051')
        self.assertEqual(errdb.record('005-002-051', LTABLE, LFULL)['code'], 'VPN-MON-051')
        self.assertEqual(errdb.record('WAN-001', LTABLE, LFULL)['code'], 'VPN-MON-051')
        fam = errdb.lookup('PAIR-SOMETHING-NEW', LTABLE)[0]
        self.assertEqual(errdb.record('PAIR-SOMETHING-NEW', LTABLE, LFULL)['code'], fam)
        self.assertIsNone(errdb.record('NOT-A-CODE', LTABLE, LFULL))
        self.assertIsNone(errdb.record('VPN-MON-999', LTABLE, LFULL))
        self.assertIsNone(errdb.record('WAN-001', LTABLE, '/nonexistent/full.txt'))
        own = errdb.record('VPN-OWN-001', LTABLE, LFULL)
        raw = next(c for c in DB['codes'] if c['code'] == 'VPN-OWN-001')
        self.assertEqual(own['action_ru'], raw['action']['ru'])  # line breaks restored
        self.assertEqual(own['title_uk'], raw['title']['uk'])
        sup = next(c for c in DB['codes'] if c.get('status') == 'superseded')
        rec = errdb.record(sup['code'], LTABLE, LFULL)
        self.assertEqual((rec['status'], rec['by']), ('superseded', sup['superseded_by']))

    @unittest.skipUnless(LUA, 'lua5.1 is not installed')
    def test_lua_twin_record_and_lookup(self):
        codes = ['VPN-MON-051', '005-002-051', 'WAN-001', 'PAIR-SOMETHING-NEW', 'NOT-A-CODE', 'VPN-OWN-001', 'OWN-OFF', 'VPN-MON-999']
        codes += [c['code'] for c in DB['codes'] if c.get('status') in ('superseded', 'retired')][:6]
        # local copies (a bind-mounted checkout of Docker Desktop makes the repeated passes slow; the router reads its own flash)
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(tmp), True)
        table, full = tmp/'errdb.txt', tmp/'errdb-full.txt'
        shutil.copyfile(LTABLE, str(table))
        shutil.copyfile(LFULL, str(full))
        drv = ('package.path=%r..";"..package.path; local e=require("errdb"); e.TABLE=%r; e.FULL=%r; '
               'for code in io.stdin:lines() do local r=e.record(code); local db,n=e.lookup(code); '
               'io.write(code,"\\t",db or "-","\\t",n or "-","\\t",r and r.code or "-","\\t",r and r.number or "-","\\t",'
               'r and r.status or "-","\\t",r and (string.gsub(r.action_ru,"\\n","|")) or "-","\\t",r and r.title_uk or "-","\\t",'
               'tostring(e.available()),"\\n") end') % (str(LIB/'lua'/'?.lua'), str(table), str(full))
        out = subprocess.run([LUA, '-e', drv], input='\n'.join(codes) + '\n', capture_output=True, text=True, encoding='utf-8', timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        for code, line in zip(codes, out.stdout.splitlines()):
            r = errdb.record(code, str(table), str(full))
            found = errdb.lookup(code, str(table)) or ('-', '-')
            want = [code, found[0], found[1], r['code'] if r else '-', r['number'] if r else '-', r['status'] if r else '-',
                    r['action_ru'].replace('\n', '|') if r else '-', r['title_uk'] if r else '-', 'true']
            self.assertEqual(line.split('\t'), want, code)


def former_codes():
    """Every exact former code of the database (a family 'X-*' through a member) and its record."""
    out = []
    for c in DB['codes']:
        for a in c.get('aliases', []):
            out.append((a[:-1] + 'SOMETHING-NEW' if a.endswith('*') else a, c))
    return out


class TelegramTitlesTest(unittest.TestCase):
    """a12-111 errdb-final (owner rule 18.11: every Telegram notice = code + numeric code + plain decoding): code_line names EVERY code the
    table maps with a title - the 't' row of errdb.txt when there is one, else the title of its record in errdb-full.txt (errdb.record);
    a superseded code says «недействителен, заменён на X»; no database file = the line ends after the former code (as before)."""

    def expected(self, code, lang, table_titles):
        db = errdb.lookup(code, LTABLE)
        head = '%s (%s) %s' % (db[0], db[1], code)
        if errdb.superseded(code, LTABLE):
            return None  # checked by test_errdb SupersededTest (the replacement text)
        row = table_titles.get(code)
        if row:
            return head + ' — ' + row['ru' if lang == 'ru' else 'en']
        rec = BY_CODE[db[0]]
        return head + ' — ' + ' '.join(rec['title'][lang].split())

    def test_every_former_code_has_its_title_in_both_languages(self):
        titles = errdb.parse(TABLE.read_text(encoding='utf-8'))['titles']
        missing = []
        checked = 0
        for code, _ in former_codes():
            for lang in ('ru', 'en'):
                want = self.expected(code, lang, titles)
                if want is None:
                    continue
                got = errdb.code_line(code, lang, LTABLE, LFULL)
                checked += 1
                if got != want:
                    missing.append((code, lang, got))
        self.assertGreater(checked, 2000)
        self.assertEqual(missing[:10], [])
        no_row = [c for c, _ in former_codes() if c not in titles]
        self.assertGreater(len(no_row), 500, 'the record title covers the codes without a table title')

    def test_without_the_database_file_the_table_titles_stay(self):
        missing = os.path.join(_LOCAL, 'absent-errdb-full.txt')
        self.assertEqual(errdb.code_line('WAN-001', 'ru', LTABLE, missing), 'VPN-MON-051 (005-002-051) WAN-001 — У роутера нет интернета')
        rec = next(c for c in DB['codes'] if 'COMMITTED' in c.get('aliases', []))
        self.assertEqual(errdb.code_line('COMMITTED', 'ru', LTABLE, missing), '%s (%s) COMMITTED' % (rec['code'], rec['number']))
        self.assertEqual(errdb.code_line('COMMITTED', 'ru', LTABLE, LFULL),
                         '%s (%s) COMMITTED — %s' % (rec['code'], rec['number'], ' '.join(rec['title']['ru'].split())))
        self.assertEqual(errdb.code_line('NOT-A-CODE', 'ru', LTABLE, LFULL), 'NOT-A-CODE')
        self.assertEqual(errdb.title('NOT-A-CODE', 'ru', LTABLE, LFULL), '')

    def test_the_new_unreadable_file_code_is_in_both_readers(self):
        # a12-111 errdb-final: VPN-OWN-677 OWN-ERRDB-UNREADABLE (the page could not read errdb-full.txt; number reserved first)
        rec = errdb.record('VPN-OWN-677', LTABLE, LFULL)
        self.assertEqual((rec['code'], rec['number'], rec['aliases'], rec['status']), ('VPN-OWN-677', '005-015-677', 'OWN-ERRDB-UNREADABLE', 'active'))
        self.assertEqual(errdb.record('005-015-677', LTABLE, LFULL)['code'], 'VPN-OWN-677')
        self.assertEqual(errdb.lookup('OWN-ERRDB-UNREADABLE', LTABLE), ('VPN-OWN-677', '005-015-677'))
        self.assertTrue(rec['title_ru'] and rec['title_en'] and rec['cause_ru'] and rec['cause_en'])
        self.assertEqual(rec['url'], errdb.SITE + 'VPN-OWN-677')
        # Nano efA2 D2: its own steps (the page never repeats the read by itself), not the generic «the module retries»
        self.assertTrue(rec['action_ru'].startswith('1. Нажмите «Повторить»') and rec['action_en'].startswith('1. Press «Try again»'))

    @unittest.skipUnless(LUA, 'lua5.1 is not installed')
    def test_lua_twin_gives_the_same_lines(self):
        codes = [c for c, _ in former_codes()] + ['NOT-A-CODE', 'OWN-ERRDB-UNREADABLE']
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(tmp), True)
        table, full = tmp/'errdb.txt', tmp/'errdb-full.txt'
        shutil.copyfile(LTABLE, str(table))
        shutil.copyfile(LFULL, str(full))
        drv = ('package.path=%r..";"..package.path; local e=require("errdb"); e.TABLE=%r; e.FULL=%r; '
               'for code in io.stdin:lines() do io.write(e.code_line(code,"ru"),"\\t",e.code_line(code,"en"),"\\t",'
               'e.code_line(code,nil),"\\n") end') % (str(LIB/'lua'/'?.lua'), str(table), str(full))
        out = subprocess.run([LUA, '-e', drv], input='\n'.join(codes) + '\n', capture_output=True, text=True, encoding='utf-8', timeout=600)
        self.assertEqual(out.returncode, 0, out.stderr)
        lines = out.stdout.splitlines()
        self.assertEqual(len(lines), len(codes))
        bad = []
        for code, line in zip(codes, lines):
            want = [errdb.code_line(code, 'ru', str(table), str(full)), errdb.code_line(code, 'en', str(table), str(full)),
                    errdb.code_line(code, None, str(table), str(full))]
            if line.split('\t') != want:
                bad.append((code, line, want))
        self.assertEqual(bad[:5], [])


class OneSourceTest(unittest.TestCase):
    def test_error_codes_md_names_every_record_with_the_same_numbers(self):
        doc = (REPO/'docs/ERROR_CODES.md').read_text(encoding='utf-8')
        links = re.findall(r'\[(VPN-[A-Z]+-\d{3})\]\(https://homensai\.github\.io/ERROR-DATABASE/errors/(VPN-[A-Z]+-\d{3})\) · '
                           r'Цифровой код / Numeric code (\d{3}-\d{3}-\d{3})', doc)
        by = {r['code']: r for r in rows()}
        for code, target, number in links:
            self.assertEqual(code, target)
            self.assertIn(code, by, code)
            self.assertEqual(by[code]['number'], number, code)
        self.assertEqual({c for c, _, _ in links}, set(by), 'every record of the package file is in docs/ERROR_CODES.md and back')

    def test_telegram_titles_are_the_titles_of_the_file(self):
        t = errdb.parse(TABLE.read_text(encoding='utf-8'))
        by = {r['code']: r for r in rows()}
        for alias, row in t['titles'].items():
            rec = by[errdb.lookup(alias, LTABLE)[0]]
            self.assertEqual(row['ru'], ' '.join(rec['title_ru'].split()), alias)
            self.assertEqual(row['en'], ' '.join(rec['title_en'].split()), alias)

    def test_the_package_build_refuses_a_stale_full_file(self):
        import build_ipk
        files = [(errdb_build.TABLE, errdb_build.build(), 0o644), (errdb_build.FULL, b'stale', 0o644)]
        with self.assertRaisesRegex(ValueError, 'PACKAGE-ERRDB-STALE'):
            build_ipk.check_error_table(files)
        files[1] = (errdb_build.FULL, errdb_build.build_full(), 0o644)
        build_ipk.check_error_table(files)


if __name__ == '__main__':
    print('ERRDB-SIZE errdb-full.txt %d bytes, errdb.txt %d bytes' % (FULL.stat().st_size, TABLE.stat().st_size))
    unittest.main()
