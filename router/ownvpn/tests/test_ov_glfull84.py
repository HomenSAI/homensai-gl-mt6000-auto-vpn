# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-84 (owner 26.11 18:12, THE MAIN GOAL: with our VPN on, GL's VPN subsystem is off COMPLETELY and never comes back by
itself). Stand -83 inventory (private/ownvpn/ovtest-83/results/gl-inventory-20261126T181859.txt): with the mode on GL's iptables hooks of its
VPN were still attached, its fw3 VPN rule on, its mptun cron line ran every minute, the init links of its VPN-family services were enabled
and the DNS leftovers of its clients stayed. The module now takes them too (ov_plan.FULL_ITEMS):
- the shell texts run against a small stateful emulation (iptables / ip6tables / uci / ubus / init scripts / the file system under
  HV_ROOT): the hand-off removes every piece and records the state before; the healer takes again what GL brings back (a firewall reload,
  the GL pages) and keeps the first record; the return gives back EXACTLY the state before (rule order and places, uci values, the cron
  files and line, the link names, the running service) - also after GL rebuilt a hook itself or a GL chain is gone (a reboot);
- the plan side (drift, heal commands without back-off for the cheap items, the observer, «GL before == after») and the App wiring
  (VPN-OWN-280 / 281, a copy of an older build is covered by the setting / the records) - the Lua twin answers like Python
  (ov_driver_glfull84.lua)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
import ov_codes  # noqa: E402
import ov_main  # noqa: E402
import ov_plan  # noqa: E402

LUA = shutil.which('lua5.1')
POSIX = os.name == 'posix' and shutil.which('sh') is not None and shutil.which('awk') is not None
C = ov_codes.code
FULL = list(ov_plan.FULL_ITEMS)

# ------------------------------------------------------------------------------------------------------------------ the emulation
IPT = r'''#!/usr/bin/env python3
import json, os, sys
cmd = os.path.basename(sys.argv[0])
path = os.path.join(os.environ['IPT_STATE'], cmd + '.json')
st = json.load(open(path)) if os.path.exists(path) else {}
BUILTIN = {'mangle': ['PREROUTING', 'INPUT', 'FORWARD', 'OUTPUT', 'POSTROUTING'], 'nat': ['PREROUTING', 'INPUT', 'OUTPUT', 'POSTROUTING'],
           'raw': ['PREROUTING', 'OUTPUT'], 'filter': ['INPUT', 'FORWARD', 'OUTPUT']}
TARGETS = {'ACCEPT', 'DROP', 'REJECT', 'RETURN', 'MARK', 'CONNMARK', 'TCPMSS', 'REDIRECT', 'DNAT', 'SNAT', 'MASQUERADE', 'LOG', 'CT', 'NOTRACK'}
a = sys.argv[1:]
if a[:1] == ['-w']:
    a = a[2:]
t = 'filter'
if a[:1] == ['-t']:
    t, a = a[1], a[2:]
tab = st.setdefault(t, {})
for c in BUILTIN[t]:
    tab.setdefault(c, [])
op, rest = a[0], a[1:]
def q(x):
    return '"%s"' % x if ' ' in x else x
def save():
    json.dump(st, open(path, 'w'))
def log():
    with open(os.environ['LOG'], 'a') as f:
        f.write(cmd + ' -t ' + t + ' ' + ' '.join(a) + '\n')
def target_ok(spec):
    j = spec[spec.index('-j') + 1] if '-j' in spec else None
    return j is None or j in TARGETS or j in tab
if op == '-S':
    chains = rest[:1] or list(tab)
    for c in chains:
        if c not in tab:
            sys.stderr.write('No chain/target/match by that name.\n'); sys.exit(1)
        print(('-P %s ACCEPT' % c) if c in BUILTIN[t] else ('-N ' + c))
    for c in chains:
        for r in tab[c]:
            print('-A ' + c + ' ' + ' '.join(q(x) for x in r))
    sys.exit(0)
if op == '-C':
    sys.exit(0 if rest[0] in tab and rest[1:] in tab[rest[0]] else 1)
log()
if op == '-D':
    if os.environ.get('IPT_FAIL_D') == '1' or rest[0] not in tab or rest[1:] not in tab[rest[0]]:
        sys.exit(1)
    tab[rest[0]].remove(rest[1:])
elif op in ('-I', '-A'):
    c, spec = rest[0], rest[1:]
    pos = None
    if op == '-I':
        pos = 1
        if spec and spec[0].isdigit():
            pos, spec = int(spec[0]), spec[1:]
    if c not in tab or not target_ok(spec):
        sys.stderr.write("Couldn't load target\n"); sys.exit(2)
    if pos is None or pos > len(tab[c]) + 1:
        if pos is not None:
            sys.exit(1)
        tab[c].append(spec)
    else:
        tab[c].insert(pos - 1, spec)
elif op == '-N':
    if rest[0] in tab:
        sys.exit(1)
    tab[rest[0]] = []
elif op == '-X':
    tab.pop(rest[0], None)
save()
'''
UCI = r'''#!/usr/bin/env python3
import json, os, sys
db_path = os.environ['UCI_DB']
db = json.load(open(db_path))
a = [x for x in sys.argv[1:] if x != '-q']
def save():
    json.dump(db, open(db_path, 'w'))
def log():
    with open(os.environ['LOG'], 'a') as f:
        f.write('uci ' + ' '.join(a) + '\n')
op = a[0]
if op == 'show':
    for s, opts in db.get(a[1], {}).items():
        print('%s.%s=%s' % (a[1], s, opts['.type']))
        for k, v in opts.items():
            if k != '.type':
                print("%s.%s.%s='%s'" % (a[1], s, k, v))
    sys.exit(0)
if op == 'get':
    p = a[1].split('.')
    s = db.get(p[0], {}).get(p[1])
    if s is None:
        sys.exit(1)
    v = s['.type'] if len(p) == 2 else s.get(p[2])
    if v is None:
        sys.exit(1)
    print(v); sys.exit(0)
log()
if op == 'set':
    k, v = a[1].split('=', 1)
    p = k.split('.')
    db.setdefault(p[0], {}).setdefault(p[1], {'.type': v} if len(p) == 2 else {})[p[2]] = v
elif op == 'delete':
    p = a[1].split('.')
    s = db.get(p[0], {}).get(p[1])
    if s is None or (len(p) == 3 and p[2] not in s):
        sys.exit(1)
    if len(p) == 3:
        del s[p[2]]
    else:
        del db[p[0]][p[1]]
elif op == 'commit':
    if os.environ.get('UCI_FAIL_COMMIT') == '1':
        sys.exit(1)
save()
'''
UBUS = r'''#!/bin/sh
case "$2" in
  service) n=$(echo "$4" | sed 's/.*"name":"\([^"]*\)".*/\1/')
    if [ "$3" = delete ]; then echo "ubus delete $n" >>"$LOG"; rm -f "$SVC_STATE/run.$n"; exit 0; fi
    if [ -e "$SVC_STATE/run.$n" ]; then echo "{\"$n\": {\"instances\": {\"instance1\": {\"running\": true}}}}"; else echo '{}'; fi ;;
  network.interface.*) i=${2#network.interface.}
    if [ -e "$SVC_STATE/up.$i" ]; then echo '{"up": true}'; else echo '{"up": false}'; fi ;;
esac
'''
JSONFILTER = '#!/bin/sh\nif grep -q \'"up": true\'; then echo true; else echo false; fi\n'
INIT = '#!/bin/sh\nn=$(basename "$0")\necho "init $n $1" >>"$LOG"\ncase "$1" in start) : >"$SVC_STATE/run.$n" ;; stop) rm -f "$SVC_STATE/run.$n" ;; esac\nexit 0\n'

def jload(p):
    with open(str(p)) as f:
        return json.load(f)


def jdump(v, p):
    with open(str(p), 'w') as f:
        json.dump(v, f)


