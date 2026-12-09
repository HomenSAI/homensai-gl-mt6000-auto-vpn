# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-72e FIX: the two faults of the MT3000 stage V run of -72d (24.11 08:15-09:07, private/ownvpn/stage-v-72d,
report private/ownvpn/FIX-72E.ru.md).
FAULT 1 - the walk stopped early (the owner's golden rule, ~25 times: on a failure EVERY live server of the channel, no limit). The
stand: blocks 1-5 OK, at block 6 the module went back to the just failed s5/s6/s9 (a slow server was «cooled» 10 s counted from the
tick START, gone before the next attempt), opened the key/account check after 3 silent servers (VPN-OWN-094 -> 095 pause) and never
tried s10/s11/s12/s14/s15; the kill switch held the LAN 257 + 156 s. Now: a server that failed is taken again only when no other
candidate is left (ov_ctl.walk_pick / failed_at), the check never opens while an untried server is left (after(): action untried),
the walk order is the product setting (server_order 'fastest' | 'list' = after the failed server, wrapping: ov_model.ranked).
FAULT 2 - «Вернуть управление GL» rolled back twice: the GL route wait (30 s) wanted EVERY client up; GL's wgclient is up only after
its handshake (its watcher waits 30 s per server): never within 30 s -> VPN-OWN-038 -> 139. Now: every client up = ready at once,
after GL_ROUTE_ALL (60 s) one client that was up = ready (VPN-OWN-162 names the late ones), nothing up within GL_ROUTE_WAIT (120 s) =
rollback as before; GL's failover hotplug comes back AFTER the wait. The daemon «spin» after the respawn: BusyBox `sleep` refuses a
fraction (every Lua wait loop ran without a pause), nixio's EAGAIN (false) crashed the network watchdog's kmsg reader every turn.
Every check runs on Python and on the Lua twin (ov_driver_e72w.lua), the Lua answers must be the same."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PKG = ROOT.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_exec  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402
import test_ov_core as core  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_codes.code
norm = core.norm
SILENT = 6   # stage V: every blocked server stayed silent 6 s (the handshake window)
ATTEMPT = 8  # s one failed attempt costs (the wait + the rollback)


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_e72w.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0 or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def model10(n=10, pair2=False):
    """t1: n servers s1..sn (s1 active); pair2: a second pair member t2 (server s99, always answers - the other protocol)."""
    servers = [{'id': 's%d' % i, 'host': '10.9.0.%d' % i, 'port': 51820, 'usable': True, 'country': 'de', 'identity': 'i1',
                'pub': 'P%d' % i, 'keepalive': 25} for i in range(1, n + 1)]
    m = {'identities': [{'id': 'i1', 'address': ['10.66.0.2/32'], 'mtu': 1420}], 'servers': servers,
         'tunnels': [{'id': 't1', 'dev': 'ovw1', 'servers': [s['id'] for s in servers], 'active': 's1', 'identity': 'i1',
                      'countries': ['de']}],
         'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1'], 'active': 't1', 'primary': 't1', 'prio': 5290,
                       'table': 5201}]}
    if pair2:
        m['servers'] = servers + [{'id': 's99', 'host': '10.8.0.99', 'port': 51820, 'usable': True, 'country': 'de',
                                   'identity': 'i1', 'pub': 'P99', 'keepalive': 25}]
        m['tunnels'].append({'id': 't2', 'dev': 'ovw2', 'servers': ['s99'], 'active': 's99', 'identity': 'i1', 'countries': ['de']})
        m['channels'][0]['members'] = ['t1', 't2']
    return m


