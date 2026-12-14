# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage A (fixes of Ф1-Ф3 by the 22.11 research) - offline contracts + the Lua twin on the shared cases.

- ov_cases_a.json is exactly what the Python reference produces now (gen_ov_cases_a.build());
- А1 two WG thresholds: a 6 s silent attempt is only «slow» (VPN-OWN-084, skip), the dead verdict + block after >= 11 s
  of the same server in total; dead_wait never below 11 s;
- А2 handshake age by the MONOTONIC clock from a changed kernel value (also a smaller stamp after a clock jump); before
  NTP / inside a jump window no server is penalised (VPN-OWN-089/090);
- А3 keepalive 0 -> 25, only IPv4 literals in `wg set`, another host of the same key = remove + add, same host = edit;
- А4 passive liveness (rx grew = alive, VPN-OWN-091), tx without rx >= 15 s = dead at once (VPN-OWN-092), a tick >= 6 s
  late = counters reset, no verdict (VPN-OWN-093);
- А5 endpoint counters in the raw chain (72 cookie / 100 response / other) -> VPN-OWN-085..088; a cookie never strikes;
- А6 three silent servers -> key/account/WAN check with the last good server (VPN-OWN-094); its answer blocks the
  silent ones (096); its silence = suspect (095): no blocks, growing pauses;
- А7 session budget (097) and storm guard (098);
- А8 one broken record refuses the whole answer (099); unsuitable server (100);
- А9 anti-spoof drop, pbr mark guard, proto 199 on our routes, foreign route / foreign marks detected (101/102);
- А10 MSS clamp, tunnel MTU = WAN - 80;
- А11 jittered blocks, probation (2 answers, 105), stale probe generations ignored, hot standby aging/stale;
- the Lua twins answer every shared case like Python (ov_driver_a.lua; skipped without lua5.1 + cjson)."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases_a as A  # noqa: E402
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402

CASES_PATH = HERE / 'ov_cases_a.json'
CASES = json.loads(CASES_PATH.read_text(encoding='utf-8'))
LUA = shutil.which('lua5.1')
norm = __import__('test_ov_core').norm
C = ov_codes.code


def roundtrip(v):
    return json.loads(json.dumps(v))


def trail(name):
    s = next(x for x in CASES['ctl'] if x['name'] == name)
    return [(t[1], o['act'], o['st'], [e['code'] for e in o['ev']]) for t, o in zip(s['ticks'], s['out'])]


def health(name):
    return [o['info'] for o in next(x for x in CASES['health'] if x['name'] == name)['out']]


def plan(name):
    return next(p for p in CASES['plans'] if p['name'] == name)['out']


class SharedCasesCurrent(unittest.TestCase):
    def test_cases_file_is_what_the_reference_produces(self):
        self.assertEqual(norm(roundtrip(A.build())), norm(CASES),
                         'ov_cases_a.json is stale: run python router/ownvpn/tests/gen_ov_cases_a.py')


class A1TwoThresholds(unittest.TestCase):
    def test_slow_then_dead(self):
        tr = trail('two-thresholds-slow-then-dead')
        self.assertEqual(tr[1][3], [C('OWN-SERVER-SLOW')])
        self.assertEqual(tr[1][2]['blocked'], {})  # 6 s silent: no block, only a skip
        self.assertIn(tr[1][1]['server'], tr[1][2]['cool'])
        s2 = tr[1][1]['server']
        again = next(x for x in tr[2:] if x[1].get('server') == s2)
        self.assertIn(s2, again[2]['blocked'])  # 6 + 6 >= 11 s: dead + block
        self.assertEqual(again[2]['strikes'][s2][0], 1)

    def test_dead_wait_never_below_11(self):
        self.assertEqual(ov_ctl._cfg({'dead_wait': 6})['dead_wait'], 11)
        self.assertEqual(ov_ctl._cfg({'dead_wait': 15})['dead_wait'], 15)
        self.assertEqual(ov_ctl.CFG['pending_wait'], 11)

    def test_plan_waits_carry_both_thresholds(self):
        waits = [s for s in plan('host-change-remove-add')['steps'] if s['kind'] == 'wait']
        self.assertEqual([(w['seconds'], w['dead'], w['host']) for w in waits], [(10, 11, '203.0.113.200')])


