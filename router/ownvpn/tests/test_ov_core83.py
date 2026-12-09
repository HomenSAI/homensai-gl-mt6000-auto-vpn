# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-83: the fixes of the independent review of -82 (private/fix-a1270/OPUS-REVIEW-82-CORE.ru.md).
  R82-01 «держать страну» + an OpenVPN carrier abroad              -> test_ov_hold.HomeDead (+ Wait.test_back_home_and_the_return_after_leaving)
  R82-02 DNS only through the VPN in every state                  -> InitGuardDns, HoldDns (init guard: :53 / :853; the hold keeps the IPv4 deny)
  R82-03 no hold for a GL VPN that will never come                 -> HoldNone, HoldKeep (+ test_ov_a82m.HoldUntilGlVpn.test_no_gl_client_known_ends_the_hold;
                                                                     Nano n83core X1: HoldKeep.test_the_hold_record_names_every_gl_client)
  R82-04 the orphan reads its copy without lua-cjson               -> OrphanPlan
  R82-05 the orphan keeps the guard until GL's VPN                 -> router/tests/test_ownvpn_package_lifecycle.OrphanedBootService
  R82-06 W1 for the lanes and the OpenVPN hosts                    -> LaneEpisode, OvpnEpisode (+ shared case ov_cases_w lane-walk-new-episode)
  R82-07 a permanent refusal is said once and holds the plans      -> Refusal
  R82-08 / R82-10 the «direct» networks in the nft text            -> NftDirect
  R82-09 direct_ifaces in the twin file contract                   -> NftDirect.test_twin_lists
  R82-11 the states that wait for the owner reach Telegram         -> Notices
  R82-12 a frozen tick repairs only the guard                      -> FrozenRepair
Every pure call is replayed on the Lua twin (Twin / Twins); the App-level cases run on both twins (ov_driver_core83.lua)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
VPN = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-vpn'
LIBLUA = (PKG / 'lua').resolve()
INIT = PKG / 'service' / 'homensai-ov.init'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases as G  # noqa: E402
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_model  # noqa: E402
import ov_ovpn  # noqa: E402,F401 (through the twin)
import ov_ovprof  # noqa: E402,F401 (through the twin)
import ov_plan  # noqa: E402
from test_ov_srv import Twin, host, entry  # noqa: E402
from test_ov_a82m import Twins, COPY  # noqa: E402
import test_ov_hold as H  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
SH = shutil.which('sh')


def lua_app(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_core83.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=120)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1200:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def tmp(t):
    d = tempfile.mkdtemp()
    t.addCleanup(shutil.rmtree, d, True)
    return d


class Codes(unittest.TestCase):
    def test_new_codes(self):
        for k, n in (('OWN-HOLD-HOME-DEAD', '260'), ('OWN-GL-HOLD-NONE', '261'), ('OWN-ORPHAN-HOLD', '262')):
            c = C(k)
            self.assertEqual((c, ov_codes.CODES[c]['number']), ('VPN-OWN-' + n, '005-015-' + n))
            self.assertTrue(ov_codes.CODES[c]['ru'] and ov_codes.CODES[c]['en'])


# ---------------------------------------------------------------------------------------------------------------------- R82-02
SINK = '#!/bin/sh\necho "nft $*" >>"$LOG"\nif [ "$1" = "-f" ]; then cat "$2" >>"$NFT_IN"; fi\nexit 0\n'  # a12-106: a file, never /dev/stdin
# a12-106: the iptables / ip6tables of the guard's fallback (`-C` = the rule is not there yet, `-D` / `-L` = nothing to remove / gone)
IPT = '#!/bin/sh\necho "$(basename "$0") $*" >>"$LOG"\ncase "$2" in -C|-L|-D) exit 1 ;; esac\nexit 0\n'
SYSCTL = '#!/bin/sh\necho "sysctl $*" >>"$LOG"\n[ "$1" = "-n" ] && echo 1\nexit 0\n'
# a12-84 F83-08: an nft that refuses a transaction with an input chain (as an older nft could refuse the -83 DNS chain): nothing of it loads
REFUSE_INPUT = ('#!/bin/sh\necho "nft $*" >>"$LOG"\nif [ "$1" = "-f" ]; then x=$(cat "$2"); case "$x" in *"chain input"*) exit 1 ;; esac; '
                'printf "%s\\n" "$x" >>"$NFT_IN"; fi\nexit 0\n')


