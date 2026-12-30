# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-164, the review of the -163 code (Codex 29.12). 1: a «large packets» verdict never reads as «no line». 2: no automatic move onto
the server that replaced a lossy one before it passed the check. 3: an OpenVPN reconnect to the same host is the same server. 4: the
counter counts everything that leaves to the provider's device. 5: a counter that cannot be loaded is said. 6: stopping the service
takes the counter table away. 7: the country of another server is forgotten. Both twins, the same answers."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent / 'files' / 'usr' / 'lib'
PKG = ROOT / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
import ov_main as M  # noqa: E402
import ov_watch as W  # noqa: E402

LUA = shutil.which('lua5.1')


def answer(big, loc=''):
    return ''.join('S %s 0 0.2\nB %s %d\n' % (ip, ip, big) for ip in ('1.0.0.1', '9.9.9.9')) + ('L %s\n' % loc if loc else '')


BAD, GOOD = answer(28), answer(0, 'DE')


def watch(now, text, srv, carriers, items, dead=()):
    probes = {t: {'ok': t not in dead, 'rtt': None if t in dead else 20, 'ready': 1.0} for t in items}
    return {'op': 'watch', 'now': now, 'answer': text, 'srv': srv, 'carriers': carriers, 'items': items, 'probes': probes}


A, B = {'t1': 's1', 't2': 'x1'}, {'t1': 's2', 't2': 'x1'}
T = ['t1', 't2']
OV = ['t3']


def ov(dev, host, pid):
    return {'t3': 'ovpn|%s|%s|%d' % (dev, host, pid)}


SCENARIO = [
    watch(0, BAD, A, ['t1'], T), watch(3, BAD, A, ['t1'], T), watch(6, BAD, A, ['t1'], T),  # 2: confirmed
    watch(9, GOOD, B, ['t2'], T),  # 3: the replacement, not the carrier: held until it passed
    watch(12, GOOD, B, ['t2'], T),  # 4: passed, its country known
    watch(15, GOOD, {'t1': 's3', 't2': 'x1'}, ['t2'], T, dead=('t1',)),  # 5: another server that does not answer: no country
    watch(100, BAD, ov('ovo1', 'de1', 100), ['t3'], OV), watch(103, BAD, ov('ovo1', 'de1', 100), ['t3'], OV),
    watch(106, BAD, ov('ovo1', 'de1', 100), ['t3'], OV),  # 8: confirmed
    watch(110, BAD, ov('ovo2', 'de1', 200), ['t3'], OV),  # 9: a reconnect to the same host: still the same lossy server
    watch(130, BAD, ov('ovo2', 'de1', 200), ['t3'], OV), watch(133, BAD, ov('ovo2', 'de1', 200), ['t3'], OV),
    watch(140, BAD, ov('ovo1', 'fr2', 300), ['t3'], OV), watch(143, BAD, ov('ovo1', 'fr2', 300), ['t3'], OV),
    watch(146, BAD, ov('ovo1', 'fr2', 300), ['t3'], OV),  # 14: a SECOND server lossy too = the path
    {'op': 'wan', 'probes': {'t1': {'ok': False, 'lossy': True, 'rtt': 20}, 't2': {'ok': False}}},
    {'op': 'wan', 'probes': {'t1': {'ok': False, 'rtt': 20}, 't2': {'ok': False}}},
    {'op': 'bypass', 'rc': 1}, {'op': 'bypass', 'rc': 1}, {'op': 'bypass', 'rc': 0}, {'op': 'bypass', 'rc': 1},
]
LOST, PATH, OFF = 'VPN-OWN-717', 'VPN-OWN-718', 'VPN-OWN-721'


class PyRun:
    def __init__(self, tmp):
        a = self.app = M.App.__new__(M.App)
        self.tmp, self.seq, self.answer, self.notes = tmp, 0, '', []
        a.judge_spawn = self.spawn
        a.probe_note = lambda code, fields: self.notes.append((code, dict(fields)))
        a.wan_up = lambda: False
        a._ov = {}

    def spawn(self, _tid, _script):
        self.seq += 1
        path = os.path.join(self.tmp, 'w%d' % self.seq)
        with open(path, 'w', newline='\n') as f:
            f.write(self.answer)
        return path

    def step(self, s):
        a = self.app
        if s['op'] == 'watch':
            self.answer = s['answer']
            probes = {k: dict(v) for k, v in s['probes'].items()}
            items = [(t, 'ovw' + t, None, None) for t in s['items']]
            got = a.watch_hold(a.watch_big(probes, items, set(s['carriers']), s['srv'], {}, s['now'], False))
            tun = a._wb['book'].get('tun', {})
            return {k: [v.get('ok') is True, v.get('lossy') is True, v.get('ready') is False, (tun.get(k) or {}).get('loc') or '']
                    for k, v in got.items()}
        if s['op'] == 'wan':
            a._wan_thru = 0
            return [a.wan_seen(s['probes']), a.wan_seen(s['probes'])]
        sent = []

        class Ctx:
            def run(_self, argv, stdin=None, timeout=None):
                if argv[1] == '-f':
                    sent.append(stdin)
                    return s['rc'], '', '/tmp/x.in:1:1-2: Error: boom\nmore'
                return 1, '', ''
        a.ctx, a._wbp_t = Ctx(), None
        a.mode = lambda: 'on'
        a.net_plan = lambda: {'carry': [], 'direct': []}
        a.settings = {'local_ifaces': ['eth1', 'br-iot']}
        a._wan_devs = ['eth1']
        before = len(self.notes)
        a.watch_bypass(1000)
        new = self.notes[before:]
        first = [new[0][0], {k: str(v) for k, v in new[0][1].items()}] if new else None
        return {'n': len(new), 'first': first, 'text': sent[0] if sent else ''}

    def run(self):
        out = [self.step(s) for s in SCENARIO]
        return out + [[n[0] for n in self.notes]]