class A2Clocks(unittest.TestCase):
    def test_monotonic_age_and_jump(self):
        h = health('monotonic-age-and-passive-rx')
        self.assertEqual(h[0]['tunnels']['t1']['hs_age'], 10)  # first sight: wall age converted once (synced)
        self.assertEqual(h[3]['jump'], 1013)
        self.assertTrue(h[3]['no_penalty'])
        self.assertEqual(h[4]['tunnels']['t1']['hs_age'], 0)  # a new handshake with a SMALLER wall stamp is seen

    def test_unsynced_age_unknown(self):
        h = health('unsynced-first-sight-unknown-age')
        self.assertIsNone(h[0]['tunnels']['t1']['hs_age'])
        self.assertTrue(h[0]['no_penalty'])
        self.assertEqual(h[2]['tunnels']['t1']['hs_age'], 102)

    def test_no_penalty_never_blocks(self):
        for _, a, st, _ev in trail('no-penalty-before-ntp'):
            self.assertEqual(st['blocked'], {})
            self.assertEqual(st['strikes'], {})
        self.assertEqual(len(trail('no-penalty-before-ntp')[-1][2]['cool']), 4)


class A3Peers(unittest.TestCase):
    def test_host_change_is_remove_add(self):
        argvs = [s['argv'] for s in plan('host-change-remove-add')['steps'] if s['kind'] == 'cmd'
                 and s['argv'][:2] == ['wg', 'set']]
        self.assertEqual(argvs[0][-1], 'remove')
        self.assertIn('endpoint', argvs[1])
        self.assertEqual(argvs[1][argvs[1].index('endpoint') + 1], '203.0.113.200:51820')

    def test_same_host_port_is_an_edit(self):
        cmds = [s['argv'] for s in plan('same-host-port-edit')['steps'] if s['kind'] == 'cmd'
                and s['argv'][:2] == ['wg', 'set']]
        self.assertEqual(len(cmds), 1)
        self.assertIn('203.0.113.54:4500', cmds[0])

    def test_keepalive_never_zero_and_ipv4_only(self):
        self.assertTrue(all(p['keepalive'] == 25 for p in CASES['desired_ka0']['peers']))
        for p in CASES['plans']:
            for s in p['out']['steps']:
                if s['kind'] == 'cmd' and 'persistent-keepalive' in s['argv']:
                    self.assertNotEqual(s['argv'][s['argv'].index('persistent-keepalive') + 1], '0')
        argv = CASES['restart_name']['out']['steps'][1]['argv']
        self.assertNotIn('endpoint', argv)  # a name never reaches wg set
        self.assertEqual(argv[argv.index('persistent-keepalive') + 1], '25')

    def test_name_in_kernel_record_set_again(self):
        steps = [s for s in plan('name-in-kernel-record')['steps'] if s['phase'] == 'peers']
        self.assertEqual(steps[0]['argv'][-1], 'remove')


