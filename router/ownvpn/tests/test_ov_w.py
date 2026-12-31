# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module: the owner's GOLDEN RULE part two (23.11) -
- the BACKGROUND CHECK of the spare WireGuard servers (a fresh live server is applied first without a probe, a fresh dead
  one is skipped without a strike, the next probe is picked one at a time behind account guards; OpenVPN is never probed);
- the OpenVPN LANE repair (hosts of the lane through the executor's ovpn_next -> a restart of the current host -> LANE-DOWN);
- the SECOND STAGE of a lane (another protocol, setting other_protocol, default off; return after return_after).
Explicit expectations (written by hand: they FAIL on the code before the change), the shared cases file is what the Python
reference produces (gen_ov_cases_w.py), the Lua twin answers every sequence like Python (ov_driver_w.lua) and the App wiring of
the probe (ov_main.warm_step with a fake command runner) is the same in both twins (ov_driver_w2.lua)."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_w as W  # noqa: E402
import ov_codes  # noqa: E402

CASES_PATH = HERE / 'ov_cases_w.json'
CASES = json.loads(CASES_PATH.read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')
norm = __import__('test_ov_core').norm
C = ov_codes.code
CODE = re.compile(r'VPN-OWN-[0-9]+')


def roundtrip(v):
    return json.loads(json.dumps(v))


_LIVE = {}


def seqs(name):
    """A sequence run NOW on the reference code (not read from the stored file): the explicit expectations below fail on code
    without the change (the file itself and the Lua twin are checked against the reference by the two tests that read it)."""
    if name not in _LIVE:
        s = next(x for x in W.SEQS if x['name'] == name)
        _LIVE[name] = roundtrip(dict(s, out=W.run(s)))
    return _LIVE[name]


def steps(name):
    """[(now, do, tunnel, server, code, fresh)] of the answer of each tick (a lane answer when the pair stays quiet)."""
    s = seqs(name)
    out = []
    for t, o in zip(s['ticks'], s['out']):
        a = o['lane'] if o['act']['do'] == 'none' and o['lane'] else o['act']
        out.append((t['now'], a['do'], a.get('tunnel'), a.get('server'), a['code'], a.get('fresh') is True))
    return out


def picks(name):
    return [o.get('pick') for o in seqs(name)['out']]


class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(roundtrip(W.build())), norm(CASES),
                         'ov_cases_w.json is stale: run python router/ownvpn/tests/gen_ov_cases_w.py')


class BackgroundCheck(unittest.TestCase):
    def test_pick_one_spare_server_at_a_time_never_twice_in_the_period(self):
        p = picks('warm-pick-schedule')
        self.assertEqual(p[0], {'tunnel': 't1', 'server': 's2'})
        self.assertIsNone(p[1])                                            # inside WARM_GAP of the start
        self.assertEqual(p[2], {'tunnel': 't1', 'server': 's3'})           # s2 was tried 38 s ago: the next best
        self.assertEqual(p[3], {'tunnel': 't1', 'server': 's6'})           # s3 silent: skipped, the list goes on
        self.assertIsNone(p[4])                                            # everything checked within the period
        self.assertEqual(p[5], {'tunnel': 't1', 'server': 's2'})           # the period ended

    def test_lanes_are_carrying_channels_too(self):
        p = picks('warm-pick-lane')
        self.assertEqual([x['tunnel'] for x in p], ['t2', 't1', 't1'])

    def test_guards_offer_nothing(self):
        p = picks('warm-pick-guards')
        self.assertIsNone(p[0])                            # one free session (10 - 2 - 7): two are needed
        self.assertEqual(p[1], {'tunnel': 't1', 'server': 's2'})  # two free
        self.assertEqual(p[2:], [None] * 5)               # unknown sessions, a failing tunnel, late tick, no_penalty, WAN down

    def test_setting_off_and_server_first_off(self):
        self.assertEqual(picks('warm-pick-off'), [None])
        self.assertEqual(picks('warm-pick-needs-server-first'), [None])

    def test_a_dead_openvpn_lane_does_not_stop_the_checks(self):
        p = picks('warm-pick-dead-ovpn-lane')
        self.assertEqual(p[-1]['tunnel'], 't1')                            # a13-159: nothing, for as long as the lane was silent

    def test_the_reserve_tier_repair_and_a_lane_at_the_threshold_wait(self):
        import ov_ctl
        model = {'tunnels': [{'id': 't1', 'kind': 'wg'}, {'id': 't5', 'kind': 'wg'}],
                 'channels': [{'role': 'pair', 'active': 't5'}, {'role': 'lane', 'active': 't1'}]}
        s = {'fails': {'t1': 0, 't5': 0, 'v3': 99}}
        self.assertFalse(ov_ctl._warm_busy(model, s, 2, {'rst': {'fails': {'t5': 0}, 'pending': {}}}))
        self.assertTrue(ov_ctl._warm_busy(model, s, 2, {'rst': {'fails': {'t5': 1}}}))          # the reserve carrier fails
        self.assertTrue(ov_ctl._warm_busy(model, s, 2, {'rst': {'fails': {}, 'pending': {'t5': 1}}}))
        self.assertTrue(ov_ctl._warm_busy(model, {'fails': {'t1': 2}}, 2))                       # a «stable» lane still carries
        self.assertFalse(ov_ctl._warm_busy(model, {'fails': {'t1': 3}}, 2))                      # dead: the recovery's

    def test_openvpn_is_never_probed_in_the_background(self):
        for p in picks('warm-pick-ovpn-never'):
            self.assertNotEqual((p or {}).get('tunnel'), 'v1')
        self.assertEqual(picks('warm-pick-ovpn-never')[0], {'tunnel': 't1', 'server': 's2'})

    def test_fresh_live_server_goes_first_and_without_a_probe(self):
        got = steps('warm-fresh-live-first')
        self.assertEqual(got[1][1:4], ('server', 't1', 's6'))      # not s2: the list's first is unchecked
        self.assertTrue(got[1][5])                                  # applied without a probe (asynchronous)
        self.assertEqual([x[3] for x in got[2:]], ['s2', 's3'])     # its failure: the list order goes on
        self.assertFalse(got[2][5])                                 # an unchecked server has its own attempt = the probe

    def test_fresh_dead_server_is_skipped_without_a_strike(self):
        got = steps('warm-fresh-dead-skipped')
        self.assertEqual([x[3] for x in got[1:4]], ['s3', 's6', 's5'])   # s2 (found dead in the background) after the others
        # a12-72e FIX Н7 (stage V: the background check called the working s5/s6 dead within 11 s): an OLDER background «dead» never
        # excludes a server from the walk (test_ov_e72w h7); a12-110 golden3 (decision 7, owner 23.11 «known-dead -> skip»): this verdict
        # is 46 s old (< walk_fresh 120 s) - known dead, skipped: every other server tried, the pair moves to the live member
        self.assertEqual(got[4][1:4], ('switch', 't2', None))
        st = seqs('warm-fresh-dead-skipped')['out'][1]['st']
        self.assertNotIn('s2', st.get('strikes', {}))
        self.assertNotIn('s2', st.get('blocked', {}))

    def test_a_stale_answer_is_not_fresh(self):
        self.assertEqual(steps('warm-stale-ignored')[3][3], 's2')

    def test_setting_off_ignores_answers(self):
        self.assertEqual(steps('warm-off-ignores-answers')[1][3], 's2')

    def test_lane_takes_fresh_live_first_and_skips_dead(self):
        got = steps('warm-lane-fresh-first')
        self.assertEqual([x[3] for x in got[1:]], ['s6', 's3', 's5'])


class OpenVpnLane(unittest.TestCase):
    def test_hosts_then_restart_then_down(self):
        s = seqs('lane-ovpn-hosts-restart-down')
        got = steps('lane-ovpn-hosts-restart-down')
        self.assertEqual([x[1:3] for x in got[:5]], [('none', None), ('server', 'v1'), ('server', 'v1'),
                                                     ('restart', 'v1'), ('none', None)])
        # a host rotation never starts the restart clock: the restart still came right after the last host
        self.assertNotIn('v1', s['out'][2]['st'].get('restarts', {}))
        self.assertEqual(s['out'][3]['st']['restarts']['v1'], 40)
        self.assertEqual([n['code'] for n in s['out'][4]['lane']['notes']], [C('OWN-LANE-DOWN')])

    def test_server_first_off_restarts_first(self):
        self.assertEqual(steps('lane-ovpn-server-first-off')[1][1], 'restart')

    def test_without_the_executors_fact_nothing_is_decided(self):
        for x in steps('lane-ovpn-without-fact'):
            self.assertEqual(x[1], 'none')

    def test_asynchronous_rotation_keeps_the_restart_clock(self):
        s = seqs('lane-ovpn-pending-rotation')
        got = steps('lane-ovpn-pending-rotation')
        self.assertEqual([x[1] for x in got], ['none', 'server', 'none', 'server', 'restart'])
        self.assertEqual(s['out'][1]['st']['pending']['v1'][0], 'rotate')
        self.assertEqual(s['out'][3]['act']['resolved'][0]['ok'], False)


class SecondStageOfALane(unittest.TestCase):
    def test_protocol_move_only_when_nothing_is_left_then_return(self):
        got = steps('lane-other-protocol')
        # a12-87 (stand -86 lanes83 c9): the second stage comes BEFORE a restart of the server that just failed (like the pair's walk: a
        # restart is no search) - before: ('restart', 't2') at 20 and the move only at 40. The case marks the move at 20 failed, so the
        # same move again at 40 (switch_hold passed)
        self.assertEqual([x[1:4] for x in got[:4]], [('none', None, None), ('server', 't2', 's8'), ('switch', 'v1', None),
                                                     ('switch', 'v1', None)])
        self.assertEqual(got[2][4], C('OWN-CHANNEL-SWITCH'))
        self.assertEqual(got[6][1:3], ('switch', 't2'))                    # after return_after s of answers
        self.assertEqual(got[6][4], C('OWN-LANE-HOME'))
        self.assertEqual(got[5][1], 'none')                                # too early (return_after = 100)
        s = seqs('lane-other-protocol')
        self.assertEqual(s['out'][3]['lane'].get('lane'), True)
        self.assertIsNone(s['out'][3]['st'].get('last_switch'))            # the pair's clocks stay

    def test_default_off_keeps_the_lane_down(self):
        s = seqs('lane-other-protocol-off')
        self.assertEqual([steps('lane-other-protocol-off')[i][1] for i in range(4)], ['none', 'server', 'restart', 'none'])
        self.assertEqual([n['code'] for n in s['out'][3]['lane']['notes']], [C('OWN-LANE-DOWN')])

    def test_a_dead_other_member_is_walked(self):
        # a12-87 (stand -86 lanes83 c9: the lane sat 40 min on dead WireGuard while every OpenVPN host answered): the silent member of
        # the other protocol is walked itself - its executor's next host, one attempt after the other (before: VPN-OWN-073, nothing)
        s = seqs('lane-other-protocol-member-dead')
        got = steps('lane-other-protocol-member-dead')
        self.assertEqual([x[1:4] for x in got[2:4]], [('server', 'v1', None), ('server', 'v1', None)])
        self.assertEqual(s['out'][3]['lane']['notes'], [])
        self.assertIs(s['out'][3]['lane'].get('spare'), True)

    def test_a_failed_move_waits_for_hold(self):
        got = steps('lane-other-protocol-failed-move')
        # 20 move (failed), 40 move again (hold 10 s passed, failed), 45 no move inside the hold (the restart of t2 instead), 60 move
        self.assertEqual([x[1] for x in got[2:]], ['switch', 'switch', 'restart', 'switch'])


def run_py(case):
    """The App wiring of the background check: warm_step on a fake command runner (no kernel, no network)."""
    import ov_main
    with tempfile.TemporaryDirectory() as d:
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        said, calls = [], []
        app = ov_main.App(conf, ram, out=lambda line: said.append((CODE.search(line or '') or [None])[0]))
        app.root = ''
        app.ctx.secrets = dict(case['secrets'])
        hs = [0]
        pub = next(s['pub'] for s in case['model']['servers'] if s['id'] == case['pubof'])

        def run(argv, stdin=None, timeout=None, max_out=None):
            calls.append(' '.join(argv))
            if argv[:2] == ['wg', 'show']:
                return 0, '%s\t%d\n' % (pub, hs[0]), ''
            return 0, '', ''
        app.ctx.run = run
        app.settings.update(case.get('settings') or {})
        cfg = app.ctl_cfg()
        st, out = dict(case.get('state') or {}), {'steps': []}
        ov_main.ov_neurod.START = None  # the counts below are its own checks
        for s in case['steps']:
            hs[0] = s.get('hs') or 0
            if s.get('clock'):
                app.ctx.clock = lambda v=s['clock']: v
            calls.clear()
            said.clear()
            st = app.warm_step(case['model'], st, {'do': s.get('act') or 'none'}, s.get('wan'), s.get('facts') or {},
                               s['now'], cfg)
            out['steps'].append({'ok': True, 'cmds': list(calls), 'said': list(said), 'warm': st.get('warm'),
                                 'rank': st.get('rank'), 'flying': app._warm is not None})
        if case.get('neuro'):  # a13-158: what the net got from the real hooks
            m = getattr(app, '_neuro', None)
            rows = [json.loads(q) for q in m['q']] if m else []
            out['neuro'] = {'rows': [{k: r[k] for k in ('sid', 'y', 'n')} for r in rows], 'learned': m['brain']['learned'] if m else 0,
                            'pend': bool(m and m['pend'])}
        return out


def run_lua(case):
    env = dict(os.environ, OV_MAIN_LIB='1')
    with tempfile.TemporaryDirectory() as d:
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        res = subprocess.run([LUA, str(HERE / 'ov_driver_w2.lua'), str(ROOT / '../files/usr/lib/homensai-ov/lua')],
                             input=json.dumps(dict(case, conf=conf, ram=ram)), capture_output=True, text=True,
                             encoding='utf-8', env=env)
    if res.returncode != 0:
        raise AssertionError('ov_driver_w2.lua failed: ' + res.stderr[-2000:])
    return json.loads(res.stdout)


def wcase(model, steps_, settings=None):
    return {'model': model, 'pubof': 's2', 'secrets': {'key:i1': 'FAKE-KEY-test-0001', 'key:i2': 'FAKE-KEY-test-0002'},
            'settings': settings or {}, 'steps': steps_}


def _identities(model):
    return {s['identity'] for s in model['servers']}


F2 = {'sessions': 2}


class Mixin:
    def case(self, model, steps_, settings=None):
        m = json.loads(json.dumps(model))
        c = wcase(m, steps_, settings)
        c['secrets'] = {'key:' + i: 'FAKE-KEY-test-' + i for i in _identities(m)}
        return c

    def test_probe_starts_polls_and_judges(self):
        r = self.drive(self.case(W.PAIR, [
            {'now': 1000, 'facts': F2},                    # start: a throw-away interface, one peer, no route
            {'now': 1002, 'facts': F2, 'hs': 0},           # waiting: only a read of the handshake
            {'now': 1003, 'facts': F2, 'hs': 1700000000},  # the handshake: judged alive, interface removed
        ]))
        s0, s1, s2 = r['steps']
        self.assertTrue(any(c.startswith('ip link add dev ovwp1 type wireguard') for c in s0['cmds']), s0['cmds'])
        self.assertTrue(any('wg set ovwp1 peer' in c and 'allowed-ips 0.0.0.0/0' in c for c in s0['cmds']))
        self.assertTrue(s0['flying'])
        self.assertFalse(any('route' in c or 'rule' in c or 'nft' in c for c in s0['cmds']))   # carries no traffic
        self.assertFalse(any('FAKE-KEY' in c for c in s0['cmds']))                              # no secret in argv
        self.assertEqual(s1['cmds'], ['wg show ovwp1 latest-handshakes'])
        self.assertIn('ip link del dev ovwp1', s2['cmds'])
        self.assertEqual(s2['said'], [C('OWN-WARM-OK')])
        self.assertEqual(s2['warm']['ok'], {'s2': 1003})
        self.assertFalse(s2['flying'])

    def test_an_answered_probe_rehabilitates_the_speed_table(self):
        """The daemon itself must hand the seconds of the answer to the table (both twins: the router runs the Lua one)."""
        def rank(*steps_, **kw):
            c = self.case(W.PAIR, [dict({'facts': F2}, **s) for s in steps_])
            r = self.drive(dict(c, state={'rank': {'s2': [0, 1, 30]}}))
            return r['steps'][-1]['rank']['s2']
        self.assertEqual(rank({'now': 1000}, {'now': 1003, 'hs': 1700000000}), [0, 1, 16.5])
        self.assertEqual(rank({'now': 1000}, {'now': 1012}, {'now': 1023}), [0, 1, 30])  # silence moves nothing

    def test_silence_is_a_fresh_dead_server_without_a_strike(self):
        r = self.drive(self.case(W.PAIR, [{'now': 1000, 'facts': F2}, {'now': 1005, 'facts': F2},
                                          {'now': 1012, 'facts': F2}, {'now': 1023, 'facts': F2}]))
        # a12-72e FIX Н7: at 12 s a cold server is not dead yet (stage V: s5/s6 called dead at 11 s, they worked) - only at 22 s
        self.assertEqual(norm(r['steps'][2]['said']), [])
        self.assertTrue(r['steps'][2]['flying'])
        last = r['steps'][3]
        self.assertEqual(last['said'], [C('OWN-WARM-FAIL')])
        self.assertEqual(last['warm']['fail'], {'s2': 1023})
        self.assertIn('ip link del dev ovwp1', last['cmds'])

    def test_a_real_action_abandons_the_probe_without_a_verdict(self):
        r = self.drive(self.case(W.PAIR, [{'now': 1000, 'facts': F2}, {'now': 1002, 'facts': F2, 'act': 'server'}]))
        last = r['steps'][1]
        self.assertFalse(last['flying'])
        self.assertIn('ip link del dev ovwp1', last['cmds'])
        self.assertEqual(norm(last['said']), [])  # (cjson shows an empty list as {})
        self.assertNotIn('ok', last['warm'] or {})
        self.assertNotIn('fail', last['warm'] or {})

    def test_wan_down_abandons_the_probe(self):
        r = self.drive(self.case(W.PAIR, [{'now': 1000, 'facts': F2}, {'now': 1002, 'facts': F2, 'wan': False}]))
        self.assertFalse(r['steps'][1]['flying'])

    def test_account_budget_and_setting_off_start_nothing(self):
        for settings, facts in (({}, {'sessions': 8}), ({'warm': 'off'}, F2)):
            r = self.drive(self.case(W.PAIR, [{'now': 1000, 'facts': facts}], settings))
            self.assertEqual(norm(r['steps'][0]['cmds']), [])
            self.assertFalse(r['steps'][0]['flying'])

    def test_openvpn_lane_is_never_probed(self):
        f = {'sessions': 2, 'ovpn_next': {'v1': True}}
        r = self.drive(self.case(W.MODELS['ovlane'], [{'now': 1000, 'facts': f}, {'now': 1003, 'facts': f, 'hs': 5},
                                                      {'now': 1100, 'facts': f}]))
        for s in r['steps']:
            self.assertFalse(any('v1' in c or 'ovo' in c for c in s['cmds']), s['cmds'])


    def test_the_net_hears_the_real_checks(self):
        """a13-158: start, polls and end reach ov_neurod; a cut check teaches nothing; the commands are the same as without it."""
        def net(*steps_):
            c = self.case(W.PAIR, [{'now': 1000, 'facts': F2, 'clock': 1000.2}] + [dict({'facts': F2, 'clock': s['now'] + 0.2}, **s) for s in steps_])
            r = self.drive(dict(c, neuro=True))
            self.assertTrue(all(s['ok'] for s in r['steps']))
            n = r['neuro']
            return [(x['sid'], x['y']) for x in n['rows'] or []], n['learned'], n['pend']
        hs = 1700000000
        self.assertEqual(net({'now': 1003}, {'now': 1005, 'hs': hs}), ([('s2', 1)], 1, False))
        self.assertEqual(net({'now': 1005}, {'now': 1012}, {'now': 1023}), ([('s2', 0)], 1, False))
        self.assertEqual(net({'now': 1005}), ([], 0, True))
        self.assertEqual(net({'now': 1002, 'act': 'server'}), ([('s2', None)], 0, False))
        self.assertEqual(net({'now': 1002, 'wan': False}), ([('s2', None)], 0, False))
        self.assertEqual(net({'now': 1009, 'hs': hs, 'clock': 1014}), ([('s2', None)], 0, False))  # read 14 s after the start: not «within 10 s»


class Python(Mixin, unittest.TestCase):
    drive = staticmethod(run_py)


@unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
class LuaWiring(Mixin, unittest.TestCase):
    drive = staticmethod(run_lua)

    def test_both_twins_agree(self):
        c = self.case(W.PAIR, [{'now': 1000, 'facts': F2}, {'now': 1002, 'facts': F2},
                               {'now': 1003, 'facts': F2, 'hs': 1700000000}, {'now': 1100, 'facts': F2}])
        self.assertEqual(norm(roundtrip(run_py(c))), norm(roundtrip(run_lua(c))))


class SettingsWiring(unittest.TestCase):
    def test_a_restore_keeps_what_is_learned(self):
        for f, call in (('py/ov_main.py', r'self\.warm_stop\(\)[^\n]*never outlives the mode\n\s*ov_neurod\.flush\(self\)'),
                        ('lua/ov_main.lua', r'self:warm_stop\(\)[^\n]*never outlives the mode\n\s*ND\.flush\(self\)')):
            text = (ROOT / '../files/usr/lib/homensai-ov' / f).read_text(encoding='utf-8')
            self.assertEqual(len(re.findall(call, text)), 1, f)

    def test_defaults_and_reach_the_controller(self):
        import ov_main
        self.assertEqual((ov_main.SETTINGS['warm'], ov_main.SETTINGS['warm_every'], ov_main.SETTINGS['warm_fresh'],
                          ov_main.SETTINGS['warm_best']), ('on', 240, 300, 2))
        for k in ('warm', 'warm_every', 'warm_fresh', 'warm_best'):
            self.assertIn(k, ov_main.CTL_KEYS)

    def test_lane_setting_other_protocol_defaults_off(self):
        import ov_lanes
        self.assertIs(ov_lanes.lane_cfg({}, 'x', {})['other_protocol'], False)
        self.assertIs(ov_lanes.lane_cfg({'x': {'other_protocol': True}}, 'x', {})['other_protocol'], True)
        self.assertIs(ov_lanes.lane_cfg({'x': {'other_protocol': 'yes'}}, 'x', {})['other_protocol'], False)

    def test_probe_interface_is_invisible_to_the_plan(self):
        import ov_kernel
        import ov_plan
        self.assertIsNone(ov_kernel.DEV.match(ov_plan.WARM_DEV))   # not an owned device: no kill switch, no plan, no status
        plan = ov_plan.warm_steps(ov_plan.WARM_DEV, {'id': 's9', 'identity': 'i1', 'pub': 'PUB', 'host': '203.0.113.9',
                                                     'port': 51820, 'keepalive': None, 'psk': False})
        self.assertEqual([s['argv'][:3] for s in plan['steps']],
                         [['ip', 'link', 'add'], ['wg', 'set', 'ovwp1'], ['wg', 'set', 'ovwp1'], ['ip', 'link', 'set']])
        self.assertEqual(plan['steps'][1]['stdin'], 'key:i1')


@unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
class LuaTwin(unittest.TestCase):
    def test_ctl(self):
        res = subprocess.run([LUA, str(HERE / 'ov_driver_w.lua'), str(ROOT), str(CASES_PATH)], capture_output=True,
                             text=True, encoding='utf-8')
        if res.returncode != 0:
            raise AssertionError('ov_driver_w.lua failed: ' + res.stderr[-2000:])
        out = json.loads(res.stdout)
        for i, s in enumerate(CASES['ctl']):
            for k, o in enumerate(s['out']):
                self.assertEqual(norm(out[i][k]), norm(o), '%s tick %d' % (s['name'], k))


if __name__ == '__main__':
    unittest.main()
