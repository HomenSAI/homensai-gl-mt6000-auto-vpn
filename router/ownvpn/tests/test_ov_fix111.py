# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111: the fixes of the three lower-severity defects of the final Fable review of -110 (private/fix-a1270/golden-hunt/
STAGE4-FABLE.ru.md; the reproducers in test_ov_fable110 are normal tests now). Both twins: the same inputs on Python and on the Lua twin
(ov_driver_fix111.lua for single calls, ov_driver_stateful110.lua for the recorded stateful runs), plus the stateful harness checks.
  F5  owner 01.12 option A «проба моста»: bridge on + test off, while the OpenVPN carrier's untried host waits for its pacing: ONE
      tried WireGuard server per OpenVPN gap as a bridge probe (outside the walk memory and 203 tried); no later round (I-ROUND /
      I-PROBE on seed 1172); bridge off / test on: the kill switch holds; golden95 bridge_on_revive keeps its bridge
  F6  order: a LANE in the list order goes on after its failed (active) server with the wrap, from EVERY place of the list (like the pair)
  F7  G9: the walk-end latch ovdone is on flash with the episode it names (ov_persist TIMES 'm': moved by restore / reage / freeze like
      walk_ep, dropped with an ended episode, urgent to write); an old file without it restores as before; the harness's I-ONCE"""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ov_stateful110 as S  # noqa: E402  (first: it puts the module's py/ on the path)
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_lane110 as L  # noqa: E402
import ov_persist as PE  # noqa: E402

C = ov_codes.code
TWIN = unittest.skipUnless(S.LUA, 'lua5.1 missing (the gate image has it)')