MANGLE = {'PREROUTING': [['-j', 'fwmark'], ['-j', 'VPN_PREROUTING_HOOK']],
          'OUTPUT': [['-j', 'LOCAL_POLICY'], ['-j', 'fwmark_out']],
          'POSTROUTING': [['-j', 'POST_ROUTE_POLICY'],
                          ['-p', 'tcp', '-m', 'mark', '!', '--mark', '0x0/0xf000', '-m', 'tcp', '--tcp-flags', 'SYN,RST', 'SYN', '-j', 'TCPMSS',
                           '--clamp-mss-to-pmtu'],
                          ['-o', 'eth0', '-p', 'tcp', '-m', 'tcp', '--tcp-flags', 'SYN,RST', 'SYN', '-m', 'comment', '--comment',
                           '!fw3: Zone wan MTU fixing', '-j', 'TCPMSS', '--clamp-mss-to-pmtu']],
          'INPUT': [], 'FORWARD': [],
          'fwmark': [], 'fwmark_out': [],
          'VPN_PREROUTING_HOOK': [['-j', 'vpn_in_new_mark'], ['-j', 'wan_in_new_mark'], ['-i', 'br-lan', '-j', 'ROUTE_POLICY']],
          'vpn_in_new_mark': [], 'wan_in_new_mark': [], 'ROUTE_POLICY': [['-p', 'udp', '-m', 'udp', '--dport', '53', '-j', 'RETURN']],
          'LOCAL_POLICY': [['-j', 'TUNNEL201_LOCAL_POLICY'], ['-j', 'TUNNEL10100_LOCAL_POLICY']],
          'TUNNEL201_LOCAL_POLICY': [['-m', 'owner', '--gid-owner', '10000', '-j', 'VPN_LOCAL_POLICY_DROP']],
          'TUNNEL10100_LOCAL_POLICY': [['-m', 'owner', '--gid-owner', '20000', '-j', 'VPN_LOCAL_POLICY_DROP']],
          'VPN_LOCAL_POLICY_DROP': [['-o', 'br-lan', '-j', 'RETURN'], ['-j', 'DROP']], 'POST_ROUTE_POLICY': []}
NAT = {'PREROUTING': [['-j', 'HV_OV_DNS']], 'INPUT': [], 'POSTROUTING': [['-j', 'HV_OV_POST']],
       'OUTPUT': [['-p', 'tcp', '-j', 'policy_output'], ['-p', 'udp', '-j', 'policy_output']],
       'HV_OV_DNS': [], 'HV_OV_POST': [], 'policy_output': [], 'policy_redirect': []}
RAW = {'PREROUTING': [['-j', 'HV_OV_RAW']], 'OUTPUT': [], 'HV_OV_RAW': []}
FWRULE = ['-m', 'mark', '--mark', '0x0/0xf000', '-m', 'owner', '--gid-owner', '20000', '-m', 'comment', '--comment',
          '!fw3: explict_vpn_drop_wan_leaked', '-j', 'zone_wan_dest_DROP']


def filter_table():
    return {'INPUT': [], 'FORWARD': [['-j', 'HV_OV_FWD']], 'OUTPUT': [['-j', 'zone_wan_output']], 'HV_OV_FWD': [],
            'zone_wan_output': [['-j', 'output_wan_rule'], list(FWRULE),
                                ['-m', 'comment', '--comment', '!fw3: Zone wan output policy', '-j', 'zone_wan_dest_ACCEPT']],
            'output_wan_rule': [], 'zone_wan_dest_DROP': [['-j', 'DROP']], 'zone_wan_dest_ACCEPT': [['-j', 'ACCEPT']]}


UCI_DB = {'firewall': {'defaults': {'.type': 'defaults'},
                       'explict_vpn_drop_wan_leaked': {'.type': 'rule', 'name': 'explict_vpn_drop_wan_leaked', 'target': 'DROP', 'enabled': '1'},
                       'guest_drop_leaked_dns': {'.type': 'rule', 'name': 'guest_drop_leaked_dns', 'target': 'DROP'},
                       'wan_allow_ping': {'.type': 'rule', 'enabled': '1'}}}
LINKS = {'S90openvpn': 'openvpn', 'K10openvpn': 'openvpn', 'S12openvpn_init_tap_s2s': 'openvpn_init_tap_s2s', 'S95gl_s2s': 'gl_s2s',
         'S50tor': 'tor', 'K50tor': 'tor', 'S90zerotier': 'zerotier', 'S99edgerouter': 'edgerouter', 'K1edgerouter': 'edgerouter',
         'S19homensai-ov': 'homensai-ov', 'S20network': 'network', 'S21kmwan': 'kmwan'}
ROOT_CRON = '* * * * * /usr/bin/auto_timezone\n* * * * * sleep 10; /usr/bin/auto_timezone\n*/1 * * * * . /lib/functions/mptun.sh; get_arp_scan_ret\n'
ARP = '*/1 * * * * . /lib/functions/mptun.sh; get_arp_scan_ret\n'


