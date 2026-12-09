# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""The embedded error database (a12-32, owner 15.11.2026 «как в Rent, вшить»): build check, twins, Telegram, UI.

1) every code the product gives (catalogue docs/ERROR_CODES.md and the router-only codes of the inventory,
   errdb_router_codes.json) is in the database (aliases) and in the compact table of the package;
2) the numeric code of the table (errdb.py, lua/errdb.lua, ui/error_db.js) equals the database number;
3) the vendored files match errors.lock and the package build refuses a stale table or a changed file;
4) the code card of the page shows the numeric code (node render, test_errdb_ui.js).
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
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
import build_ipk  # noqa: E402
import telegram_report  # noqa: E402
import vendor_errors  # noqa: E402

TABLE = ROUTER/'files'/errdb_build.TABLE
LUA = shutil.which('lua5.1')
NODE = shutil.which('node')
TZ = 'CET-1CEST,M3.5.0,M10.5.0/3'
os.environ['TZ'] = TZ
time.tzset()
# Codes that the product gives but the database does not have yet (added by the database coordinator). Empty since a12-32:
# CHANNEL-CONGESTED-ON/-OFF are VPN-MON-070/071 (database commit 1ae1320a).
AWAITING_DATABASE = ()


def catalogue():
    # a12-70: a superseded code is a struck-out heading '## ~~CODE~~'
    # a12-98 E-28: a record without a former code is headed by its database code (checked by test_a1298_error_codes_doc.py)
    return [c.strip('~') for c in re.findall(r'^## (\S+)\s*$', (REPO/'docs/ERROR_CODES.md').read_text(encoding='utf-8'), re.M)
            if not re.fullmatch(r'VPN-[A-Z]+-\d{3}', c.strip('~'))]


def router_codes():
    return json.loads((TESTS/'errdb_router_codes.json').read_text(encoding='utf-8'))


def database_record(code, index):
    if code in index:
        return index[code]
    start = code[:-1] if code.endswith('*') else code
    families = sorted((a[:-1] for a in index if a.endswith('*') and start.startswith(a[:-1])), key=len)
    return index[families[-1]+'*'] if families else None


