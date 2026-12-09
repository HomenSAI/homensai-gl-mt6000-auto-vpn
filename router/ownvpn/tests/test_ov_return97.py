# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-97: «return to GL -> enable «Свой VPN» again» (private/fix-a1270/ANALYSIS-95-RETURN-REENABLE.ru.md; stand -95
07:15 and -96 11:22-11:30, toggle82). Both twins (Python reference; the Lua twin through test_ov_srv.Twin and tests/ov_driver_return97.lua):
  A1  RTP_OFF / RTP_OFF_AGAIN: GL's rtp2.sh (its setup_instance_via.lua) set route_policy.global.enabled back to 1 - every route_policy
      `enabled` at 0 before the run is pinned to 0 again after it (a real sh against a stateful fake uci);
  A2  the hooks item flushes the BODIES rtp2.sh built (vpn_in_new_mark & co, -F not -X, the 2 base rules of ROUTE_POLICY stay) once no
      jump is left, the marker is gone and the mode is on; FULL_READ shows them (B lines = item hooks) so the healer takes them;
  C1  the enable reads the hosts GL's OpenVPN clients use before it stops them; a login to such a host waits GL_COOL (180 s) after the
      stop (VPN-OWN-360, a wait of the rule ovpn_unclean_pause - off = no wait); the walk takes the other hosts at once;
  C2  AUTH_FAILED at such a host within GL_COOL_AUTH (360 s) = GL's session: no account pause, the host held to the window end (361);
  WG  a tunnel link of ours left while the mode was off is removed before the bring-up (VPN-OWN-362): every tunnel comes up anew."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_main  # noqa: E402
import ov_mode  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_ovrun  # noqa: E402
import ov_plan  # noqa: E402
import test_ov_glfull84 as GF  # noqa: E402
from test_ov_srv import LUA, Twin, entry, host  # noqa: E402

C = ov_codes.code
POSIX = os.name == 'posix' and shutil.which('sh') is not None
H1, H2, H3 = '187.13.8.104', '187.13.8.120', '187.40.57.90'
STOP = 1000.0  # the uptime of the GL client stop
OFF = {'stops': {'master': 'on', 'rules': {'ovpn_unclean_pause': False}}}


def cool(hosts=(H1,), any_=False, at=STOP):
    return {'glcool': {'at': at, 'hosts': list(hosts), 'any': any_}}


