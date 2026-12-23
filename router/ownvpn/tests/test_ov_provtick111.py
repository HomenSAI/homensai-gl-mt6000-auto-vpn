# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-111 critic stage 5 (Fable): an END-TO-END test of the REAL daemon tick (ov_main.App.cmd_tick / cmd_boot, the Python reference) with a
reserve provider configured. Until now the provider level (ov_provctl.decide_providers) was only run by the harness ov_stateful111, which
imitates the daemon; here the daemon's own code runs: cmd_tick -> prov_attach -> probes -> decide_providers -> prov_move -> converge ->
kernel, with a real model.json / state.json / ctl.json in a temporary conf dir.

What is faked (the edge of the process, nothing of the decisions): the kernel (ov_emu.Kernel: every plan of ov_plan.build is applied to it
step by step), the WireGuard probe (a tunnel answers when its kernel device has the allowed peer on an alive host), the WAN check, the clock
and the sleep. The handshake wait of a synchronous plan is imitated by converge(): a plan whose route device has no answering peer rolls back.
Model: WireGuard only (pair c1 = [t1] of NordVPN, reserve t3 of Proton): the OpenVPN executor needs processes and a login pace, which this
emulator does not have (the matrix of ov_stateful111 covers those); item 4 of the task (the reserve's WireGuard beside its OpenVPN) is
therefore checked on the model the daemon attaches (ov_model.reserve_up), see test_reserve_wg_never_beside_ovpn.
Scenarios (owner defaults; provider_return_after lowered to 30 s):
 1. every Nord server dead, every server tried -> VPN-OWN-561 then VPN-OWN-560; the pair table's route goes to the reserve device
    (ovw2), the blackhole stays, model.json has active t3;
 2. Nord answers again -> after provider_return_after VPN-OWN-563, the route is back on t1;
 3. a power cut on the reserve: a new App on the same conf dir -> cmd_boot (boot_model: the main provider), no LAN on the reserve before the
    main verdicts; Nord still dead -> the reserve takes it again without a second 561."""
import copy
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_emu  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_sitesim  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402
import ov_prov  # noqa: E402
import ov_stateful111 as sf  # noqa: E402

C = ov_codes.code
CODE = re.compile(r'VPN-OWN-\d+')
TABLE = 5201
RETURN_AFTER = 30


def wg_model(n=3, r=2):
    """sf.model_two without its OpenVPN entries: the pair c1 = [t1] (NordVPN, n servers), the reserve t3 (Proton, r servers, device ovw2)."""
    m = sf.model_two(n, 0, r, 0)
    m['openvpn'] = []
    for c in m['channels']:
        c['members'] = [x for x in c['members'] if not x.startswith('v')]
        if c.get('reserve'):
            for k in ('members', 'keep'):
                c['reserve'][k] = [x for x in c['reserve'][k] if not x.startswith('v')]
    return m


class World:
    """The outside: the kernel emulator, which hosts answer, the clock, the WAN."""

    def __init__(self, model):
        self.kernel = ov_emu.Kernel()
        self.alive = {s['host'] for s in model['servers']}
        self.nord = {s['host'] for s in model['servers'] if s['provider'] == 'nordvpn'}
        self.t = 1000.0
        self.wan = True
        self.lines = []
        self.routes_log = []  # (t, table, dev) every time the pair table's default route changes

    def power_cut(self):
        self.kernel = ov_emu.Kernel()  # nothing of the kernel survives a power cut

    def answers(self, dev):
        peers = self.kernel.peers.get(dev) or {}
        link = self.kernel.links.get(dev)
        return bool(self.wan and link and link['up'] and any(p['allowed'] and p['host'] in self.alive for p in peers.values()))

    def obs(self):
        o = self.kernel.observed()
        o['nft_present'] = self.kernel.nft is not None
        o['rules'] = [self.rule_dict(prio, spec) for prio, spec in o['rules']]  # the plan's observed form: a dict per rule
        return o

    @staticmethod
    def rule_dict(prio, spec):
        tb = spec[spec.index('lookup') + 1]
        d = {'prio': prio, 'table': int(tb) if tb.isdigit() else tb}
        if spec[0] == 'iif':
            d['iif'] = spec[1]
        else:
            d['mark'], d['mask'] = spec[1].split('/')
        if 'suppress_prefixlength' in spec:
            d['suppress'] = int(spec[spec.index('suppress_prefixlength') + 1])
        return d

    def route(self):
        return self.kernel.routes.get(TABLE)


def make_app(world, conf, ram):
    """An App whose edges are the world's: everything between (cmd_tick / cmd_boot / prov_* / converge's decisions) is the product code."""
    app = ov_main.App(conf, ram, out=lambda line: world.lines.append(line))
    ctx = app.ctx
    ctx.clock = lambda: world.t
    ctx.wall = lambda: 1.8e9 + world.t
    ctx.sleep = lambda s: None
    ctx.boot_id = lambda: 'boot-1'

    def run(argv, stdin=None, timeout=None, max_out=None):
        a = list(argv)
        if a == ['sh', '-s']:  # a13-137 stage 5: the site checks of the judge / the readiness map through the world's tunnels
            r = ov_sitesim.answer(stdin, world.answers)
            if r is not None:
                return r
        if a[:2] == ['ip', 'route'] or (a[:3] == ['ip', 'rule', 'add']):
            before = world.route()
            try:
                world.kernel.run(a, stdin)
            except ov_emu.EmuError:
                return 1, '', 'emu'
            if world.route() != before:
                world.routes_log.append((world.t, TABLE, world.route()))
            return 0, '', ''
        if a[:1] == ['ping']:
            return (0, '', '') if world.wan else (1, '', '')
        if a[:3] == ['ip', '-j', '-4']:
            return 1, '', ''
        return 0, '', ''
    ctx.run = run
    app.settings['test'] = 'off'
    app.mode = lambda: 'on'
    app.mode_allowed = lambda: {'ok': True, 'bad': False}
    app.tick_gate = lambda now: None
    app.gate = lambda boot=False: {'ok': True, 'reasons': [], 'unread': []}
    app.own_sync = lambda m: None
    app.own_purge = lambda m: m
    app.fw_backend = lambda: 'nft'
    app.fw_noct = lambda: True
    app.lanes_sync = lambda *a, **k: {}
    app.dns_ensure = lambda *a, **k: None
    app.boot_notes = lambda m: None
    app.guard_lift = lambda by: None
    app.wan_ready = lambda: True
    app.wan_devs_read = lambda: None
    app._wan_read = True
    app.wan_mtu_read = lambda: None
    app.clock_synced = lambda: True
    app.wan_up = lambda: bool(world.wan)
    app.ovpn_probe = lambda model, now: {}
    app.wg_kick = lambda *a, **k: None
    app.heartbeat = lambda *a, **k: None
    app.kernel = lambda model: {'code': C('OWN-PLAN-NOOP'), 'observed': world.obs(), 'handshakes': {}}

    def probe_many(items):
        return {tid: {'ok': world.answers(dev), 'rtt': 20.0 if world.answers(dev) else None} for tid, dev, _t, _tg in items}
    app.probe_many = probe_many

    def converge(model, desired, kind='apply', fail_closed=True, async_devs=None, hs=None, ready_add=None):
        """ov_plan.build on the live emulator + every step applied; a synchronous plan whose route device does not answer is rolled back."""
        plan = ov_plan.build(desired, world.obs(), fail_closed)
        saved = copy.deepcopy(world.kernel)
        for s in plan['steps']:
            if s['kind'] == 'wait':
                continue
            stdin = s.get('stdin')
            world.kernel.run(s['argv'], stdin, plan['texts'].get(stdin) if stdin else None)
        bad = world.kernel.check()
        assert not bad, bad
        rdev = world.route()
        if rdev is not None and rdev not in (async_devs or []) and kind in ('switch', 'server') and not world.answers(rdev):
            world.kernel = saved  # the handshake wait found no answer: the plan is rolled back
            return {'code': C('OWN-PLAN-NOOP'), 'phase': 'ROLLED-BACK', 'failed': None, 'waited': [[rdev, 0, False]],
                    'steps': len(plan['steps']), 'conntrack': []}
        app._commit_state(desired)
        return {'code': plan['code'], 'phase': 'COMMITTED', 'failed': None, 'waited': [], 'steps': len(plan['steps']), 'conntrack': []}
    app.converge = converge
    return app


class ProvTick(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='pt111-')
        self.addCleanup(shutil.rmtree, self.d, True)
        self.conf, self.ram = os.path.join(self.d, 'conf'), os.path.join(self.d, 'ram')
        os.makedirs(self.conf)
        os.makedirs(self.ram)
        self.model = wg_model()
        ov_exec.write_json(os.path.join(self.conf, 'model.json'), self.model, sync=False)
        ov_exec.write_json(os.path.join(self.conf, 'settings.json'),
                           {'test': 'off', 'bridge': 'off', 'hold_gl': False, 'provider_return_after': RETURN_AFTER}, sync=False)
        self.w = World(self.model)
        self.app = make_app(self.w, self.conf, self.ram)

    def saved(self):
        return ov_exec.read_json(os.path.join(self.conf, 'model.json'))

    def active(self):
        return self.saved()['channels'][0]['active']

    def codes(self, since=0):
        return [CODE.search(l).group(0) for l in self.w.lines[since:] if CODE.search(l or '')]

    def tick(self, n=1, step=1.0, until=None):
        for _ in range(n):
            self.w.t += step
            self.app.cmd_tick()
            if until is not None and until():
                return True
        return until is None

    def boot(self):
        self.assertEqual(self.app.cmd_boot(), C('OWN-PLAN-READY'))

    def settle_on_main(self):
        self.boot()
        self.tick(5)
        self.assertEqual(self.w.route(), 'ovw1')
        self.assertEqual(self.active(), 't1')

    def kill_nord(self):
        self.w.alive -= self.w.nord

    def test_outage_reserve_and_return(self):
        c561, c560, c563 = C('OWN-PROVIDER-EXHAUSTED'), C('OWN-PROVIDER-FAILOVER'), C('OWN-PROVIDER-RETURN')
        self.settle_on_main()
        self.assertEqual([c for c in self.codes() if c in (c560, c561, c563)], [])  # quiet while NordVPN answers
        mark = len(self.w.lines)
        # 1. every Nord server dead
        self.kill_nord()
        self.assertTrue(self.tick(900, until=lambda: self.active() == 't3'), 'never moved to the reserve; codes: %s' % self.codes(mark))
        said = self.codes(mark)
        self.assertEqual(said.count(c561), 1, said)
        self.assertEqual(said.count(c560), 1, said)
        self.assertLess(said.index(c561), said.index(c560), said)
        self.assertEqual(self.w.route(), 'ovw2')                      # the pair table goes out through the reserve device
        self.assertIn(TABLE, self.w.kernel.blackholes)               # the kill switch stays
        self.assertTrue(any(r[1][-1] == str(TABLE) and 'iif' in r[1] for r in self.w.kernel.rules))
        self.assertEqual(self.w.kernel.check(), [])
        # held on the reserve while NordVPN stays dead: no second 561 / 560, no flapping
        mark2 = len(self.w.lines)
        self.tick(200)
        self.assertEqual([c for c in self.codes(mark2) if c in (c560, c561, c563)], [])
        self.assertEqual(self.w.route(), 'ovw2')
        # 2. NordVPN answers again -> VPN-OWN-563 after provider_return_after, the route goes back to t1
        self.w.alive |= self.w.nord
        t_back = self.w.t
        mark3 = len(self.w.lines)
        self.assertTrue(self.tick(300, until=lambda: self.active() == 't1'), self.codes(mark3))
        self.assertIn(c563, self.codes(mark3))
        self.assertGreaterEqual(self.w.t - t_back, RETURN_AFTER)      # never earlier than the return window
        self.assertEqual(self.w.route(), 'ovw1')
        self.assertIn(TABLE, self.w.kernel.blackholes)
        self.assertEqual(self.w.kernel.check(), [])

    def test_power_cut_on_the_reserve(self):
        c561, c560 = C('OWN-PROVIDER-EXHAUSTED'), C('OWN-PROVIDER-FAILOVER')
        self.settle_on_main()
        self.kill_nord()
        self.assertTrue(self.tick(900, until=lambda: self.active() == 't3'))
        self.assertEqual(self.w.route(), 'ovw2')
        # 3. the power cut: the kernel is empty, a NEW App on the same conf dir boots; model.json says t3 until the boot normalises it
        self.assertEqual(self.active(), 't3')
        self.w.power_cut()
        self.w.t += 40
        self.w.routes_log = []
        self.app = make_app(self.w, self.conf, self.ram)
        mark = len(self.w.lines)
        self.boot()
        self.assertEqual(self.active(), 't1')  # ov_prov.boot_model: the boot starts on the main provider
        self.assertIn(TABLE, self.w.kernel.blackholes)
        self.assertEqual(self.w.kernel.check(), [])
        self.tick(2)  # no LAN on the reserve before the main verdicts
        self.assertNotIn('ovw2', [r[2] for r in self.w.routes_log])
        # NordVPN is still dead: the reserve takes the LAN again - without a second 561 (one per outage)
        self.assertTrue(self.tick(900, until=lambda: self.active() == 't3'), self.codes(mark))
        said = self.codes(mark)
        self.assertEqual(said.count(c561), 0, said)
        self.assertEqual(said.count(c560), 1, said)
        self.assertEqual(self.w.route(), 'ovw2')
        self.assertEqual(self.w.kernel.check(), [])

    def test_149_the_second_server_of_the_reserve(self):
        """a13-149: every NordVPN server and the FIRST Proton server dead -> the reserve goes to its second server and the LAN moves onto it"""
        self.settle_on_main()
        self.kill_nord()
        first = ov_model._by_id(self.saved()['tunnels'], 't3')['active']
        hosts = {s['id']: s['host'] for s in self.model['servers']}
        self.w.alive.discard(hosts[first])
        self.app.restart = lambda _m, tid, _a: self.w.answers('ovw1' if tid == 't1' else 'ovw2')  # the peer restart needs real handshakes
        self.assertTrue(self.tick(60, until=lambda: self.w.route() == 'ovw2'), self.w.lines[-8:])
        t3 = ov_model._by_id(self.saved()['tunnels'], 't3')
        self.assertNotEqual(t3['active'], first)
        self.assertIn(hosts[t3['active']], [p['host'] for p in self.w.kernel.peers['ovw2'].values() if p['allowed']])

    def test_149r6_swap_ends_the_openvpn_session_first(self):
        """Codex r6 #2 / #3: the reserve goes back from a dead OpenVPN member to WireGuard: its process ends BEFORE the peer is installed, and the
        server change plans from the same kept-up set (the peer it tests is there after it)"""
        m = sf.model_two(3, 0, 2, 1)
        ov_exec.write_json(os.path.join(self.conf, 'model.json'), m, sync=False)
        self.app = make_app(self.w, self.conf, self.ram)
        self.boot()
        self.tick(2)
        log = []

        class Tun:
            dev, job, table, idx, st, bad = 'ovo2', None, None, None, {}, None
            entry = {'servers': []}
        self.app._ov = {'v2': Tun()}
        self.app._ovdown = lambda t, now: log.append('down')
        inner = self.app.converge

        def converge(model, desired, *a, **k):
            log.append('ovw2' if any(p['dev'] == 'ovw2' for p in desired['peers']) else 'plan')
            return inner(model, desired, *a, **k)
        self.app.converge = converge
        real = ov_main.ov_provctl.decide_providers

        def decide(model, st, *a, **k):
            act, s = real(model, st, *a, **k)
            s['prov'] = dict(s.get('prov') or {}, up=['t3'])
            return {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'channel': 'c1', 'tunnel': 't3', 'server': 'p2', 'tier': 'reserve',
                    'down': ['v2'], 'up': ['t3'], 'all_dead': True}, s
        ov_main.ov_provctl.decide_providers = decide
        try:
            self.w.t += 1
            self.app.ovpn_facts = getattr(self.app, 'ovpn_facts', None)
            self.app.cmd_tick()
        finally:
            ov_main.ov_provctl.decide_providers = real
        self.assertEqual(log[0], 'down', log)
        self.assertGreaterEqual(log.count('ovw2'), 1, log)
        self.assertNotIn('plan', log[log.index('ovw2'):], log)  # no later plan without the peer just installed
        hosts = {s['id']: s['host'] for s in m['servers']}
        self.assertIn(hosts['p2'], [p['host'] for p in self.w.kernel.peers['ovw2'].values() if p['allowed']])

    def test_reserve_wg_never_beside_ovpn(self):
        """Item 4, on the model the daemon attaches (an OpenVPN member of the reserve exists): ov_model.reserve_up never holds the
        reserve's WireGuard tunnel and its OpenVPN together (one connection of the account), for every keep mode."""
        m = sf.model_two(3, 1, 2, 1)
        self.assertTrue([x for x in next(c for c in m['channels'] if c.get('role') == 'pair')['reserve']['members'] if x.startswith('v')])
        for keep in (0, 1, 2):
            f2 = ov_prov.attach_reserve(m, keep, 1)
            pair = next(x for x in f2['channels'] if x.get('role') == 'pair')
            pair['reserve']['primary'] = pair['reserve']['members'][0]
            pair['reserve']['up'] = list(pair['reserve']['keep'])
            up = ov_model.reserve_up(pair)
            self.assertFalse([x for x in up if x.startswith('t')] and [x for x in up if x.startswith('v')],
                             'one connection: %s kept up together (keep=%s)' % (up, keep))


if __name__ == '__main__':
    unittest.main()