@unittest.skipUnless(SH, 'sh not installed')
class InitGuardDns(unittest.TestCase):
    """The init's independent block (boot during the hold until GL's VPN, an unknown / interrupted mode, the orphan): before, it held only
    the forward chain - GL's dnsmasq answered the LAN's DNS through the WAN while the LAN was closed."""

    def run_init(self, body, nft=SINK):
        d = tmp(self)
        for n, text in (('nft', nft), ('sysctl', SYSCTL), ('iptables', IPT), ('ip6tables', IPT)):
            with open(os.path.join(d, n), 'w', newline='\n') as f:
                f.write(text)
            os.chmod(os.path.join(d, n), 0o755)
        env = dict(os.environ, LOG=os.path.join(d, 'log'), NFT_IN=os.path.join(d, 'nft.in'), OV_RAM=os.path.join(d, 'ram'),
                   OV_CONF=os.path.join(d, 'conf'), OV_NFT=os.path.join(d, 'nft'), OV_SYSCTL=os.path.join(d, 'sysctl'),
                   OV_IPT=os.path.join(d, 'iptables'), OV_IP6T=os.path.join(d, 'ip6tables'))
        r = subprocess.run([SH, '-c', 'logger() { shift 2; echo "logger $*" >>"$LOG"; }\n. "%s"\n%s\n' % (INIT, body)], env=env,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = {}
        for n in ('log', 'nft.in'):
            p = os.path.join(d, n)
            out[n] = Path(p).read_text() if os.path.exists(p) else ''
        out['ram'] = os.path.join(d, 'ram')
        return out

    def test_the_guard_drops_dns_of_every_network_to_the_router(self):
        o = self.run_init('ov_guard early-restoring')
        t = o['nft.in']
        self.assertIn('table inet homensai_ov_guard', t)
        self.assertIn('type filter hook forward priority -400; policy drop;', t)  # the block itself stays
        self.assertIn('chain input', t)
        self.assertIn('type filter hook input priority -400; policy accept;', t)  # LuCI / SSH / DHCP stay
        self.assertIn('iifname != "lo" udp dport { 53, 853, 3053 } counter drop', t)  # F84-12: + AdGuard Home
        self.assertIn('iifname != "lo" tcp dport { 53, 853, 3053 } counter drop', t)
        self.assertIn('sysctl -w net.ipv4.ip_forward=0', o['log'])
        self.assertIn('logger VPN-OWN-136 early=guard why=early-restoring nft=forward:0,input:0,ct:0', o['log'])

    def test_f83_08_an_nft_that_refuses_the_input_chain_keeps_the_forward_drop(self):
        # a12-84 F83-08 (Fable -83): one `nft -f` with both chains was all or nothing - an nft refusing the new input chain lost the
        # forward drop too. Now two transactions: the forward drop stands alone, the refusal is in the log line.
        o = self.run_init('ov_guard early-on', REFUSE_INPUT)
        t = o['nft.in']
        self.assertIn('table inet homensai_ov_guard', t)
        self.assertIn('type filter hook forward priority -400; policy drop;', t)  # loaded
        self.assertNotIn('chain input', t)  # refused (never loaded)
        self.assertIn('logger VPN-OWN-136 early=guard why=early-on nft=forward:0,input:1,ct:0', o['log'])
        self.assertIn('sysctl -w net.ipv4.ip_forward=0', o['log'])
        self.assertEqual(o['log'].count('nft -f '), 3)  # a12-85: + the ct deny (own transaction)
        self.assertNotIn('nft -f -', o['log'])  # a12-106: GL 4.11 has no /dev/stdin

    def test_the_shell_lift_gives_the_forwarding_back(self):
        o = self.run_init('ov_guard orphan-hold-on\nov_guard_lift')
        self.assertIn('nft delete table inet homensai_ov_guard', o['log'])
        self.assertIn('sysctl -w net.ipv4.ip_forward=1', o['log'])
        self.assertFalse(os.path.exists(os.path.join(o['ram'], 'guard.json')))


class HoldDns(Twin):
    """The return's kept state (the hold until GL's VPN) denies the IPv4 DNS of every network to the router also when the module DNS is
    off (owner «GL's DNS»): GL's dnsmasq would answer through the WAN while GL's VPN is not up yet."""

    def test_nft_text_deny(self):
        on = self.call('ov_plan.nft_text', ['ovw1'], [], None, None, None, None, True)
        off = self.call('ov_plan.nft_text', ['ovw1'], [], None, None, None, None, False)
        self.assertIn('add rule inet homensai_ov input iifname != "lo" udp dport 53 counter drop comment "hv_ov_dns53"', on)
        self.assertIn('add rule inet homensai_ov input iifname != "lo" meta nfproto ipv6 udp dport 53 counter drop comment "hv_ov_dns6"', off)

    def test_the_kept_state_of_the_hold(self):
        d = dict(ov_model.desired(G.model_of(0)), deny53=True)
        keep = self.call('ov_exec.closed', d)
        self.assertIs(keep.get('deny53'), True)
        self.assertNotIn('deny53', self.call('ov_exec.closed', ov_model.desired(G.model_of(0))))
        plan = self.call('ov_plan.gl_restore_steps', COPY, {}, False, None, keep)
        self.assertTrue(any('hv_ov_dns53' in v for k, v in plan['texts'].items() if k.startswith('nft')), sorted(plan['texts']))
        self.assertNotIn('meta nfproto ipv6 udp dport 53', ''.join(v for k, v in plan['texts'].items() if k.startswith('nft')))


# ---------------------------------------------------------------------------------------------------------------------- R82-03
SECT_OFF = [{'.name': 'wgclient1', '.type': 'interface', 'proto': 'wgclient', 'auto': '0'},
            {'.name': 'ovpnclient3', '.type': 'interface', 'proto': 'ovpnclient', 'auto': '0'}]
COPY_OFF = ov_plan.gl_backup(SECT_OFF, ['S95vpn-client'], [], True, None, [], None, True, None)  # GL had no VPN on at the hand-off
UCI_TWO = ("network.wgclient1=interface\nnetwork.wgclient1.proto='wgclient'\nnetwork.wgclient1.auto='0'\n"
           "network.ovpnclient3=interface\nnetwork.ovpnclient3.proto='ovpnclient'\nnetwork.ovpnclient3.auto='0'\n"
           "network.lan=interface\nnetwork.lan.proto='static'\n")
UCI_NONE = "network.lan=interface\nnetwork.lan.proto='static'\n"


class HoldNone(Twin):
    def test_cases(self):
        self.assertEqual(self.call('ov_plan.gl_hold_none', COPY, []), 'none')  # GL has no VPN client at all
        self.assertEqual(self.call('ov_plan.gl_hold_none', COPY, ['lan']), 'none')
        self.assertIsNone(self.call('ov_plan.gl_hold_none', COPY, None))  # the list could not be read: hold (never a guess)
        self.assertEqual(self.call('ov_plan.gl_hold_none', COPY_OFF, ['ovpnclient3', 'wgclient1']), 'off')
        self.assertIsNone(self.call('ov_plan.gl_hold_none', COPY, ['wgclient1', 'wgclient2']))  # wgclient2 was up: GL brings it up
        self.assertIsNone(self.call('ov_plan.gl_hold_none', {'schema': 0}, ['wgclient1']))  # an emergency copy: unknown = hold
        on = ov_plan.gl_backup([dict(SECT_OFF[0], auto='1')], [], [], True, None, [], None, True, None)
        self.assertIsNone(self.call('ov_plan.gl_hold_none', on, ['wgclient1']))  # an autostart client


class HoldKeep(Twins):
    """The decision of every return to GL (owner, setting off, tick gate, watchdog, all_dead=gl): hold only for a GL VPN that comes."""

    def prep(self, copy):
        def p(conf, ram, root):
            self.put(conf, 'mode.json', {'mode': 'on'})
            self.put(conf, 'model.json', G.model_of(0))
            self.put(conf, 'gl-backup.json', copy)
        return p

    def test_no_gl_vpn_no_hold(self):
        for copy, uci, why in ((COPY_OFF, UCI_TWO, 'off'), (COPY, UCI_NONE, 'none')):
            for twin, a, _, _, _ in self.both(self.prep(copy), [['uci_answer', uci], ['hold_keep', 'setting-off']]):
                self.assertEqual(a['results'][1], ['none'], (twin, why))
                line = [x for x in a['said'] if 'VPN-OWN-261' in x]
                self.assertTrue(line and 'why=' + why in line[0], (twin, a['said']))

    def test_a_gl_vpn_that_comes_is_held_with_the_dns_deny(self):
        for twin, a, _, _, _ in self.both(self.prep(COPY), [['uci_answer', UCI_TWO], ['hold_keep', 'owner']]):
            self.assertEqual(a['results'][1], ['keep-deny53'], twin)
        for twin, a, _, _, _ in self.both(self.prep(COPY_OFF), [['hold_keep', 'owner']]):  # the GL list unreadable: never a guess
            self.assertEqual(a['results'][0], ['keep-deny53'], twin)

    def test_the_hold_record_names_every_gl_client(self):
        # Nano n83core X1 (review of the core fixes): with a copy that tells nothing (damaged / emergency: gl_backup_ok false) the hold
        # waits for every GL client that exists now - also one without its autostart value (the Lua twin reads f.names; the Python
        # twin's gl_facts keeps such a client in 'auto' with None, and _hold_begin reads 'names' too). Never devs=[] (= no hold at all).
        uci = ("network.wgclient1=interface\nnetwork.wgclient1.proto='wgclient'\n"
               "network.ovpnclient3=interface\nnetwork.ovpnclient3.proto='ovpnclient'\nnetwork.ovpnclient3.auto='1'\n"
               "network.lan=interface\nnetwork.lan.proto='static'\n")
        for twin, a, _, _, _ in self.both(self.prep(COPY), [['uci_answer', uci], ['hold_begin', {}]]):
            self.assertEqual(a['results'][1], [['ovpnclient3', 'wgclient1']], (twin, a['said']))


# ---------------------------------------------------------------------------------------------------------------------- R82-04
@unittest.skipUnless(SH and LUA, 'sh / lua5.1 not installed')
class OrphanPlan(unittest.TestCase):
    """The orphan path (the module program gone) reads the kept copy with the firmware's Lua: lua-cjson when it is there, else the small
    decoder of the init - the same plan, never «the copy cannot be read» (a guard at every boot) only because cjson is missing."""

    def plan(self, path, lua):
        r = subprocess.run([SH, '-c', '. "%s"\nov_orphan_plan "$1"\necho "rc=$?"' % INIT, 'x', path], capture_output=True, text=True,
                           env=dict(os.environ, OV_LUA=lua, OV_CONF='/nonexistent', OV_RAM='/nonexistent'), timeout=30)
        return r.stdout

    def write(self, obj, compact=False):
        p = os.path.join(tmp(self), 'gl-backup.json')
        with open(p, 'w', encoding='utf-8') as f:
            f.write(json.dumps(obj, separators=(',', ':')) if compact else json.dumps(obj, indent=1, ensure_ascii=True))
        return p

    def test_the_same_plan_without_cjson(self):
        nocjson = 'env LUA_CPATH=/nonexistent/?.so lua5.1'
        self.assertNotEqual(subprocess.run(['env', 'LUA_CPATH=/nonexistent/?.so', LUA, '-e', 'require("cjson")'],
                                           capture_output=True).returncode, 0)  # the second interpreter really has no cjson
        b2 = dict(COPY, rules_via={'r1': 'wgclient2'}, lan=['wgclient2'], note='Ãœ "q" \\ /\t', extra=[None, 1.5e3, -2, True, {}])
        for b in (COPY, COPY_OFF, b2):
            for compact in (False, True):
                p = self.write(b, compact)
                a, n = self.plan(p, LUA), self.plan(p, nocjson)
                self.assertEqual(a, n, (b, compact))
                self.assertTrue(a.endswith('E\nrc=0\n'), a)
                devs = [x[2:] for x in a.splitlines() if x.startswith('D ')]
                self.assertEqual(devs, ov_plan.gl_hold_devs(b, []), a)  # R82-05: the GL clients GL brings up by itself
        bad = self.write(COPY)
        with open(bad, 'w') as f:
            f.write('{"schema": 1, "clients": [')
        self.assertEqual((self.plan(bad, LUA), self.plan(bad, nocjson)), ('rc=1\n', 'rc=1\n'))

    def test_no_lua_at_all_is_said(self):
        d = tmp(self)
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        with open(os.path.join(conf, 'gl-backup.json'), 'w') as f:
            json.dump(COPY, f)
        for n, text in (('nft', SINK), ('sysctl', SYSCTL)):
            with open(os.path.join(d, n), 'w', newline='\n') as f:
                f.write(text)
            os.chmod(os.path.join(d, n), 0o755)
        log = os.path.join(d, 'log')
        r = subprocess.run([SH, '-c', 'logger() { shift 2; echo "logger $*" >>"$LOG"; }\n. "%s"\nov_orphan on\n' % INIT], timeout=30,
                           env=dict(os.environ, LOG=log, NFT_IN=os.path.join(d, 'nft.in'), OV_CONF=conf, OV_RAM=ram, OV_LUA='/nonexistent/lua',
                                    OV_NFT=os.path.join(d, 'nft'), OV_SYSCTL=os.path.join(d, 'sysctl')), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('logger VPN-OWN-235 orphan=guard mode=on why=lua', Path(log).read_text())


# ---------------------------------------------------------------------------------------------------------------------- R82-06
LANES = {'dst_net1': {'character': 'normal', 'other_country': True, 'other_protocol': True, 'return_after': 300}}
CFG = {'bridge': 'on', 'return_primary': 'never', 'fails_needed': 2, 'restart': 'off', 'attempts_per_min': 99, 'budget_lane': 99}


class LaneEpisode(Twin):
    """The golden rule W1 (owner: every live server of the protocol in EVERY failure episode, then the other protocol): before, a lane
    skipped a server an EARLIER failure had blocked (30 min) - the new episode left its country with a home server never tried."""

    def lanes(self, st, now=1000):
        return self.call('ov_ctl.decide_lanes', H.model(), st, {'t2': False, 'v2': True}, now, CFG, LANES, True, {'ovpn_next': {'v2': False}})

    def test_an_earlier_block_is_tried_before_another_country(self):
        st = {'fails': {'t2': 2}, 'blocked': {'s9': 2500}, 'strikes': {'s9': [1, 700]}, 'failed_at': {'t2': {'s9': 700}}}
        act, st2 = self.lanes(st)
        self.assertEqual((act['do'], act['server'], act['code']), ('server', 's9', C('OWN-SERVER-CHANGE')))  # before: s11 (pl)
        self.assertEqual(st2['walk_ep'], {'t2': 1000})  # the lane's failure episode starts at its death

    def test_a_block_of_this_episode_still_skips(self):
        st = {'fails': {'t2': 2}, 'blocked': {'s9': 2500}, 'strikes': {'s9': [1, 990]}, 'failed_at': {'t2': {'s9': 990}},
              'walk_ep': {'t2': 980}}
        act, _s = self.lanes(st)
        self.assertEqual((act['server'], act['code']), ('s11', C('OWN-LANE-OTHER-COUNTRY')))  # s9 was tried in THIS episode

    def test_the_held_country_keeps_its_old_ones_too(self):
        # «держать страну» (nl) for the lane: the earlier-blocked s9 is the only other nl server - tried, never skipped
        m = H.model(None, H.NL)
        st = {'fails': {'t2': 2}, 'blocked': {'s9': 2500}, 'strikes': {'s9': [1, 700]}}
        v = ov_model.hold_view(m, {}, {'v2': 'nl'})
        act, _s = self.call('ov_ctl.decide_lanes', v, st, {'t2': False, 'v2': False}, 1000, CFG, LANES, True, {'ovpn_next': {'v2': False}})
        self.assertEqual((act['do'], act.get('server')), ('server', 's9'))


class OvpnEpisode(Twin):
    """W1 for the OpenVPN hosts: a host held (30 min) by an EARLIER failure episode of its member is tried once in the new one - after the
    never-failed hosts; a host of THIS episode stays held (its own walk memory); the login gap / pace still apply."""

    def setup(self):
        e = entry('v1', [host('198.51.100.1', id='h1'), host('198.51.100.2', id='h2'), host('198.51.100.3', id='h3')])
        st = {'soft': {'198.51.100.1': [1, 300], '198.51.100.2': [1, 100], '198.51.100.3': [1, 400]},
              'held': {'198.51.100.1': 2100, '198.51.100.2': 1900, '198.51.100.3': 2200}}
        return e, st

    def test_an_earlier_episodes_host_is_tried(self):
        e, st = self.setup()
        idx, code, _why = self.call('ov_ovprof.pick', e, 0, st, 500, None, None)
        self.assertEqual((idx, code), (None, C('OWN-OVPN-NO-CANDIDATE')))  # before: every host held - the walk «ended»
        idx, code, _why = self.call('ov_ovprof.pick', e, 0, st, 500, None, {'ep': 250})
        self.assertEqual((idx, code), (1, None))  # h2 failed at 100 < 250: untried in this episode
        self.assertEqual(self.call('ov_ovprof.candidates', e, 0, st, 500, 250), [1, 2, 0])
        self.assertFalse(self.call('ov_ovpn.tried', st, '198.51.100.2', 500, 250))
        self.assertTrue(self.call('ov_ovpn.tried', st, '198.51.100.2', 500))
        self.assertTrue(self.call('ov_ovpn.tried', st, '198.51.100.3', 500, 250))  # failed in this episode

    def test_never_failed_first_and_the_provider_limits_stay(self):
        e, st = self.setup()
        e['servers'].append(host('198.51.100.4', id='h4'))
        self.assertEqual(self.call('ov_ovprof.candidates', e, 0, st, 500, 250)[:2], [3, 1])  # h4 (never failed) before h2 (old)
        st2 = dict(st, last=490)  # the account logged in 10 s ago: the login gap holds even the old host
        ok, code, _at = self.call('ov_ovpn.may_try', st2, '198.51.100.2', 500, None, {'ep': 250})
        self.assertEqual((ok, code), (False, C('OWN-OVPN-LOGIN-GAP')))


# ---------------------------------------------------------------------------------------------------------------------- R82-07
EMPTY = {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': []}
REFUSE_STEPS = [[100, ''], [130, '', 'repair'], [159, ''], [161, ''], [170, 'clear']]


class Refusal(unittest.TestCase):
    """Before: «no plan = no verdict» also for a PERMANENT refusal (a foreign route in our table): the same switch every tick, a log line
    per second, the walk never moved on. Now: said once per REFUSE_HOLD (retry_in), no decided plan tried meanwhile, then one check."""

    def py(self):
        d = tmp(self)
        said = []
        app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=said.append)
        os.makedirs(os.path.join(d, 'ram'), exist_ok=True)
        box = {'now': 0, 'foreign': True}
        app.ctx.clock = lambda: box['now']
        app.ctx.run = lambda *a, **k: (1, '', '')  # nothing reaches a real command
        app.kernel = lambda m: dict({'observed': ov_plan.after(EMPTY)},
                                    **({'foreign_routes': [{'table': 5201, 'dst': 'default', 'dev': 'eth9'}]} if box['foreign'] else {}))
        r = []
        m = {'channels': [], 'tunnels': [], 'servers': []}
        for step in REFUSE_STEPS:
            box['now'] = step[0]
            if step[1] == 'clear':
                box['foreign'] = False
            res = app.converge(m, EMPTY, step[2] if len(step) > 2 else 'switch')
            r.append([res['phase'] if res else None, app.refuse_skip(m, {'do': 'switch', 'tunnel': 't1'}), app.refuse_skip(m, {'do': 'none'})])
        return {'results': r, 'said': said}

    def check(self, a, twin):
        self.assertEqual(a['results'], [[None, True, False], [None, True, False], [None, True, False], [None, True, False],
                                        ['COMMITTED', False, False]], twin)
        lines = [x for x in a['said'] if 'VPN-OWN-102' in x]
        self.assertEqual(len(lines), 2, (twin, a['said']))  # at 100 and at 161 only (not at 130 / 159)
        self.assertTrue(all('retry_in=60' in x for x in lines), lines)

    def test_python(self):
        self.check(self.py(), 'py')

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua(self):
        d = tmp(self)
        os.makedirs(os.path.join(d, 'ram'))
        self.check(lua_app({'op': 'refuse', 'conf': os.path.join(d, 'conf'), 'ram': os.path.join(d, 'ram'), 'steps': REFUSE_STEPS}), 'lua')


# ---------------------------------------------------------------------------------------------------------------------- R82-12
class FrozenRepair(unittest.TestCase):
    def py(self, frozen):
        d = tmp(self)
        os.makedirs(os.path.join(d, 'ram'))
        app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda l: None)
        app.ctx.run = lambda *a, **k: (1, '', '')
        seen = []
        app.kernel = lambda m: {'observed': {'nft_present': False, 'links': [], 'rules': [], 'routes': [], 'blackholes': []}}
        app.committed = lambda: {'tag': 'committed'}
        app.want = lambda m, only=None: {'tag': 'want'}
        app.killswitch_routes = lambda m: None
        app.converge = lambda m, desired, kind='apply', *a, **k: seen.append([desired['tag'], kind])
        app._frozen = frozen
        app.tick_guard({'channels': [], 'tunnels': [], 'servers': []})
        return seen

    def test_frozen_repairs_the_applied_state_only(self):
        self.assertEqual(self.py(True), [['committed', 'repair']])
        self.assertEqual(self.py(False), [['want', 'repair']])  # a steering tick: the wanted plan as before
        if LUA:
            for frozen, want in ((True, 'committed'), (False, 'want')):
                d = tmp(self)
                got = lua_app({'op': 'frozen', 'conf': os.path.join(d, 'conf'), 'ram': os.path.join(d, 'ram'), 'frozen': frozen})
                self.assertEqual(got['seen'], [[want, 'repair']], frozen)


# ---------------------------------------------------------------------------------------------------------------------- R82-11
class Notices(unittest.TestCase):
    CALLS = [['VPN-OWN-229', [['reason', 'setting-off']]], ['VPN-OWN-226', [['reason', 'watchdog']]], ['VPN-OWN-229', [['reason', 'x']]]]

    def test_the_owner_states_reach_the_ring(self):
        d = tmp(self)
        os.makedirs(os.path.join(d, 'ram'))
        app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda l: None)
        got = [app.notice(c, f) for c, f in self.CALLS]
        self.assertEqual(got, ['gl-hold', 'needs-owner', None])  # once per kind per hour (NOTICE_EVERY)
        items = ov_exec.read_json(os.path.join(d, 'ram', 'notices.json'))['items']
        self.assertEqual([(x['kind'], x['key'], x['reason']) for x in items],
                         [('gl-hold', 'OWN-GL-HOLD', 'setting-off'), ('needs-owner', 'OWN-RETURN-NEEDS-OWNER', 'watchdog')])
        if LUA:
            d2 = tmp(self)
            os.makedirs(os.path.join(d2, 'ram'))
            self.assertEqual(lua_app({'op': 'notice', 'conf': os.path.join(d2, 'conf'), 'ram': os.path.join(d2, 'ram'),
                                      'calls': self.CALLS})['kinds'], got)

    def test_the_product_texts_both_twins(self):
        sys.path.insert(0, str(VPN))
        import telegram_report
        for k in ('needs-owner', 'gl-hold'):
            self.assertIn(k, telegram_report.OWNVPN_TEXT)
            item = {'kind': k, 'key': 'OWN-GL-HOLD', 'reason': 'owner'}
            self.assertIn('owner' if k == 'gl-hold' else 'GL', telegram_report.ownvpn_text(item, 'en'))
        if LUA:
            drv = ('package.path=%r..";"..package.path; local T=require("telegram"); local o={}; '
                   'for _,k in ipairs({"needs-owner","gl-hold"}) do o[#o+1]=T.OWNVPN_TEXT[k][1]; o[#o+1]=T.OWNVPN_TEXT[k][2] end; '
                   'io.write(table.concat(o,"\\0"))') % (str(VPN / 'lua') + '/?.lua')
            r = subprocess.run([LUA, '-e', drv], capture_output=True, cwd=str(VPN / 'lua'))
            self.assertEqual(r.returncode, 0, r.stderr.decode('utf-8', 'replace')[-500:])
            want = []
            for k in ('needs-owner', 'gl-hold'):
                want += list(telegram_report.OWNVPN_TEXT[k])
            self.assertEqual(r.stdout.decode('utf-8').split('\0'), want)


