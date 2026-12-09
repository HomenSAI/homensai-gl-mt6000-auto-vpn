# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""a12-111 errors database audit (owner 01.12.2026 «ничего не пересекалось, лишнего не было и ничего не было потеряно»).

Complements test_errdb_emitted_codes (emitted literals / own keys -> database) and test_errdb (former codes of the router -> table):
1) no number twice and no key twice: the module table (ov_codes Py), the database (vendor errors.VPN.json), the package table
   (errdb.txt 'a' rows), the page table (ui/ownvpn_data.js OV_CODES) - and the four agree on number / numeric code;
2) a number never changes its meaning: errdb_number_history.json pins the first alias of every record of the released catalogue
   (a record is never deleted, its alias never changes) and the pairings that stood on a number only for a moment in a branch
   (they must never come back on that number) and the transient numbers that are never reused;
3) every record has the code, the numeric code 005-<area>-NNN, the RU/EN decoding (title, cause, action), the help link
   errors/<code>; a superseded record names an existing replacement with the RU/EN reason; a retired one has the RU/EN reason;
4) a module row whose decoding says «Недействителен, заменён на ...» is a superseded record of the database (VPN-OWN-112 was not);
5) two active records never share a title (VPN-OWN-370 / 460 were both «Возврат в GL»);
6) docs/ERROR_CODES.md links every record with its own numeric code;
7) errdb.txt is the table errdb_build builds from the pinned database (a code added without a rebuild is lost on the router).
Regenerate the history pin only when records are ADDED: python router/tests/test_errdb_audit111.py --pin (it refuses a changed alias)."""
import json
from pathlib import Path
import re
import sys
import unittest

ROUTER = Path(__file__).resolve().parent.parent
REPO = ROUTER.parent
sys.path.insert(0, str(ROUTER/'files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(ROUTER))
import ov_codes  # noqa: E402

DB = json.loads((REPO/'vendor/errors/errors.VPN.json').read_text(encoding='utf-8'))
CODES = {c['code']: c for c in DB['codes']}
AREAS = DB['namespaces']['VPN']['area_numbers']
HISTORY = ROUTER/'tests/errdb_number_history.json'
TABLE = ROUTER/'files/www/luci-static/resources/homensai-vpn/errdb.txt'


def _ov_page_codes():
    text = (ROUTER/'ui/ownvpn_data.js').read_text(encoding='utf-8')
    m = re.search(r'^var OV_CODES=(\{.*?\});$', text, re.M)
    if m is None:
        raise AssertionError('ui/ownvpn_data.js has no one-line «var OV_CODES={...};» (router/ownvpn/ui_build.py format changed?)')
    return json.loads(m.group(1))


class NoOverlapTest(unittest.TestCase):
    def test_module_table_has_no_number_or_key_twice(self):
        codes = [r[0] for r in ov_codes.ROWS]
        keys = [r[1] for r in ov_codes.ROWS]
        self.assertEqual(sorted(c for c in set(codes) if codes.count(c) > 1), [], 'one VPN-OWN number on two rows')
        self.assertEqual(sorted(k for k in set(keys) if keys.count(k) > 1), [], 'one OWN key on two numbers')

    def test_database_has_no_code_number_or_alias_twice(self):
        codes = [c['code'] for c in DB['codes']]
        nums = [c['number'] for c in DB['codes']]
        aliases = [a for c in DB['codes'] for a in c.get('aliases', [])]
        for name, seq in (('code', codes), ('number', nums), ('alias', aliases)):
            self.assertEqual(sorted(x for x in set(seq) if seq.count(x) > 1), [], 'database: one %s twice' % name)

    def test_module_table_database_and_page_agree(self):
        page = _ov_page_codes()
        own = {c: r for c, r in CODES.items() if c.startswith('VPN-OWN-')}
        self.assertEqual(sorted(own), sorted(ov_codes.CODES), 'VPN-OWN rows of ov_codes and of the database differ')
        self.assertEqual(sorted(page), sorted(ov_codes.CODES), 'ui/ownvpn_data.js is stale: python router/ownvpn/ui_build.py')
        bad = [c for c, r in ov_codes.CODES.items() if own[c]['aliases'] != [r['key']] or own[c]['number'] != r['number']
               or page[c][0] != r['number']]
        self.assertEqual(bad, [], 'number / key of a module row differs between ov_codes, the database and the page table')

    def test_package_table_lists_every_alias_once_under_its_number(self):
        seen = {}
        for line in TABLE.read_text(encoding='utf-8').split('\n'):
            if not line.startswith('a '):
                continue
            _, area, num, entries = (line.split(' ', 3) + [''])[:4]
            self.assertEqual(num, AREAS.get(area), 'errdb.txt: area %s carries number %s, the database says %s' % (area, num, AREAS.get(area)))
            for i, entry in enumerate(entries.split('|'), 1):
                for alias in filter(None, entry.split(',')):
                    self.assertNotIn(alias, seen, 'errdb.txt: %s under %s and VPN-%s-%03d' % (alias, seen.get(alias), area, i))
                    seen[alias] = 'VPN-%s-%03d' % (area, i)
        want = {a: c for c, r in CODES.items() for a in r.get('aliases', [])}
        self.assertEqual({a: c for a, c in seen.items() if want.get(a) != c}, {}, 'errdb.txt maps an alias to another record')
        self.assertEqual(sorted(set(want) - set(seen)), [], 'a database alias is missing in errdb.txt (lost on the router)')


class NumberHistoryTest(unittest.TestCase):
    """A number never changes its meaning and a record is never deleted (owner rule 22.11.2026)."""

    @classmethod
    def setUpClass(cls):
        cls.hist = json.loads(HISTORY.read_text(encoding='utf-8'))

    def test_every_pinned_record_is_still_there_with_its_alias(self):
        lost = [c for c in self.hist['records'] if c not in CODES]
        self.assertEqual(lost, [], 'a record of the released catalogue was deleted: mark it superseded/retired instead')
        moved = ['%s: %s -> %s' % (c, a, (CODES[c].get('aliases') or [''])[0]) for c, a in self.hist['records'].items()
                 if c in CODES and (CODES[c].get('aliases') or [''])[0] != a]
        self.assertEqual(moved, [], 'a number changed its meaning (first alias): take a NEW number, mark the old one superseded')

    def test_transient_pairings_never_come_back(self):
        back = ['%s %s' % (c, k) for c, keys in self.hist['never_on_number'].items() for k in keys
                if c in CODES and k in CODES[c].get('aliases', [])]
        self.assertEqual(back, [], 'a key that stood on this number only in a branch came back on it (old journals mis-resolve)')

    def test_retired_transient_numbers_are_never_reused(self):
        reused = [c for c in self.hist['never_reuse'] if c in CODES]
        self.assertEqual(reused, [], 'a transient number of an old branch was reused: reserve a new one (scripts/reserve_codes.py)')


class CompletenessTest(unittest.TestCase):
    def test_every_record_has_numeric_code_decoding_and_link(self):
        bad = []
        for code, r in CODES.items():
            ns, area, n = code.split('-')
            if r.get('number') != '005-%s-%s' % (AREAS.get(area, '???'), n):
                bad.append((code, 'numeric'))
            for f in ('title', 'cause', 'action'):
                for lang in ('ru', 'en'):
                    if not str((r.get(f) or {}).get(lang, '')).strip():
                        bad.append((code, '%s.%s' % (f, lang)))
            if r.get('help') != 'errors/' + code:
                bad.append((code, 'help link'))
            if not r.get('aliases') and r.get('status') not in ('retired', 'superseded'):
                bad.append((code, 'no key (alias) on an active record'))
            st = r.get('status')
            if st == 'superseded':
                reason = r.get('superseded_reason') or {}
                if r.get('superseded_by') not in CODES or not reason.get('ru') or not reason.get('en') or not r.get('superseded_since'):
                    bad.append((code, 'superseded without replacement / reason / since'))
                elif CODES[r['superseded_by']].get('status') in ('superseded', 'retired'):
                    bad.append((code, 'the replacement is not an active record (no chains)'))
            elif st == 'retired':
                reason = r.get('retired_reason') or {}
                if not reason.get('ru') or not reason.get('en'):
                    bad.append((code, 'retired without reason'))
            elif st is not None:
                bad.append((code, 'unknown status ' + str(st)))
        self.assertEqual(bad, [])

    def test_module_rows_said_invalid_are_superseded_records(self):
        said = [c for c, r in ov_codes.CODES.items() if r['ru'].startswith('Недействителен') or r['en'].startswith('Invalid, replaced')]
        self.assertEqual([c for c in said if CODES[c].get('status') != 'superseded'], [],
                         'the decoding says «недействителен, заменён на X» but the record is active: errdb_own.SUPERSEDED')
        self.assertEqual([c for c, r in CODES.items() if c.startswith('VPN-OWN-') and r.get('status') == 'superseded' and c not in said],
                         [], 'a superseded own record whose module row does not say «Недействителен, заменён на ...»')

    def test_two_active_records_never_share_a_title(self):
        for lang in ('ru', 'en'):
            seen = {}
            dup = []
            for code, r in CODES.items():
                if r.get('status') == 'superseded':
                    continue
                t = ' '.join(r['title'][lang].lower().split()).rstrip('.')
                if t in seen:
                    dup.append((seen[t], code, t))
                seen.setdefault(t, code)
            self.assertEqual(dup, [], 'two codes, one name (%s): errdb_own.TITLE_OVERRIDE or the database title' % lang)

    def test_error_codes_doc_links_every_record_with_its_numeric_code(self):
        doc = (REPO/'docs/ERROR_CODES.md').read_text(encoding='utf-8')
        pairs = re.findall(r'errors/(VPN-[A-Z]+-\d{3})\) · Цифровой код / Numeric code (\d{3}-\d{3}-\d{3})', doc)
        links = dict(pairs)
        self.assertEqual(sorted({c for c, n in pairs if links[c] != n}), [], 'one code linked with two numeric codes')
        self.assertEqual(sorted(set(CODES) - set(links)), [], 'docs/ERROR_CODES.md misses a record: python scripts/sync-documentation.py')
        self.assertEqual(sorted(c for c, n in links.items() if c in CODES and CODES[c]['number'] != n), [])
        self.assertEqual(sorted(set(links) - set(CODES)), [], 'docs/ERROR_CODES.md links a code the database does not have')

    def test_every_superseded_record_has_its_s_row(self):
        rows = {}
        for line in TABLE.read_text(encoding='utf-8').split('\n'):
            if line.startswith('s '):
                _, former, by, _reason = line.split(' ', 3)
                rows[former] = by
        want = {}
        for r in CODES.values():
            if r.get('status') == 'superseded':
                former = next(a for a in r['aliases'] if not a.endswith('*'))
                want[former] = next(a for a in CODES[r['superseded_by']]['aliases'] if not a.endswith('*'))
        self.assertEqual(rows, want, "errdb.txt 's' rows (former -> replacement key) differ from the superseded records")

    def test_package_table_is_built_from_the_pinned_database(self):
        import errdb_build
        self.assertEqual(errdb_build.build(), TABLE.read_bytes(), 'errdb.txt is stale: python router/errdb_build.py')


def pin():
    """Add the records that are new since the last pin; an existing record whose first alias changed is refused (exit 1)."""
    hist = json.loads(HISTORY.read_text(encoding='utf-8')) if HISTORY.exists() else {'records': {}, 'never_on_number': {}, 'never_reuse': {}}
    changed = [c for c, a in hist['records'].items() if c in CODES and (CODES[c].get('aliases') or [''])[0] != a]
    if changed:
        print('refused: the first alias changed for %s' % changed)
        return 1
    for c, r in CODES.items():
        hist['records'].setdefault(c, (r.get('aliases') or [''])[0])
    hist['records'] = dict(sorted(hist['records'].items()))
    with open(str(HISTORY), 'w', encoding='utf-8', newline='\n') as f:  # Python 3.9: Path.write_text has no newline argument
        f.write(json.dumps(hist, ensure_ascii=False, indent=1) + '\n')
    print('pinned %d records' % len(hist['records']))
    return 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--pin']:
        sys.exit(pin())
    unittest.main()