# ------------------------------------------------------------------------------------------------------------------------------- C1 / C2
class GlSessionCoolDown(Twin):
    """C1 / C2 in ov_ovpn / ov_ovprof, Python == Lua."""

    def test_the_host_gl_left_waits_the_others_do_not(self):
        ok, code, at = self.call('ov_ovpn.may_try', cool(), H1, STOP + 4, None, None)
        self.assertEqual((ok, code, at), (False, C('OWN-OVPN-GL-SESSION'), STOP + ov_ovpn.GL_COOL))
        self.assertEqual(self.call('ov_ovpn.may_try', cool(), H2, STOP + 4, None, None), [True, None, None])
        self.assertEqual(self.call('ov_ovpn.may_try', cool(), H1, STOP + ov_ovpn.GL_COOL, None, None), [True, None, None])
        self.assertEqual(self.call('ov_ovpn.may_try', cool(), H1, STOP - 1, None, None), [True, None, None])  # before the stop: no record

    def test_unknown_gl_host_holds_every_host(self):
        ok, code, _at = self.call('ov_ovpn.may_try', cool((), True), H2, STOP + 10, None, None)
        self.assertEqual((ok, code), (False, C('OWN-OVPN-GL-SESSION')))

    def test_the_owner_switch_and_the_value_follow_the_unclean_rule(self):
        self.assertEqual(self.call('ov_ovpn.gl_cool_wait', None), ov_ovpn.GL_COOL)
        self.assertEqual(self.call('ov_ovpn.gl_cool_wait', {'unclean_pause': 400}), 400)
        self.assertEqual(self.call('ov_ovpn.gl_cool_wait', {'unclean_pause': 0}), 0)
        self.assertEqual(self.call('ov_ovpn.gl_cool_wait', OFF), 0)
        self.assertEqual(self.call('ov_ovpn.may_try', cool(), H1, STOP + 4, OFF, None), [True, None, None])
        ok, code, at = self.call('ov_ovpn.may_try', cool(), H1, STOP + 300, {'unclean_pause': 400}, None)
        self.assertEqual((ok, code, at), (False, C('OWN-OVPN-GL-SESSION'), STOP + 400))

    def test_the_walk_takes_the_next_host_at_once(self):
        e = entry('v1', [host(H1, id='h1'), host(H2, id='h2'), host(H3, id='h3')])
        idx, code, why = self.call('ov_ovprof.pick', e, None, cool(), STOP + 4, None, None)
        self.assertEqual((idx, code), (1, None))
        self.assertEqual(why, [{'idx': 0, 'code': C('OWN-OVPN-GL-SESSION'), 'at': STOP + ov_ovpn.GL_COOL}])
        # the only host is GL's: a WAIT of the account's own rule (never a failed attempt, the walk stays open)
        e1 = entry('v1', [host(H1, id='h1')])
        idx, code, why = self.call('ov_ovprof.pick', e1, None, cool(), STOP + 4, None, None)
        self.assertEqual((idx, code, why[0]['code']), (None, C('OWN-OVPN-NO-CANDIDATE'), C('OWN-OVPN-GL-SESSION')))
        self.assertEqual(ov_ovrun.WAIT_CODES[C('OWN-OVPN-GL-SESSION')], 'ovpn_unclean_pause')
        self.assertEqual(ov_ctl.OVPN_WAIT_RULE[C('OWN-OVPN-GL-SESSION')], 'ovpn_unclean_pause')
        self.assertIn(C('OWN-OVPN-GL-SESSION'), ov_main.App.PACE_CODES)

    def test_a_refusal_at_gls_host_is_no_account_pause(self):
        st, pol = self.call('ov_ovpn.auth_failed', cool(), H1, STOP + 30, None, None)
        self.assertEqual((pol['code'], pol['penalised'], pol['retry_at']), (C('OWN-OVPN-GL-SESSION-AUTH'), False, STOP + ov_ovpn.GL_COOL_AUTH))
        self.assertEqual(st['account']['until'], None)
        self.assertEqual(st['held'][H1], STOP + ov_ovpn.GL_COOL_AUTH)
        self.assertEqual(st['soft'][H1], [1, STOP + 30])
        self.assertTrue(self.call('ov_ovpn.tried', st, H1, STOP + 30))  # the walk goes on to the next host
        ok, code, _ = self.call('ov_ovpn.may_try', st, H2, STOP + 31, {'login_gap': 0}, None)
        self.assertEqual((ok, code), (True, None))  # the account is not paused
        # another host, or after the window: the account's pause as before (a real refusal)
        _st, pol2 = self.call('ov_ovpn.auth_failed', cool(), H2, STOP + 30, None, None)
        self.assertEqual(pol2['code'], C('OWN-OVPN-AUTH-PAUSE'))
        _st, pol3 = self.call('ov_ovpn.auth_failed', cool(), H1, STOP + ov_ovpn.GL_COOL_AUTH, None, None)
        self.assertEqual(pol3['code'], C('OWN-OVPN-AUTH-PAUSE'))

    def test_the_record_is_normalised_and_kept_by_every_step(self):
        self.assertEqual(self.call('ov_ovpn.glcool_norm', {'at': 5, 'hosts': ['b', 'a', 'b', 7, ''], 'any': 1}),
                         {'at': 5, 'hosts': ['a', 'b'], 'any': False})
        self.assertIsNone(self.call('ov_ovpn.glcool_norm', {'hosts': ['a']}))
        st = self.call('ov_ovpn.unclean_end', cool(), STOP + 1)  # any state function keeps it (RAM only)
        self.assertEqual(st['glcool'], {'at': STOP, 'hosts': [H1], 'any': False})

    def test_the_read_of_gls_hosts(self):
        out = 'D ovpnclient3\nR 187.13.8.104\nR 187.13.8.104\nR de1043.nordvpn.com\nR bad host\nR -x\nD ovo1\nD ovpnclient0\nR  \nE\n'
        self.assertEqual(self.call('ov_plan.gl_ovpn_hosts', out), {'devs': ['ovpnclient3'], 'hosts': ['187.13.8.104', 'de1043.nordvpn.com']})
        self.assertIsNone(self.call('ov_plan.gl_ovpn_hosts', 'D ovpnclient3\nR 187.13.8.104\n'))  # cut: never complete
        self.assertEqual(self.call('ov_plan.gl_ovpn_hosts', 'E\n'), {'devs': [], 'hosts': []})

    def test_full_facts_counts_the_bodies_as_hooks(self):
        f = self.call('ov_plan.full_facts', 'B iptables mangle 1 -A vpn_in_new_mark -i br-lan -j MARK --set-mark 1\n'
                                            'H iptables mangle 2 -A PREROUTING -j VPN_PREROUTING_HOOK\nE\n')
        self.assertEqual(f['hooks'], 2)

    def test_the_twins_build_the_same_scripts(self):
        net = [{'.name': 'ovpnclient3', '.type': 'interface', 'proto': 'ovpnclient'}]
        bk = ov_plan.gl_backup(net, ['S95vpn-client'], ['ovpnclient3'], True, {'enabled': '1', 'booted': True}, ['@rule[0]'],
                               {'@rule[0]': 'ovpnclient3'}, True)
        self.call('ov_plan.gl_off_steps', bk, False)
        self.call('ov_plan.gl_off_steps', bk, True)  # RTP_OFF_AGAIN
        self.call('ov_plan.gl_heal_cmd', 'iprules', bk, {'iprules': ['0x2000 1002']})


