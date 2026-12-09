# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-82 safety (Fable architecture review of -81, private/fix-a1270/FABLE-ARCH-REVIEW-a1281.ru.md):
A81-01 - a deny UNDER the DNS redirect (nft chain `input`, both firewall backends): LAN DNS that still has port 53 at the router's input
         (the iptables jump flushed by GL's firewall reload, IPv6 under the iptables backend) is dropped, never answered by GL's dnsmasq
         through the WAN; the tick's safety self-check runs BEFORE its early returns (frozen, gate held, return to GL failed);
Owner 26.11 (16) - in the mode ALL IPv6 out of the router's networks is blocked (forward: one drop for every source, the first rule;
         DNS: the input deny above) in the boot, closed (early boot) and repaired states, in both firewall backends;
A81-02 - owner 26.11 «защищать все сети»: every network of the router is protected, not only br-lan (hv_ov_out: a forwarded packet of any
         source goes only to our tunnels / br-lan / allowed LAN-side devices); per-network setting direct_ifaces («напрямую») leaves a
         network to GL's firewall (VPN-OWN-215 once per change);
A81-04 - every tick checks the ip rules and the blackholes of the applied state (netifd flushes the rules on its start and on
         `network restart`) and repairs them like the boot does (killswitch_routes + one diff plan), said with VPN-OWN-213;
A81-07 - a kernel that could not be read is UNKNOWN, never «every probe failed»: no probe, no decide(), no walk, no block; a plan that
         could not be built (converge -> None) is no verdict on a server; after KERNEL_UNREAD_SAY such ticks in a row VPN-OWN-214.
Python is the reference; every scenario runs on the Lua twin too (ov_driver_a82.lua) and both answers must be equal."""
import copy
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
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_emu  # noqa: E402
import ov_exec  # noqa: E402
import ov_kernel  # noqa: E402
import ov_main  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402
import test_ov_core as core  # noqa: E402
import test_ov_srv as srv  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_codes.code
CODE = re.compile(r'VPN-OWN-\d+')
UNKNOWN = C('OWN-STATE-UNKNOWN')


def model():
    """A WireGuard pair (t1, table 5201) and a WireGuard lane (t2, table 5202): fictitious keys and documentation addresses only."""
    m = srv.base()
    m.pop('openvpn')
    m['channels'][0]['members'] = ['t1']
    m['channels'][1]['members'] = ['t2']
    return m


def desired():
    """The applied state of model() (the module DNS on): rules 5200 (suppress), 5212 (lane mark), 5290 (pair iif); tables 5201/5202."""
    return ov_model.desired(model(), None, {'dns': 5358, 'local': [], 'conntrack': True})


def obs(d, rules=True, holes=True):
    """A kernel read of the applied state d (only what the tick's safety part looks at)."""
    return {'nft_present': True, 'links': [], 'rules': [dict(r) for r in d['rules']] if rules else [],
            'blackholes': [r['table'] for r in d['routes']] if holes else [d['routes'][0]['table']]}


class Steer(Exception):
    """The tick went past its safety part into the steering part (lanes_sync is its first step)."""


def run_py(case):
    """case: {conf, ram, model, fw, committed, ticks: [{kernel: [observed | None, ...], frozen: code | None, gate: code | None}]}
    -> [{'ret': code | 'steer', 'ev': ['kernel' | 'killswitch' | 'converge:<kind>' | 'say:<code>', ...]}] (one per tick)."""
    if case.get('cmd') == 'run_action':
        return run_action_py(case)
    if case.get('cmd') == 'direct':
        return run_direct_py(case)
    ev = []
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: ev.append('say:' + ((CODE.search(line or '') or [''])[0])))
    app.root = ''
    app.ctx.run = lambda argv, *a, **k: (0, '', '')
    app.ctx.sleep = lambda s: None
    app.mode = lambda: 'on'
    app.mode_allowed = lambda: {'ok': True, 'bad': False}
    app.model = lambda: copy.deepcopy(case['model'])
    app.own_sync = lambda m: None
    app.own_purge = lambda m: m
    app.fw_backend = lambda: case['fw']
    app.committed = lambda: copy.deepcopy(case.get('committed'))
    app.want = lambda m, only=None: copy.deepcopy(case.get('committed') or {})
    app.settings_changed = lambda m: False
    app.killswitch_routes = lambda m: ev.append('killswitch')
    app.converge = lambda m, d, kind='apply', *a, **k: (ev.append('converge:' + kind), {'phase': 'COMMITTED', 'code': None})[1]

    def lanes_sync(*_a, **_k):
        raise Steer()
    app.lanes_sync = lanes_sync
    out = []
    for t in case['ticks']:
        reads = list(t['kernel'])

        def kernel(_m, reads=reads):
            ev.append('kernel')
            o = reads.pop(0) if len(reads) > 1 else reads[0]
            return {'code': UNKNOWN if o is None else C('OWN-PLAN-NOOP'), 'observed': copy.deepcopy(o), 'handshakes': {}}
        app.kernel = kernel
        app.tick_gate = lambda now, g=t.get('gate'): g
        app._frozen = t.get('frozen') is not None
        app._frozen_code = t.get('frozen')
        del ev[:]
        try:
            ret = app.cmd_tick()
        except Steer:
            ret = 'steer'
        out.append({'ret': ret, 'ev': list(ev)})
    return out


