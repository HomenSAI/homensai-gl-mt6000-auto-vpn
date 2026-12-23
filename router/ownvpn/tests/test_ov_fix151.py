# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-151: the two faults of the fault matrix 150 on the MT3000 (23.12.2026), on the model of test_ov_fix150 with the real length of a tick:
  A  the daemon restarted while the main provider was dead: every check of the live reserve was read after 16 s and dropped - 217 s of a dark LAN
  B  70 % loss: the change after the signal found dead servers, was rolled back and used up the hour's two signals - 104 and 177 s"""
import json
import os
import subprocess
import tempfile
import sys
import unittest

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'files/usr/lib/homensai-ov/py'))
import ov_world150 as W  # noqa: E402
import ov_health as H  # noqa: E402
import ov_online as OL  # noqa: E402
from test_ov_fix150 import LIBLUA, LUA, norm  # noqa: E402

LUA_SRC = r"""
package.path=arg[1]..'/?.lua;'..package.path
local json=require('cjson')
local H,OL=require('ov_health'),require('ov_online')
local raw=json.decode(io.read('*a'))
local function strip(v) if v==json.null then return nil end if type(v)~='table' then return v end local o={} for k,x in pairs(v) do o[k]=strip(x) end return o end
local o={u={},s={}}
for i,c in ipairs(raw.u) do o.u[i]=OL.usable(c[1],strip(c[2]),strip(c[3]),strip(c[4]),strip(c[5])) end
for i,c in ipairs(raw.s) do
  local hf=strip(c[1]);for _=1,c[3] or 1 do H.signal_back(hf,'t1','s1',100) end
  local r={hf.sig or json.null,hf.qs}
  for _,a in ipairs(c[2]) do r[#r+1]=H.site_again(hf,strip(a[1]),strip(a[2]),strip(a[3]),strip(a[4]),strip(a[5]),a[6]) end
  o.s[i]=r
end
io.write(json.encode(o))
"""
OK3, OK2, ONE, NONE = ({'ok': n, 'net': 6 - n, 'asked': 6} for n in (3, 2, 1, 0))
USABLE = [([15, NONE, None, None], True), ([16, NONE, None, None], False), ([16, OK2, None, None], False), ([16, OK3, None, None], True),
          ([60, OK3, None, None], True), ([61, OK3, None, None], False), ([-1, OK3, None, None], False), ([16, ONE, 2, None], True),
          ([16, NONE, 2, None], False), ([16, NONE, None, True], True), ([61, NONE, None, True], False), ([5, None, None, None], False),
          ([15, OK3, None, None, False], True), ([16, OK3, None, True, False], False)]  # a carrier that answers: a timely check only (Codex r1 #2)
USABLE = [((c + [True])[:5], w) for c, w in USABLE]
Y = ['t1', 's1', True, True, False, 101]


def ask(**kw):
    return [kw.get(k, v) for k, v in zip(('tid', 'sid', 'carrier', 'ok', 'ready', 'now'), Y)]


AGAIN = [([{'sig': [10, 99], 'qs': {'t1': [50, 99, 1]}}, [Y, Y]], [[10], {'t1': [50, 99, 0]}, True, False]),  # asked once
         ([{'qs': {}}, [ask(tid='t2'), ask(ok=False), ask(now=130)]], [None, {}, False, False, True])]
AGAIN += [([{'qs': {}}, [ask(**x), Y]], [None, {}, False, False]) for x in  # each of these ends it (Codex r1 #3)
          ({'ready': 3.0}, {'sid': 's2'}, {'now': 131}, {'now': 99}, {'carrier': False})]
AGAIN += [([{'sig': [1, 2, 3, 4, 5, 6, 7], 'qs': {}}, [], 9], [[1, 2], {}])]  # Codex r1 #1: five an hour cost nothing, the next ones do