class A4Liveness(unittest.TestCase):
    def test_passive_rx_and_tx_without_rx(self):
        h = health('monotonic-age-and-passive-rx')
        self.assertTrue(h[1]['tunnels']['t1']['rx_grew'])
        self.assertGreaterEqual(h[7]['tunnels']['t1']['txnorx'], 15)
        self.assertIsNone(h[8]['tunnels']['t1']['txnorx'])
        a = CASES['adjust'][0]['out']
        self.assertEqual((a['t1']['ok'], a['t1']['passive']), (True, True))
        self.assertTrue(a['t3']['txnorx'])
        self.assertNotIn('txnorx', CASES['adjust'][1]['out']['t1'])  # 14.9 s is not yet the second sign

    def test_server_initiations_are_not_life(self):
        h = health('server-initiations-are-not-life')
        self.assertEqual([x['tunnels']['t1']['rx_grew'] for x in h], [False, False, False, False, True])  # 148 B no, 64 B yes
        self.assertEqual(h[3]['tunnels']['t1']['txnorx'], 3.0)  # tx keeps growing without transport rx

    def test_cookie_only_server_is_not_life(self):
        h = health('cookie-only-server-is-not-life')
        self.assertEqual([x['tunnels']['t1']['rx_grew'] for x in h], [False, False, False])
        self.assertEqual(h[2]['tunnels']['t1']['txnorx'], 2.0)

    def test_wan_down_resets_tx_without_rx(self):
        h = health('wan-down-resets-tx-without-rx')
        # ticks 3 and 4 (0-based) follow a WAN-down tick: the baselines restart, the count begins anew at tick 5
        self.assertEqual([x['tunnels']['t1']['txnorx'] for x in h], [None, 1.0, 2.0, None, None, 1.0])

    def test_controller_tx_no_rx_and_late(self):
        tr = trail('tx-no-rx-and-late-tick')
        self.assertEqual(tr[0][1]['dead_now'], [{'tunnel': 't1', 'code': C('OWN-TX-NO-RX')}])
        self.assertEqual(tr[0][1]['do'], 'switch')  # dead at once, no second probe failure needed
        self.assertEqual(tr[1][1]['code'], C('OWN-TICK-LATE'))
        self.assertEqual(tr[1][2]['fails'], {})

    def test_late_tick_resets(self):
        h = health('late-tick-resets-counters')
        self.assertTrue(h[1]['late'])
        self.assertFalse(h[1]['tunnels']['t1']['rx_grew'])  # stale counters: no conclusion


class A5Counters(unittest.TestCase):
    def test_counts_and_codes(self):
        self.assertEqual(CASES['hsdiag'][1]['out'], {'c72': 2, 'c100': 0, 'cx': 0})
        self.assertEqual(CASES['hsdiag'][3]['out'], {'c72': 0, 'c100': 0, 'cx': 4})  # another host's counters ignored
        self.assertIsNone(CASES['hsdiag'][4]['out'])
        self.assertEqual([c['out'] for c in CASES['hsdiag_codes']],
                         [C('OWN-HS-SILENT'), C('OWN-HS-COOKIE'), C('OWN-HS-NOT-US'), C('OWN-HS-OTHER'),
                          C('OWN-HS-SILENT'), None])

    def test_raw_chain_in_the_kill_switch(self):
        text = CASES['nft'][0]['out']
        self.assertIn('add chain inet homensai_ov raw { type filter hook prerouting priority -300; policy accept; }', text)
        self.assertIn('ip saddr 203.0.113.54 udp sport 51820 udp length 72 @th,64,8 3 counter comment "hv_ov_hs72 203.0.113.54"',
                      text)  # the message type byte: a cookie, never a short data packet
        self.assertIn('udp length 100 @th,64,8 2 counter comment "hv_ov_hs100 203.0.113.54"', text)
        self.assertEqual(text.count('hv_ov_hs72 203.0.113.54'), 1)  # deduplicated
        self.assertNotIn('x.example', text)  # only IPv4 hosts
        self.assertIn('flush chain inet homensai_ov raw', CASES['nft'][1]['out'])

    def test_cookie_never_strikes(self):
        for _, a, st, _ev in trail('cookie-never-strikes'):
            self.assertEqual(st['strikes'], {})


