# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 rc4 (owner 02.12 ~09:15): «DNS-сторож» - the DNS watchdog ov_dnswd and its App part.
  DW-1  pure: the GL redirect ports from `iptables -t nat -S` (dns_dispatcher REDIRECT --to-ports), the targets, the probe command, the
        nslookup verdicts (a reply of any kind = alive; a timeout / refused connection = dead; no tool = nothing to judge), the probe file
  DW-2  step: a dead dnsmasq (3 checks in a row while healthy) -> ONE restart; the internet / a tunnel down (not healthy) -> never a
        restart; the rate limit (10 min apart, 3 per hour, then ONE pause notice 696); the restart did not help (695); back (697)
  DW-3  the App: the probe file says main times out while the tunnel answers -> /etc/init.d/dnsmasq restart + VPN-OWN-694 + the
        Telegram kind dns-restart (with the code); the same while every carrier is down -> no restart; dns_watch = 0 -> nothing runs
Python is the reference; the Lua twin must answer alike."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str((PKG / 'py').resolve()))
import ov_codes  # noqa: E402
import ov_dnswd as D  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
W0 = 1800000000


def _norm(x):
    if isinstance(x, dict):
        return {k: _norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [_norm(v) for v in x] if x else {}
    return x


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_dnswd111.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


NAT = ('-P PREROUTING ACCEPT\n-N dns_dispatcher\n-A PREROUTING -j HV_OV_DNS\n'
       '-A PREROUTING -i br-lan -p udp -m udp --dport 53 -j dns_dispatcher\n'
       '-A HV_OV_DNS -i br-lan -p udp -m udp --dport 53 -j REDIRECT --to-ports 5358\n'  # review HIGH-1: the module's own rule
       '-A dns_dispatcher -j aw_redirect\n-A dns_dispatcher -j adg_redirect\n-A dns_dispatcher -j policy_redirect\n'
       '-A dns_dispatcher -j dns_redirect\n'
       # GL 4.11 (DNS-FOLLOWS-CHANNEL 01.11): the tunnel's mark selects the dnsmasq instance - no «dns» in these lines
       '-A policy_redirect -p udp -m mark --mark 0x1000/0xf000 -j REDIRECT --to-ports 2153\n'
       '-A policy_redirect -p tcp -m mark --mark 0x1000/0xf000 -j REDIRECT --to-ports 2153\n'
       '-A policy_redirect -p udp -m mark --mark 0xb000/0xf000 -j REDIRECT --to-ports 4253\n'
       '-A adg_redirect -p udp -j REDIRECT --to-ports 3053\n'  # AdGuard Home: not a dnsmasq instance (no uci dhcp port)
       '-A dns_redirect -i br-guest -p udp -m udp --dport 53 -j REDIRECT --to-ports 4153\n'
       '-A other -p tcp --dport 80 -j REDIRECT --to-ports 8080\n')
# the stand MT3000 02.12 (uci -q show dhcp | grep '\.port='): the five GL per-tunnel dnsmasq instances
DHCP = ("dhcp.ovpnclient2.port='4253'\ndhcp.ovpnclient1.port='4153'\ndhcp.wgclient1.port='2153'\ndhcp.wgclient2.port='2253'\n"
        "dhcp.ovpnclient3.port='4353'\n")
ANS = 'Server:\t\t192.168.12.1\nAddress:\t192.168.12.1#53\n\nName:      localhost\nAddress 1: 127.0.0.1\nAddress 2: ::1\n'
NX = "Server:\t\t127.0.0.1\nAddress:\t127.0.0.1:5358\n\n** server can't find hw1-2.example.com: NXDOMAIN\n"
TMO = ';; connection timed out; no servers could be reached\n'
REF = 'nslookup: read: Connection refused\n'
# the stand MT3000 02.12, real dig 9.18.1 outputs (dig +time=1 +tries=1 -p PORT @ADDR localhost)
DIG_OK = ('; <<>> DiG 9.18.1 <<>> +time +tries -p 53 @192.168.12.1 localhost\n; (1 server found)\n;; global options: +cmd\n'
          ';; Got answer:\n;; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 25847\n'
          ';; flags: qr aa rd ra; QUERY: 1, ANSWER: 1, AUTHORITY: 0, ADDITIONAL: 1\n\n;; ANSWER SECTION:\nlocalhost.\t\t0\tIN\tA\t127.0')
DIG_NX = ';; ->>HEADER<<- opcode: QUERY, status: NXDOMAIN, id: 33927\n'
DIG_TMO = ';; connection timed out; no servers could be reached\n'  # rc 9 (192.0.2.1)
DIG_REF = ';; communications error to 192.168.12.1#2153: connection refused\n'  # rc 0: nothing listens on 2153
NS_PORT = 'Invalid NS server address "192.168.12.1:2153": Resource temporarily unavailable'  # busybox nslookup takes no port


def probe_file(main, gl=None, own=None, end=True):
    t = '@lan 192.168.8.1\n@nat\n' + NAT + '@dhcp\n' + DHCP
    for tid, rows in (('main', main), ('gl2153', gl), ('own', own)):
        for kind, text, rc in rows or []:
            t += '@q %s %s\n%s\n@rc %d\n' % (tid, kind, text, rc)
    return t + ('@end\n' if end else '')


PURE = [  # [name, function, args]: both twins alike (test_lua_alike); the expected Python answers are pinned in DW1Pure
    ['nat', 'nat_ports', [NAT]], ['nat_empty', 'nat_ports', ['']], ['nat_none', 'nat_ports', [None]],
    ['dhcp', 'dhcp_ports', [DHCP]], ['dhcp_empty', 'dhcp_ports', ['dhcp.lan.start=\'100\'\n']],
    ['j_ans', 'judge', [ANS, 0]], ['j_nx', 'judge', [NX, 1]], ['j_tmo', 'judge', [TMO, 1]], ['j_ref', 'judge', [REF, 1]],
    ['j_killed', 'judge', ['', 124]], ['j_notool', 'judge', ['sh: nslookup: not found', 127]],
    ['j_cantres', 'judge', ["nslookup: can't resolve '$L:2153'", 1]], ['j_nsport', 'judge', [NS_PORT, 1]],
    ['j_refused_rcode', 'judge', ['** server can\'t find localhost: REFUSED', 1]],
    ['j_dig_ok', 'judge', [DIG_OK, 0]], ['j_dig_nx', 'judge', [DIG_NX, 0]], ['j_dig_tmo', 'judge', [DIG_TMO, 9]],
    ['j_dig_ref', 'judge', [DIG_REF, 0]], ['j_nodig', 'judge', ['no-dig\n', 0]],
    ['parse', 'parse', [probe_file([['l', DIG_OK, 0], ['x', NX, 1]], [['l', DIG_REF, 0]], [['l', 'no-dig', 0]])]],
    ['parse_partial', 'parse', [probe_file([['l', TMO, 1], ['x', ANS, 0]], end=False)]],
    ['parse_none', 'parse', [None]],
    ['t_own', 'targets', [[2153, 4153, 53], 5358]],
    ['t_skip', 'targets', [[2153, 4153, 5358, 5357], None, [5358, 5357]]],  # review HIGH-1
    ['t_empty', 'targets', [[], None]],
    ['cmd_own', 'probe_argv', [[['main', '$L'], ['own', '$L:5358']], 'hw1-2.example.com', '/r/dnswd.out']],
    ['ask_53', 'ask_cmd', ['$L', 'localhost']], ['ask_port', 'ask_cmd', ['$L:2153', 'localhost']],
    ['cmd', 'probe_argv', [[['main', '$L'], ['gl2153', '$L:2153']], 'hw1-2.example.com', '/var/run/homensai-ov/dnswd.out']],
    ['cmd_noext', 'probe_argv', [[['main', '$L']], None, '/r/dnswd.out']],
    ['ext', 'ext_name', [1234.5678, 4321]],
    ['clean', 'clean', [{'v': 1, 'bad': {'main': 2, 'x': -1}, 'r': [1, 2, 3, 4, 5, 6, 7, 8], 'after': {'t': 5, 'ids': ['main', 3]},
                         'paused': True, 'ports': [2153, 0, 4153, 70000], 't': 9, 'nohelp': ['gl2153', 'gl2153', 7]}]],
    ['clean_foreign', 'clean', [{'v': 2}]],
]


def pure_py(items):
    return {n: getattr(D, f)(*a) for n, f, a in items}


def lua_pure(items):
    r = lua({'op': 'pure', 'items': [{'f': f, 'a': a} for _, f, a in items]})['r']
    return {it[0]: x for it, x in zip(items, r)}


def unit_py(steps):
    s = D.new()
    r = []
    for st in steps:
        x = D.step(s, st['now'], st['res'], st['healthy'])
        r.append({'restart': x['restart'], 'ev': x['ev'], 'due': D.due(s, st['now'] + 30)})
    return {'r': r, 's': s}


def steps_of(seq):
    """[(now, {id: verdict}, healthy)] -> step dicts"""
    return [{'now': n, 'res': r, 'healthy': h} for n, r, h in seq]


DEAD = {'main': False, 'gl2153': True}
OK = {'main': True, 'gl2153': True}
# a dead dnsmasq -> ONE restart after 3 rounds; it answers again -> 697
U_DEAD = steps_of([(0, OK, True), (30, DEAD, True), (60, DEAD, True), (90, DEAD, True), (120, OK, True), (150, OK, True)])
# the internet / the tunnel down: never a restart (the counters start again)
U_NET = steps_of([(30 * i, DEAD, False) for i in range(10)] + [(300, DEAD, True), (330, DEAD, True), (360, {'main': None}, False),
                                                                (390, DEAD, True), (420, DEAD, True)])
# the restart never helps: ONE 695, then that resolver is never restarted again until it answers once (review MED-5); then again
U_NOHELP = steps_of([(30 * i, DEAD, True) for i in range(1, 60)] + [(1800, OK, True)] + [(1800 + 30 * i, DEAD, True) for i in range(1, 5)])
# a resolver that dies again and again (each restart helps for a while): 10 minutes apart, 3 per hour, then ONE pause notice 696
U_RATE = steps_of([(30 * i, OK if i % 5 == 4 else DEAD, True) for i in range(1, 200)])


class DW1Pure(unittest.TestCase):
    def test_pure(self):
        r = pure_py(PURE)
        self.assertEqual(r['nat'], [2153, 3053, 4153, 4253])  # every chain reachable from dns_dispatcher; never HV_OV_DNS / port 80
        self.assertEqual(r['nat_empty'], [])
        self.assertEqual(r['dhcp'], [2153, 2253, 4153, 4253, 4353])
        self.assertEqual(r['dhcp_empty'], [])
        self.assertEqual([r[k] for k in ('j_ans', 'j_nx', 'j_tmo', 'j_ref', 'j_killed', 'j_notool', 'j_cantres', 'j_nsport',
                                         'j_refused_rcode')], [True, True, False, False, False, None, None, None, True])
        # every probe path: dig reply / NXDOMAIN = alive; dig timeout (rc 9) and a refused connection = dead; no dig for a port = none
        self.assertEqual([r[k] for k in ('j_dig_ok', 'j_dig_nx', 'j_dig_tmo', 'j_dig_ref', 'j_nodig')], [True, True, False, False, None])
        p = r['parse']
        self.assertEqual(p['res'], {'main': True, 'gl2153': False, 'own': None})
        self.assertTrue(p['done'])
        self.assertEqual(p['lan'], '192.168.8.1')
        self.assertEqual(p['ports'], [2153, 4153, 4253])  # the redirect ports that are a dnsmasq instance: AdGuard 3053 is not
        self.assertEqual(r['parse_partial']['res'], {'main': True})  # the external name answered: alive
        self.assertFalse(r['parse_partial']['done'])
        self.assertEqual(r['t_own'], [['main', '$L'], ['gl2153', '$L:2153'], ['gl4153', '$L:4153'], ['own', '$L:5358']])
        self.assertEqual(r['t_skip'], [['main', '$L'], ['gl2153', '$L:2153'], ['gl4153', '$L:4153']])
        self.assertEqual(r['ask_53'], 'if command -v dig >/dev/null 2>&1; then o=$(timeout 2 dig +time=1 +tries=1 -p 53 @"$L" localhost 2>&1); '
                                      'r=$?; else o=$(timeout 2 nslookup localhost "$L" 2>&1); r=$?; fi')
        self.assertEqual(r['ask_port'], 'if command -v dig >/dev/null 2>&1; then o=$(timeout 2 dig +time=1 +tries=1 -p 2153 @"$L" localhost '
                                        '2>&1); r=$?; else o=no-dig; r=0; fi')  # busybox nslookup takes no port: no verdict
        self.assertEqual(r['cmd'][:2], ['sh', '-c'])
        self.assertEqual(len(r['cmd']), 4)  # rc4b HIGH-1: the wrapper + the round's text as its own argument ($0)
        self.assertEqual(r['cmd'][2], '(timeout 28 sh -c "$0" >"/var/run/homensai-ov/dnswd.out.tmp" 2>&1; '
                                      'mv -f "/var/run/homensai-ov/dnswd.out.tmp" "/var/run/homensai-ov/dnswd.out") >/dev/null 2>&1 &')
        c = r['cmd'][3]
        self.assertIn('-p 2153 @"$L" localhost', c)
        self.assertIn('-p 53 @"$L" hw1-2.example.com', c)
        self.assertNotIn('2153 @"$L" hw1-2', c)  # the external name only at main
        # rc5 (critic A2 LOW-3): iptables-save takes no xtables lock (GL scripts without -w never fail on it); -S only without it
        self.assertIn('{ iptables-save -t nat 2>/dev/null || iptables -w 2 -t nat -S 2>/dev/null; } | grep -e "^-A"', c)
        self.assertIn('uci -q show dhcp', c)
        self.assertNotIn('example.com', ' '.join(r['cmd_noext']))  # no tunnel carries: localhost only
        self.assertIn('-p 5358 @"$L" localhost', r['cmd_own'][3])
        self.assertNotIn('5358 @"$L" hw1-2', r['cmd_own'][3])  # the module dnsmasq: localhost only, never an external name
        self.assertEqual(r['clean']['ports'], [2153, 4153])
        self.assertEqual(r['clean']['after'], {'t': 5, 'ids': ['main']})
        self.assertEqual(r['clean']['nohelp'], ['gl2153'])
        self.assertEqual(len(r['clean']['r']), 6)

    def test_shell_syntax(self):
        sh = shutil.which('sh')
        if sh is None:
            self.skipTest('no sh')
        for c in pure_py(PURE)['cmd'][2:]:  # the wrapper and the round's text
            rc = subprocess.run([sh, '-n', '-c', c], capture_output=True, text=True, timeout=30)
            self.assertEqual(rc.returncode, 0, rc.stderr)

    def test_argv_passes_the_real_guard(self):
        """rc4b (critic A HIGH-1): the REAL ov_exec.argv_problem (the guard Ctx.run applies before anything runs; rc4 refused the probe
        with VPN-OWN-383 every 30 s: a single quote) passes every command of the watchdog - never a mocked ctx.run"""
        tg = D.targets([2153, 4153], 5358, [5357])
        for argv in (D.probe_argv(tg, None, '/var/run/homensai-ov/dnswd.out'),
                     D.probe_argv(tg, D.ext_name(1234.5, 4321), '/var/run/homensai-ov/dnswd.out'),
                     ['sh', '-c', '/etc/init.d/dnsmasq restart >/dev/null 2>&1 &'], ['kill', '-9', '4242']):
            self.assertIsNone(ov_exec.argv_problem(argv), argv)
        old = "(timeout 28 sh -c '%s' >x.tmp 2>&1; mv -f x.tmp x) &" % D.probe_argv(tg, None, 'x')[3]
        self.assertEqual(ov_exec.argv_problem(['sh', '-c', old])['why'], 'quote')  # the rc4 form: refused

    @unittest.skipIf(LUA is None, 'no lua5.1')
    def test_argv_passes_the_real_guard_lua(self):
        r = lua({'op': 'argv'})['r']
        self.assertEqual(r, ['ok', 'ok', 'ok', 'ok'])

    def test_argv_runs(self):
        """the argv really runs: the wrapper puts the round's text ($0) under `timeout`, the output file ends with @end"""
        sh = shutil.which('sh')
        if sh is None or shutil.which('timeout') is None or os.name == 'nt':
            self.skipTest('no sh / timeout')
        d = tempfile.mkdtemp()
        try:
            path = os.path.join(d, 'dnswd.out')
            argv = D.probe_argv(D.targets([2153], 5358, None), None, path)
            self.assertIsNone(ov_exec.argv_problem(argv))
            subprocess.run([sh] + argv[1:], timeout=30, check=True)
            for _ in range(250):
                if os.path.exists(path):
                    break
                time.sleep(0.1)
            with open(path) as f:
                text = f.read()
            self.assertIn('@lan', text)
            self.assertIn('@q main l', text)
            self.assertIn('@q own l', text)
            self.assertTrue(D.parse(text)['done'], text[-400:])
            self.assertFalse(os.path.exists(path + '.tmp'))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    @unittest.skipIf(LUA is None, 'no lua5.1')
    def test_lua_alike(self):
        self.assertEqual(_norm(lua_pure(PURE)), _norm(pure_py(PURE)))


# rc5 (critic A2 LOW-3): the same rules as `iptables-save -t nat` prints them (the table header, the chain lines with counters, COMMIT):
# the probe keeps the -A lines only (grep "^-A"); nat_ports takes the -A lines of either format alike
NAT_SAVE = ('# Generated by iptables-save v1.8.7 on Wed Dec  2 12:00:00 2026\n*nat\n:PREROUTING ACCEPT [0:0]\n:dns_dispatcher - [0:0]\n'
            + ''.join(x + '\n' for x in NAT.split('\n') if x.startswith('-A')) + 'COMMIT\n# Completed on Wed Dec  2 12:00:00 2026\n')
CMDLINES = [  # [name, /proc cmdline with | for NUL, conf]: the module's own dnsmasq only (rc5, critic A2 LOW-2)
    ['own', 'dnsmasq|--conf-file=/var/run/homensai-ov/dnsmasq.conf|--pid-file=/var/run/homensai-ov/dnsmasq.pid|',
     '/var/run/homensai-ov/dnsmasq.conf'],
    ['gl', '/usr/sbin/dnsmasq|-C|/var/etc/dnsmasq.conf.cfg01411c|-k|-x|/var/run/dnsmasq/dnsmasq.cfg01411c.pid|',
     '/var/run/homensai-ov/dnsmasq.conf'],
    ['gl_conf_file', '/usr/sbin/dnsmasq|--conf-file=/var/etc/dnsmasq.conf.wgclient1|', '/var/run/homensai-ov/dnsmasq.conf'],
    ['prefix', 'dnsmasq|--conf-file=/var/run/homensai-ov/dnsmasq.conf.x|', '/var/run/homensai-ov/dnsmasq.conf'],
    ['other_prog', 'sleep|--conf-file=/var/run/homensai-ov/dnsmasq.conf|', '/var/run/homensai-ov/dnsmasq.conf'],
    ['no_trailing_nul', 'dnsmasq|--conf-file=/r/dnsmasq.conf', '/r/dnsmasq.conf'],
    ['empty', '', '/r/dnsmasq.conf'], ['no_conf', 'dnsmasq|--conf-file=/r/dnsmasq.conf|', ''],
]


class DW1bRc5(unittest.TestCase):
    def test_nat_save_format(self):
        self.assertEqual(D.nat_ports(NAT_SAVE), D.nat_ports(NAT))
        self.assertEqual(D.nat_ports(NAT_SAVE), [2153, 3053, 4153, 4253])
        kept = '\n'.join(x for x in NAT_SAVE.split('\n') if x.startswith('-A'))  # what the probe's grep keeps
        self.assertEqual(D.parse('@lan 1.1.1.1\n@nat\n' + kept + '\n@dhcp\n' + DHCP + '@end\n')['ports'], [2153, 4153, 4253])

    def test_own_cmdline(self):
        r = {n: D.own_cmdline(c.replace('|', '\0'), f) for n, c, f in CMDLINES}
        self.assertEqual(r, {'own': True, 'gl': False, 'gl_conf_file': False, 'prefix': False, 'other_prog': False,
                             'no_trailing_nul': True, 'empty': False, 'no_conf': False})
        self.assertTrue(D.own_cmdline(b'dnsmasq\0--conf-file=/r/c\0', '/r/c'))  # /proc gives bytes
        self.assertFalse(D.own_cmdline(None, '/r/c'))

    @unittest.skipIf(LUA is None, 'no lua5.1')
    def test_lua_alike(self):
        self.assertEqual(lua({'op': 'pure', 'items': [{'f': 'nat_ports', 'a': [NAT_SAVE]}]})['r'], [[2153, 3053, 4153, 4253]])
        r = lua({'op': 'pure', 'items': [{'f': 'own_cmdline', 'a': [c, f]} for _, c, f in CMDLINES]})['r']
        self.assertEqual(r, [D.own_cmdline(c.replace('|', '\0'), f) for _, c, f in CMDLINES])

    def proc_case(self, conf_arg):
        """a real process whose /proc/<pid>/cmdline carries `dnsmasq --conf-file=<conf_arg>` (no dnsmasq needed)"""
        if not os.path.isdir('/proc/self'):
            self.skipTest('no /proc')
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        pr = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)', 'dnsmasq', '--conf-file=' + conf_arg(ram)])
        self.addCleanup(pr.wait)
        self.addCleanup(pr.kill)
        # CI a13137-d7a6e8bd (omarchy, loaded): right after fork the child's cmdline is still the parent's until exec - wait for it
        end = time.time() + 20
        while time.time() < end:
            try:
                with open('/proc/%d/cmdline' % pr.pid, 'rb') as f:
                    if b'dnsmasq' in f.read():
                        break
            except OSError:
                pass
            time.sleep(0.05)
        with open(os.path.join(ram, 'dnsmasq.pid'), 'w') as f:
            f.write('%d\n' % pr.pid)
        return conf, ram, str(pr.pid)

    def test_pid_alive_only_our_conf(self):
        """rc5 (critic A2 LOW-2): the pid in <ram>/dnsmasq.pid counts only while its cmdline carries OUR conf - a GL dnsmasq that took a
        dead instance's pid is never killed (dnswd_restart, dns_stop) nor HUP-ed (dns_ensure)"""
        for name, arg, want in (('own', lambda ram: os.path.join(ram, 'dnsmasq.conf'), True),
                                ('gl', lambda ram: '/var/etc/dnsmasq.conf.cfg01411c', False)):
            conf, ram, pid = self.proc_case(arg)
            app = ov_main.App(conf, ram, out=lambda l: None)
            self.assertEqual(app._pid_alive(), pid if want else None, name)
            if LUA is not None:
                self.assertEqual(lua({'op': 'pid', 'conf': conf, 'ram': ram})['pid'], pid if want else None, name)

    def restart_py(self, ids, pid):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        said, ran = [], []
        app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=said.append)
        app._pid_alive = lambda: pid
        app.ctx.run = lambda argv, *a, **k: ran.append(' '.join(argv)) or (0, '', '')
        app.dnswd_restart(ids, 1)
        return {'said': said, 'ran': ran}

    def test_dns_stop_wait129(self):
        """a13-129 (Nano a129b X1, a129c X1/X2): the restart of the module DNS waits for the old instance; a pid that stops being ours
        (gone or reused) is never killed again; still ours after 4 s = False (dns_ensure: DNS-FAIL, no second instance)"""
        for alive_for, want_ok, want_ran in ((0, True, ['kill 4242']), (3, True, ['kill 4242']),
                                             (17, True, ['kill 4242', 'kill -9 4242']), (99, False, ['kill 4242', 'kill -9 4242'])):
            d = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, d, True)
            ran, n = [], {'calls': 0}
            app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda l: None)
            def alive(n=n, k=alive_for):
                n['calls'] += 1
                return '4242' if n['calls'] <= k else '9999'
            app._pid_alive = alive
            app.ctx.run = lambda argv, *a, **kw: ran.append(' '.join(argv)) or (0, '', '')
            app.ctx.sleep = lambda s: None
            self.assertEqual(app.dns_stop_wait('4242'), want_ok, alive_for)
            self.assertEqual(ran, want_ran, alive_for)

    def test_dns_restart_retried_after_busy129(self):
        """Nano a129full X1 / Codex a129: a tunnel-set change whose old instance did not exit (busy) leaves NO new conf behind - the next
        tick sees a change again and tries the restart again (before: «unchanged», the old instance kept the old upstream devices)"""
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        app = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda l: None)
        os.makedirs(os.path.join(d, 'ram'), exist_ok=True)
        app.settings = dict(app.settings, dns='tunnel')
        app.lane_resolver_conf = lambda m, l=None: {'lanes': []}
        app.lanedns_ensure = lambda c: None
        app.ovpn_dns_devs = lambda: {}
        app.net_plan = lambda: {'carry': []}
        dev = {'d': 'ovw1'}
        orig = ov_main.ov_dns.servers_text
        ov_main.ov_dns.servers_text = lambda *a, **k: 'server=103.86.96.100@%s\n' % dev['d']
        self.addCleanup(setattr, ov_main.ov_dns, 'servers_text', orig)
        ran, stuck = [], {'on': False}
        app._pid_alive = lambda: '4242' if stuck['on'] or ran.count('dnsmasq') else None
        app.ctx.sleep = lambda s: None
        app.ctx.run = lambda argv, *a, **k: ran.append(argv[0] if argv[0] == 'dnsmasq' else ' '.join(argv)) or (0, '', '')
        self.assertTrue(app.dns_ensure({}))  # started with ovw1
        stuck['on'] = True
        dev['d'] = 'ovw2'  # the tunnel set changed; the old instance never exits
        self.assertFalse(app.dns_ensure({}))
        self.assertFalse(os.path.exists(os.path.join(d, 'ram', 'dnsmasq.conf')), 'no new conf left behind')
        n = ran.count('kill 4242')
        self.assertFalse(app.dns_ensure({}))  # the next tick: a change again -> the restart is tried again
        self.assertEqual(ran.count('kill 4242'), n + 1)
        app._pid_alive = lambda: None  # the old instance finally gone: the next tick starts the new one
        self.assertTrue(app.dns_ensure({}))
        with open(os.path.join(d, 'ram', 'dnsmasq.conf')) as f:
            self.assertIn('server=103.86.96.100@ovw2', f.read())

    def test_restart_kills_own_first(self):
        """rc5 (critics A2 LOW-2 / cross B2): with main and own in one restart, the module's own dnsmasq is killed BEFORE the background
        `/etc/init.d/dnsmasq restart` starts new GL dnsmasq processes (its pid can never be one of theirs yet)"""
        out = self.restart_py(['main', 'own'], '4242')
        self.assertEqual(out['ran'], ['kill -9 4242', 'sh -c /etc/init.d/dnsmasq restart >/dev/null 2>&1 &'])
        self.assertIn(C('OWN-DNSWD-RESTART') + ' who=main,own rc=bg n=1 own=stopped', out['said'][-1])
        self.assertEqual(self.restart_py(['main'], '4242')['ran'], ['sh -c /etc/init.d/dnsmasq restart >/dev/null 2>&1 &'])
        if LUA is not None:
            for ids, pid in ((['main', 'own'], '4242'), (['main'], '4242'), (['own'], None)):
                d = tempfile.mkdtemp()
                self.addCleanup(shutil.rmtree, d, True)
                ol = lua({'op': 'restart', 'conf': os.path.join(d, 'conf'), 'ram': os.path.join(d, 'ram'), 'ids': ids, 'pid': pid})
                op = self.restart_py(ids, pid)
                self.assertEqual(ol['ran'] or [], op['ran'], ids)
                self.assertEqual(ol['said'][-1], op['said'][-1], ids)