class BuildTest(unittest.TestCase):
    def test_the_shipped_table_is_built_from_the_locked_files(self):
        self.assertEqual(vendor_errors.check(), [])
        data = errdb_build.build()
        self.assertEqual(TABLE.read_bytes(), data, 'run python router/errdb_build.py')
        lock = vendor_errors.lock()
        self.assertIn(('v %s %s %s' % (lock['version'], lock['commit'], lock['files']['errors.VPN.json'])).encode(), data)

    def test_router_languages_only(self):
        text = TABLE.read_text(encoding='utf-8')
        self.assertNotRegex(text, '[іїєґ]', 'no Ukrainian texts in the router table')
        self.assertNotIn('Verzögerung', text, 'no German texts in the router table')
        # a12-65: 32 KiB was passed by the new own rows (32859 B); owner 18.11.2026: size limits never fail CI - a sanity bound
        # only (errdb.py / lua/errdb.lua / ui/error_db.js read the whole file, no cap); a12-97 E-24: + the RU/EN titles of every VPN-OWN
        # code (Telegram: code + numeric code + decoding for every own-VPN notice) = ~97 KiB -> the bound 160 KiB
        self.assertLess(len(TABLE.read_bytes()), 160*1024)

    def test_a_changed_vendored_file_stops_the_build(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            for name in os.listdir(vendor_errors.VENDOR):
                shutil.copyfile(vendor_errors.VENDOR/name, tmp/name)
            (tmp/'errors.VPN.json').write_bytes((tmp/'errors.VPN.json').read_bytes()+b' ')
            with self.assertRaisesRegex(ValueError, '^PACKAGE-ERRDB-LOCK: errors.VPN.json: SHA-256'):
                errdb_build.build(tmp)
            with mock.patch.object(errdb_build, 'VENDOR', tmp), self.assertRaisesRegex(ValueError, 'PACKAGE-ERRDB-LOCK'):
                build_ipk.selected_source_files()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_stale_table_stops_the_build(self):
        files = [(errdb_build.TABLE, b'old', 0o644)]
        with self.assertRaisesRegex(ValueError, '^PACKAGE-ERRDB-STALE'):
            build_ipk.check_error_table(files)
        with self.assertRaisesRegex(ValueError, '^PACKAGE-ERRDB-STALE'):
            build_ipk.check_error_table([])
        # a12-111: the whole database file ships too (test_errdb_search.py checks its own staleness)
        build_ipk.check_error_table([(errdb_build.TABLE, TABLE.read_bytes(), 0o644),
                                     (errdb_build.FULL, (ROUTER/'files'/errdb_build.FULL).read_bytes(), 0o644)])

    def test_the_table_ships_in_the_package(self):
        names = {name: payload for name, payload, _ in build_ipk.selected_source_files()}
        self.assertEqual(names[errdb_build.TABLE], TABLE.read_bytes())


class CoverageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = vendor_errors.by_alias()
        cls.path = str(TABLE)

    def codes(self):
        return sorted(set(catalogue()) | set(router_codes()))

    def test_every_product_code_is_in_the_database_and_in_the_table(self):
        self.assertGreater(len(catalogue()), 1000)
        self.assertGreater(len(router_codes()), 100)
        missing = [c for c in self.codes() if database_record(c, self.index) is None and c not in AWAITING_DATABASE]
        self.assertEqual(missing, [], 'add these codes to HomenSAI/ERROR-DATABASE first')
        unmapped = [c for c in self.codes() if errdb.lookup(c, self.path) is None and c not in AWAITING_DATABASE]
        self.assertEqual(unmapped, [])

    def test_router_only_codes_still_live_in_their_source(self):
        for code, where in router_codes().items():
            self.assertIn(code, (REPO/where).read_text(encoding='utf-8', errors='replace'), where)

    def test_the_congestion_lines_are_database_codes(self):
        self.assertEqual(errdb.lookup('CHANNEL-CONGESTED-ON', self.path), ('VPN-MON-070', '005-002-070'))
        self.assertEqual(errdb.lookup('CHANNEL-CONGESTED-OFF', self.path), ('VPN-MON-071', '005-002-071'))

    def test_numeric_code_equals_the_database(self):
        for code in self.codes():
            record = database_record(code, self.index)
            self.assertEqual(errdb.lookup(code, self.path), (record['code'], record['number']), code)

    def test_families_and_unknown_codes(self):
        family = errdb.lookup('PAIR-*', self.path)
        self.assertEqual(family, (self.index['PAIR-*']['code'], self.index['PAIR-*']['number']))
        self.assertEqual(errdb.lookup('PAIR-SOMETHING-NEW', self.path), family)
        self.assertIsNone(errdb.lookup('NOT-A-CODE', self.path))
        self.assertIsNone(errdb.lookup('', self.path))
        self.assertIsNone(errdb.lookup('WAN-001', '/nonexistent/errdb.txt'))
        # SYSTEM-001 is split in the database; the product's catalogue meaning is VPN-INST-163 (VPN-MON-069 has no alias)
        self.assertEqual(errdb.lookup('SYSTEM-001', self.path), ('VPN-INST-163', '005-003-163'))

    def test_labels(self):
        # a12-54 (owner 18.11.2026): the line is 'DATABASE-CODE (numeric) FORMER-CODE — text'; label is the same function
        self.assertEqual(errdb.label('WAN-001', 'ru', self.path), 'VPN-MON-051 (005-002-051) WAN-001 — У роутера нет интернета')
        self.assertEqual(errdb.label('WAN-001', 'en', self.path), 'VPN-MON-051 (005-002-051) WAN-001 — The router has no Internet')
        self.assertEqual(errdb.label('WAN-001', None, self.path), errdb.label('WAN-001', 'en', self.path))
        number = self.index['COMMITTED']['number']
        self.assertEqual(errdb.label('COMMITTED', 'ru', self.path), '%s (%s) COMMITTED' % (self.index['COMMITTED']['code'], number))
        self.assertEqual(errdb.label('NOT-A-CODE', 'ru', self.path), 'NOT-A-CODE')

    def test_code_line_shared_cases(self):
        # a12-54: the shared cases (known with a title, known without, unknown; RU, EN, no language); the Lua twin below
        for case in json.loads((TESTS/'code_line_cases.json').read_text(encoding='utf-8')):
            lang = None if case['lang'] == '-' else case['lang']
            self.assertEqual(errdb.code_line(case['code'], lang, str(TABLE)), case['line'], case)

    def test_code_line_never_raises(self):
        for bad in (None, 5, '', [], {}, b'x'):
            self.assertEqual(errdb.code_line(bad, 'ru', self.path), bad)
        self.assertEqual(errdb.code_line('WAN-001', 'ru', '/nonexistent/errdb.txt'), 'WAN-001')

    @unittest.skipUnless(LUA, 'lua5.1 is not installed')
    def test_lua_code_line_gives_the_shared_cases(self):
        cases = json.loads((TESTS/'code_line_cases.json').read_text(encoding='utf-8'))
        stdin = ''.join('%s\t%s\n' % (c['code'], c['lang']) for c in cases)
        out = subprocess.run([LUA, str(TESTS/'lua/errdb_fixture.lua'), str(TABLE), 'code_lines'], input=stdin,
                             capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.splitlines(), [c['line'] for c in cases])

    @unittest.skipUnless(LUA, 'lua5.1 is not installed')
    def test_lua_twin_gives_the_same_codes_and_labels(self):
        codes = self.codes()+['PAIR-SOMETHING-NEW', 'NOT-A-CODE']
        # a12-111: lua/errdb.lua reads the table file per answer (nothing kept); ~1800 distinct codes = ~1800 passes, read from a
        # local copy (a bind-mounted checkout of Docker Desktop makes every pass slow; the router reads from its own flash)
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(tmp), True)
        local = str(tmp/'errdb.txt')
        shutil.copyfile(self.path, local)
        out = subprocess.run([LUA, str(TESTS/'lua/errdb_fixture.lua'), local, 'labels'], input='\n'.join(codes)+'\n',
                             capture_output=True, text=True, encoding='utf-8', timeout=300)
        self.assertEqual(out.returncode, 0, out.stderr)
        rows = [line.split('\t') for line in out.stdout.splitlines()]
        self.assertEqual(len(rows), len(codes))
        for code, row in zip(codes, rows):
            found = errdb.lookup(code, self.path) or ('-', '-')
            self.assertEqual(row, [code, found[0], found[1], errdb.label(code, 'ru', self.path), errdb.label(code, 'en', self.path)])