class A6Account(unittest.TestCase):
    def test_good_answers(self):
        tr = trail('account-check-good-answers')
        chk = next(x for x in tr if C('OWN-ACCOUNT-CHECK') in x[3])
        self.assertEqual(chk[2]['blocked'], {})  # the silent servers are not penalised during the check
        ok = next(x for x in tr if C('OWN-ACCOUNT-OK') in x[3])
        self.assertTrue(ok[1].get('check'))  # the last good server was this tunnel's own: the check is a restart
        self.assertEqual(sorted(ok[2]['blocked']), sorted(chk[2]['check']['servers']))
        self.assertIsNone(ok[2]['check'])

    def test_suspect_no_blocks_growing_pause(self):
        tr = trail('account-suspect-backoff')
        self.assertTrue(any(C('OWN-ACCOUNT-SUSPECT') in x[3] for x in tr))
        after = [x for x in tr if x[2]['check'] and x[2]['check']['suspect']]
        for _, a, st, _ev in after:  # a12-88: no block on the servers of the check's account (t1, i1); t2 (i2) is judged as always
            self.assertFalse(set(st['blocked']) & {'s1', 's2', 's3', 's4', 's5', 's6'})
        tries = [now for now, a, st, _ev in after if a['do'] == 'server']
        # a12-72e Ф6 + FIX + merge (owner's golden rule, the -72d stand bug): the first walk tries every server of t1 once at once
        # (never held), the key/account check opens only after the LAST untried one failed, the walk ends (VPN-OWN-159); only a
        # LATER round (nothing answers at all) is paced by the growing pause: no storm when the account itself is broken
        first = [now for now, a, st, _ev in tr if a['do'] == 'server' and now <= 5]
        self.assertEqual(first, [2, 3, 4, 5])
        self.assertEqual(next(now for now, a, st, ev in tr if C('OWN-ACCOUNT-CHECK') in ev), 5)
        self.assertTrue(any(C('OWN-WALK-DONE') in x[3] for x in tr))
        # the last server of t1's walk (5), the untried server of the other member t2 at once (Nano merge72e p1 X2: nothing
        # answers - the other protocol's walk is not held either), then a later round only after the grown pause: no storm
        self.assertEqual(tries[:2], [5, 6])
        self.assertEqual([a['tunnel'] for now, a, st, _ev in after if now == 6], ['t2'])
        # a12-88: the check is about t1's account (identity i1); t2 uses another key (i2) - its later rounds are never held by that
        # pause and never grow it (its own guards pace it); t1's later rounds wait for the grown pause each time
        t1 = [now for now, a, st, _ev in after if a['do'] == 'server' and a['tunnel'] == 't1' and now > 5]
        self.assertGreaterEqual(len(t1), 2)
        for now in t1:  # every later round of t1 only after the pause said last before it
            last = [a['retry_at'] for t, a, _st, _ev in after if t < now and a['code'] == C('OWN-ACCOUNT-SUSPECT')]
            self.assertTrue(last and now >= last[-1], (now, last))
        held = [a['retry_at'] for now, a, st, _ev in after if a['code'] == C('OWN-ACCOUNT-SUSPECT')]
        self.assertTrue(held and held[-1] - held[0] >= 54)  # the pause grows (30 -> 60 -> ... s)
        t2 = [(now, st['check']['n']) for now, a, st, _ev in after if a['do'] == 'server' and a['tunnel'] == 't2' and now > 6]
        self.assertTrue(t2)
        for now, n in t2:  # a failure of t2 leaves t1's pause as it was
            before = [st['check']['n'] for t, _a, st, _ev in after if t < now][-1]
            self.assertEqual(n, before)