class Stand:
    """A GL MT3000 with our mode on, as the -83 inventory found it."""

    def __init__(self, d):
        self.d = Path(d)
        self.root, self.bin, self.state = self.d / 'root', self.d / 'bin', self.d / 'state'
        for p in (self.root / 'tmp', self.bin, self.state, self.root / 'etc/rc.d', self.root / 'etc/init.d', self.root / 'var/etc',
                  self.root / 'etc/gl_crontabs/crontabs.d', self.root / 'tmp/gl_crontabs/crontabs.d', self.root / 'tmp/resolv.conf.d',
                  self.root / 'sys/class/net'):
            p.mkdir(parents=True, exist_ok=True)
        for name, text in (('iptables', IPT), ('uci', UCI), ('ubus', UBUS), ('jsonfilter', JSONFILTER)):
            self.write(self.bin / name, text, 0o755)
        os.symlink('iptables', str(self.bin / 'ip6tables'))
        self.log = self.d / 'log'
        self.env = dict(os.environ, PATH='%s:%s' % (self.bin, os.environ.get('PATH', '')), HV_ROOT=str(self.root), LOG=str(self.log),
                        IPT_STATE=str(self.state), UCI_DB=str(self.d / 'uci.json'), SVC_STATE=str(self.state))
        self.env.pop('IPT_FAIL_D', None)
        jdump({'mangle': MANGLE, 'nat': NAT, 'raw': RAW, 'filter': filter_table()}, self.state / 'iptables.json')
        jdump({'filter': filter_table()}, self.state / 'ip6tables.json')
        jdump(UCI_DB, self.d / 'uci.json')
        for s in ('openvpn', 'openvpn_init_tap_s2s', 'gl_s2s', 'tor', 'zerotier', 'edgerouter', 'homensai-ov', 'network', 'kmwan'):
            self.write(self.root / 'etc/init.d' / s, INIT, 0o755)
        for link, s in LINKS.items():
            os.symlink('../init.d/' + s, str(self.root / 'etc/rc.d' / link))
        (self.state / 'run.tor').touch()
        self.write(self.root / 'etc/gl_crontabs/crontabs.d/aw_arp_scan', ARP)
        self.write(self.root / 'tmp/gl_crontabs/crontabs.d/aw_arp_scan', ARP)
        self.write(self.root / 'tmp/gl_crontabs/crontabs.d/auto_timezone', '* * * * * /usr/bin/auto_timezone\n')
        self.write(self.root / 'tmp/gl_crontabs/root', ROOT_CRON)
        # the DNS leftovers: of clients that are down (go), of a client that is up (stays), one a running dnsmasq names (stays), GL's main
        for p in ('tmp/dnsmasq.d.ovpnclient1/no-dhcp', 'tmp/dnsmasq.d.ovpnclient3/mark', 'tmp/dnsmasq.d.wgclient1/x',
                  'tmp/resolv.conf.d/resolv.conf.wgclient2', 'tmp/resolv.conf.d/resolv.conf.ovpnclient3',
                  'tmp/resolv.conf.d/resolv.conf.ovpnclient2', 'tmp/resolv.conf.d/resolv.conf.auto'):
            self.write(self.root / p, 'x\n')
        (self.state / 'up.wgclient1').touch()
        # a12-86 (stand -85 22:10): a running dnsmasq is known by its pid (pidof) and its -C / --conf-file; GL's main instance names
        # resolv.conf.ovpnclient2 (it stays); the conf of GL's ovpnclient3 instance is stale (no process): it and what it names go
        self.write(self.root / 'var/etc/dnsmasq.conf.cfg01411c', 'resolv-file=/tmp/resolv.conf.d/resolv.conf.ovpnclient2\n')
        self.write(self.root / 'var/etc/dnsmasq.conf.ovpnclient3',
                   'resolv-file=/tmp/resolv.conf.d/resolv.conf.ovpnclient3\nconf-dir=/tmp/dnsmasq.d.ovpnclient3\n')
        self.write(self.root / 'var/etc/dnsmasq.conf.wgclient2', 'resolv-file=/tmp/resolv.conf.d/resolv.conf.wgclient2\n')
        self.write(self.root / 'var/etc/dnsmasq.conf.ovpnclient1', 'conf-dir=/tmp/dnsmasq.d.ovpnclient1\n')
        self.write(self.bin / 'pidof', '#!/bin/sh\n[ "$1" = dnsmasq ] && echo "4242 4243 $PIDOF_MORE"\n', 0o755)
        self.write(self.root / 'etc/homensai-ov/mode.json', '{"mode":"on"}\n')
        self.age()
        self.write(self.root / 'proc/4242/cmdline', '/usr/sbin/dnsmasq\0-C\0/var/etc/dnsmasq.conf.cfg01411c\0-k\0')
        self.write(self.root / 'proc/4243/cmdline', 'dnsmasq\0--conf-file=/var/etc/dnsmasq.conf.ovpnclient1\0')

    def age(self, seconds=600):
        """a12-86: every DNS leftover candidate older than the 5 min guard."""
        old = time.time() - seconds
        for base in ('tmp', 'tmp/resolv.conf.d', 'var/etc'):
            for n in os.listdir(str(self.root / base)):
                if n.startswith(('dnsmasq.d.', 'resolv.conf.', 'dnsmasq.conf.')):
                    os.utime(str(self.root / base / n), (old, old))

    @staticmethod
    def write(p, text, mode=None):
        Path(p).parent.mkdir(parents=True, exist_ok=True)
        Path(p).write_text(text)
        if mode:
            os.chmod(str(p), mode)

    def sh(self, text, **env):
        e = dict(self.env, **env)
        r = subprocess.run(['sh', '-s'], input=text, env=e, capture_output=True, text=True, timeout=120)
        return r.returncode, r.stdout, r.stderr

    def ipt(self, cmd='iptables'):
        return jload(self.state / (cmd + '.json'))

    def set_ipt(self, table, chain, rules, cmd='iptables'):
        st = self.ipt(cmd)
        st[table][chain] = rules
        jdump(st, self.state / (cmd + '.json'))

    def uci(self):
        return jload(self.d / 'uci.json')

    def snap(self):
        """Everything the family touches (the leftovers are not given back: GL writes them again)."""
        files = {}
        for base in ('etc/gl_crontabs', 'tmp/gl_crontabs'):
            for dp, _dn, fn in os.walk(str(self.root / base)):
                for n in fn:
                    p = os.path.join(dp, n)
                    files[os.path.relpath(p, str(self.root))] = Path(p).read_text()
        links = {n: os.readlink(str(self.root / 'etc/rc.d' / n)) for n in os.listdir(str(self.root / 'etc/rc.d'))}
        running = sorted(n[4:] for n in os.listdir(str(self.state)) if n.startswith('run.'))
        return {'ipt4': self.ipt(), 'ipt6': self.ipt('ip6tables'), 'uci': self.uci(), 'cron': files, 'links': links, 'running': running}

    def leftovers(self):
        return sorted([n for n in os.listdir(str(self.root / 'tmp')) if n.startswith('dnsmasq.d.')] +
                      os.listdir(str(self.root / 'tmp/resolv.conf.d')))

    def records(self):
        return [n for n in ov_plan.FULL_RECORD_NAMES if (self.root / ov_plan.GL_FULL_DIR.lstrip('/') / n).exists()]

    def record(self, name):
        return (self.root / ov_plan.GL_FULL_DIR.lstrip('/') / name).read_text()

    def read(self):
        rc, out, err = self.sh(ov_plan.FULL_READ)
        assert rc == 0, err
        return ov_plan.full_facts(out)

    def take(self, items=FULL, strict=False, **env):
        return self.sh(ov_plan.full_off_text(items, strict), **env)

    def give(self):
        return self.sh(ov_plan.full_on_text())


def facts(**counts):
    """full_facts of a read: every item 0 unless given, no kept remote access, nothing unread."""
    out = dict((i, 0) for i in FULL)
    out.update(counts)
    out.setdefault('kept', [])
    out.setdefault('unread', ['hooks'] if out['hooks'] is None else [])
    return out


ZERO = facts()


def flash(st):
    """The files of the module's neutral folder with their change times (F84-04: no flash write when nothing changed)."""
    g = st.root / ov_plan.GL_FULL_DIR.lstrip('/')
    out = {}
    for dp, _dn, fn in os.walk(str(g)):
        for n in fn:
            p = os.path.join(dp, n)
            out[os.path.relpath(p, str(g))] = os.stat(p).st_mtime_ns
    return out