def walk(spec):
    """The pair walk like ov_main's tick: decide -> the attempt (a dead server stays silent SILENT s, the attempt costs ATTEMPT s,
    `after` with the tick-start time like run_action) -> prune. mode 'static': the servers of spec['dead'] are dead from the start;
    'seq': like the stand - the server that carries is blocked as soon as the LAN ran 3 ticks on it, spec['blocks'] times."""
    pair2 = spec.get('pair2') is True
    model = model10(spec.get('n', 10), pair2)
    cfg = dict(spec.get('cfg') or {})
    dead = set(spec.get('dead') or [])
    st, now, trace, blocks, ok_run, last = {}, 0, [], [], 0, None
    for _ in range(spec['ticks']):
        t = model['tunnels'][0]
        carrier = model['channels'][0]['active']
        if spec.get('mode') == 'seq' and len(blocks) < spec['blocks'] and ok_run >= 3 and carrier == 't1':
            dead.add(t['active'])
            blocks.append(t['active'])
            ok_run = 0
        alive = t['active'] not in dead
        ok_run = ok_run + 1 if (alive or carrier != 't1') else 0
        probes = {'t1': {'ok': alive}}
        if pair2:
            probes['t2'] = {'ok': True}
        act, st = ov_ctl.decide(model, st, probes, now, cfg, None, {})
        ev = [e['code'] for e in st['ev']]
        st['ev'] = []
        row = None
        if act['do'] == 'switch':
            st = ov_ctl.after(st, act, True, now, cfg)
            ev += [e['code'] for e in st['ev']]
            st['ev'] = []
            model = ov_model.switch_member(model, act['channel'], act['tunnel'])[0]
            row = [now, 'switch', act['tunnel'], True, act['code'], ev]
            now += 1
        elif act['do'] in ('server', 'restart'):
            sid = act['server'] if act['do'] == 'server' else t['active']
            ok = sid not in dead
            a2 = dict(act)
            if not ok and act['do'] == 'server':
                a2['silent'] = SILENT
                a2['failed_now'] = True
            st = ov_ctl.after(st, a2, ok, now, cfg)
            ev += [e['code'] for e in st['ev']]
            st['ev'] = []
            if ok and act['do'] == 'server':
                model = ov_model.apply_server(model, 't1', act['server'])
            row = [now, act['do'], sid, ok, act['code'], ev]
            now += ATTEMPT
        else:
            if act['code'] != last or ev:
                row = [now, act['do'], None, None, act['code'], ev]
            now += 1
        last = act['code']
        st = ov_ctl.prune(st, now, cfg)
        if row:
            trace.append(row)
    return {'trace': trace, 'active': model['tunnels'][0]['active'], 'blocks': blocks, 'carrier': model['channels'][0]['active']}


def attempts(res):
    return [r for r in res['trace'] if r[1] == 'server']


def codes_of(res):
    return [c for r in res['trace'] for c in r[5]] + [r[4] for r in res['trace']]


