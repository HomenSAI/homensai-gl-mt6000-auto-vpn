# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-145 (MT3000 20.12 fault matrix of -144, r1-01 reserve_dies_main_ok): a take on a check's answer that is PROVEN by
real carrying never voids the later answers of that server.

Stand: s52 was taken on the continuous test's answer (VPN-OWN-542 at 454898), carried the LAN ~110 s with its sites, then died with the whole
NordVPN (the matrix blocked it). Its take (ttake) still stood, so answer_void read that ordinary later failure as «the attempt on an answer
failed» and voided every new answer of s52 while its ~1800 s block ran: 542 s52 every ~15 s for 167 s, never taken; the Proton reserve died
meanwhile and the LAN stayed dark (119 s) until the fault ended.

  TK-1  the take is dropped once the taken server carried TAKE_PROVEN s unbroken with a fresh ACTIVE answer (readiness map «yes»)
  TK-2  behind the live reserve: after that proven carrying the server dies with its provider, the test answers it again -> it is taken
        again at once (on -144 the answer stayed void: no action)
  TK-3  a handshake-only take (no fresh active answer: ping without the sites) is NOT proven: its failure still voids the answers
        (a12-112 F3 kept)
  TK-4  the Lua twin replays every call alike
Python is the reference; the Lua twin must answer alike."""
import copy
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_model  # noqa: E402
import ov_provctl as PC  # noqa: E402
import ov_stateful111 as H  # noqa: E402

C = ov_codes.code
MODS = {'ov_ctl': ov_ctl, 'ov_provctl': PC, 'ov_model': ov_model}


class Rec:
    def __init__(self):
        self.calls = []

    def __call__(self, fn, *args):
        mod, name = fn.split('.')
        a = json.loads(json.dumps(args))
        out = getattr(MODS[mod], name)(*args)
        self.calls.append({'fn': fn, 'args': a, 'out': json.loads(json.dumps(out))})
        return out


R = Rec()
CFG = {'bridge': 'off', 'fails_needed': 3, 'provider_bridge': 0, 'provider_failover': 1, 'provider_return_after': 600,
       'provider_bridge_after': 180, 'reserve_plan': 1, 'test': 'on'}
F = {'ovpn_next': {'v1': False}, 'reserve': {'ovpn_next': {'v2': True}}}


def pr(t1=False, t1_ready=None, t3=True):
    p1 = {'ok': t1}
    if t1_ready is not None:
        p1['ready'] = t1_ready
    return {'t1': p1, 'v1': {'ok': False}, 't3': {'ok': t3, 'ready': 1}, 'v2': {'ok': False}}


def on_reserve():
    """the main provider walked and dead, the LAN on the reserve t3 (560 why=walk), t1 behind it"""
    m = H.model_two(3, 2, 2, 1)
    st = {'fails': {'t1': 3, 'v1': 3}, 'walk_ep': {'t1': 100, 'v1': 100}, 'failed_at': {'t1': {'w1': 101, 'w2': 111, 'w3': 121}},
          'blocked': {'w1': 2000, 'w2': 2000, 'w3': 2000}}
    a, st = R('ov_provctl.decide_providers', m, st, pr(), 200, CFG, None, F)
    assert (a['do'], a['tunnel']) == ('tier', 't3'), a
    m = R('ov_model.switch_tier', m, 'c1', 't3')[0]
    return m, R('ov_provctl.clear_ev', st)


def take_w2(m, st, now):
    """the test answers w2 -> taken behind the reserve; the step succeeds (t1 now on w2)"""
    st = R('ov_ctl.warm_note', st, 'w2', True, now, CFG)
    a, st = R('ov_provctl.decide_providers', m, st, pr(), now, CFG, None, F)
    assert (a.get('do'), a.get('tunnel'), a.get('server'), a.get('test'), a.get('behind')) == ('server', 't1', 'w2', True, True), a
    assert (st.get('ttake') or {}).get('w2') == now
    st = R('ov_provctl.start_pending_tier', st, a, now, CFG)
    st = R('ov_provctl.after_tier', st, a, True, now + 1, CFG, m)
    m = copy.deepcopy(m)
    ov_model._by_id(m['tunnels'], 't1')['active'] = 'w2'
    return m, R('ov_provctl.clear_ev', st)


def carry(m, st, t0, t1, ready):
    for t in range(t0, t1):
        a, st = R('ov_provctl.decide_providers', m, st, pr(True, ready), t, CFG, None, F)
        st = R('ov_provctl.clear_ev', st)
    return st


def die_with_provider(m, st, now):
    """w2 (the active server of t1) dies with the whole NordVPN, the walk tries every server: failures recorded and blocked, t1 dead"""
    st = copy.deepcopy(st)
    for i, sid in enumerate(('w2', 'w1', 'w3')):  # the walk of the new episode tried every server (the stand: all ten struck)
        st.setdefault('failed_at', {}).setdefault('t1', {})[sid] = now + i
        st['blocked'][sid] = now + 1800
    st['fails']['t1'] = 3
    st['walk_ep'] = dict(st.get('walk_ep') or {}, t1=now)
    st['dead_since'] = now + 2
    m = copy.deepcopy(m)
    ov_model._by_id(m['tunnels'], 't1')['active'] = 'w3'  # the walk's last step (the stand: s50 after s52 had carried)
    return m, st


class TK(unittest.TestCase):
    def test_tk1_proven_take_dropped(self):
        m, st = on_reserve()
        m, st = take_w2(m, st, 205)
        st = carry(m, st, 206, 230, 1)  # 24 s: not yet proven
        self.assertEqual((st.get('ttake') or {}).get('w2'), 205)
        st = carry(m, st, 230, 250, 1)
        self.assertNotIn('w2', st.get('ttake') or {})

    def test_tk2_answer_taken_again_after_proven_carrying(self):
        m, st = on_reserve()
        m, st = take_w2(m, st, 205)
        st = carry(m, st, 206, 260, 1)
        m, st = die_with_provider(m, st, 300)
        st = R('ov_ctl.warm_note', st, 'w2', True, 320, CFG)
        a, st = R('ov_provctl.decide_providers', m, st, pr(), 321, CFG, None, F)
        self.assertEqual((a.get('do'), a.get('tunnel'), a.get('server'), a.get('test')), ('server', 't1', 'w2', True))

    def test_tk3_handshake_only_take_still_voided(self):
        m, st = on_reserve()
        m, st = take_w2(m, st, 205)
        st = carry(m, st, 206, 260, False)  # the ping answers, the sites never: no fresh active answer
        self.assertEqual((st.get('ttake') or {}).get('w2'), 205)
        m, st = die_with_provider(m, st, 300)
        st = R('ov_ctl.warm_note', st, 'w2', True, 320, CFG)
        a, st = R('ov_provctl.decide_providers', m, st, pr(), 321, CFG, None, F)
        self.assertFalse(a.get('do') == 'server' and a.get('server') == 'w2' and a.get('test'), a)

    def test_tk4_lua_replays(self):
        if not H.LUA:
            self.skipTest('lua5.1 missing')
        R.calls = []
        loader = unittest.TestLoader()
        res = unittest.TestResult()
        unittest.TestSuite([loader.loadTestsFromName(n, TK) for n in
                            ('test_tk1_proven_take_dropped', 'test_tk2_answer_taken_again_after_proven_carrying',
                             'test_tk3_handshake_only_take_still_voided')]).run(res)
        self.assertTrue(res.wasSuccessful(), res.failures + res.errors)
        self.assertGreater(len(R.calls), 50)
        self.assertEqual(H.lua_replay(R.calls), [])


if __name__ == '__main__':
    unittest.main()