def run_direct_py(case):
    said = []
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: None)
    app.say = lambda code, fields=None: said.append(code + ' ' + dict(fields or [])['direct'])
    out = []
    for d in case['steps']:
        app.settings['direct_ifaces'] = d
        del said[:]
        app.direct_note()
        out.append(list(said))
    return out


def run_action_py(case):
    """A81-07: run_action with a plan that could not be built (converge -> None, the WAN up) -> which controller keys changed."""
    said = []
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: said.append((CODE.search(line or '') or [''])[0]))
    app.root = ''
    app.ctx.run = lambda argv, *a, **k: (0, '', '')
    app.converge = lambda *a, **k: None
    app.wan_up = lambda: True
    app.save_model = lambda m: None
    app.proof_outcome = lambda sid, judged, *_o: said.append('proof:%s' % json.dumps(judged))  # walkfix R3: + outage
    cfg = app.ctl_cfg()
    now = 1000.0
    st0 = ov_ctl.prune({}, now, cfg)
    st = app.run_action(case['model'], case['act'], copy.deepcopy(st0), now, cfg, False)
    changed = sorted(k for k in set(st0) | set(st) if k not in ('att', 'gen') and json.dumps(st0.get(k), sort_keys=True)
                     != json.dumps(st.get(k), sort_keys=True))
    return {'changed': changed, 'said': said}


def run_lua(case):
    case = dict(case, ticks=[dict(t, kernel=[False if o is None else o for o in t['kernel']]) for t in case.get('ticks') or []])
    r = subprocess.run([LUA, str(HERE / 'ov_driver_a82.lua'), str(PKG / 'lua')], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=120)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    out = json.loads(r.stdout.strip().splitlines()[-1])
    if case.get('cmd') == 'direct':
        return [x if x != {} else [] for x in out]
    if isinstance(out, dict):
        for k in ('changed', 'said'):
            if out.get(k) == {}:
                out[k] = []
        return out
    for t in out:
        if t.get('ev') == {}:
            t['ev'] = []
    return out