class WalkEveryServer(unittest.TestCase):
    """FAULT 1: a 10-server channel, k = 1..9 servers blocked one after another (the stand scenario) and all 10."""
    CHECK = (C('OWN-ACCOUNT-CHECK'), C('OWN-ACCOUNT-SUSPECT'))

    def test_sequential_blocks_k_1_to_9(self):
        for k in range(1, 10):
            with self.subTest(k=k):
                res = walk({'mode': 'seq', 'blocks': k, 'ticks': 400})
                self.assertEqual(len(res['blocks']), k)
                self.assertNotIn(res['active'], res['blocks'])              # the LAN ends on a live server
                tried = [r[2] for r in attempts(res)]
                failed = [r[2] for r in attempts(res) if not r[3]]
                # a failed server is never tried again while an untried live one is left: each blocked server fails at most
                # once (the stand: s5/s6/s9 three times each), and every attempt is on a different server until the last block
                self.assertEqual(len(failed), len(set(failed)), tried)
                self.assertTrue(set(failed) <= set(res['blocks']), (failed, res['blocks']))
                for c in self.CHECK:                                         # never the key/account check while one is left
                    self.assertNotIn(c, codes_of(res))

    def test_static_k_blocked_reaches_the_first_live_server(self):
        for k in range(1, 10):
            for dead in (['s%d' % i for i in range(1, k + 1)], ['s1'] + ['s%d' % i for i in range(10, 10 - (k - 1), -1)]):
                with self.subTest(k=k, dead=dead):
                    res = walk({'mode': 'static', 'dead': dead, 'ticks': 300})
                    self.assertNotIn(res['active'], dead)
                    tried = [r[2] for r in attempts(res)]
                    self.assertEqual(len(tried), len(set(tried)), tried)  # no server twice
                    self.assertEqual(len(tried), k if dead[1:] == ['s%d' % i for i in range(2, k + 1)] else 1)
                    for c in self.CHECK:
                        self.assertNotIn(c, codes_of(res))

    def test_all_ten_blocked_kill_switch_only_then(self):
        res = walk({'mode': 'static', 'dead': ['s%d' % i for i in range(1, 11)], 'ticks': 600})
        tried = [r[2] for r in attempts(res)]
        first_round = tried[:9]
        self.assertEqual(sorted(first_round, key=lambda x: int(x[1:])), ['s%d' % i for i in range(2, 11)])  # each other one ONCE
        allc = [(r[0], c) for r in res['trace'] for c in r[5] + [r[4]]]
        t_check = min((t for t, c in allc if c in self.CHECK), default=None)
        t_ninth = attempts(res)[8][0]
        self.assertIsNotNone(t_check)                                       # all 10 silent: now the key/account check
        self.assertGreaterEqual(t_check, t_ninth)                           # ... and only after the 9th server
        self.assertEqual(res['active'], 's1')                               # nothing carries: the kill switch holds
        self.assertTrue(all(r[1] != 'switch' for r in res['trace']))
        # the walk goes on after the pause (no server is given up), the longest failed first
        self.assertGreater(len(tried), 9)

    def test_other_member_only_after_every_server_once(self):
        """Another member answers (the other protocol): 9 blocks stay inside t1 (a never failed server every time), the 10th block
        (every t1 server failed) moves the pair at once - no second round while another member could carry."""
        res = walk({'mode': 'seq', 'blocks': 9, 'ticks': 300, 'pair2': True})
        self.assertEqual(res['carrier'], 't1')
        self.assertFalse(any(r[1] == 'switch' for r in res['trace']))
        res = walk({'mode': 'seq', 'blocks': 10, 'ticks': 300, 'pair2': True})
        self.assertEqual(res['carrier'], 't2')
        sw = next(i for i, r in enumerate(res['trace']) if r[1] == 'switch')
        self.assertEqual([r for r in res['trace'][:sw] if r[1] == 'server' and not r[3]], [])  # no failed attempt before it
        for c in self.CHECK:
            self.assertNotIn(c, codes_of(res))

    def test_stand_scenario_block6(self):
        """The stand: 5 blocks OK, at the 6th the module retried s5/s6/s9. Here the 6th block goes to a never failed server."""
        res = walk({'mode': 'seq', 'blocks': 6, 'ticks': 400})
        failed = [r[2] for r in attempts(res) if not r[3]]
        self.assertEqual(len(failed), len(set(failed)))
        self.assertNotIn(C('OWN-ACCOUNT-SUSPECT'), codes_of(res))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_walks_the_same(self):
        specs = [{'mode': 'seq', 'blocks': k, 'ticks': 400} for k in (1, 5, 9)] + \
                [{'mode': 'static', 'dead': ['s%d' % i for i in range(1, 11)], 'ticks': 300},
                 {'mode': 'static', 'dead': ['s1', 's2', 's3'], 'ticks': 60, 'cfg': {'server_order': 'list'}},
                 {'mode': 'seq', 'blocks': 4, 'ticks': 300, 'cfg': {'server_order': 'list'}},
                 {'mode': 'seq', 'blocks': 10, 'ticks': 200, 'pair2': True}]
        for spec in specs:
            with self.subTest(spec=spec):
                self.assertEqual(norm(lua({'op': 'walk', 'spec': spec})), norm(json.loads(json.dumps(walk(spec)))))


