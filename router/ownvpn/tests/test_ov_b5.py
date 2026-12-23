# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Б part 5: the product's Telegram side of the module notices (telegram_report.ownvpn_pending /
ownvpn_text, telegram_state ownvpn_told) and its Lua twin (telegram.lua), fed by the module's ring <ram>/notices.json.

- the oldest notice newer than state.ownvpn_told ('<t>:<n>') and not older than 6 h is chosen; a damaged ring, unknown
  kinds, bad keys and future stamps are ignored; the product side never writes the ring;
- the text = the code line of the product error database (VPN-OWN-NNN (005-015-NNN) OWN-KEY — title) + the event text;
  the failure reason is filtered; RU / EN / both;
- the ledger value passes the state validator of both twins (a bad value = a corrupt state, as for the other ledgers)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
FILES = HERE.parent.parent / 'files'
VPN = FILES / 'usr' / 'lib' / 'homensai-vpn'
sys.path.insert(0, str(VPN))
import errdb  # noqa: E402
import telegram_report  # noqa: E402

ERRDB = str(FILES / 'www' / 'luci-static' / 'resources' / 'homensai-vpn' / 'errdb.txt')
errdb.TABLE = ERRDB  # the shipped table of the package (on the router: /www/...)

LUA = shutil.which('lua5.1')
NOW = 1_800_000_000


def ring(items):
    return {'v': 1, 'n': len(items), 'last': {}, 'items': items}


ITEMS = [
    {'n': 1, 't': NOW - 30000, 'kind': 'enabled', 'code': 'VPN-OWN-051', 'key': 'OWN-ENABLED', 'reason': ''},  # too old
    {'n': 2, 't': NOW - 100, 'kind': 'nonsense', 'code': 'VPN-OWN-051', 'key': 'OWN-ENABLED', 'reason': ''},
    {'n': 3, 't': NOW - 90, 'kind': 'enabled', 'code': 'VPN-OWN-051', 'key': 'bad key', 'reason': ''},
    {'n': 4, 't': NOW - 80, 'kind': 'auto-return', 'code': 'VPN-OWN-058', 'key': 'OWN-RESTORED', 'reason': 'watchdog'},
    {'n': 5, 't': NOW - 70, 'kind': 'account-suspect', 'code': 'VPN-OWN-095', 'key': 'OWN-ACCOUNT-SUSPECT', 'reason': ''},
    {'n': 6, 't': NOW + 1000, 'kind': 'enabled', 'code': 'VPN-OWN-051', 'key': 'OWN-ENABLED', 'reason': ''},  # future
]


class Python(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = os.path.join(d.name, 'notices.json')

    def put(self, data):
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write(data if isinstance(data, str) else json.dumps(data))

    def test_pending_order_and_filters(self):
        self.assertIsNone(telegram_report.ownvpn_pending({}, NOW, self.path))  # no ring
        self.put('{broken')
        self.assertIsNone(telegram_report.ownvpn_pending({}, NOW, self.path))
        self.put(ring(ITEMS))
        before = Path(self.path).read_bytes()
        self.assertEqual(telegram_report.ownvpn_pending({}, NOW, self.path)['n'], 4)
        self.assertEqual(telegram_report.ownvpn_pending({'ownvpn_told': '%d:4' % (NOW - 80)}, NOW, self.path)['n'], 5)
        self.assertIsNone(telegram_report.ownvpn_pending({'ownvpn_told': '%d:5' % (NOW - 70)}, NOW, self.path))
        self.assertEqual(Path(self.path).read_bytes(), before)  # read-only

    def test_text_has_code_numeric_decoding(self):
        item = ITEMS[3]
        for lang in ('ru', 'en'):
            text = telegram_report.ownvpn_text(item, lang)
            self.assertTrue(text.startswith('VPN-OWN-058 (005-015-058) OWN-RESTORED'), text)
            # a12-97 E-25: the reason in plain words of the message language, never the raw key
            self.assertIn('«Own VPN» stopped answering' if lang == 'en' else '«Свой VPN» перестал отвечать', text)
            self.assertNotIn('(reason: watchdog)', text)
            self.assertNotIn('(причина: watchdog)', text)
        both = telegram_report.ownvpn_text(dict(item, reason='x; rm -rf'), None)
        self.assertIn('Control of VPN is back with GL', both.split('\n')[0] + both)
        self.assertNotIn('rm -rf', both)
        self.assertEqual(both.count('VPN-OWN-058'), 2)

    def test_state_validator(self):
        try:
            import telegram_state  # agent.py needs fcntl: the router / Linux CI only
        except ImportError as e:
            self.skipTest(str(e))
        self.assertTrue(telegram_state.valid({'ownvpn_told': '1800000000:4'}) is not False)
        self.assertFalse(telegram_state.valid({'ownvpn_told': 'x'}))


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class Lua(unittest.TestCase):
    def test_twin_matches_python(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'notices.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(ring(ITEMS), f)
            drv = ('package.path=%r..";"..package.path; local T=require("telegram"); local errdb=require("errdb"); errdb.TABLE=%r; '
                   'local out={}; for _,told in ipairs({"","%d:4","%d:5"}) do local it=T.ownvpn_pending({ownvpn_told=told},%d,%r); '
                   'out[#out+1]=it and string.format("%%d",it.n) or "nil"; if it then out[#out+1]=T.ownvpn_text(it,"ru",errdb.code_line) end end; '
                   'io.write(table.concat(out,"\\0"))') % (str(VPN / 'lua') + '/?.lua', ERRDB, NOW - 80, NOW - 70, NOW, path)
            r = subprocess.run([LUA, '-e', drv], capture_output=True, cwd=str(VPN / 'lua'))
            self.assertEqual(r.returncode, 0, r.stderr.decode('utf-8', 'replace')[-500:])
            got = r.stdout.decode('utf-8').split('\0')
            py = []
            for told in ('', '%d:4' % (NOW - 80), '%d:5' % (NOW - 70)):
                it = telegram_report.ownvpn_pending({'ownvpn_told': told}, NOW, path)
                py.append(str(it['n']) if it else 'nil')
                if it:
                    py.append(telegram_report.ownvpn_text(it, 'ru'))
            self.assertEqual(got, py)


if __name__ == '__main__':
    unittest.main()
