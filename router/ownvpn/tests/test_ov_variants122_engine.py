# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-122 (owner 04.12): the controller walks the owner's ORDER of the variants. The model is built by op variants / apply_variants
(Proton WireGuard + Proton OpenVPN as the pair, Nord WireGuard + Nord OpenVPN as the reserve tier) and the existing provider level (ov_provctl) runs on
it unchanged: the pair is exhausted -> the reserve tier takes the LAN (VPN-OWN-560 why walk) -> the pair answers steadily -> the way back (563).
Every call is replayed on the Lua twin."""
import copy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov' / 'py'))
import ov_codes  # noqa: E402
import ov_model  # noqa: E402
import ov_provctl as PC  # noqa: E402
import ov_stateful111 as H  # noqa: E402
import test_ov_prov111 as T  # noqa: E402

C = ov_codes.code
R = T.R


def ordered(order):
    """H.model_two(3, 2, 2, 1) (Nord t1 + v1, Proton t3 + v2) without its default reserve, with the owner's order applied and the reserve attached"""
    m = H.model_two(3, 2, 2, 1)
    m['channels'][0].pop('reserve', None)
    m.pop('providers', None)
    m2, why = R('ov_prov.apply_variants', m, order)
    assert why is None, why
    return R('ov_prov.attach_reserve', m2, 0, 1)


def V(p, k):
    return {'provider': p, 'proto': k}


ORDER = [V('proton', 'wg'), V('proton', 'ovpn'), V('nordvpn', 'wg'), V('nordvpn', 'ovpn')]


class Walk(unittest.TestCase):
    def test_the_model_of_the_order(self):
        m = ordered(ORDER)
        c = m['channels'][0]
        self.assertEqual((c['members'], c['primary'], c['tier2']), (['t3', 'v2'], 't3', ['t1', 'v1']))
        self.assertEqual((c['reserve']['members'], c['reserve']['primary'], c['reserve']['provider']), (['t1', 'v1'], 't1', 'nordvpn'))

    def test_the_pair_fails_the_third_variant_takes_the_lan_and_the_way_back(self):
        m = ordered(ORDER)
        st = {'fails': {'t3': 3, 'v2': 3}, 'walk_ep': {'t3': 100, 'v2': 100}, 'failed_at': {'t3': {'p1': 101, 'p2': 111}}}
        f = {'ovpn_next': {'v2': False}, 'reserve': {'ovpn_next': {'v1': True}}}
        pr = T.probes(t3=False, v2=False, t1=True, v1=False)
        a, st = T.tick(m, st, pr, 200, T.CFG, None, f)
        self.assertEqual((a['do'], a['code'], a['tunnel'], a['why'], a['tier']), ('tier', C('OWN-PROVIDER-FAILOVER'), 't1', 'walk', 'reserve'))
        m = R('ov_model.switch_tier', m, 'c1', 't1')[0]
        st = R('ov_provctl.clear_ev', st)
        # the pair answers again: back to the 1st variant after the steady window, never sooner
        m, st, acts = T.run_until(m, st, 201, 500, T.probes(t3=True, v2=False, t1=True, v1=False), facts=f, stop=lambda a, s: a.get('do') == 'tier')
        t, a = acts[-1]
        self.assertEqual((a['code'], a['why'], a['tunnel']), (C('OWN-PROVIDER-RETURN'), 'steady', 't3'))
        self.assertGreaterEqual(t - 201, T.CFG['provider_return_after'])
        self.assertEqual(ov_model._by_id(m['channels'], 'c1')['active'], 't3')  # run_until switches the model after the act, as the daemon does

    def test_the_second_variant_is_the_bridge_inside_the_pair(self):
        # the 1st variant (Proton WireGuard) dies, the 2nd (Proton OpenVPN) answers: the pair's own golden rule / bridge moves there, no tier move
        m = ordered(ORDER)
        st = {}
        pr = T.probes(t3=False, v2=True, t1=True, v1=False)
        m, st, acts = T.run_until(m, st, 1000, 1100, pr)
        tiers = [x for _t, x in acts if x.get('do') == 'tier']
        self.assertEqual(tiers, [], 'the reserve tier is not taken while the pair has a live channel')

    def test_without_an_order_the_default_is_untouched(self):
        m = T.base()
        self.assertNotIn('tier2', m['channels'][0])
        st = {'fails': {'t1': 3, 'v1': 3}, 'walk_ep': {'t1': 100, 'v1': 100}, 'failed_at': {'t1': {'w1': 101, 'w2': 111, 'w3': 121}}}
        f = {'ovpn_next': {'v1': False}, 'reserve': {'ovpn_next': {'v2': True}}}
        a, st = T.tick(m, st, T.probes(t1=False, v1=False, t3=True), 200, T.CFG, None, f)
        self.assertEqual((a['do'], a['tunnel'], a['why']), ('tier', 't3', 'walk'))


class WalkTwin(unittest.TestCase):
    def test_lua_replays_every_call(self):
        R.calls = []
        res = unittest.TestResult()
        unittest.TestLoader().loadTestsFromTestCase(Walk).run(res)
        self.assertTrue(res.wasSuccessful(), res.failures + res.errors)
        self.assertGreater(len(R.calls), 100)
        self.assertEqual(H.lua_replay(R.calls), [])


if __name__ == '__main__':
    unittest.main()