class DW2Step(unittest.TestCase):
    def codes(self, out):
        return [(i, e[0]) for i, x in enumerate(out['r']) for e in x['ev']]

    def test_dead_restart_once_then_back(self):
        out = unit_py(U_DEAD)
        self.assertEqual([x['restart'] for x in out['r']], [None, None, None, ['main'], None, None])
        self.assertEqual(self.codes(out), [(4, 'OWN-DNSWD-BACK')])
        self.assertEqual(out['r'][4]['ev'][0][1], [['who', 'main'], ['seconds', 30]])

    def test_no_help_then_never_again_until_answer(self):
        out = unit_py(U_NOHELP)
        rs = [U_NOHELP[i]['now'] for i, x in enumerate(out['r']) if x['restart']]
        self.assertEqual(rs, [90, 1890])  # never between: «did not help» = no more restarts of it until it answers once
        self.assertEqual([k for _, k in self.codes(out)], ['OWN-DNSWD-NO-HELP'])
        self.assertEqual(out['s']['nohelp'], [])

    def test_internet_down_never_restarts(self):
        out = unit_py(U_NET)
        self.assertTrue(all(x['restart'] is None for x in out['r']))
        self.assertEqual(self.codes(out), [])

    def test_rate_limit(self):
        out = unit_py(U_RATE)
        rs = [U_RATE[i]['now'] for i, x in enumerate(out['r']) if x['restart']]
        self.assertEqual(rs[:3], [90, 690, 1290])  # 10 minutes apart
        self.assertGreaterEqual(rs[3], 3690)  # the hour freed (the first restart left the window)
        self.assertTrue(all(b - a >= D.RESTART_GAP for a, b in zip(rs, rs[1:])))
        for t in rs:  # never more than 3 in any hour
            self.assertLessEqual(sum(1 for u in rs if t - 3600 < u <= t), 3)
        c = self.codes(out)
        ks = [k for _, k in c]
        self.assertGreaterEqual(ks.count('OWN-DNSWD-PAUSED'), 1)
        self.assertLessEqual(ks.count('OWN-DNSWD-PAUSED'), len(rs))  # once per pause (a new pause only after a restart), never every round
        self.assertNotIn('OWN-DNSWD-NO-HELP', ks)
        pause = [x['ev'] for x in out['r'] for e in x['ev'] if e[0] == 'OWN-DNSWD-PAUSED'][0][-1]
        self.assertEqual(pause[1][0], ['who', 'main'])
        self.assertEqual(pause[1][1], ['n', 3])

    @unittest.skipIf(LUA is None, 'no lua5.1')
    def test_lua_alike(self):
        for seq in (U_DEAD, U_NET, U_RATE, U_NOHELP):
            self.assertEqual(_norm(lua({'op': 'unit', 'steps': seq})), _norm(unit_py(seq)))