class NanoA1Fixes(unittest.TestCase):
    """Nano a85135b3 X1/X2/X3/X5 (confirmed by dsflash) + the kernel-lab «other counts as silence»."""

    def test_x1_other_tunnel_never_ends_the_check(self):
        a = CASES['afters']
        self.assertIsNotNone(a[0]['out']['check'])
        self.assertIsNotNone(a[1]['out']['check'])
        self.assertIsNone(a[2]['out']['check'])
        self.assertEqual(sorted(a[2]['out']['blocked']), ['s2', 's3', 's6'])

    def test_x5_lane_or_async_never_opens_the_check(self):
        a = CASES['afters']
        self.assertIsNone(a[3]['out']['check'])
        self.assertIsNone(a[4]['out']['check'])

    def test_other_counts_like_silence(self):
        a = CASES['afters']
        self.assertIsNotNone(a[5]['out']['check'])  # 088 = the 3rd silent server
        self.assertIsNone(a[6]['out']['check'])  # 087 = our packets arrive: the run resets
        self.assertEqual(a[6]['out']['run'], [])

    def test_x2_async_check_keeps_its_flag(self):
        self.assertTrue(CASES['x2']['st']['pending']['t2'][5])
        self.assertTrue(CASES['x2']['out']['check']['suspect'])  # the async check failed = suspect

    def test_x3_refused_check_is_not_tried(self):
        act, st = CASES['x3']['out']
        self.assertEqual(act['code'], C('OWN-ATTEMPT-STORM'))
        self.assertFalse(st['check']['tried'])

    def test_f1ad1e80_x2_budget_refused_check_is_not_tried(self):
        act, st = CASES['xb']['out']
        self.assertEqual(act['code'], C('OWN-BUDGET'))
        self.assertFalse(st['check']['tried'])

    def test_lua_twin(self):
        if not LUA:
            self.skipTest('lua5.1 not installed')
        res = subprocess.run([LUA, str(HERE / 'ov_driver_a.lua'), str(ROOT), str(CASES_PATH)], capture_output=True,
                             text=True, encoding='utf-8')
        out = json.loads(res.stdout)
        self.assertEqual(norm(out['afters']), norm([a['out'] for a in CASES['afters']]))
        self.assertEqual(norm(out['x2']), norm(CASES['x2']))
        self.assertEqual(norm(out['x3']), norm(CASES['x3']['out']))
        self.assertEqual(norm(out['xb']), norm(CASES['xb']['out']))


class A7Sessions(unittest.TestCase):
    def test_budget_and_storm(self):
        tr = trail('session-budget-and-storm')
        # a12-73 (owner 24.11 15:00, ov_stops): the session budget no longer holds an UNTRIED server of the walk (before: VPN-OWN-097
        # at tick 1) - the override is VPN-OWN-165 rule=session_budget; the storm guard never holds the first walk either
        self.assertEqual(tr[1][1]['do'], 'server')
        self.assertEqual([x[1]['server'] for x in tr[1:6]], ['s2', 's3', 's6', 's5', 's8'])
        self.assertEqual(tr[6][1]['do'], 'server')


class A8Proof(unittest.TestCase):
    def test_whole_answer_and_suitability(self):
        out = [(c['out']['code'], c['out']['reason']) for c in CASES['proof']]
        self.assertEqual(out[0][0], C('OWN-PROOF-OK'))
        self.assertEqual(out[1:3], [(C('OWN-API-BAD'), 'broken')] * 2)
        self.assertEqual(out[3:7], [(C('OWN-SERVER-UNSUITABLE'), 'offline'), (C('OWN-SERVER-UNSUITABLE'), 'no-wg'),
                                    (C('OWN-SERVER-UNSUITABLE'), 'no-wg'), (C('OWN-SERVER-UNSUITABLE'), 'no-key')])
        self.assertTrue(all(c['out']['station'] is None for c in CASES['proof'][1:]))


class A9Security(unittest.TestCase):
    def test_anti_spoof_and_mark_guard(self):
        text = CASES['nft'][0]['out']
        self.assertIn('ip daddr 10.5.0.2 iifname != { "ovw1", "ovw2" } fib saddr type != local counter drop', text)
        self.assertIn('meta mark & 0x00ff0000 == 0 ip daddr != {', text)

    def test_proto_on_every_route_replace(self):
        for p in CASES['plans']:
            for s in p['out']['steps']:
                if s['kind'] == 'cmd' and s['argv'][:3] == ['ip', 'route', 'replace']:
                    self.assertEqual(s['argv'][-2:], ['proto', '199'])

    def test_foreign_routes_and_marks(self):
        routes, holes, foreign = CASES['kernel']['routes']
        self.assertEqual([r['table'] for r in routes], [5201, 5202])  # a route of an older version stays ours
        foreign = [{k: f[k] for k in ('table', 'dst', 'dev')} for f in foreign]  # a13-137 R11: + proto / metric / one (multipath delete)
        self.assertEqual(foreign, [{'table': 5201, 'dst': '10.0.0.0/8', 'dev': 'eth0'},
                                   {'table': 5203, 'dst': 'default', 'dev': 'blackhole'}])
        self.assertEqual(CASES['kernel']['marks'], [6000, 6002])
        self.assertEqual([g['out']['reasons'] for g in CASES['gates']], [[C('OWN-MARK-CONFLICT')]] * 2 + [[]])


