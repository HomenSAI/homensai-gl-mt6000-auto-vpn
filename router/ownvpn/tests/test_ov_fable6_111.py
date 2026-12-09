# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 integ - Fable stage 6 (private/fix-a1270/golden-hunt/STAGE6-FABLE-111-INTEG.ru.md, HEAD 03dd10572):
  B-1 (blocker)  a spare OpenVPN member without the account's session and without a fresh probe answer was left out of the controller's tick
                 for good (skip): never dead -> after the WireGuard carrier died OpenVPN was never tried, `exhausted` never held (no 561 /
                 Proton / GL). Now: judged NOT alive at once with the probe off, else after 2 x ovpn_probe_every s (ov_main.ovpn_unjudged).
  M-1            switch(want) on a probed host: may_host lifted the host's own hold, _open did not (VPN-OWN-127, no login) - _open gets probed.
  M-2            ovpn_release stopped a member without the session-gap anchor (586) - it goes through _ovdown now."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PY = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov' / 'py'
LIBLUA = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov' / 'lua'
sys.path.insert(0, str(PY))
sys.path.insert(0, str(HERE))

import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_ovrun  # noqa: E402
import test_ov_ovacct as acct  # noqa: E402
import test_ov_onesess111 as one  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')


class _App:
    """the part of ov_main.App that ovpn_unjudged reads"""
    UNJUDGED_PERIODS = 2

    def __init__(self, settings):
        self.settings, self._ovnull = settings, {}


class B1Unjudged(unittest.TestCase):
    """B-1: ov_main.App.ovpn_unjudged (both twins) and the held spare's verdict in ovpn_probe"""

    CASES = [({'ovpn_probe': 0}, [(100, True)]),
             ({'ovpn_probe': 1, 'ovpn_probe_every': 60}, [(100, False), (150, False), (219, False), (220, True), (500, True)]),
             ({'ovpn_probe': 1, 'ovpn_probe_every': 300}, [(100, False), (699, False), (700, True)]),
             ({'ovpn_probe': 1}, [(100, False), (220, True)])]

    def py(self):
        import ov_main
        out = []
        for st, seq in self.CASES:
            a = _App(st)
            out.append([ov_main.App.ovpn_unjudged(a, 'v2', now) for now, _w in seq])
        return out

    def test_python(self):
        self.assertEqual(self.py(), [[w for _n, w in seq] for _s, seq in self.CASES])

    @unittest.skipUnless(LUA, 'lua5.1 missing (the gate image has it)')
    def test_lua_twin(self):
        lua = ("package.path=arg[1]..'/?.lua;'..package.path\nlocal json=require('cjson')\nlocal M=dofile(arg[1]..'/ov_main.lua')\n"
               "local cases=json.decode(io.read('*a'))\nlocal out={}\n"
               "for i,c in ipairs(cases) do local a={settings=c[1]};local r={}\n"
               "  for j,n in ipairs(c[2]) do r[j]=M.App.ovpn_unjudged(a,'v2',n[1]) end;out[i]=r end\nprint(json.encode(out))\n")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'u.lua')
            with open(p, 'w') as f:
                f.write(lua)
            r = subprocess.run([LUA, p, str(LIBLUA)], capture_output=True, text=True, encoding='utf-8', timeout=120,
                               input=json.dumps(self.CASES), env=dict(os.environ, OV_MAIN_LIB='1'))
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        self.assertEqual(json.loads(r.stdout.strip().splitlines()[-1]), self.py())

    def test_the_held_spare_gets_a_verdict(self):
        """the real App (test_ov_onesess111 OS5): v2 has no session; no probe answer -> skip at first, NOT alive after 120 s; probe off
        -> NOT alive at once; a probe answer resets the clock"""
        keep = ov_ovrun.RealIO
        try:
            with tempfile.TemporaryDirectory() as d:
                os.makedirs(os.path.join(d, 'conf'))
                os.makedirs(os.path.join(d, 'ram'))
                app = acct.make_app(one.case(), d, 'b1', {}, {})
                m = one.model()
                app.ovpn_probe(m, 100)
                self.assertEqual(app._ovslot['v2'], False)
                app._ovprobe_seen = None
                skip = {'ok': False, 'rtt': None, 'skip': True}
                dead = {'ok': False, 'rtt': None, 'held': True}  # walkfix R1: a member without a session is marked held
                self.assertEqual(app.ovpn_probe(m, 150)['v2'], skip)
                self.assertEqual(app.ovpn_probe(m, 219)['v2'], skip)
                self.assertEqual(app.ovpn_probe(m, 220)['v2'], dead)  # 2 x ovpn_probe_every without a verdict: not alive (never skipped)
                host = m['openvpn'][1]['servers'][0]['host']
                app._ovprobe_seen = {host: {'alive': True, 'at': 230}}
                self.assertEqual(app.ovpn_probe(m, 230)['v2'], {'ok': True, 'rtt': None, 'held': True})
                app._ovprobe_seen = None
                self.assertEqual(app.ovpn_probe(m, 240)['v2'], skip)  # the clock starts again
                app.settings['ovpn_probe'] = 0
                self.assertEqual(app.ovpn_probe(m, 241)['v2'], dead)  # the probe off: no verdict will ever come
        finally:
            ov_ovrun.RealIO = keep


