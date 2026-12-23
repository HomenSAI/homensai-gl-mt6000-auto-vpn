# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-98: the return to GL brings back everything that was switched off, also after a power cut, and never lets the LAN
out directly (owner 28.11 13:40 and ~14:05; private/fix-a1270/GL-RETURN-97-GAPS.ru.md G-01 .. G-07). Both twins (Python reference; the Lua
twin through test_ov_srv.Twin and tests/ov_driver_return98.lua):
  G-01  a return waits for netifd (the daemon of a boot starts at S19, before it) - VPN-OWN-371; `ubus ... up` of a client uci knows must
        answer 0 (rc 4 no longer passes silently), a client uci no longer knows keeps rc 4 allowed;
  G-02  the hold raises GL's VPN again itself every 120 s once netifd answers (VPN-OWN-370, a Telegram notice kind), never a time limit;
  G-03  the init's orphan path: tests/test_ownvpn_package_lifecycle.py (shell) + here the module side: status.hold shows the orphan block,
        «Снять блокировку» removes it (VPN-OWN-231 orphan=true);
  G-04  the check «GL before = after» (VPN-OWN-158) also compares the uci network rules, the fw3 rules in the kernel, GL's cron line in RAM,
        the running services, and (deep, after a confirmed GL VPN) the kernel rules and the client dnsmasq;
  G-05  GL's fw3 VPN rules are enabled in uci as the FIRST step of the return (before anything of GL reloads the firewall);
  G-06  a GL service started while the mode ran is never recorded as «run»; records a finished return left go aside (VPN-OWN-372);
  G-07  the crash-loop evidence (daemon.starts) is cleared when the mode goes off / enabling and never stamped by a daemon of mode off."""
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
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_main  # noqa: E402
import ov_mode  # noqa: E402
import ov_plan  # noqa: E402
from test_ov_srv import LUA, Twin  # noqa: E402

C = ov_codes.code
POSIX = os.name == 'posix' and shutil.which('sh') is not None
NET = ("network.wgclient1=interface\nnetwork.wgclient1.proto='wgclient'\nnetwork.wgclient1.ip4table='1001'\n"
       "network.ovpnclient2=interface\nnetwork.ovpnclient2.proto='ovpnclient'\nnetwork.ovpnclient2.ip4table='1002'\n"
       "network.vpn_leak_block=rule\nnetwork.vpn_leak_block.priority='9910'\n")
SNAP_TEXT = ('I 0:\tfrom all lookup local\nI 6000:\tfrom all fwmark 0x1000/0xf000 lookup 1001\nI 6000: from all fwmark 0x2000/0xf000 lookup 1002\n'
             'I 32766:  from all lookup main\nF explict_vpn_drop_wan_leaked\nF lan_drop_leaked_dns\nF bad-name\nC\nS openvpn\n'
             'D dnsmasq.conf.wgclient1\nD dnsmasq.conf.cfg01411c\nE\n')
COPY_FULL = {'schema': 1, 'clients': [{'iface': 'wgclient1', 'auto': '1'}, {'iface': 'ovpnclient2', 'auto': '1'}], 'links': ['S95vpn-client'],
             'up': ['wgclient1', 'ovpnclient2'], 'full': True}


# ------------------------------------------------------------------------------------------------------------------------------- plans
class Plans(Twin):
    """The pure functions, Python == Lua."""

    def test_g01_rc4_of_a_known_client_fails_an_unknown_one_passes(self):
        p = self.call('ov_plan.gl_restore_steps', COPY_FULL, {}, True, None, None, ['ovpnclient2', 'wgclient1'])
        ups = {s['argv'][2]: s['ok_rc'] for s in p['steps'] if s.get('argv', [''])[0] == 'ubus' and s['argv'][3] == 'up'}
        self.assertEqual(ups, {'network.interface.wgclient1': [0], 'network.interface.ovpnclient2': [0]})
        p = self.call('ov_plan.gl_restore_steps', COPY_FULL, {}, True, None, None, ['wgclient1'])
        ups = {s['argv'][2]: s['ok_rc'] for s in p['steps'] if s.get('argv', [''])[0] == 'ubus' and s['argv'][3] == 'up'}
        self.assertEqual(ups, {'network.interface.wgclient1': [0], 'network.interface.ovpnclient2': [0, 4]})  # deleted in GL (a12-73)
        for names in (None, []):  # not read: as before
            p = self.call('ov_plan.gl_restore_steps', COPY_FULL, {}, True, None, None, names)
            self.assertEqual({s['ok_rc'][-1] for s in p['steps'] if s.get('argv', [''])[0] == 'ubus'}, {4})

    def test_g05_fw3_rules_on_in_uci_first(self):
        p = self.call('ov_plan.gl_restore_steps', COPY_FULL, {}, False, None, None, None)
        argv = [s.get('argv') for s in p['steps']]
        i = argv.index(['sh', '-s'])
        self.assertEqual(p['steps'][i]['stdin'], 'sh:fwrules-on')
        self.assertEqual(p['texts']['sh:fwrules-on'], ov_plan.FW_UCI_ON)
        self.assertLess(i, argv.index(['/etc/init.d/vpn-client', 'start']))
        self.assertEqual(i, 1)  # right after the client autostart: before rtp2.sh and vpn-client start reload the firewall
        self.assertTrue(ov_plan.FW_UCI_ON.endswith('fw_on\nrm -f "$T"\nexit 0\n'))
        p = self.call('ov_plan.gl_restore_steps', dict(COPY_FULL, full=False), {}, False, None, None, None)
        self.assertNotIn('sh:fwrules-on', p['texts'])

    def test_g01_netifd_dump(self):
        dump = json.dumps({'interface': [{'interface': 'wan', 'up': True}, {'interface': 'lan'}, {'x': 1}, {'interface': 'lan'}]})
        self.assertEqual(self.call('ov_plan.net_dump_names', dump), ['lan', 'wan'])
        for bad in ('', 'Command failed: Not found', '{"interface": 5}', '[1]'):
            self.assertIsNone(self.call('ov_plan.net_dump_names', bad))
        self.assertEqual(self.call('ov_plan.net_dump_names', '{"interface": []}'), [])

    def test_g02_raise_text_names_only_gl_clients(self):
        t = self.call('ov_plan.gl_raise_text', ['wgclient1', 'ovpnclient2', 'ovw1', 'wgclient1; rm -rf /', 7])
        self.assertTrue(t.startswith('devs="wgclient1 ovpnclient2"\n'), t)
        self.assertIn('/etc/init.d/vpn-client start', t)

    def test_g04_snapshot_read_and_diff(self):
        tabs = {'wgclient1': '1001', 'ovpnclient2': '1002'}
        s = self.call('ov_plan.gl_snap_read', SNAP_TEXT, tabs)
        self.assertEqual(s, {'iprules': ['6000: from all fwmark 0x1000/0xf000 lookup 1001', '6000: from all fwmark 0x2000/0xf000 lookup 1002'],
                             'fw': ['explict_vpn_drop_wan_leaked', 'lan_drop_leaked_dns'], 'cron': True, 'svc': ['openvpn'],
                             'dns': ['wgclient1']})
        self.assertIsNone(self.call('ov_plan.gl_snap_read', 'I 6000: x lookup 1001\n', tabs))  # cut: unread
        before = dict(s, netrules=['vpn_leak_block'], tables=tabs)
        same = dict(before, up=['wgclient1'])
        self.assertEqual(self.call('ov_plan.gl_snap_diff', before, same, True), [])
        after = dict(same, iprules=[], fw=['lan_drop_leaked_dns', 'new_rule'], cron=False, svc=[], dns=[], netrules=[])
        self.assertEqual(self.call('ov_plan.gl_snap_diff', before, after, True), ['netrules', 'fwkernel', 'cronram', 'svcrun', 'iprules', 'dnsmasq'])
        self.assertEqual(self.call('ov_plan.gl_snap_diff', before, after, False), ['netrules', 'fwkernel', 'cronram', 'svcrun'])
        # deep: only the clients up now count (ovpnclient2 is down: its rule and dnsmasq are no difference)
        a2 = dict(same, iprules=['6000: from all fwmark 0x1000/0xf000 lookup 1001'])
        self.assertEqual(self.call('ov_plan.gl_snap_diff', before, a2, True), [])
        self.assertEqual(self.call('ov_plan.gl_snap_diff', before, None, True), [])  # an unread side compares nothing
        self.assertEqual(self.call('ov_plan.gl_client_table_map', [{'.name': 'wgclient1', 'proto': 'wgclient', 'ip4table': '1001'},
                                                                    {'.name': 'lan', 'proto': 'static', 'ip4table': '1003'},
                                                                    {'.name': 'ovpnclient2', 'proto': 'ovpnclient', 'ip4table': 'x'}]),
                         {'wgclient1': '1001'})

    def test_g06_records_moved_line(self):
        self.assertEqual(self.call('ov_plan.records_moved', 'x\nmoved=fw-rules,services\n'), ['fw-rules', 'services'])
        self.assertEqual(self.call('ov_plan.records_moved', 'moved=\n'), [])
        self.assertEqual(self.call('ov_plan.records_moved', ''), [])


# ------------------------------------------------------------------------------------------------------------------------------- shell texts
@unittest.skipUnless(POSIX, 'needs a POSIX sh')
class ShellTexts(unittest.TestCase):
    def tmp(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        return Path(d)

    def test_g06_the_healer_never_records_a_service_gl_started_meanwhile(self):
        d = self.tmp()
        root, b = d / 'root', d / 'bin'
        for p in ('etc/init.d/openvpn', 'etc/homensai-ov/gl-neutral/.keep', 'etc/rc.d/.keep'):
            (root / p).parent.mkdir(parents=True, exist_ok=True)
            (root / p).write_text('#!/bin/sh\necho "openvpn $*" >>"$LOG"\n' if p.endswith('openvpn') else '')
        os.chmod(str(root / 'etc/init.d/openvpn'), 0o755)
        b.mkdir()
        (b / 'ubus').write_text('#!/bin/sh\ncase "$*" in *service\\ list*openvpn*) [ -e "$RUN" ] && echo \'{"openvpn": {"running": true}}\' ;; '
                                '*service\\ delete*) rm -f "$RUN" ;; esac\nexit 0\n')
        (b / 'uci').write_text('#!/bin/sh\nexit 1\n')
        for x in ('ubus', 'uci'):
            os.chmod(str(b / x), 0o755)
        env = dict(os.environ, PATH='%s:%s' % (b, os.environ.get('PATH', '')), HV_ROOT=str(root), RUN=str(d / 'running'), LOG=str(d / 'log'))
        rec = root / 'etc/homensai-ov/gl-neutral/services'
        for strict, want in ((True, ''), (False, 'run openvpn\n')):
            (d / 'running').write_text('')
            if rec.exists():
                rec.unlink()
            r = subprocess.run(['sh', '-s'], input=ov_plan.full_off_text(['services'], strict), capture_output=True, text=True, env=env, timeout=60)
            self.assertIn('stopped=openvpn', r.stdout, r.stderr)
            self.assertEqual(rec.read_text(), want, strict)

    def test_x1_the_shell_release_leaves_an_enabling_mark_alone(self):
        d = self.tmp()
        conf, ram = d / 'conf', d / 'ram'
        conf.mkdir()
        ram.mkdir()
        main = d / 'ov_main.lua'
        main.write_text('-- present\n')
        (conf / 'orphan-hold').write_text('t=1\nmode=on\ndevs=wgclient1\ntg=1.1.1.1\n')
        log = d / 'log'
        env = dict(os.environ, OV_CONF=str(conf), OV_RAM=str(ram), OV_MAIN=str(main), OV_RUN='echo run', OV_NFT='true', OV_SYSCTL='true',
                   INIT=str(PKG / 'service' / 'homensai-ov.init'), LOG=str(log))
        script = 'logger() { shift 2; echo "logger $*" >>"$LOG"; }\n. "$INIT"\nhold_release\n'
        for mode, kept in (('enabling', True), ('off', False)):
            (conf / 'mode.json').write_text(json.dumps({'mode': mode}))
            r = subprocess.run(['sh', '-c', script], env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual((conf / 'orphan-hold').exists(), kept, mode)
            if kept:
                self.assertIn('hold-release', r.stdout)  # the module's own release (it answers NOOP: no hold of its own)

    def test_g06_records_aside(self):
        d = self.tmp()
        g, st = d / 'g', d / 'stale'
        (g / 'cron').mkdir(parents=True)
        (g / 'cron/.taken').write_text('')
        (g / 'services').write_text('run openvpn\n')
        st.mkdir()
        (st / 'old').write_text('x')
        r = subprocess.run(['sh', '-c', ov_plan.RECORDS_STALE_SH, 'sh', str(g), str(st), 'cron', 'fw-rules', 'services'], capture_output=True,
                           text=True, timeout=30)
        self.assertEqual(ov_plan.records_moved(r.stdout), ['cron', 'services'])
        self.assertEqual(sorted(os.listdir(str(st))), ['cron', 'services'])  # the last episode only
        self.assertEqual(os.listdir(str(g)), [])


# ------------------------------------------------------------------------------------------------------------------------------- App level
def lab(case_dir):
    conf, ram, root = (os.path.join(case_dir, x) for x in ('conf', 'ram', 'root'))
    for x in (conf, ram, root):
        os.makedirs(x)
    for name, data in (('mode.json', {'mode': 'restoring'}),
                       ('settings.json', {'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION})):
        with open(os.path.join(conf, name), 'w') as f:
            json.dump(data, f)
    return {'conf': conf, 'ram': ram, 'root': root}


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', newline='\n') as f:
        f.write(text)


def run_py(case):
    out = {'order': [], 'said': []}
    app = ov_main.App(case['conf'], case['ram'], out=lambda line: out['said'].append(line))
    app.root = case['root']
    clk = {'t': case.get('clock', 1000.0)}
    app.ctx.clock = lambda: clk['t']
    app.ctx.wall = lambda: 1700000000.0 + clk['t']
    app.ctx.sleep = lambda s: clk.__setitem__('t', clk['t'] + s)
    dumps = list(case.get('dumps') or [])

    def run(argv, stdin=None, *a, **k):
        if argv[:2] == ['sh', '-c'] and argv[2] == ov_plan.RECORDS_STALE_SH:
            r = subprocess.run(argv, capture_output=True, text=True, timeout=30)
            out['order'].append('stale')
            return r.returncode, r.stdout, ''
        if argv == ['ubus', '-t', '2', 'call', 'network.interface', 'dump']:
            out['order'].append('dump')
            d = dumps.pop(0) if dumps else None
            return (0, d, '') if d is not None else (4, '', '')
        if argv[:2] == ['sh', '-s'] and isinstance(stdin, str) and stdin.startswith('devs="'):
            out['order'].append('raise ' + stdin.split('\n')[0])
            return 0, 'raise=1 fail=0\n', ''
        if argv[:2] == ['sh', '-s'] and stdin == ov_plan.GL_SNAP_READ:
            return 0, case['snap'], ''
        if argv == ['uci', '-q', 'show', 'network'] and case.get('net'):
            return 0, case['net'], ''
        if argv[:2] == ['ubus', 'call'] and argv[-1] == 'status':
            return 0, '{"up": %s}' % ('true' if argv[2].split('.')[-1] in case.get('up', []) else 'false'), ''
        return 1, '', ''
    app.ctx.run = run
    op = case['op']
    if op == 'raise':
        out['codes'] = []
        for t in case['checks']:
            clk['t'] = t
            out['codes'].append(app.hold_check('daemon'))
        out['raise'] = ov_main.ov_exec.read_json(os.path.join(case['ram'], 'gl-hold-raise.json'))
    elif op == 'netwait':
        out['ok'] = app.net_wait('boot-restoring')
        out['waited'] = clk['t'] - case.get('clock', 1000.0)
    elif op == 'starts':
        put(os.path.join(case['ram'], 'daemon.starts'), '900 950\n')
        app.set_mode(case['mode'])
        out['left'] = os.path.exists(os.path.join(case['ram'], 'daemon.starts'))
        put(os.path.join(case['ram'], 'daemon.starts'), '')
        os.remove(os.path.join(case['ram'], 'daemon.starts'))
        app.lock = lambda *a, **k: False
        app.cmd_daemon()
        out['stamped'] = os.path.exists(os.path.join(case['ram'], 'daemon.starts'))
    elif op == 'stale':
        out['moved'] = app.records_stale('return')
        out['stale'] = sorted(os.listdir(os.path.join(case['conf'], 'gl-neutral.stale')))
    elif op == 'check':
        out['diff'] = app.gl_check(None, 'owner', 'hold-end', case['deep'])
    elif op == 'race':
        out['code'] = app.hold_check('daemon')
    elif op == 'orphan':
        out['view'] = app.hold_view()
        out['code'] = app.cmd_hold_release()
        out['mark'] = os.path.exists(os.path.join(case['conf'], 'orphan-hold'))
        out['view2'] = app.hold_view()
    out['said'] = [x.split()[0] for x in out['said']]
    return out


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_return98.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    out = json.loads(r.stdout.strip().splitlines()[-1])
    for k in ('said', 'order', 'codes', 'moved', 'stale', 'diff'):
        if k in out or k in ('said', 'order'):
            out[k] = out.get(k) or []
    if isinstance(out.get('view'), dict) and out['view'].get('devs') == {}:
        out['view']['devs'] = []
    for k in ('view', 'view2'):
        if out.get(k) is None:
            out[k] = None
    return out


class Mixin:
    drive = None

    def case(self, op, **kw):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        c = dict(lab(d), op=op)
        c.update(kw)
        return c

    def hold(self, c, devs=('wgclient1',)):
        put(os.path.join(c['conf'], 'gl-hold.json'), json.dumps({'t': 1700000000, 'reason': 'owner', 'devs': list(devs)}))

    def test_g02_the_hold_raises_gls_vpn_every_120_s_without_a_time_limit(self):
        # a12-101 (test_ov_hold101): the first raise not before 180 s of this boot's hold (the check here is unread: no client progress)
        c = self.case('raise', checks=[1000.0, 1060.0, 1181.0, 1200.0, 1302.0, 9000.0])
        self.hold(c, ('wgclient1', 'ovpnclient2'))
        r = self.drive(c)
        self.assertEqual(r['codes'], [C('OWN-GL-HOLD')] * 6)  # never released by time
        self.assertEqual([x for x in r['order'] if x.startswith('raise')], ['raise devs="wgclient1 ovpnclient2"'] * 3)
        self.assertEqual(r['said'].count(C('OWN-GL-HOLD-RAISE')), 3)
        self.assertEqual((r['raise']['at'], r['raise']['n'], r['raise']['t0']), (9000.0, 3, 1000.0))
        notices = ov_main.ov_exec.read_json(os.path.join(c['ram'], 'notices.json'))
        self.assertEqual([x['kind'] for x in notices['items']], ['gl-hold-raise'])  # Telegram: once per hour

    def test_g02_no_raise_before_netifd_answers(self):
        c = self.case('raise', checks=[1000.0, 1190.0, 1200.0], dumps=[None, '{"interface": [{"interface": "lan"}]}'])
        self.hold(c)
        put(os.path.join(c['root'], 'sbin/netifd'), '')
        r = self.drive(c)
        self.assertEqual([x for x in r['order'] if x == 'dump' or x.startswith('raise')], ['dump', 'dump', 'raise devs="wgclient1"'])

    def test_g01_the_return_waits_for_netifd(self):
        c = self.case('netwait', dumps=[None, None, '{"interface": [{"interface": "lan"}]}'])
        put(os.path.join(c['root'], 'sbin/netifd'), '')
        r = self.drive(c)
        self.assertTrue(r['ok'])
        self.assertEqual(r['waited'], 1.0)
        self.assertEqual(r['said'], [C('OWN-NET-WAIT')])
        c = self.case('netwait')
        put(os.path.join(c['root'], 'sbin/netifd'), '')
        r = self.drive(c)
        self.assertFalse(r['ok'])
        self.assertEqual(r['waited'], ov_main.App.NET_WAIT)  # bounded: the return goes on (its own wait decides)
        c = self.case('netwait')  # no netifd here (a lab, not GL): no wait at all
        r = self.drive(c)
        self.assertEqual((r['ok'], r['waited'], r['said'], r['order']), (True, 0, [], []))

    def test_stand98_a_running_netifd_is_ready_at_once_while_gls_clients_are_down(self):
        # -98 stand 17:40: «VPN-OWN-371 why=owner ready=false waited_s=120 clients=ovpnclient3,wgclient2» on a running router - the
        # GL clients are down (or not even created by netifd) until the return's own steps bring them: readiness = netifd answers
        dump = json.dumps({'interface': [
            {'interface': 'lan', 'up': True, 'pending': False, 'available': True, 'proto': 'static', 'l3_device': 'br-lan', 'device': 'br-lan',
             'ipv4-address': [{'address': '192.168.8.1', 'mask': 24}], 'route': [], 'data': {}},
            {'interface': 'loopback', 'up': True, 'pending': False, 'available': True, 'proto': 'static', 'l3_device': 'lo'},
            {'interface': 'wan', 'up': True, 'pending': False, 'available': True, 'proto': 'dhcp', 'l3_device': 'eth0',
             'route': [{'target': '0.0.0.0', 'mask': 0, 'nexthop': '10.0.0.1', 'source': '0.0.0.0/0'}]},
            {'interface': 'wgclient2', 'up': False, 'pending': False, 'available': False, 'autostart': False, 'proto': 'wgclient', 'data': {}},
            {'interface': 'guest', 'up': True, 'pending': False, 'available': True, 'proto': 'static'}]}, indent='\t')
        for d in (dump, '{\n\t"interface": [\n\t]\n}', dump.replace('"wgclient2"', '"wan6"')):
            c = self.case('netwait', dumps=[d])
            put(os.path.join(c['root'], 'sbin/netifd'), '')
            r = self.drive(c)
            self.assertEqual((r['ok'], r['waited'], r['said'], r['order']), (True, 0, [], ['dump']))


    def test_g07_no_crash_evidence_across_runs(self):
        for mode, left, stamped in (('off', False, False), ('enabling', False, True), ('on', True, True)):
            c = self.case('starts', mode=mode)
            r = self.drive(c)
            self.assertEqual((r['left'], r['stamped']), (left, stamped), mode)

    @unittest.skipUnless(POSIX, 'needs a POSIX sh')
    def test_g06_records_left_by_a_finished_return_go_aside(self):
        c = self.case('stale')
        g = os.path.join(c['root'], 'etc/homensai-ov/gl-neutral')
        put(g + '/services', 'run openvpn\n')
        put(g + '/cron/.taken', '')
        put(g + '/network-rules', 'network.x=rule\n')  # not a family record: stays (the return's own step gives it back)
        r = self.drive(c)
        self.assertEqual((r['moved'], r['stale']), (['cron', 'services'], ['cron', 'services']))
        self.assertEqual(sorted(os.listdir(g)), ['network-rules'])
        self.assertIn(C('OWN-GL-RECORDS-STALE'), r['said'])

    def test_g04_the_check_compares_the_snapshot(self):
        c = self.case('check', deep=True, net=NET, up=['wgclient1'],
                      snap='I 6000: from all fwmark 0x2000/0xf000 lookup 1002\nF lan_drop_leaked_dns\nC\nS openvpn\nE\n')
        put(os.path.join(c['root'], 'usr/bin/rtp2.sh'), '')
        put(os.path.join(c['conf'], 'gl-before.json'), json.dumps(dict(ov_plan.gl_snap_read(SNAP_TEXT, {'wgclient1': '1001'}),
                                                                       netrules=['vpn_leak_block'], tables={'wgclient1': '1001'})))
        r = self.drive(c)
        self.assertEqual(r['diff'], ['fwkernel', 'iprules', 'dnsmasq'])
        # a12-100: kernel items only - kept for the settle (test_ov_fix100), never said at once
        self.assertNotIn(C('OWN-GL-RESTORE-DIFF'), r['said'])
        c2 = dict(c, op='check', deep=False)
        self.assertEqual(self.drive(c2)['diff'], ['fwkernel'])

    def test_stand97_a_hold_ended_meanwhile_is_not_checked_again(self):
        # stand -97 14:28: «VPN-OWN-232 by=daemon miss=none» 0.03 s after the owner's 230 - the daemon waited for the lock
        for mode in ('off', 'on'):
            c = self.case('race')
            self.hold(c)
            put(os.path.join(c['conf'], 'mode.json'), json.dumps({'mode': mode}))
            r = self.drive(c)
            self.assertEqual((r['code'], r['said']), (C('OWN-PLAN-NOOP'), []))

    def test_x1_no_orphan_release_while_the_mode_is_not_off(self):
        # Nano ret98 X1: the mark lives through 'enabling' until our kill switch is committed - no button, no release then
        for mode in ('enabling', 'on', 'restoring'):
            c = self.case('orphan')
            put(os.path.join(c['conf'], 'mode.json'), json.dumps({'mode': mode}))
            put(os.path.join(c['conf'], 'orphan-hold'), 't=1700000123\nmode=on\ndevs=wgclient1\ntg=1.1.1.1\n')
            r = self.drive(c)
            self.assertEqual((r['view'], r['code'], r['mark']), (None, C('OWN-PLAN-NOOP'), True), mode)

    def test_g03_the_orphan_block_is_shown_and_released(self):
        c = self.case('orphan')
        put(os.path.join(c['conf'], 'mode.json'), '{"mode": "off"}')
        put(os.path.join(c['conf'], 'orphan-hold'), 't=1700000123\nmode=on\ndevs=ovpnclient2 wgclient1 ovw1\ntg=1.1.1.1\n')
        r = self.drive(c)
        self.assertEqual(r['view'], {'since': 1700000123, 'reason': 'orphan', 'devs': ['ovpnclient2', 'wgclient1'], 'miss': None, 'orphan': True})
        self.assertEqual(r['code'], C('OWN-GL-HOLD-RELEASED'))
        self.assertFalse(r['mark'])
        self.assertIsNone(r['view2'])


class AppPython(Mixin, unittest.TestCase):
    drive = staticmethod(run_py)


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class AppLua(Mixin, unittest.TestCase):
    drive = staticmethod(run_lua)


class Sources(unittest.TestCase):
    def test_codes_are_new_and_described(self):
        for k, n in (('OWN-GL-HOLD-RAISE', '370'), ('OWN-NET-WAIT', '371'), ('OWN-GL-RECORDS-STALE', '372')):
            self.assertEqual(C(k), 'VPN-OWN-' + n)
        self.assertIn('The internet is closed until the GL VPN answers', ov_codes.CODES['VPN-OWN-262']['en'])  # no time limit (a13-149 texts)
        self.assertIn('Check the VPN page of GL', ov_codes.CODES['VPN-OWN-158']['en'])

    def test_the_init_never_releases_by_time(self):
        t = (PKG / 'service' / 'homensai-ov.init').read_text(encoding='utf-8')
        self.assertNotIn('OV_ORPHAN_HOLD', t)
        self.assertIn('EXTRA_COMMANDS="hold_release fw_prepare"', t)  # a12-108 fw: + the pre-upgrade return


if __name__ == '__main__':
    unittest.main()