def superseded_records():
    body = json.loads((REPO/'vendor/errors/errors.VPN.json').read_text(encoding='utf-8'))
    return body['codes'], [c for c in body['codes'] if c.get('status') == 'superseded']


class SupersededTest(unittest.TestCase):
    """a12-70 (owner 22.11.2026): a code whose meaning the research showed wrong is never deleted, it is marked
    superseded (status, superseded_by, superseded_reason ru/en/uk/de, superseded_since); no execution path gives it."""

    def test_every_superseded_code_has_a_live_replacement_and_a_reason(self):
        codes, sup = superseded_records()
        self.assertTrue(sup)
        by_code = {c['code']: c for c in codes}
        for rec in sup:
            target = by_code.get(rec.get('superseded_by'))
            self.assertIsNotNone(target, rec['code'])
            self.assertNotEqual(target.get('status'), 'superseded', rec['code'])
            self.assertTrue(target.get('aliases'), rec['code'])
            for lang in ('ru', 'en', 'uk', 'de'):
                self.assertTrue(rec['superseded_reason'].get(lang), (rec['code'], lang))
            self.assertTrue(rec.get('superseded_since'), rec['code'])

    def test_the_table_and_the_readers_give_the_replacement(self):
        _, sup = superseded_records()
        by_code = {c['code']: c for c in _}
        for rec in sup:
            former, target = rec['aliases'][0], by_code[rec['superseded_by']]
            row = errdb.superseded(former, str(TABLE))
            self.assertEqual(row['by'], target['aliases'][0])
            self.assertEqual(row['by_db'], (target['code'], target['number']))
            self.assertEqual(row['reason']['en'], ' '.join(rec['superseded_reason']['en'].split()))
            self.assertEqual(errdb.lookup(former, str(TABLE)), (rec['code'], rec['number']), 'the old code still resolves')
        self.assertIsNone(errdb.superseded('WAN-001', str(TABLE)))
        self.assertIsNone(errdb.superseded('', str(TABLE)))
        self.assertIsNone(errdb.superseded('NOT-A-CODE', '/nonexistent/errdb.txt'))

    def test_a_family_alias_is_never_the_superseded_key(self):
        # a12-70 (Nano b48aa0aa/d993c312 X1): the readers match the 's' key exactly, so 'X-*' as aliases[0] stops the build
        body = json.loads((vendor_errors.VENDOR/'errors.VPN.json').read_text(encoding='utf-8'))
        codes = body['codes']
        family = next(c for c in codes if c.get('aliases') and c['aliases'][0].endswith('*') and c.get('status') != 'superseded')
        exact = next(c for c in codes if c.get('aliases') and not c['aliases'][0].endswith('*') and c.get('status') != 'superseded')
        reason = {'ru': 'x', 'en': 'x'}
        real = errdb_build._vendor_module()
        fake = mock.Mock(check=lambda path: [], lock=real.lock)
        for former, target in ((family, exact), (exact, family)):
            changed = json.loads(json.dumps(body))
            for c in changed['codes']:
                if c['code'] == former['code']:
                    c.update(status='superseded', superseded_by=target['code'], superseded_reason=reason)
            tmp = Path(tempfile.mkdtemp())
            try:
                for name in os.listdir(vendor_errors.VENDOR):
                    shutil.copyfile(vendor_errors.VENDOR/name, tmp/name)
                (tmp/'errors.VPN.json').write_text(json.dumps(changed), encoding='utf-8')
                with mock.patch.object(errdb_build, '_vendor_module', lambda: fake),                         mock.patch.object(fake, 'lock', lambda path: real.lock(vendor_errors.VENDOR)):
                    with self.assertRaisesRegex(ValueError, '^ERRDB-SUPERSEDED-FAMILY ' + former['code']):
                        errdb_build.build(tmp)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

    def test_the_catalogue_shows_the_code_struck_out_with_the_replacement(self):
        _, sup = superseded_records()
        text = (REPO/'docs/ERROR_CODES.md').read_text(encoding='utf-8')
        for rec in sup:
            self.assertIn('## ~~%s~~' % rec['aliases'][0], text)
            self.assertIn('Код недействителен, заменён на [%s]' % rec['superseded_by'], text)

    @unittest.skipUnless(LUA, 'lua5.1 is not installed')
    def test_lua_twin_gives_the_replacement(self):
        _, sup = superseded_records()
        code = sup[0]['aliases'][0]
        prog = ("package.path='%s/?.lua;'..package.path;local e=require('errdb');e.TABLE='%s';local s=e.superseded(%r);"
                r"io.write(s.by,'\t',s.by_db,'\t',s.by_number,'\t',s.reason.en,'\n');io.write(tostring(e.superseded('WAN-001')))"
                % (LIB/'lua', TABLE, code))
        out = subprocess.run([LUA, '-e', prog], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        py = errdb.superseded(code, str(TABLE))
        self.assertEqual(out.stdout.splitlines(), ['%s\t%s\t%s\t%s' % (py['by'], py['by_db'][0], py['by_db'][1], py['reason']['en']), 'nil'])

    def test_no_execution_path_gives_a_superseded_code(self):
        _, sup = superseded_records()
        aliases = [a for rec in sup for a in rec.get('aliases', [])]
        found = []
        for path in sorted(list(LIB.rglob('*.py'))+list(LIB.rglob('*.lua'))):
            for number, line in enumerate(path.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
                if 'LEGACY' in line or line.lstrip().startswith(('#', '--')):
                    continue
                for alias in aliases:
                    if re.search(r'(?<![A-Z0-9-])%s(?![A-Z0-9-])' % re.escape(alias), line):
                        found.append('%s:%d %s' % (path.relative_to(REPO).as_posix(), number, alias))
        self.assertEqual(found, [], 'a superseded code must not be given (a line that only reads old files is marked LEGACY)')

    def test_no_script_or_page_gives_a_superseded_code(self):
        """a12-70 codes audit: the shell scripts of the package and the page sources never carry a superseded code as a
        quoted literal either (the catalogue rows and Help texts that explain the old code are not execution paths)."""
        _, sup = superseded_records()
        aliases = [a for rec in sup for a in rec.get('aliases', [])]
        paths = script_and_page_paths()
        self.assertTrue(paths)
        found = []
        for path in paths:
            for number, line in enumerate(path.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
                for alias in aliases:
                    if re.search(r'[\'"]%s[\'"]' % re.escape(alias), line) and not catalogue_row(line, alias):
                        found.append('%s:%d %s' % (path.relative_to(REPO).as_posix(), number, alias))
        self.assertEqual(found, [], 'an emitted superseded code (an event, a log line, an RPC answer); a catalogue row is data')

    def test_codex_l3_the_scan_covers_the_rpcd_dispatcher_and_the_page_fragments(self):
        """Codex L3 (review 22.11): the path set is not chosen by extension alone - the rpcd sh dispatcher has no extension
        and the page fragments router/*.inc.js lie outside router/ui; both are in the scan by name."""
        rel = {p.relative_to(ROUTER).as_posix() for p in script_and_page_paths()}
        for need in ('files/usr/libexec/rpcd/homensai-vpn', 'files/etc/init.d/homensai-vpn', 'error_rows_extra.inc.js',
                     'help_panel.inc.js', 'error_table.inc.js'):
            self.assertIn(need, rel)

    def test_codex_l3_catalogue_rows_are_told_apart_from_emitted_codes(self):
        self.assertTrue(catalogue_row(' ["SERVER-DEAD", "switch", "The server is considered dead", "x"],', 'SERVER-DEAD'))
        self.assertFalse(catalogue_row('    code="SERVER-DEAD"', 'SERVER-DEAD'))
        self.assertFalse(catalogue_row("  emit({code:'SERVER-DEAD'})", 'SERVER-DEAD'))
        self.assertFalse(catalogue_row(' json_add_string code "SERVER-DEAD"', 'SERVER-DEAD'))
        self.assertFalse(catalogue_row(' ["SERVER-DEAD"]', 'SERVER-DEAD'), 'a bare list of codes is no catalogue row')
        rows = [line for line in (ROUTER/'error_rows_extra.inc.js').read_text(encoding='utf-8').splitlines()
                if catalogue_row(line, 'SERVER-DEAD')]
        self.assertEqual(len(rows), 1, 'the catalogue keeps the old code (superseded, never deleted) as one data row')


def script_and_page_paths():
    """Codex L3: the shell scripts of the package (*.sh and every extensionless file with a #! line: the rpcd dispatcher,
    init.d, hotplug.d, sbin), the page sources (router/ui/**/*.js) and the page fragments router/*.inc.js."""
    out = set((ROUTER/'files').rglob('*.sh'))
    out.update(p for p in (ROUTER/'files').rglob('*') if p.is_file() and not p.suffix and p.read_bytes()[:2] == b'#!')
    out.update((ROUTER/'ui').rglob('*.js'))
    out.update(ROUTER.glob('*.inc.js'))
    return sorted(out)


def catalogue_row(line, alias):
    """Codex L3: True for a row of the error catalogue (data: ["CODE", "category", "title", ...]), never for an emitted
    code (an event, a log line, an RPC answer)."""
    return re.match(r'\s*\[\s*"%s"\s*,\s*"[a-z-]+"\s*,' % re.escape(alias), line) is not None


AUDIT_A1270_NEW = ('VPN-SRV-070', 'VPN-PAIR-399', 'VPN-PAIR-400', 'VPN-MON-080')             # codes audit 22.11.2026 (private/fix-a1270/A70-CODES-AUDIT.ru.md)
AUDIT_A1270_SUPERSEDED = {'VPN-SRV-057': 'VPN-SRV-070'}


class CodesAuditA1270Test(unittest.TestCase):
    """a12-70 codes audit (owner 22.11.2026: the existing database is the single source; a wrong code is never deleted)."""

    def setUp(self):
        codes, _ = superseded_records()
        self.by_code = {c['code']: c for c in codes}
        self.codes = codes

    def test_every_code_has_a_numeric_code_and_a_ru_en_decoding(self):
        bad = []
        for rec in self.codes:
            num = rec['code'].split('-')[2]
            if not re.fullmatch(r'005-[0-9]{3}-%s' % num, rec.get('number', '')):
                bad.append((rec['code'], 'number'))
            for field in ('title', 'cause', 'action'):
                for lang in ('ru', 'en'):
                    if not str((rec.get(field) or {}).get(lang, '')).strip():
                        bad.append((rec['code'], field, lang))
            if rec.get('level') not in ('info', 'warn', 'error', 'alarm'):  # the database schema (ARCHITECTURE §4)
                bad.append((rec['code'], 'level'))
        self.assertEqual(bad, [])

    def test_the_new_codes_are_live_in_the_table_and_have_a_telegram_title(self):
        for code in AUDIT_A1270_NEW:
            rec = self.by_code[code]
            self.assertNotEqual(rec.get('status'), 'superseded', code)
            alias = rec['aliases'][0]
            self.assertEqual(errdb.lookup(alias, str(TABLE)), (code, rec['number']))
            self.assertIn('t %s %s|%s' % (alias, rec['title']['ru'], rec['title']['en']), TABLE.read_text(encoding='utf-8'))
            self.assertIn('## %s' % alias, (REPO/'docs/ERROR_CODES.md').read_text(encoding='utf-8'))

    def test_the_superseded_codes_point_to_their_replacement_with_the_reason(self):
        for old, new in AUDIT_A1270_SUPERSEDED.items():
            rec = self.by_code[old]
            self.assertEqual((rec.get('status'), rec.get('superseded_by'), rec.get('superseded_since')),
                             ('superseded', new, '2.1.0-alpha12-70'))
            self.assertTrue(rec['superseded_reason']['ru'].startswith('Распознано неверно'))
            self.assertTrue(rec['superseded_reason']['en'].startswith('Recognized wrongly'))
            self.assertEqual(errdb.superseded(rec['aliases'][0], str(TABLE))['by_db'], (new, self.by_code[new]['number']))

    def test_the_dead_server_verdict_gives_the_replacement_and_a_neighbour_is_no_evidence(self):
        import server_health as H
        self.assertEqual(H.DEAD, self.by_code['VPN-SRV-070']['aliases'][0])
        self.assertEqual(H.CODES[H.DEAD][:2], ('VPN-SRV-070', '005-010-070'))
        self.assertIsNone(H.probe_effect('wireguard', 'neighbour'))
        self.assertNotIn(H.HOST_SHARED, H.RECORDED)
        self.assertIn(H.HOST_SHARED, H.EVIDENCE, 'old files with this evidence still load')
        for code, (vpn, number, ru, en) in H.CODES.items():
            rec = self.by_code[vpn]
            self.assertEqual((number, ru, en), (rec['number'], rec['title']['ru'], rec['title']['en']), code)


NOW = 1763200000


def status():
    return {'events': [{'time': NOW-120, 'role': 'source', 'profile': 'wg', 'code': 'VPN-003'}],
            'native_failover': {'state': 'OBSERVING', 'alarm': 'SWITCH-002'},
            'native_history': {'events': [{'time': NOW-60, 'state': 'COMMITTED', 'codes': ['WAN-001', 'COMMITTED', 'NOT-A-CODE']}]}}


class TelegramTest(unittest.TestCase):
    def report(self, lang):
        with mock.patch.object(errdb, 'TABLE', str(TABLE)):
            return telegram_report.format_report(status(), 60, NOW, ['events', 'controller_events'], lang)

    def test_codes_have_meaning_and_numeric_code(self):
        index = vendor_errors.by_alias()
        ru = self.report('ru')
        self.assertIn('VPN-MON-051 (005-002-051) WAN-001 — У роутера нет интернета, %s (%s) COMMITTED, NOT-A-CODE'
                      % (index['COMMITTED']['code'], index['COMMITTED']['number']), ru)
        self.assertIn('VPN-MON-047 (005-002-047) VPN-003 — Часть защищённых соединений не проходит', ru)
        self.assertIn('ALARM: VPN-PAIR-222 (005-001-222) SWITCH-002 — ', ru)
        en = self.report('en')
        self.assertIn('VPN-MON-051 (005-002-051) WAN-001 — The router has no Internet', en)
        self.assertEqual(self.report(None), en)

    def test_without_the_table_codes_stay_bare(self):
        with mock.patch.object(errdb, 'TABLE', '/nonexistent/errdb.txt'):
            text = telegram_report.format_report(status(), 60, NOW, ['events', 'controller_events'], 'ru')
        self.assertIn('WAN-001, COMMITTED, NOT-A-CODE', text)

    def test_the_length_limit_is_kept(self):
        many = status()
        many['native_history']['events'] = [{'time': NOW-60, 'state': 'COMMITTED', 'codes': ['WAN-001']*60}]*10
        with mock.patch.object(errdb, 'TABLE', str(TABLE)):
            text = telegram_report.format_report(many, 60, NOW, ['controller_events'], 'ru')
        self.assertLessEqual(len(text), 4000)

    def full_report(self, lang):
        with mock.patch.object(errdb, 'TABLE', str(TABLE)), mock.patch.object(errdb, 'FULL', str(ROUTER/'files'/errdb_build.FULL)):
            return telegram_report.format_report(status(), 60, NOW, ['events', 'controller_events'], lang)

    def test_a_code_without_a_table_title_takes_the_title_of_its_record(self):
        # a12-111 errdb-final (owner rule 18.11: every Telegram notice = code + numeric code + plain decoding): COMMITTED has no 't' row
        # in errdb.txt; with the whole database file of the package it is told with the title of its record (errdb.record)
        rec = vendor_errors.by_alias()['COMMITTED']
        for lang in ('ru', 'en'):
            want = '%s (%s) COMMITTED — %s' % (rec['code'], rec['number'], ' '.join(rec['title'][lang].split()))
            self.assertIn(want, self.full_report(lang), lang)
            self.assertNotIn(want, self.report(lang), 'no database file: the line ends after the former code (as before)')
        self.assertIn('VPN-MON-051 (005-002-051) WAN-001 — У роутера нет интернета', self.full_report('ru'), 'a table title stays first')
        self.assertIn(', NOT-A-CODE', self.full_report('ru'), 'an unknown code stays bare')

    @unittest.skipUnless(LUA, 'lua5.1 is not installed')
    def test_lua_twin_takes_the_same_record_titles(self):
        env = dict(os.environ, HOMENSAI_TEST_NOW=str(NOW), TZ=TZ, HOMENSAI_TEST_ERRDB_FULL=str(ROUTER/'files'/errdb_build.FULL))
        for lang in ('ru', 'en', None):
            out = subprocess.run([LUA, str(TESTS/'lua/errdb_fixture.lua'), str(TABLE), 'report', lang or '-'],
                                 input=json.dumps(status()), capture_output=True, text=True, encoding='utf-8', timeout=120, env=env)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertEqual(out.stdout, self.full_report(lang), lang)

    @unittest.skipUnless(LUA, 'lua5.1 is not installed')
    def test_lua_twin_writes_the_same_report(self):
        for lang in ('ru', 'en', None):
            out = subprocess.run([LUA, str(TESTS/'lua/errdb_fixture.lua'), str(TABLE), 'report', lang or '-'],
                                 input=json.dumps(status()), capture_output=True, text=True, encoding='utf-8', timeout=60,
                                 env=dict(os.environ, HOMENSAI_TEST_NOW=str(NOW), TZ=TZ))
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertEqual(out.stdout, self.report(lang), lang)


@unittest.skipUnless(NODE, 'node is not installed')
class UiTest(unittest.TestCase):
    def test_code_card_shows_the_numeric_code(self):
        out = subprocess.run([NODE, str(TESTS/'test_errdb_ui.js')], capture_output=True, text=True, encoding='utf-8', timeout=120,
                             cwd=str(REPO))
        self.assertEqual(out.returncode, 0, out.stdout+out.stderr)
        self.assertIn('ERRDB-UI-OK', out.stdout)


if __name__ == '__main__':
    unittest.main()