MODEL = {'channels': [{'id': 'c0', 'role': 'pair', 'active': 't1', 'members': ['t1']}],
         'tunnels': [{'id': 't1', 'active': 's1', 'dev': 'ovw1'}], 'servers': []}
F_DEAD = probe_file([['l', TMO, 1], ['x', TMO, 1]], [['l', ANS, 0]])
F_OK = probe_file([['l', ANS, 0]], [['l', ANS, 0]])
F_OWN_DEAD = probe_file([['l', DIG_OK, 0]], None, [['l', DIG_TMO, 9]])  # the module dnsmasq hangs (main answers)
F_OWN_OK = probe_file([['l', DIG_OK, 0]], None, [['l', DIG_OK, 0]])


def app_py(case):
    said, ran = [], []
    app = ov_main.App(case['conf'], case['ram'], out=said.append)
    clock = {'now': 0}
    app.ctx.clock = lambda: clock['now']
    app.ctx.wall = lambda: case['wall'] + clock['now']
    app.ctx.boot_id = lambda: case['boot']
    app.clock_synced = lambda: True
    app.mode = lambda: 'on'

    pid = {'alive': case.get('own_pid')}
    app._pid_alive = lambda: pid['alive']
    if case.get('own_conf') is not None:
        with open(os.path.join(case['ram'], 'dnsmasq.conf'), 'w') as f:
            f.write(case['own_conf'])

    def run(argv, *a, **k):
        if argv[0] == 'sh' and 'dnsmasq restart' in argv[2]:
            ran.append('restart')
            return 0, '', ''
        if argv[0] == 'sh':
            if len(argv) != 4:  # not the watchdog round (nl_dns: its own short process)
                ran.append('sh-other')
                return 127, '', ''
            body = argv[3]  # rc4b: the round's text is its own argument
            ran.append('sh' + ('+gl' if '@q gl' in body else '') + ('+own' if '@q own' in body else ''))
            return 127, '', ''
        if argv[0] == 'kill':
            pid['alive'] = None
        if argv[0] == 'dnsmasq':
            pid['alive'] = '4242'
        ran.append(' '.join(argv) if argv[0] != 'dnsmasq' else 'dnsmasq-start')
        return (0, '', '') if argv[0] in ('kill', 'dnsmasq') else (127, '', '')
    app.ctx.run = run
    app._daemon = True
    if case.get('pre_ensure'):
        app.dns_ensure(case['model'])  # the module dnsmasq started with its real conf
    for t in case['ticks']:
        clock['now'] = t['now']
        if t.get('dwfile'):
            with open(os.path.join(case['ram'], 'dnswd.out'), 'w') as f:
                f.write(t['dwfile'])
        if t.get('tmp'):  # an orphan .tmp (a round killed before its mv)
            with open(os.path.join(case['ram'], 'dnswd.out.tmp'), 'w') as f:
                f.write('@lan 1.2.3.4\n')
        if t.get('restore'):  # a return to GL reserved now (restore_pending = yield)
            ov_exec.write_json(os.path.join(case['ram'], 'restore-op.json'), {'t': t['now']}, sync=False)
        if t.get('probes'):
            app.nl_observe(case['model'], t['probes'], {}, t.get('wan'), t['now'], True)
        app.nl_loop(t['now'])
        if t.get('ensure'):
            app.dns_ensure(case['model'])  # the tick's dns_ensure (it respawns the killed module dnsmasq)
    nt = ov_exec.read_json(os.path.join(case['ram'], 'notices.json'))
    kinds = ['%s:%s' % (x['kind'], x['code']) for x in (nt or {}).get('items', [])] if isinstance(nt, dict) else []
    return {'said': said, 'ran': ran, 'kinds': kinds}


