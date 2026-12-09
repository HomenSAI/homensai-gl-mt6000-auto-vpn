# HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/ · https://github.com/HomenSAI
"""a12-71 (owner 22.11.2026: superseded codes are never deleted; they are shown as «code is invalid, replaced by X» with the
link and the reason; private/fix-a1270/MISC-71.ru.md): the error table rows of the superseded codes are generated from the
database fields status / superseded_by / superseded_reason (router/errdb_build.py superseded_rows, written by
`python router/errdb_build.py`), and Help never names a superseded code as a current one."""
import json
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROUTER = HERE.parent
sys.path.insert(0, str(ROUTER))
import errdb_build  # noqa: E402

DB = json.loads((ROUTER.parent / 'vendor/errors/errors.VPN.json').read_text(encoding='utf-8'))
# a12-111 errdb audit: an own VPN code (area OWN, e.g. VPN-OWN-112) is shown by the generated own-VPN table, never by the page's
# ERROR_EXTRA_ROWS (errdb_build.superseded_rows skips errdb_build.SKIP_AREAS) - this test judges the page rows only
SUPERSEDED = [c for c in DB['codes'] if c.get('status') == 'superseded' and c['code'].split('-')[1] not in errdb_build.SKIP_AREAS]


def extra_rows():
    text = (ROUTER / 'error_rows_extra.inc.js').read_text(encoding='utf-8')
    rows = {}
    for line in text.split('\n'):
        if line.startswith(' ["'):
            try:row = json.loads(line.strip().rstrip(','))
            except ValueError:continue
            rows.setdefault(row[0], row)
    return rows


class SupersededRows(unittest.TestCase):
    def test_database_has_superseded_codes(self):
        self.assertGreaterEqual({c['aliases'][0] for c in SUPERSEDED}, {'WG-SERVER-NO-ANSWER', 'SERVER-DEAD'})

    def test_rows_are_generated_and_current(self):
        rows = extra_rows();want = errdb_build.superseded_rows()
        self.assertEqual(sorted(want), sorted(c['aliases'][0] for c in SUPERSEDED))
        for code, fields in want.items():
            with self.subTest(code):
                self.assertIn(code, rows, 'the superseded code keeps its row (never deleted)')
                self.assertEqual(rows[code][2:8], fields, 'run python router/errdb_build.py')

    def test_row_says_invalid_replaced_link_and_reason(self):
        rows = extra_rows();by = {c['code']: c for c in DB['codes']}
        for c in SUPERSEDED:
            old, target = c['aliases'][0], by[c['superseded_by']]
            new = target['aliases'][0];r = rows[old]
            with self.subTest(old):
                self.assertTrue(r[2].startswith('The code is invalid - replaced by ' + new), r[2])
                self.assertTrue(r[3].startswith('Код недействителен — заменён на ' + new), r[3])
                for text, lang in ((r[4], 'en'), (r[5], 'ru')):
                    self.assertIn(errdb_build.SITE + target['code'], text)
                    self.assertIn(' '.join(c['superseded_reason'][lang].split())[:60], text)
                self.assertIn(new, r[6]);self.assertIn(new, r[7])

    def test_sync_rows_refuses_a_missing_row(self):
        with self.assertRaises(ValueError):errdb_build.sync_rows(' ["OTHER", "switch", "a", "b", "c", "d", "e", "f"],', {'GONE': ['1'] * 6})

    def test_help_never_names_a_superseded_code_as_current(self):
        for name in ('help_panel.inc.js', 'error_rows_extra.inc.js'):
            text = (ROUTER / name).read_text(encoding='utf-8')
            for c in SUPERSEDED:
                old = c['aliases'][0]
                for m in re.finditer(r'(?<![A-Z-])' + re.escape(old) + r'(?![A-Z-])', text):
                    line = text[text.rfind('\n', 0, m.start()) + 1:]
                    if line.startswith(' [' + json.dumps(old) + ','):continue  # the generated superseded row itself
                    near = text[m.start():m.end() + 160]
                    with self.subTest(name, code=old, at=m.start()):
                        self.assertTrue('invalid' in near or 'недействителен' in near, near)


if __name__ == '__main__':
    unittest.main()