class B1Decide(unittest.TestCase):
    """B-1 on ov_ctl.decide: the pair t1 (WireGuard carrier) + v1 (OpenVPN spare without a session). With the old `skip` for v1 the
    controller never acted on v1 after t1 died (VPN-OWN-013 for 20 min, all_dead False); with the verdict «not alive» it acts on v1 within
    fails_needed ticks and both members are dead (all_dead) - the walk, the test, the guard and `exhausted` work again"""

    def run_pair(self, v1_probe, ticks=40):
        m = __import__('test_ov_probewalk111').pair()
        cfg = {'bridge': 'on', 'fails_needed': 3}
        st, acts = {}, []
        for i in range(ticks):
            now = 1000 + i
            probes = {'t1': {'ok': False, 'gen': 0}}
            if v1_probe is not None:
                probes['v1'] = v1_probe
            act, st = ov_ctl.decide(m, st, probes, now, cfg, True, {'ovpn_next': {'v1': True}, 'ovpn_untried': {'v1': True}})
            if act.get('do') in ('server', 'restart', 'switch'):
                acts.append((i, act['do'], act.get('tunnel')))
                if act['do'] == 'switch':
                    st = ov_ctl.after(st, act, False, now, cfg)
                else:
                    st = ov_ctl.start_pending(st, act, now, cfg)
                    st, _ = ov_ctl.resolve_pending(st, act['tunnel'], False, now + 1, cfg)
            st['ev'] = []
        return acts, st

    def test_skipped_spare_was_never_tried(self):
        acts, st = self.run_pair(None)  # the old `skip`: v1 is not in probes at all
        self.assertEqual([a for a in acts if a[2] == 'v1'], [])
        self.assertEqual(int((st.get('fails') or {}).get('v1') or 0), 0)

    def test_a_spare_judged_not_alive_is_acted_on(self):
        acts, st = self.run_pair({'ok': False, 'rtt': None})
        v1 = [a for a in acts if a[2] == 'v1']
        self.assertTrue(v1, acts)
        self.assertLessEqual(v1[0][0], 3 + 3, acts)  # within fails_needed ticks of the carrier's death (+ the carrier's own steps)


class M1ProbedOpen(unittest.TestCase):
    """M-1 on the real Tunnel: a host failed (its hold runs), its probe answered after the failure - switch(want) logs in (290), not 127"""

    def test_switch_want_inside_the_hold_logs_in(self):
        import gen_ov_cases_g3 as G3
        logs = []
        io = ov_ovrun.FakeIO({'wait': [G3.UP], 'probe': [True], 'tick': [{'alive': True}] * 3})
        t = ov_ovrun.Tunnel(G3.ENTRY, G3.TABLE, None, G3.RUN, G3.TARGET, log=lambda c, f: logs.append([c, f]), io=io,
                            cfg={'stops': {'rules': G3.NO_GAP}})
        h = G3.ENTRY['servers'][2]
        t.st = ov_ovpn.soft_failed(t.st, h['host'], 1000)[0]
        ok, code, _at = ov_ovpn.may_try(t.st, h['host'], 1125, t.cfg, {})
        self.assertFalse(ok, 'the fixture: the failed host is held at 1125')
        self.assertTrue(t.may_host(h['host'], 1125, True)[0])
        r = t.switch(1125, wait=False, want={'host': h['host'], 'port': h['port'], 'proto': h['proto']})
        self.assertNotEqual(r.get('code'), C('OWN-OVPN-HOST-PAUSE'), r)
        self.assertTrue(r.get('pending') or r.get('ok'), r)
        self.assertTrue([x for x in logs if x[0] == C('OWN-OVPN-HOST-TRY')] or t.job is not None, logs)


class M2Release(unittest.TestCase):
    """M-2: ovpn_release closes through _ovdown (t.down(now) + the account's closed mark) in both twins"""

    def test_python_release_uses_ovdown(self):
        import ov_main
        calls = []

        class T:
            dev, job = 'ovo2', None

            def down(self, now=None):
                calls.append(('down', now))

        a = ov_main.App.__new__(ov_main.App)
        a._ovslot, a._ov, a._ovjob, a._ovcheck, a._ovrank = {'v2': False}, {'v2': T()}, {}, {}, {'v2': 3}
        a.say = lambda *x: None
        a._ovclosed_out = lambda t: calls.append(('closed', t.dev))
        ov_main.App.ovpn_release(a, None, 500)
        self.assertEqual(calls, [('down', 500), ('closed', 'ovo2')])

    def test_lua_release_uses_ovdown(self):
        with open(str(LIBLUA / 'ov_main.lua'), encoding='utf-8') as f:
            src = f.read()
        body = src[src.index('function App:ovpn_release('):]
        body = body[:body.index('\nend\n')]
        self.assertIn('self:ovdown(t,now)', body)
        self.assertNotIn('t:down()', body)


if __name__ == '__main__':
    unittest.main()
