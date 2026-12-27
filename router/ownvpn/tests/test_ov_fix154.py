# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-154 (matrix of 153 on the MT3000, 24.12.2026): 70 % loss, no other server of the main provider and no OpenVPN - the site signal came in time
(34-41 s) but said signal=none beside a LIVE reserve provider; the LAN stood until the server fell silent (76 and 133 s)."""
import sys
import unittest

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'files/usr/lib/homensai-ov/py'))
import ov_ctl  # noqa: E402
import ov_online  # noqa: E402
import ov_world150 as W  # noqa: E402
from test_ov_fix150 import LUA, lua, norm  # noqa: E402


class LossOntoTheReserve(unittest.TestCase):
    def one(self, seed, failover=1, loss=0.7, ticks=180):
        s = W.Sim(q=0, r=1, n=3, m=1, record=LUA is not None, settings={'provider_failover': failover, 'return_primary': 'always'})
        try:
            s.w.busy, s.w.tcp, s.w.lan_bytes = 5, True, 300
            s.w.rnd.seed(seed)
            a = s.on()
            self.assertEqual(a[:1], 'w')
            s.w.dead |= {h for i, h in s.hosts.items() if i[:1] in 'wv' and i != a}  # nothing else of the main provider answers
            s.tick(60)  # known by the background checks
            if s.on() != a:
                return None
            s.w.lossy = {s.hosts[a]: loss}
            t = s.tick(ticks, until=lambda: (s.on() or '')[:1] == 'p')
            dark = 0
            if t is not None:
                for _ in range(100):
                    s.tick(1)
                    dark += not s.lan()
            self.assertEqual(s.probs, [])
            if LUA is not None:
                for c, r in zip(s.calls, lua('replay', s.calls)):
                    self.assertEqual(norm(r['r']), norm(c['out']), c['fn'])
            return t, (s.on() or '')[:1], dark, [x for x in s.journal() if 'OWN-PROVIDER-FAILOVER ' in x and 'why=loss' in x]
        finally:
            s.end()

    def test_the_live_reserve_takes_the_lan(self):
        got = [x for x in (self.one(i) for i in range(6)) if x is not None]
        self.assertGreaterEqual(len(got), 3)
        for t, on, dark, _said in got:
            self.assertIsNotNone(t, got)
            self.assertLessEqual(t, 60, got)
            self.assertEqual((on, dark), ('p', 0), got)  # it stays there while the main one is lossy
        self.assertTrue(any(x[3] for x in got), got)

    def test_failover_off_keeps_the_owner_s_word(self):
        got = [x for x in (self.one(i, failover=0) for i in range(2)) if x is not None]
        self.assertTrue(all(x[0] is None for x in got), got)

    def test_half_the_packets_is_not_left(self):
        got = [x for x in (self.one(i, loss=0.4, ticks=120) for i in range(3)) if x is not None]
        self.assertTrue(all(x[0] is None for x in got), got)

    def test_the_question_counts_the_reserve_only_when_asked(self):
        model = {'channels': [{'id': 'c1', 'role': 'pair', 'active': 't1', 'members': ['t1', 'v1'], 'reserve': {'members': ['t5']}}]}
        pr = {'t1': {'ok': True, 'ready': False}, 'v1': {'ok': False}, 't5': {'ok': True, 'ready': 2.0}}
        self.assertEqual([ov_ctl.signal_other(model, {}, 't1', pr, x) for x in (False, True)], [False, True])
        pr['t5']['ready'] = False
        self.assertFalse(ov_ctl.signal_other(model, {}, 't1', pr, True))


class Names(unittest.TestCase):
    """the names go through the lossy tunnel too: most of the six pages have no address"""
    def noyes(self, *checks):
        m = {}
        for i, (ok, net, dns, addr_ok) in enumerate(checks):
            ov_online.note(m, 't1', 't1', 's1', 'i1', 'full', {'ok': ok, 'asked': 6, 'net': net, 'dns': dns, 'addr': 2, 'addr_net': 2 - addr_ok, 'addr_ok': addr_ok}, 5000, 5 * i)
        at = 5 * (len(checks) - 1)
        return ov_online.stamp({'t1': {'ok': True}}, m, {'t1': 'i1'}, at + 1, ov_online.cfg({}))['t1'].get('noyes')

    def test_heavy_loss_without_names(self):
        self.assertEqual(self.noyes((0, 1, 5, 0), (1, 1, 4, 0), (0, 0, 6, 0), (1, 1, 4, 0), (0, 0, 6, 0), (0, 0, 6, 0)), 26.0)

    def test_all_checks_blocked_says_nothing(self):
        self.assertIsNone(self.noyes(*[(0, 0, 6, 0)] * 8))  # the LAN may work through it: never left for that

    def test_an_address_that_replies_keeps_the_tunnel(self):
        self.assertIsNone(self.noyes((0, 1, 5, 1), (1, 1, 4, 1), (0, 0, 6, 1)))


if __name__ == '__main__':
    unittest.main()
