# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-120 (owner 04.12 «Proton основной, Nord резерв - постоянно»): the PREFERRED reserve provider.
  op provider_prefer {provider, on} (ov_servers.edit; only the reserve provider; model['providers'] entry 'prefer' -> attach_reserve
  c['reserve']['prefer']) and ov_provctl._prefer_reserve:
  - both providers answer: the reserve takes the LAN after provider_return_after s of steady answers (VPN-OWN-560 why prefer), never sooner,
    and keeps it (no way back while it answers: the move is held like the owner's one);
  - without the flag nothing moves (the -111 behaviour);
  - the preferred one dies: the main provider takes the LAN at once (reserve_dead), the preferred one comes again only after TWICE the window;
  - the owner moves back by hand: the preferred one waits PREF_HOLD s;
  - set_reserve keeps the flag for the same reserve provider.
Python is the reference; every call is replayed on the Lua twin."""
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


def preferred():
    m = T.base()
    m['channels'][0]['reserve']['prefer'] = True
    return m


class Prefer(unittest.TestCase):
    def test_the_reserve_takes_the_lan_after_the_window_and_keeps_it(self):
        m, st = preferred(), {}
        pr = T.probes(t1=True, v1=False, t3=True)
        m, st, acts = T.run_until(m, st, 1000, 1600, pr, stop=lambda a, s: a.get('do') == 'tier')
        t, a = acts[-1]
        self.assertEqual((a['do'], a['code'], a['tunnel'], a['why'], a['tier']), ('tier', C('OWN-PROVIDER-FAILOVER'), 't3', 'prefer', 'reserve'))
        self.assertEqual((a['from'], a['from_provider'], a['to_provider']), ('t1', 'nordvpn', 'proton'))
        self.assertGreaterEqual(t - 1000, T.CFG['provider_return_after'])   # never sooner than the window of steady answers
        self.assertLess(t - 1000, T.CFG['provider_return_after'] + 15)
        self.assertEqual(ov_model._by_id(m['channels'], 'c1')['active'], 't3')
        st = R('ov_provctl.clear_ev', st)
        # it keeps the LAN: both answering for a long time = no way back (the move is held like the owner's one)
        m, st, acts = T.run_until(m, st, t + 1, t + 3000, pr)
        self.assertEqual([x for _t, x in acts if x.get('do') == 'tier'], [])
        self.assertEqual(ov_model._by_id(m['channels'], 'c1')['active'], 't3')

    def test_without_the_flag_nothing_moves(self):
        m, st = T.base(), {}
        pr = T.probes(t1=True, v1=False, t3=True)
        m, st, acts = T.run_until(m, st, 1000, 2000, pr)
        self.assertEqual([x for _t, x in acts if x.get('do') == 'tier'], [])
        self.assertEqual(ov_model._by_id(m['channels'], 'c1')['active'], 't1')

    def test_a_reserve_that_flaps_never_takes_the_lan(self):
        m, st = preferred(), {}
        n = [0]

        def flap(t, model, state):  # answers 100 s, silent 20 s: never 120 s steady
            n[0] += 1
            return T.probes(t1=True, v1=False, t3=(t % 120) < 100)
        m, st, acts = T.run_until(m, st, 1000, 1700, flap)
        self.assertEqual([x for _t, x in acts if x.get('do') == 'tier'], [])

    def test_the_preferred_one_dies_then_comes_back_after_twice_the_window(self):
        m, st = preferred(), {}
        m, st, acts = T.run_until(m, st, 1000, 1600, T.probes(t1=True, v1=False, t3=True), stop=lambda a, s: a.get('do') == 'tier')
        t0 = acts[-1][0]
        st = R('ov_provctl.clear_ev', st)
        # the preferred reserve dies (3 failed probes): the main provider takes the LAN at once
        m, st, acts = T.run_until(m, st, t0 + 1, t0 + 400, T.probes(t1=True, v1=False, t3=False), stop=lambda a, s: a.get('do') == 'tier')
        t1, a = acts[-1]
        self.assertEqual((a['code'], a['why'], a['tunnel']), (C('OWN-PROVIDER-RETURN'), 'reserve_dead', 't1'))
        self.assertEqual(ov_model._by_id(m['channels'], 'c1')['active'], 't1')
        st = R('ov_provctl.clear_ev', st)
        # it answers again: not before twice the window (240 s) of steady answers after the death
        m, st, acts = T.run_until(m, st, t1 + 1, t1 + 900, T.probes(t1=True, v1=False, t3=True), stop=lambda a, s: a.get('do') == 'tier')
        t2, a = acts[-1]
        self.assertEqual((a['why'], a['tunnel']), ('prefer', 't3'))
        self.assertGreaterEqual(t2 - t1, 2 * T.CFG['provider_return_after'])

    def test_the_owner_moving_back_by_hand_is_respected(self):
        m, st = preferred(), {}
        pr = T.probes(t1=True, v1=False, t3=True)
        m, st, acts = T.run_until(m, st, 1000, 1600, pr, stop=lambda a, s: a.get('do') == 'tier')
        t0 = acts[-1][0]
        st = R('ov_provctl.clear_ev', st)
        # the owner presses «Switch here» on the main provider's card (the manual file {tier: primary})
        a, st = T.tick(m, st, pr, t0 + 200, T.CFG, None, {'manual': {'tier': 'primary', 'tunnel': 't1'}})
        self.assertEqual((a['do'], a['why'], a['tier'], a['tunnel']), ('tier', 'owner', 'primary', 't1'))
        m = R('ov_model.switch_tier', m, 'c1', 't1')[0]
        st = R('ov_provctl.clear_ev', st)
        m, st, acts = T.run_until(m, st, t0 + 201, t0 + 201 + 3000, pr)
        self.assertEqual([x for _t, x in acts if x.get('do') == 'tier'], [], 'PREF_HOLD: the preferred reserve waits an hour')
        m, st, acts = T.run_until(m, st, t0 + 201 + 3000, t0 + 201 + 4200, pr, stop=lambda a, s: a.get('do') == 'tier')
        self.assertEqual(acts[-1][1].get('why'), 'prefer')

    def test_switching_the_preference_off_ends_its_hold(self):
        # Nano a121 X1: the hold the preference set (prov manual) ends with the preference - the usual steady way back works again
        m, st = preferred(), {}
        pr = T.probes(t1=True, v1=False, t3=True)
        m, st, acts = T.run_until(m, st, 1000, 1600, pr, stop=lambda a, s: a.get('do') == 'tier')
        t0 = acts[-1][0]
        st = R('ov_provctl.clear_ev', st)
        m = copy.deepcopy(m)
        m['channels'][0]['reserve'].pop('prefer')
        m, st, acts = T.run_until(m, st, t0 + 1, t0 + 600, pr, stop=lambda a, s: a.get('do') == 'tier')
        a = acts[-1][1]
        self.assertEqual((a['code'], a['why'], a['tunnel']), (C('OWN-PROVIDER-RETURN'), 'steady', 't1'))

    def test_an_owner_move_back_in_the_plain_form_waits_pref_hold(self):
        # Nano a121 X2: the owner moves the pair to a main member by the plain form (no controller act): the preferred reserve waits an hour
        m, st = preferred(), {}
        pr = T.probes(t1=True, v1=False, t3=True)
        m, st, acts = T.run_until(m, st, 1000, 1600, pr, stop=lambda a, s: a.get('do') == 'tier')
        t0 = acts[-1][0]
        st = R('ov_provctl.clear_ev', st)
        m = R('ov_model.switch_tier', m, 'c1', 't1')[0]
        m, st, acts = T.run_until(m, st, t0 + 300, t0 + 300 + 3000, pr)
        self.assertEqual([x for _t, x in acts if x.get('do') == 'tier'], [])
        m, st, acts = T.run_until(m, st, t0 + 300 + 3000, t0 + 300 + 4400, pr, stop=lambda a, s: a.get('do') == 'tier')
        self.assertEqual(acts[-1][1].get('why'), 'prefer')

    def test_set_reserve_keeps_the_flag(self):
        m = T.base()
        m['providers'] = [{'name': 'proton', 'role': 'reserve', 'prefer': True}]
        m2, _code = R('ov_prov.set_reserve', m, 'proton', None)
        self.assertEqual(m2['providers'], [{'name': 'proton', 'role': 'reserve', 'prefer': True}])
        a = R('ov_prov.attach_reserve', copy.deepcopy(m2), 0, 1)
        self.assertIs(a['channels'][0]['reserve'].get('prefer'), True)
        m3, _code = R('ov_prov.set_reserve', m2, 'proton', 2)  # a plan change keeps it too
        self.assertIs(m3['providers'][0].get('prefer'), True)
        m4, _code = R('ov_prov.set_reserve', m2, None, None)
        self.assertEqual(m4.get('providers', []), [])


class PreferTwin(unittest.TestCase):
    def test_lua_replays_every_call(self):
        loader = unittest.TestLoader()
        R.calls = []
        res = unittest.TestResult()
        loader.loadTestsFromTestCase(Prefer).run(res)
        self.assertTrue(res.wasSuccessful(), res.failures + res.errors)
        self.assertGreater(len(R.calls), 500)
        self.assertEqual(H.lua_replay(R.calls), [])


if __name__ == '__main__':
    unittest.main()