class A10Mtu(unittest.TestCase):
    def test_mss_and_mtu(self):
        self.assertIn('oifname { "ovw1", "ovw2" } tcp flags syn tcp option maxseg size set rt mtu', CASES['nft'][0]['out'])
        self.assertEqual([m['out'] for m in CASES['mtu']], [1420, 1412, 1320, 1420, 1420, 1420, 1380, 1420])
        self.assertTrue(all(l['mtu'] == 1412 for l in CASES['desired_mtu']['links']))


class A11Timing(unittest.TestCase):
    def test_jitter_blocks(self):
        self.assertTrue(all(-10 <= j['out'] <= 10 for j in CASES['jitter'][:4]))
        self.assertEqual(CASES['jitter'][4]['out'], 0)
        lens = [round(st['blocked'][a['server']] - now) for now, a, st, _ev in trail('blocks-with-jitter')
                if a['do'] == 'server' and a['server'] in st['blocked']]
        self.assertTrue(all(54 <= x <= 66 for x in lens[:3]))
        self.assertNotEqual(len(set(lens[:3])), 1)  # not synchronous

    def test_probation_and_generations(self):
        tr = trail('probation-after-block')
        self.assertTrue(any(C('OWN-SERVER-TRUSTED') in x[3] for x in tr))
        p = CASES['pending']
        self.assertEqual(p[0]['st']['pending']['t2'][3], 0)  # the generation-0 probe is ignored
        self.assertNotIn('resolved', p[3]['act'])  # 1 answer is not enough on probation
        self.assertEqual(p[4]['act']['resolved'][0]['ok'], True)
        self.assertNotIn('s3', p[4]['st']['strikes'])

    def test_standby_health(self):
        h = health('standby-aging-stale-and-new-pub')
        self.assertEqual([x['tunnels']['t2']['standby'] for x in h], ['ok', 'aging', 'stale', 'ok', None])


class EmergencyNotDelayedByPassive(unittest.TestCase):
    def test_rx_before_the_death_is_not_life(self):
        a = CASES['adjust'][2]['out']
        self.assertFalse(a['t1']['ok'])                       # no rx during the failed probe: a failure at once
        self.assertTrue(a['t2']['ok'] and a['t2']['passive'])  # rx during the probe: passive alive
        self.assertTrue(a['t3']['ok'] and a['t3']['passive'])  # unknown window: the tick's growth (as before)
        self.assertEqual([c['out'] for c in CASES['rx_window']], [False, True, True, None, None, False])
        self.assertEqual(CASES['rx_of']['out'], [1000, 48, None, None])