def lua_calls(calls):
    """-> the Lua twin's results of [{mod, fn, args, nret}] (each a list of the returned values)"""
    r = subprocess.run([S.LUA, str(HERE / 'ov_driver_fix111.lua'), str(S.LIBLUA)], input=json.dumps({'calls': calls}),
                       capture_output=True, text=True, encoding='utf-8', timeout=300, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0 or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def py_call(c):
    mod = {'ov_ctl': ov_ctl, 'ov_persist': PE}[c['mod']]
    r = getattr(mod, c['fn'])(*json.loads(json.dumps(c['args'])))
    return list(r) if isinstance(r, tuple) else [r]


# ---- F5 ---------------------------------------------------------------------------------------------------------------------------
F5_SPEC = {'seed': 1172, 'n': 6, 'm': 4, 'ticks': 535, 'bridge': 'on', 'carrier': 'v1', 'test': 'off',
           'events': [[32, 'powercut', None], [218, 'wg_all', 'dead'], [287, 'ov_dead', 2], [415, 'ov_all', 'dead']]}


def f5_call(tried, test='off', bridge='on'):
    """every member dead, the OpenVPN carrier v1's untried host waits for the account's login gap (a pacing wait); t1's servers s1..s3:
    `tried` of them failed in its open walk"""
    m = S.model_pair(3)
    m['channels'][0]['active'] = 'v1'
    st = {'fails': {'v1': 5, 't1': 5}, 'walk_ep': {'v1': 900, 't1': 900}, 'dead_since': 900,
          'failed_at': {'t1': {'s%d' % i: 900 + 6 * i for i in range(1, tried + 1)}}}
    f = {'ovpn_next': {'v1': False}, 'ovpn_wait': {'v1': [C('OWN-OVPN-LOGIN-GAP'), 1050]}, 'ovpn_fresh': {'v1': True},
         'ovpn_untried': {'v1': True}}
    return {'mod': 'ov_ctl', 'fn': 'decide', 'nret': 2,
            'args': [m, st, {'t1': {'ok': False}, 'v1': {'ok': False}}, 1000, {'bridge': bridge, 'return_primary': 'never', 'test': test},
                     None, f]}


def f5_after(ok):
    """after() of the bridge probe chosen by f5_call(3) (the tried server again)"""
    act, st = py_call(f5_call(3, 'off'))
    return {'mod': 'ov_ctl', 'fn': 'after', 'args': [st, act, ok, 1000, {'bridge': 'on', 'return_primary': 'never'}]}


def f5_trans():
    """ov_trans: the pair's walk-exhausted record after a WireGuard attempt, a bridge probe (probe=true) and one OpenVPN host try"""
    C2 = C
    view = {'wan': 'up', 'bridge': None, 'channels': {'c1': {'carrier': 'v1', 'members': ['t1', 'v1'], 'ok': True}},
            'tunnels': {'t1': {'server': 's1', 'proto': 'wg'}, 'v1': {'server': 'h1', 'proto': 'ovpn'}}}
    return [('observe', [10, view]), ('feed', [11, 11, C2('OWN-PROBE-FAIL'), [['tunnel', 'v1']]]),
            ('feed', [12, 12, C2('OWN-SERVER-CHANGE'), [['tunnel', 't1'], ['server', 's2'], ['phase', 'ROLLED-BACK'], ['probe', True]]]),
            ('feed', [13, 13, C2('OWN-SERVER-CHANGE'), [['tunnel', 't1'], ['server', 's3'], ['phase', 'ROLLED-BACK']]]),
            ('feed', [20, 20, C2('OWN-OVPN-HOST-TRY'), [['tunnel', 'v1'], ['n', 1], ['ok', False]]])]


class F5(unittest.TestCase):
    """owner 01.12 ~07:00, option A «проба моста»: with the bridge ON and the continuous test OFF, while the OpenVPN carrier's untried
    host waits for its pacing, ONE tried WireGuard server per OpenVPN gap may be tried again as a bridge probe - outside the walk memory
    and 203 tried; an answer carries the LAN as the bridge (golden95 bridge_on_revive)"""
    def test_f5_one_bridge_probe_per_openvpn_gap(self):
        act, st = py_call(f5_call(3, 'off'))
        self.assertEqual((act['do'], act.get('tunnel'), act.get('probe')), ('server', 't1', True))
        self.assertEqual(st['bprobe'], {'t1': 1050})  # the gap = the OpenVPN wait's retry_at
        c = f5_call(3, 'off')
        c['args'][1] = dict(c['args'][1], bprobe={'t1': 1050})
        act2 = py_call(c)[0]  # the same gap: the kill switch holds with the OpenVPN wait
        self.assertEqual((act2['do'], act2['code'], act2.get('rule')), ('none', C('OWN-OVPN-LOGIN-GAP'), 'ovpn_login_gap'))
        c['args'][6] = dict(c['args'][6], ovpn_wait={'v1': [C('OWN-OVPN-LOGIN-GAP'), 1170]})
        self.assertTrue(py_call(c)[0].get('probe'))  # the next gap: one more probe
        act = py_call(f5_call(3, 'on'))[0]  # the continuous test replaces the WireGuard later rounds: no probe
        self.assertEqual((act['do'], act['code'], act.get('rule')), ('none', C('OWN-OVPN-LOGIN-GAP'), 'ovpn_login_gap'))

    def test_f5_a_failed_probe_is_outside_the_walk_memory(self):
        before = f5_after(False)['args'][0]
        s = py_call(f5_after(False))[0]
        self.assertEqual(s['failed_at'], before['failed_at'])
        self.assertEqual((s.get('strikes'), s.get('blocked')), ({}, {}))
        self.assertIn(f5_after(False)['args'][1]['server'], s['cool'])  # only the short skip

    def test_f5_a_probe_is_no_tried_in_203(self):
        import ov_trans
        t = ov_trans.new()
        for fn, a in f5_trans():
            getattr(ov_trans, fn)(t, *a)
        o = t['open']['c1']
        self.assertEqual((o['tried'], o['wg'], o['ov']), (2, 1, 1))  # s3 and the host; the probe of s2 is no tried

    @TWIN
    def test_f5_trans_twin(self):
        import ov_trans
        t = ov_trans.new()
        for fn, a in f5_trans():
            getattr(ov_trans, fn)(t, *a)
        lo = lua_calls([{'mod': 'ov_trans', 'chain': [[fn, a] for fn, a in f5_trans()]}])[0][0]
        self.assertEqual({k: lo['open']['c1'][k] for k in ('tried', 'wg', 'ov')}, {k: t['open']['c1'][k] for k in ('tried', 'wg', 'ov')})

    def test_f5_an_untried_wireguard_server_still_goes_meanwhile_with_the_bridge_on(self):
        """owner 27.11 decision 2 / F95G-03: with the bridge ON the dead other member's UNTRIED servers are walked meanwhile"""
        for test in ('off', 'on'):
            act = py_call(f5_call(2, test))[0]
            self.assertEqual((act['do'], act.get('tunnel'), act.get('server')), ('server', 't1', 's3'), test)

    def test_f5_bridge_off_unchanged_the_kill_switch_holds_for_the_ovpn_walk(self):
        for tried in (2, 3):
            act = py_call(f5_call(tried, 'off', 'off'))[0]
            self.assertEqual((act['do'], act['code']), ('none', C('OWN-OVPN-LOGIN-GAP')), tried)

    def test_f5_stateful_seed_1172_and_its_mirrors_keep_i_round(self):
        for sp in (F5_SPEC, dict(F5_SPEC, seed='F5-test-on', test='on'), dict(F5_SPEC, seed='F5-bridge-off', bridge='off'),
                   dict(F5_SPEC, seed='F5-gap60', ocfg={'login_gap': 60}), dict(F5_SPEC, seed='F5-gap120', ocfg={'login_gap': 120})):
            r = S.run_spec(sp)
            self.assertEqual([p for p in r.problems if p[0] in ('I-ROUND', 'I-PROBE', 'I-NODIRECT', 'I-GONE')], [], sp['seed'])

    @TWIN
    def test_f5_twin(self):
        calls = [f5_call(t, test, b) for t in (2, 3) for test in ('off', 'on') for b in ('on', 'off')] + [f5_after(False), f5_after(True)]
        lo = lua_calls(calls)
        for c, x in zip(calls, lo):
            self.assertEqual(S._norm(py_call(c)), S._norm(x), (c['fn'], c['args'][1].get('failed_at') if c['fn'] == 'decide' else c['args'][2]))
        r = S.Run(F5_SPEC, record=True).run()
        self.assertIsNone(S.lua_replay(r))


# ---- F6 ---------------------------------------------------------------------------------------------------------------------------
def lane_run(start, k=5, record=False, order='list'):
    r = L.LaneRun({'n': 3, 'k': k, 'ticks': 300, 'bridge': 'off', 'events': [[30, 'l_all', 'dead']], 'start': start, 'order': order},
                  record=record)
    return r.run()


def f6_call(active, order='list', blocked=None, old=None):
    m = L.model(3, 5)
    m['tunnels'][1]['active'] = active
    cfg = ov_ctl._cfg({'server_order': order, 'bridge': 'off'})
    return {'mod': 'ov_ctl', 'fn': '_lane_select', 'nret': 1,
            'args': [m, ov_ctl._st({}), 't2', 1000, cfg, blocked or {}, [], False, old]}


class F6(unittest.TestCase):
    def test_f6_a_lane_in_the_list_order_from_every_place_of_the_list(self):
        for k in (3, 5):
            for start in range(k):
                r = lane_run(start, k)
                self.assertEqual(L.lchk_l_order(r), [], (k, start))
                self.assertEqual(sorted(x[1] for x in r.lane_attempts[:k - 1]), sorted('l%d' % i for i in range(1, k + 1)
                                                                                      if i != start + 1), (k, start))

    def test_f6_the_next_server_after_the_active_one_with_the_wrap(self):
        for active, want in (('l1', 'l2'), ('l3', 'l4'), ('l5', 'l1')):
            self.assertEqual(py_call(f6_call(active))[0]['to'], want, active)
        self.assertEqual(py_call(f6_call('l3', blocked={'l4': 2000}))[0]['to'], 'l5')  # a blocked one is skipped, the order kept
        self.assertEqual(py_call(f6_call('l5', blocked={'l1': 2000}))[0]['to'], 'l2')  # the wrap past a blocked one
        self.assertEqual(py_call(f6_call('l3', old=['l4']))[0]['to'], 'l5')  # R82-06: an old failure only after the others
        self.assertEqual(py_call(f6_call('l3', order='fast'))[0]['to'], 'l1')  # «самые быстрые»: not the list rule (unchanged)

    @TWIN
    def test_f6_twin(self):
        calls = [f6_call(a) for a in ('l1', 'l3', 'l5')] + [f6_call('l3', blocked={'l4': 2000}), f6_call('l5', blocked={'l1': 2000}),
                                                          f6_call('l3', old=['l4']), f6_call('l3', order='fast')]
        lo = lua_calls(calls)
        for c, x in zip(calls, lo):
            self.assertEqual(S._norm(py_call(c)), S._norm(x), c['args'][0]['tunnels'][1]['active'])
        for start in (1, 3):
            self.assertIsNone(S.lua_replay(lane_run(start, record=True)), start)


# ---- F7 ---------------------------------------------------------------------------------------------------------------------------
F7_SPEC = {'seed': 'F7', 'n': 3, 'm': 2, 'ticks': 500, 'bridge': 'off', 'carrier': 't1', 'test': 'on',
           'events': [[30, 'wg_all', 'dead'], [30, 'ov_all', 'dead'], [200, 'powercut', None]]}
A12_SPEC = {'seed': 'A12', 'n': 1, 'm': 1, 'ticks': 400, 'bridge': 'off', 'carrier': 't1', 'test': 'off',
            'events': [[30, 'wg_all', 'dead'], [30, 'ov_all', 'dead']]}
ST7 = {'walk_ep': {'v1': 400, 't1': 380}, 'ovdone': {'v1': 400}, 'failed_at': {'t1': {'s1': 390}}, 'dead_since': 380}


def f7_calls():
    snap = PE.snapshot(ST7, {})
    saved = PE.file(snap, 'b0', 500, None, False)
    old = dict(saved, ctl={k: v for k, v in saved['ctl'].items() if k != 'ovdone'})  # a file written before -111
    synced = dict(saved, wall=1800000000)
    return [{'mod': 'ov_persist', 'fn': 'snapshot', 'args': [ST7, {}]},
            {'mod': 'ov_persist', 'fn': 'change', 'args': [PE.snapshot(dict(ST7, ovdone={}), {}), snap]},
            {'mod': 'ov_persist', 'fn': 'restore', 'nret': 2, 'args': [saved, 'b1', 30, None, False, {}]},
            {'mod': 'ov_persist', 'fn': 'restore', 'nret': 2, 'args': [old, 'b1', 30, None, False, {}]},
            {'mod': 'ov_persist', 'fn': 'restore', 'nret': 2, 'args': [synced, 'b1', 30, 1800000000 + 30 + 4000, True, {}]},
            {'mod': 'ov_persist', 'fn': 'restore', 'nret': 2, 'args': [synced, 'b1', 30, 1800000000 + 30 + 60, True, {}]},
            {'mod': 'ov_persist', 'fn': 'freeze', 'args': [json.loads(json.dumps(ST7)), 25]}]


class F7(unittest.TestCase):
    def test_f7_the_latch_comes_back_naming_the_same_episode(self):
        r = py_call(f7_calls()[2])
        ctl = r[0]['ctl']
        self.assertEqual(ctl['ovdone']['v1'], ctl['walk_ep']['v1'])  # moved by the same clock shift
        self.assertEqual(ctl['walk_ep']['v1'], 400 - 500)

    def test_f7_urgent_and_dropped_with_an_ended_episode(self):
        self.assertEqual(py_call(f7_calls()[1])[0], 'urgent')
        long_off = py_call(f7_calls()[4])
        self.assertNotIn('ovdone', long_off[0]['ctl'])  # the power was off longer than failed_memory: the episodes and their latch end
        short = py_call(f7_calls()[5])[0]['ctl']
        self.assertEqual(short['ovdone']['v1'], short['walk_ep']['v1'])
        fr = py_call(f7_calls()[6])[0]
        self.assertEqual((fr['ovdone']['v1'], fr['walk_ep']['v1']), (425, 425))  # the WAN freeze moves both

    def test_f7_an_old_file_without_the_latch_restores_as_before(self):
        snap, info = py_call(f7_calls()[3])
        self.assertNotIn('ovdone', snap['ctl'])
        self.assertEqual(info['code'], 'OWN-PERSIST-RESTORED')
        self.assertEqual(snap['ctl']['walk_ep']['v1'], -100)

    def test_f7_stateful_i_once(self):
        for sp in (F7_SPEC, dict(F7_SPEC, seed='F7-v1', carrier='v1'), dict(F7_SPEC, seed='F7-bridge', bridge='on'),
                   dict(F7_SPEC, seed='F7-two-cuts', events=F7_SPEC['events'] + [[350, 'powercut', None]], ticks=600),
                   A12_SPEC):  # golden A12: the end said in the tick that opens the member's episode (latch = now)
            r = S.run_spec(sp)
            self.assertEqual([p for p in r.problems if p[0] == 'I-ONCE'], [], sp['seed'])

    def test_f7_the_carriers_walk_end_latches_the_member_too(self):
        """I-ONCE on the stateful seeds 8 / 222 (-110: 159 v1 why=tried at the carrier's walk end, the pair moves to t1, then ov_said of
        the now dead member v1 says it a second time in the same episode): ov_walk_over sets ovdone with walk_done"""
        for seed in (8, 222):
            r = S.run_spec(S.gen_spec(seed))
            self.assertEqual([p for p in r.problems if p[0] == 'I-ONCE'], [], seed)
        act, st = py_call(F7_WALK_OVER)
        self.assertIn({'code': C('OWN-WALK-DONE'), 'tunnel': 'v1', 'why': 'tried'}, st['ev'])
        self.assertEqual((st['walk_done'], st['ovdone']), ('v1', {'v1': 900}))

    def test_f7_the_checker_follows_the_restored_episode_across_the_boot(self):
        """trace_conform follows the harness's walks across its boot line (the absolute clock); walk_said= carries the walk end said
        before the cut (it stays said on flash now), so the executor's later rounds after the boot (n from 1 again) are no G-OV (seed 82)"""
        r = S.run_spec(S.gen_spec(82))
        self.assertTrue(any(ln.startswith('# power cut') and 'walk_said=v1' in ln for ln in r.journal))
        self.assertEqual([x['rule'] for x in S.judge(r)], [])

    @TWIN
    def test_f7_twin(self):
        calls = f7_calls() + [F7_WALK_OVER]
        lo = lua_calls(calls)
        for c, x in zip(calls, lo):
            self.assertEqual(S._norm(py_call(c)), S._norm(x), c['fn'])
        for sp in (F7_SPEC, S.gen_spec(8), A12_SPEC):
            r = S.Run(sp, record=True).run()
            self.assertIsNone(S.lua_replay(r), sp['seed'])


def _walk_over_call():
    """the OpenVPN carrier v1 dead, its executor has no host left in the episode (no wait): its walk ends (ov_walk_over)"""
    m = S.model_pair(3)
    m['channels'][0]['active'] = 'v1'
    st = {'fails': {'v1': 5, 't1': 0}, 'walk_ep': {'v1': 900}, 'dead_since': None, 'last_switch': 0,
          'stats': {'t1': {'ring': '1' * 20, 'rtt': None, 'ok_since': 0}}}
    f = {'ovpn_next': {'v1': False}, 'ovpn_wait': {}, 'ovpn_fresh': {'v1': False}, 'ovpn_untried': {'v1': False}}
    return {'mod': 'ov_ctl', 'fn': 'decide', 'nret': 2,
            'args': [m, st, {'t1': {'ok': True}, 'v1': {'ok': False}}, 1000, {'bridge': 'off', 'return_primary': 'never'}, None, f]}


F7_WALK_OVER = _walk_over_call()


if __name__ == '__main__':
    unittest.main()