# ------------------------------------------------------------------------------------------------------------------------------- A1
UCI = r'''#!/usr/bin/env python3
import os, sys
p = os.environ['UCI_STATE']
a = [x for x in sys.argv[1:] if x not in ('-q',)]
with open(os.environ['LOG'], 'a') as f:
    f.write('uci ' + ' '.join(sys.argv[1:]) + '\n')
st = {}
for line in open(p).read().split('\n'):
    if '=' in line:
        k, v = line.split('=', 1)
        st[k] = v
if a[:2] == ['-X', 'show']:
    for k in sorted(st):
        if k.startswith(a[2] + '.'):
            print("%s='%s'" % (k, st[k]))
    sys.exit(0)
if a[0] == 'set':
    k, v = a[1].split('=', 1)
    st[k] = v
    open(p, 'w').write(''.join('%s=%s\n' % kv for kv in sorted(st.items())))
sys.exit(0)
'''
RTP2 = '#!/bin/sh\necho "rtp2 $*" >>"$LOG"\n' \
       'uci set route_policy.global.enabled=1\nuci set route_policy.cfg01a2b3.enabled=1\nexit ${RTP_RC:-0}\n'  # setup_instance_via


@unittest.skipUnless(POSIX, 'needs a POSIX sh')
class RouteSwitchPinnedAfterGlsRun(unittest.TestCase):
    """A1: GL's run sets the global switch and a GL VPN rule back to 1 - both are 0 again after RTP_OFF / RTP_OFF_AGAIN; a rule that was
    1 before (never switched off by the module) is not touched."""

    def run_text(self, text, marker=True, rtp_rc=0):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(d + '/bin')
        for name, body in (('uci', UCI), ('rtp2.sh', RTP2)):
            with open(d + '/bin/' + name, 'w', newline='\n') as f:
                f.write(body)
            os.chmod(d + '/bin/' + name, 0o755)
        with open(d + '/state', 'w') as f:
            f.write('route_policy.global.enabled=0\nroute_policy.cfg01a2b3.enabled=0\nroute_policy.cfg09.enabled=1\n')
        if marker:
            open(d + '/booted', 'w').close()
        t = text.replace(ov_plan.GL_RTP, d + '/bin/rtp2.sh').replace(ov_plan.GL_BOOTED, d + '/booted').replace('/tmp/run', d)
        r = subprocess.run(['sh', '-c', t], env=dict(os.environ, PATH=d + '/bin:' + os.environ.get('PATH', ''), UCI_STATE=d + '/state',
                                                     LOG=d + '/log', RTP_RC=str(rtp_rc)), capture_output=True, text=True, timeout=60)
        with open(d + '/state') as f:
            state = dict(x.split('=', 1) for x in f.read().split('\n') if '=' in x)
        return r.returncode, state, os.path.exists(d + '/booted')

    def test_rtp_off_pins_what_gl_switched_on(self):
        rc, state, marker = self.run_text(ov_plan.RTP_OFF)
        self.assertEqual((rc, marker), (0, False))
        self.assertEqual(state, {'route_policy.global.enabled': '0', 'route_policy.cfg01a2b3.enabled': '0', 'route_policy.cfg09.enabled': '1'})

    def test_rtp_off_again_pins_too(self):
        rc, state, marker = self.run_text(ov_plan.RTP_OFF_AGAIN, marker=False)
        self.assertEqual((rc, marker), (0, False))
        self.assertEqual(state['route_policy.global.enabled'], '0')
        self.assertEqual(state['route_policy.cfg01a2b3.enabled'], '0')

    def test_a_failing_run_still_fails_the_step_and_keeps_the_marker(self):
        rc, _state, marker = self.run_text(ov_plan.RTP_OFF, rtp_rc=3)
        self.assertEqual((rc, marker), (1, True))

    def test_no_quote_for_the_lua_executor(self):
        for t in (ov_plan.RTP_OFF, ov_plan.RTP_OFF_AGAIN):
            self.assertNotIn("'", t)
            self.assertNotIn('\n', t)