class Twins(unittest.TestCase):
    def check(self, got):
        w = got[:15]
        t1 = [x['t1'] for x in w[:6]]
        self.assertEqual(t1[0], [True, False, False, ''])
        self.assertEqual(t1[2], [False, True, False, ''])  # dead for the channel, the line still there
        self.assertEqual(t1[3], [True, False, True, ''])   # the replacement: probed as usual, no move onto it
        self.assertEqual(t1[4], [True, False, False, 'DE'])
        self.assertEqual(t1[5], [False, False, False, ''])
        self.assertEqual(w[3]['t2'][2], False)  # a carrier is never held
        t3 = [x['t3'] for x in w[6:]]
        self.assertEqual([x[0] for x in t3], [True, True, False, False, False, False, True, True, True])
        self.assertEqual(got[15], [True, True])  # at once: the ping of this tick came through the line
        self.assertEqual(got[16], [False, False])
        self.assertEqual([x['n'] for x in got[17:21]], [1, 0, 0, 1])
        code, fields = got[17]['first']
        self.assertEqual((code, fields['rc']), (OFF, '1'))
        self.assertEqual(fields['error'], '/tmp/x.in:1:1-2: Error: boom')
        self.assertIn('iifname { "br-lan" } oifname { "eth1" } counter comment "hv_ov_bypass_wan"', got[17]['text'])
        self.assertIn('oifname != "br-iot"', got[17]['text'])
        self.assertEqual(got[21].count(PATH), 1)
        self.assertEqual(got[21].count(LOST), 2)  # s1 and de1: the reconnect is not said again
        self.assertEqual(got[21].count(OFF), 2)

    def test_py(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.check(PyRun(tmp).run())

    @unittest.skipUnless(LUA, 'lua5.1')
    def test_lua_same_answers(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as tmp2:
            p = subprocess.run([LUA, str(HERE / 'ov_driver_fix164.lua'), str(PKG / 'lua'), tmp2], input=json.dumps(SCENARIO),
                               capture_output=True, text=True, timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
            self.assertEqual(p.returncode, 0, p.stderr)
            got = json.loads(p.stdout)
            self.check(got)
            self.assertEqual(got, json.loads(json.dumps(PyRun(tmp).run())))


class Rest(unittest.TestCase):
    def test_count_with_the_wan_rule(self):
        row = '  counter packets %d bytes 1 comment "hv_ov_bypass%s"\n'
        self.assertEqual(W.nft_count(row % (1, '') + row % (2, '6') + row % (4, '_wan'), True), 7)
        self.assertIsNone(W.nft_count(row % (1, '') + row % (2, '6'), True))  # the WAN rule is gone: not our table any more
        self.assertIsNone(W.nft_count(row % (1, '') + row % (4, '_wan'), True))
        self.assertIsNone(W.nft_count(row % (1, '') + row % (2, '6') + row % (4, '6')))

    def test_country_of_another_server_is_not_said(self):
        book = {'tun': {'t1': {'key': 's1', 'loc': 'DE'}, 't2': {'key': 'ovpn|de1', 'loc': 'FR'}}}
        self.assertEqual(W.exits(book, {'t1': 's1', 't2': 'ovpn|ovo1|de1|5'}), {'t1': 'DE', 't2': 'FR'})
        self.assertEqual(W.exits(book, {'t1': 's2', 't2': 'ovpn|ovo1|fr2|6'}), {})
        self.assertEqual(W.exits(book, {'t1': 's1'}), {'t1': 'DE'})  # an OpenVPN member between two connections says no country

    def test_hold_survives_a_wan_outage(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = PyRun(tmp)
            for s in (watch(0, BAD, A, ['t1'], T), watch(3, BAD, A, ['t1'], T), watch(6, BAD, A, ['t1'], T)):
                r.step(s)
            r.app.watch_big({}, [], set(), {}, {}, 8, True)  # the WAN is down
            got = r.step(watch(100, GOOD, B, ['t2'], T))
            self.assertEqual(got['t1'], [True, False, True, ''])

    def test_wan_outage_does_not_start_the_hold_again(self):
        unknown = answer(7)  # neither passed nor lossy: the hold runs its WATCH_HOLD s
        with tempfile.TemporaryDirectory() as tmp:
            r = PyRun(tmp)
            for s in (watch(0, BAD, A, ['t1'], T), watch(3, BAD, A, ['t1'], T), watch(6, BAD, A, ['t1'], T),
                      watch(10, unknown, B, ['t2'], T)):
                got = r.step(s)
            self.assertEqual(got['t1'][2], True)
            for _ in range(2):
                r.app.watch_big({}, [], set(), {}, {}, 30, True)
            self.assertEqual(r.step(watch(50, unknown, B, ['t2'], T))['t1'][2], True)
            self.assertEqual(r.step(watch(72, unknown, B, ['t2'], T))['t1'][2], False)

    def test_tick_reads_lossy_as_answered(self):
        for name, text in (('py/ov_main.py', "p['ok'] or p.get('lossy')"), ('lua/ov_main.lua', 'not probes[tid].ok and not probes[tid].lossy')):
            self.assertIn(text, (PKG / name).read_text(encoding='utf-8'), name)

    def test_stop_removes_the_counter_only(self):
        text = (PKG / 'service' / 'homensai-ov.init').read_text(encoding='utf-8')
        body = text[text.index('\nstop_service() {'):]
        body = body[:body.index('\n}\n')]
        self.assertIn('delete table inet homensai_watch', body)
        self.assertEqual(body.count('delete'), 1)


if __name__ == '__main__':
    unittest.main()
