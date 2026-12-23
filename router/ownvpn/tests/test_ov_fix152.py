# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-152: the three logic faults found by the random run of 23.12.2026 (the model of test_ov_fix150 with the real length of a tick):
  A  «switch here» on the tunnel that carries during a bridge: the bridge took the LAN away again (L-29 b)
  B  the reserve provider waited 60 s although a server was silent already: a failed bridge probe was not counted
  C  70 % loss with a live OpenVPN: the change of the server ran in front of the LAN"""
import sys
import unittest

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'files/usr/lib/homensai-ov/py'))
import ov_ctl  # noqa: E402
import ov_exec  # noqa: E402
import ov_provctl  # noqa: E402
import ov_world150 as W  # noqa: E402
from test_ov_fix150 import LUA, lua, norm  # noqa: E402


class Sim(unittest.TestCase):
    def twin(self, s):
        if LUA is not None:
            for c, r in zip(s.calls, lua('replay', s.calls)):
                self.assertEqual(norm(r['r']), norm(c['out']), c['fn'])

    def sim(self, **kw):
        if getattr(self, 'last', None) is not None:
            self.last.end()  # a simulation patches the executor: one at a time
        s = self.last = W.Sim(q=0, record=LUA is not None, **kw)
        self.addCleanup(s.end)
        self.addCleanup(lambda: self.twin(s))
        s.w.busy = 5
        self.addCleanup(lambda: self.assertEqual(s.probs, []))
        return s

    def test_a_the_owner_keeps_the_carrier_of_the_bridge(self):
        s = self.sim(n=2, m=2, r=1, settings={'provider_failover': 0})
        s.kill('w')
        self.assertIsNotNone(s.tick(200, until=lambda: (s.on() or '')[:1] == 'v'))
        self.assertIn('bridge', ov_exec.read_json(s.app.r('ctl.json')))
        s.app.cmd_switch('c1', 'v1')
        s.w.dead.clear()
        s.tick(400)
        self.assertEqual((s.on() or '')[:1], 'v')

    def test_a2_the_owner_takes_back_his_choice_during_the_bridge(self):
        """L-29 b: OpenVPN chosen, it dies, the bridge onto WireGuard, «switch here» on that WireGuard (Codex r1 7: at once too)"""
        for wait in (0, 30):
            s = self.sim(n=2, m=2, r=1, settings={'provider_failover': 0})
            s.app.cmd_switch('c1', 'v1')
            s.tick(60)
            s.kill('v')
            self.assertIsNotNone(s.tick(200, until=lambda: (s.on() or '')[:1] == 'w'))
            if wait:
                s.tick(wait)
            s.app.cmd_switch('c1', 't1')
            s.w.dead.clear()
            s.tick(400)
            self.assertEqual((s.on() or '')[:1], 'w')

    def test_c_heavy_loss_goes_behind_the_bridge(self):
        signals = 0
        for seed in range(40):  # missed answers leave the server too; the site signal on a tunnel that answers is the new path
            s = W.Sim(q=0, record=LUA is not None, n=6, m=1, r=1, settings={'provider_failover': 0})
            try:
                s.w.busy = 5
                s.w.rnd.seed(seed)
                a = s.on()
                s.w.lossy = {s.hosts[a]: 0.6}
                s.w.lan_bytes = 300
                s.w.dead |= {s.hosts[x] for x in ('w2', 'w3', 'w4')}
                self.assertIsNotNone(s.tick(600, until=lambda: s.on() not in (a, None)), seed)
                self.assertEqual((s.on() or '')[:1], 'v', seed)  # the live member first, not a dead server
                if not s.said('OWN-QUALITY-FAIL'):
                    continue
                signals += 1
                self.assertEqual(len((ov_exec.read_json(s.app.r('health.json')) or {}).get('sig') or []), 1, seed)  # Codex r1 1: it cost its place
                dark = 0
                for _ in range(150):
                    s.tick(1)
                    dark += not s.lan()
                    self.assertNotEqual(s.on(), a, seed)
                self.assertLessEqual(dark, 2, seed)
                self.assertEqual((s.on() or '')[:1], 'w', seed)  # and back on WireGuard, on another server
                self.assertEqual(s.probs, [])
                self.twin(s)
            finally:
                s.end()
            if signals == 2:
                return
        self.fail('no site signal in 40 runs')

    def test_d_the_reserve_after_an_outage_of_the_line(self):
        """audit LA-1: 181 s; the 180 s after the line came back forbade the confirmed reserve"""
        for outage in (60, 5):
            s = self.sim(n=6, m=2, r=1, dnsany=True, settings={'return_primary': 'always'})
            s.kill('v')
            s.tick(200)
            s.w.wan = False
            s.tick(outage)
            s.kill('w')
            s.w.wan = True
            self.assertLessEqual(s.tick(600, until=s.lan) or 999, 50)
            self.assertEqual(s.on(), 'p1')
        s = self.sim(n=6, m=2, r=1, dnsany=True, settings={'return_primary': 'always'})  # the main provider lives: nothing leaves it
        s.kill('v')
        s.tick(200)
        a = s.on()
        s.w.wan = False
        s.tick(60)
        s.w.wan = True
        s.tick(200)
        self.assertEqual(s.on(), a)

    def test_e_only_port_80_is_closed(self):
        """audit LA-3 (matrices 144-150, 10 runs of 10): live servers were left one after another"""
        s = self.sim(n=5, m=2, r=1, dnsany=True, settings={'return_primary': 'always'})
        s.tick(60)
        a = s.on()
        s.w.blocked |= {'203.0.113.%d' % i for i in range(1, 7)}
        s.tick(400)
        self.assertEqual((s.on(), s.said('OWN-SERVER-CHANGE')), (a, []))
        s.w.hole.add(s.hosts[a])  # and a tunnel that passes nothing is left as before
        self.assertIsNotNone(s.tick(60, until=lambda: s.on() not in (a, None)))

    def test_f_the_line_check_is_closed_outside_the_vpn(self):
        """audit LA-5: 900 s of a dark LAN beside tunnels that answer"""
        s = self.sim(n=5, m=2, r=1, dnsany=True, settings={'return_primary': 'always'})
        s.tick(60)
        s.app.wan_up = lambda: False
        s.kill('w')
        self.assertIsNotNone(s.tick(60, until=s.lan))
        s = self.sim(n=5, m=2, r=1, dnsany=True, settings={'provider_failover': 0})  # Codex r1 2: only OpenVPN answers (it has no RTT)
        s.tick(60)
        s.app.wan_up = lambda: False
        s.kill('w', 'p')
        self.assertIsNotNone(s.tick(60, until=s.lan))

    def test_g_the_names_follow_the_provider_in_the_same_tick(self):
        """audit LA-4: 18 field moves, the names came back up to 5.9 s after the traffic"""
        s = self.sim(n=2, m=2, r=1, settings={'return_primary': 'always'})
        s.kill('w', 'v')
        self.assertIsNotNone(s.tick(300, until=lambda: s.on() == 'p1'))
        self.assertIn('ovw2', s.w.dns_devs())


class Parts(unittest.TestCase):
    def test_b_a_silent_probe_counts_once(self):
        act = {'do': 'server', 'tunnel': 't1', 'server': 's2', 'probe': True, 'code': ov_ctl.C('OWN-SERVER-CHANGE')}
        s = ov_ctl.after({}, act, False, 1000.0, {})
        self.assertEqual(s['psil'], {'t1': {'s2': 1000.0}})
        self.assertFalse(s.get('failed_at'))
        c = {'active': 't1', 'members': ['t1', 'v1']}
        self.assertEqual(ov_provctl._silent(s, c, 995.0), 1)
        s['failed_at'], s['mute'] = {'t1': {'s2': 1005.0}}, {'t1': {'s2': 1005.0}}
        self.assertEqual(ov_provctl._silent(s, c, 995.0), 1)  # the same server is counted once
        self.assertEqual(ov_provctl._silent(s, c, 2000.0), 0)  # an earlier outage never
        s = ov_ctl.after(s, act, True, 1010.0, {})
        self.assertNotIn('psil', s)  # it answered
        s = ov_ctl.after({}, dict(act, diag=ov_ctl.C('OWN-HS-COOKIE')), False, 1000.0, {})
        self.assertNotIn('psil', s)  # a cookie is an answer


if __name__ == '__main__':
    unittest.main()