# ------------------------------------------------------------------------------------------------------------------------------- A2
IPT_F = GF.IPT.replace("elif op == '-N':", "elif op == '-F':\n    if rest[0] not in tab:\n        sys.exit(1)\n    tab[rest[0]] = []\nelif op == '-N':")
assert IPT_F != GF.IPT
BODIES = {'vpn_in_new_mark': [['-i', 'br-lan', '-m', 'conntrack', '--ctstate', 'NEW', '-j', 'CONNMARK', '--set-xmark', '0x1000/0xf000']] * 1 +
          [['-i', 'ovpnclient%d' % i, '-j', 'CONNMARK', '--set-xmark', '0x2000/0xf000'] for i in range(1, 6)],
          'POST_ROUTE_POLICY': [['-o', 'ovpnclient3', '-j', 'MARK', '--set-xmark', '0x2000/0xf000']],
          'TUNNEL5841_ROUTE_POLICY': [['-m', 'mark', '--mark', '0x0/0xf000', '-j', 'MARK', '--set-xmark', '0x2000/0xf000']]}


@unittest.skipUnless(POSIX, 'needs a POSIX sh')
class BodiesFlushedWhenUnhooked(unittest.TestCase):
    """A2 against the -84 GL emulation (test_ov_glfull84.Stand) with `iptables -F`."""

    def setUp(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        self.st = GF.Stand(d)
        self.st.write(self.st.bin / 'iptables', IPT_F, 0o755)
        for ch, rules in BODIES.items():
            self.st.set_ipt('mangle', ch, [list(r) for r in rules])
        self.st.set_ipt('mangle', 'ROUTE_POLICY', [['-p', 'udp', '-m', 'udp', '--dport', '53', '-j', 'RETURN'],
                                                    ['-i', 'br-lan', '-j', 'TUNNEL5841_ROUTE_POLICY']])
        self.st.set_ipt('nat', 'policy_redirect', [['-p', 'udp', '--dport', '53', '-j', 'REDIRECT', '--to-ports', '2153']])

    def bodies(self):
        m, n = self.st.ipt()['mangle'], self.st.ipt()['nat']
        return {k: len(m[k]) for k in ('vpn_in_new_mark', 'POST_ROUTE_POLICY', 'TUNNEL5841_ROUTE_POLICY', 'ROUTE_POLICY', 'wan_in_new_mark',
                                       'VPN_PREROUTING_HOOK', 'LOCAL_POLICY')} | {'policy_redirect': len(n['policy_redirect'])}

    def test_the_hooks_item_flushes_the_bodies_after_the_jumps(self):
        f = self.st.read()
        self.assertEqual(f['hooks'], 6)  # the jumps only: a hooked body is never flushed under GL's feet
        rc, out, err = self.st.take(['hooks'], strict=True)
        self.assertEqual(rc, 0, err)
        b = self.bodies()
        self.assertEqual(b, {'vpn_in_new_mark': 0, 'POST_ROUTE_POLICY': 0, 'TUNNEL5841_ROUTE_POLICY': 0, 'ROUTE_POLICY': 1,
                             'wan_in_new_mark': 0, 'VPN_PREROUTING_HOOK': 3, 'LOCAL_POLICY': 2, 'policy_redirect': 0})
        self.assertIn('TUNNEL5841_ROUTE_POLICY', self.st.ipt()['mangle'])  # -F, never -X: the return's jumps find their chains
        self.assertEqual(self.st.ipt()['mangle']['ROUTE_POLICY'], [['-p', 'udp', '-m', 'udp', '--dport', '53', '-j', 'RETURN']])
        self.assertEqual(ov_plan.full_summary(out)[0], ['hooks', 6 + 6 + 1 + 1 + 1 + 1])
        self.assertEqual(self.st.read()['hooks'], 0)

    def test_bodies_built_again_without_jumps_are_seen_and_taken_by_the_healer(self):
        self.st.take(['hooks'], strict=True)
        self.st.set_ipt('mangle', 'vpn_in_new_mark', [list(r) for r in BODIES['vpn_in_new_mark']])
        self.assertEqual(self.st.read()['hooks'], 6)  # B lines: gl_drift makes the item due
        rc, _out, err = self.st.take(['hooks'], strict=True)
        self.assertEqual((rc, self.bodies()['vpn_in_new_mark']), (0, 0), err)

    def test_never_while_gls_machinery_may_run(self):
        self.st.write(self.st.root / 'tmp/run/vpn-client-booted', '')  # the marker: rtp2.sh is GL's again
        self.st.take(['hooks'], strict=True)
        self.assertEqual(self.bodies()['vpn_in_new_mark'], 6)
        self.assertEqual(self.st.read()['hooks'], 0)
        os.remove(str(self.st.root / 'tmp/run/vpn-client-booted'))
        self.st.write(self.st.root / 'etc/homensai-ov/mode.json', '{"mode": "restoring"}\n')  # the return runs: GL's
        self.st.take(['hooks'], strict=True)
        self.assertEqual(self.bodies()['vpn_in_new_mark'], 6)
        self.st.write(self.st.root / 'etc/homensai-ov/mode.json', '{"mode":"enabling"}\n')  # the hand-off
        self.st.take(['hooks'], strict=True)
        self.assertEqual(self.bodies()['vpn_in_new_mark'], 0)

    def test_the_return_gives_back_the_jumps_into_the_kept_chains(self):
        before = self.st.ipt()['mangle']
        self.st.take(['hooks'], strict=True)
        rc, _out, err = self.st.give()
        self.assertEqual(rc, 0, err)
        after = self.st.ipt()['mangle']
        self.assertEqual(after['PREROUTING'], before['PREROUTING'])
        self.assertEqual(after['POSTROUTING'], before['POSTROUTING'])
        self.assertEqual(after['OUTPUT'], before['OUTPUT'])


# ------------------------------------------------------------------------------------------------------------------------------- GL's hosts read
@unittest.skipUnless(POSIX, 'needs a POSIX sh')
class GlHostsReadInAShell(unittest.TestCase):
    def test_the_process_its_config_and_the_uci_profile(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        root = Path(d) / 'root'
        b = Path(d) / 'bin'
        z = '\x00'
        for p, text in (('proc/4100/cmdline', z.join(['/usr/sbin/openvpn', '--syslog', 'ovpnclient3', '--dev', 'ovpnclient3', '--config',
                                                      '/var/etc/ovc3.conf', ''])),
                        ('proc/4200/cmdline', z.join(['/usr/sbin/openvpn', '--dev', 'ovo1', '--remote', '198.51.100.9', '--writepid',
                                                      '/var/run/homensai-ov/ovpn/p', ''])),
                        ('proc/4300/cmdline', z.join(['/usr/sbin/openvpn', '--dev', 'ovpnclient2', '--remote', 'de1043.nordvpn.com', '1194', ''])),
                        ('var/etc/ovc3.conf', 'client\nremote 187.13.8.104 1194 udp\n  remote\t187.13.8.105\n#remote 9.9.9.9\n'),
                        ('etc/openvpn/p3.ovpn', 'remote 187.13.8.106 443\n')):
            GF.Stand.write(root / p, text)
        GF.Stand.write(b / 'pidof', '#!/bin/sh\n[ "$1" = openvpn ] && echo "4100 4200 4300"\n', 0o755)
        GF.Stand.write(b / 'uci', '#!/bin/sh\ncase "$3" in network.ovpnclient3.config) echo p3 ;; ovpnclient.p3.path) echo /etc/openvpn/p3.ovpn ;; '
                                  '*) exit 1 ;; esac\n', 0o755)
        r = subprocess.run(['sh', '-s'], input=ov_plan.GL_OVPN_READ, capture_output=True, text=True, timeout=60,
                           env=dict(os.environ, PATH='%s:%s' % (b, os.environ.get('PATH', '')), HV_ROOT=str(root)))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(ov_plan.gl_ovpn_hosts(r.stdout), {'devs': ['ovpnclient2', 'ovpnclient3'],
                                                           'hosts': ['187.13.8.104', '187.13.8.105', '187.13.8.106', 'de1043.nordvpn.com']})


# ------------------------------------------------------------------------------------------------------------------------------- App level
MODEL = {'servers': [], 'channels': [], 'identities': [],
         'tunnels': [{'id': 't1', 'dev': 'ovw1', 'kind': 'wg'}, {'id': 'v1', 'dev': 'ovo1', 'kind': 'ovpn'}]}
COPY = {'schema': 1, 'clients': [{'iface': 'ovpnclient3', 'auto': '1'}, {'iface': 'wgclient2', 'auto': '1'}], 'links': [],
        'up': ['ovpnclient3', 'wgclient2']}
GLREAD = 'D ovpnclient3\nR 187.13.8.104\nE\n'


def lab(case_dir, stale=False):
    conf, ram, root = (os.path.join(case_dir, x) for x in ('conf', 'ram', 'root'))
    for d in (conf, ram, root):
        os.makedirs(d)
    for name, data in (('mode.json', {'mode': 'off'}), ('model.json', MODEL),
                       ('settings.json', {'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION, 'hold_gl': False})):
        with open(os.path.join(conf, name), 'w') as f:
            json.dump(data, f)
    if stale:
        GF.Stand.write(Path(root) / 'sys/class/net/ovw1/ifindex', '7\n')
    return {'conf': conf, 'ram': ram, 'root': root}


def run_py(case):
    out = {'order': [], 'said': []}
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: out['said'].append(line.split()[0]))
    app.root = case['root']
    app.ctx.clock = lambda: case['clock']
    app.ctx.boot_id = lambda: 'b1'

    def run(argv, stdin=None, *a, **k):
        if argv[:2] == ['sh', '-s'] and stdin == ov_plan.GL_OVPN_READ:
            out['order'].append('read')
            return case['glrc'], case['glread'], ''
        out['order'].append('run ' + ' '.join(argv))
        return 1, '', ''
    app.ctx.run = run
    if case['op'] == 'enable':
        app.gate = lambda boot=False: {'ok': True, 'code': 'VPN-OWN-050', 'reasons': []}
        app.model = lambda: json.loads(json.dumps(MODEL))
        app.bring_up = lambda m: out['order'].append('bring_up') or True
        app.dns_ensure = lambda *a, **k: None
        app.wan_mtu_read = lambda: None
        app.boot_notes = lambda m: None
        app.gl_backup = lambda: json.loads(json.dumps(case['copy']))

        def apply(ctx, plan, target, prev, path, kind, *a, **k):
            out['order'].append('apply ' + kind)
            return {'phase': 'COMMITTED', 'code': 'VPN-OWN-016', 'failed': None, 'waited': []}
        with mock.patch.object(ov_main.ov_exec, 'apply', apply):
            assert app.lock(1)
            out['code'] = app.cmd_enable()
            app.unlock()
        out['cool'] = ov_main.ov_exec.read_json(os.path.join(case['ram'], 'gl-ovpn-cool.json'))
    else:  # 'cool': the record as every OpenVPN step sees it
        ov_main.ov_exec.write_json(os.path.join(case['ram'], 'gl-ovpn-cool.json'), case['rec'], sync=False)
        out['seen'] = []
        for now in case['nows']:
            t = types.SimpleNamespace(st={'glcool': {'at': 1, 'hosts': ['stale'], 'any': True}})
            app._ovlogins_in(t, now)
            out['seen'].append(t.st.get('glcool'))
    return out


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_return97.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    out = json.loads(r.stdout.strip().splitlines()[-1])
    if isinstance(out.get('cool'), dict) and out['cool'].get('hosts') == {}:
        out['cool']['hosts'] = []  # cjson: an empty table is an object
    for k in ('said', 'order'):
        out[k] = out.get(k) or []
    return out


class Mixin:
    drive = None

    def case(self, op, stale=False, **kw):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        c = dict(lab(d, stale), op=op, clock=5000.0, glrc=0, glread=GLREAD, copy=COPY, model_t=MODEL)
        c.update(kw)
        return c

    def test_enable_reads_gls_hosts_before_the_hand_off_and_records_them_after(self):
        r = self.drive(self.case('enable'))
        self.assertEqual(r['code'], C('OWN-ENABLED'))
        o = [x for x in r['order'] if x in ('read', 'apply gl-off', 'bring_up')]
        self.assertEqual(o, ['bring_up', 'read', 'apply gl-off'])
        self.assertEqual(r['cool'], {'boot': 'b1', 'at': 5000.0, 'hosts': ['187.13.8.104'], 'any': False})
        self.assertIn(C('OWN-OVPN-GL-SESSION'), r['said'])
        self.assertNotIn(C('OWN-ENABLE-STALE-DEV'), r['said'])

    def test_unreadable_gl_host_waits_every_host(self):
        r = self.drive(self.case('enable', glrc=1, glread=''))
        self.assertEqual((r['cool']['hosts'], r['cool']['any']), ([], True))

    def test_no_gl_openvpn_client_up_no_record(self):
        r = self.drive(self.case('enable', copy=dict(COPY, up=['wgclient2'])))
        self.assertEqual(r['code'], C('OWN-ENABLED'))
        self.assertNotIn('read', r['order'])
        self.assertIn(r['cool'], (None, {}))
        self.assertNotIn(C('OWN-OVPN-GL-SESSION'), r['said'])

    def test_a_link_of_ours_left_from_before_is_removed_before_the_bring_up(self):
        r = self.drive(self.case('enable', stale=True))
        self.assertEqual(r['code'], C('OWN-ENABLED'))
        i = r['order'].index('run ip link del dev ovw1')
        self.assertLess(i, r['order'].index('bring_up'))
        self.assertNotIn('run ip link del dev ovo1', r['order'])
        self.assertIn(C('OWN-ENABLE-STALE-DEV'), r['said'])

    def test_every_step_sees_the_record_while_its_window_lasts(self):
        rec = {'boot': 'b1', 'at': 1000.0, 'hosts': ['187.13.8.104'], 'any': False}
        r = self.drive(self.case('cool', rec=rec, nows=[1004.0, 1000.0 + ov_ovpn.GL_COOL_AUTH - 1, 1000.0 + ov_ovpn.GL_COOL_AUTH, 999.0]))
        want = {'at': 1000.0, 'hosts': ['187.13.8.104'], 'any': False}
        self.assertEqual([x or None for x in r['seen']], [want, want, None, None])

    def test_a_record_of_another_boot_is_ignored(self):
        rec = {'boot': 'other', 'at': 1000.0, 'hosts': ['187.13.8.104'], 'any': False}
        r = self.drive(self.case('cool', rec=rec, nows=[1004.0]))
        self.assertEqual([x or None for x in r['seen']], [None])


class AppPython(Mixin, unittest.TestCase):
    drive = staticmethod(run_py)


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class AppLua(Mixin, unittest.TestCase):
    drive = staticmethod(run_lua)


if __name__ == '__main__':
    unittest.main()