class WalkOrderSetting(unittest.TestCase):
    """The walk order is the product setting: 'fastest' (default: a fresh live background answer first, then the list) / 'list'
    (the list order AFTER the failed server, wrapping)."""
    def test_ranked_after_wraps(self):
        m = model10()
        m['tunnels'][0]['active'] = 's4'
        self.assertEqual(ov_model.ranked(m, 't1', {'now': 1}), ['s1', 's2', 's3', 's5', 's6', 's7', 's8', 's9', 's10'])
        self.assertEqual(ov_model.ranked(m, 't1', {'now': 1, 'after': 's4'}),
                         ['s5', 's6', 's7', 's8', 's9', 's10', 's1', 's2', 's3'])
        self.assertEqual(ov_model.ranked(m, 't1', {'now': 1, 'after': 's4', 'blocked': {'s5': 9}, 'avoid_hosts': ['10.9.0.7']}),
                         ['s6', 's8', 's9', 's10', 's1', 's2', 's3'])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_ranked_lua_twin(self):
        for facts in ({'now': 1}, {'now': 1, 'after': 's4'}, {'now': 1, 'after': 's10', 'blocked': {'s1': 9, 's2': 0}},
                      {'now': 1, 'avoid_hosts': ['10.9.0.2']}):
            m = model10()
            self.assertEqual(lua({'op': 'ranked', 'facts': facts}), ov_model.ranked(m, 't1', facts))

    def test_list_order_goes_on_after_the_failed_server(self):
        m = model10()
        m['tunnels'][0]['active'] = 's4'
        st = {'fails': {'t1': 1}}
        act, _ = ov_ctl.decide(m, st, {'t1': {'ok': False}}, 10, {'server_order': 'list'}, None, {})
        self.assertEqual((act['do'], act['server']), ('server', 's5'))
        act, _ = ov_ctl.decide(m, st, {'t1': {'ok': False}}, 10, {}, None, {})  # 'fastest' without a background answer: the list
        self.assertEqual((act['do'], act['server']), ('server', 's1'))

    def test_fresh_live_first_unless_it_failed(self):
        m = model10()
        st = {'fails': {'t1': 1}, 'warm': {'ok': {'s7': 5}}}
        act, _ = ov_ctl.decide(m, st, {'t1': {'ok': False}}, 10, {}, None, {})
        self.assertEqual((act['server'], act.get('fresh')), ('s7', True))
        st['failed_at'] = {'t1': {'s7': 8}}  # it failed in a real attempt after the background answer: last
        act, _ = ov_ctl.decide(m, st, {'t1': {'ok': False}}, 10, {}, None, {})
        self.assertEqual(act['server'], 's2')

    def test_the_server_the_tunnel_died_on_is_a_failed_one(self):
        m = model10()
        _, st = ov_ctl.decide(m, {'fails': {'t1': 1}}, {'t1': {'ok': False}}, 10, {}, None, {})
        self.assertEqual(st['failed_at'], {'t1': {'s1': 10}})
        st = ov_ctl.prune(st, 10 + 1800, {})
        self.assertNotIn('failed_at', st)  # failed_memory: forgotten = untried again

    def test_check_waits_for_every_server(self):
        """after(): N silent in a row open the check only with untried 0 (the action of decide); an action without the key (older
        caller) keeps the old rule."""
        st = {'run': ['s2', 's3'], 'good': {'t1': 's1'}}
        a = {'do': 'server', 'tunnel': 't1', 'server': 's4', 'code': C('OWN-SERVER-CHANGE'), 'untried': 5}
        s2 = ov_ctl.after(st, a, False, 10, {'check_after': 3})
        self.assertIsNone(s2['check'])
        self.assertEqual(s2['run'], ['s2', 's3', 's4'])
        s3 = ov_ctl.after(st, dict(a, untried=0), False, 10, {'check_after': 3})
        self.assertIsNotNone(s3['check'])
        s4 = ov_ctl.after(st, {k: v for k, v in a.items() if k != 'untried'}, False, 10, {'check_after': 3})
        self.assertIsNotNone(s4['check'])

    def test_lane_and_async_failures_never_feed_the_pair_run(self):
        """Nano fix72e p1 X1: the silent servers in a row of a lane / an asynchronous repair are not the pair's evidence."""
        st = {'run': ['s2']}
        for extra in ({'lane': True}, {'async': True}):
            a = dict({'do': 'server', 'tunnel': 't2', 'server': 's7', 'code': C('OWN-SERVER-CHANGE')}, **extra)
            self.assertEqual(ov_ctl.after(st, a, False, 10, {})['run'], ['s2'])
            self.assertEqual(ov_ctl.after(st, dict(a, diag='VPN-OWN-087'), False, 10, {})['run'], ['s2'])


B = ov_plan.gl_backup([{'.name': 'wgclient1', '.type': 'interface', 'proto': 'wgclient'},
                       {'.name': 'ovpnclient1', '.type': 'interface', 'proto': 'ovpnclient'}],
                      ['S95vpn-client'], ['ovpnclient1', 'wgclient1'], True, {'enabled': '1', 'booted': True})


