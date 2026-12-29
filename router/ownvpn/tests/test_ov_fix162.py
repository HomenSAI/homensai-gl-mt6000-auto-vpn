# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-162. 1: the router's Lua refuses %d of a number past int32 - after 24.85 days of uptime (MT6000 28.12.2026) every batch of the stick
journal failed silently; ov_fmt makes string.format safe. 2: the big packet check (matrix 29.12: mtu_blackhole 148 s while the module said
«VPN works»). 3: the counter of LAN packets past the tunnels. Both twins, the same answers."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent / 'files' / 'usr' / 'lib'
PKG = ROOT / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
import ov_watch as W  # noqa: E402

LUA = shutil.which('lua5.1')


def lua(mode, data=''):
    p = subprocess.run([LUA, str(HERE / 'ov_driver_fix162.lua'), str(PKG / 'lua'), mode], input=data, capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def round_text(s1, b1, s2=None, b2=None, loc=None, t='0.2'):
    out = ['S 1.0.0.1 %d %s' % (s1, t), 'B 1.0.0.1 %d' % b1]
    if s2 is not None:
        out += ['S 9.9.9.9 %d %s' % (s2, t), 'B 9.9.9.9 %d' % b2]
    if loc:
        out.append('L %s' % loc)
    return '\n'.join(out) + '\n'


PARSE = [round_text(0, 0, loc='DE'), round_text(0, 28), round_text(0, 28, 0, 28), round_text(0, 28, 0, 0), round_text(0, 28, 7, 28),
         round_text(28, 28, 28, 28), 'S 1.0.0.1 0 0.1\n', '', round_text(0, 28, 0, 28, t='2.500000'), round_text(0, 28, 0, 28, t='99')]
WANT = [['good', 'DE'], ['suspect', ''], ['bad', ''], ['good', ''], ['unknown', ''], ['unknown', ''], ['nil'], ['nil'],
        ['unknown', ''], ['unknown', '']]
# [channel, tunnel, server, round, now]
STEPS = [['p', 't1', 's1', 'suspect', 0], ['p', 't1', 's1', 'bad', 3], ['p', 't1', 's1', 'bad', 6], ['p', 't1', 's1', 'bad', 9],  # confirmed
         ['l1', 't7', 's7', 'good', 12],  # a healthy lane does not clear the pair's memory
         ['p', 't1', 's2', 'bad', 30], ['p', 't1', 's2', 'bad', 33],  # a second server of the pair too = the path: the pair suspended
         ['p', 't1', 's3', 'bad', 60], ['p', 't1', 's3', 'bad', 63],  # quiet while suspended
         ['l1', 't7', 's8', 'bad', 70], ['l1', 't7', 's8', 'bad', 73],  # another channel is judged on its own
         ['p', 't1', 's3', 'bad', 1900], ['p', 't1', 's3', 'good', 1903], ['p', 't1', 's3', 'bad', 1910],
         ['p', 't1', 's3', 'unknown', 1913], ['p', 't1', 's3', 'bad', 1916], ['p', 't1', 's3', 'nil', 1919], ['p', 't1', 's3', 'bad', 1922]]
ANSWERS = [['', False], ['', False], ['lost', True], ['', True], ['', False], ['', False], ['path', False], ['', False], ['', False],
           ['', False], ['lost', True], ['', False], ['', False], ['', False], ['', False], ['', False], ['', False], ['lost', True]]
# the next server of a tunnel found losing large packets is watched until a good round: [channel, tunnel, server, round, now] -> watch
WATCH = [['p', 't1', 's1', 'bad', 0], ['p', 't1', 's1', 'bad', 3], ['p', 't1', 's2', 'nil', 6], ['p', 't1', 's3', 'nil', 9], ['p', 't1', 's3', 'good', 12],
         ['p', 't1', 's4', 'nil', 15]]
WATCHED = [False, False, True, True, False, False]
NFT_LIST = ('table inet homensai_watch {\n chain forward {\n  iifname "br-lan" counter packets 5 bytes 300 comment "hv_ov_bypass"\n'
            '  iifname "br-lan" counter packets 2 bytes 120 comment "hv_ov_bypass6"\n }\n}\n')
NFT_ARGS = (['br-lan', 'br-guest', 'x;y'], ['eth9', 'br-lan'])


class Py(unittest.TestCase):
    def test_parse(self):
        got = [W.parse(t) for t in PARSE]
        self.assertEqual([[r['round'], r['loc'] or ''] if r else ['nil'] for r in got], WANT)

    def test_confirm_and_path(self):
        book, got = {}, []
        for ch, tid, key, rnd, now in STEPS:
            act = W.step(book, ch, tid, key, None if rnd == 'nil' else {'round': rnd, 'loc': None}, now)
            got.append([act or '', W.lost(book, ch, tid, key, now)])
        self.assertEqual(got, ANSWERS)

    def test_next_server_watched(self):
        book, got = {}, []
        for ch, tid, key, rnd, now in WATCH:
            W.step(book, ch, tid, key, None if rnd == 'nil' else {'round': rnd, 'loc': None}, now)
            got.append(bool(book['tun'][tid].get('watch')))
        self.assertEqual(got, WATCHED)

    def test_script_and_count(self):
        one = W.script('ovw1', ['1.1.1.1', '8.8.8.8'], 1, 1)
        self.assertIn('https://8.8.8.8/', one)
        self.assertNotIn('1.1.1.1', one)
        self.assertEqual(W.script('ovw1', None).count('curl '), 4)
        self.assertIsNone(W.script('a;b'))
        self.assertEqual(W.nft_count(NFT_LIST), 7)
        self.assertIsNone(W.nft_count('table inet homensai_watch {}'))
        self.assertNotIn('drop', W.nft_setup())
        text = W.nft_setup(*NFT_ARGS)
        self.assertIn('iifname { "br-guest", "br-lan" }', text)
        for dev in ('br-guest', 'br-lan', 'eth9'):
            self.assertIn('oifname != "%s"' % dev, text)
        self.assertNotIn('br-*', text)
        self.assertNotIn('x;y', text)

    def test_no_command_reads_dash_as_input(self):
        # 29.12 on the MT3000: the router has no /dev/stdin, nft 0.9.6 takes '-' for it; only the STDIN_REF spelling is replaced by a file
        base = Path(__file__).resolve().parents[2] / 'files' / 'usr' / 'lib' / 'homensai-ov'
        files = sorted(base.glob('lua/*.lua')) + sorted(base.glob('py/*.py'))
        self.assertGreater(len(files), 20)
        bad = [f.name for f in files if re.search(r"'-f'\s*,\s*'-'", f.read_text(encoding='utf-8'))]
        self.assertEqual(bad, [])
        for name in ('lua/ov_main.lua', 'py/ov_main.py'):
            self.assertRegex((base / name).read_text(encoding='utf-8'), r"'nft',\s*'-f',\s*'/dev/stdin'\][^\n]*text|'nft',\s*'-f',\s*'/dev/stdin'\},text")

    def test_both_guard_copies(self):
        self.assertEqual((PKG / 'lua' / 'ov_fmt.lua').read_bytes(), (ROOT / 'homensai-vpn' / 'lua' / 'fmt_safe.lua').read_bytes())

    def test_guard_is_loaded_first(self):
        for name, mod in (('homensai-ov/lua/ov_main.lua', 'ov_fmt'), ('homensai-ov/lua/ov_lanedns.lua', 'ov_fmt'),
                          ('homensai-vpn/lua/auto.lua', 'fmt_safe'), ('homensai-vpn/lua/telegram.lua', 'fmt_safe'),
                          ('homensai-vpn/lua/monitor.lua', 'fmt_safe'), ('homensai-vpn/lua/hv_core.lua', 'fmt_safe')):
            text = (ROOT / name).read_text(encoding='utf-8')
            at = text.index("require,'%s'" % mod)
            self.assertNotIn("require('cjson')", text[:at], name)


@unittest.skipUnless(LUA, 'lua5.1')
class Lua(unittest.TestCase):
    def test_format_past_int32(self):
        got = lua('fmt')
        self.assertFalse(got['before'])
        self.assertEqual(got['t1'], '2224027000-000007.json'.zfill(len('0002224027000-000007.json')))
        self.assertEqual(got['t2'], '3000000000|-3000000000|1|   42|7    |-0003')
        self.assertEqual(got['t3'], 'deadbeef FFFFFFFF ff')
        self.assertEqual(got['t4'], '%d a 3000000000 %')
        self.assertEqual(got['t5'], '12')
        self.assertFalse(got['bad'])
        self.assertEqual(got['method'], '5000000000')
        self.assertEqual(got['flags'], '0xdeadbeef|+3000000000|3000000000  |-003000000000|  0000000007|DEADBEEF  ')
        self.assertEqual((got['batch'], got['batch_ok']), ('2224027500-000003.json'.zfill(len('0002224027500-000003.json')), True))

    def test_twin(self):
        steps = [['parse', t] for t in PARSE]
        steps += [['step'] + x for x in STEPS]
        steps += [['count', NFT_LIST], ['script', 'ovw1', ['1.1.1.1', '8.8.8.8'], 1, 1], ['script', 'ovw1', [], 2, 0], ['nft'] + list(NFT_ARGS)] + [['watch'] + x for x in WATCH]
        got = lua('watch', json.dumps(steps))
        self.assertEqual(got[:len(PARSE)], WANT)
        self.assertEqual(got[len(PARSE):len(PARSE) + len(STEPS)], ANSWERS)
        self.assertEqual(got[-len(WATCH):], [[x] for x in WATCHED])
        got = got[:-len(WATCH)]
        self.assertEqual(got[-4], [7])
        self.assertEqual(got[-3], [W.script('ovw1', ['1.1.1.1', '8.8.8.8'], 1, 1)])
        self.assertEqual(got[-2], [W.script('ovw1', [], 2, 0)])
        self.assertEqual(got[-1], [W.nft_setup(*NFT_ARGS)])


if __name__ == '__main__':
    unittest.main()