class Mixin:
    drive = None

    def case(self, **kw):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        conf, ram = os.path.join(d.name, 'conf'), os.path.join(d.name, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        c = {'conf': conf, 'ram': ram, 'model': model(), 'fw': 'nft', 'committed': None}
        c.update(kw)
        return c

    # A81-07 ---------------------------------------------------------------------------------------------------------
    def test_unread_kernel_is_unknown_never_all_dead(self):
        """Four ticks whose kernel read fails: every tick ends with VPN-OWN-033 before any probe / decide() / plan (the old code went on
        with an empty device list: every tunnel «failed its probe», the walk began after 2 ticks); VPN-OWN-214 once, at the 3rd tick."""
        r = self.drive(self.case(ticks=[{'kernel': [None]}] * 4))
        self.assertEqual([t['ret'] for t in r], [UNKNOWN] * 4)
        said = [[e for e in t['ev'] if e.startswith('say:')] for t in r]
        self.assertEqual(said, [[], [], ['say:' + C('OWN-KERNEL-UNREAD')], []])
        for t in r:
            self.assertNotIn('killswitch', t['ev'])
            self.assertFalse([e for e in t['ev'] if e.startswith('converge:')])
        return r

    def test_unread_streak_ends_with_a_good_read(self):
        ok = {'nft_present': True, 'links': [], 'rules': [], 'blackholes': []}
        r = self.drive(self.case(ticks=[{'kernel': [None]}, {'kernel': [None]}, {'kernel': [ok]}, {'kernel': [None]},
                                        {'kernel': [None]}, {'kernel': [None]}]))
        self.assertEqual([t['ret'] for t in r], [UNKNOWN, UNKNOWN, 'steer', UNKNOWN, UNKNOWN, UNKNOWN])
        self.assertEqual(sum(1 for t in r for e in t['ev'] if e == 'say:' + C('OWN-KERNEL-UNREAD')), 1)  # the new streak, its 3rd tick
        self.assertIn('say:' + C('OWN-KERNEL-UNREAD'), r[5]['ev'])
        return r

    def test_no_plan_is_no_verdict_on_the_server(self):
        """converge() -> None (the kernel was not read when the plan was to be built): the server was never asked - no strike, no
        block, no cooling, no «failed now» skip (the old code judged it like a server that did not answer)."""
        act = {'do': 'server', 'tunnel': 't1', 'server': 's2', 'code': C('OWN-SERVER-CHANGE'), 'channel': 'c1'}
        r = self.drive(self.case(cmd='run_action', act=act))
        self.assertEqual(r['changed'], [])
        self.assertNotIn('proof:false', r['said'])
        self.assertNotIn(C('OWN-SERVER-BLOCKED'), r['said'])
        return r


    # A81-01 (b) -----------------------------------------------------------------------------------------------------
    def test_frozen_and_held_ticks_still_repair(self):
        """A frozen tick (GL cannot take over) and a tick the gate holds still repair a flushed iptables part / missing rules before
        they return (the old code returned first: after a firewall reload of GL the DNS redirect stayed away until the owner came)."""
        d = desired()
        flushed = dict(obs(d), ipt_hooked=False)
        rb = C('OWN-RESTORE-ROLLED-BACK')
        r = self.drive(self.case(fw='ipt', committed=d, ticks=[
            {'kernel': [flushed, dict(obs(d), ipt_hooked=True)], 'frozen': C('OWN-GL-BACKUP-BAD')},
            {'kernel': [dict(obs(d, rules=False), ipt_hooked=True), dict(obs(d), ipt_hooked=True)], 'gate': rb},
            {'kernel': [dict(obs(d), ipt_hooked=True)], 'frozen': C('OWN-GL-BACKUP-BAD')}]))
        self.assertEqual([t['ret'] for t in r], [C('OWN-GL-BACKUP-BAD'), rb, C('OWN-GL-BACKUP-BAD')])
        self.assertEqual(r[0]['ev'], ['kernel', 'say:' + C('OWN-BOOT-KILLSWITCH'), 'killswitch', 'converge:repair', 'kernel'])
        self.assertEqual(r[1]['ev'], ['kernel', 'killswitch', 'converge:repair', 'kernel', 'say:' + C('OWN-ROUTING-REPAIRED')])
        self.assertEqual(r[2]['ev'], ['kernel'])
        return r

    def test_unread_kernel_in_a_frozen_tick_changes_nothing(self):
        r = self.drive(self.case(ticks=[{'kernel': [None], 'frozen': C('OWN-GL-BACKUP-BAD')}]))
        self.assertEqual(r, [{'ret': C('OWN-GL-BACKUP-BAD'), 'ev': ['kernel']}])
        return r

    # A81-02 ---------------------------------------------------------------------------------------------------------
    def test_direct_networks_are_said_once_per_change(self):
        r = self.drive(self.case(cmd='direct', steps=[[], ['br-guest'], ['br-guest'], ['br-guest', 'wgserver', 'br-lan', 'ovw3'], [], []]))
        D = C('OWN-NET-DIRECT')
        self.assertEqual(r, [[], [D + ' br-guest'], [], [D + ' br-guest,wgserver'], [D + ' -'], []])
        return r

    # A81-04 ---------------------------------------------------------------------------------------------------------
    def test_missing_rules_are_repaired_by_the_next_tick(self):
        """tick 1 all there; tick 2 the rules are gone (netifd) -> the boot repair + VPN-OWN-213 (the old code saw only the nft table:
        no repair, the tick went on steering with a dead LAN); tick 3 the repair does not take -> said again (ok=false); tick 4 the
        same -> not repeated; tick 5 a blackhole gone -> repaired and said."""
        d = desired()
        full, gone, hole = obs(d), obs(d, rules=False), obs(d, holes=False)
        rep = ['kernel', 'killswitch', 'converge:repair', 'kernel', 'say:' + C('OWN-ROUTING-REPAIRED')]
        r = self.drive(self.case(committed=d, ticks=[{'kernel': [full]}, {'kernel': [gone, full]}, {'kernel': [gone, gone]},
                                                    {'kernel': [gone, gone]}, {'kernel': [hole, full]}]))
        self.assertEqual([t['ret'] for t in r], ['steer'] * 5)
        self.assertEqual([t['ev'] for t in r], [['kernel'], rep, rep, rep[:-1], rep])
        return r

    def test_nothing_missing_nothing_done(self):
        d = desired()
        r = self.drive(self.case(committed=d, ticks=[{'kernel': [obs(d)]}] * 3))
        self.assertEqual([t['ev'] for t in r], [['kernel']] * 3)
        return r


def lua_routing_missing(pairs):
    """The Lua twin of ov_plan.routing_missing for [(desired, observed)] (a pure function)."""
    prog = ("package.path='" + str(PKG / 'lua') + "/?.lua;'..package.path; local json=require('cjson'); local P=require('ov_plan'); "
            "local o={}; for i,c in ipairs(json.decode(io.read('*a'))) do o[i]=table.concat(P.routing_missing(c[1],c[2]),' ') end; "
            "print(json.encode(o))")
    r = subprocess.run([LUA, '-e', prog], input=json.dumps(pairs), capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr[-1500:])
    return [x.split() for x in json.loads(r.stdout)]


class DnsDeny(unittest.TestCase):
    """A81-01 (a): the input chain's deny in the canonical text, in the nft side of the iptables backend, and in the kernel reader."""

    def test_the_deny_is_in_both_backends(self):
        on = ov_plan.nft_text(['ovw1'], [], None, 5353, None)
        off = ov_plan.nft_text(['ovw1'], [], None, None, None)
        deny53 = ['add rule inet homensai_ov input iifname != "lo" udp dport 53 counter drop comment "hv_ov_dns53"',
                  'add rule inet homensai_ov input iifname != "lo" tcp dport 53 counter drop comment "hv_ov_dns53"',
                  # a12-84 F84-12: GL's AdGuard Home port, denied like :53 with the module DNS on
                  'add rule inet homensai_ov input iifname != "lo" udp dport 3053 counter drop comment "hv_ov_dns_adg"',
                  'add rule inet homensai_ov input iifname != "lo" tcp dport 3053 counter drop comment "hv_ov_dns_adg"',
                  # a12-85 R1: the deny by the ORIGINAL destination port (any NAT), except the delivery to the module resolver
                  'add rule inet homensai_ov input iifname != "lo" meta l4proto udp ct direction original ct original proto-dst '
                  '{ 53, 853 } udp dport != 5353 counter drop comment "hv_ov_dns53o"',
                  'add rule inet homensai_ov input iifname != "lo" meta l4proto tcp ct direction original ct original proto-dst '
                  '{ 53, 853 } tcp dport != 5353 counter drop comment "hv_ov_dns53o"']
        deny6 = ['add rule inet homensai_ov input iifname != "lo" meta nfproto ipv6 udp dport 53 counter drop comment "hv_ov_dns6"',
                 'add rule inet homensai_ov input iifname != "lo" meta nfproto ipv6 tcp dport 53 counter drop comment "hv_ov_dns6"',
                 'add rule inet homensai_ov input iifname != "lo" meta nfproto ipv6 meta l4proto udp ct direction original '
                 'ct original proto-dst { 53, 853 } counter drop comment "hv_ov_dns6o"',
                 'add rule inet homensai_ov input iifname != "lo" meta nfproto ipv6 meta l4proto tcp ct direction original '
                 'ct original proto-dst { 53, 853 } counter drop comment "hv_ov_dns6o"']
        for text, want in ((on, deny53), (off, deny6)):
            for t in (text, ov_plan.fw_nft_text(text)):  # the iptables backend keeps the input chain (filter, not nat)
                lines = t.split('\n')
                self.assertIn('add chain inet homensai_ov input { type filter hook input priority 0; policy accept; }', lines)
                self.assertIn('flush chain inet homensai_ov input', lines)
                self.assertEqual([x for x in lines if ' input ' in x and x.startswith('add rule')], want)
        self.assertNotIn('redirect', ov_plan.fw_nft_text(on))  # the redirect itself goes to iptables (IPv4 only) there
        self.assertIn('-p udp -m udp --dport 53 -j REDIRECT', ov_plan.ipt_text(on))

    def test_the_closed_and_boot_states_carry_the_deny(self):
        d = desired()
        for st in (d, ov_exec.closed(d), dict(d, fw='ipt'), ov_exec.closed(dict(d, fw='ipt'))):
            t = ov_plan.after(st)['nft']
            self.assertEqual(ov_kernel.nft_meta_text(t)['deny'],
                             ['ct/hv_ov_dns53o', 'ct/hv_ov_dns53o', 'fwd/hv_ov_leak6', 'fwd/hv_ov_out', 'tcp/hv_ov_dns53', 'udp/hv_ov_dns53'])

    def test_the_reader_needs_the_deny(self):
        listing = (HERE / 'fixtures' / 'nft_list_full.txt').read_text(encoding='utf-8')
        self.assertEqual(ov_kernel.nft_meta_list(listing)['deny'],
                         ['ct/hv_ov_dns53o', 'ct/hv_ov_dns53o', 'fwd/hv_ov_leak6', 'fwd/hv_ov_out', 'tcp/hv_ov_dns53', 'udp/hv_ov_dns53'])
        cut = '\n'.join(x for x in listing.split('\n') if 'hv_ov_dns53' not in x)
        self.assertEqual(ov_kernel.nft_meta_list(cut)['deny'], ['fwd/hv_ov_leak6', 'fwd/hv_ov_out'])  # without the deny: not the text


LEAK6 = 'add rule inet homensai_ov forward meta nfproto ipv6 counter drop comment "hv_ov_leak6"'


class Ipv6Blocked(unittest.TestCase):
    """Owner 26.11 (16): the explicit IPv6 forward drop for EVERY source (no iifname) is the first forward rule of every state the
    module applies: boot (the full state and the pair-first state), the closed state of the early boot / a failed boot (ov_exec.closed),
    the repair (a plan against a kernel without our table), the iptables backend's nft side - and the reader needs it."""

    def states(self):
        m = model()
        d = desired()
        pair = ov_model.desired(m, ['c1'], {'dns': 5358})
        out = {}
        for fw in (None, 'ipt'):
            for name, st in (('boot', d), ('boot-pair', pair), ('closed', ov_exec.closed(d))):
                st = dict(st, fw=fw) if fw else st
                out['%s/%s' % (name, fw or 'nft')] = ov_plan.after(st)['nft']
            plan = ov_plan.build(dict(d, fw=fw) if fw else d, {'links': [], 'peers': [], 'routes': [], 'blackholes': [], 'rules': [],
                                                               'nft': None, 'nft_present': False})
            out['repair/%s' % (fw or 'nft')] = plan['texts']['nft:final']
            if fw:
                out['repair-applied/ipt'] = plan['texts']['nftx:final']  # what the iptables backend really loads into nft
        return out

    def test_every_state_drops_all_ipv6_first(self):
        for name, text in self.states().items():
            for t in (text, ov_plan.fw_nft_text(text)):
                fwd = [x for x in t.split('\n') if x.startswith('add rule inet homensai_ov forward ')]
                self.assertEqual(fwd[0], LEAK6, name)
                self.assertEqual(sum(1 for x in fwd if 'ipv6' in x), 1, name)
                self.assertIn('add rule inet homensai_ov input iifname != "lo" udp dport 53 counter drop comment "hv_ov_dns53"',
                              t.split('\n'), name)  # the DNS part (A81-01): IPv6 DNS to the router never reaches GL's dnsmasq

    def test_without_the_module_dns_ipv6_dns_is_still_denied(self):
        t = ov_plan.after(dict(desired(), dns=None))['nft']
        self.assertEqual([x for x in t.split('\n') if ' input ' in x and x.startswith('add rule')],
                         ['add rule inet homensai_ov input iifname != "lo" meta nfproto ipv6 udp dport 53 counter drop comment "hv_ov_dns6"',
                          'add rule inet homensai_ov input iifname != "lo" meta nfproto ipv6 tcp dport 53 counter drop comment "hv_ov_dns6"',
                          'add rule inet homensai_ov input iifname != "lo" meta nfproto ipv6 meta l4proto udp ct direction original '
                          'ct original proto-dst { 53, 853 } counter drop comment "hv_ov_dns6o"',
                          'add rule inet homensai_ov input iifname != "lo" meta nfproto ipv6 meta l4proto tcp ct direction original '
                          'ct original proto-dst { 53, 853 } counter drop comment "hv_ov_dns6o"'])

    def test_the_early_boot_applies_the_closed_state(self):
        import inspect
        for fn in (ov_main.App.cmd_early, ov_main.App.cmd_boot):
            self.assertIn("ov_exec.closed(full), 'killswitch'", inspect.getsource(fn))

    def test_the_reader_needs_the_ipv6_drop(self):
        listing = (HERE / 'fixtures' / 'nft_list_full.txt').read_text(encoding='utf-8')
        cut = '\n'.join(x for x in listing.split('\n') if 'hv_ov_leak6' not in x)
        self.assertNotIn('fwd/hv_ov_leak6', ov_kernel.nft_meta_list(cut)['deny'])
        old = listing.replace('\t\tmeta nfproto ipv6 counter', '\t\tiifname "br-lan" meta nfproto ipv6 counter')
        self.assertIn('fwd/hv_ov_leak6', ov_kernel.nft_meta_list(old)['deny'])  # the older text: re-applied by its TEXT (state.json)


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class DnsDenyTwin(unittest.TestCase):
    def test_lua_reader_and_text_equal(self):
        listing = (HERE / 'fixtures' / 'nft_list_full.txt').read_text(encoding='utf-8')
        cut = '\n'.join(x for x in listing.split('\n') if 'hv_ov_dns53' not in x and 'hv_ov_leak6' not in x)
        texts = [ov_plan.nft_text(['ovw1'], [], None, 5353, None), ov_plan.nft_text(['ovw1'], [], None, None, None)]
        prog = ("package.path='" + str(PKG / 'lua') + "/?.lua;'..package.path; local json=require('cjson'); "
                "local K=require('ov_kernel'); local P=require('ov_plan'); local c=json.decode(io.read('*a')); local o={}; "
                "for i,t in ipairs(c.lists) do o[#o+1]=table.concat(K.nft_meta_list(t).deny,' ') end; "
                "for i,t in ipairs(c.texts) do o[#o+1]=table.concat(K.nft_meta_text(t).deny,' ') end; "
                "o[#o+1]=P.nft_text({'ovw1'},{},nil,5353,nil); o[#o+1]=P.nft_text({'ovw1'},{},nil,nil,nil); print(json.encode(o))")
        r = subprocess.run([LUA, '-e', prog], input=json.dumps({'lists': [listing, cut], 'texts': texts}), capture_output=True,
                           text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        out = json.loads(r.stdout)
        py = [' '.join(ov_kernel.nft_meta_list(listing)['deny']), ' '.join(ov_kernel.nft_meta_list(cut)['deny'])] \
            + [' '.join(ov_kernel.nft_meta_text(t)['deny']) for t in texts] + texts
        self.assertEqual(out, py)


def verdict(text, iif, oif, six=False):
    """A tiny reader of OUR forward-chain rule shapes (tests only): the first rule whose iifname / oifname / nfproto match decides; no
    rule = 'pass' (policy accept: GL's own firewall decides, as without the module)."""
    def m(spec, dev):
        neg = spec.startswith('!= ')
        names = re.findall(r'"([^"]+)"', spec)
        return (dev not in names) if neg else (dev in names)
    for line in text.split('\n'):
        if not line.startswith('add rule inet homensai_ov forward '):
            continue
        body = line[len('add rule inet homensai_ov forward '):]
        if body.endswith(' accept') or ' accept comment ' in body:
            act = 'accept'
        elif ' drop' in body:
            act = 'drop'
        else:
            continue  # the MSS rule: no verdict
        ok = True
        for key, dev in (('iifname', iif), ('oifname', oif)):
            g = re.search(key + r' ((?:!= )?(?:\{[^}]*\}|"[^"]*"))', body)
            if g and not m(g.group(1), dev):
                ok = False
        if 'meta nfproto ipv6' in body and not six:
            ok = False
        if ok:
            return act
    return 'pass'


class AllNetworks(unittest.TestCase):
    """A81-02 on the plan text of both backends: LAN + guest network + the clients of the router's own VPN server (+ an unknown LAN-side
    zone): only the LAN reaches the internet, and only through our tunnels; a network set to «напрямую» is untouched by the module."""

    def texts(self, direct=None):
        d = ov_model.desired(model(), None, {'dns': 5358, 'local': ['lan9'], 'direct': direct or []})
        t = ov_plan.after(d)['nft']
        return {'nft': t, 'ipt': ov_plan.fw_nft_text(ov_plan.after(dict(d, fw='ipt'))['nft'])}, d

    def test_the_guard_line(self):
        texts, d = self.texts()
        for name, t in texts.items():
            fwd = [x for x in t.split('\n') if x.startswith('add rule inet homensai_ov forward ')]
            i = next(n for n, x in enumerate(fwd) if x.endswith('comment "hv_ov_leak"'))
            self.assertEqual(fwd[i + 1], 'add rule inet homensai_ov forward oifname != { "br-lan", "ovw1", "ovw2", "lan9" } counter drop '
                                         'comment "hv_ov_out"', name)
            self.assertEqual(fwd[0], LEAK6, name)
            self.assertIn('add rule inet homensai_ov input iifname != "lo" udp dport 53 counter drop comment "hv_ov_dns53"', t.split('\n'))
        self.assertNotIn('direct', d)

    def test_every_network_is_protected(self):
        texts, _d = self.texts()
        cases = [('br-lan', 'ovw1', False, 'accept'), ('br-lan', 'eth0', False, 'drop'), ('br-lan', 'br-guest', False, 'drop'),
                 ('br-guest', 'eth0', False, 'drop'), ('wgserver', 'eth0', False, 'drop'), ('ovpnserver', 'pppoe-wan', False, 'drop'),
                 ('br-iot7', 'eth0', False, 'drop'), ('eth0', 'br-guest', False, 'drop'), ('wgserver', 'br-lan', False, 'pass'),
                 ('ovw1', 'br-lan', False, 'pass'), ('eth0', 'br-lan', False, 'pass'), ('br-lan', 'lan9', False, 'accept'),
                 ('br-lan', 'eth0', True, 'drop'), ('br-guest', 'eth0', True, 'drop'), ('wgserver', 'br-lan', True, 'drop'),
                 ('eth0', 'br-lan', True, 'drop')]
        for name, t in texts.items():
            for iif, oif, six, want in cases:
                self.assertEqual(verdict(t, iif, oif, six), want, '%s %s -> %s v6=%s' % (name, iif, oif, six))

    def test_a_direct_network_is_untouched(self):
        texts, d = self.texts(['wgserver', 'br-guest', 'br-lan', 'ovw7', 'lo', 'bad name', 'br-guest'])
        self.assertEqual(d['direct'], ['br-guest', 'wgserver'])  # never br-lan / ours / lo / a bad name; sorted, once
        for name, t in texts.items():
            for iif, oif, six in (('br-guest', 'eth0', False), ('eth0', 'br-guest', False), ('br-guest', 'eth0', True),
                                  ('wgserver', 'eth0', False), ('wgserver', 'eth0', True)):
                self.assertEqual(verdict(t, iif, oif, six), 'pass', '%s %s -> %s' % (name, iif, oif))
            for iif, oif, six, want in (('br-lan', 'eth0', False, 'drop'), ('br-lan', 'ovw1', False, 'accept'),
                                        ('br-iot7', 'eth0', False, 'drop'), ('br-lan', 'eth0', True, 'drop')):
                self.assertEqual(verdict(t, iif, oif, six), want, '%s %s -> %s' % (name, iif, oif))
            self.assertIn('add rule inet homensai_ov input iifname != { "lo", "br-guest", "wgserver" } udp dport 53 counter drop '
                          'comment "hv_ov_dns53"', t.split('\n'))
        closed = ov_exec.closed(d)
        self.assertEqual(closed['direct'], ['br-guest', 'wgserver'])
        self.assertEqual(ov_plan.after(closed)['nft'], ov_plan.after(dict(closed))['nft'])
        self.assertIn('iifname != { "br-guest", "wgserver" } oifname != {', ov_plan.after(closed)['nft'])

    def test_the_repair_re_applies_a_table_without_the_guard(self):
        listing = (HERE / 'fixtures' / 'nft_list_full.txt').read_text(encoding='utf-8')
        self.assertIn('fwd/hv_ov_out', ov_kernel.nft_meta_list(listing)['deny'])
        cut = '\n'.join(x for x in listing.split('\n') if 'hv_ov_out' not in x)
        self.assertNotIn('fwd/hv_ov_out', ov_kernel.nft_meta_list(cut)['deny'])

    def test_settings_change_is_a_plan(self):
        import inspect
        self.assertIn("'direct')", inspect.getsource(ov_main.App.settings_changed))


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class AllNetworksTwin(unittest.TestCase):
    def test_lua_text_and_desired_equal(self):
        cases = [[], ['wgserver', 'br-guest', 'br-lan', 'ovw7', 'lo', 'bad name', 'br-guest']]
        py = []
        for direct in cases:
            d = ov_model.desired(model(), None, {'dns': 5358, 'local': ['lan9'], 'direct': direct})
            py.append([d.get('direct') or [], ov_plan.after(d)['nft'], ov_plan.after(ov_exec.closed(d))['nft']])
        prog = ("package.path='" + str(PKG / 'lua') + "/?.lua;'..package.path; local json=require('cjson'); "
                "local Mo=require('ov_model'); local P=require('ov_plan'); local E=require('ov_exec'); local c=json.decode(io.read('*a')); "
                "local function strip(v) if v==json.null then return nil end if type(v)~='table' then return v end "
                "local o={} for k,x in pairs(v) do o[k]=strip(x) end return o end; local m=strip(c.model); local o={}; "
                "for i,dl in ipairs(c.cases) do local d=Mo.desired(m,nil,{dns=5358,['local']={'lan9'},direct=dl}); "
                "o[i]={table.concat(d.direct or {},' '),P.after(d).nft,P.after(E.closed(d)).nft} end; print(json.encode(o))")
        r = subprocess.run([LUA, '-e', prog], input=json.dumps({'model': model(), 'cases': cases}), capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        lua = [[x[0].split(), x[1], x[2]] for x in json.loads(r.stdout)]
        self.assertEqual(lua, py)


class RoutingMissing(unittest.TestCase):
    """A81-04: ov_plan.routing_missing names exactly the missing rules / blackholes (both twins)."""

    def pairs(self):
        d = desired()
        closed = ov_exec.closed(d)  # the kill-switch-only state keeps every rule and a blackhole in every table
        return [(d, obs(d), []), (d, obs(d, rules=False), ['rule:5200', 'rule:5212', 'rule:5290']),
                (d, obs(d, holes=False), ['hole:5202']), (d, {}, ['hole:5201', 'hole:5202', 'rule:5200', 'rule:5212', 'rule:5290']),
                (closed, obs(d, rules=False), ['rule:5200', 'rule:5212', 'rule:5290']), (closed, dict(obs(d), blackholes=[]),
                                                                                         ['hole:5201', 'hole:5202']),
                ({}, obs(d), []), (None, None, []),
                (d, dict(obs(d), rules=[dict(r, table=5299) for r in d['rules']]), ['rule:5200', 'rule:5212', 'rule:5290'])]

    def test_python(self):
        d = desired()
        self.assertEqual(sorted(r['prio'] for r in d['rules']), [5200, 5212, 5290])
        for a, b, want in self.pairs():
            self.assertEqual(ov_plan.routing_missing(a, b), want)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        pairs = [[a, b] for a, b, _w in self.pairs() if a is not None]
        self.assertEqual(lua_routing_missing(json.loads(json.dumps(pairs))), [ov_plan.routing_missing(a, b) for a, b in pairs])


class RoutingEmu(unittest.TestCase):
    """A81-04 on the kernel emulator (Python): the applied state, then netifd flushes every ip rule (or a blackhole is lost); the
    tick's repair (killswitch_routes, then ov_plan.build against the read) brings back EXACTLY the boot set and nothing else."""

    def kernel_rules_json(self, k):
        out = []
        for prio, spec in sorted(k.rules):
            spec = list(spec)
            x = {'priority': prio, 'src': 'all', 'table': spec[spec.index('lookup') + 1]}
            if spec[0] == 'iif':
                x['iif'] = spec[1]
                if 'suppress_prefixlength' in spec:
                    x['suppress_prefixlen'] = int(spec[-1])
            else:
                mark, mask = spec[1].split('/')
                x['fwmark'], x['fwmask'] = hex(int(mark, 16)), hex(int(mask, 16))
            out.append(x)
        return json.dumps(out)

    def read(self, k, d, marks):
        return dict(ov_plan.after(d), rules=ov_kernel.parse_rules(self.kernel_rules_json(k), marks), blackholes=sorted(k.blackholes))

    def repair(self, flush):
        m = ov_model.effective(model())
        d = desired()
        k = ov_emu.Kernel.from_observed(ov_plan.after(d))
        boot = core._kernel_obs(k)
        flush(k)
        marks = [c['mark'] for c in m['channels'] if c.get('mark')]
        missing = ov_plan.routing_missing(d, self.read(k, d, marks))
        seen = []
        rules_json = self.kernel_rules_json

        class Ctx:
            def run(self, argv, stdin=None):
                seen.append(' '.join(argv))
                if argv == ['ip', '-j', '-4', 'rule', 'show']:
                    return 0, rules_json(k), ''
                k.run(argv, stdin)
                return 0, '', ''
        self.assertTrue(ov_exec.routing_killswitch(Ctx(), m))
        plan = ov_plan.build(d, self.read(k, d, marks))
        for st in plan['steps']:
            core._run_step(k, plan, st)
            self.assertEqual(k.check(), [], st.get('argv'))
        self.assertEqual(core._kernel_obs(k), boot)  # exactly the boot set back
        self.assertEqual(ov_plan.routing_missing(d, self.read(k, d, marks)), [])
        return missing, seen, [' '.join(s['argv']) for s in plan['steps'] if s['kind'] == 'cmd']

    def test_netifd_flush_of_every_rule(self):
        missing, seen, steps = self.repair(lambda k: k.rules.clear())
        self.assertEqual(missing, ['rule:5200', 'rule:5212', 'rule:5290'])
        self.assertIn('ip rule add priority 5290 iif br-lan lookup 5201', seen)  # the pair rule first, by the boot helper
        self.assertEqual(sorted(steps), ['ip rule add priority 5200 iif br-lan lookup main suppress_prefixlength 0',
                                         'ip rule add priority 5212 fwmark 0x00020000/0x00ff0000 lookup 5202'])

    def test_lost_blackhole(self):
        missing, _seen, steps = self.repair(lambda k: k.blackholes.discard(5202))
        self.assertEqual(missing, ['hole:5202'])
        self.assertEqual(steps, [])  # the boot helper alone put it back


class Python(Mixin, unittest.TestCase):
    drive = staticmethod(run_py)


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class Lua(Mixin, unittest.TestCase):
    drive = staticmethod(run_lua)

    def test_twins_equal(self):
        for name in [n for n in dir(Mixin) if n.startswith('test_')]:
            with self.subTest(name):
                self.drive = run_lua
                lua = getattr(self, name)()
                self.drive = run_py
                py = getattr(self, name)()
                self.assertEqual(lua, py)


if __name__ == '__main__':
    unittest.main()