class Parts(unittest.TestCase):
    def test_both_twins(self):
        u = [OL.usable(*c) for c, _w in USABLE]
        s = []
        for (hf, asks, *n), _w in AGAIN:
            hf = json.loads(json.dumps(hf))
            for _ in range(n[0] if n else 1):
                H.signal_back(hf, 't1', 's1', 100)
            s.append([hf.get('sig'), hf['qs']] + [H.site_again(hf, *a) for a in asks])
        self.assertEqual(u, [w for _c, w in USABLE])
        self.assertEqual(s, [w for _c, w in AGAIN])
        if LUA is None:
            return
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'x.lua')
            with open(p, 'w') as f:
                f.write(LUA_SRC)
            r = subprocess.run([LUA, p, str(LIBLUA)], input=json.dumps({'u': [c for c, _w in USABLE], 's': [c for c, _w in AGAIN]}), capture_output=True,
                               text=True, encoding='utf-8', timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        got = json.loads(r.stdout)
        self.assertEqual(got['u'], u)
        self.assertEqual([norm(x) for x in got['s']], [norm(x) for x in s])


class Sim(unittest.TestCase):
    def sim(self, **kw):
        s = W.Sim(n=10, q=0, **kw)
        self.addCleanup(s.end)
        s.w.busy = 5  # a tick that waits for a handshake lasts 15-16 s on the MT3000
        self.addCleanup(lambda: self.assertEqual(s.probs, []))
        return s

    def test_a_restart_while_the_main_provider_is_dead(self):
        """150: 153 s"""
        s = self.sim(m=2, r=1)
        s.kill('w', 'v1')
        s.tick(8)
        s.restart()
        self.assertLessEqual(s.tick(300, until=lambda: s.on() == 'p1') or 999, 70)

    def test_b_heavy_loss_and_three_dead_servers_next(self):
        """150: the LAN stays on the bad server for the whole hour (two signals, both rolled back, the third one held)"""
        for seed in range(3):
            with self.subTest(seed):
                s = self.sim(m=1, r=1, settings={'provider_failover': 0})
                s.w.rnd.seed(seed)
                a = s.on()
                s.w.lossy = {s.hosts[a]: 0.7}
                s.w.lan_bytes = 300
                s.kill('v1')
                s.w.dead |= {s.hosts[x] for x in ('w2', 'w3', 'w4')}
                self.assertIsNotNone(s.tick(300, until=lambda: s.said('OWN-QUALITY-FAIL')))
                self.assertLessEqual(s.tick(300, until=lambda: s.on() not in (a, None) and s.lan()) or 999, 75)
                self.assertEqual(s.said('OWN-SIGNAL-HELD'), [])

    def test_d_a_late_success_ends_the_retry(self):
        """Codex r2 #6: the old server answers again while the next one is tried - no second try; r2 #5: a signal nobody acted on is free"""
        hf = {'sig': [1, 2], 'qs': {'t2': [0, 2, 1]}}
        H.signal_unused(hf, 't2')
        self.assertEqual(hf, {'sig': [1], 'qs': {'t2': [0, 2, 0]}})
        s = self.sim(m=1, r=1, settings={'provider_failover': 0})
        a = s.on()
        s.w.lossy = {s.hosts[a]: 0.7}
        s.w.lan_bytes = 300
        s.kill('v1')
        s.w.dead |= {s.hosts['w%d' % i] for i in range(2, 11)}
        self.assertIsNotNone(s.tick(300, until=lambda: s.said('OWN-QUALITY-FAIL')))
        s.w.lossy = {}  # the way is good again
        s.tick(200)
        self.assertLessEqual(sum('OWN-QUALITY-FAIL' in x and 'signal=yes' in x for x in s.journal()), 2)
        self.assertEqual(s.on(), a)

    def test_c_nobody_answers(self):
        """Codex r1 #1: every other server silent - the bad one is not left again and again"""
        s = self.sim(m=1, r=1, settings={'provider_failover': 0})
        a = s.on()
        s.w.lossy = {s.hosts[a]: 0.7}
        s.w.lan_bytes = 300
        s.kill('v1')
        s.w.dead |= {s.hosts['w%d' % i] for i in range(2, 11)}
        s.tick(1500)
        self.assertLessEqual(sum('OWN-QUALITY-FAIL' in x and 'signal=yes' in x for x in s.journal()), H.AGAIN_TRIES + 2)


if __name__ == '__main__':
    unittest.main()