class LaneNeverDelaysPairSwitch(unittest.TestCase):
    """Kernel finding lane-budget-per-tunnel: the pair switch plan re-creates a lane peer that differs from the model
    (required wait); with the lane device asynchronous the switch commits without the lane's handshake."""
    def test_plan_has_the_lane_wait_and_others_async_covers_it(self):
        p = plan('pair-switch-lane-peer-differs')
        waits = [s for s in p['steps'] if s['kind'] == 'wait' and s['wait'] == 'handshake']
        self.assertIn('ovw3', [w['dev'] for w in waits])
        others = CASES['others_async']['out']['t2']
        self.assertEqual(others, ['ovw1', 'ovw3'])
        self.assertEqual([w['dev'] for w in waits if w['dev'] not in others], ['ovw2'])

    def test_executor_commits_without_the_lane_handshake(self):
        import tempfile
        import ov_exec
        d = CASES['plans'][[x['name'] for x in CASES['plans']].index('pair-switch-lane-peer-differs')]
        pub2 = next(x['pub'] for x in d['desired']['peers'] if x['dev'] == 'ovw2')

        class Ctx(ov_exec.Ctx):
            t = 100.0

            def run(self, argv, stdin=None, timeout=10):
                if argv[:2] == ['wg', 'show'] and argv[2] == 'ovw2':  # the pair reserve answers, the lane never
                    return 0, '%s\t1795273400\n' % pub2, ''
                if argv[:2] == ['wg', 'show']:
                    return 0, '', ''
                return 0, '', ''

            def clock(self):
                self.t += 0.5
                return self.t

            def wall(self):
                return 1795273396

            def sleep(self, s):
                pass

            def boot_id(self):
                return 'b1'
        tmp = tempfile.mkdtemp()
        try:
            secrets = {'key:i1': 'x' * 43 + '=', 'key:i2': 'y' * 43 + '='}
            for async_devs, phase in ((CASES['others_async']['out']['t2'], 'COMMITTED'), ([], 'ROLLED-BACK')):
                ctx = Ctx(tmp, tmp + '/ram', secrets)
                res = ov_exec.apply(ctx, d['out'], d['desired'], d['observed'], tmp + '/j.json', 'switch', False,
                                    wait_opts={'handshake': 3, 'async': async_devs, 'ready': ['ovw2']})
                self.assertEqual(res["phase"], phase, (async_devs, res))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


@unittest.skipUnless(LUA, 'lua5.1 not installed (run router/ownvpn/run_tests.sh)')
class LuaTwin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        res = subprocess.run([LUA, str(HERE / 'ov_driver_a.lua'), str(ROOT), str(CASES_PATH)], capture_output=True,
                             text=True, encoding='utf-8')
        if res.returncode != 0:
            raise AssertionError('ov_driver_a.lua failed: ' + res.stderr[-2000:])
        cls.out = json.loads(res.stdout)

    def test_health(self):
        for i, s in enumerate(CASES['health']):
            for k, o in enumerate(s['out']):
                self.assertEqual(norm(self.out['health'][i][k]), norm(o), '%s tick %d' % (s['name'], k))
        self.assertEqual(norm(self.out['adjust']), norm([a['out'] for a in CASES['adjust']]))
        self.assertEqual(self.out['rx_window'], [c['out'] for c in CASES['rx_window']])
        self.assertEqual(self.out['rx_of'], CASES['rx_of']['out'])
        self.assertEqual(norm(self.out['hsdiag']), norm([c['out'] for c in CASES['hsdiag']]))
        self.assertEqual(norm(self.out['hsdiag_codes']), norm([c['out'] for c in CASES['hsdiag_codes']]))
        self.assertEqual(self.out['jitter'], [c['out'] for c in CASES['jitter']])
        self.assertEqual(self.out['mtu'], [c['out'] for c in CASES['mtu']])

    def test_ctl(self):
        for i, s in enumerate(CASES['ctl']):
            for k, o in enumerate(s['out']):
                self.assertEqual(norm(self.out['ctl'][i][k]), norm(o), '%s tick %d' % (s['name'], k))
        self.assertEqual(norm(self.out['pending']), norm(CASES['pending']))

    def test_plans_kernel_proof_gate(self):
        for i, p in enumerate(CASES['plans']):
            self.assertEqual(norm(self.out['plans'][i]), norm(p['out']), p['name'])
        self.assertEqual(norm(self.out['restart_name']), norm(CASES['restart_name']['out']))
        self.assertEqual(self.out['others_async'], CASES['others_async']['out'])
        self.assertEqual(self.out['nft'], [n['out'] for n in CASES['nft']])
        self.assertEqual(norm(self.out['desired_mtu']), norm(CASES['desired_mtu']))
        self.assertEqual(norm(self.out['kernel']), norm(CASES['kernel']))
        for i, c in enumerate(CASES['proof']):
            self.assertEqual(norm(self.out['proof'][i]), norm(c['out']), i)
        self.assertEqual(norm(self.out['gates']), norm([g['out'] for g in CASES['gates']]))


if __name__ == '__main__':
    unittest.main()