def ticks(ok, n=6, f=F_DEAD):
    """every 30 s: the probe file of the previous round + one tick's probes (the carrier answers / not)"""
    return [{'now': 100 + 30 * i, 'dwfile': f, 'probes': {'t1': {'ok': ok}}, 'wan': True} for i in range(n)]


class DW3App(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def case(self, name, tk, settings=None):
        base = os.path.join(self.tmp, name)
        conf, ram = os.path.join(base, 'conf'), os.path.join(base, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        with open(os.path.join(conf, 'settings.json'), 'w') as f:
            json.dump(settings or {}, f)
        return {'op': 'app', 'conf': conf, 'ram': ram, 'boot': 'boot-D-0123456789', 'wall': W0, 'model': MODEL, 'ticks': tk}

    def check_dead(self, out):
        codes = [x.split(' ')[0] for x in out['said']]
        self.assertEqual(out['ran'].count('restart'), 1)
        self.assertEqual(codes.count(C('OWN-DNSWD-RESTART')), 1)
        line = [x for x in out['said'] if x.startswith(C('OWN-DNSWD-RESTART'))][0]
        self.assertIn('who=main', line)
        self.assertIn('rc=bg', line)
        self.assertIn('dns-restart:' + C('OWN-DNSWD-RESTART'), out['kinds'])  # Telegram with the code
        self.assertTrue(set(out['ran']) & {'sh', 'sh+own'})

    def test_dead_py(self):
        self.check_dead(app_py(self.case('py', ticks(True))))

    def own_case(self, name, f, conf=None, n=4, settings=None):
        tk = [{'now': 100 + 30 * i, 'dwfile': f, 'probes': {'t1': {'ok': True}}, 'wan': True, 'ensure': True} for i in range(n)]
        c = self.case(name, tk, settings)
        if conf is None:
            c['pre_ensure'] = True  # dns_ensure writes the real conf (with address=/localhost/) and starts it (pid 4242)
        else:
            c['own_pid'], c['own_conf'] = '4242', conf
            for t in tk:
                t.pop('ensure')
        return c

    def check_own_dead(self, out):
        self.assertIn('kill -9 4242', out['ran'])  # rc4b MED-1: SIGKILL; ONLY the module dnsmasq is killed ...
        self.assertNotIn('restart', out['ran'])  # ... never /etc/init.d/dnsmasq for own
        self.assertEqual(out['ran'].count('dnsmasq-start'), 2)  # started, then dns_ensure starts it again after the kill (respawn)
        self.assertEqual(out['ran'].count('kill -9 4242'), 1)
        self.assertLess(out['ran'].index('kill -9 4242'), len(out['ran']) - 1 - out['ran'][::-1].index('dnsmasq-start'))
        self.assertIn('sh+own', out['ran'])
        line = [x for x in out['said'] if x.startswith(C('OWN-DNSWD-RESTART'))]
        self.assertEqual(len(line), 1)
        self.assertIn('who=own rc=- n=1 own=stopped', line[0])
        self.assertIn('dns-restart:' + C('OWN-DNSWD-RESTART'), out['kinds'])

    def test_own_dead_py(self):  # the module dnsmasq times out 3 checks in a row (main answers)
        self.check_own_dead(app_py(self.own_case('py', F_OWN_DEAD)))

    def test_own_reply_py(self):
        out = app_py(self.own_case('py', F_OWN_OK))
        self.assertIn('sh+own', out['ran'])
        self.assertNotIn('kill -9 4242', out['ran'])
        self.assertFalse([x for x in out['said'] if x.startswith(C('OWN-DNSWD-RESTART'))])

    def test_own_not_asked_without_local_localhost(self):  # an old conf (no address=/localhost/): never asked
        out = app_py(self.own_case('py', F_OK, conf='port=5358\nno-hosts\n'))
        self.assertIn('sh', out['ran'])
        self.assertNotIn('sh+own', out['ran'])

    def test_own_not_asked_when_dns_not_tunnel(self):
        out = app_py(self.own_case('py', F_OK, settings={'dns': 'gl'}))
        self.assertNotIn('sh+own', out['ran'])

    def test_gl_not_asked_when_dns_tunnel(self):  # rc4b (critics A MED-2 / B MED-1)
        out = app_py(self.case('tun', ticks(True, 3, F_OK)))  # the ports 2153 / 4153 / 4253 learned from the first round
        self.assertTrue(out['ran'])
        self.assertFalse([x for x in out['ran'] if '+gl' in x])
        out = app_py(self.case('gl', ticks(True, 3, F_OK), {'dns': 'gl'}))  # the LAN DNS goes through GL: its instances are asked
        self.assertIn('sh+gl', out['ran'])

    def test_orphan_tmp_removed(self):  # rc4b (critic B MED-2): an orphan .tmp never silences the watchdog for ever
        tk = [{'now': 100 + 30 * i, 'dwfile': F_OK, 'probes': {'t1': {'ok': True}}, 'wan': True, 'tmp': i == 0} for i in range(4)]
        out = app_py(self.case('orphan', tk))
        self.assertEqual([x for x in out['ran'] if x == 'sh'], ['sh', 'sh'])  # rounds 1-2 wait, round 3 removes it and runs

    def test_no_restart_while_return_pending(self):  # rc4b (critic A LOW-4): a return to GL reserved -> never a restart racing it
        tk = ticks(True)
        for t in tk:
            t['restore'] = True
        out = app_py(self.case('ret', tk))
        self.assertNotIn('restart', out['ran'])

    def test_net_down_py(self):
        out = app_py(self.case('py', ticks(False, 10)))
        self.assertNotIn('restart', out['ran'])
        self.assertFalse([x for x in out['said'] if x.startswith(C('OWN-DNSWD-RESTART'))])

    def test_off_py(self):
        out = app_py(self.case('py', ticks(True), {'dns_watch': 0}))
        self.assertNotIn('restart', out['ran'])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'py', 'ram', D.FILE)))

    def test_back_py(self):
        out = app_py(self.case('py', ticks(True, 4) + [{'now': 220, 'dwfile': F_OK, 'probes': {'t1': {'ok': True}}, 'wan': True}]))
        self.check_dead(out)
        self.assertTrue([x for x in out['said'] if x.startswith(C('OWN-DNSWD-BACK') + ' who=main')])

    @unittest.skipIf(LUA is None, 'no lua5.1')
    def test_lua_alike(self):
        back = ticks(True, 4) + [{'now': 220, 'dwfile': F_OK, 'probes': {'t1': {'ok': True}}, 'wan': True}]
        for name, mk in (('own', lambda n: self.own_case(n, F_OWN_DEAD)), ('ownok', lambda n: self.own_case(n, F_OWN_OK))):
            cp, cl = mk(name + '-py'), mk(name + '-lua')
            op, ol = app_py(cp), lua(cl)
            if name == 'own':
                self.check_own_dead(ol)
            self.assertEqual([x for x in ol['ran'] if x != 'logread'], [x for x in op['ran'] if x != 'logread'])
            dw = [C(k) for k in ('OWN-DNSWD-RESTART', 'OWN-DNSWD-BACK', 'OWN-DNSWD-NO-HELP')]
            self.assertEqual([x for x in ol['said'] if x.split(' ')[0] in dw], [x for x in op['said'] if x.split(' ')[0] in dw])
        orphan = [{'now': 100 + 30 * i, 'dwfile': F_OK, 'probes': {'t1': {'ok': True}}, 'wan': True, 'tmp': i == 0} for i in range(4)]
        ret = [dict(t, restore=True) for t in ticks(True)]
        for name, tk, st in (('dead', ticks(True), None), ('back', back, None), ('net', ticks(False, 10), None), ('off', ticks(True), {'dns_watch': 0}),
                             ('gl', ticks(True, 3, F_OK), {'dns': 'gl'}), ('orphan', orphan, None), ('ret', ret, None)):
            cp, cl = self.case(name + '-py', tk, st), self.case(name + '-lua', tk, st)
            op, ol = app_py(cp), lua(cl)
            if name in ('dead', 'back'):
                self.check_dead(ol)
            dw = lambda said: [x for x in said if x.split(' ')[0] in (C('OWN-DNSWD-RESTART'), C('OWN-DNSWD-BACK'))]  # noqa: E731
            self.assertEqual(dw(ol['said']), dw(op['said']))
            self.assertEqual([x for x in ol['ran'] if x != 'logread'], [x for x in op['ran'] if x != 'logread'])
            self.assertEqual(_norm(ol['kinds']), _norm(op['kinds']))


class DW4Codes(unittest.TestCase):
    def test_codes(self):
        for k, n in (('OWN-DNSWD-RESTART', 694), ('OWN-DNSWD-NO-HELP', 695), ('OWN-DNSWD-PAUSED', 696), ('OWN-DNSWD-BACK', 697)):
            self.assertEqual(C(k), 'VPN-OWN-%d' % n)
            self.assertEqual(ov_codes.CODES[C(k)]['number'], '005-015-%d' % n)
        self.assertEqual(ov_main.SETTINGS['dns_watch'], 1)
        self.assertIn('dns_watch', ov_main.App.PAGE_SAVE)
        self.assertEqual(ov_main.App.notice_kind(C('OWN-DNSWD-PAUSED'), [['who', 'main']])[0], 'dns-paused')
        self.assertIsNone(ov_main.App.notice_kind(C('OWN-DNSWD-BACK'), [])[0])


if __name__ == '__main__':
    unittest.main()