@unittest.skipUnless(POSIX, 'needs a POSIX sh and awk')
class TheShellTexts(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.st = Stand(d.name)
        self.before = self.st.snap()

    def test_the_stand_as_found_is_read_as_gl_running(self):
        # a12-107: GL's flash cron file is not a fact any more (never taken): the RAM copy and the root line = 2
        self.assertEqual(self.st.read(), facts(hooks=6, fwrule=4, cron=2, services=8, leftovers=5))

    def test_the_hand_off_takes_every_piece_and_records_the_state_before(self):
        rc, out, err = self.st.take()
        self.assertEqual(rc, 0, err)
        self.assertEqual(ov_plan.full_summary(out), [['hooks', 6], ['fwrule', 4], ['cron', 2],
                                                     ['links', 'K10openvpn,S90openvpn,S12openvpn_init_tap_s2s,S95gl_s2s,K50tor,S50tor,S90zerotier'],
                                                     ['stopped', 'tor'], ['kept', '-'], ['leftovers', 5]])
        self.assertEqual(self.st.read(), ZERO)
        m, n = self.st.ipt()['mangle'], self.st.ipt()['nat']
        # only the jumps from the kernel's own chains went: GL's chains stay as GL left them, ours and fw3's stay hooked
        self.assertEqual(m['PREROUTING'], [['-j', 'fwmark']])
        self.assertEqual(m['OUTPUT'], [['-j', 'fwmark_out']])
        self.assertEqual(m['POSTROUTING'], [MANGLE['POSTROUTING'][2]])
        self.assertEqual(n['OUTPUT'], [])
        self.assertEqual(n['PREROUTING'], [['-j', 'HV_OV_DNS']])
        for c in ('VPN_PREROUTING_HOOK', 'LOCAL_POLICY', 'TUNNEL201_LOCAL_POLICY', 'TUNNEL10100_LOCAL_POLICY', 'POST_ROUTE_POLICY'):
            self.assertEqual(m[c], MANGLE[c], c)
        self.assertEqual(self.st.ipt()['raw'], RAW)
        for cmd in ('iptables', 'ip6tables'):
            self.assertNotIn(FWRULE, self.st.ipt(cmd)['filter']['zone_wan_output'], cmd)
        fw = self.st.uci()['firewall']
        self.assertEqual((fw['explict_vpn_drop_wan_leaked']['enabled'], fw['guest_drop_leaked_dns']['enabled']), ('0', '0'))
        self.assertEqual(fw['wan_allow_ping'], UCI_DB['firewall']['wan_allow_ping'])
        # a12-107: GL's flash file stays exactly where and as it was (a rename of a firmware lower-layer file = UBIFS RENAME_WHITEOUT)
        self.assertEqual((self.st.root / 'etc/gl_crontabs/crontabs.d/aw_arp_scan').read_text(), ARP)
        self.assertFalse((self.st.root / ov_plan.GL_FULL_DIR.lstrip('/') / 'cron/etc.aw_arp_scan').exists())
        self.assertFalse((self.st.root / 'tmp/gl_crontabs/crontabs.d/aw_arp_scan').exists())
        self.assertEqual((self.st.root / 'tmp/gl_crontabs/root').read_text(), ROOT_CRON.replace(ARP, ''))
        self.assertTrue((self.st.root / 'tmp/gl_crontabs/crontabs.d/auto_timezone').exists())
        # edgerouter (GL's drop-in gateway: a network mode) and kmwan (WAN failover) are not GL's VPN: never touched
        self.assertEqual(sorted(os.listdir(str(self.st.root / 'etc/rc.d'))), ['K1edgerouter', 'S19homensai-ov', 'S20network', 'S21kmwan',
                                                                               'S99edgerouter'])
        self.assertEqual(self.st.snap()['running'], [])
        # a12-86: a running instance keeps its conf and what it names (dnsmasq.d.ovpnclient1 named by the running ovpnclient1 conf;
        # resolv.conf.ovpnclient2 by GL's main one); stale per-client confs and what only they name go
        self.assertEqual(self.st.leftovers(), ['dnsmasq.d.ovpnclient1', 'dnsmasq.d.wgclient1', 'resolv.conf.auto', 'resolv.conf.ovpnclient2'])
        self.assertEqual(sorted(os.listdir(str(self.st.root / 'var/etc'))), ['dnsmasq.conf.cfg01411c', 'dnsmasq.conf.ovpnclient1'])
        self.assertEqual(self.st.records(), list(ov_plan.FULL_RECORD_NAMES))
        self.assertEqual(len(self.st.record('ipt-hooks').splitlines()), 6)
        self.assertEqual(self.st.record('fw-rules'), 'explict_vpn_drop_wan_leaked 1\nguest_drop_leaked_dns -\n')
        self.assertIn('run tor', self.st.record('services'))
        self.assertEqual([k for k in flash(self.st) if k.endswith(('.new', '.cur', '.skip'))], [])  # F84-10: written through .new + mv

    def test_a_take_with_nothing_of_gl_left_writes_nothing(self):
        self.st.take()
        snap, fl = self.st.snap(), flash(self.st)
        rc, out, err = self.st.take(strict=True)
        self.assertEqual(rc, 0, err)
        self.assertEqual(ov_plan.full_summary(out), [['hooks', 0], ['fwrule', 0], ['cron', 0], ['links', '-'], ['stopped', '-'],
                                                     ['kept', '-'], ['leftovers', 0]])
        self.assertEqual((self.st.snap(), flash(self.st)), (snap, fl))  # F84-04: no flash write (the records, no .cur / .taken touch)

    def gl_comes_back(self):
        """GL brings its pieces back while the mode is on: a firewall reload (firewall.dns_order: nat OUTPUT -> policy_output), rtp2.sh
        (the mangle hooks), the owner on the GL pages (the fw3 rule, tor enabled and started), gl_timer (the cron file and line), a GL
        client that was up for a moment (a DNS leftover)."""
        st = self.st
        st.set_ipt('nat', 'OUTPUT', [['-p', 'tcp', '-j', 'policy_output'], ['-p', 'udp', '-j', 'policy_output']])
        m = st.ipt()['mangle']
        st.set_ipt('mangle', 'PREROUTING', m['PREROUTING'] + [['-j', 'VPN_PREROUTING_HOOK']])
        st.set_ipt('mangle', 'OUTPUT', [['-j', 'LOCAL_POLICY']] + m['OUTPUT'])
        st.set_ipt('filter', 'zone_wan_output', filter_table()['zone_wan_output'])
        db = st.uci()
        db['firewall']['explict_vpn_drop_wan_leaked']['enabled'] = '1'
        jdump(db, st.d / 'uci.json')
        st.write(st.root / 'tmp/gl_crontabs/crontabs.d/aw_arp_scan', ARP)
        st.write(st.root / 'tmp/gl_crontabs/root', ROOT_CRON)
        os.symlink('../init.d/tor', str(st.root / 'etc/rc.d/S50tor'))
        (st.state / 'run.tor').touch()
        st.write(st.root / 'tmp/dnsmasq.d.ovpnclient2/no-dhcp', 'x\n')
        st.age()

    def test_the_healer_takes_again_what_gl_brought_back_and_keeps_the_first_record(self):
        self.st.take()
        recs = {n: self.st.record(n) for n in ('ipt-hooks', 'fw-rules', 'ipt-fw', 'services')}
        self.gl_comes_back()
        got = self.st.read()
        self.assertEqual(got, facts(hooks=4, fwrule=2, cron=2, services=2, leftovers=1))
        self.assertEqual(ov_plan.gl_drift({'schema': 1, 'clients': [], 'links': [], 'up': [], 'full': True}, {'full': got}), FULL)
        for batch in (ov_plan.gl_heal_batch(FULL), ov_plan.gl_heal_batch([i for i in FULL if i != 'services'])):  # two ticks
            rc, out, err = self.st.take(batch, strict=True)
            self.assertEqual(rc, 0, (batch, err))
        self.assertEqual(self.st.read(), ZERO)
        self.assertEqual({n: self.st.record(n) for n in recs}, recs, 'the first record is the state before; a later take keeps it')
        self.assertEqual(self.st.snap()['running'], [])

    def test_the_return_gives_back_exactly_the_state_before(self):
        self.st.take()
        self.gl_comes_back()
        for item in FULL:
            self.st.sh(ov_plan.gl_heal_cmd(item, {'full': True}, {})[1])
        rc, out, err = self.st.give()
        self.assertEqual((rc, ov_plan.full_left(out)), (0, []), err)
        self.assertEqual(self.st.snap(), self.before)  # rule order and places, uci values, cron files + line, link names, tor running
        self.assertEqual(self.st.records(), [])
        rc, out, _ = self.st.give()  # nothing recorded = nothing to do
        self.assertEqual((rc, ov_plan.full_left(out), self.st.snap()), (0, [], self.before))

    def test_a_gl_rule_that_appears_later_is_given_back_too(self):
        # F84-02: the owner switches GL's DNS protection on for the LAN while the mode runs: the healer takes it, the return gives it back
        # as GL had it (no enabled option, the rule in the kernel)
        self.st.take()
        db = self.st.uci()
        db['firewall']['lan_drop_leaked_dns'] = {'.type': 'rule', 'name': 'lan_drop_leaked_dns', 'target': 'DROP'}
        jdump(db, self.st.d / 'uci.json')
        lan = ['-p', 'udp', '-m', 'udp', '--dport', '53', '-m', 'comment', '--comment', '!fw3: lan_drop_leaked_dns', '-j', 'zone_wan_dest_DROP']
        z = self.st.ipt()['filter']['zone_wan_output']
        self.st.set_ipt('filter', 'zone_wan_output', z[:1] + [lan] + z[1:])
        self.assertEqual(self.st.read()['fwrule'], 2)
        rc, _, err = self.st.take(['fwrule'], strict=True)
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.st.uci()['firewall']['lan_drop_leaked_dns']['enabled'], '0')
        self.assertNotIn(lan, self.st.ipt()['filter']['zone_wan_output'])
        self.assertIn('lan_drop_leaked_dns -', self.st.record('fw-rules'))
        rc, out, err = self.st.give()
        self.assertEqual((rc, ov_plan.full_left(out)), (0, []), err)
        self.assertNotIn('enabled', self.st.uci()['firewall']['lan_drop_leaked_dns'])
        self.assertEqual(self.st.ipt()['filter']['zone_wan_output'], filter_table()['zone_wan_output'][:1] + [lan] +
                         filter_table()['zone_wan_output'][1:])

    def remote(self, enabled):
        st = self.st
        st.write(st.root / 'etc/init.d/tailscale', INIT, 0o755)
        os.symlink('../init.d/tailscale', str(st.root / 'etc/rc.d/S99tailscale'))
        (st.state / 'run.tailscale').touch()
        db = st.uci()
        db['tailscale'] = {'settings': {'.type': 'tailscale', 'enabled': enabled}}
        db['zerotier'] = {'gl': {'.type': 'zerotier', 'enabled': '0'}}
        jdump(db, st.d / 'uci.json')

    def test_a_remote_access_service_the_owner_has_on_is_left_running(self):
        # F84-03 (owner decision via the coordinator 26.11): Tailscale / ZeroTier are remote access, not the network's VPN: on in uci = kept
        self.remote('1')
        self.assertEqual(self.st.read()['kept'], ['tailscale'])
        rc, out, err = self.st.take()
        self.assertEqual(rc, 0, err)
        self.assertIn(['kept', 'tailscale'], ov_plan.full_summary(out))
        self.assertTrue(os.path.islink(str(self.st.root / 'etc/rc.d/S99tailscale')))
        self.assertIn('tailscale', self.st.snap()['running'])
        self.assertNotIn('tailscale', self.st.record('services'))
        self.assertFalse(os.path.islink(str(self.st.root / 'etc/rc.d/S90zerotier')), 'zerotier off in uci: its autostart goes')
        self.assertEqual(self.st.read(), facts(kept=['tailscale']))  # never a drift: the healer does not fight the owner's service

    def test_a_remote_access_service_off_in_uci_never_starts_by_itself(self):
        self.remote('0')
        rc, out, err = self.st.take()
        self.assertEqual(rc, 0, err)
        self.assertFalse(os.path.islink(str(self.st.root / 'etc/rc.d/S99tailscale')))
        self.assertNotIn('tailscale', self.st.snap()['running'])
        self.assertIn('link S99tailscale', self.st.record('services'))

    def test_gls_openvpn_service_is_stopped_by_procd_never_by_its_init(self):
        # F84-07: the init script of GL's openvpn is never asked to stop (no killall that could hit OUR openvpn processes)
        (self.st.state / 'run.openvpn').touch()
        rc, out, err = self.st.take(['services'])
        self.assertEqual(rc, 0, err)
        self.assertNotIn('init openvpn stop', self.st.log.read_text() if self.st.log.exists() else '')
        self.assertIn('init tor stop', self.st.log.read_text())
        self.assertEqual(self.st.snap()['running'], [])
        self.assertIn('stopped', dict(ov_plan.full_summary(out)))
        self.assertEqual(dict(ov_plan.full_summary(out))['stopped'], 'openvpn,tor')

    def test_fw4_firmware_says_not_checked(self):
        # F84-08: GL's hooks live in nft on fw4 - never «0 found»
        self.st.write(self.st.root / 'sbin/fw4', '', 0o755)
        got = self.st.read()
        self.assertEqual((got['hooks'], got['unread']), (None, ['hooks']))
        rc, out, _ = self.st.take(['hooks'])
        self.assertEqual(ov_plan.full_summary(out)[0], ['hooks', 'unread'])
        self.assertEqual(self.st.ipt()['mangle'], MANGLE)
        st = ov_plan.gl_take_state({'schema': 1, 'clients': [], 'links': [], 'up': [], 'full': True}, {'full': got})
        self.assertEqual(st['hooks'], '?')

    def test_a_running_firewall_reload_is_never_read_half_way(self):
        # F84-05: while GL's fw3 runs, the read is «unread» (no drift); the take waits for it (here: it ends after 2 s)
        self.st.write(self.st.bin / 'pgrep', '#!/bin/sh\n[ -e "$FW3_BUSY" ]\n', 0o755)
        busy = self.st.d / 'fw3.busy'
        busy.touch()
        rc, out, _ = self.st.sh(ov_plan.FULL_READ, FW3_BUSY=str(busy))
        self.assertEqual((rc, ov_plan.full_facts(out)), (0, None))
        p = subprocess.Popen(['sh', '-c', 'sleep 2; rm -f "%s"' % busy])
        try:
            rc, out, err = self.st.take(['hooks'], FW3_BUSY=str(busy))
        finally:
            p.wait()
        self.assertEqual((rc, ov_plan.full_summary(out)[0]), (0, ['hooks', 6]), err)

    def test_a_client_in_its_start_window_keeps_its_files(self):
        # Nano n86left X1: GL wrote the config of a client that is starting (not up yet, its dnsmasq not spawned): a fresh file, a client
        # with autostart, or the mode not «on» (a return to GL starting its clients) - never removed
        st = self.st
        st.write(st.root / 'var/etc/dnsmasq.conf.wgclient3', 'resolv-file=/tmp/resolv.conf.d/resolv.conf.wgclient3\n')
        st.write(st.root / 'tmp/resolv.conf.d/resolv.conf.wgclient3', 'x\n')  # fresh: inside the 5 min guard
        db = st.uci()
        db['network'] = {'wgclient2': {'.type': 'interface', 'proto': 'wgclient', 'auto': '1'},
                         'ovpnclient3': {'.type': 'interface', 'proto': 'ovpnclient', 'auto': '0'}}
        jdump(db, st.d / 'uci.json')
        rc, out, err = st.take(['leftovers'], strict=True)
        self.assertEqual(rc, 0, err)
        etc = sorted(os.listdir(str(st.root / 'var/etc')))
        self.assertIn('dnsmasq.conf.wgclient3', etc)  # fresh
        self.assertIn('dnsmasq.conf.wgclient2', etc)  # GL starts wgclient2 by itself (autostart 1)
        self.assertNotIn('dnsmasq.conf.ovpnclient3', etc)  # autostart 0, old, no process: stale
        self.assertIn('resolv.conf.wgclient3', st.leftovers())
        self.assertIn('resolv.conf.wgclient2', st.leftovers())

    def test_never_while_the_mode_is_not_on(self):
        for mode in ('enabling', 'restoring', 'off'):
            self.st.write(self.st.root / 'etc/homensai-ov/mode.json', '{"mode": "%s"}\n' % mode)
            self.assertEqual(self.st.read()['leftovers'], 0, mode)
            before = self.st.leftovers()
            rc, out, _ = self.st.take(['leftovers'], strict=True)
            self.assertEqual((rc, self.st.leftovers()), (0, before), mode)
        self.assertNotIn('leftovers', ov_plan.FULL_TAKE)  # the hand-off / the rollback never take them

    def test_a_dnsmasq_started_meanwhile_keeps_its_config(self):
        # Nano n86left X4: «a running dnsmasq names it» is checked again for each file right before it goes
        st = self.st
        st.write(st.root / 'proc/4250/cmdline', 'dnsmasq\0-C\0/var/etc/dnsmasq.conf.ovpnclient3\0')
        rc, out, err = st.take(['leftovers'], strict=True, PIDOF_MORE='4250')
        self.assertEqual(rc, 0, err)
        self.assertIn('dnsmasq.conf.ovpnclient3', os.listdir(str(st.root / 'var/etc')))
        self.assertIn('dnsmasq.d.ovpnclient3', st.leftovers())
        lib = ov_plan.FULL_LIB
        i = lib.index('left_off() {')
        self.assertLess(lib.index('left_ok "$p" || continue', i), lib.index('rm -rf "$p"', i))

    def test_the_cron_marker_comes_first_and_a_cut_record_is_still_given_back(self):
        # Nano n84 X2: the marker is written BEFORE GL's file moves (a power cut between them never leaves a record without it); a record
        # cut by an older build (the moved file, no marker) is still given back by the presence of the moved file
        lib = ov_plan.FULL_LIB
        i = lib.index('cron_off() {')
        self.assertLess(lib.index('touch "$d/.taken"', i), lib.index('mv "$p" "$d/tmp.$m"', i))
        # a12-107: the take never names GL's flash folder; the read reports only the RAM copy and the line
        self.assertNotIn('$CE', lib[i:lib.index('cron_on() {')])
        self.assertNotIn('$CE', ov_plan.FULL_READ[len(lib):])
        g = self.st.root / ov_plan.GL_FULL_DIR.lstrip('/') / 'cron'
        src = self.st.root / 'etc/gl_crontabs/crontabs.d/aw_arp_scan'
        g.mkdir(parents=True)
        os.rename(str(src), str(g / 'etc.aw_arp_scan'))
        rc, out, err = self.st.give()
        self.assertEqual(rc, 0, err)
        self.assertEqual((src.read_text(), g.exists()), (ARP, False))

    def test_the_return_never_doubles_what_gl_rebuilt_and_skips_a_chain_gl_has_not_made(self):
        self.st.take()
        # GL's vpn-client start (rtp2.sh -C || -A) hooked PREROUTING itself; POST_ROUTE_POLICY is not there (a boot with the mode on)
        m = self.st.ipt()['mangle']
        self.st.set_ipt('mangle', 'PREROUTING', m['PREROUTING'] + [['-j', 'VPN_PREROUTING_HOOK']])
        st = self.st.ipt()
        del st['mangle']['POST_ROUTE_POLICY']
        jdump(st, self.st.state / 'iptables.json')
        rc, out, err = self.st.give()
        self.assertEqual((rc, ov_plan.full_left(out)), (0, []), err)
        m = self.st.ipt()['mangle']
        self.assertEqual(m['PREROUTING'], MANGLE['PREROUTING'])
        self.assertEqual(m['OUTPUT'], MANGLE['OUTPUT'])
        self.assertEqual(m['POSTROUTING'], MANGLE['POSTROUTING'][1:])  # the skipped jump does not shift the next one

    def test_a_piece_that_does_not_go_fails_only_the_healer(self):
        rc, out, _ = self.st.take(['hooks'], strict=False, IPT_FAIL_D='1')
        self.assertEqual(rc, 0)
        rc, out, _ = self.st.take(['hooks'], strict=True, IPT_FAIL_D='1')
        self.assertEqual(rc, 1)
        self.assertEqual(self.st.read()['hooks'], 6)

    def test_a_record_that_cannot_be_given_back_stays(self):
        self.st.take()
        rc, out, _ = self.st.sh(ov_plan.full_on_text(), UCI_FAIL_COMMIT='1')
        self.assertEqual(rc, 0)  # the return to GL never fails on the family
        self.assertEqual(ov_plan.full_left(out), ['fw-rules'])
        self.assertEqual(ov_plan.gl_diff({'schema': 1, 'clients': [], 'links': [], 'up': [], 'full': True},
                                         {'auto': {}, 'links': [], 'full_records': self.st.records()}), ['fwrule'])

    def test_every_text_is_posix_and_has_no_bashism(self):
        for text in (ov_plan.full_off_text(FULL, True), ov_plan.full_on_text(), ov_plan.FULL_READ):
            r = subprocess.run(['sh', '-n'], input=text, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn('[[', text)
            self.assertNotIn('local ', text)


class ThePlan(unittest.TestCase):
    B = {'schema': 1, 'clients': [], 'links': [], 'up': [], 'hotplug': True, 'rtp': {'enabled': '1', 'booted': True}, 'rules': []}

    def test_the_copy_says_full_only_when_the_family_is_taken(self):
        self.assertIs(ov_plan.gl_backup([], [], [], full=True)['full'], True)
        self.assertNotIn('full', ov_plan.gl_backup([], [], []))

    def test_a_copy_without_the_family_never_drifts_on_it(self):
        f = {'full': facts(hooks=3)}
        self.assertEqual(ov_plan.gl_drift(self.B, f), [])
        self.assertEqual(ov_plan.gl_drift(dict(self.B, full=True), f), ['hooks'])
        self.assertEqual(ov_plan.gl_drift(dict(self.B, full=True), {'full': None}), [])  # unread = never a drift
        self.assertEqual(ov_plan.gl_drift(dict(self.B, full=True), {'full': facts(hooks=None)}), [])  # fw4: not read, not a drift

    def test_taken_state_and_diff(self):
        b = dict(self.B, full=True)
        self.assertEqual(ov_plan.gl_taken(b)[-5:], FULL)
        self.assertNotIn('hooks', ov_plan.gl_taken(self.B))
        st = ov_plan.gl_take_state(b, {'full': facts(cron=1)})
        self.assertEqual([st[i] for i in FULL], ['off', 'off', 'gl', 'off', 'off'])
        self.assertEqual([ov_plan.gl_take_state(b, {'full': None})[i] for i in FULL], ['?'] * 5)
        self.assertNotIn('hooks', ov_plan.gl_take_state(b, {}))  # not read: not shown
        f = {'hotplug': True, 'rp': '1', 'booted': True, 'rules_on': [], 'links': [], 'auto': {}, 'full_records': ['ipt-fw', 'services']}
        self.assertEqual(ov_plan.gl_diff(b, f), ['fwrule', 'services'])
        self.assertEqual(ov_plan.gl_diff(self.B, f), [])

    def test_the_cheap_items_are_taken_at_every_check(self):
        for i in ('hooks', 'fwrule', 'cron', 'leftovers'):
            self.assertEqual(ov_plan.gl_heal_wait(5, 60, None, i), 60, i)
        self.assertEqual(ov_plan.gl_heal_wait(1, 60, None, 'services'), 120)
        self.assertEqual(ov_plan.gl_heal_wait(1, 60, None, 'rtp'), 120)

    def test_one_family_command_per_tick(self):
        self.assertEqual(ov_plan.gl_heal_batch(FULL), ['services'])
        self.assertEqual(ov_plan.gl_heal_batch(['cron', 'hooks', 'leftovers', 'fwrule']), ['hooks', 'fwrule', 'cron', 'leftovers'])
        self.assertEqual(ov_plan.gl_heal_batch(['services', 'cron']), ['services'])
        self.assertEqual(ov_plan.gl_heal_batch(['services']), ['services'])
        self.assertEqual(ov_plan.gl_heal_batch([]), [])
        self.assertLessEqual(ov_plan.FULL_READ_TIMEOUT + ov_plan.FULL_ITEM_TIMEOUT, 45)  # the watchdog: 90 s, two passes

    def test_the_healer_commands(self):
        for i in FULL:
            self.assertEqual(ov_plan.gl_heal_cmd(i, self.B, {}), (['sh', '-s'], ov_plan.full_off_text([i], True)))
        self.assertTrue(ov_plan.full_off_text(['cron'], True).startswith('items="cron"\nstrict=1\n'))
        self.assertTrue(ov_plan.full_off_text(['services', 'hooks', 'bogus'], False).startswith('items="hooks services"\nstrict=0\n'))
        for argv in ov_plan.gl_heal_steps(list(ov_plan.TAKE_ITEMS)):
            for a in argv:
                self.assertFalse("'" in a or '\n' in a, a)

    def test_the_answers(self):
        self.assertIsNone(ov_plan.full_facts('H x\n'))
        self.assertIsNone(ov_plan.full_facts('busy\n'))
        self.assertEqual(ov_plan.full_facts('H a\nF b\nU c\nC d\nL e\nR f\nX g\nZ h\nK tailscale\nK bogus\nE\n'),
                         facts(hooks=1, fwrule=2, cron=1, services=2, leftovers=1, kept=['tailscale']))
        self.assertEqual(ov_plan.full_facts('N hooks\nE\n'), facts(hooks=None))
        self.assertIsNone(ov_plan.full_summary('junk'))
        self.assertEqual(ov_plan.full_left('left=-\n'), [])
        self.assertEqual(ov_plan.full_left('x\nleft=ipt-fw,cron/.taken\n'), ['ipt-fw', 'cron/.taken'])
        self.assertIsNone(ov_plan.full_left(''))

    def test_the_adguard_port_is_denied_with_the_module_dns(self):
        # F84-12: after a GL firewall reload the LAN's :53 goes to AdGuard Home (3053), which asks through the WAN: denied like :53
        on = ov_plan.nft_text(['ovw1'], [], dns=5358).split('\n')
        for proto in ('udp', 'tcp'):
            self.assertIn('add rule inet homensai_ov input iifname != "lo" %s dport 3053 counter drop comment "hv_ov_dns_adg"' % proto, on)
        off = ov_plan.nft_text(['ovw1'], [], dns=None)
        self.assertNotIn('3053', off)  # the owner keeps GL's DNS: AdGuard is GL's DNS then
        direct = ov_plan.nft_text(['ovw1'], [], dns=5358, direct=['br-guest']).split('\n')
        self.assertIn('add rule inet homensai_ov input iifname != { "lo", "br-guest" } udp dport 3053 counter drop comment "hv_ov_dns_adg"',
                      direct)


# ------------------------------------------------------------------------------------------------------------------ the App wiring
B_OLD = {'schema': 1, 'clients': [], 'links': [], 'up': [], 'hotplug': True, 'rtp': {'enabled': '1', 'booted': True}, 'rules': []}  # -83
READ_BACK = 'H iptables nat 1 -A OUTPUT -p tcp -j policy_output\nL S50tor\nE\n'
SUMMARY = 'hooks=6 fwrule=4 cron=3 links=K10openvpn,S90openvpn stopped=tor kept=- leftovers=4\n'


def app_case(d, op, backup=B_OLD, records=(), rtp2=True, setting='on', give_left='-', read=READ_BACK, summary=SUMMARY, fam_rc=0,
             rounds=1, clocks=(1000,), takeover=None, read_s=None):
    conf, ram, root = os.path.join(d, 'c'), os.path.join(d, 'r'), os.path.join(d, 'root')
    for x in (conf, ram, root + '/etc/rc.d', root + ov_plan.GL_FULL_DIR + '/cron', root + '/usr/bin'):
        os.makedirs(x, exist_ok=True)
    if rtp2:
        open(root + ov_plan.GL_RTP, 'w').close()
    for n in records:
        open(root + ov_plan.GL_FULL_DIR + '/' + n, 'w').close()
    with open(os.path.join(conf, 'gl-backup.json'), 'w') as f:
        json.dump(backup, f)
    with open(os.path.join(conf, 'mode.json'), 'w') as f:
        json.dump({'mode': 'on'}, f)
    with open(os.path.join(conf, 'settings.json'), 'w') as f:
        json.dump({'gl_takeover': setting}, f)
    if takeover is not None:
        with open(os.path.join(ram, 'gl-takeover.json'), 'w') as f:
            json.dump(takeover, f)
    return {'op': op, 'conf': conf, 'ram': ram, 'root': root, 'backup': backup, 'read': read, 'summary': summary, 'give_left': give_left,
            'fam_rc': fam_rc, 'rounds': rounds, 'clocks': list(clocks), 'read_s': list(read_s or [0] * rounds)}


def py_app(case):
    lines, calls = [], []
    app = ov_main.App(case['conf'], case['ram'], out=lines.append)
    app.root = case['root']
    app._daemon = True
    app.heartbeat = lambda ready=False: calls.append(['BEAT', ready is True])
    tick = {'t': 1000, 'k': 0}  # a12-93: the clock of the round; the family read takes read_s[k] s of it

    def run(argv, stdin=None, *a, **k):
        if argv[:3] in (['uci', '-q', 'get'], ['uci', '-q', 'show']) or argv[:1] == ['ls']:
            return 1, '', ''
        calls.append([argv, stdin, k.get('timeout')])
        if argv == ['sh', '-s'] and stdin == ov_plan.FULL_READ:
            tick['t'] += case['read_s'][tick['k']]
            return 0, case['read'], ''
        if argv == ['sh', '-s'] and stdin and stdin.startswith('items="hooks fwrule cron services"\nstrict=0'):
            return 0, case['summary'], ''
        if argv == ['sh', '-s'] and stdin == ov_plan.full_on_text():
            if case['give_left'] == '-':
                for n in ov_plan.FULL_RECORD_NAMES:
                    p = case['root'] + ov_plan.GL_FULL_DIR + '/' + n
                    if os.path.exists(p):
                        os.remove(p)
            return 0, 'left=%s\n' % case['give_left'], ''
        if argv == ['sh', '-s'] and stdin and stdin.startswith('items="') and '\nstrict=1\n' in stdin:
            return case['fam_rc'], '', ''
        return 0, '', ''
    app.ctx.run = run
    out = {}
    if case['op'] in ('heal', 'watch'):
        out['rounds'] = []
        app.ctx.clock = lambda: tick['t']
        for k in range(case['rounds']):
            tick['t'], tick['k'] = case['clocks'][k], k
            n0 = len(lines)
            del calls[:]
            drift = app.gl_heal() if case['op'] == 'heal' else app.gl_watch()
            if case['op'] == 'watch':
                calls[:] = [c for c in calls if c[0] == 'BEAT' or c[0][:2] == ['sh', '-s']]  # the healer's own commands (gl_watch: ps too)
            out['rounds'].append({'drift': drift, 'said': lines[n0:],
                                  'cmds': [c if c[0] == 'BEAT' else [c[0], ov_plan.FULL_READ == c[1] and 'READ' or (c[1] or '')[:40], c[2]]
                                           for c in calls]})
    elif case['op'] == 'take':
        app.ctx.clock = lambda: 1000
        app.gl_full_take('enable')
    elif case['op'] == 'give':
        app.ctx.clock = lambda: 1000
        app._restore_done(case['backup'] if case['backup'].get('full') else app._full(case['backup']), {'phase': 'COMMITTED'}, 'owner')
    elif case['op'] == 'full':
        out['full'] = [app._full(case['backup'], True).get('full'), app._full(case['backup']).get('full')]
    elif case['op'] == 'status':
        app.ctx.clock = lambda: 1000
        app.cmd_status()
        out['gl_takeover'] = json.loads(lines[-1])['gl_takeover']
        lines[:] = []
    out['said'] = lines
    try:
        with open(os.path.join(case['ram'], 'gl-takeover.json')) as f:
            out['takeover'] = json.load(f)
    except OSError:
        out['takeover'] = None
    return out


def lua_app(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_glfull84.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
    if r.returncode != 0:
        raise AssertionError(r.stderr[-1500:])
    return json.loads(r.stdout)


def lists(v):
    """cjson writes an empty list as {}: both twins compared with every empty container as [], a null field as absent."""
    if isinstance(v, dict):
        return dict((k, lists(x)) for k, x in v.items() if x is not None) if v else []
    if isinstance(v, (list, tuple)):
        return [lists(x) for x in v]
    return v


class TheApp(unittest.TestCase):
    def both(self, op, **kw):
        outs = []
        for twin in ('py', 'lua'):
            if twin == 'lua' and not LUA:
                continue
            with tempfile.TemporaryDirectory() as d:
                case = app_case(d, op, **kw)
                outs.append(py_app(case) if twin == 'py' else lua_app(case))
        if len(outs) == 2:
            self.assertEqual(lists(outs[1]), lists(outs[0]), 'the Lua twin answers like Python')
        return lists(outs[0])

    def test_the_healer_is_bounded_inside_the_tick_and_beats(self):
        # F84-01: the read <= 15 s, ONE family command per tick <= 20 s, a heartbeat after each; the hook waits for the next tick
        got = self.both('heal', rounds=2, clocks=(1000, 1060))
        r1, r2 = got['rounds']
        self.assertEqual(r1['drift'], ['hooks', 'services'])
        self.assertEqual(r1['cmds'], [[['sh', '-s'], 'READ', ov_plan.FULL_READ_TIMEOUT], ['BEAT', False],
                                      [['sh', '-s'], ov_plan.full_off_text(['services'], True)[:40], ov_plan.FULL_ITEM_TIMEOUT], ['BEAT', False]])
        self.assertEqual(r1['said'], ['VPN-OWN-157 item=services ok=true'])
        self.assertEqual(r2['cmds'][2], [['sh', '-s'], ov_plan.full_off_text(['hooks'], True)[:40], ov_plan.FULL_ITEM_TIMEOUT])
        self.assertEqual(r2['said'], ['VPN-OWN-157 item=hooks ok=true'])
        self.assertEqual(got['takeover']['next'], {'services': 1120, 'hooks': 1120})
        self.assertEqual(got['takeover']['family'], lists(facts(hooks=1, services=1)))

    def test_a_hook_gl_brought_back_is_taken_at_the_next_check_also_after_a_slow_read(self):
        # a12-93 (stand -91 reboot 27.11 09:37 / power cut 09:43: VPN-OWN-157 item=hooks at 35 s, then only at 150 s; GL's empty
        # policy_output stayed hooked from <53 s to >116 s): the pause counted from the END of the family read (5 s at the boot) - the next
        # check 60 s later read faster (1 s), found the hook «not due» and left it one more period. The pause counts from the check's start.
        hook = 'H iptables nat 1 -A OUTPUT -p tcp -j policy_output\nE\n'
        got = self.both('watch', read=hook, rounds=3, clocks=(1000, 1060, 1120), read_s=(5, 1, 0.25))
        for k, r in enumerate(got['rounds']):
            self.assertEqual(r['said'], ['VPN-OWN-157 item=hooks ok=true'], k)
            self.assertEqual([c[1] for c in r['cmds'] if c[0] != 'BEAT'], ['READ', ov_plan.full_off_text(['hooks'], True)[:40]], k)
        self.assertEqual(got['takeover']['next'], {'hooks': 1180})
        self.assertEqual(got['takeover']['healed'], {'hooks': 3})
        # the healer called alone (no watch time) counts from its own start too
        got = self.both('heal', read=hook, rounds=2, clocks=(1000, 1060), read_s=(5, 1))
        self.assertEqual([r['said'] for r in got['rounds']], [['VPN-OWN-157 item=hooks ok=true']] * 2)
        # a back-off item is still held back for its whole pause (services: 120 s after the first taking)
        got = self.both('heal', read='L S50tor\nE\n', rounds=3, clocks=(1000, 1060, 1120), read_s=(5, 1, 1))
        self.assertEqual([r['said'] for r in got['rounds']], [['VPN-OWN-157 item=services ok=true'], [], ['VPN-OWN-157 item=services ok=true']])

    def test_a_family_piece_that_keeps_failing_is_backed_off(self):
        # F84-04: no retry every minute (each one a flash write): 120 s, then 240 s
        got = self.both('heal', read='H x\nE\n', fam_rc=1, rounds=3, clocks=(1000, 1060, 1130))
        r1, r2, r3 = got['rounds']
        self.assertEqual(r1['said'], ['VPN-OWN-157 item=hooks ok=false'])
        self.assertEqual([c for c in r2['cmds'] if c[0] != 'BEAT' and c[1] != 'READ'], [])  # 60 s later: held back
        self.assertEqual(len([c for c in r3['cmds'] if c[0] != 'BEAT' and c[1] != 'READ']), 1)  # 130 s: tried again, said once
        self.assertEqual(r3['said'], [])
        self.assertEqual((got['takeover']['fails'], got['takeover']['next']), ({'hooks': 2}, {'hooks': 1370}))

    def test_without_gls_vpn_machinery_or_with_the_setting_off_nothing_is_read(self):
        for kw in ({'rtp2': False}, {'setting': 'off'}):
            r = self.both('heal', **kw)['rounds'][0]
            self.assertEqual((r['drift'], r['cmds']), ([], []), kw)

    def test_a_kept_remote_access_service_and_fw4_are_said_once(self):
        # F84-03 / F84-08: VPN-OWN-282 / 283 when they change, never every minute
        got = self.both('heal', read='K tailscale\nN hooks\nE\n', rounds=2, clocks=(1000, 1060))
        self.assertEqual(got['rounds'][0]['said'], ['VPN-OWN-282 kept=tailscale', 'VPN-OWN-283 items=hooks why=fw4'])
        self.assertEqual(got['rounds'][1]['said'], [])
        self.assertEqual(got['rounds'][0]['drift'], [])

    def test_the_hand_off_says_what_it_took(self):
        got = self.both('take')
        self.assertEqual(got['said'], ['VPN-OWN-280 why=enable ok=true hooks=6 fwrule=4 cron=3 links=K10openvpn,S90openvpn stopped=tor '
                                       'kept=- leftovers=4'])
        got = self.both('take', summary='hooks=unread fwrule=0 cron=0 links=- stopped=- kept=zerotier leftovers=0\n')
        self.assertEqual(got['said'][1:], ['VPN-OWN-282 kept=zerotier', 'VPN-OWN-283 items=hooks why=fw4'])
        self.assertEqual(self.both('take', rtp2=False)['said'], [])

    def test_the_status_shows_the_family_also_for_a_copy_of_an_older_build(self):
        # F84-06: the -83 copy on the stand has no 'full': the page shows the five items from the healer's last read
        got = self.both('status', takeover={'healed': {}, 'failed': [], 'next': {}, 'family': facts(cron=1)})['gl_takeover']
        self.assertEqual(got['taken'][-5:], FULL)
        self.assertEqual([got['state'][i] for i in FULL], ['off', 'off', 'gl', 'off', 'off'])
        got = self.both('status', rtp2=False, takeover={'healed': {}, 'failed': [], 'next': {}})['gl_takeover']
        self.assertNotIn('hooks', got['taken'])

    def test_the_return_gives_the_records_back_then_checks(self):
        got = self.both('give', records=('ipt-hooks', 'services'))
        self.assertEqual(got['said'][0], 'VPN-OWN-281 reason=owner ok=true left=-')
        self.assertFalse([x for x in got['said'] if x.startswith('VPN-OWN-158') and ('hooks' in x or 'services' in x)], got['said'])
        got = self.both('give', records=('ipt-hooks', 'services'), give_left='services')
        self.assertEqual(got['said'][0], 'VPN-OWN-281 reason=owner ok=false left=services')
        self.assertTrue([x for x in got['said'] if x.startswith('VPN-OWN-158') and 'hooks,services' in x], got['said'])
        self.assertEqual([x for x in self.both('give')['said'] if x.startswith('VPN-OWN-281')], [])  # no record = nothing to give

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_the_plan_twins_answer_alike(self):
        bf = dict(B_OLD, full=True)
        fx = {'hotplug': True, 'rp': '0', 'booted': False, 'rules_on': [], 'links': [], 'auto': {},
              'full': facts(hooks=2, services=1), 'full_records': ['cron/.taken']}
        with tempfile.TemporaryDirectory() as d:
            case = dict(app_case(d, 'pure'), b_full=bf, facts=fx)
            got = lua_app(case)
        want = {'texts': [ov_plan.full_off_text(FULL, False), ov_plan.full_off_text(['cron'], True), ov_plan.full_on_text(), ov_plan.FULL_READ],
                'drift': ov_plan.gl_drift(bf, fx), 'state': ov_plan.gl_take_state(bf, fx), 'diff': ov_plan.gl_diff(bf, fx),
                'taken': ov_plan.gl_taken(bf), 'facts': ov_plan.full_facts(READ_BACK), 'facts4': ov_plan.full_facts('N hooks\nK zerotier\nE\n'),
                'summary': ov_plan.full_summary(SUMMARY), 'summary4': ov_plan.full_summary('hooks=unread fwrule=0 cron=0 links=- stopped=- kept=- leftovers=0'),
                'left': ov_plan.full_left('left=ipt-fw,services'), 'waits': [ov_plan.gl_heal_wait(2, 60, None, i) for i in ov_plan.TAKE_ITEMS],
                'heal': [list(ov_plan.gl_heal_cmd(i, bf, {})) for i in FULL], 'batch': ov_plan.gl_heal_batch(['services', 'cron', 'hooks']),
                'nft': ov_plan.nft_text(['ovw1'], [], dns=5358)}
        self.assertEqual(want['drift'], ['hotplug', 'hooks', 'services'])
        self.assertEqual(want['diff'], ['rtp', 'marker', 'cron'])  # the policy back with GL (rp 0 here) + the cron record left
        for k in ('said', 'takeover'):
            got.pop(k, None)
        self.assertEqual(lists(got), lists(json.loads(json.dumps(want))))

    def test_the_copy_as_used(self):
        self.assertEqual(self.both('full')['full'], [True, None])
        self.assertEqual(self.both('full', setting='off')['full'], [None, None])
        self.assertEqual(self.both('full', setting='off', records=('services',))['full'], [True, True])


if __name__ == '__main__':
    unittest.main()