class FakeGl(ov_exec.Ctx):
    """GL's clients come up after up_at[name] s of a fake clock (None = never); every other command answers 0."""
    def __init__(self, d, up_at):
        super().__init__(d, d)
        self.t, self.up_at, self.calls = 0.0, up_at, []

    def clock(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def boot_id(self):
        return 'b'

    def run(self, argv, stdin=None, timeout=None, **kw):
        if argv[:1] == ['ubus'] and argv[3:4] == ['status']:
            at = self.up_at.get(argv[2][len('network.interface.'):])
            return 0, json.dumps({'up': at is not None and self.t >= at}), ''
        self.calls.append([int(self.t), ' '.join(argv)])
        if argv[:4] == ['ip', '-j', '-4', 'route']:
            return 0, '[{"dst":"default"}]', ''
        return 0, '', ''


def glwait(up_at):
    with tempfile.TemporaryDirectory() as d:
        ctx = FakeGl(d, up_at)
        plan = ov_plan.gl_restore_steps(B, {}, False)
        res = ov_exec.apply(ctx, plan, None, None, d + '/j.json', 'gl-restore')
        return {'phase': res['phase'], 'failed': res['failed'], 'gl_route': res['gl_route'], 'gl_late': res.get('gl_late'),
                'gl_seconds': res.get('gl_seconds'), 'calls': ctx.calls, 't': ctx.t}


class ReturnToGl(unittest.TestCase):
    """FAULT 2: the stand - OpenVPN up in 3 s, wgclient never within the wait."""
    def test_plan_order(self):
        p = ov_plan.gl_restore_steps(B, {}, False)
        kinds = [(s.get('argv') or [s.get('wait')])[:2] for s in p['steps'] if s['phase'] == 'gl-restore']
        self.assertEqual(kinds[0], ['uci', 'batch'])
        self.assertEqual(kinds[1][:2], ['sh', '-c'])                                   # route policy option + marker ...
        self.assertIn('route_policy.global.enabled=1', p['steps'][1]['argv'][2])
        self.assertLess(kinds.index(['/etc/init.d/vpn-client', 'start']), kinds.index(['gl-route']))  # ... before vpn-client start
        w = kinds.index(['gl-route'])
        self.assertIn(ov_plan.GL_NEUTRAL, p['steps'][w + 1]['argv'][2])                 # the hotplug right AFTER the wait
        wait = p['steps'][w]
        self.assertEqual((wait['seconds'], wait['all']), (120, 60))

    def test_every_client_quickly_is_ready_at_once(self):
        r = glwait({'ovpnclient1': 3, 'wgclient1': 20})
        self.assertEqual((r['phase'], r['gl_route'], r['gl_late']), ('COMMITTED', 'clients', []))
        self.assertLess(r['gl_seconds'], 25)

    def test_stand_wg_late_partial_completes(self):
        r = glwait({'ovpnclient1': 3, 'wgclient1': None})
        self.assertEqual((r['phase'], r['gl_route'], r['gl_late']), ('COMMITTED', 'partial', ['wgclient1']))
        self.assertTrue(60 <= r['gl_seconds'] < 62, r['gl_seconds'])
        hp = [c for c in r['calls'] if ov_plan.GL_NEUTRAL in c[1] and c[1].startswith('sh -c if')]
        self.assertEqual(len(hp), 1)
        self.assertGreaterEqual(hp[0][0], 60)  # GL's ifdown failover comes back only after the wait

    def test_wg_at_45s_waits_for_it(self):
        r = glwait({'ovpnclient1': 3, 'wgclient1': 45})
        self.assertEqual((r['gl_route'], r['gl_late']), ('clients', []))

    def test_nothing_up_rolls_back_after_120s(self):
        r = glwait({'ovpnclient1': None, 'wgclient1': None})
        self.assertEqual(r['phase'], 'ROLLED-BACK')
        self.assertIsNone(r['gl_route'])
        self.assertGreaterEqual(r['t'], 120)
        self.assertFalse(any(ov_plan.GL_NEUTRAL in c[1] and c[1].startswith('sh -c if') for c in r['calls']))  # hotplug never back

    def test_gl_route_up_same_verdict(self):
        """Nano fix72e p2 X1: gl_route_up gives the wait's verdict (partial / final accept one client)."""
        with tempfile.TemporaryDirectory() as d:
            ctx = FakeGl(d, {'ovpnclient1': 0, 'wgclient1': None})
            ifs = ['ovpnclient1', 'wgclient1']
            self.assertFalse(ov_exec.gl_route_up(ctx, ifs))
            self.assertTrue(ov_exec.gl_route_up(ctx, ifs, partial=True))
            self.assertTrue(ov_exec.gl_route_up(ctx, ifs, final=True))

    def test_late_client_at_90s_still_partial_at_60(self):
        r = glwait({'ovpnclient1': None, 'wgclient1': 90})
        self.assertEqual((r['phase'], r['gl_route'], r['gl_late']), ('COMMITTED', 'partial', ['ovpnclient1']))
        self.assertTrue(90 <= r['gl_seconds'] < 92)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_waits_the_same(self):
        for up_at in ({'ovpnclient1': 3, 'wgclient1': 20}, {'ovpnclient1': 3}, {'ovpnclient1': 3, 'wgclient1': 45}, {},
                      {'wgclient1': 90}):
            with self.subTest(up_at=up_at), tempfile.TemporaryDirectory() as d:
                got = lua({'op': 'glwait', 'up_at': up_at, 'backup': B, 'conf': d, 'ram': d})
                py = glwait({k: up_at.get(k) for k in ('ovpnclient1', 'wgclient1')})
                for k in ('phase', 'failed', 'gl_route', 'gl_late', 'gl_seconds'):
                    self.assertEqual(norm(got.get(k)), norm(py[k]), k)
                self.assertEqual([c[1] for c in got['calls']], [c[1] for c in py['calls']])

    def test_restore_done_says_162(self):
        import ov_main
        with tempfile.TemporaryDirectory() as d:
            lines = []
            app = ov_main.App(d + '/c', d + '/r', out=lines.append)
            app.ctx.run = lambda argv, *a, **k: (1, '', '')
            app._restore_done(B, {'gl_route': 'partial', 'gl_late': ['wgclient1'], 'gl_seconds': 60.3}, 'owner')
            got = [l for l in lines if l.startswith('VPN-OWN-162')]
            self.assertEqual(len(got), 1, lines)
            self.assertIn('late=wgclient1', got[0])
            self.assertIn('up=ovpnclient1', got[0])

    def test_rollback_range_covers_the_hotplug_step(self):
        """A failure of the hotplug step (after the wait, before our teardown) still rolls back to `on` (our objects untouched)."""
        import ov_main
        p = ov_plan.gl_restore_steps(B, {}, False)
        w = next(s['n'] for s in p['steps'] if s.get('wait') == 'gl-route')
        with tempfile.TemporaryDirectory() as d:
            app = ov_main.App(d + '/c', d + '/r', out=lambda l: None)
            seen = []
            app.ctx.run = lambda argv, *a, **k: (seen.append(argv) or (0, '', ''))
            app.set_mode = lambda m: seen.append(['mode', m])
            app._restore_count = lambda reason: None
            app._restore_failed(B, p, {'failed': w + 1, 'code': C('OWN-STEP-FAILED')}, 'owner', 'on')
            self.assertIn(['mode', 'on'], seen)


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class DaemonSpin(unittest.TestCase):
    """The daemon spin after the respawn (stage V 08:46-08:53): `sleep: invalid number '0.99'` x1940 and ov_netwd.lua:127 x1964."""
    def test_sleep_whole_seconds_on_busybox(self):
        got = lua({'op': 'sleep'})
        self.assertEqual(got['ran'], ['sleep 0.99', 'sleep 1', 'sleep 1', 'sleep 2'])  # one refused fraction, then whole seconds
        self.assertIs(got['frac'], False)

    def test_kmsg_eagain_false_is_no_record(self):
        got = lua({'op': 'kmsg'})
        self.assertTrue(got['ok'], got)
        self.assertEqual(got['lines'], ['first record'])
        self.assertTrue(got['ok2'], got)
        self.assertEqual(norm(got['lines2']), [])


BK = ov_plan.gl_backup([{'.name': 'wgclient1', '.type': 'interface', 'proto': 'wgclient'},
                        {'.name': 'wgclient2', '.type': 'interface', 'proto': 'wgclient', 'auto': '0'}],
                       ['S95vpn-client'], ['wgclient1'], True, {'enabled': '1', 'booted': True})
FACTS = [  # GL as GL (no sign of our hand-off) / the neutral hotplug / autostart taken / links gone / route policy option 0 / unread
    {'neutral': False, 'auto': {'wgclient1': None, 'wgclient2': '0'}, 'links': ['S95vpn-client'], 'rp': '1'},
    {'neutral': True, 'auto': {'wgclient1': None, 'wgclient2': '0'}, 'links': ['S95vpn-client'], 'rp': '1'},
    {'neutral': False, 'auto': {'wgclient1': '0', 'wgclient2': '0'}, 'links': ['S95vpn-client'], 'rp': '1'},
    {'neutral': False, 'auto': {'wgclient1': None, 'wgclient2': '0'}, 'links': [], 'rp': '1'},
    {'neutral': False, 'auto': {'wgclient1': None, 'wgclient2': '0'}, 'links': ['S95vpn-client'], 'rp': '0', 'booted': False},
    {},
    # Nano fix72e2 p2: the owner's GL route-policy switch (option 0, the marker stays) is no sign of our hand-off
    {'neutral': False, 'auto': {'wgclient1': None, 'wgclient2': '0'}, 'links': ['S95vpn-client'], 'rp': '0', 'booted': True}]
UNFINISHED = [False, True, True, True, True, True, False]


class StandFindings(unittest.TestCase):
    """The other findings of the stage V report (REPORT.ru.md): Н4 restore RPC, Н5 the code of a pair server change, Н6 the GL copy,
    Н7 the background check's «dead» verdict."""
    def test_h6_old_copy_kept_only_after_an_unfinished_return(self):
        self.assertEqual([ov_plan.gl_backup_unfinished(BK, f) for f in FACTS], UNFINISHED)

    def test_h7_background_dead_is_ordered_not_excluded(self):
        self.assertEqual(ov_ctl.warm_wait({'pending_wait': 11, 'dead_wait': 11}), 22)
        # a12-110 golden3 (decision 7): H7 holds for a verdict OLDER than walk_fresh (120 s; unknown now: ordered, never excluded); a
        # younger one is known dead and skipped (owner 23.11 «known-dead -> skip»)
        st = ov_ctl._st({'warm': {'fail': {'s2': -40, 's3': -39}}})
        to, fresh, untried = ov_ctl.walk_pick(model10(), st, 't1', 100, ov_ctl._cfg({}), {}, [], True)
        self.assertEqual((to, fresh, untried), ('s4', False, 8))  # s2/s3 (background «dead») after s4..s10, still untried
        st = ov_ctl._st({'warm': {'fail': {'s%d' % i: -40 for i in range(2, 11)}}})
        self.assertEqual(ov_ctl.walk_pick(model10(), st, 't1', 100, ov_ctl._cfg({}), {}, [], True)[0], 's2')  # never excluded
        st = ov_ctl._st({'warm': {'fail': {'s2': 95, 's3': 96}}})
        self.assertEqual(ov_ctl.walk_pick(model10(), st, 't1', 100, ov_ctl._cfg({}), {}, [], True), ('s4', False, 6))  # fresh: skipped
        st = ov_ctl._st({'warm': {'fail': {'s%d' % i: 95 for i in range(2, 11)}}})
        self.assertEqual(ov_ctl.walk_pick(model10(), st, 't1', 100, ov_ctl._cfg({}), {}, [], True)[0], None)  # all known dead: the walk is over

    def test_h5_pair_server_change_keeps_its_code(self):
        act, _ = ov_ctl.decide(model10(), {'fails': {'t1': 1}}, {'t1': {'ok': False}}, 10, {}, None, {})
        self.assertEqual((act['do'], act['code'], act['all_dead']), ('server', C('OWN-SERVER-CHANGE'), True))
        res = walk({'mode': 'static', 'dead': ['s%d' % i for i in range(1, 11)], 'ticks': 120})
        self.assertTrue(all(r[4] == C('OWN-SERVER-CHANGE') for r in res['trace'] if r[1] == 'server'))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_pure(self):
        st = {'warm': {'fail': {'s2': -40, 's3': -39}}}  # golden3: verdicts older than walk_fresh (H7: ordered, not excluded)
        got = lua({'op': 'pure', 'backup': BK, 'facts': FACTS, 'cfg': {'pending_wait': 11, 'dead_wait': 11}, 'st': st, 'now': 100})
        self.assertEqual(got['unfinished'], UNFINISHED)
        self.assertEqual(got['warm_wait'], 22)
        self.assertEqual(got['pick'], ['s4', False, 8])
        self.assertEqual(got['alldead'], ['server', C('OWN-SERVER-CHANGE'), True])

    def rpc_py(self, d):
        import ov_main
        conf, ram, root = d + '/c', d + '/r', d + '/root'
        for x in (conf, ram, root):
            os.makedirs(x, exist_ok=True)
        with open(conf + '/mode.json', 'w') as f:
            f.write('{"mode":"on"}')
        with open(conf + '/gl-backup.json', 'w') as f:
            json.dump(BK, f)
        app = ov_main.App(conf, ram, out=lambda l: None)
        app.root = root
        app.ctx.run = lambda argv, *a, **k: (1, '', '')
        r1 = app.rpc('ownvpn', json.dumps({'action': 'restore', 'version': 0}))
        spawned = ov_exec.read_json(root + '/spawned.json')
        r2 = app.rpc('ownvpn', json.dumps({'action': 'restore', 'version': 0}))
        stale = app.cmd_restore_bg('not-mine')
        with open(conf + '/mode.json', 'w') as f:
            f.write('{"mode":"off"}')
        bg = app.cmd_restore_bg(spawned[-1])
        return {'r1': {'code': r1['code'], 'done': r1['done'], 'restore': r1['status']['restore']}, 'cmd': spawned[-2],
                'r2': {'code': r2['code'], 'done': r2['done']}, 'stale': stale, 'bg': bg, 'after': ov_exec.read_json(ram + '/restore.json'),
                'op': ov_exec.read_json(ram + '/restore-op.json')}

    def check_rpc(self, r):
        self.assertEqual((r['r1']['code'], r['r1']['done']), (C('OWN-RESTORE-STARTED'), True))  # answered at once
        self.assertEqual(r['r1']['restore']['code'], C('OWN-RESTORE-STARTED'))                 # the page polls this
        self.assertEqual(r['cmd'], 'restore-bg')
        self.assertEqual((r['r2']['code'], r['r2']['done']), (C('OWN-PLAN-NOOP'), False))      # one return at a time
        self.assertEqual(r['stale'], C('OWN-PLAN-NOOP'))
        self.assertEqual(r['bg'], C('OWN-PLAN-NOOP'))  # the mode went off meanwhile: nothing to return
        self.assertEqual(r['after']['code'], C('OWN-PLAN-NOOP'))
        self.assertIsNone(r['op'])                     # the reservation is spent

    def test_h4_restore_rpc_is_asynchronous(self):
        with tempfile.TemporaryDirectory() as d:
            self.check_rpc(self.rpc_py(d))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_h4_lua_twin(self):
        with tempfile.TemporaryDirectory() as d:
            conf, ram, root = d + '/c', d + '/r', d + '/root'
            for x in (conf, ram, root):
                os.makedirs(x, exist_ok=True)
            with open(conf + '/mode.json', 'w') as f:
                f.write('{"mode":"on"}')
            with open(conf + '/gl-backup.json', 'w') as f:
                json.dump(BK, f)
            got = lua({'op': 'rpcrestore', 'conf': conf, 'ram': ram, 'root': root})
            got['op'] = None if got.get('op') in (None, {}) else got['op']
            self.check_rpc(got)

    def test_h4_worker_crash_never_leaves_started(self):
        """Nano fix72e2 p1 X1: a worker that dies inside the return writes VPN-OWN-033 (state unknown), never stays at 163."""
        import ov_main
        with tempfile.TemporaryDirectory() as d:
            conf, ram = d + '/c', d + '/r'
            os.makedirs(conf)
            app = ov_main.App(conf, ram, out=lambda l: None)
            ov_exec.write_json(app.r('restore-op.json'), {'id': 'x', 't': 0}, sync=False)
            with open(conf + '/mode.json', 'w') as f:
                f.write('{"mode":"on"}')

            def boom(reason):
                raise RuntimeError('boom')
            app.restore = boom
            with self.assertRaises(RuntimeError):
                app.cmd_restore_bg('x')
            self.assertEqual(ov_exec.read_json(app.r('restore.json'))['code'], C('OWN-STATE-UNKNOWN'))
            self.assertIsNone(ov_exec.read_json(app.r('restore-op.json')))

    def test_h4_page_polls_the_restore(self):
        js = (ROOT.parent / 'ui' / 'ownvpn.js').read_text(encoding='utf-8')
        self.assertIn("r.code==='VPN-OWN-163'", js)
        self.assertIn('data-ov-restore', js)


class Codes(unittest.TestCase):
    def test_new_code_is_known_everywhere(self):
        self.assertEqual(C('OWN-GL-PARTIAL'), 'VPN-OWN-162')
        self.assertEqual(ov_codes.CODES['VPN-OWN-162']['number'], '005-015-162')
        db = json.loads((ROOT.parent.parent / 'vendor' / 'errors' / 'errors.VPN.json').read_text(encoding='utf-8'))
        self.assertIn('VPN-OWN-162', json.dumps(db))
        self.assertIn('VPN-OWN-162', (ROOT.parent.parent / 'docs' / 'BUILTIN-HELP.ru.md').read_text(encoding='utf-8'))
        self.assertIn('VPN-OWN-162', (ROOT.parent.parent / 'docs' / 'BUILTIN-HELP.en.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