# ---------------------------------------------------------------------------------------------------------------------- R82-08/09/10
class NftDirect(Twin):
    def test_direct_both_ways_and_one_device_once(self):
        t = self.call('ov_plan.nft_text', ['ovw1'], [], ['br-guest'], 5354, None, ['br-guest'])
        leak6 = [x for x in t.split('\n') if 'hv_ov_leak6' in x][0]
        self.assertIn('iifname != { "br-guest" } oifname != { "br-guest" } meta nfproto ipv6 counter drop', leak6)  # R82-08
        out = [x for x in t.split('\n') if 'hv_ov_out' in x][0]
        self.assertEqual(out.count('"br-guest"'), 2, out)  # the exemption + ONE entry of the set (R82-10; before: two in the set)
        plain = self.call('ov_plan.nft_text', ['ovw1'], [], None, 5354, None, None)
        self.assertIn('add rule inet homensai_ov forward meta nfproto ipv6 counter drop comment "hv_ov_leak6"', plain)  # no direct: as before

    def test_twin_lists(self):
        self.assertIn('direct_ifaces', ov_exec.TWIN_LISTS['settings.json'])  # R82-09: a Lua {} reads as []
        self.assertEqual(ov_exec.read_json.__name__, 'read_json')


if __name__ == '__main__':
    unittest.main()
