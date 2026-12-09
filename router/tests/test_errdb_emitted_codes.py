# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""a12-107 (errors database audit, owner 29.11.2026): a code that the sources EMIT must be in the database.

1) every `VPN-AAA-NNN` literal of the sources (router/files/usr, etc, router/ui, router/*.inc.js, the package hooks) is a database record;
2) every own VPN key (`OWN-...`: C('OWN-X'), code('OWN-X'), any quoted «OWN-X») of the sources is a row of ov_codes (the module table) and
   so a database record (errdb_own.py writes the table into vendor/errors; test_ov_core checks the Py/Lua twins);
3) every row of ov_codes is emitted or at least named in the sources (by key or by VPN-OWN-NNN); the rows below are defined but not emitted
   yet: kept (a code is never deleted), listed here so that a NEW row nobody emits fails the test;
4) the numeric code of every record is 005-<area number>-<NNN> of its own area (no conflict, no duplicate);
5) RU and EN of the title / cause / action are never empty and the RU text has Cyrillic;
6) the Py and Lua twins of the module table are the same rows (when lua5.1 is installed)."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest

ROUTER = Path(__file__).resolve().parent.parent
REPO = ROUTER.parent
sys.path.insert(0, str(ROUTER/'files/usr/lib/homensai-ov/py'))
import ov_codes  # noqa: E402

DB = json.loads((REPO/'vendor/errors/errors.VPN.json').read_text(encoding='utf-8'))
CODES = {c['code']: c for c in DB['codes']}
# defined in the module table, not named by any source yet (a12-107 audit): VPN-OWN-018 (a device/set/rule name refused). VPN-OWN-031
# (another private key: a comment in ov_plan.py only) is named, so it is not listed
DEFINED_NOT_EMITTED = {'OWN-NAME-BAD'}
SKIP = ('__pycache__', 'tests')


def sources():
    out = []
    for root in ('files/usr', 'files/etc', 'ui', 'ownvpn'):
        for p in (ROUTER/root).rglob('*'):
            if p.is_file() and not any(s in p.parts for s in SKIP) and p.suffix in ('.py', '.lua', '.js', '.sh', '', '.init'):
                out.append(p)
    out += sorted(ROUTER.glob('*.inc.js')) + [ROUTER/'package-hooks.mk', ROUTER/'package_hooks.py']
    return [p for p in out if p.name not in ('errdb_own.py',) and p.stat().st_size < 3000000]


class EmittedCodesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = {p: p.read_text(encoding='utf-8', errors='replace') for p in sources()}

    def test_every_vpn_code_literal_is_a_database_record(self):
        bad = sorted({'%s %s' % (m, p.relative_to(ROUTER).as_posix()) for p, t in self.text.items()
                      for m in set(re.findall(r'\bVPN-[A-Z]+-\d{3}\b', t)) if m not in CODES})
        self.assertEqual(bad, [], 'a code is emitted but the database has no record: add it (router/ownvpn/errdb_own.py / ERROR-DATABASE)')

    def test_every_own_key_is_a_module_row(self):
        bad = []
        for p, t in self.text.items():
            if p.name in ('ov_codes.py', 'ov_codes.lua', 'ownvpn_data.js'):
                continue
            for key in set(re.findall(r"""(?:\bC|\bcode)\(\s*['"](OWN-[A-Z0-9-]+)['"]""", t)):
                if key not in ov_codes.BY_KEY:
                    bad.append('%s %s' % (key, p.name))
        self.assertEqual(bad, [], 'an own VPN key is used but ov_codes has no row for it')

    def test_every_module_row_is_emitted_or_listed(self):
        ref = set()
        for p, t in self.text.items():
            if p.name in ('ov_codes.py', 'ov_codes.lua', 'ownvpn_data.js'):
                continue
            ref |= set(re.findall(r'\bOWN-[A-Z0-9-]+', t)) | set(re.findall(r'\bVPN-OWN-\d{3}\b', t))
        silent = {r[1] for r in ov_codes.ROWS if r[1] not in ref and r[0] not in ref}
        self.assertEqual(sorted(silent - DEFINED_NOT_EMITTED), [], 'a new row nobody emits: emit it or list it in DEFINED_NOT_EMITTED')
        self.assertEqual(sorted(DEFINED_NOT_EMITTED - silent), [], 'listed as not emitted but it is: drop it from DEFINED_NOT_EMITTED')

    def test_numeric_codes_are_consistent_and_unique(self):
        areas = DB['namespaces']['VPN']['area_numbers']
        seen = {}
        for code, rec in CODES.items():
            _, area, n = code.split('-')
            self.assertEqual(rec['number'], '005-%s-%s' % (areas[area], n), code)
            self.assertNotIn(rec['number'], seen, code)
            seen[rec['number']] = code
        aliases = [a for r in CODES.values() for a in r.get('aliases', [])]
        self.assertEqual(sorted(a for a in set(aliases) if aliases.count(a) > 1), [], 'one alias on two records')

    def test_ru_en_texts_are_present(self):
        bad = []
        for code, rec in CODES.items():
            for f in ('title', 'cause', 'action'):
                for lang in ('ru', 'en'):
                    if not str(rec[f].get(lang, '')).strip():
                        bad.append((code, f, lang))
            if not re.search('[а-яА-Я]', rec['title']['ru'] + rec['cause']['ru']):
                bad.append((code, 'ru-not-russian'))
            if re.search(r'=(true|false)\b', rec['title']['ru'] + rec['title']['en']):
                bad.append((code, 'raw title'))
        self.assertEqual(bad, [])

    def test_own_texts_say_plain_words_not_boolean_dumps(self):
        bad = [c for c, r in ov_codes.CODES.items() if re.search(r'=(true|false)\b', r['ru'] + r['en'])]
        self.assertEqual(bad, [], 'write «ok: да / yes» in the decoding, not «ok=true»')

    @unittest.skipUnless(shutil.which('lua5.1'), 'lua5.1 is not installed')
    def test_py_and_lua_module_tables_are_the_same_rows(self):
        lua = 'local m=dofile("%s") for _,r in ipairs(m.ROWS) do print(table.concat(r,"\\t")) end' % \
              (ROUTER/'files/usr/lib/homensai-ov/lua/ov_codes.lua').as_posix()
        out = subprocess.run(['lua5.1', '-e', lua], capture_output=True, text=True, check=True).stdout
        rows = [tuple(line.split('\t')) for line in out.split('\n') if line]
        self.assertEqual(rows, [tuple(r) for r in ov_codes.ROWS])


if __name__ == '__main__':
    unittest.main()
