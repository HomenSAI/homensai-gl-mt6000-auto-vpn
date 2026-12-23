# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 item 31: the P0 scenarios of the Nano matrix (failover111_p0.json, 104) as named stateful runs (ov_golden111 ->
ov_stateful111): every invariant G10-G24 + I-SESS holds; the event words the harness has no world for are listed, never silently dropped."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ov_golden111 as G  # noqa: E402
import ov_stateful111 as H  # noqa: E402


class Golden111(unittest.TestCase):
    def test_p0_scenarios(self):
        sc = G.scenarios()
        self.assertEqual(len(sc), 104)
        specs = [G.convert(x)[0] for x in sc]
        self.assertGreaterEqual(sum(1 for s in specs if s['events']), 99)  # 5 scenarios of only lane / boot words has no world here
        H.check(self, specs=specs)

    def named(self, events, want, **kw):
        # a13-146: the paths F1-F9 are judged with the silent-provider bridge off (its own path below: 562 why=silent)
        sp = dict({'seed': 'named', 'n': 3, 'm': 2, 'r': 2, 'q': 1, 'ticks': 1500, 'bridge': 'on', 'provider_bridge': 1, 'provider_bridge_silent': 0,
                   'events': events}, **kw)
        r = H.Run(sp).run()
        self.assertEqual(r.problems, [])
        got = [(m[1], m[2]) for m in r.moves]
        self.assertEqual(got[:len(want)], want, got)
        return r

    def test_named_paths(self):
        """the stand scenarios F1-F9 in the harness (spec 6.4): each path of the provider level once, every invariant judged"""
        F, R = 'OWN-PROVIDER-FAILOVER', 'OWN-PROVIDER-RETURN'
        self.named([[60, 'provider_dead', 'nord'], [700, 'provider_alive', 'nord']], [(F, 'walk'), (R, 'steady')])  # F1
        self.named([[60, 'provider_dead', 'nord'], [700, 'provider_alive', 'nord']], [(F, 'walk'), (R, 'steady')], bridge='off')  # F2
        r = self.named([[60, 'provider_dead', 'nord'], [500, 'provider_alive', 'nord'], [660, 'provider_dead', 'nord'],
                        [1000, 'provider_alive', 'nord']], [(F, 'walk'), (R, 'steady'), ('OWN-PROVIDER-RETURN-FLAP', 'flap')], ticks=1800)  # F3
        self.named([[60, 'provider_dead', 'nord'], [400, 'power_cut', None], [900, 'provider_alive', 'nord']], [(F, 'walk'), (F, 'walk')])  # F4
        r = self.named([[60, 'provider_dead', 'nord'], [61, 'provider_dead', 'proton'], [600, 'provider_alive', 'proton'],
                        [900, 'provider_alive', 'nord']], [(F, 'test'), (R, 'steady')])  # F5
        self.assertTrue(any(' VPN-OWN-566 ' in x for x in r.journal))
        r = self.named([[60, 'provider_dead', 'nord'], [61, 'reserve_down', None], [900, 'provider_alive', 'nord']], [(F, 'walk')])  # F6
        self.assertTrue(any(' VPN-OWN-568 ' in x for x in r.journal))
        self.named([[60, 'provider_dead', 'nord'], [70, 'wan_down', 60], [900, 'provider_alive', 'nord']], [(F, 'walk'), (R, 'steady')])  # F7
        self.named([[60, 'provider_dead', 'nord'], [400, 'owner_failover', 'off']], [(F, 'walk'), ('OWN-PROVIDER-FAILOVER-OFF', 'owner')])  # F9
        self.named([[60, 'provider_dead', 'nord'], [1000, 'provider_alive', 'nord']], [('OWN-PROVIDER-BRIDGE', 'bridge'), (R, 'steady')],
                   m=6, gap=120)  # 562 (owner В1)
        self.named([[60, 'provider_dead', 'nord'], [1000, 'provider_alive', 'nord']], [(F, 'walk'), (R, 'steady')], m=6, gap=120,
                   provider_bridge=0)  # the reserve as a bridge off: strictly the whole main walk first
        # a13-146 (owner 20.12 «мост сразу при молчании»): the whole main provider dead - after 2 failed main servers the reserve bridges at
        # once (562 why=silent) instead of the full move at the end of the walk; the way back after the steady window as before
        r = self.named([[60, 'provider_dead', 'nord'], [700, 'provider_alive', 'nord']], [('OWN-PROVIDER-BRIDGE', 'silent'), (R, 'steady')],
                       provider_bridge_silent=1)
        self.assertLess(r.moves[0][0] - 60, 180)
        self.named([[60, 'provider_dead', 'nord'], [700, 'provider_alive', 'nord']], [(F, 'walk'), (R, 'steady')], bridge='off',
                   provider_bridge_silent=1)  # the bridge off: never a silent bridge

    def test_skipped_words_are_only_the_known_ones(self):
        words = set()
        for x in G.scenarios():
            for w in G.convert(x)[1]:
                words.add(w.split('(')[0].strip())
        self.assertLessEqual(words, set(G.SKIP) | {'srv_dead'})


if __name__ == '__main__':
    unittest.main()
