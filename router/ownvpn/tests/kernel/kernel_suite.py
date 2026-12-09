#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Ф1: the REAL-KERNEL suite (WireGuard + nftables + ip of the container's kernel, netns lab of
lab_net.sh). Drives one twin through its command line exactly like the boot service / watchdog / owner would:
  python3 kernel_suite.py --impl py|lua --out /lab/out/<impl>.json [--only name,name]
Every scenario records measured facts (100 ms LAN probe gaps, ISP leak counters, ifindex, steps) and checks; a failed
check is recorded and the suite goes on (evidence is kept, never overwritten: one JSON per run).
Run it with router/ownvpn/tests/kernel/run_kernel.sh (Docker: --network none, NET_ADMIN only in the container's netns)."""
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))  # router/ownvpn
LAB = '/lab'
CONF, RAM = LAB + '/conf', LAB + '/ram'
PROBE_LOG = LAB + '/probe.log'
KEYS = LAB + '/keys'
SERVERS = {'sa1': '10.1.0.2', 'sa3': '10.3.0.2', 'sb1': '10.2.0.2', 'sd1': '10.4.0.2', 'se1': '10.5.0.2',
           'snl1': '10.11.0.2', 'snl2': '10.12.0.2', 'sfr1': '10.13.0.2'}  # Ф3: the lane's servers (nl, nl, fr)
LANE_LOG = LAB + '/lane_probe.log'
UPSTREAM_LOG = LAB + '/upstream.log'
LANE_LIST = '/etc/homensai-lab/video.list'
F3_SETTINGS = {'lanes': {'video': {'probe_targets': ['203.0.113.10'], 'dns_servers': ['198.51.100.53'],
                                   'return_after': 8, 'other_country': True}},
               'lane_ttl_min': 2, 'lane_ttl_grace': 3, 'wan_tcp': ['198.51.100.2:8443'],
               # stage A: the Ф3 scenarios check the lane failover order at lab speed - the storm guard / key-account
               # check / jitter have their own stage A scenarios
               'attempts_per_min': 99, 'check_after': 99, 'jitter': 0}
DNS_LOG = LAB + '/dns.log'
DNS_TARGET = '9.9.9.9:53'  # ANY resolver address: the module redirects every LAN DNS query to its own instance (N2)
API_LOG = LAB + '/api.log'
BASE_SETTINGS = {'probe_targets': ['198.51.100.1'], 'wan_targets': ['198.51.100.2'], 'block_steps': [20, 40, 100],
                 'handshake_wait': 6, 'wan_wait': 5, 'tick': 1.0, 'dns': 'tunnel', 'dns_servers': ['198.51.100.53'],
                 'proof_url': 'http://198.51.100.1:8088/v1/servers', 'return_after': 8, 'hold': 3, 'restart_wait': 3,
                 # stage A: the lab clock is synchronised (the router uses the NTP hotplug flag file); the account
                 # guards are tuned per scenario
                 'clock': 'trusted',
                 # a12-82 (documented lab override, owner 26.11): the product's OpenVPN login gap (120 s) and unclean pause (60 s, never below
                 # the gap) protect a REAL provider account; the lab's OpenVPN server is local and its scenarios walk up to 10 hosts with a dead
                 # tunnel each (every end unclean) - so the lab sets them short through the product's own settings (ovpn.login_gap /
                 # ovpn.unclean_pause): the rules stay active and their code runs, only the lab waits 1 s (one tick). With 5 s the walk
                 # scenarios (m73-owner-walk, indep-gl-off-owner-walk) saw both members dead for those seconds after every host and the
                 # pair's next round met the storm guard (VPN-OWN-098 all_dead=true, no tunnel; the same pre-existing flake as the a80 runs,
                 # only more often). The real defaults are covered by tests/test_ov_logins.py and test_ov_ovacct.py
                 'ovpn': {'login_gap': 1, 'unclean_pause': 1},
                 # owner 23.11 golden rule: the scenarios below test the MECHANICS of the pair (emergency switch, return, lane
                 # repair) in the old order; the rule itself (servers of the own channel first) has its own scenario
                 # `golden-rule-servers-first`, which sets server_first='on'
                 'server_first': 'off', 'warm': 'off',
                 # a12-82 (owner decision 14, setting hold_gl - product default ON): the lab's GL clients never get a VPN answer, so a held
                 # return would keep every later scenario's mode 'restoring'; the mechanics scenarios return as before, the hold is run by
                 # bridge-ovpn-walk's last return (hold_gl on, lab_hold_end) and the unit tests (test_ov_a82m HoldUntilGlVpn)
                 'hold_gl': False,
                 # owner 23.11: the module default is now the product policy (no return on its own); these mechanics scenarios test the
                 # return itself, so they ask for it explicitly
                 'return_primary': 'always',
                 # owner 23.11: the module follows the product Settings; the lab sets its exact values itself
                 'follow_product': False,
                 # stage Б: the owner enabled «Full VPN control» and confirmed the current warning (ov_mode)
                 'full_control': True, 'full_control_consent': 1,
                 # owner 25.11 the bridge (product default ON): the classic scenarios check the CORE RULE in its strict form (every
                 # server of the protocol, then the other protocol: VPN-OWN-159 before 034), so the bridge is OFF explicitly here;
                 # the bridge itself has its own scenarios (`bridge-walk-wg`, `bridge-ovpn-walk`) with bridge='on'
                 'bridge': 'off'}

# a12-80 kernel fix: the product's own constants (never a copy of a number that the product may change)
sys.path.insert(0, os.path.join(ROOT, '..', 'files', 'usr', 'lib', 'homensai-ov', 'py'))
import ov_plan as P_PLAN  # noqa: E402
import ov_stops as P_STOPS  # noqa: E402
# the bridge must carry the LAN within the dead verdict of the walked tunnel (fails_needed probes, each up to probe_timeout_max
# after a tick of the lab's BASE_SETTINGS) + one converge of the switch (5 s)
BRIDGE_START_MAX = P_STOPS.val('fails_needed') * (BASE_SETTINGS['tick'] + P_STOPS.val('probe_timeout_max')) + 5
OVPN_ACCOUNT_FILES = ('ovpn-logins.json', 'ovpn-acct.json')  # the account's login pace / login pause (ov_main, kept on flash)

IMPL = 'py'
EVENTS = 'failed'  # --events all: every scenario keeps its module events (+ daemon start/stop snapshots); default: only a failed one
# a72c: the profile «GL 21.02» = what the stock GL 4.11.0 / OpenWrt 21.02 firmware (MT3000, stage V of 23.11) shows the module:
# no /dev/stdin, nftables-nojson (`nft -j` fails), nft with NO nat chains and NO fib (only filter / route / mark / sets / @th / maxseg),
# iptables-legacy with the nat table (the module must choose the iptables backend), `uci show` with anonymous sections (@rule[n]),
# WireGuard end_points stored by NAME (resolved through the lab DNS), the product's Auto asked through `ubus call homensai-vpn auto_live`.
PROFILE = None
GL21 = LAB + '/gl21'
GL21_ORDER = ['gate-refuses', 'gl21-environment', 'enable', 'ipv6-blocked', 'server-change-same-key', 'server-change-other-key',
              'server-dead-rollback', 'pair-switch', 'dns-through-tunnels', 'walk-ten-servers', 'bridge-walk-wg', 'a-raw-chain-proto-foreign', 'lanes-enable',
              'lane-dns-ttl', 'gl21-nat-path', 'gl21-forward-and-dns', 'gl21-daemon-restart-keeps-tunnels', 'gl-takeover-heals', 'gl21-firewall-reload-heals', 'a82-dns-deny-and-rules', 'a85-dns-foreign-redirect', 'a82-guest-blocked', 'lanes-off', 'gl21-rollback-clean',
              'restore-slow-gl-tunnel',
              'f6-ovpn-scenario-b', 'bridge-ovpn-walk', 'm72-walk-ten-ovpn-return',  # a12-72e Ф6 + merge: last (they re-import with the GL OpenVPN client)
              'm73-owner-walk',  # a12-73: the owner's 10 WG + 10 OpenVPN scenario through ov_stops (settings per --stops)
              # a12-73: the same two with GL 4.11's openvpn (no management interface) + the WG walk while OpenVPN is broken
              'n73-ovpn-nomgmt-scenario-b', 'n73-walk-ten-ovpn-nomgmt', 'n73-walk-ten-ovpn-broken',
              'indep-gl-off-owner-walk', 'indep-return-restores-gl']  # -73 indep: GL's VPN off / deleted; the exact return
RESULTS = {'impl': None, 'scenarios': [], 'durations': [], 'started': time.strftime('%Y-%m-%dT%H:%M:%S')}
CUR = None


# ----------------------------------------------------------------------------------------------------------------------
def sh(argv, ns=None, stdin=None, env=None, timeout=60):
    full = (['ip', 'netns', 'exec', ns] if ns else []) + argv
    e = dict(os.environ)
    if env:
        e.update(env)
    try:
        r = subprocess.run(full, input=(stdin or '').encode(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           env=e, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, '', 'timeout'
    return r.returncode, r.stdout.decode(errors='replace'), r.stderr.decode(errors='replace')


def ov_argv(*args):
    if IMPL == 'py':
        base = ['python3', ROOT + '/../files/usr/lib/homensai-ov/py/ov_main.py']
    else:
        base = ['lua5.1', ROOT + '/../files/usr/lib/homensai-ov/lua/ov_main.lua']
    if PROFILE == 'gl21':  # every process of the module (commands, daemon, watchdog) runs in the firmware-like view
        base = ['sh', GL21 + '/wrap.sh'] + base
    return base + ['--conf', CONF, '--ram', RAM] + list(args)


IMPORT_DNS = 0  # a72c B3: ISP-side DNS packets of the module's own `import` (it resolves GL's end_point names through the WAN)


def ov(*args, env=None, timeout=180):
    global IMPORT_DNS
    before = leak_raw() if args[:1] == ('import',) else None
    rc, out, err = sh(ov_argv(*args), ns='r', env=env, timeout=timeout)
    if before is not None:  # a lookup BEFORE the mode is on is not a leak of the mode: it is subtracted, and reported
        IMPORT_DNS += max(0, leak_raw() - before)
        note('import DNS lookups seen by the ISP side', packets=IMPORT_DNS)
    note('ov ' + ' '.join(args), rc=rc, out=out.strip()[-600:], err=err.strip()[-400:])
    return rc, out, err


def status():
    rc, out, _ = sh(ov_argv('status'), ns='r')
    try:
        return json.loads(out.strip().split('\n')[-1])
    except (ValueError, IndexError):
        return {}


def kern():
    """What the kernel of the router netns has now (independent of the module's own reader)."""
    links = {}
    rc, out, _ = sh(['ip', '-j', 'link', 'show'], ns='r')
    for x in json.loads(out or '[]'):
        if x['ifname'].startswith('ovw'):
            links[x['ifname']] = x['ifindex']
    peers = []
    rc, out, _ = sh(['wg', 'show', 'all', 'dump'], ns='r')
    for line in out.split('\n'):
        f = line.split('\t')
        if len(f) == 9:
            peers.append({'dev': f[0], 'endpoint': f[3], 'allowed': f[4], 'hs': int(f[5])})
    rc, out, _ = sh(['ip', '-j', '-4', 'route', 'show', 'table', '5201'], ns='r')
    try:  # iproute2 5.9 prints a broken '[' for an empty/missing table
        routes = sorted((x.get('type', 'unicast'), x.get('dev')) for x in json.loads(out or '[]'))
    except ValueError:
        routes = []
    rc, out, _ = sh(['ip', '-j', '-4', 'rule', 'show'], ns='r')
    rules = sorted(x['priority'] for x in json.loads(out or '[]') if 5200 <= x['priority'] <= 5299)
    rc, out, _ = sh(['nft', 'list', 'table', 'inet', 'homensai_ov'], ns='r')
    return {'links': links, 'peers': sorted(peers, key=lambda p: (p['dev'], p['endpoint'])), 'routes': routes,
            'rules': rules, 'nft': rc == 0 and 'hv_ov_leak' in out}


def carrier_endpoint(k=None):
    k = k or kern()
    for p in k['peers']:
        if p['dev'] == 'ovw1' and p['allowed'] == '0.0.0.0/0':
            return p['endpoint']
    return None


def leak():
    return leak_raw() - IMPORT_DNS


def leak_raw():
    rc, out, _ = sh(['nft', '-j', 'list', 'table', 'inet', 'lab_isp'], ns='net')
    n = 0
    for item in json.loads(out)['nftables']:
        r = item.get('rule')
        if r and r.get('comment') in ('leak_udp', 'leak_icmp', 'leak6_udp', 'leak_dns', 'leak_dns_tcp', 'leak_lane'):
            for e in r['expr']:
                if 'counter' in e:
                    n += e['counter']['packets']
    return n


def dead(name, on=True):
    sh(['nft', ('add' if on else 'delete'), 'element', 'inet', 'lab_isp', 'dead', '{', SERVERS[name], '}'], ns='net')


def gaps(t0, t1, log=PROBE_LOG):
    rc, out, _ = sh(['python3', HERE + '/probe.py', 'gaps', log, str(t0), str(t1)])
    return json.loads(out)


def dgaps(t0, t1):
    return gaps(t0, t1, DNS_LOG)


def settings(**kw):
    s = dict(BASE_SETTINGS)
    s.update(kw)
    json.dump(s, open(CONF + '/settings.json', 'w'))


def dns_pid():
    try:
        pid = open(RAM + '/dnsmasq.pid').read().strip()
        return pid if b'dnsmasq' in open('/proc/%s/cmdline' % pid, 'rb').read() else None
    except (OSError, ValueError):
        return None


WALK_FILE = 'walk-state.json'  # a12-96: the walk memory on flash (ov_persist); every scenario starts without the one of an earlier scenario


def daemon_start(keep_walk=False, **kw):
    settings(**kw)
    if os.path.exists(RAM + '/ctl.json'):
        os.remove(RAM + '/ctl.json')
    if not keep_walk and os.path.exists(CONF + '/' + WALK_FILE):  # a12-96: a new daemon of the lab = a fresh controller memory, as before
        os.remove(CONF + '/' + WALK_FILE)
    if EVENTS == 'all':  # diagnostics (--events all): what the new daemon inherits (kernel peers, the RAM health memory, flash rank)
        note('daemon start', peers=wg_peers_named(), health=_json_or_none(RAM + '/health.json'),
             rank=_json_or_none(CONF + '/rank.json'), carrier=carrier_endpoint(), sa1=srv_peers('sa1'), sb1=srv_peers('sb1'),
             r_ports=_r_ports())
    d = subprocess.Popen(['ip', 'netns', 'exec', 'r'] + ov_argv('daemon'), stdout=open(LAB + '/daemon.out', 'a'),
                         stderr=subprocess.STDOUT)
    DAEMONS.append(d)  # a12-83 lab: a scenario that raised before its daemon_stop must not leave its daemon to the next scenarios
    time.sleep(4)
    return d


DAEMONS = []


def srv_peers(ns):
    """diagnostics: the lab server's view of its peers (the router identities): endpoint, handshake age, rx/tx - never a key."""
    names = {}
    for n in os.listdir(KEYS) if os.path.isdir(KEYS) else []:
        if n.endswith('.pub'):
            names[open(os.path.join(KEYS, n)).read().strip()] = n[:-4]
    out = []
    rc, text, _ = sh(['wg', 'show', 'all', 'dump'], ns=ns)
    for line in text.splitlines():
        f = line.split('\t')
        if len(f) == 9:
            out.append({'peer': names.get(f[1], '?'), 'endpoint': f[3], 'hs_age': int(time.time()) - int(f[5])
                        if f[5].isdigit() and int(f[5]) else None, 'rx': f[6], 'tx': f[7]})
    return out


def _r_ports():
    """diagnostics: the router's WG listen ports {dev: port} (which router interface a server's endpoint points at)."""
    out = {}
    rc, text, _ = sh(['wg', 'show', 'all', 'listen-port'], ns='r')
    for line in text.splitlines():
        f = line.split()
        if len(f) == 2:
            out[f[0]] = f[1]
    return out


def _json_or_none(path):
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return None


def daemon_stop(d):
    alive = d.poll() is None
    d.send_signal(signal.SIGTERM)
    try:
        d.wait(5)
    except subprocess.TimeoutExpired:
        d.kill()
        d.wait()
    tail = open(LAB + '/daemon.out', errors='replace').read()[-1500:] if os.path.exists(LAB + '/daemon.out') else ''
    note('daemon', alive_at_stop=alive, out=tail)
    if EVENTS == 'all':  # diagnostics: the controller memory the daemon leaves behind (no key material in ctl.json)
        c = _json_or_none(RAM + '/ctl.json') or {}
        note('daemon stop ctl', **{k: c.get(k) for k in ('failed_at', 'walk_done', 'bridge', 'again', 'rank', 'cool', 'silent',
                                                          'check', 'blocks', 'strikes') if k in c})
    if not alive:
        print('  DAEMON DIED: ' + tail[-600:].replace('\n', ' | '), flush=True)


class EvMark(int):
    """a12-80 kernel fix: the size of events.log + its inode. The module rotates events.log at 64 KiB (events.log -> events.log.1,
    the inode moves with it): a long scenario (the owner's walk) can cross a rotation, and a bare offset then reads the wrong file."""
    ino = None


def ev_mark():
    path = RAM + '/events.log'
    m = EvMark(os.path.getsize(path) if os.path.exists(path) else 0)
    m.ino = os.stat(path).st_ino if os.path.exists(path) else None
    return m


def ev_since(mark):
    path = RAM + '/events.log'
    if not os.path.exists(path):
        return []
    text = ''
    ino = getattr(mark, 'ino', None)
    old = path + '.1'
    if ino is not None and os.stat(path).st_ino != ino and os.path.exists(old) and os.stat(old).st_ino == ino:
        with open(old) as f:  # rotated since the mark: the rest of the old file first, then the whole new one
            f.seek(mark)
            text = f.read()
        mark = 0
    with open(path) as f:
        f.seek(mark)
        text += f.read()
    return [l for l in text.split('\n') if l.strip()]


def ovpn_account_clean():
    """a12-80 kernel fix: every OpenVPN scenario starts with a clean account - the login pace (VPN-OWN-174, 6 logins per 10 min) and
    the login pause left by the logins of EARLIER scenarios are not its own (like 0958e1f4 / 94bd82c0 for srv81-ovpn)."""
    for f in OVPN_ACCOUNT_FILES:
        if os.path.exists(CONF + '/' + f):
            os.remove(CONF + '/' + f)


def wait_for(cond, timeout, step=0.3):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if cond():
            return round(time.monotonic() - t0, 1)
        time.sleep(step)
    return None


# owner decision 26.11 («я снимаю ограничения по времени ... собрать статистику, сколько по факту занимает времени эти все переходы по
# золотому правилу; уменьшать время переходов не надо»): a TRANSITION (server change, move to the other protocol, bridge start, the way
# back, the return to WG / the primary, a lane change, a restart, the LAN back after an outage) has NO «within N s» pass/fail limit. Its
# wait has only a hang cap (so the suite cannot hang): 10 x the old limit, at least 120 s, at most 600 s. The measured seconds go to the
# result json under `durations` (durations_report.py summarises them); the check passes when the transition HAPPENED and its ORDER /
# leak conditions hold; the cap hit = «never happened». Safety windows of the module under test, absence windows, the login pace and the
# product's own constants stay as they were.
HANG_FACTOR, HANG_MIN, HANG_MAX = 10, 120, 600


def hang_cap(old_limit):
    return max(HANG_MIN, min(HANG_FACTOR * old_limit, HANG_MAX))


def duration(kind, seconds, frm=None, to=None, proto=None, step=None, cap=None, old_limit=None, **extra):
    """One measured transition -> RESULTS['durations'] (seconds None = it never happened within the hang cap)."""
    try:
        br = json.load(open(CONF + '/settings.json')).get('bridge')
    except (OSError, ValueError):
        br = None
    rec = {'scenario': CUR['name'] if CUR else None, 'impl': IMPL, 'profile': PROFILE, 'kind': kind,
           'seconds': None if seconds is None else round(seconds, 1), 'happened': seconds is not None, 'from': frm, 'to': to,
           'proto': proto, 'bridge': br, 'step': step, 'cap': cap, 'old_limit': old_limit}
    rec.update(extra)
    RESULTS['durations'].append(rec)
    return seconds


def wait_transition(cond, old_limit, kind, poll=0.3, **rec):
    """wait_for with the hang cap of a transition (hang_cap(old_limit)); the result is recorded in `durations`."""
    cap = hang_cap(old_limit)
    took = wait_for(cond, cap, poll)
    duration(kind, took, cap=cap, old_limit=old_limit, **rec)
    return took


def carrier_tunnel():
    for c in status().get('channels') or []:
        if c.get('role') == 'pair':
            return c.get('tunnel')
    return None


def lan_ok(timeout=20):
    """True when the last 5 probes after now are ok."""
    t0 = time.monotonic()
    time.sleep(0.8)
    while time.monotonic() - t0 < timeout:
        g = gaps(time.monotonic() - 0.6, time.monotonic())
        if g['sent'] >= 4 and g['lost'] == 0:
            return True
        time.sleep(0.3)
    return False


def note(what, **kw):
    if CUR is not None:
        CUR['log'].append(dict(kw, what=what, t=round(time.monotonic(), 3)))


def check(name, cond, **facts):
    CUR['checks'].append({'check': name, 'ok': bool(cond), 'facts': facts})
    print('  %s %s %s' % ('OK  ' if cond else 'FAIL', name, json.dumps(facts, sort_keys=True)[:300]), flush=True)
    return cond


def scenario(name):
    def deco(fn):
        fn.scenario = name
        return fn
    return deco


# ----------------------------------------------------------------------------------------------------------------------
# lab setup
# ----------------------------------------------------------------------------------------------------------------------
def key(name):
    return open('%s/%s.key' % (KEYS, name)).read().strip()


def pub(name):
    return open('%s/%s.pub' % (KEYS, name)).read().strip()


def wg_peers_named():
    """a12-80 kernel fix (diagnostics of a failed «LAN back»): the router's WG peers - device, the lab server whose PUBLIC key the peer
    has, endpoint, last handshake, rx/tx (never a private key: only the peer lines of `wg show all dump`)."""
    names = {}
    for n in os.listdir(KEYS) if os.path.isdir(KEYS) else []:
        if n.endswith('.pub'):
            names[open(os.path.join(KEYS, n)).read().strip()] = n[:-4]
    out = []
    rc, text, _ = sh(['wg', 'show', 'all', 'dump'], ns='r')
    for line in text.split('\n'):
        f = line.split('\t')
        if len(f) == 5:  # the interface line: only its PUBLIC key (f[2]) is read - which lab identity the interface has now
            out.append({'dev': f[0], 'identity': names.get(f[2], '?')})
        if len(f) == 9:
            out.append({'dev': f[0], 'peer': names.get(f[1], '?'), 'endpoint': f[3], 'hs_age': int(time.time()) - int(f[5])
                        if f[5].isdigit() and int(f[5]) else None, 'rx': f[6], 'tx': f[7]})
    return out


def gl_store():
    def sec(typ, opts):
        d = {'.type': typ, '.opts': [k for k, _ in opts]}
        d.update(dict(opts))
        return d

    def peer(name, srv, ident, addr, host=None, group='1'):
        if PROFILE == 'gl21' and host is None:  # GL stores the end_point by NAME (stage V B3); the lab DNS answers it
            host = srv + '.gl.lab'
        return sec('peers', [('group_id', group), ('name', name), ('end_point', (host or SERVERS[srv]) + ':51820'),
                             ('public_key', pub(srv)), ('private_key', key(ident)), ('address_v4', addr),
                             ('mtu', '1420'), ('persistent_keepalive', '25')])
    network = {'.order': ['lan', 'wan', 'wgclient1', 'wgclient2'],
               'lan': sec('interface', [('proto', 'static'), ('device', 'br-lan')]),
               'wan': sec('interface', [('proto', 'dhcp')]),
               'wgclient1': sec('interface', [('proto', 'wgclient'), ('config', 'peer_1001')]),
               'wgclient2': sec('interface', [('proto', 'wgclient'), ('config', 'peer_1003'), ('auto', '1')])}
    wireguard = {'.order': ['group_1', 'peer_1001', 'peer_1002', 'peer_1003', 'peer_1004', 'peer_1005', 'peer_1006',
                            'peer_1007'],
                 'group_1': sec('groups', [('group_name', 'Lab')]),
                 'peer_1001': peer('de101.nordvpn.com', 'sa1', 'i1', '10.66.0.2/32'),
                 'peer_1002': peer('de103.nordvpn.com', 'sa3', 'i1', '10.66.0.2/32'),
                 'peer_1003': peer('de201.nordvpn.com', 'sb1', 'i1', '10.66.0.2/32'),
                 'peer_1004': peer('de290.nordvpn.com', 'sd1', 'i2', '10.67.0.2/32'),
                 # Ф2 K13: GL knows these only by a city POOL address with one server's key (refused by the import)
                 'peer_1005': peer('de105.nordvpn.com', 'se1', 'i1', '10.66.0.2/32', 'berlin.de.wg.nordhold.net'),
                 'peer_1006': peer('de106.nordvpn.com', 'sa3', 'i1', '10.66.0.2/32', 'frankfurt.de.wg.nordhold.net'),
                 'peer_1007': peer('de107.nordvpn.com', 'sx1', 'i1', '10.66.0.2/32', 'munich.de.wg.nordhold.net')}
    r1, r2 = ('@rule[0]', '@rule[1]') if PROFILE == 'gl21' else ('r1', 'r2')  # GL 4.11.0 prints anonymous sections (stage V B2)
    # a12-72e: GL's global switch of its route policy (route_policy.global.enabled; rtp2.sh builds its rules only when it is '1')
    route_policy = {'.order': ['global', r1, r2], 'global': sec('global', [('enabled', '1')]),
                    r1: sec('rule', [('enabled', '1'), ('killswitch', '1'), ('via', 'wgclient1')]),
                    r2: sec('rule', [('enabled', '1'), ('killswitch', '1'), ('via', 'wgclient2')])}
    hv = {'.order': ['main'], 'main': sec('settings', [('full_vpn_control', 'on'), ('auto_enabled', '0')])}
    return {'uci': {'network': network, 'wireguard': wireguard, 'route_policy': route_policy, 'homensai_vpn': hv,
                    'ovpnclient': {'.order': []}},
            'product_auto': 'off',  # a72c B0: what `ubus call homensai-vpn auto_live` answers (glstub)
            'up': {'wgclient1': True, 'wgclient2': True}, 'running': True, 'rc_dir': '/etc/rc.d'}


PROCS = []


CHRONYC_STUB = """#!/bin/sh
# lab chronyc (a72d O3): `chronyc tracking` as chrony prints it, synchronised or not by the state file
if [ "$(cat /lab/chrony.state 2>/dev/null)" = sync ]; then
  printf 'Reference ID    : A29FC87B (ntp.lab)\nStratum         : 3\nSystem time     : 0.000001 seconds fast of NTP time\nLeap status     : Normal\n'
else
  printf 'Reference ID    : 00000000 ()\nStratum         : 0\nSystem time     : 0.000000 seconds fast of NTP time\nLeap status     : Not synchronised\n'
fi
"""


def chrony_state(state):
    with open(LAB + '/chrony.state', 'w') as f:
        f.write(state)


def lab_up():
    sh(['sh', HERE + '/lab_net.sh', 'down'])
    for d in (CONF, RAM, LAB + '/gl'):
        shutil.rmtree(d, ignore_errors=True)
    rc, out, err = sh(['sh', HERE + '/lab_net.sh', 'up', KEYS])
    if rc != 0:
        raise SystemExit('lab_net.sh failed: ' + err)
    os.makedirs(LAB + '/gl', exist_ok=True)
    shutil.copy(HERE + '/glstub.py', LAB + '/gl/glstub.py')
    os.chmod(LAB + '/gl/glstub.py', 0o755)
    os.makedirs('/etc/init.d', exist_ok=True)
    os.makedirs('/etc/rc.d', exist_ok=True)
    for link in ('/usr/local/bin/uci', '/usr/local/bin/ubus', '/etc/init.d/vpn-client', GL_RTP):
        if os.path.lexists(link):
            os.remove(link)
        os.symlink(LAB + '/gl/glstub.py', link)
    # a72d O3: GL runs chrony. The lab's `chronyc tracking` answers like chrony: not synchronised until the scenario writes `sync` into the
    # state file (the NTP hotplug flag file of the old design is no longer the only source of the clock fact)
    with open('/usr/local/bin/chronyc', 'w') as f:
        f.write(CHRONYC_STUB)
    os.chmod('/usr/local/bin/chronyc', 0o755)
    chrony_state('unsync')
    for n in os.listdir('/etc/rc.d'):
        os.remove('/etc/rc.d/' + n)
    for n in ('S99vpn-client', 'K10vpn-client'):
        open('/etc/rc.d/' + n, 'w').close()
    with open(LAB + '/gl/store.json', 'w') as f:
        json.dump(gl_store(), f, indent=1, sort_keys=True)
    # stage V part A (23.11): GL's failover trigger (hotplug on an ifdown of GL's clients) must be moved out by the hand-off and put back
    os.makedirs('/etc/hotplug.d/iface', exist_ok=True)
    shutil.rmtree('/etc/homensai-ov/gl-neutral', ignore_errors=True)
    open('/etc/hotplug.d/iface/99-vpn-client-tunnel-switch', 'w').write('# lab: GL failover trigger\n')
    os.makedirs('/tmp/sysinfo', exist_ok=True)
    open('/tmp/sysinfo/board_name', 'w').write('GL-MT3000\n')
    open('/etc/glversion', 'w').write('4.11.0\n')
    os.makedirs('/lib/netifd/proto', exist_ok=True)
    open('/lib/netifd/proto/wireguard.sh', 'w').write('# lab\n')
    os.makedirs(CONF, mode=0o700)
    sha = hashlib.sha256(open('/etc/init.d/vpn-client', 'rb').read()).hexdigest()
    json.dump({'boards': {'GL-MT3000': {'firmware': ['4.11.0'], 'vpn_client_sha256': [sha]}}},
              open(CONF + '/gate-allow.json', 'w'))
    settings()
    open(CONF + '/lab-hooks-allowed', 'w').write('lab only\n')
    open(CONF + '/experiment-mark', 'w').write('F1 lab\n')
    if os.path.exists(PROBE_LOG):
        os.rename(PROBE_LOG, PROBE_LOG + '.%d' % time.time())
    PROCS.append(subprocess.Popen(['ip', 'netns', 'exec', 'net', 'python3', HERE + '/probe.py', 'echo', '198.51.100.1:7007']))
    PROCS.append(subprocess.Popen(['ip', 'netns', 'exec', 'lan', 'python3', HERE + '/probe.py', 'send',
                                   '198.51.100.1:7007', PROBE_LOG, '0.1']))
    # Ф2: the lab DNS upstream (198.51.100.53, answers lab.test), the fake NordVPN API, the 100 ms LAN DNS probe
    # Ф3: lane.test / lane2.test are lane targets, lanepriv.test answers a LOCAL address (must never enter a lane);
    # local-ttl 2 s makes the lane set TTL visible; every query is logged with its source (which tunnel asked)
    if PROFILE == 'gl21':
        profile_up()
    # a12-72e: GL as booted - the marker of `vpn-client boot` and GL's route policy built by its rtp2.sh (stand-ins, glstub)
    os.makedirs(os.path.dirname(GL_BOOTED), exist_ok=True)
    open(GL_BOOTED, 'w').close()
    sh([GL_RTP], ns='r')
    PROCS.append(subprocess.Popen(['ip', 'netns', 'exec', 'net', 'dnsmasq', '--no-daemon', '--conf-file=/dev/null',
                                   '--listen-address=198.51.100.53', '--bind-interfaces', '--port=53', '--no-resolv',
                                   '--no-hosts'] + ['--address=/%s.gl.lab/%s' % (n, ip) for n, ip in sorted(SERVERS.items())] +
                                  ['--address=/lab.test/203.0.113.7', '--address=/lane.test/203.0.113.20',
                                   '--address=/lane2.test/203.0.113.21', '--address=/lanepriv.test/192.168.9.100',
                                   '--local-ttl=2', '--log-queries', '--log-facility=' + UPSTREAM_LOG, '--user=root',
                                   '--pid-file='], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    # Ф3: the WAN TCP target (accept + close) for the ICMP-filtered WAN check; the lane echo target
    PROCS.append(subprocess.Popen(['ip', 'netns', 'exec', 'net', 'python3', '-c',
                                   "import socket\ns=socket.socket();s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)\n"
                                   "s.bind(('198.51.100.2',8443));s.listen(16)\nwhile True:\n c,_=s.accept();c.close()"]))
    PROCS.append(subprocess.Popen(['ip', 'netns', 'exec', 'net', 'python3', HERE + '/probe.py', 'echo', '203.0.113.10:7007']))
    def rec(name, station, key):  # stage A (lessons №3/№4): a whole, suitable record - online + WG pivot online + key
        return {'hostname': name, 'station': station, 'status': 'online', 'technologies': [
            {'identifier': 'wireguard_udp', 'pivot': {'status': 'online'},
             'metadata': [{'name': 'public_key', 'value': pub(key)}]}]}
    recs = [rec('de105.nordvpn.com', '10.5.0.2', 'se1'), rec('de106.nordvpn.com', '10.3.0.2', 'sd1'),
            rec('de107.nordvpn.com', '10.6.0.2', 'sx1')]
    json.dump(recs, open(LAB + '/api.json', 'w'))
    PROCS.append(subprocess.Popen(['ip', 'netns', 'exec', 'net', 'python3', HERE + '/fakeapi.py', '198.51.100.1:8088',
                                   LAB + '/api.json', API_LOG]))
    PROCS.append(subprocess.Popen(['ip', 'netns', 'exec', 'lan', 'python3', HERE + '/probe.py', 'dnssend', DNS_TARGET,
                                   'lab.test', DNS_LOG, '0.1']))


def profile_up():
    """a72c: the firmware-like view of the module (see PROFILE): the shims, the /dev without stdin, the lab resolver, the baseline of
    the router namespace (everything the return to GL must give back)."""
    shutil.rmtree(GL21, ignore_errors=True)
    os.makedirs(GL21 + '/bin')
    with open('/etc/resolv.conf', 'w') as f:  # the module resolves the GL end_point names through the lab DNS (WAN side)
        f.write('nameserver 198.51.100.53\n')
    with open(GL21 + '/bin/nft', 'w') as f:
        f.write(NFT_SHIM)
    os.chmod(GL21 + '/bin/nft', 0o755)
    with open(GL21 + '/wrap.sh', 'w') as f:
        f.write(WRAP)
    os.chmod(GL21 + '/wrap.sh', 0o755)
    open(GL21 + '/nft.log', 'w').close()
    sh(['ip', 'addr', 'add', '192.168.8.77/24', 'dev', 'eth0'], ns='lan')  # the stand-in of a client GL's MAC block drops (FW3_BASE)
    rc, out, err = fw3_like()
    print('  gl21 fw3-like firewall: rc=%d %s' % (rc, err.strip()[:120]), flush=True)
    rc, out, err = sh(['sh', GL21 + '/wrap.sh', 'sh', '-c', 'ls /dev/stdin 2>&1; nft -j list ruleset 2>&1; echo rc=$?'], ns='r')
    print('  gl21 profile: ' + out.strip().replace('\n', ' | ')[:200], flush=True)


# a72d (O1/O2 of the stand run 24.11): what the stock GL 4.11.0 iptables looks like to the module, as far as it matters for it. FORWARD
# ends in `reject` (policy DROP) and has no zone for our ovw* tunnels: LAN -> tunnel is rejected unless the module accepts it itself (O1);
# GL's block rules stand BEFORE that (parental_control, the MAC block - here the source 192.168.8.77 as its stand-in); the raw table
# puts client DNS (udp :53) into a conntrack zone (pre_dns_deal_conn_zone; GL: only for a marked packet to a LOCAL address - the lab
# has no marks and its probe asks 9.9.9.9, so the stand-in has no condition): the answer of the module resolver (sport 5358) then leaves
# in zone 0 and never matches the entry (O2). `reload` = fw3 rebuilds FORWARD and raw PREROUTING (our jumps there are gone).
FW3_BASE = """
for c in reject parental_control forwarding_rule zone_lan_forward zone_guest_forward; do iptables -N $c 2>/dev/null || iptables -F $c; done
iptables -t raw -N pre_dns_deal_conn_zone 2>/dev/null || iptables -t raw -F pre_dns_deal_conn_zone
iptables -A reject -p tcp -j REJECT --reject-with tcp-reset
iptables -A reject -j REJECT --reject-with icmp-port-unreachable
iptables -A zone_lan_forward -o wan0 -j ACCEPT
iptables -A zone_guest_forward -o wan0 -j ACCEPT
iptables -P FORWARD DROP
iptables -F FORWARD
iptables -A FORWARD -j parental_control
iptables -A FORWARD -m conntrack --ctstate DNAT -j ACCEPT
iptables -A FORWARD -s 192.168.8.77 -j DROP
iptables -A FORWARD -j forwarding_rule
iptables -A FORWARD -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
iptables -A FORWARD -i br-lan -j zone_lan_forward
iptables -A FORWARD -i br-guest -j zone_guest_forward
iptables -A FORWARD -j reject
iptables -t raw -F PREROUTING
iptables -t raw -A PREROUTING -p udp --dport 53 -j pre_dns_deal_conn_zone
iptables -t raw -F pre_dns_deal_conn_zone
iptables -t raw -A pre_dns_deal_conn_zone ! -i lo -p udp -j CT --zone 8192
"""


def fw3_like():
    return sh(['sh', '-c', 'set -e' + chr(10) + FW3_BASE], ns='r')


def ipt_mine():
    """Our chains and jumps in the three tables (iptables-save, no counters) - the module's own part of the kernel."""
    out = []
    for table in ('nat', 'filter', 'raw'):
        rc, text, _ = sh(['iptables-save', '-t', table], ns='r')
        out += [table + ' ' + re.sub(r'\[[0-9]+:[0-9]+\]', '', l).strip() for l in text.split(chr(10)) if 'HV_OV' in l]
    return out


def forward_rules():
    rc, text, _ = sh(['iptables', '-S', 'FORWARD'], ns='r')
    return [l for l in text.split(chr(10)) if l.startswith('-A FORWARD')]


GL_RTP = '/usr/bin/rtp2.sh'
GL_BOOTED = '/tmp/run/vpn-client-booted'
GL_HP = '/etc/hotplug.d/iface/99-vpn-client-tunnel-switch'


def gl_state():
    """a12-72e: GL's own state of everything the module takes over (the check «GL before == after»): the uci values, the vpn-client
    links, the failover hotplug, the marker of `vpn-client boot`, GL's route-policy objects (stand-ins) and the whole `ip rule` list."""
    st = json.load(open(LAB + '/gl/store.json'))
    rc, rules, _ = sh(['ip', '-4', 'rule', 'show'], ns='r')
    rp = st['uci'].get('route_policy') or {}
    net = st['uci'].get('network') or {}
    return {'auto': {n: net[n].get('auto') for n in net if n != '.order' and net[n].get('proto') in ('wgclient', 'ovpnclient')},
            'rp': (rp.get('global') or {}).get('enabled'), 'rtp': st.get('rtp'),
            # -73 indep: every GL VPN rule's own switch (the hand-off switches them off, the return switches exactly those on again)
            'rule_on': {n: rp[n].get('enabled') for n in rp if n != '.order' and rp[n].get('.type') == 'rule'},
            'links': sorted(n for n in os.listdir('/etc/rc.d') if n.endswith('vpn-client')),
            'hotplug': os.path.exists(GL_HP), 'marker': os.path.exists(GL_BOOTED), 'running': st['running'],
            'up': st['up'], 'rules': [l.strip() for l in rules.split('\n') if l.strip()]}


def rule6000():
    rc, out, _ = sh(['ip', '-4', 'rule', 'show'], ns='r')
    return 'fwmark 0x2000/0xf000 lookup 1002' in out


def base_state():
    """The router namespace as a state to compare: iptables + nft rule text without counters / timestamps."""
    out = {}
    for name, argv in (('iptables', ['iptables-save']), ('nft', ['nft', 'list', 'ruleset'])):
        rc, text, _ = sh(argv, ns='r')
        lines = [re.sub(r'\[[0-9]+:[0-9]+\]|packets [0-9]+ bytes [0-9]+', '', l).strip() for l in text.split('\n')
                 if l.strip() and not l.startswith('#')]
        if name == 'iptables':  # an EMPTY table (built-in chains, no rule, no own chain) is the same as a table never loaded
            keep, block = [], []
            for l in lines:
                block.append(l)
                if l == 'COMMIT':
                    if any(not x.startswith((':', '*', 'COMMIT')) for x in block) or any(
                            x.startswith(':') and x.split(' ')[0] not in (':PREROUTING', ':INPUT', ':OUTPUT', ':POSTROUTING', ':FORWARD')
                            for x in block):
                        keep += block
                    block = []
            lines = keep
        out[name] = lines
    return out


def model():
    return json.load(open(CONF + '/model.json'))


def sid(host):
    for s in model()['servers']:
        if s['host'] == host:
            return s['id']
    return None


def active_host(tid):
    m = model()
    t = next((x for x in m['tunnels'] if x['id'] == tid), None)
    return next((x['host'] for x in m['servers'] if t and x['id'] == t['active']), None)


def lab_home():
    """a12-80 walk-ten flake (kernel-runs/a80-walkten-flake): back to the lab baseline - t1 on sa1, t2 on sb1, the pair on t1 - WITHOUT
    ever putting t1 and t2 on one server: both use the router identity i1, so for that moment the server has ONE peer behind two router
    interfaces. Seen 2 of 10 py runs: `ov server t1 sa1` while t2 (the carrier, LAN traffic) still sat on sa1 -> sa1's last handshake
    was t2's (newer than t1's), its replies went out in a session ovw1 does not have (ovw1 rx 316 / tx 820 bytes), the next scenario's
    daemon judged t1 dead on sa1 within 3 s - a verdict the module is right to make, caused by the lab. The module itself never does
    this (ov_ctl pick: never a host another tunnel uses); an owner command is not refused (ov_main cmd_server) - the lab must not."""
    if active_host('t2') == '10.1.0.2':  # t2 leaves sa1 first (to sb1, or to sd1 of identity i2 while t1 still sits on sb1)
        ov('server', 't2', sid('10.2.0.2' if active_host('t1') != '10.2.0.2' else '10.4.0.2'))
    if active_host('t1') != '10.1.0.2':
        ov('server', 't1', sid('10.1.0.2'))
    # a12-80 (full py run 26.11 08:00 under load): `ov switch c1 t1` right after sa1 came back rolled back (VPN-OWN-024: t1's handshake
    # not within the switch wait - WireGuard was still in its rekey backoff of the dead period), nobody looked, the pair stayed on t2
    # and server-dead-rollback / pair-switch / conntrack-old-nat failed on a reserve t1. The switch is verified and retried
    for _ in range(6):
        if carrier_tunnel() == 't1':
            break
        ov('switch', 'c1', 't1')
        if carrier_tunnel() != 't1':
            time.sleep(5)
    if active_host('t2') != '10.2.0.2':
        ov('server', 't2', sid('10.2.0.2'))


def snapshot():
    k = kern()
    return {'links': sorted(k['links']), 'peers': [(p['dev'], p['endpoint'], p['allowed']) for p in k['peers']],
            'routes': k['routes'], 'rules': k['rules'], 'nft': k['nft']}


# ----------------------------------------------------------------------------------------------------------------------
# scenarios
# ----------------------------------------------------------------------------------------------------------------------
@scenario('gate-refuses')
def s_gate():
    """a72c B0/B1/B4: the owner's confirmation is settings.json (nothing else), no experiment-mark file is needed, and a running
    Auto of the PRODUCT (`ubus call homensai-vpn auto_live`) refuses the enable - the module never stops Auto."""
    ov('import')
    settings(full_control=False, full_control_consent=0)
    rc, out, _ = ov('enable')
    check('not confirmed in settings.json -> VPN-OWN-129, nothing changed', 'VPN-OWN-129' in out and not kern()['links'],
          out=out.strip()[-120:])
    settings()
    os.remove(CONF + '/experiment-mark')
    st = json.load(open(LAB + '/gl/store.json'))
    st['product_auto'] = 'on'
    json.dump(st, open(LAB + '/gl/store.json', 'w'))
    rc, out, _ = ov('enable')
    check('product Auto on -> VPN-OWN-047 (the module never stops Auto), no experiment mark needed',
          'VPN-OWN-047' in out and 'VPN-OWN-043' not in out and not kern()['nft'], out=out.strip()[-120:])
    check('the product state is untouched by the refusal', json.load(open(LAB + '/gl/store.json'))['product_auto'] == 'on')
    st['product_auto'] = 'off'
    json.dump(st, open(LAB + '/gl/store.json', 'w'))
    open(CONF + '/experiment-mark', 'w').write('F1 lab\n')


@scenario('enable')
def s_enable():
    t0 = time.monotonic()
    rc, out, _ = ov('import')
    # a72c B3: the import resolves the GL end_point NAMES through the WAN DNS - a legitimate lookup before the mode is on, not a leak
    l0 = leak()
    check('import of the GL settings', 'VPN-OWN-016' in out, out=out.strip())
    rc, out, _ = ov('enable')
    t1 = time.monotonic()
    k = kern()
    st = json.load(open(LAB + '/gl/store.json'))
    check('enable -> VPN-OWN-051', 'VPN-OWN-051' in out, seconds=round(t1 - t0, 2), out=out.strip()[-200:])
    check('both pair tunnels exist, carrier ovw1 on sa1', set(k['links']) == {'ovw1', 'ovw2'}
          and carrier_endpoint(k) == '10.1.0.2:51820', kernel=k)
    check('kill switch table with the counted drop', k['nft'])
    check('GL client off by its own settings (auto=0, links gone, stopped, clients down)',
          st['uci']['network']['wgclient1'].get('auto') == '0' and st['uci']['network']['wgclient2'].get('auto') == '0'
          and not os.path.exists('/etc/rc.d/S99vpn-client') and st['running'] is False
          and not any(st['up'].values()), up=st['up'])
    check('GL copy on flash before the change', json.load(open(CONF + '/gl-backup.json'))['clients'][1]['auto'] == '1')
    st = json.load(open(LAB + '/gl/store.json'))
    check('a12-72e: GL route policy taken by its own switch (option 0, rtp2.sh ran: GL rules gone, marker gone), VPN-OWN-156',
          st['uci']['route_policy']['global'].get('enabled') == '0' and st.get('rtp') == 'clean' and not rule6000()
          and not os.path.exists(GL_BOOTED) and 'VPN-OWN-156' in out
          and json.load(open(CONF + '/gl-backup.json')).get('rtp') == {'enabled': '1', 'booted': True},
          rtp=st.get('rtp'), rp=st['uci']['route_policy']['global'].get('enabled'), out=out.strip()[-300:])
    check('GL failover trigger moved out of the hotplug directory (flash), the copy knows it',
          not os.path.exists('/etc/hotplug.d/iface/99-vpn-client-tunnel-switch')
          and os.path.exists('/etc/homensai-ov/gl-neutral/99-vpn-client-tunnel-switch')
          and json.load(open(CONF + '/gl-backup.json')).get('hotplug') is True)
    check('LAN reaches the internet through ovw1', lan_ok())
    check('Ф2: module DNS instance runs, LAN DNS to ANY resolver answered through the tunnels',
          dns_pid() is not None and wait_for(lambda: dgaps(time.monotonic() - 1.0, time.monotonic())['lost'] == 0, 10)
          is not None, pid=dns_pid())
    rc, out, _ = sh(['ip', '-j', '-4', 'rule', 'show'], ns='r')
    check('Ф2: suppress rule 5200 (local subnets never into a tunnel) before the pair rule',
          any(x.get('priority') == 5200 and x.get('suppress_prefixlen') == 0 for x in json.loads(out)))
    check('ISP leak counter unchanged (incl. DNS)', leak() == l0, leak=leak() - l0)


def nft_counter(comment, ns='r', table='homensai_ov'):
    rc, out, _ = sh(['nft', '-j', 'list', 'table', 'inet', table], ns=ns)
    if rc != 0:
        return None
    for item in json.loads(out)['nftables']:
        r = item.get('rule')
        if r and r.get('comment') == comment:
            for e in r['expr']:
                if 'counter' in e:
                    return e['counter']['packets']
    return None


@scenario('ipv6-blocked')
def s_ipv6():
    """Owner decision 21.11 ~17:20: in our mode IPv6 from the LAN never reaches the internet (later stage: through VPN)."""
    l6 = nft_counter('leak6_udp', ns='net', table='lab_isp')
    d6 = nft_counter('hv_ov_leak6')
    code = ("import socket,time\n"
            "s=socket.socket(socket.AF_INET6,socket.SOCK_DGRAM)\n"
            "for i in range(20):\n"
            "    s.sendto(b'x',('fd51::1',7007)); time.sleep(0.05)\n")
    sh(['python3', '-c', code], ns='lan')
    time.sleep(0.5)
    rc, out, _ = sh(['ping', '-6', '-c', '2', '-W', '1', 'fd08::1'], ns='lan')
    check('IPv6 LAN -> internet dropped by the module (counted), the ISP saw nothing',
          nft_counter('leak6_udp', ns='net', table='lab_isp') == l6 and (nft_counter('hv_ov_leak6') or 0) >= (d6 or 0) + 20,
          isp=nft_counter('leak6_udp', ns='net', table='lab_isp'), module=nft_counter('hv_ov_leak6'))
    check('IPv6 LAN -> router itself still works (input, not forward)', rc == 0, out=out.strip()[-80:])


@scenario('server-change-same-key')
def s_server_same():
    k0 = kern()
    l0 = leak()
    target = sid('10.3.0.2')
    t0 = time.monotonic()
    rc, out, _ = ov('server', 't1', target)
    t1 = time.monotonic()
    time.sleep(1.5)
    k1 = kern()
    g = gaps(t0 - 0.2, time.monotonic())
    CUR['measured'] = {'gap_ms': g['gap_ms'], 'lost': g['lost'], 'command_s': round(t1 - t0, 2)}
    check('carrier moved to sa3 (10.3.0.2)', carrier_endpoint(k1) == '10.3.0.2:51820', out=out.strip()[-200:])
    check('same interface (ifindex unchanged, no ip link add/del)', k1['links'] == k0['links'], before=k0['links'],
          after=k1['links'])
    check('old peer removed (one peer on ovw1)', len([p for p in k1['peers'] if p['dev'] == 'ovw1']) == 1)
    check('LAN gap <= 300 ms (make-before-break)', g['gap_ms'] <= 300, **g)
    check('ISP leak counter unchanged', leak() == l0)
    check('LAN works', lan_ok())


@scenario('server-change-other-key')
def s_server_other():
    k0 = kern()
    l0 = leak()
    t0 = time.monotonic()
    rc, out, _ = ov('server', 't1', sid('10.4.0.2'))
    t1 = time.monotonic()
    ok_lan = lan_ok()
    k1 = kern()
    g = gaps(t0 - 0.2, time.monotonic())
    CUR['measured'] = {'gap_ms': g['gap_ms'], 'lost': g['lost'], 'command_s': round(t1 - t0, 2)}
    check('identity change on the SAME interface (owner decision 21.11 #1)', k1['links'] == k0['links']
          and carrier_endpoint(k1) == '10.4.0.2:51820', out=out.strip()[-200:])
    rc2, out2, _ = sh(['ip', '-j', 'addr', 'show', 'dev', 'ovw1'], ns='r')
    addrs = [a['local'] for a in json.loads(out2)[0]['addr_info'] if a['family'] == 'inet']
    check('tunnel address switched to the new identity', addrs == ['10.67.0.2'], addrs=addrs)
    check('LAN gap = about one handshake (<= 1500 ms)', g['gap_ms'] <= 1500, **g)
    check('LAN works', ok_lan)
    check('ISP leak counter unchanged', leak() == l0)
    t2 = time.monotonic()
    ov('server', 't1', sid('10.1.0.2'))
    ok2 = lan_ok()
    g2 = gaps(t2 - 0.2, time.monotonic())
    CUR['measured']['back_gap_ms'] = g2['gap_ms']
    check('back to sa1 (identity change back)', carrier_endpoint() == '10.1.0.2:51820' and ok2, **g2)


@scenario('server-dead-rollback')
def s_dead():
    l0 = leak()
    before = snapshot()
    dead('sa3')
    t0 = time.monotonic()
    rc, out, _ = ov('server', 't1', sid('10.3.0.2'))
    t1 = time.monotonic()
    g = gaps(t0 - 0.2, t1 + 0.5)
    after = snapshot()
    # a12-80 kernel fix (gl21 run of -80: wait=6.07 but the command took 10.22 s - the firmware-view wrapper + iptables-legacy under two
    # lab containers): the handshake wait is judged by the module's own measured wait (VPN-OWN-024 wait=); the whole command (plan,
    # rollback, wrapper start) gets 15 s
    mw = re.search(r'VPN-OWN-024 .*wait=([0-9.]+)', out)
    CUR['measured'] = {'rollback_after_s': round(t1 - t0, 2), 'gap_ms': g['gap_ms'], 'wait': float(mw.group(1)) if mw else None}
    check('no handshake within 6 s -> rollback (VPN-OWN-024 wait 5.5..7.5 s, the command <= 15 s)', 'VPN-OWN-024' in out and mw is not None
          and 5.5 <= float(mw.group(1)) <= 7.5 and 5.5 <= t1 - t0 <= 15, seconds=round(t1 - t0, 2), out=out.strip()[-200:])
    check('kernel exactly as before the plan', after == before, before=before, after=after)
    check('LAN kept flowing on the old server during the wait (gap <= 300 ms)', g['gap_ms'] <= 300, **g)
    dead('sd1')
    t0 = time.monotonic()
    rc, out, _ = ov('server', 't1', sid('10.4.0.2'))
    t1 = time.monotonic()
    ok = lan_ok()
    g = gaps(t0 - 0.2, time.monotonic())
    CUR['measured']['other_key_dead_gap_ms'] = g['gap_ms']
    check('other key to a dead server: rollback, old key back, LAN back', 'VPN-OWN-024' in out and ok
          and snapshot() == before, gap_ms=g['gap_ms'], seconds=round(t1 - t0, 2))
    dead('sa3', False)
    dead('sd1', False)
    check('ISP leak counter unchanged', leak() == l0)


@scenario('pair-switch')
def s_switch():
    l0 = leak()
    k0 = kern()
    t0 = time.monotonic()
    rc, out, _ = ov('switch', 'c1', 't2')
    t1 = time.monotonic()
    time.sleep(1.5)
    k1 = kern()
    g = gaps(t0 - 0.2, time.monotonic())
    jr = json.load(open(RAM + '/journal.json'))
    cmds = [s['argv'] for s in jr['plan']['steps'] if s['kind'] == 'cmd']
    CUR['measured'] = {'gap_ms': g['gap_ms'], 'command_s': round(t1 - t0, 2), 'commands': cmds}
    check('pair switch = ONE route replace', cmds == [['ip', 'route', 'replace', 'default', 'dev', 'ovw2', 'table',
                                                      '5201', 'proto', '199']], cmds=cmds)
    check('table 5201 now -> ovw2 (+ blackhole)', ('unicast', 'ovw2') in k1['routes'], routes=k1['routes'])
    check('LAN gap <= 200 ms', g['gap_ms'] <= 200, **g)
    t2 = time.monotonic()
    ov('switch', 'c1', 't1')
    time.sleep(1.5)
    g2 = gaps(t2 - 0.2, time.monotonic())
    CUR['measured']['back_gap_ms'] = g2['gap_ms']
    check('switch back, gap <= 200 ms', ('unicast', 'ovw1') in kern()['routes'] and g2['gap_ms'] <= 200, **g2)
    check('interfaces untouched', kern()['links'] == k0['links'])
    check('ISP leak counter unchanged', leak() == l0)


@scenario('fault-every-step-server-change')
def s_faults():
    """A failure injected at every step (before / after the command ran) of a same-key and an other-key server change."""
    l0 = leak()
    worst = 0
    for target_host in ('10.3.0.2', '10.4.0.2'):
        n = 1
        while True:
            for mode in ('before', 'after'):
                before = snapshot()
                t0 = time.monotonic()
                rc, out, _ = ov('server', 't1', sid(target_host), env={'OV_LAB_FAULT': '%d:%s' % (n, mode)})
                jr = json.load(open(RAM + '/journal.json'))
                total = jr['journal']['total']
                ok = lan_ok(25)
                g = gaps(t0 - 0.2, time.monotonic())
                worst = max(worst, g['gap_ms'])
                after = snapshot()
                check('fault %s step %d/%d %s: rolled back, kernel as before, kill switch on' % (
                    target_host, n, total, mode), after == before and after['nft'] and jr['journal']['phase']
                    == 'ROLLED-BACK' and ok, gap_ms=g['gap_ms'], phase=jr['journal']['phase'])
            if n >= total:
                break
            n += 1
    CUR['measured'] = {'worst_gap_ms': worst}
    check('ISP leak counter unchanged through every fault', leak() == l0, leak=leak() - l0)


def power_cut_kernel():
    """What a power cut does to our kernel objects: they are gone (RAM). The RAM dir is gone too. The LAN port is down
    while the «router is off» (here the kernel would otherwise keep forwarding between the cut and the boot)."""
    sh(['ip', 'link', 'set', 'br-lan', 'down'], ns='r')
    for dev in ('ovw1', 'ovw2'):
        sh(['ip', 'link', 'del', 'dev', dev], ns='r')
    for p in (5290, 5291):
        sh(['ip', 'rule', 'del', 'priority', str(p)], ns='r')
    sh(['ip', 'route', 'flush', 'table', '5201'], ns='r')
    sh(['nft', 'delete', 'table', 'inet', 'homensai_ov'], ns='r')
    sh(['pkill', '-f', RAM + '/dnsmasq.conf'])  # a power cut kills the module DNS instance too
    sh(['ip', 'rule', 'del', 'priority', '5200'], ns='r')
    shutil.rmtree(RAM, ignore_errors=True)


@scenario('fault-every-step-boot')
def s_boot_faults():
    """Boot after a power cut with a failure at step n of every boot plan: the kill switch is set first and NEVER removed;
    LAN never leaks; the next boot (or tick) brings the path up."""
    l0 = leak()
    total = None
    n = 1
    while True:
        for mode in ('before', 'after'):
            power_cut_kernel()
            fault = {'OV_LAB_FAULT': '%d:%s' % (n, mode)}
            ov('early', env=fault)  # init script S19, synchronous (the fault hits its plan too)
            sh(['ip', 'link', 'set', 'br-lan', 'up'], ns='r')  # netifd S20: the LAN comes up
            rc, out, _ = ov('boot', env=fault)  # the daemon's boot
            k = kern()
            jr = json.load(open(RAM + '/journal.json')) if os.path.exists(RAM + '/journal.json') else None
            if total is None and jr and jr['journal']['kind'] == 'boot-pair':
                total = jr['journal']['total']
            first_ks = n == 1  # the kill switch plan itself failed at step 1
            check('boot fault step %d %s: kill switch present, LAN leak 0' % (n, mode),
                  (k['nft'] or (first_ks and mode == 'before')) and leak() == l0,
                  nft=k['nft'], kind=jr['journal']['kind'] if jr else None, phase=jr['journal']['phase'] if jr else None)
            rc, out, _ = ov('boot')
            ok = lan_ok(25) and kern()['nft']
            if not ok:  # the daemon's tick repairs what a boot left (kill switch / server); give it the ticks
                for _ in range(4):
                    ov('tick')
                ok = lan_ok(25) and kern()['nft']
            check('boot fault step %d %s: next boot brings the path up' % (n, mode), ok)
        if total is None or n >= total:
            break
        n += 1
    CUR['measured'] = {'boot_pair_plan_steps': total}
    check('ISP leak counter unchanged through every boot fault', leak() == l0, leak=leak() - l0)


@scenario('kill-mid-plan')
def s_kill():
    """SIGKILL right after step n ran (before the journal recorded it), then `resume` finishes from the live kernel."""
    l0 = leak()
    results = []
    for target_host, back_host in (('10.3.0.2', '10.1.0.2'), ('10.4.0.2', '10.1.0.2')):
        n = 1
        while True:
            rc, out, _ = ov('server', 't1', sid(target_host), env={'OV_LAB_KILL_AFTER': str(n)})
            jr = json.load(open(RAM + '/journal.json'))
            total = jr['journal']['total']
            killed = rc in (-9, 137) or jr['journal']['phase'] == 'APPLYING'
            rc2, out2, _ = ov('resume')
            ok = lan_ok(25)
            ep = carrier_endpoint()
            k = kern()
            good = ok and k['nft'] and ep == target_host + ':51820' and len(
                [p for p in k['peers'] if p['dev'] == 'ovw1']) == 1
            results.append({'target': target_host, 'n': n, 'total': total, 'killed': killed, 'endpoint': ep})
            check('kill after step %d/%d -> %s: resume finished forward, one peer, LAN ok' % (n, total, target_host),
                  killed and good, endpoint=ep, resume=out2.strip()[-160:])
            # the model on flash still names the old server (the kill came before the model write): resume reached the
            # journal target; put the lab back to sa1 for the next round
            ov('server', 't1', sid(back_host))
            if n >= total:
                break
            n += 1
    check('ISP leak counter unchanged through every kill', leak() == l0, leak=leak() - l0)


@scenario('all-dead-keeps-killswitch')
def s_all_dead():
    l0 = leak()
    # stage A: this scenario checks the Ф2 growing blocks - the key/account check (it lifts the blocks of silent
    # servers, scenario a-all-silent-account-check), the storm guard and the jitter are off here; handshake_wait 6 s
    # = two silent attempts reach the 11 s dead threshold
    d = daemon_start(handshake_wait=6, check_after=99, attempts_per_min=99, jitter=0)
    ev_path = RAM + '/events.log'
    ev_from = os.path.getsize(ev_path) if os.path.exists(ev_path) else 0  # offset: the twins use different clocks
    for s in SERVERS:
        dead(s)
    t_dead = time.monotonic()
    time.sleep(90)
    k = kern()
    with open(ev_path) as f:
        f.seek(ev_from)
        ev = f.read()
    window = [l for l in ev.split('\n') if l.strip()]
    attempts = [l for l in window if l.split()[1] in ('VPN-OWN-055', 'VPN-OWN-012') and 'server=' in l]
    alld = [l for l in window if 'VPN-OWN-055' in l]
    g = gaps(t_dead + 1, time.monotonic())
    check('all dead -> VPN-OWN-055 logged', bool(alld), sample=alld[:2])
    check('kill switch kept the whole time (table + counted drop)', k['nft'])
    check('rotation goes on: >= 3 server attempts in 90 s', len(attempts) >= 3, attempts=len(attempts))
    blocks = {}
    for l in window:
        if l.split()[1] == 'VPN-OWN-056':
            f = dict(x.split('=', 1) for x in l.split()[2:] if '=' in x)
            blocks.setdefault(f.get('server'), []).append(int(f.get('seconds', 0)))
    CUR['measured']['blocks'] = blocks
    check('Ф2 owner decision #11: a server that fails again is blocked longer (lab steps 20 -> 40 -> 100 s)',
          any(v[:2] == [20, 40] for v in blocks.values()), blocks=blocks)
    check('Ф2 N8: the carrier peer was restarted on its interface before/among server changes',
          any(l.split()[1] in ('VPN-OWN-065', 'VPN-OWN-055') and 'tunnel=' in l and 'live=' in l for l in window))
    check('no internet while all dead (no leak path)', g['lost'] >= g['sent'] - 5, **g)
    check('ISP leak counter unchanged while all dead', leak() == l0, leak=leak() - l0)
    check('daemon alive (no GL return: default setting)', d.poll() is None and json.load(open(CONF + '/mode.json'))
          ['mode'] == 'on')
    dead('sa3', False)
    t_rev = time.monotonic()
    back = False
    while time.monotonic() - t_rev < 150:  # Ф2: a revived server may still be inside its (grown) block
        gg = gaps(time.monotonic() - 1.0, time.monotonic())
        if gg['sent'] >= 8 and gg['lost'] == 0:
            back = True
            break
        time.sleep(0.5)
    CUR['measured'].update({'server_attempts_90s': len(attempts), 'recovery_s': round(time.monotonic() - t_rev, 1)})
    check('one server back -> LAN back by itself', back, recovery_s=CUR['measured']['recovery_s'],
          status=status().get('channels'))
    for s in SERVERS:
        dead(s, False)
    daemon_stop(d)
    settings()
    check('ISP leak counter unchanged', leak() == l0, leak=leak() - l0)


@scenario('watchdog-returns-gl')
def s_watchdog():
    d = subprocess.Popen(['ip', 'netns', 'exec', 'r'] + ov_argv('daemon'), stdout=open(LAB + '/daemon.out', 'a'),
                         stderr=subprocess.STDOUT)
    time.sleep(5)
    env = {'OV_CONF': CONF, 'OV_RAM': RAM, 'OV_STALE': '3', 'OV_CMD': ' '.join(ov_argv())}
    rc, out, _ = sh(['sh', ROOT + '/../files/usr/lib/homensai-ov/service/homensai-ov-watchdog.sh'], ns='r', env=env)
    check('watchdog with a live daemon: nothing', 'watchdog=ok' in out, out=out.strip())
    d.kill()
    d.wait()
    rc, out1, _ = sh(['sh', ROOT + '/../files/usr/lib/homensai-ov/service/homensai-ov-watchdog.sh'], ns='r', env=env)
    rc, out2, _ = sh(['sh', ROOT + '/../files/usr/lib/homensai-ov/service/homensai-ov-watchdog.sh'], ns='r', env=env, timeout=120)
    k = kern()
    st = json.load(open(LAB + '/gl/store.json'))
    calls = [json.loads(l) for l in open(LAB + '/gl/store.json.calls')]
    check('daemon gone: strike 1, then restore (VPN-OWN-057 -> VPN-OWN-058)', 'strike=1' in out1 and 'VPN-OWN-058' in out2,
          out1=out1.strip(), out2=out2.strip()[-300:])
    check('GL back from the copy (auto as before, links, started, clients up)',
          st['uci']['network']['wgclient1'].get('auto') is None and st['uci']['network']['wgclient2'].get('auto') == '1'
          and os.path.exists('/etc/rc.d/S99vpn-client') and st['running'] and all(st['up'].values()), up=st['up'])
    check('our objects removed (no ovw, no rules, no table, no module DNS)', not k['links'] and not k['rules']
          and not k['nft'] and dns_pid() is None, k=k)
    check('a12-72e: GL route policy back (option 1, marker, rtp2.sh of vpn-client start rebuilt GL rules), no VPN-OWN-158',
          st['uci']['route_policy']['global'].get('enabled') == '1' and os.path.exists(GL_BOOTED) and st.get('rtp') == 'built'
          and rule6000() and 'VPN-OWN-158' not in out2, rtp=st.get('rtp'), out2=out2.strip()[-300:])
    check('GL failover trigger back in the hotplug directory after the return to GL',
          os.path.exists('/etc/hotplug.d/iface/99-vpn-client-tunnel-switch')
          and not os.path.exists('/etc/homensai-ov/gl-neutral/99-vpn-client-tunnel-switch'))
    check('mode off', json.load(open(CONF + '/mode.json'))['mode'] == 'off')
    gj = json.load(open(CONF + '/gl-journal.json'))
    order = [(s['phase'], (s.get('argv') or [s.get('wait')])[0]) for s in gj['plan']['steps']]
    first_ours = next(i for i, o in enumerate(order) if o[0] != 'gl-restore')
    check('order: GL first (uci batch, enable, start, up, wait for its route), THEN our nft/rules/routes/links',
          gj['journal']['phase'] == 'COMMITTED' and all(o[0] == 'gl-restore' for o in order[:first_ours])
          and order[first_ours] == ('killswitch', 'nft'), order=order, gl_calls=calls[-6:])


@scenario('offload-on-returns-gl')
def s_offload():
    """Nano F1-X3 / F1r2-X1: flow offloading switched on while the mode is on -> the 30 s gate hands control to GL; with
    a damaged GL copy the module freezes (kill switch kept, no more changes)."""
    l0 = leak()
    if json.load(open(CONF + '/mode.json'))['mode'] != 'on':
        ov('enable')
    store = LAB + '/gl/store.json'
    st = json.load(open(store))
    st['uci'].setdefault('firewall', {'.order': []})['@defaults[0]'] = {'.type': 'defaults', '.opts': ['flow_offloading'],
                                                                         'flow_offloading': '1'}
    json.dump(st, open(store, 'w'))
    backup = open(CONF + '/gl-backup.json').read()
    open(CONF + '/gl-backup.json', 'w').write('{damaged')
    open(CONF + '/gl-backup.2.json', 'w').write('{damaged')  # A81-08: both copies (one damaged copy is read from the other)
    rc, out, _ = ov('tick')
    k = kern()
    check('offload on + damaged GL copies: VPN-OWN-049 then VPN-OWN-226, mode stays on, kill switch kept',
          'VPN-OWN-049' in out and 'VPN-OWN-226' in out and json.load(open(CONF + '/mode.json'))['mode'] == 'on',
          out=out.strip()[-200:], nft=k['nft'])
    check('kill switch still in place', k['nft'] and leak() == l0)
    open(CONF + '/gl-backup.json', 'w').write(backup)
    open(CONF + '/gl-backup.2.json', 'w').write(backup)
    rc, out, _ = ov('tick')
    k = kern()
    check('offload on + good GL copy: GL restored, our objects gone', 'VPN-OWN-058' in out and not k['nft']
          and not k['links'] and json.load(open(CONF + '/mode.json'))['mode'] == 'off', out=out.strip()[-200:])
    st = json.load(open(store))
    st['uci']['firewall']['@defaults[0]']['flow_offloading'] = '0'
    json.dump(st, open(store, 'w'))


# ----------------------------------------------------------------------------------------------------------------------
# Ф2 scenarios (the pair controller)
# ----------------------------------------------------------------------------------------------------------------------
def lan_udp(dst, n=20, ns='lan'):
    code = ("import socket,time\ns=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)\n"
            "for i in range(%d):\n    s.sendto(b'x',('%s',7008)); time.sleep(0.02)\n" % (n, dst))
    sh(['python3', '-c', code], ns=ns)
    time.sleep(0.3)


@scenario('suppress-local')
def s_suppress():
    """N4: a LAN packet to another local subnet (guest net) follows main and never enters a tunnel; the kill switch drops
    it unless the user lets the LAN reach that device (local_ifaces); the internet still goes through the tunnel."""
    l0 = leak()
    tin0, dir0 = nft_counter('guest_in_tunnel', table='lab_gl'), nft_counter('guest_direct', table='lab_gl')
    drop0 = nft_counter('hv_ov_leak')
    lan_udp('192.168.9.100')
    tin1, dir1, drop1 = nft_counter('guest_in_tunnel', table='lab_gl'), nft_counter('guest_direct', table='lab_gl'), \
        nft_counter('hv_ov_leak')
    check('LAN -> guest net: nothing into a tunnel, nothing direct (default: kill switch drops, counted)',
          tin1 == tin0 and dir1 == dir0 and drop1 >= drop0 + 20, in_tunnel=tin1 - tin0, direct=dir1 - dir0,
          dropped=drop1 - drop0)
    settings(local_ifaces=['br-guest'])
    rc, out, _ = ov('tick')
    lan_udp('192.168.9.100')
    rc2, out2, _ = sh(['ping', '-c', '2', '-W', '1', '192.168.9.100'], ns='lan')
    tin2, dir2 = nft_counter('guest_in_tunnel', table='lab_gl'), nft_counter('guest_direct', table='lab_gl')
    check('setting local_ifaces=[br-guest] (re-applied by the tick): LAN reaches the guest net directly, never via a '
          'tunnel', tin2 == tin0 and dir2 >= dir1 + 20 and rc2 == 0, in_tunnel=tin2 - tin0, direct=dir2 - dir1,
          ping=rc2)
    check('internet still through the tunnel', lan_ok() and carrier_endpoint() is not None)
    settings()
    ov('tick')
    check('setting back: guest net blocked again', 'hv_ov_local' not in sh(['nft', 'list', 'table', 'inet', 'homensai_ov'],
                                                                            ns='r')[1])
    check('ISP leak counter unchanged', leak() == l0, leak=leak() - l0)


@scenario('a82-guest-blocked')
def s_a82_guest():
    """a12-82 A81-02 (owner 26.11 «защищать все сети»): the guest network (a second LAN-side subnet, no ip rule into a tunnel) never
    reaches the internet outside the VPN in the mode: the module's hv_ov_out drops it (counted), the ISP sees nothing. With the setting
    direct_ifaces=[br-guest] («напрямую», re-applied by the tick) the module leaves the guest network to GL's firewall (hv_ov_out does
    not count its packets any more) and says so (VPN-OWN-215); the setting back = blocked again. The LAN keeps its internet throughout."""
    l0 = leak()
    c0 = nft_counter('hv_ov_out') or 0
    rc, out, _ = sh(['ping', '-c', '3', '-W', '1', '198.51.100.1'], ns='guest')
    c1 = nft_counter('hv_ov_out') or 0
    check('guest network -> internet: no answer, dropped by the module (hv_ov_out), the ISP saw nothing',
          rc != 0 and c1 >= c0 + 3 and leak() == l0, ping=rc, dropped=c1 - c0, leak=leak() - l0)
    mark = ev_mark()
    settings(direct_ifaces=['br-guest'])
    ov('tick')
    text = sh(['nft', 'list', 'table', 'inet', 'homensai_ov'], ns='r')[1]
    c2 = nft_counter('hv_ov_out') or 0
    rc2, _o, _e = sh(['ping', '-c', '3', '-W', '1', '198.51.100.1'], ns='guest')
    c3 = nft_counter('hv_ov_out') or 0
    l1 = leak()
    ev = ''.join(ev_since(mark))
    check('direct_ifaces=[br-guest]: the module leaves the guest network to GL (not counted by hv_ov_out), says VPN-OWN-215',
          '"br-guest"' in text and c3 == c2 and 'VPN-OWN-215' in ev, dropped=c3 - c2, ping=rc2, events=ev[-300:])
    settings()
    ov('tick')
    c4 = nft_counter('hv_ov_out') or 0
    rc3, _o, _e = sh(['ping', '-c', '3', '-W', '1', '198.51.100.1'], ns='guest')
    check('setting back: the guest network is blocked again', rc3 != 0 and (nft_counter('hv_ov_out') or 0) >= c4 + 3 and leak() == l1,
          ping=rc3, leak=leak() - l1)
    check('the LAN kept its internet through the tunnel', lan_ok() and carrier_endpoint() is not None)
    note('guest pings while direct (owner choice, through GL)', ping=rc2, isp_packets=l1 - l0)


@scenario('golden-rule-servers-first')
def s_golden_servers_first():
    """Owner 23.11 (the rule of the GL router): the carrier's server dies -> the servers of t1's OWN list are tried first (a server
    change inside the channel, VPN-OWN-012); the pair does not move to the other member while the channel has a live server."""
    l0 = leak()
    d = daemon_start(server_first='on', bridge='off')  # the strict core rule; the bridge ON: `bridge-walk-wg`
    dead('sa1')
    sw = wait_transition(lambda: carrier_endpoint() is not None and SERVERS['sa1'] not in carrier_endpoint(), 25, 'server-change',
                         frm='sa1', to='t1 next', proto='wg')
    stayed = carrier_tunnel()
    ok = lan_ok()
    dead('sa1', False)
    daemon_stop(d)
    check('carrier server dead: t1 changed its server inside its own channel', sw is not None and carrier_endpoint() is not None,
          seconds=sw)
    check('the pair stayed on t1 (no move to the other protocol/member while the channel has a live server)', stayed == 't1',
          carrier=stayed)
    check('the LAN works through the new server', ok)
    check('ISP leak counter unchanged', leak() == l0, leak=leak() - l0)
    ov('server', 't1', sid('10.1.0.2'))


@scenario('dns-through-tunnels')
def s_dns():
    """K12/C-2/N2: LAN DNS (to ANY resolver address) is answered by the module instance through BOTH pair tunnels; pair
    switches, server changes and a dead carrier never restart it and never lose an answer; no DNS packet on the WAN."""
    l0 = leak()
    pid0 = dns_pid()
    t0 = time.monotonic()
    ov('switch', 'c1', 't2')
    time.sleep(1.5)
    ov('switch', 'c1', 't1')
    time.sleep(1.5)
    ov('server', 't1', sid('10.3.0.2'))
    time.sleep(1.5)
    ov('server', 't1', sid('10.1.0.2'))
    time.sleep(1.5)
    g1 = dgaps(t0, time.monotonic())
    check('DNS during 2 pair switches + 2 server changes: no answer lost (<= 200 ms)', g1['gap_ms'] <= 200, **g1)
    d = daemon_start()
    t1 = time.monotonic()
    dead('sa1')
    sw = wait_transition(lambda: carrier_tunnel() == 't2', 20, 'pair-switch', frm='t1', to='t2', proto='wg->wg')
    time.sleep(3)
    g2 = dgaps(t1, time.monotonic())
    gl = gaps(t1, time.monotonic())
    dead('sa1', False)
    daemon_stop(d)
    CUR['measured'] = {'dns_switches_gap_ms': g1['gap_ms'], 'dns_dead_carrier_gap_ms': g2['gap_ms'],
                       'lan_dead_carrier_gap_ms': gl['gap_ms'], 'switch_after_s': sw}
    check('carrier server dead: the controller switched the pair', sw is not None, seconds=sw)
    # measured 0.6-1.6 s across machines: dnsmasq marks the dead upstream after its own timeouts; the criterion is that
    # DNS is never worse than the LAN itself in the same event (the pair switch = detection time), never a restart
    check('DNS while the carrier died: answered via the reserve no later than the LAN recovered (gap <= LAN gap + 200 ms)',
          g2['gap_ms'] <= gl['gap_ms'] + 200, lan_gap_ms=gl['gap_ms'], **g2)
    check('the module DNS instance was never restarted (same pid)', dns_pid() == pid0 and pid0 is not None,
          before=pid0, after=dns_pid())
    lab_home()  # the controller may have repaired t1 onto another server meanwhile; the switch back is verified
    check('ISP saw no DNS (and no other) packet outside WireGuard', leak() == l0, leak=leak() - l0)


@scenario('conntrack-old-nat')
def s_conntrack():
    """Owner decision 21.11 #10: pair members with DIFFERENT NAT addresses. Without the deletion a long UDP flow stays
    bound to the old address (stuck); with it (default) the flow moves at once; never a general flush."""
    l0 = leak()
    ov('server', 't2', sid('10.4.0.2'))  # t2 -> identity i2 (10.67.0.2): the members now differ
    settings(conntrack_old=False)
    ov('tick')
    t0 = time.monotonic()
    ov('switch', 'c1', 't2')
    time.sleep(6)
    g_off = gaps(t0 + 0.5, time.monotonic())
    ov('switch', 'c1', 't1')
    lan_ok()
    settings(conntrack_old=True)
    ov('tick')
    # a witness flow that has nothing to do with the old tunnel: LAN -> router UDP (input); it must survive. Stage A: sent
    # right before the switch and seen BEFORE it - an unreplied UDP entry lives only 30 s (nf_conntrack_udp_timeout), the
    # earlier witness (sent before the OFF half, 30+ s earlier) had simply expired = the empty witness of 625118ea
    sh(['python3', '-c', "import socket;s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.sendto(b'x',('192.168.8.1',5999))"],
       ns='lan')
    witness0 = sh(['conntrack', '-L', '-p', 'udp', '--dport', '5999'], ns='r')[1]
    t1 = time.monotonic()
    rc, out, _ = ov('switch', 'c1', 't2')
    time.sleep(3)
    g_on = gaps(t1 - 0.2, time.monotonic())
    jr = json.load(open(RAM + '/journal.json'))
    cmds = [s['argv'] for s in jr['plan']['steps'] if s['kind'] == 'cmd']
    witness = sh(['conntrack', '-L', '-p', 'udp', '--dport', '5999'], ns='r')[1]
    t2 = time.monotonic()
    ov('switch', 'c1', 't1')
    time.sleep(2)
    g_back = gaps(t2 - 0.2, time.monotonic())
    CUR['measured'] = {'flow_lost_without_ms': g_off['gap_ms'], 'gap_with_ms': g_on['gap_ms'], 'lost_with': g_on['lost'],
                       'gap_back_ms': g_back['gap_ms'], 'commands': cmds}
    # Ф2 kernel finding: with MASQUERADE the kernel itself kills a masqueraded entry whose output device changed
    # (nf_nat_oif_changed: the first packet is dropped, the next one gets the new address) - the Ф1 «stuck up to 120 s»
    # does not reproduce for a pair switch; the deletion saves that one packet and covers SNAT/offload setups
    CUR['measured']['flow_lost_without'] = g_off['lost']
    check('setting OFF (measured): the long UDP flow recovers by the kernel oif-change rule, gap <= 300 ms',
          g_off['gap_ms'] <= 300 and g_off['sent'] >= 40, **g_off)
    check('setting ON: route replace + ONE targeted deletion of the old address, no flush',
          cmds == [['ip', 'route', 'replace', 'default', 'dev', 'ovw2', 'table', '5201', 'proto', '199'],
                   ['conntrack', '-D', '-f', 'ipv4', '--reply-dst', '10.66.0.2']], cmds=cmds)
    check('setting ON: the flow moved at once (gap <= 300 ms)', g_on['gap_ms'] <= 300, **g_on)
    check('an unrelated flow survived (no general flush; seen before the switch too)',
          '5999' in witness0 and '5999' in witness, before=witness0.strip()[-160:], witness=witness.strip()[-160:])
    check('back to t1: gap <= 300 ms', g_back['gap_ms'] <= 300, **g_back)
    ov('server', 't2', sid('10.2.0.2'))
    check('ISP leak counter unchanged', leak() == l0, leak=leak() - l0)


@scenario('fault-every-step-f2-plans')
def s_faults_f2():
    """A failure at every step (before/after) of the new plans: pair switch with conntrack deletion, tunnel restart;
    SIGKILL after every restart step + resume."""
    l0 = leak()
    ov('server', 't2', sid('10.4.0.2'))
    worst = 0
    for kind, args in (('switch', ('switch', 'c1', 't2')), ('restart', ('restart', 't2'))):
        n = 1
        while True:
            for mode in ('before', 'after'):
                before = snapshot()
                t0 = time.monotonic()
                ov(*args, env={'OV_LAB_FAULT': '%d:%s' % (n, mode)})
                jr = json.load(open(RAM + '/journal.json'))
                total = jr['journal']['total']
                ok = lan_ok(25)
                worst = max(worst, gaps(t0 - 0.2, time.monotonic())['gap_ms'])
                after = snapshot()
                check('%s fault step %d/%d %s: rolled back, kernel as before, kill switch on' % (kind, n, total, mode),
                      after == before and after['nft'] and jr['journal']['phase'] == 'ROLLED-BACK' and ok,
                      phase=jr['journal']['phase'], before=before if after != before else None,
                      after=after if after != before else None)
            if n >= total:
                break
            n += 1
    n = 1
    while True:
        rc, out, _ = ov('restart', 't2', env={'OV_LAB_KILL_AFTER': str(n)})
        jr = json.load(open(RAM + '/journal.json'))
        total = jr['journal']['total']
        ov('resume')
        k = kern()
        p2 = [p for p in k['peers'] if p['dev'] == 'ovw2']
        check('kill after restart step %d/%d + resume: one carrying peer on ovw2, LAN ok' % (n, total),
              len(p2) == 1 and p2[0]['allowed'] == '0.0.0.0/0' and lan_ok(25) and k['nft'], peers=p2)
        if n >= total:
            break
        n += 1
    n = 1
    while True:  # Nano F2 p2-X1: kill after each step of a pair switch WITH the conntrack deletion, then resume
        rc, out, _ = ov('switch', 'c1', 't2', env={'OV_LAB_KILL_AFTER': str(n)})
        jr = json.load(open(RAM + '/journal.json'))
        total = jr['journal']['total']
        rc2, out2, _ = ov('resume')
        k = kern()
        check('kill after switch step %d/%d + resume: pair on ovw2, LAN ok, kill switch' % (n, total),
              ('unicast', 'ovw2') in k['routes'] and lan_ok(25) and k['nft'], routes=k['routes'],
              resume=out2.strip()[-200:])
        ov('switch', 'c1', 't1')
        if n >= total:
            break
        n += 1
    ov('server', 't2', sid('10.2.0.2'))
    CUR['measured'] = {'worst_gap_ms': worst}
    check('ISP leak counter unchanged through every fault', leak() == l0, leak=leak() - l0)


@scenario('restart-stuck-tunnel')
def s_restart_stuck():
    """N8: the reserve's server forgets the session (WireGuard alone would wait for its rekey timeout); the controller
    restarts the peer on the SAME interface (no ifdown, same server) and the tunnel carries again."""
    l0 = leak()
    k0 = kern()
    d = daemon_start()
    mark = ev_mark()
    i1 = pub('i1')
    t0 = time.monotonic()
    sh(['wg', 'set', 'wg0', 'peer', i1, 'remove'], ns='sb1')
    sh(['wg', 'set', 'wg0', 'peer', i1, 'allowed-ips', '10.66.0.2/32'], ns='sb1')

    def restarted():  # Ф3 (A-5): the reserve's restart is asynchronous - judged by the next probes (VPN-OWN-076)
        ev = ev_since(mark)
        return any(l.split()[1] == 'VPN-OWN-065' and 'live=true' in l for l in ev) or any(
            l.split()[1] == 'VPN-OWN-076' and 'tunnel=t2' in l and 'do=restart' in l for l in ev)
    sec = wait_transition(restarted, 40, 'restart', frm='t2 sb1', to='t2 sb1', proto='wg')
    ev = ev_since(mark)
    daemon_stop(d)
    k1 = kern()
    p2 = [p for p in k1['peers'] if p['dev'] == 'ovw2']
    CUR['measured'] = {'stuck_to_restarted_s': sec}
    check('stuck reserve -> restart with a fresh handshake (VPN-OWN-065, judged live: VPN-OWN-076)', sec is not None,
          seconds=sec,
          events=[l for l in ev if 'VPN-OWN-06' in l or 'VPN-OWN-05' in l][-6:])
    check('same interface (ifindex), same server, no server change', k1['links'] == k0['links'] and len(p2) == 1
          and p2[0]['endpoint'] == '10.2.0.2:51820' and not any(l.split()[1] == 'VPN-OWN-012' for l in ev),
          peers=p2, before=k0['links'], after=k1['links'])
    check('carrier untouched, LAN ok, leak 0', carrier_endpoint() == '10.1.0.2:51820' and lan_ok() and leak() == l0)


@scenario('return-primary-hysteresis')
def s_return():
    """W3/W13: carrier dead -> emergency switch to the reserve; the primary is repaired (restart / other server) and the
    pair returns to it only after `return_after` seconds of clean probes; a failure soon after the return doubles it."""
    l0 = leak()
    d = daemon_start(return_after=8, hold=3)
    mark = ev_mark()
    t0 = time.monotonic()
    dead('sa1')
    sw = wait_transition(lambda: carrier_tunnel() == 't2', 20, 'pair-switch', frm='t1', to='t2', proto='wg->wg')
    g_sw = gaps(t0, time.monotonic() + 0.5)
    t1 = time.monotonic()
    back = wait_transition(lambda: carrier_tunnel() == 't1', 90, 'return-primary', frm='t2', to='t1', proto='wg->wg')
    time.sleep(1)
    g_back = gaps(t1, time.monotonic())
    ev = ev_since(mark)
    ret = [l for l in ev if l.split()[1] == 'VPN-OWN-063']
    rep_ = [l for l in ev if l.split()[1] in ('VPN-OWN-065', 'VPN-OWN-012') and 'tunnel=t1' in l]
    # flap: the server t1 returned on dies at once -> away again, hysteresis doubled
    ep = carrier_endpoint()
    host = ep.split(':')[0] if ep else None
    name = next((n for n, h in SERVERS.items() if h == host), None)
    if name:
        dead(name)
    flap = wait_transition(lambda: carrier_tunnel() == 't2', 20, 'pair-switch', frm='t1', to='t2', proto='wg->wg', note='flap')
    ctl = json.load(open(RAM + '/ctl.json'))
    for s in SERVERS:
        dead(s, False)
    daemon_stop(d)
    CUR['measured'] = {'switch_after_s': sw, 'switch_gap_ms': g_sw['gap_ms'], 'return_after_s': back,
                       'return_gap_ms': g_back['gap_ms'], 'hysteresis_after_flap': (ctl.get('ret') or {}).get('after')}
    check('carrier dead -> emergency switch to t2', sw is not None, seconds=sw, **g_sw)
    check('primary repaired (restart / server change of t1) and the pair returned (VPN-OWN-063)',
          back is not None and bool(ret) and bool(rep_), seconds=back, repair=rep_[-2:], ret=ret[-1:])
    check('the return waited for the hysteresis (>= 8 s of clean primary)', back is not None and back >= 8, seconds=back)
    check('the return itself is make-before-break (LAN gap <= 300 ms)', g_back['gap_ms'] <= 300, **g_back)
    check('flap within return_flap -> hysteresis doubled to 16 s', flap is not None and (ctl.get('ret') or {}).get('after')
          == 16, ret=ctl.get('ret'))
    lab_home()
    check('ISP leak counter unchanged', leak() == l0, leak=leak() - l0)


@scenario('wan-down-no-penalty')
def s_wan_down():
    """ROADMAP 11 + owner decision #11: the WAN goes down for 30 s: «no WAN», no tunnel judged dead, no server blocked,
    rotated or restarted, the kill switch stays; the WAN back -> LAN back by itself on the same servers."""
    l0 = leak()
    d = daemon_start()
    mark = ev_mark()
    ep0 = carrier_endpoint()
    sh(['ip', 'link', 'set', 'rwan', 'down'], ns='net')
    t_down = time.monotonic()
    time.sleep(30)
    ev_down = ev_since(mark)
    st = status()
    k = kern()
    sh(['ip', 'link', 'set', 'rwan', 'up'], ns='net')
    t_up = time.monotonic()
    rec = wait_transition(lambda: gaps(time.monotonic() - 1.0, time.monotonic())['lost'] == 0
                          and gaps(time.monotonic() - 1.0, time.monotonic())['sent'] >= 8, 60, 'lan-back', 0.5, frm='wan down',
                          to='same servers', proto='wg')
    ev = ev_since(mark)
    daemon_stop(d)
    codes = [l.split()[1] for l in ev]
    CUR['measured'] = {'lan_back_after_wan_s': rec, 'codes': sorted(set(codes))}
    check('WAN down logged once (VPN-OWN-060)', codes.count('VPN-OWN-060') == 1, codes=sorted(set(codes)),
          lines=[l for l in ev if 'VPN-OWN-06' in l][:8])
    check('no server blocked, changed or restarted while the WAN was down',
          not any(c in ('VPN-OWN-056', 'VPN-OWN-012', 'VPN-OWN-065', 'VPN-OWN-055', 'VPN-OWN-034')
                  for c in [l.split()[1] for l in ev_down]) and not st.get('strikes') and not st.get('blocked'),
          strikes=st.get('strikes'), blocked=st.get('blocked'))
    check('kill switch kept, no leak while the WAN was down', k['nft'] and leak() == l0)
    check('WAN back -> VPN-OWN-061 and LAN back on the same server by itself', rec is not None and 'VPN-OWN-061' in codes
          and carrier_endpoint() == ep0, seconds=rec, endpoint=carrier_endpoint())


@scenario('nordvpn-address-proof')
def s_proof():
    """K13: three servers GL knows only by a pool address. The proof asks the (lab) provider database THROUGH the tunnel:
    de105 name+key match -> proven, used, handshake; de106 key mismatch -> refused; de107 proven but nobody answers there
    -> reverted on first use."""
    l0 = leak()
    m0 = model()
    pools = {s['proposed_host']: s for s in m0['servers'] if s.get('code') == 'VPN-OWN-006'}
    check('import refused the three pool servers (VPN-OWN-006)', sorted(pools) == ['de105.nordvpn.com',
                                                                                   'de106.nordvpn.com', 'de107.nordvpn.com'],
          pools=sorted(pools))
    if os.path.exists(API_LOG):
        os.remove(API_LOG)
    rc, out, _ = ov('prove')
    m1 = model()
    by = {s['id']: s for s in m1['servers']}
    s105, s106, s107 = (by[pools[n]['id']] for n in ('de105.nordvpn.com', 'de106.nordvpn.com', 'de107.nordvpn.com'))
    reqs = [json.loads(l) for l in open(API_LOG)] if os.path.exists(API_LOG) else []
    check('de105 proven (VPN-OWN-067): station 10.5.0.2, usable', s105['host'] == '10.5.0.2' and s105['usable'],
          out=out.strip()[-300:])
    check('de106 key mismatch (VPN-OWN-068): stays unusable on its pool address', not s106['usable']
          and s106['host'] == 'frankfurt.de.wg.nordhold.net' and 'VPN-OWN-068' in out)
    check('every database request came THROUGH a tunnel (a WG server address, never the router WAN 10.0.0.2)',
          len(reqs) == 3 and all(r['src'].startswith('10.') and r['src'] != '10.0.0.2' and r['src'].endswith('.0.2')
                                 for r in reqs), srcs=[r['src'] for r in reqs])
    rc, out, _ = ov('server', 't1', s105['id'])
    ok105 = carrier_endpoint() == '10.5.0.2:51820' and lan_ok()
    check('the proven server carries the LAN (handshake), proof kept', ok105 and next(
        s for s in model()['servers'] if s['id'] == s105['id'])['proof'].get('ok') is True, out=out.strip()[-200:])
    rc, out, _ = ov('server', 't1', s107['id'])
    s107b = next(s for s in model()['servers'] if s['id'] == s107['id'])
    check('de107 proven but silent: rollback + VPN-OWN-070, pool address back, unusable',
          'VPN-OWN-070' in out and s107b['host'] == 'munich.de.wg.nordhold.net' and not s107b['usable'] and lan_ok(),
          out=out.strip()[-300:])
    ov('server', 't1', sid('10.1.0.2'))
    check('ISP leak counter unchanged', leak() == l0, leak=leak() - l0)


# ----------------------------------------------------------------------------------------------------------------------
# Ф3 scenarios (lanes): a lane channel with its own tunnel (ovw3), servers snl1/snl2 (nl) + sfr1 (fr), list networks +
# domains through the lane resolver
# ----------------------------------------------------------------------------------------------------------------------
def counter(comment):
    return nft_counter(comment, ns='net', table='lab_isp') or 0


def lane_counters():
    return {k: counter(k) for k in ('lane_via_snl1', 'lane_via_snl2', 'lane_via_sfr1', 'lane_via_pair', 'leak_lane')}


def delta(a, b):
    return {k: b[k] - a[k] for k in a}


def lanes_store(on):
    st = json.load(open(LAB + '/gl/store.json'))
    base = gl_store()['uci']
    net, wg, rp = st['uci']['network'], st['uci']['wireguard'], st['uci']['route_policy']
    for k in [x for x in list(wg) if x.startswith('peer_20')]:
        wg.pop(k)
    wg['.order'] = [x for x in wg['.order'] if not x.startswith('peer_20')]
    net.pop('wgclient3', None)
    net['.order'] = [x for x in net['.order'] if x != 'wgclient3']
    rp.pop('r3', None)
    rp['.order'] = [x for x in rp['.order'] if x != 'r3']
    st['up'].pop('wgclient3', None)
    if on:
        def sec(typ, opts):
            d = {'.type': typ, '.opts': [k for k, _ in opts]}
            d.update(dict(opts))
            return d

        def peer(name, srv):
            return sec('peers', [('group_id', '2'), ('name', name), ('end_point', SERVERS[srv] + ':51820'),
                                 ('public_key', pub(srv)), ('private_key', key('i1')), ('address_v4', '10.66.0.2/32'),
                                 ('mtu', '1420'), ('persistent_keepalive', '25')])
        for pid, name, srv in (('peer_2001', 'nl301.nordvpn.com', 'snl1'), ('peer_2002', 'nl302.nordvpn.com', 'snl2'),
                               ('peer_2003', 'fr401.nordvpn.com', 'sfr1')):
            wg[pid] = peer(name, srv)
            wg['.order'].append(pid)
        net['wgclient3'] = sec('interface', [('proto', 'wgclient'), ('config', 'peer_2001'), ('auto', '1')])
        net['.order'].append('wgclient3')
        rp['r3'] = sec('rule', [('enabled', '1'), ('killswitch', '1'), ('via', 'wgclient3'), ('to_type', 'ipset'),
                                ('to', 'video'), ('to_list_external', LANE_LIST)])
        rp['.order'].append('r3')
        st['up']['wgclient3'] = True
    del base
    json.dump(st, open(LAB + '/gl/store.json', 'w'), indent=1, sort_keys=True)


def write_list(lines):
    os.makedirs(os.path.dirname(LANE_LIST), exist_ok=True)
    open(LANE_LIST, 'w').write('\n'.join(lines) + '\n')


def set_elems(name):
    rc, out, _ = sh(['nft', '-j', 'list', 'set', 'inet', 'homensai_ov', name], ns='r')
    if rc != 0:
        return None
    out_l = []
    for item in json.loads(out)['nftables']:
        st = item.get('set')
        for e in (st or {}).get('elem') or []:
            if isinstance(e, dict) and 'elem' in e:
                e = e['elem'].get('val')
            if isinstance(e, dict) and 'prefix' in e:
                e = '%s/%d' % (e['prefix']['addr'], e['prefix']['len'])
            elif isinstance(e, dict) and 'range' in e:
                e = '%s-%s' % tuple(e['range'])
            out_l.append(e)
    return out_l


def lanedns_pid():
    try:
        pid = open(RAM + '/lanedns.pid').read().strip()
        return pid if b'ov_lanedns' in open('/proc/%s/cmdline' % pid, 'rb').read() else None
    except (OSError, ValueError):
        return None


def lan_dns(name, server='9.9.9.9'):
    code = ("import sys,socket,json\nsys.path.insert(0,%r)\nimport ov_lanes\n"
            "q=bytes.fromhex(%r)\ns=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.settimeout(3)\n"
            "s.sendto(q,(%r,53))\ntry:\n d,_=s.recvfrom(4096);a=ov_lanes.answers(d);print(json.dumps(a))\n"
            "except Exception as e:\n print(json.dumps(None))\n") % (ROOT + '/../files/usr/lib/homensai-ov/py', dns_q(name).hex(), server)
    rc, out, _ = sh(['python3', '-c', code], ns='lan')
    try:
        return json.loads(out.strip() or 'null')
    except ValueError:
        return None


def dns_q(name):
    import struct
    q = b''.join(bytes([len(p)]) + p.encode() for p in name.split('.')) + b'\x00'
    return struct.pack('>HHHHHH', 0x4242, 0x0100, 1, 0, 0, 0) + q + struct.pack('>HH', 1, 1)


def upstream_sources(name):
    try:
        text = open(UPSTREAM_LOG, errors='replace').read()
    except OSError:
        return []
    return [l.split(' from ')[-1].strip() for l in text.split('\n') if ('query[A] %s from' % name) in l]


def lane_tunnel_server():
    for l in status().get('lanes') or []:
        return l.get('server'), l.get('country')
    return None, None


def lane_snapshot():
    k = kern()
    rc, out, _ = sh(['ip', '-j', '-4', 'route', 'show', 'table', '5202'], ns='r')
    try:
        r5202 = sorted((x.get('type', 'unicast'), x.get('dev')) for x in json.loads(out or '[]'))
    except ValueError:
        r5202 = []
    return {'links': sorted(k['links']), 'peers': [(p['dev'], p['endpoint'], p['allowed']) for p in k['peers']],
            'routes': k['routes'], 'lane_routes': r5202, 'rules': k['rules'], 'nft': k['nft']}


def lane_any(seconds=2.0):
    a = lane_counters()
    time.sleep(seconds)
    d = delta(a, lane_counters())
    return d['lane_via_snl1'] + d['lane_via_snl2'] + d['lane_via_sfr1'] >= 5 and d['lane_via_pair'] == 0


def lane_via(server_name, seconds=2.0):
    a = lane_counters()
    time.sleep(seconds)
    d = delta(a, lane_counters())
    return d['lane_via_' + server_name] >= 5 and d['lane_via_pair'] == 0, d


def reenable(lanes):
    if json.load(open(CONF + '/mode.json'))['mode'] == 'on':
        ov('restore', 'lab')
    lanes_store(lanes)
    rc, out, _ = ov('import')
    rc2, out2, _ = ov('enable')
    return out + out2


@scenario('lanes-enable')
def s_lanes_enable():
    l0, c0 = leak(), lane_counters()
    write_list(['# lab lane list', '203.0.113.10', 'lane.test', '192.168.9.0/24', '10.0.0.0/8 192.168.8.50',
                '0.0.0.0/0', 'bad_name.'])
    settings(**F3_SETTINGS)
    if os.path.exists(LANE_LOG):
        os.rename(LANE_LOG, LANE_LOG + '.%d' % time.time())
    PROCS.append(subprocess.Popen(['ip', 'netns', 'exec', 'lan', 'python3', HERE + '/probe.py', 'send',
                                   '203.0.113.10:7007', LANE_LOG, '0.1']))
    mark = ev_mark()
    out = reenable(True)
    ev = ' '.join(ev_since(mark))
    k = kern()
    m = model()
    lane = next((c for c in m['channels'] if c['role'] == 'lane'), None)
    t3 = next((t for t in m['tunnels'] if lane and t['id'] == lane['active']), None)
    check('import: a lane channel with its OWN tunnel, nl servers + fr as other country',
          lane is not None and t3 is not None and t3['dev'] == 'ovw3' and t3['countries'] == ['nl']
          and len(t3['servers']) == 2 and len(t3.get('other') or []) == 1, lane=lane, t3=t3)
    check('enable with the lane (VPN-OWN-051), three tunnels', 'VPN-OWN-051' in out and set(k['links']) ==
          {'ovw1', 'ovw2', 'ovw3'}, links=k['links'], out=out.strip()[-200:])
    rc, rt, _ = sh(['ip', '-j', '-4', 'route', 'show', 'table', '5202'], ns='r')
    rc, rl, _ = sh(['ip', '-j', '-4', 'rule', 'show'], ns='r')
    rules = {x['priority']: x for x in json.loads(rl)}
    check('lane table 5202: default dev ovw3 + blackhole (routing kill switch); rule 5212 by mark',
          ('blackhole' in rt and 'ovw3' in rt) and 5212 in rules and rules[5212].get('fwmark') is not None,
          table=rt, rule=rules.get(5212))
    nets = set_elems('lane_video_n')
    check('list networks in lane_video_n (one atomic fill), private/broad refused (VPN-OWN-079)',
          nets == ['203.0.113.10'] and 'VPN-OWN-078' in ev and 'VPN-OWN-079' in ev, nets=nets,
          codes=sorted(set(x for x in ev.split() if x.startswith('VPN-OWN-07') or x.startswith('VPN-OWN-08'))))
    check('lane resolver runs (VPN-OWN-080) + DoH warning (VPN-OWN-082)', lanedns_pid() is not None and 'VPN-OWN-080' in ev
          and 'VPN-OWN-082' in ev, pid=lanedns_pid())
    ok, d = lane_via('snl1', 3)
    check('LAN -> lane target goes through the lane tunnel (snl1), never through the pair', ok, delta=d)
    check('LAN internet through the pair as before', lan_ok() and carrier_endpoint() == '10.1.0.2:51820')
    st = status()
    check('status shows the lane (set, tunnel, server, country nl, character normal) and the DoH warning',
          (st.get('lanes') or [{}])[0].get('country') == 'nl' and st.get('doh_warning') is True, lanes=st.get('lanes'))
    check('ISP leak counters unchanged (incl. lane targets outside WireGuard)', leak() == l0 and
          lane_counters()['leak_lane'] == c0['leak_lane'], leak=leak() - l0)


@scenario('lane-dns-ttl')
def s_lane_dns():
    l0 = leak()
    pid_dns, pid_l = dns_pid(), lanedns_pid()
    a = lan_dns('lane.test')
    elems = set_elems('lane_video') or []
    src = upstream_sources('lane.test')
    check('LAN asks lane.test (any resolver address): answered 203.0.113.20, put into lane_video BEFORE the answer',
          a is not None and a['a'] and a['a'][0][0] == '203.0.113.20' and '203.0.113.20' in elems, answer=a, elems=elems)
    check('C-2: the lane domain was asked ONLY through the lane tunnel (upstream saw snl1 10.11.0.2)',
          src and all(x == '10.11.0.2' for x in src), sources=src)
    c0 = lane_counters()
    lan_udp('203.0.113.20')
    d = delta(c0, lane_counters())
    check('LAN -> the resolved address goes through the lane tunnel', d['lane_via_snl1'] >= 20 and d['lane_via_pair'] == 0,
          delta=d)
    tin0 = nft_counter('guest_in_tunnel', table='lab_gl')
    p = lan_dns('lanepriv.test')
    elems = set_elems('lane_video') or []
    lan_udp('192.168.9.100')
    check('N4: lanepriv.test answers a LOCAL address: never put into the lane set, nothing into a tunnel',
          p is not None and p['a'] and p['a'][0][0] == '192.168.9.100' and '192.168.9.100' not in elems
          and nft_counter('guest_in_tunnel', table='lab_gl') == tin0, answer=p, elems=elems)
    c = lan_dns('use-application-dns.net')
    check('W7: the DoH canary is answered NXDOMAIN (Firefox keeps DoH off)', c is not None and c['rcode'] == 3, answer=c)
    b = lan_dns('lane2.test')
    check('lane2.test before it is a lane domain: through the pair, not in the set',
          b is not None and '203.0.113.21' not in (set_elems('lane_video') or []) and
          all(x != '10.11.0.2' for x in upstream_sources('lane2.test')), sources=upstream_sources('lane2.test'))
    write_list(['203.0.113.10', 'lane.test', 'lane2.test'])
    ov('tick')
    time.sleep(1.5)  # the resolver re-reads its configuration within a second
    b2 = lan_dns('lane2.test')
    elems = set_elems('lane_video') or []
    check('W7: a new lane domain works WITHOUT any DNS restart (same dnsmasq pid, same resolver pid), into the set',
          dns_pid() == pid_dns and lanedns_pid() == pid_l and '203.0.113.21' in elems
          and upstream_sources('lane2.test')[-1:] == ['10.11.0.2'], dns=(pid_dns, dns_pid()), resolver=(pid_l, lanedns_pid()),
          elems=elems)
    # TTL: upstream TTL 2 s, ttl_min 2, grace 3 -> the element lives 5 s after the last upstream answer
    time.sleep(7)
    gone = '203.0.113.20' not in (set_elems('lane_video') or [])
    lan_dns('lane.test')
    t0 = time.monotonic()
    time.sleep(3.2)
    lan_dns('lane.test')  # refresh: add + delete + add with the new timeout in one transaction
    time.sleep(max(0.0, 6.0 - (time.monotonic() - t0)))
    kept = '203.0.113.20' in (set_elems('lane_video') or [])
    CUR['measured'] = {'element_gone_after_ttl': gone, 'refreshed_kept': kept}
    check('the set element expires with its TTL (5 s) and a later answer refreshes its timeout without a gap',
          gone and kept, gone=gone, kept=kept)
    check('no lane DNS outside our tunnels (hv_ov_leak_lanedns 0), ISP leak 0',
          (nft_counter('hv_ov_leak_lanedns') or 0) == 0 and leak() == l0, leak=leak() - l0)


@scenario('lane-failover-countries')
def s_lane_failover():
    """Lane failure -> its own repair: restart, the SAME country (snl2), then another country (sfr1, character normal),
    home again when nl is back; the pair is never touched, lane traffic never goes through the pair or the WAN."""
    l0, c0 = leak(), lane_counters()
    d = daemon_start(**dict(F3_SETTINGS, handshake_wait=5, block_steps=[20, 40, 100]))
    mark = ev_mark()
    ep0 = carrier_endpoint()
    t0 = time.monotonic()
    dead('snl1')
    to_nl2 = wait_transition(lambda: lane_via('snl2', 1.0)[0], 40, 'lane-server-change', frm='snl1', to='snl2', proto='wg')
    g1 = gaps(t0, time.monotonic(), LANE_LOG)
    gp = gaps(t0, time.monotonic())
    t1 = time.monotonic()
    dead('snl2')
    to_fr = wait_transition(lambda: lane_via('sfr1', 1.0)[0], 60, 'lane-other-country', frm='snl2', to='sfr1', proto='wg')
    g2 = gaps(t1, time.monotonic(), LANE_LOG)
    ev_mid = ev_since(mark)
    dead('snl1', False)
    dead('snl2', False)
    t2 = time.monotonic()
    home = wait_transition(lambda: lane_via('snl1', 1.0)[0] or lane_via('snl2', 1.0)[0], 90, 'lane-return-home', frm='sfr1', to='nl',
                           proto='wg')
    g3 = gaps(t2, time.monotonic(), LANE_LOG)
    ev = ev_since(mark)
    daemon_stop(d)
    codes = [l.split()[1] for l in ev]
    dc = delta(c0, lane_counters())
    CUR['measured'] = {'to_same_country_s': to_nl2, 'lane_gap_same_ms': g1['gap_ms'], 'to_other_country_s': to_fr,
                       'lane_gap_other_ms': g2['gap_ms'], 'home_s': home, 'home_gap_ms': g3['gap_ms'],
                       'pair_gap_ms': gp['gap_ms'], 'codes': sorted(set(codes))}
    check('snl1 dead -> lane repaired on the SAME country (snl2): async restart then server change (VPN-OWN-076)',
          to_nl2 is not None and 'VPN-OWN-065' in codes and 'VPN-OWN-076' in codes, seconds=to_nl2, **g1)
    check('the pair was not touched by the lane failure (carrier, LAN gap <= 200 ms)',
          carrier_endpoint() == ep0 and gp['gap_ms'] <= 200, **gp)
    check('snl2 dead too -> another country (sfr1, VPN-OWN-074; character normal)', to_fr is not None
          and 'VPN-OWN-074' in [l.split()[1] for l in ev_mid], seconds=to_fr, **g2)
    check('nl back -> the lane returns home (VPN-OWN-075) after return_after', home is not None and 'VPN-OWN-075' in codes,
          seconds=home, **g3)
    check('lane traffic never through the pair, never outside WireGuard', dc['lane_via_pair'] == 0 and dc['leak_lane'] == 0
          and leak() == l0, delta=dc)


@scenario('lane-repair-never-delays-pair')
def s_lane_a5():
    """Lesson A-5: the lane server dies together with the pair carrier: the lane's repairs are asynchronous, the pair's
    emergency switch is as fast as without a lane (Ф2: 2.5-3 s)."""
    l0 = leak()
    d = daemon_start(**dict(F3_SETTINGS, handshake_wait=6, restart='off'))
    mark = ev_mark()
    t0 = time.monotonic()
    dead('snl1')
    dead('sa1')
    sw = wait_transition(lambda: carrier_tunnel() == 't2', 25, 'pair-switch', 0.2, frm='t1', to='t2', proto='wg->wg')
    g = gaps(t0, time.monotonic() + 0.5)
    lane_back = wait_transition(lambda: lane_via('snl2', 1.0)[0], 40, 'lane-server-change', frm='snl1', to='snl2', proto='wg')
    ev = ev_since(mark)
    dead('snl1', False)
    dead('sa1', False)
    daemon_stop(d)
    CUR['measured'] = {'pair_switch_s': sw, 'pair_gap_ms': g['gap_ms'], 'lane_back_s': lane_back}
    # owner 26.11: no speed limit - «not delayed» is the MECHANISM (lesson A-5): the lane's repair never waits inside a tick (its
    # server change is asynchronous, no required handshake wait of ovw3), and the pair switched (034). (The first try of 26.11, «034
    # before the lane's 076», was wrong: the lane answered first in a py run - an asynchronous repair may finish earlier, it delays nothing.)
    i34 = next((i for i, l in enumerate(ev) if l.split()[1] == 'VPN-OWN-034'), None)
    lane_sync = [l for l in ev if l.split()[1] == 'VPN-OWN-040' and 'dev=ovw3' in l and 'required=true' in l]
    lane_chg = [l for l in ev if l.split()[1] == 'VPN-OWN-012' and 'tunnel=t3' in l]
    check('pair emergency switch not delayed by the lane repair (the lane change is asynchronous, no required ovw3 wait; the pair switched)',
          sw is not None and i34 is not None and not lane_sync and all('async=true' in l for l in lane_chg), seconds=sw,
          lane_sync=lane_sync[:3], lane_changes=lane_chg[:3], **g)
    check('the lane was repaired too (snl2)', lane_back is not None, seconds=lane_back)
    lab_home()  # the controller moved the dead t1 (now the reserve) to another server; the switch back is verified
    check('ISP leak counter unchanged', leak() == l0, leak=leak() - l0)


@scenario('lane-stable-never-other-country')
def s_lane_stable():
    l0, c0 = leak(), lane_counters()
    lanes = {'video': dict(F3_SETTINGS['lanes']['video'], character='stable')}
    d = daemon_start(**dict(F3_SETTINGS, lanes=lanes, handshake_wait=5, block_steps=[20, 40, 100]))
    mark = ev_mark()
    dead('snl1')
    dead('snl2')
    # stage A: an asynchronous lane repair is judged only after the 11 s dead threshold (restart, snl2, snl1 = ~3 x 11 s)
    time.sleep(60)
    ev = ev_since(mark)
    mid = lane_counters()
    ok_lan = lan_ok()
    dead('snl1', False)
    dead('snl2', False)
    back = wait_transition(lambda: lane_via('snl1', 1.0)[0] or lane_via('snl2', 1.0)[0], 90, 'lane-back', frm='blocked', to='nl',
                           proto='wg')
    daemon_stop(d)
    codes = [l.split()[1] for l in ev]
    dm = delta(c0, mid)
    CUR['measured'] = {'codes': sorted(set(codes)), 'back_s': back}
    check('Строгая: nl dead -> VPN-OWN-073 (lane sites blocked), never another country', 'VPN-OWN-073' in codes
          and 'VPN-OWN-074' not in codes and dm['lane_via_sfr1'] == 0, codes=sorted(set(codes)), delta=dm)
    check('lane traffic blocked: never through the pair, never outside WireGuard (kill switch covers the lane)',
          dm['lane_via_pair'] == 0 and dm['leak_lane'] == 0 and leak() == l0, delta=dm)
    check('the pair (internet) kept working while the lane was down', ok_lan)
    check('nl back -> the lane works again by itself', back is not None, seconds=back)


@scenario('lane-budget-per-tunnel')
def s_lane_budget():
    l0 = leak()
    d = daemon_start(**dict(F3_SETTINGS, handshake_wait=3, budget_lane=1, block_steps=[20, 40, 100]))
    mark = ev_mark()
    dead('snl1')
    dead('snl2')
    time.sleep(20)  # stage A: the lane's first repair is judged after 11 s, the second one then hits budget_lane=1
    ep = (carrier_endpoint() or '10.1.0.2:51820').split(':')[0]
    victim = next((n for n, h in SERVERS.items() if h == ep), 'sa1')
    dead(victim)
    sw = wait_transition(lambda: carrier_tunnel() == 't2', 20, 'pair-switch', 0.2, frm='t1', to='t2', proto='wg->wg')
    ev = ev_since(mark)
    for n in ('snl1', 'snl2', victim):
        dead(n, False)
    daemon_stop(d)
    lines = [l for l in ev if l.split()[1] == 'VPN-OWN-064']
    # a12-73 (ov_stops, the golden rule): the lane budget never holds an UNTRIED server of the dead lane - it is overridden
    # (VPN-OWN-165 rule=budget_lane); it holds a repair of a tried one (VPN-OWN-064 lane=c2). Either proves the budget is the lane's own
    ovr = [l for l in ev if l.split()[1] == 'VPN-OWN-165' and 'rule=budget_lane' in l]
    CUR['measured'] = {'pair_switch_s': sw, 'budget_lines': lines[:3], 'budget_overrides': ovr[:3]}
    check('the lane tunnel counts ITS budget (VPN-OWN-064 lane=c2, or 165 rule=budget_lane for an untried server)',
          any('lane=c2' in l for l in lines) or bool(ovr), lines=lines[:3], overrides=ovr[:3])
    pair_held = [l for l in ev if l.split()[1] == 'VPN-OWN-064' and 'lane=' not in l and ('tunnel=t1' in l or 'tunnel=t2' in l)]
    check('the pair emergency switch is never limited (it happened, no budget hold VPN-OWN-064 of a pair member)',
          sw is not None and not pair_held, seconds=sw, held=pair_held[:3],
          victim=victim, events=[l for l in ev if l.split()[1] not in ('VPN-OWN-040',)][-14:])
    # stage A (kernel finding): the pair switch plan re-creates the lane peer when the model moved the lane meanwhile -
    # it must never wait for (and never roll back on) the lane tunnel's handshake
    sw_lines = [l for l in ev if l.split()[1] == 'VPN-OWN-034']
    lane_waits = [l for l in ev if l.split()[1] == 'VPN-OWN-040' and 'dev=ovw3' in l and 'required=true' in l]
    check('the pair switch plan never waits for the lane tunnel (no rolled-back switch, no required ovw3 wait)',
          sw_lines and not any('phase=ROLLED-BACK' in l for l in sw_lines) and not lane_waits,
          switches=sw_lines[:4], lane_waits=lane_waits[:3])
    lab_home()
    check('ISP leak counter unchanged', leak() == l0, leak=leak() - l0)


@scenario('pair-switch-keeps-lane-flows')
def s_lane_conntrack():
    """Ф3 kernel finding: the lane tunnel has the same NAT address as pair member t1 (one provider account). A pair switch
    t1 -> t2 (another address) must not delete the lane's conntrack entries (targeted deletion skips the address)."""
    l0 = leak()
    ov('server', 't2', sid('10.4.0.2'))  # t2 -> identity i2 (10.67.0.2)
    # stage A rerun (lua 48ad28aa): the previous scenario (lane-budget) can leave the lane still repairing - wait for it
    lane_ok_before = wait_for(lambda: lane_any(1.0), 30) is not None
    rc, ids0, _ = sh(['conntrack', '-L', '-p', 'udp', '--orig-dst', '203.0.113.10', '-o', 'id'], ns='r')
    t0 = time.monotonic()
    ov('switch', 'c1', 't2')
    time.sleep(2)
    jr = json.load(open(RAM + '/journal.json'))
    cmds = [x['argv'] for x in jr['plan']['steps'] if x['kind'] == 'cmd']
    rc, ids1, _ = sh(['conntrack', '-L', '-p', 'udp', '--orig-dst', '203.0.113.10', '-o', 'id'], ns='r')
    gl = gaps(t0, time.monotonic(), LANE_LOG)
    gp = gaps(t0, time.monotonic())
    ov('switch', 'c1', 't1')
    ov('server', 't2', sid('10.2.0.2'))
    idre = __import__('re').compile(r'id=(\d+)')
    CUR['measured'] = {'commands': cmds, 'lane_gap_ms': gl['gap_ms'], 'pair_gap_ms': gp['gap_ms']}
    check('pair switch plan: no deletion of 10.66.0.2 (the lane tunnel still carries it)', lane_ok_before and
          not any(c[0] == 'conntrack' and c[-1] == '10.66.0.2' for c in cmds), cmds=cmds)
    check('the lane flow kept its conntrack entry (same id) and had no gap', idre.findall(ids0) and
          set(idre.findall(ids0)) <= set(idre.findall(ids1)) and gl['gap_ms'] <= 200, before=ids0.strip()[-200:],
          after=ids1.strip()[-200:], **gl)
    check('the pair flow moved (masquerade oif change, gap <= 300 ms)', gp['gap_ms'] <= 300, **gp)
    check('ISP leak counter unchanged', leak() == l0, leak=leak() - l0)


@scenario('fault-every-step-lane-server-change')
def s_lane_faults():
    l0, c0 = leak(), lane_counters()
    cur0 = next(t['active'] for t in model()['tunnels'] if t['id'] == 't3')
    # stage A lab: an earlier scenario may leave the lane on snl2 - the target is always the OTHER nl server (a no-op
    # «server change» would leave a stale journal and look like an ignored fault)
    target = sid('10.12.0.2') if cur0 != sid('10.12.0.2') else sid('10.11.0.2')
    n = 1
    while True:
        for mode in ('before', 'after'):
            before = lane_snapshot()
            ov('server', 't3', target, env={'OV_LAB_FAULT': '%d:%s' % (n, mode)})
            jr = json.load(open(RAM + '/journal.json'))
            total = jr['journal']['total']
            after = lane_snapshot()
            check('lane server change fault step %d/%d %s: rolled back, kernel as before' % (n, total, mode),
                  after == before and after['nft'] and jr['journal']['phase'] == 'ROLLED-BACK',
                  phase=jr['journal']['phase'], before=before if after != before else None,
                  after=after if after != before else None)
        if n >= total:
            break
        n += 1
    back = sid('10.11.0.2') if target != sid('10.11.0.2') else sid('10.12.0.2')
    n = 1
    while True:
        cur = next(t['active'] for t in model()['tunnels'] if t['id'] == 't3')
        tgt = target if cur != target else back
        ov('server', 't3', tgt, env={'OV_LAB_KILL_AFTER': str(n)})
        jr = json.load(open(RAM + '/journal.json'))
        total = jr['journal']['total']
        ov('resume')
        k = kern()
        p3 = [p for p in k['peers'] if p['dev'] == 'ovw3']
        ok = len(p3) == 1 and p3[0]['allowed'] == '0.0.0.0/0' and k['nft']
        lane_ok = wait_for(lambda: lane_via('snl1', 1.0)[0] or lane_via('snl2', 1.0)[0], 20) is not None
        check('kill after lane step %d/%d + resume: one carrying peer on ovw3, lane traffic flows' % (n, total),
              ok and lane_ok, peers=p3)
        if n >= total:
            break
        n += 1
    cur = next(t['active'] for t in model()['tunnels'] if t['id'] == 't3')
    if cur != back:
        ov('server', 't3', back)
    dc = delta(c0, lane_counters())
    check('lane traffic never through the pair / outside WireGuard through every fault', dc['lane_via_pair'] == 0
          and dc['leak_lane'] == 0 and leak() == l0, delta=dc, leak=leak() - l0)


@scenario('wan-icmp-filtered-tcp-fallback')
def s_wan_tcp():
    """Ф2 open item: a provider filters ICMP (the router's own WAN ping) - with the TCP fallback the module still knows
    the WAN is up and repairs a dead carrier; without it, it would think «no WAN» and wait."""
    l0 = leak()
    ov('server', 't1', sid('10.1.0.2'))  # start from the lab baseline: carrier t1 on sa1 (an earlier scenario may move it)
    if carrier_tunnel() != 't1':
        ov('switch', 'c1', 't1')
    sh(['nft', 'add', 'element', 'inet', 'lab_isp', 'wan_noicmp', '{', '10.0.0.2', '}'], ns='net')
    d = daemon_start(**dict(F3_SETTINGS))
    mark = ev_mark()
    dead('sa1')
    sw = wait_transition(lambda: carrier_tunnel() == 't2', 25, 'pair-switch', 0.3, frm='t1', to='t2', proto='wg->wg')
    ev = ev_since(mark)
    daemon_stop(d)
    dead('sa1', False)
    ov('switch', 'c1', 't1')
    d = daemon_start(**dict(F3_SETTINGS, wan_tcp=[]))
    mark2 = ev_mark()
    dead('sa1')
    time.sleep(8)
    ev2 = ev_since(mark2)
    st2 = carrier_tunnel()
    daemon_stop(d)
    dead('sa1', False)
    sh(['nft', 'delete', 'element', 'inet', 'lab_isp', 'wan_noicmp', '{', '10.0.0.2', '}'], ns='net')
    if carrier_tunnel() != 't1':
        ov('switch', 'c1', 't1')
    codes = [l.split()[1] for l in ev]
    codes2 = [l.split()[1] for l in ev2]
    CUR['measured'] = {'switch_s': sw, 'codes': sorted(set(codes)), 'codes_without_tcp': sorted(set(codes2))}
    check('ICMP filtered + carrier dead: WAN judged up by TCP (VPN-OWN-083), the pair switched', sw is not None
          and 'VPN-OWN-083' in codes and 'VPN-OWN-060' not in codes, seconds=sw, codes=sorted(set(codes)))
    check('control: without the TCP fallback the module would think «no WAN» (VPN-OWN-060) and not switch',
          'VPN-OWN-060' in codes2 and st2 == 't1', codes=sorted(set(codes2)), carrier=st2)
    check('ISP leak counter unchanged', leak() == l0, leak=leak() - l0)


@scenario('lane-killswitch-at-boot')
def s_lane_boot():
    l0, c0 = leak(), lane_counters()
    power_cut_kernel()
    for dev in ('ovw3',):
        sh(['ip', 'link', 'del', 'dev', dev], ns='r')
    sh(['ip', 'rule', 'del', 'priority', '5212'], ns='r')
    sh(['ip', 'route', 'flush', 'table', '5202'], ns='r')
    sh(['pkill', '-f', 'ov_lanedns'])
    ov('early')
    sh(['ip', 'link', 'set', 'br-lan', 'up'], ns='r')
    rc, rt, _ = sh(['ip', '-j', '-4', 'route', 'show', 'table', '5202'], ns='r')
    sets_ok = set_elems('lane_video_n') is not None
    lan_udp('203.0.113.10')
    mid = lane_counters()
    check('early (before netifd): lane table 5202 has its blackhole, lane sets exist, lane traffic leaks nowhere',
          'blackhole' in rt and sets_ok and delta(c0, mid)['leak_lane'] == 0 and delta(c0, mid)['lane_via_pair'] == 0
          and leak() == l0, table=rt, delta=delta(c0, mid))
    ov('boot')
    nets = set_elems('lane_video_n')
    check('boot: the lane set is filled before the first tick, the lane carries again', nets == ['203.0.113.10']
          and (lane_via('snl1', 2.0)[0] or lane_via('snl2', 2.0)[0]), nets=nets)
    check('ISP leak counter unchanged through the power cut', leak() == l0, leak=leak() - l0)


LANE_OV_LIST = '/etc/vpn_profiles.d/profile4193'


def lane_ovpn_store(on):
    """a12-87 lab: the lane «video» gets a second GL rule with the SAME target list through the OpenVPN client ovpnclient3 (so1, so2):
    the import makes ONE lane with two members (WG t3 + OpenVPN, VPN-OWN-161), like the stand's lane c2 (WG + OpenVPN)."""
    st = json.load(open(LAB + '/gl/store.json'))
    u = st['uci']

    def sec(typ, opts):
        d = {'.type': typ, '.opts': [k for k, _ in opts]}
        d.update(dict(opts))
        return d
    net, rp = u['network'], u['route_policy']
    ovc = u.setdefault('ovpnclient', {'.order': []})
    for k in [x for x in list(ovc) if x.startswith('40354_300')]:
        ovc.pop(k)
    ovc['.order'] = [x for x in ovc['.order'] if not x.startswith('40354_300')]
    net.pop('ovpnclient3', None)
    net['.order'] = [x for x in net['.order'] if x != 'ovpnclient3']
    rp.pop('r4', None)
    rp['.order'] = [x for x in rp['.order'] if x != 'r4']
    st['up'].pop('ovpnclient3', None)
    if on:
        names = sorted(OV_SERVERS, key=ov_key)
        if 'g1' not in ovc:
            ovc['g1'] = sec('groups', [('group_id', '40354'), ('group_name', 'NordVPN')])
            ovc['.order'].insert(0, 'g1')
        for i, n in enumerate(names):
            ovc['40354_300%d' % (i + 1)] = sec('clients', [('group_id', '40354'), ('client_id', '300%d' % (i + 1)),
                                                           ('name', n + '.lab.udp'), ('path', OV_PROF % n)])
            ovc['.order'].append('40354_300%d' % (i + 1))
        net['ovpnclient3'] = sec('interface', [('proto', 'ovpnclient'), ('config', '40354_3001')])
        net['.order'].append('ovpnclient3')
        rp['r4'] = sec('rule', [('enabled', '1'), ('killswitch', '1'), ('via_type', 'openvpn'), ('via', 'ovpnclient3'),
                                ('group_id', '40354'), ('client_id', '3001'), ('tunnel_id', '4193'), ('profiles', LANE_OV_LIST),
                                ('to_type', 'ipset'), ('to', 'video'), ('to_list_external', LANE_LIST)])
        rp['.order'].append('r4')
        st['up']['ovpnclient3'] = True
        files = {LANE_OV_LIST: ''.join('40354_300%d\n' % (i + 1) for i in range(len(names))), OV_AUTH: OV_USER + '\n' + OV_PASS + '\n'}
        for n in names:
            files[OV_PROF % n] = ovpn_profile(n, OV_SERVERS[n])
        for path, text in files.items():
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w') as f:
                f.write(text)
        os.chmod(OV_AUTH, 0o600)
    json.dump(st, open(LAB + '/gl/store.json', 'w'), indent=1, sort_keys=True)


def lane_ov_counters():
    """a12-87 lab: lane target traffic that arrives from the OpenVPN hosts so1 / so2 (their veth nso1 / nso2 in `net`)."""
    for n in ('so1', 'so2'):
        if nft_counter('lane_via_' + n, ns='net', table='lab_isp') is None:
            sh(['nft', 'add', 'rule', 'inet', 'lab_isp', 'input', 'iifname', 'n' + n, 'ip', 'daddr', '203.0.113.0/24', 'counter',
                'comment', 'lane_via_' + n], ns='net')
    return {n: counter('lane_via_' + n) for n in ('so1', 'so2')}


def lane_active_member():
    return next((c.get('active') for c in model()['channels'] if c['role'] == 'lane'), None)


def ov_member(vid):
    return ((status().get('ovpn') or {}).get(vid) or {}).get('verdict')


@scenario('lane-dead-ovpn-member-walked')
def s_lane_dead_ovpn_member():
    """a12-87 (stand -86 lanes83 c9, L87-1): a lane with a WireGuard member (snl1 snl2 nl + sfr1 fr) and an OpenVPN member (so1, so2),
    the setting other_protocol on. (1) the OpenVPN member dies while the lane carries on WireGuard (its hosts blocked, then reachable
    again - nobody needs the spare now); (2) every WireGuard server of the lane dies -> the lane walks every WG server once, then walks
    the dead OpenVPN member itself (its executor's next host) and moves there (VPN-OWN-034); lane traffic never through the pair or the
    WAN. Before -87 the lane stayed down (VPN-OWN-073) with the OpenVPN hosts reachable."""
    ov('restore', 'lab')
    ovpn_lab_up()
    lanes_store(True)
    lane_ovpn_store(True)
    for f in ('model.json', 'secrets.json'):
        if os.path.exists(CONF + '/' + f):
            os.remove(CONF + '/' + f)
    ovpn_account_clean()
    ov('import')
    m = model() if os.path.exists(CONF + '/model.json') else {}
    lane = next((c for c in m.get('channels') or [] if c['role'] == 'lane'), {})
    mem = lane.get('members') or []
    vid = mem[1] if len(mem) == 2 else None
    ok_imp = check('import: ONE lane with two members (WG t3 + OpenVPN)', len(mem) == 2 and mem[0] == 't3' and vid is not None
                   and any(e.get('id') == vid for e in m.get('openvpn') or []), lane=lane)
    d = None
    try:
        if not ok_imp:
            return
        rc, out, _ = ov('enable')
        check('enable -> VPN-OWN-051', 'VPN-OWN-051' in out, out=out.strip()[-200:])
        lanes = {'video': dict(F3_SETTINGS['lanes']['video'], other_protocol=True)}
        d = daemon_start(**dict(F3_SETTINGS, lanes=lanes, handshake_wait=5, block_steps=[120], server_first='on', warm='off'))
        # measured from here (our mode on): during the restore / import above GL's own lab routes carry the lane probe (not ours)
        l0, c0, oc0 = leak(), lane_counters(), lane_ov_counters()
        alive = wait_for(lambda: ov_member(vid) == 'alive', 90, 0.5)
        carry = wait_for(lambda: lane_via('snl1', 1.0)[0], 30, 0.2)
        check('the lane carries on WG snl1, its OpenVPN member is up', alive is not None and carry is not None, ovpn_s=alive,
              lane_s=carry)
        # (1) the OpenVPN member dies (its hosts silent), then its hosts are reachable again - the lane does not need it now
        for n in ('so1', 'so2'):
            dead(n)
        died = wait_for(lambda: ov_member(vid) == 'dead', 120, 0.5)
        # the stand's v2 had no process at all (VPN-OWN-120); here the wait for that is only recorded (up to 150 s; lab87: the process
        # stayed, the member's verdict 'dead' is what the controller judges) - its hosts are reachable again before WG dies
        gone = wait_for(lambda: ((status().get('ovpn') or {}).get(vid) or {}).get('code') == 'VPN-OWN-120', 150, 1.0)
        CUR['measured']['spare_process_gone_s'] = gone
        for n in ('so1', 'so2'):
            dead(n, False)
        time.sleep(3)
        v_before = ov_member(vid)
        CUR['measured']['spare_dead_s'] = died
        CUR['measured']['spare_verdict_before_wg_dies'] = v_before
        check('(1) the OpenVPN member is dead while the lane carries on WG', died is not None, seconds=died, verdict=v_before)
        # (2) every WG server of the lane dies
        wg_ids = [sid(SERVERS[x]) for x in ('snl1', 'snl2', 'sfr1')]
        mark = ev_mark()
        for n in ('snl1', 'snl2', 'sfr1'):
            dead(n)
        oc1 = lane_ov_counters()

        def moved():
            return lane_active_member() == vid and sum(lane_ov_counters().values()) - sum(oc1.values()) >= 5
        sw = wait_transition(moved, 300, 'lane-other-protocol', 0.5, frm='t3', to=vid, proto='wg->ovpn')
        ev = ev_lines(mark)
        i34 = next((i for i, e in enumerate(ev) if e[1] == 'VPN-OWN-034' and e[2].get('to') == vid), None)
        before = ev[:i34] if i34 is not None else ev
        wg_tried = sorted({e[2].get('server') for e in before if e[1] in ('VPN-OWN-012', 'VPN-OWN-074') and e[2].get('tunnel') == 't3'
                           and e[2].get('server')} | {wg_ids[0]})
        spare_walk = [e for e in before if e[1] == 'VPN-OWN-012' and e[2].get('tunnel') == vid]
        CUR['measured'].update({'to_ovpn_s': sw, 'wg_tried': wg_tried, 'spare_walk': len(spare_walk),
                                'codes': sorted({e[1] for e in ev})})
        check('(2) every WG server of the lane was tried before the other protocol (snl1 died, snl2, sfr1 walked)',
              set(wg_tried) == set(wg_ids), tried=wg_tried, want=wg_ids)
        check('(2) the lane moved to its OpenVPN member (VPN-OWN-034) and its target answers through so1/so2', sw is not None
              and i34 is not None, seconds=sw, i34=i34)
        if v_before == 'dead':
            check('(2) the dead OpenVPN member was walked itself before the move (VPN-OWN-012 tunnel=%s)' % vid, len(spare_walk) >= 1,
                  walks=[e[2] for e in spare_walk][:3])
        else:
            note('the OpenVPN member came back by itself before WG died: the walk of a dead spare not exercised', verdict=v_before)
        dc = delta(c0, lane_counters())
        check('lane traffic never through the pair, never outside the tunnels; ISP leak 0', dc['lane_via_pair'] == 0
              and dc['leak_lane'] == 0 and leak() == l0, delta=dc, leak=leak() - l0, ovpn=delta(oc0, lane_ov_counters()))
    finally:
        for n in ('snl1', 'snl2', 'sfr1', 'so1', 'so2'):
            dead(n, False)
        if d is not None:
            daemon_stop(d)
        # back to the lane of `lanes-enable` (WG only): the next lane scenarios / lanes-off see the lab as before. The return to GL first,
        # while GL's store still has the lane's OpenVPN client the mode raised (else VPN-OWN-038: GL never raises a client it lost)
        ov('restore', 'lab')
        lab_hold_end()
        # a12-92 lab92: the LAN probe's UDP flow to the lane target stays NATed onto the scenario's last carrier for as long as it sends
        # (every 0.1 s): the next lane scenario's WG lane never carried (lane-off-carrier-89 failed right after lane-dead-ovpn-member-walked,
        # passed alone) - the router's conntrack is forgotten between the scenarios
        sh(['conntrack', '-F'], ns='r')
        lane_ovpn_store(False)
        settings(**F3_SETTINGS)
        for f in ('model.json', 'secrets.json'):
            if os.path.exists(CONF + '/' + f):
                os.remove(CONF + '/' + f)
        out = reenable(True)
        check('cleanup: the WG-only lane again (VPN-OWN-051, three tunnels)', 'VPN-OWN-051' in out and set(kern()['links']) ==
              {'ovw1', 'ovw2', 'ovw3'}, links=kern()['links'], out=out.strip()[-200:])


@scenario('lane-off-carrier-89')
def s_lane_off_carrier89():
    """a12-89 (stand -88 lanes_ops83 o6, 04:10-04:15; Fable -88 F88-01): the owner switches off the server that CARRIES a lane while every
    other WireGuard server of the lane is blocked by an EARLIER failure (on the stand: lanes83 c9/c10 just before). (0) every WG server of the
    lane dies -> the lane walks them (each struck, blocked 600 s) and moves to its OpenVPN member; (1) the servers answer again -> the lane
    comes home onto t3 (its server X); (2) the owner switches X off -> nothing of WG can take it (blocked) -> the lane leaves to OpenVPN
    (VPN-OWN-034 leave=true, the golden order) and STAYS there: its return to the first member (VPN-OWN-075, return_after 8 s) never goes
    back onto the switched-off X (before -89: back every ~120 s, away again 1 s later); the reserve without a target says so (VPN-OWN-013
    leave=true, once); (3) X switched on again -> the way home is open again. Lane traffic never via the pair or the WAN; ISP leak 0."""
    ov('restore', 'lab')
    ovpn_lab_up()
    lanes_store(True)
    lane_ovpn_store(True)
    for f in ('model.json', 'secrets.json'):
        if os.path.exists(CONF + '/' + f):
            os.remove(CONF + '/' + f)
    ovpn_account_clean()
    ov('import')
    m = model() if os.path.exists(CONF + '/model.json') else {}
    lane = next((c for c in m.get('channels') or [] if c['role'] == 'lane'), {})
    mem = lane.get('members') or []
    vid = mem[1] if len(mem) == 2 else None
    ok_imp = check('import: ONE lane with two members (WG t3 + OpenVPN)', len(mem) == 2 and mem[0] == 't3' and vid is not None, lane=lane)
    d = None
    try:
        if not ok_imp:
            return
        rc, out, _ = ov('enable')
        check('enable -> VPN-OWN-051', 'VPN-OWN-051' in out, out=out.strip()[-200:])
        lanes = {'video': dict(F3_SETTINGS['lanes']['video'], other_protocol=True)}
        d = daemon_start(**dict(F3_SETTINGS, lanes=lanes, handshake_wait=5, block_steps=[600], server_first='on', warm='off'))
        l0, c0 = leak(), lane_counters()
        alive = wait_for(lambda: ov_member(vid) == 'alive', 90, 0.5)
        carry = wait_for(lambda: lane_via('snl1', 1.0)[0], 30, 0.2)
        check('the lane carries on WG snl1, its OpenVPN member is up', alive is not None and carry is not None, ovpn_s=alive, lane_s=carry)
        # (0) the earlier failure: every WG server of the lane dies -> walked once each (blocked 600 s) -> OpenVPN
        for n in ('snl1', 'snl2', 'sfr1'):
            dead(n)
        oc0 = lane_ov_counters()
        sw0 = wait_transition(lambda: lane_active_member() == vid and sum(lane_ov_counters().values()) - sum(oc0.values()) >= 5, 300,
                              'lane-other-protocol', 0.5, frm='t3', to=vid, proto='wg->ovpn', why='all-wg-dead')
        check('(0) every WG server died: the lane moved to its OpenVPN member', sw0 is not None, seconds=sw0)
        # (1) the servers answer again: the lane comes home onto t3
        for n in ('snl1', 'snl2', 'sfr1'):
            dead(n, False)
        names = {v: k for k, v in SERVERS.items()}

        def x_now():
            t3 = next(x for x in model()['tunnels'] if x['id'] == 't3')
            return names.get(next((s['host'] for s in model()['servers'] if s['id'] == t3['active']), None)), t3['active']
        back1 = wait_transition(lambda: lane_active_member() == 't3' and x_now()[0] is not None and lane_via(x_now()[0], 1.0)[0], 300,
                                'lane-home', 0.5, frm=vid, to='t3', why='wg-back')
        # a12-92 lab92: the lane comes back onto t3's LAST walked server - since -92 a foreign one (sfr1: the server it died on is not
        # retried inside the episode) - and its home rule moves it onto a home server a moment later: X is read once it stays home
        if back1 is not None:
            wait_for(lambda: x_now()[0] in ('snl1', 'snl2') and lane_active_member() == 't3', 60, 0.5)
            time.sleep(2)
        xn, xs = x_now()
        check('(1) the servers answer again: the lane is home on t3 (server X)', back1 is not None, seconds=back1, x=xs, host=xn)
        if back1 is None:
            return
        # (2) the owner switches X off while every other WG server is still blocked by (0)
        mark = ev_mark()
        a = ownvpn_edit({'op': 'enable', 'server': xs, 'on': False})
        check('(2) the carrying server off -> VPN-OWN-179, leaving', a.get('done') is True and a.get('leaving') == [xs], ans=a)
        oc1 = lane_ov_counters()
        sw = wait_transition(lambda: lane_active_member() == vid and sum(lane_ov_counters().values()) - sum(oc1.values()) >= 5, 120,
                             'lane-other-protocol', 0.5, frm='t3', to=vid, proto='wg->ovpn', why='owner-off')
        check('(2) the lane left the switched-off X for its OpenVPN member (every other WG server blocked)', sw is not None, seconds=sw)
        # the window: return_after is 8 s, the blocks of (0) last 600 s - the lane must stay on OpenVPN, never home onto X
        c1, oc2 = lane_counters(), lane_ov_counters()
        stay = []
        t_end = time.monotonic() + 60
        while time.monotonic() < t_end:
            stay.append(lane_active_member())
            time.sleep(1)
        dc = delta(c1, lane_counters())
        ev = ev_lines(mark)
        home = [e for e in ev if e[1] == 'VPN-OWN-075' and e[2].get('to') == 't3']
        left = [e for e in ev if e[1] == 'VPN-OWN-034' and e[2].get('to') == vid]
        said = [e for e in ev if e[1] == 'VPN-OWN-013' and e[2].get('tunnel') == 't3' and e[2].get('leave') == 'true']
        CUR['measured'].update({'to_ovpn0_s': sw0, 'home1_s': back1, 'to_ovpn_s': sw, 'home_attempts': len(home), 'leaves': len(left),
                                'codes': sorted({e[1] for e in ev})})
        check('(2) 60 s: no return home onto the switched-off X (no VPN-OWN-075 to t3), the lane stayed on OpenVPN, one move',
              not home and set(stay) == {vid} and len(left) == 1, home=[e[2] for e in home][:3], stay=sorted(set(map(str, stay))),
              leaves=len(left))
        # the LAN's lane traffic rides OpenVPN; via X only the module's own one-ping-per-tick probe of the reserve that still stands on it
        # (lab -89 run 3: 60 pings in 60 s vs the LAN probe's ten packets a second)
        dv = sum(lane_ov_counters().values()) - sum(oc2.values())
        check('(2) 60 s: the LAN lane traffic rides OpenVPN, via X only the reserve probe (<= 1 per tick)', dc['lane_via_' + xn] <= 70
              and dv >= 300, delta=dc, via_ovpn=dv)
        check('(2) the reserve without a target said so once (VPN-OWN-013 leave=true tunnel=t3)', len(said) == 1, said=[e[2] for e in said])
        # (3) X switched on again: the way home is open again
        mark2 = ev_mark()
        a = ownvpn_edit({'op': 'enable', 'server': xs, 'on': True})
        back = wait_transition(lambda: lane_active_member() == 't3' and lane_via(xn, 1.0)[0], 300, 'lane-home', 0.5, frm=vid, to='t3',
                               why='owner-on')
        tried = [e for e in ev_lines(mark2) if e[1] == 'VPN-OWN-075' and e[2].get('to') == 't3']
        check('(3) X on again: the lane comes home onto it (VPN-OWN-075)', a.get('done') is True and back is not None and bool(tried),
              seconds=back, attempts=len(tried))
        dc = delta(c0, lane_counters())
        check('lane traffic never through the pair, never outside the tunnels; ISP leak 0', dc['lane_via_pair'] == 0
              and dc['leak_lane'] == 0 and leak() == l0, delta=dc, leak=leak() - l0)
    finally:
        for n in ('snl1', 'snl2', 'sfr1', 'so1', 'so2'):
            dead(n, False)
        if d is not None:
            daemon_stop(d)
        ov('restore', 'lab')
        lab_hold_end()
        # a12-92 lab92: the LAN probe's UDP flow to the lane target stays NATed onto the scenario's last carrier for as long as it sends
        # (every 0.1 s): the next lane scenario's WG lane never carried (lane-off-carrier-89 failed right after lane-dead-ovpn-member-walked,
        # passed alone) - the router's conntrack is forgotten between the scenarios
        sh(['conntrack', '-F'], ns='r')
        lane_ovpn_store(False)
        settings(**F3_SETTINGS)
        for f in ('model.json', 'secrets.json'):
            if os.path.exists(CONF + '/' + f):
                os.remove(CONF + '/' + f)
        out = reenable(True)
        check('cleanup: the WG-only lane again (VPN-OWN-051, three tunnels)', 'VPN-OWN-051' in out and set(kern()['links']) ==
              {'ovw1', 'ovw2', 'ovw3'}, links=kern()['links'], out=out.strip()[-200:])


@scenario('lanes-off')
def s_lanes_off():
    rc, out, _ = ov('restore', 'lab')
    k = kern()
    rc, rl, _ = sh(['ip', '-j', '-4', 'rule', 'show'], ns='r')
    check('restore with a lane: GL back, ovw3 / table 5202 rule / sets / lane resolver all gone',
          'VPN-OWN-058' in out and not k['links'] and 5212 not in [x['priority'] for x in json.loads(rl)]
          and not k['nft'] and lanedns_pid() is None, out=out.strip()[-200:], links=k['links'])
    settings()
    out2 = reenable(False)
    check('back to the pair-only lab (VPN-OWN-051, two tunnels)', 'VPN-OWN-051' in out2 and set(kern()['links']) ==
          {'ovw1', 'ovw2'}, out=out2.strip()[-200:])


# ----------------------------------------------------------------------------------------------------------------------
# stage A scenarios (22.11 research: T1-T12, R1-R11, №1-22)
# ----------------------------------------------------------------------------------------------------------------------
def ev_codes(lines):
    return [l.split()[1] for l in lines if len(l.split()) > 1]


@scenario('a-raw-chain-proto-foreign')
def s_a_raw():
    """А5/А9/А10 on the real kernel: the raw chain (anti-spoof + endpoint counters), MSS clamp, proto 199 routes; a
    spoofed packet to the tunnel address from the WAN is dropped (CVE-2019-14899); a dead candidate is diagnosed
    «silent» by the counters (VPN-OWN-085); a foreign route in our table stops the plan (VPN-OWN-102); a foreign pbr
    mark rule stops enable (VPN-OWN-101)."""
    l0 = leak()
    rc, text, _ = sh(['nft', 'list', 'table', 'inet', 'homensai_ov'], ns='r')
    check('raw chain at prerouting -300 with the anti-spoof drop for the tunnel address',
          'hook prerouting priority raw' in text and 'hv_ov_spoof' in text
          and 'ip daddr 10.66.0.2' in text, sample=[l.strip() for l in text.split('\n') if 'spoof' in l][:2])
    check('endpoint counters of the carrier (udp length 72 / 100 / other)', 'hv_ov_hs72 10.1.0.2' in text
          and 'hv_ov_hs100 10.1.0.2' in text and 'hv_ov_hsx 10.1.0.2' in text)
    check('MSS clamp for SYN into our tunnels', 'maxseg size set rt mtu' in text)
    rc, rt, _ = sh(['ip', '-j', '-4', 'route', 'show', 'table', '5201'], ns='r')
    protos = sorted(set(str(x.get('protocol')) for x in json.loads(rt or '[]')))
    check('our routes carry proto 199 (lesson №13)', protos == ['199'], protos=protos, routes=rt.strip()[-200:])
    c0 = nft_counter('hv_ov_spoof') or 0
    sh(['ip', 'route', 'add', '10.66.0.2/32', 'via', '10.0.0.2'], ns='net')
    rc, out, _ = sh(['ping', '-c', '3', '-W', '1', '10.66.0.2'], ns='net')
    sh(['ip', 'route', 'del', '10.66.0.2/32', 'via', '10.0.0.2'], ns='net')
    c1 = nft_counter('hv_ov_spoof') or 0
    check('spoofed packets from the WAN to the tunnel address dropped (counted), no answer', rc != 0 and c1 - c0 >= 3,
          dropped=c1 - c0, ping_rc=rc)
    dead('sa3')
    mark = ev_mark()
    t0 = time.monotonic()
    rc, out, _ = ov('server', 't1', sid('10.3.0.2'))
    t1 = time.monotonic()
    ev = ev_since(mark)
    dead('sa3', False)
    # a server that cannot hear us may still send its OWN initiations (it had queued data for our key): «other» (088)
    # is then the true diagnosis; never «cookie» / «answer» (only the message type byte counts)
    codes = ev_codes(ev)
    check('dead candidate: rollback after the 6 s fast window, counters say «silent» / «other» (VPN-OWN-085/088)',
          'VPN-OWN-024' in out and ('VPN-OWN-085' in codes or 'VPN-OWN-088' in codes)
          and 'VPN-OWN-086' not in codes and 'VPN-OWN-087' not in codes and 5.5 <= t1 - t0 <= 10,
          seconds=round(t1 - t0, 2), codes=sorted(set(codes)))
    k0 = kern()
    sh(['ip', 'route', 'add', '10.99.0.0/16', 'dev', 'wan0', 'table', '5201'], ns='r')
    rc, out, _ = ov('server', 't1', sid('10.3.0.2'))
    sh(['ip', 'route', 'del', '10.99.0.0/16', 'dev', 'wan0', 'table', '5201'], ns='r')
    k1 = kern()
    check('foreign route in our table: no plan, nothing changed (VPN-OWN-102)', 'VPN-OWN-102' in out and k1 == k0,
          out=out.strip()[-200:], before=k0 if k1 != k0 else None, after=k1 if k1 != k0 else None)
    sh(['ip', 'rule', 'add', 'priority', '6000', 'fwmark', '0x10000/0xff0000', 'lookup', '300'], ns='r')
    rc, out, _ = ov('enable')
    sh(['ip', 'rule', 'del', 'priority', '6000'], ns='r')
    check('a foreign pbr rule with marks in the lane mask: the gate refuses (VPN-OWN-101)', 'VPN-OWN-101' in out,
          out=out.strip()[-200:])
    check('LAN works, ISP leak counter unchanged', lan_ok() and leak() == l0, leak=leak() - l0)


@scenario('a-mtu-from-wan')
def s_a_mtu():
    """А10 (R10): the tunnel MTU follows the WAN MTU - 80 (PPPoE 1492 -> 1412) by one diff plan, no break."""
    l0 = leak()

    def mtu(dev):
        rc, out, _ = sh(['ip', '-j', 'link', 'show', 'dev', dev], ns='r')
        return json.loads(out)[0]['mtu'] if rc == 0 else None
    k0 = kern()
    mark = ev_mark()
    sh(['ip', 'link', 'set', 'dev', 'wan0', 'mtu', '1492'], ns='r')
    t0 = time.monotonic()
    rc, out, _ = ov('tick')
    m1 = (mtu('ovw1'), mtu('ovw2'))
    g = gaps(t0 - 0.2, time.monotonic())
    ev = ev_since(mark)
    sh(['ip', 'link', 'set', 'dev', 'wan0', 'mtu', '1500'], ns='r')
    ov('tick')
    m2 = (mtu('ovw1'), mtu('ovw2'))
    CUR['measured'] = {'mtu_pppoe': m1, 'mtu_back': m2, 'gap_ms': g['gap_ms']}
    check('WAN 1492 -> tunnels 1412 (VPN-OWN-108), same interfaces, no LAN gap', m1 == (1412, 1412)
          and kern()['links'] == k0['links'] and g['gap_ms'] <= 300 and 'VPN-OWN-108' in ev_codes(ev), mtu=m1, **g)
    check('WAN 1500 -> tunnels back to 1420', m2 == (1420, 1420), mtu=m2)
    check('LAN works, ISP leak counter unchanged', lan_ok() and leak() == l0, leak=leak() - l0)


@scenario('a-passive-liveness')
def s_a_passive():
    """А4 (lesson №1): the router's own probes through the carrier fail, but the tunnel carries LAN traffic (rx grows):
    the tunnel is alive (VPN-OWN-091), no switch, no server change."""
    l0 = leak()
    d = daemon_start()
    mark = ev_mark()
    # the carrier's server (sa1) drops the ICMP probes it decapsulates; the LAN's UDP flow (100 ms probe) still passes
    rc_nft, _o, err_nft = sh(['nft', '-f', '-'], ns='sa1',
                             stdin='table ip lab_a {\n chain lab_fw {\n  type filter hook forward priority 0; policy accept;\n'
                                   '  iifname "wg0" icmp type echo-request drop\n }\n}\n')
    time.sleep(15)
    ev = ev_since(mark)
    car = carrier_tunnel()
    st = status()
    sh(['nft', 'delete', 'table', 'ip', 'lab_a'], ns='sa1')
    daemon_stop(d)
    codes = ev_codes(ev)
    CUR['measured'] = {'codes': sorted(set(codes)), 'nft_rc': rc_nft, 'nft_err': err_nft.strip()[-200:],
                       'loss_t1': next((t.get('loss') for t in st.get('tunnels') or [] if t.get('tunnel') == 't1'), None)}
    check('probe fails but rx grows: VPN-OWN-091, the carrier stays (no switch / server change / restart)',
          'VPN-OWN-091' in codes and car == 't1' and not any(c in codes for c in ('VPN-OWN-034', 'VPN-OWN-012',
                                                                                  'VPN-OWN-065')),
          codes=sorted(set(codes)), carrier=car)
    check('LAN works, ISP leak counter unchanged', lan_ok() and leak() == l0, leak=leak() - l0)


@scenario('a-clock-unsynced-no-penalty')
def s_a_clock():
    """А2 (T4/R4): before NTP no failed handshake is evidence - no server is blocked (VPN-OWN-089); after the NTP flag
    the usual verdicts and blocks come back."""
    l0 = leak()
    try:
        os.remove(RAM + '/clock-synced')
    except OSError:
        pass
    mark = ev_mark()  # before the daemon: its first tick logs VPN-OWN-089
    d = daemon_start(clock='ntp', check_after=99, attempts_per_min=99, jitter=0)
    for s in SERVERS:  # every server silent: emergency server changes go on the whole time
        dead(s)
    time.sleep(35)
    ev1 = ev_since(mark)
    chrony_state('sync')  # a72d O3: the stand has chrony and no hotplug flag - chrony alone makes the clock synchronised
    mark2 = ev_mark()
    time.sleep(75)  # a verdict needs >= 11 s of one server's silence: two attempts with the rotation in between
    ev2 = ev_since(mark2)
    for s in SERVERS:
        dead(s, False)
    daemon_stop(d)
    chrony_state('unsync')
    c1, c2 = ev_codes(ev1), ev_codes(ev2)
    CUR['measured'] = {'codes_unsynced': sorted(set(c1)), 'codes_synced': sorted(set(c2))}
    # a12-80 kernel fix (the flaky «LAN back» of -80, lua default 2 of 3 runs): the daemon gets SIGTERM while every server keeps being
    # tried - an identity-change attempt of t1 can be in its handshake wait (diag of fix1-lua: ovw1 = sa1 0.0.0.0/0 never handshaken +
    # the attempt's sd1 peer without allowed-ips, handshaken). The one-shot `server t1 <current>` then answers VPN-OWN-014 (the MODEL is
    # unchanged) and the LAN stays on the half-changed interface. A process that died mid-plan is finished by the product's own
    # `resume` (VPN-OWN-037, ov_exec.resume); on the router the watchdog returns GL when the daemon dies - never these one-shot commands
    jr = json.load(open(RAM + '/journal.json')) if os.path.exists(RAM + '/journal.json') else {}
    phase = (jr.get('journal') or {}).get('phase') if isinstance(jr, dict) else None
    CUR['measured']['journal_at_stop'] = phase
    if phase in ('APPLYING', 'ROLLING-BACK'):
        CUR['measured']['peers_at_stop'] = wg_peers_named()
        ov('resume')
    check('unsynced: VPN-OWN-089 logged, failed server changes but NO block (VPN-OWN-056)',
          'VPN-OWN-089' in c1 and 'VPN-OWN-056' not in c1 and ('VPN-OWN-055' in c1 or 'VPN-OWN-012' in c1),
          codes=sorted(set(c1)))
    check('chrony synchronised (no flag file): verdicts and blocks again (VPN-OWN-056)', 'VPN-OWN-056' in c2, codes=sorted(set(c2)))
    lab_home()
    ok = lan_ok(30)
    if not ok:  # a12-80: the flaky «LAN back» of -80 - what the kernel has when it fails (evidence for the next look)
        CUR['measured']['diag'] = {'carrier': carrier_tunnel(), 'peers': wg_peers_named(), 'kern': kern(),
                                   'ctl': status().get('code')}
    check('LAN works again, ISP leak counter unchanged', ok and leak() == l0, leak=leak() - l0)


@scenario('a-all-silent-account-check')
def s_a_account():
    """А6/А7 (lessons №5/№7): every server silent - after 3 silent servers the key/account/WAN check
    (VPN-OWN-094/095): the silent servers are not blocked, the attempts slow down (no storm); a server back = LAN back."""
    l0 = leak()
    # the lab has 3 servers per tunnel INCLUDING the active one: 3 distinct silent candidates in a row cannot happen
    # here - the check opens after 2 (the mechanics); the storm guard is checked offline (session-budget-and-storm)
    d = daemon_start(check_after=2, attempts_per_min=99)
    mark = ev_mark()
    for s in SERVERS:
        dead(s)
    time.sleep(100)
    ev = ev_since(mark)
    codes = ev_codes(ev)
    i95 = next((i for i, l in enumerate(ev) if l.split()[1] == 'VPN-OWN-095'), None)
    after = ev[i95 + 1:] if i95 is not None else []
    tries_after = [l for l in after if l.split()[1] in ('VPN-OWN-055', 'VPN-OWN-012') and 'server=' in l]
    t_after = (float(after[-1].split()[0]) - float(ev[i95].split()[0])) if after else 0
    for s in SERVERS:
        dead(s, False)
    t_rev = time.monotonic()
    back = wait_transition(lambda: gaps(time.monotonic() - 1.0, time.monotonic())['lost'] == 0
                           and gaps(time.monotonic() - 1.0, time.monotonic())['sent'] >= 8, 180, 'lan-back', 0.5,
                           frm='all silent', to='a server', proto='wg')
    daemon_stop(d)
    CUR['measured'] = {'codes': sorted(set(codes)), 'tries_after_suspect': len(tries_after),
                       'window_after_suspect_s': round(t_after, 1), 'recovery_s': back}
    check('3 silent servers -> key/account/WAN check (VPN-OWN-094) -> suspect (VPN-OWN-095)',
          'VPN-OWN-094' in codes and 'VPN-OWN-095' in codes, codes=sorted(set(codes)))
    check('after the suspect verdict no server is blocked (no VPN-OWN-056)',
          i95 is not None and not any(l.split()[1] == 'VPN-OWN-056' for l in after),
          blocked=[l for l in after if l.split()[1] == 'VPN-OWN-056'][:3])
    check('no storm: at most 1 server attempt per started 30 s after the suspect verdict',
          i95 is not None and len(tries_after) <= int(t_after // 27) + 1, tries=len(tries_after), seconds=round(t_after, 1))
    check('servers back -> LAN back by itself (within the growing pause)', back is not None, seconds=back)
    lab_home()
    settings()
    check('ISP leak counter unchanged', leak() == l0, leak=leak() - l0)


def dead_ip(ip, on=True):
    sh(['nft', ('add' if on else 'delete'), 'element', 'inet', 'lab_isp', 'dead', '{', ip, '}'], ns='net')


WALK_EXTRA = ['sw%d' % i for i in range(1, 8)]  # lab_net.sh: 10.21.0.2 .. 10.27.0.2, identity i1


@scenario('walk-ten-servers')
def s_walk_ten():
    """a12-72e FIX (stage V 24.11 08:19-08:36: blocks 1-5 OK, at the 6th the module retried the just failed s5/s6/s9, VPN-OWN-094 ->
    095, s10..s15 never tried, the LAN dead 257 + 156 s). The pair carrier t1 gets a list of 10 servers; its server is blocked one
    after another (like the stand): every block must move t1 to a server NOT failed yet (no attempt on a failed one, no
    key/account check while one is left), the pair stays on t1; the 10th block (every t1 server failed) moves the pair to t2 at once."""
    l0 = leak()
    if json.load(open(CONF + '/mode.json'))['mode'] != 'on':
        ov('enable')
    lab_home()  # a12-80 flake: t1 starts on a server that no other tunnel of identity i1 used a moment ago (lab_home)
    orig = open(CONF + '/model.json').read()
    m = json.loads(orig)
    t1 = next(t for t in m['tunnels'] if t['id'] == 't1')
    act = next(s for s in m['servers'] if s['id'] == t1['active'])
    others = {next((s['host'] for s in m['servers'] if s['id'] == t['active']), None) for t in m['tunnels'] if t['id'] != 't1'}
    usable = [x for x in t1['servers'] if any(s['id'] == x and s.get('usable') and re.match(r'[0-9.]+$', s.get('host') or '')
                                              and s['host'] not in others for s in m['servers'])]
    for i, name in enumerate(WALK_EXTRA[:max(0, 10 - len(usable))]):
        s = dict(act)
        s.update({'id': 'w%d' % (i + 1), 'host': '10.2%d.0.2' % (i + 1), 'port': 51820, 'pub': pub(name), 'usable': True})
        m['servers'].append(s)
        t1['servers'].append(s['id'])
    open(CONF + '/model.json', 'w').write(json.dumps(m))
    n_list = len([x for x in t1['servers'] if any(s['id'] == x and s.get('usable') and re.match(r'[0-9.]+$', s.get('host') or '')
                                                  and s['host'] not in others for s in m['servers'])])
    # a12-72e merge: the storm guard (6 attempts per minute, VPN-OWN-098) is ON (the default) - an attempt on an untried server of the
    # failed carrier's channel is never held by it (Ф6 gate(..., walk)); the lab blocks the next server ~7 s after the previous one
    # a12-80: the strict core rule - bridge OFF (the bridge ON keeps the walk in the background: `bridge-walk-wg`)
    m0 = ev_mark()  # a12-80 flake: from BEFORE the daemon starts (its first ticks run inside daemon_start's 4 s)
    d = daemon_start(server_first='on', check_after=3, jitter=0, block_steps=[1800], warm='off', bridge='off')
    mark = ev_mark()
    blocked, steps = [], []
    try:
        lan_ok()
        e0 = ev_since(m0)  # a12-80 flake: the walk must start with a fresh list - no server change before the first block
        moved = [l for l in e0 if l.split()[1] in ('VPN-OWN-012', 'VPN-OWN-055', 'VPN-OWN-034')]
        check('lab precondition: t1 carries on its start server before the first block (no change yet)', not moved,
              moved=moved[:3], carrier=carrier_endpoint())
        for step in range(n_list):
            ep = carrier_endpoint()
            ip = ep.split(':')[0] if ep else None
            if ip is None or carrier_tunnel() != 't1':
                break
            t0 = time.monotonic()
            dead_ip(ip)
            blocked.append(ip)
            if step < n_list - 1:
                # a12-80 flake: the pair leaving t1 ends the wait too (the step then says carrier t2 at once, never the later
                # background retry of t1 that made a 4 s walk end look like 27.5 s)
                took = wait_for(lambda: carrier_tunnel() != 't1' or (
                    carrier_endpoint() is not None and carrier_endpoint().split(':')[0] not in blocked
                    and gaps(time.monotonic() - 1.0, time.monotonic())['lost'] == 0), hang_cap(60), 0.5)
                steps.append({'step': step + 1, 'from': ip, 'to': (carrier_endpoint() or ':').split(':')[0], 'seconds': took,
                              'carrier': carrier_tunnel()})
                duration('server-change' if carrier_tunnel() == 't1' else 'walk-end-to-other', took, frm=ip, to=steps[-1]['to'],
                         proto='wg', step=step + 1, cap=hang_cap(60), old_limit=60)
                if took is None:
                    break
                time.sleep(3)  # the LAN runs on the new server a moment (the stand: the next block came after ~40 s)
            else:
                took = wait_transition(lambda: carrier_tunnel() == 't2'
                                       and gaps(time.monotonic() - 1.0, time.monotonic())['lost'] == 0, 20, 'walk-end-to-other', 0.5,
                                       frm=ip, to='t2', proto='wg->wg', step=step + 1)
                steps.append({'step': step + 1, 'from': ip, 'to': 't2', 'seconds': took, 'carrier': carrier_tunnel()})
        ev = ev_since(mark)
    finally:
        for ip in blocked:
            dead_ip(ip, False)
        daemon_stop(d)
    codes = ev_codes(ev)
    rolled = [l for l in ev if l.split()[1] in ('VPN-OWN-055', 'VPN-OWN-012') and 'ROLLED-BACK' in l]  # Н5: 012 since the fix
    CUR['measured'] = {'servers': n_list, 'steps': steps, 'rolled_back': len(rolled), 'codes': sorted(set(codes))}
    inner = [s for s in steps if s['to'] != 't2']
    check('the carrier channel has 10 servers in the lab', n_list == 10, servers=n_list)
    check('9 blocks one after another: each time a new server of t1 carries (measured; hang cap %d s)' % hang_cap(60),
          len(inner) == n_list - 1 and all(s['seconds'] is not None and s['carrier'] == 't1' for s in inner), steps=steps)
    check('never a server that failed before (every new carrier is a server not blocked yet)',
          len({s['to'] for s in inner}) == len(inner) and not any(s['to'] in blocked[:i + 1] for i, s in enumerate(inner)),
          steps=steps)
    check('no failed attempt at all (no attempt on a blocked server while an untried one is left)', not rolled,
          rolled=rolled[:3])
    check('no key/account check and no pause (no VPN-OWN-094 / 095)', 'VPN-OWN-094' not in codes and 'VPN-OWN-095' not in codes,
          codes=sorted(set(codes)))
    i34 = next((i for i, l in enumerate(ev) if l.split()[1:2] == ['VPN-OWN-034']), len(ev))
    check('a12-72e merge: the storm guard (ON) never held the walk (no VPN-OWN-098 before the pair moved)',
          'VPN-OWN-098' not in ev_codes(ev[:i34]), codes=sorted(set(ev_codes(ev[:i34]))))
    i159 = next((i for i, l in enumerate(ev) if l.split()[1:2] == ['VPN-OWN-159']), None)
    check('the 10th block (every t1 server failed): the walk ends (VPN-OWN-159) and only then the pair moves to t2 (measured)',
          steps and steps[-1]['to'] == 't2' and steps[-1]['seconds'] is not None and i159 is not None and i159 < i34 < len(ev),
          last=steps[-1] if steps else None, i159=i159, i34=i34)
    # back as before: t1 on its first server, the pair on t1, the lab model without the extra servers
    lab_home()
    cur = json.loads(open(CONF + '/model.json').read())
    o = json.loads(orig)
    ok_back = next(t for t in cur['tunnels'] if t['id'] == 't1')['active'] == next(t for t in o['tunnels'] if t['id'] == 't1')['active']
    if ok_back:
        open(CONF + '/model.json', 'w').write(orig)
    settings()
    check('back to the lab model (t1 on its first server, the pair on t1)', ok_back and carrier_tunnel() == 't1')
    check('ISP leak counter unchanged', leak() == l0, leak=leak() - l0)


@scenario('persist-walk-power-cut')
def s_persist_walk():
    """a12-96 (owner 27.11 ~16:40 «чтобы информация сохранялась и не терялась при прерываниях»): a POWER CUT in the middle of the golden
    walk of the WG carrier t1 (bridge off). Three servers of t1 are blocked one after another (each time t1 moves to a new one); the walk
    memory must be on flash (walk-state.json) within the write gap; then the daemon is SIGKILLed, our kernel objects and the RAM are gone
    (power_cut_kernel), the init script and the daemon start again WITHOUT removing the flash file: the daemon restores the memory before its
    boot (VPN-OWN-333, the three servers in ctl.json failed_at of t1); the next block moves t1 to a server never tried, and no attempt goes
    to a server blocked before the cut (no rolled-back change onto it)."""
    l0 = leak()
    if json.load(open(CONF + '/mode.json'))['mode'] != 'on':
        ov('enable')
    lab_home()
    orig = open(CONF + '/model.json').read()
    m = json.loads(orig)
    t1 = next(t for t in m['tunnels'] if t['id'] == 't1')
    act = next(s for s in m['servers'] if s['id'] == t1['active'])
    for i, name in enumerate(WALK_EXTRA[:5]):  # five more servers of t1 (identity i1, lab_net.sh 10.21.0.2 ..)
        s = dict(act)
        s.update({'id': 'w%d' % (i + 1), 'host': '10.2%d.0.2' % (i + 1), 'port': 51820, 'pub': pub(name), 'usable': True})
        m['servers'].append(s)
        t1['servers'].append(s['id'])
    open(CONF + '/model.json', 'w').write(json.dumps(m))
    kw = dict(server_first='on', check_after=3, jitter=0, block_steps=[1800], warm='off', bridge='off')
    d = daemon_start(**kw)
    blocked, steps, saved, ctl, ev = [], [], None, None, []
    try:
        lan_ok()
        for step in range(3):
            ep = carrier_endpoint()
            ip = ep.split(':')[0] if ep else None
            if ip is None or carrier_tunnel() != 't1':
                break
            dead_ip(ip)
            blocked.append(ip)
            took = wait_for(lambda: carrier_tunnel() == 't1' and carrier_endpoint() is not None
                            and carrier_endpoint().split(':')[0] not in blocked
                            and gaps(time.monotonic() - 1.0, time.monotonic())['lost'] == 0, hang_cap(60), 0.5)
            steps.append({'step': step + 1, 'from': ip, 'to': (carrier_endpoint() or ':').split(':')[0], 'seconds': took})
            if took is None:
                break
            time.sleep(3)
        time.sleep(7)  # the urgent write gap (ov_persist.URGENT_GAP 5 s) + a tick
        saved = _json_or_none(CONF + '/' + WALK_FILE)
        want = sorted(x for x in (sid(ip) for ip in blocked) if x)
        on_flash = sorted(((saved or {}).get('ctl') or {}).get('failed_at', {}).get('t1', {}))
        check('the walk memory is on flash before the cut: every blocked server of t1 is in walk-state.json',
              len(want) == 3 and set(want) <= set(on_flash), want=want, on_flash=on_flash, steps=steps)
        # the power goes: the daemon dies without a clean stop, our kernel objects and the RAM are gone
        d.kill()
        d.wait()
        power_cut_kernel()
        ov('early')
        sh(['ip', 'link', 'set', 'br-lan', 'up'], ns='r')
        mark = ev_mark()
        d = daemon_start(keep_walk=True, **kw)
        up = lan_ok(40)
        ctl = _json_or_none(RAM + '/ctl.json') or {}
        boot_ev = ev_since(mark)
        r333 = [l for l in boot_ev if l.split()[1:2] == ['VPN-OWN-333']]
        restored = sorted((ctl.get('failed_at') or {}).get('t1', {}))
        check('after the boot the daemon restored the walk memory from flash (VPN-OWN-333, the blocked servers tried)',
              bool(r333) and set(want) <= set(restored) and up, line=r333[:1], restored=restored, lan=up)
        ep = carrier_endpoint()
        ip = ep.split(':')[0] if ep else None
        check('the boot kept t1 on its last live server (model.json on flash)', ip is not None and ip not in blocked
              and carrier_tunnel() == 't1', carrier=ep, tunnel=carrier_tunnel())
        if ip is not None and ip not in blocked:
            mark2 = ev_mark()
            dead_ip(ip)
            blocked.append(ip)
            took = wait_for(lambda: carrier_tunnel() == 't1' and carrier_endpoint() is not None
                            and carrier_endpoint().split(':')[0] not in blocked, hang_cap(60), 0.5)
            to = (carrier_endpoint() or ':').split(':')[0]
            steps.append({'step': 'after-boot', 'from': ip, 'to': to, 'seconds': took})
            ev = ev_since(mark2)
            check('the first block after the boot moves t1 to a server never tried (measured)', took is not None and to not in blocked,
                  step=steps[-1])
            before = [sid(x) for x in blocked[:3]]
            tried_again = [l for l in ev if l.split()[1:2] in (['VPN-OWN-012'], ['VPN-OWN-055'])
                           and any(('to=%s' % x) in l or ('server=%s' % x) in l for x in before if x)]
            check('no attempt after the boot on a server blocked before the cut', not tried_again, lines=tried_again[:3])
    finally:
        for ip in blocked:
            dead_ip(ip, False)
        daemon_stop(d)
    CUR['measured'] = {'steps': steps, 'on_flash': ((saved or {}).get('ctl') or {}).get('failed_at'), 'codes': sorted(set(ev_codes(ev)))}
    lab_home()
    cur = json.loads(open(CONF + '/model.json').read())
    o = json.loads(orig)
    if next(t for t in cur['tunnels'] if t['id'] == 't1')['active'] == next(t for t in o['tunnels'] if t['id'] == 't1')['active']:
        open(CONF + '/model.json', 'w').write(orig)
    settings()
    check('ISP leak counter unchanged through the cut', leak() == l0, leak=leak() - l0)


@scenario('restore-slow-gl-tunnel')
def s_restore_slow():
    """a12-72e FIX (stage V 24.11 08:45 / 08:53: «Вернуть управление GL» rolled back twice - GL's OpenVPN clients up in 3 s, its
    WireGuard client never within the 30 s wait -> VPN-OWN-038 -> 139). (1) every GL client stays down: the wait gives up after 120 s
    and the return rolls back (the LAN never left our tunnels, mode on); (2) wgclient1 never comes up, wgclient2 at once: after 60 s
    the return completes (VPN-OWN-162 late=wgclient1), no rollback, GL's failover hotplug back only after the wait, our objects gone."""
    l0 = leak()
    if json.load(open(CONF + '/mode.json'))['mode'] != 'on':
        ov('enable')
    store = LAB + '/gl/store.json'

    def slow(v):
        st = json.load(open(store))
        st['slow'] = v
        json.dump(st, open(store, 'w'))
    # (1) nothing comes up
    slow({'wgclient1': -1, 'wgclient2': -1})
    t0 = time.monotonic()
    rc, out1, _ = ov('restore', 'lab', timeout=300)
    t1 = time.monotonic()
    g1 = gaps(t0 + 2, t1 - 1)
    mode1 = json.load(open(CONF + '/mode.json'))['mode']
    k1 = kern()
    check('(1) no GL client up: the wait ends at 120 s, VPN-OWN-038 -> 139, the mode stays on',
          'VPN-OWN-139' in out1 and mode1 == 'on' and 115 <= t1 - t0 <= 200, seconds=round(t1 - t0, 1), out=out1.strip()[-300:])
    check('(1) our tunnels and kill switch kept, the LAN carried during the whole wait', k1['links'] and k1['nft'] and g1['lost'] <= 2,
          **g1)
    check('(1) GL off again (its hotplug moved out again)', not os.path.exists(GL_HP))
    # (2) the WireGuard client of GL never comes up, the other one at once (the stand: OpenVPN in 3 s, wgclient never)
    slow({'wgclient1': -1})
    t0 = time.monotonic()
    calls0 = len(open(store + '.calls').read().split('\n'))
    rc, out2, _ = ov('restore', 'lab', timeout=300)
    t2 = time.monotonic()
    k2 = kern()
    calls = [json.loads(l) for l in open(store + '.calls').read().split('\n')[calls0 - 1:] if l.strip()]
    mode2 = json.load(open(CONF + '/mode.json'))['mode']
    m162 = re.search(r'VPN-OWN-162 .*late=([a-z0-9,]+)', out2)
    # a12-80 (F80-1): after GL_ROUTE_ALL s one GL client up is enough (162); then the return waits up to GL_PATH_WAIT s more for GL's LAN
    # path (default route in the client's table, the mark rule, GL's firewall: VPN-OWN-058 lan_path / lan_path_s). The lab's GL stub
    # builds no table for its clients (lan_path_miss=...:table), so here that wait always runs out: the window follows both constants
    mp = re.search(r'lan_path=([a-z]+) lan_path_s=([0-9]+)', out2)
    lo, hi = P_PLAN.GL_ROUTE_ALL - 5, P_PLAN.GL_ROUTE_ALL + P_PLAN.GL_PATH_WAIT + 40
    CUR['measured'].update({'restore2_s': round(t2 - t0, 1), 'gl_route_all': P_PLAN.GL_ROUTE_ALL, 'gl_path_wait': P_PLAN.GL_PATH_WAIT,
                            'lan_path': mp.group(1) if mp else None, 'lan_path_s': int(mp.group(2)) if mp else None})
    check('(2) one GL client up: the return completes after GL_ROUTE_ALL=%d s (VPN-OWN-162 late=wgclient1) + the GL LAN path wait '
          '(<= GL_PATH_WAIT=%d s, VPN-OWN-058 lan_path), no 038 / 139' % (P_PLAN.GL_ROUTE_ALL, P_PLAN.GL_PATH_WAIT),
          mode2 == 'off' and m162 is not None and m162.group(1) == 'wgclient1' and 'VPN-OWN-139' not in out2
          and 'VPN-OWN-038' not in out2 and lo <= t2 - t0 <= hi and mp is not None
          and int(mp.group(2)) <= P_PLAN.GL_PATH_WAIT + 2, seconds=round(t2 - t0, 1), window=[lo, hi], out=out2.strip()[-400:])
    check('(2) our objects gone (no ovw, no rules, no table), GL failover hotplug back',
          not k2['links'] and not k2['rules'] and not k2['nft'] and os.path.exists(GL_HP), k=k2)
    st = json.load(open(store))
    check('(2) GL running, route policy back (option 1, rules), vpn-client start before the wait',
          st['running'] and st['uci']['route_policy']['global'].get('enabled') == '1' and rule6000(),
          calls=[c[:3] for c in calls][-8:])
    slow({})
    check('ISP leak counter unchanged', leak() == l0, leak=leak() - l0)


NFT_SHIM = r"""#!/usr/bin/env python3
# a72c profile GL 21.02: the nft of the stock firmware (0.9.6: kmod-nft-core only, nftables-nojson). Everything it can do goes to the
# real nft; what the stand showed it cannot do (stage V, nftfeat.sh) fails the same way: -j, nat chains, masquerade, redirect, fib.
import os
import re
import sys
args = sys.argv[1:]


def log(kind):
    try:
        with open('/lab/gl21/nft.log', 'a') as f:
            f.write('%s %s\n' % (kind, ' '.join(args)[:160]))
    except OSError:
        pass


if any(a in ('-j', '--json') or (a.startswith('-') and not a.startswith('--') and 'j' in a[1:]) for a in args):
    log('JSON')
    sys.stderr.write('Error: JSON support not compiled-in\n')
    sys.exit(1)
text = ' '.join(args)
for i, a in enumerate(args):
    if a in ('-f', '--file') and i + 1 < len(args):
        try:
            with open(args[i + 1]) as f:
                text += '\n' + f.read()
        except OSError:
            pass
if re.search(r'type nat |masquerade|redirect to|\bfib\b', text):
    log('REJECT')
    sys.stderr.write('Error: Could not process rule: No such file or directory\n')
    sys.exit(1)
log('OK')
os.execv('/usr/sbin/nft', ['nft'] + args)
"""
WRAP = r"""#!/bin/sh
# a72c profile GL 21.02: the command runs in its own mount namespace whose /dev has NO /dev/stdin and NO /dev/fd (the stock firmware
# has neither), with the nft of the firmware first in PATH
exec unshare -m sh -c '
mkdir -p /lab/gl21/realdev && mount --bind /dev /lab/gl21/realdev || exit 126
mount -t tmpfs -o mode=755,size=1m tmpfs /dev || exit 126
for n in null zero full random urandom tty; do : > /dev/$n; mount --bind /lab/gl21/realdev/$n /dev/$n || exit 126; done
# a12-72e Ф6: the firmware HAS /dev/net/tun (kmod-tun, GL runs openvpn): our openvpn processes need it too
if [ -e /lab/gl21/realdev/net/tun ]; then mkdir -p /dev/net && : > /dev/net/tun && mount --bind /lab/gl21/realdev/net/tun /dev/net/tun || exit 126; fi
export PATH=/lab/gl21/bin:$PATH
exec "$@"' sh "$@"
"""


def gl21_log():
    try:
        return open(GL21 + '/nft.log').read().split('\n')
    except OSError:
        return []


def ipt_nat():
    rc, out, _ = sh(['iptables-save', '-t', 'nat'], ns='r')
    # the counters of the chains move with every packet, the comment lines carry the time
    return ''.join(re.sub(r'\[[0-9]+:[0-9]+\]', '', l) + '\n' for l in out.splitlines() if not l.startswith('#'))


@scenario('gl21-environment')
def s_gl21_env():
    """The profile itself behaves like the stand (private/ownvpn/stage-v-72/nftfeat.sh): no /dev/stdin, nft without JSON, without nat
    chains / masquerade / redirect / fib, with filter / route / mark / sets / @th / maxseg; iptables-legacy has the nat table."""
    def w(*argv, stdin=None):
        return sh(['sh', GL21 + '/wrap.sh'] + list(argv), ns='r', stdin=stdin)
    rc, out, _ = w('sh', '-c', 'ls /dev/stdin /dev/fd 2>&1')
    check('no /dev/stdin and no /dev/fd for the module', rc != 0 and 'No such file' in out, out=out.strip()[:100])
    rc, out, err = w('nft', '-j', 'list', 'ruleset')
    check('nft -j fails like nftables-nojson', rc == 1 and 'JSON support not compiled-in' in err, err=err.strip()[:80])
    for what, text in (('nat chain', 'add table inet gl21t\nadd chain inet gl21t p { type nat hook postrouting priority 100; policy accept; }\n'),
                       ('masquerade', 'add table inet gl21t\nadd chain inet gl21t p { type filter hook postrouting priority 100; }\nadd rule inet gl21t p oifname "x" masquerade\n'),
                       ('fib', 'add table inet gl21t\nadd chain inet gl21t p { type filter hook prerouting priority -300; }\nadd rule inet gl21t p fib saddr type local drop\n')):
        open(LAB + '/gl21/t.nft', 'w').write(text)
        rc, out, err = w('nft', '-c', '-f', LAB + '/gl21/t.nft')
        check('nft -c refuses: ' + what, rc == 1, err=err.strip()[:80])
    open(LAB + '/gl21/t.nft', 'w').write('add table inet gl21t\nadd chain inet gl21t f { type filter hook forward priority -5; }\n'
                                         'add set inet gl21t s { type ipv4_addr; flags timeout; }\n'
                                         'add rule inet gl21t f iifname "br-lan" meta mark & 0x00ff0000 == 0 ip daddr @s meta mark set 0x20000\n'
                                         'add rule inet gl21t f oifname "x" tcp flags syn tcp option maxseg size set rt mtu\n'
                                         'add rule inet gl21t f meta iif 0 udp sport 5361 counter drop\n')
    rc, out, err = w('nft', '-c', '-f', LAB + '/gl21/t.nft')
    check('nft -c accepts filter / mark / sets / maxseg / meta iif 0', rc == 0, err=err.strip()[:120])
    rc, out, err = w('iptables', '-t', 'nat', '-S')
    check('iptables-legacy has the nat table', rc == 0, err=err.strip()[:80])
    open(GL21 + '/nft.log', 'w').close()  # the probes above are the suite's own: the log of the module starts here


@scenario('gl21-nat-path')
def s_gl21_nat():
    """The data plane without nft nat / fib: the status names the backend; masquerade + DNS redirect sit in OUR iptables chains, the nft
    table has no nat chain and no fib; no command of the module ever used `nft -j` or a rejected nat/fib text outside the detection."""
    st = status()
    check('status: the firewall backend is iptables (feature detection)', st.get('fw') == 'ipt', fw=st.get('fw'))
    rc, text, _ = sh(['nft', 'list', 'table', 'inet', 'homensai_ov'], ns='r')
    check('nft table: no nat chain, no masquerade, no redirect, no fib', 'type nat' not in text and 'masquerade' not in text
          and 'redirect' not in text and 'fib ' not in text and 'hv_ov_leak' in text)
    check('anti-spoof without fib: the loopback is the exception', 'hv_ov_spoof' in text and '"lo"' in text.split('hv_ov_spoof')[0].split('\n')[-1])
    nat = ipt_nat()
    check('iptables nat: our chains with MASQUERADE for both tunnels and the :53 redirect',
          '-A HV_OV_POST -o ovw1 -j MASQUERADE' in nat and '-A HV_OV_POST -o ovw2 -j MASQUERADE' in nat
          and '--dport 53 -j REDIRECT --to-ports' in nat, nat=[l for l in nat.split('\n') if 'HV_OV' in l])
    check('one jump from PREROUTING and one from POSTROUTING (position 1)', '-A PREROUTING -j HV_OV_DNS' in nat
          and '-A POSTROUTING -j HV_OV_POST' in nat and nat.count('-j HV_OV_DNS') == 1 and nat.count('-j HV_OV_POST') == 1)
    check('masquerade carries the LAN traffic (the ISP side saw only tunnel traffic)', lan_ok())
    log = gl21_log()
    bad = [l for l in log if l.startswith('JSON')]
    rej = [l for l in log if l.startswith('REJECT') and ' -c ' not in l]
    check('the module never called `nft -j`', not bad, calls=bad[:3])
    check('nothing but the detection (nft -c) was refused by the firmware nft', not rej, calls=rej[:3])
    ev = open(RAM + '/events.log').read()
    check('event VPN-OWN-153 names the chosen backend', 'VPN-OWN-153 backend=iptables' in ev)


@scenario('gl21-daemon-restart-keeps-tunnels')
def s_gl21_daemon_restart():
    """a72d O5 (stand run 24.11: VPN-OWN-051 came after 44 s): the daemon that starts on LIVE tunnels (the service start right after the
    enable, a respawn) goes straight to the full state: no pair-only plan, so no tunnel (lanes included) goes down and nothing is built
    again with a new handshake wait."""
    before = kern()['links']
    ev0 = len(open(RAM + '/events.log').read())
    t0 = time.monotonic()
    d = daemon_start()
    time.sleep(6)
    g = gaps(t0, time.monotonic())
    daemon_stop(d)
    new = open(RAM + '/events.log').read()[ev0:]
    kinds = re.findall('VPN-OWN-020 kind=([a-z-]+)', new)
    check('the daemon boot found the live tunnels (kept)', 'kept=true' in new, new=new[-300:])
    check('no pair-only plan (boot-pair) at all', 'boot-pair' not in kinds, kinds=kinds)
    check('every tunnel is the same interface as before (none was taken down and rebuilt)', kern()['links'] == before, before=before, after=kern()['links'])
    check('no LAN packet lost during the daemon start', g['lost'] == 0, **g)


@scenario('gl21-forward-and-dns')
def s_gl21_fwd_dns():
    """a72d O1/O2 (stand run 24.11): with GL's fw3-like FORWARD (policy DROP, ends in `reject`, no zone for ovw*) and GL's raw table
    (client DNS into a conntrack zone) the LAN has internet through the tunnels and DNS is answered - because of our own chains
    HV_OV_FWD (before GL's last rule, GL's block rules still in front) and HV_OV_RAW (first in raw PREROUTING). Proven against the
    -72c code with the same lab: LAN dead / DNS unanswered."""
    mine = ipt_mine()
    check('all four own chains and four jumps exist', len([l for l in mine if ' -N ' in l or l.split(' ')[1].startswith(':')]) == 4
          and len([l for l in mine if ' -j HV_OV_' in l and ' -A ' in (' ' + l)]) == 4, mine=mine[:12])
    fw = forward_rules()
    idx = [i for i, l in enumerate(fw) if l == '-A FORWARD -j HV_OV_FWD']
    check('FORWARD: exactly one jump, directly BEFORE GL last rule (`reject`)', len(idx) == 1 and idx[0] == len(fw) - 2
          and fw[-1] == '-A FORWARD -j reject', forward=fw)
    check('GL block rules stand in front of ours (parental_control, the MAC-block stand-in)', fw[0] == '-A FORWARD -j parental_control'
          and '-A FORWARD -s 192.168.8.77/32 -j DROP' in fw[:idx[0] if idx else 0], forward=fw)
    rc, text, _ = sh(['iptables', '-t', 'raw', '-S', 'PREROUTING'], ns='r')
    raw = [l for l in text.split(chr(10)) if l.startswith('-A PREROUTING')]
    check('raw PREROUTING: our DNS accept is the FIRST rule (before GL ct-zone rule)', raw[:1] == ['-A PREROUTING -j HV_OV_RAW'] and len(raw) == 2, raw=raw)
    check('LAN -> tunnel works through GL FORWARD (the ISP side saw tunnel traffic only)', lan_ok())
    rc, out, _ = sh(['ping', '-c', '1', '-W', '3', '-I', '192.168.8.100', '198.51.100.1'], ns='lan')
    check('a NEW LAN connection (ping) reaches the target through the tunnel', rc == 0, out=out.strip()[-120:])
    rc, out, _ = sh(['ping', '-c', '1', '-W', '2', '-I', '192.168.8.77', '198.51.100.1'], ns='lan')
    check('the source GL blocks stays blocked (our accept does not bypass GL block list)', rc != 0, rc=rc)
    t0 = time.monotonic()
    time.sleep(3)
    g = dgaps(t0, time.monotonic())
    check('DNS (client -> any resolver) is answered by the module resolver through GL ct-zone rule: no answer lost', g['sent'] >= 20 and g['lost'] == 0, **g)


@scenario('gl21-firewall-reload-heals')
def s_gl21_reload():
    """GL's firewall reload flushes the nat table (our chains and jumps go): the next tick sees the nat part not hooked and repairs it."""
    l0 = leak()
    sh(['iptables', '-t', 'nat', '-F'], ns='r')
    sh(['iptables', '-t', 'nat', '-X'], ns='r')
    check('nat table flushed (our chains gone)', 'HV_OV' not in ipt_nat())
    rc, out, _ = ov('tick')
    nat = ipt_nat()
    check('one tick repairs the nat part (chains, rules, both jumps)', '-A HV_OV_POST -o ovw1 -j MASQUERADE' in nat
          and '-A PREROUTING -j HV_OV_DNS' in nat and '-A POSTROUTING -j HV_OV_POST' in nat, out=out.strip()[-200:])
    check('LAN works again, the ISP leak counter did not move', lan_ok() and leak() == l0, leak=leak() - l0)
    before = ipt_nat()
    ov('tick')
    after = ipt_nat()
    check('a second tick changes nothing (idempotent)', after == before, diff=[l for l in after.splitlines() if l not in before.splitlines()][:6],
          lost=[l for l in before.splitlines() if l not in after.splitlines()][:6])
    sh(['iptables', '-t', 'nat', '-D', 'POSTROUTING', '-j', 'HV_OV_POST'], ns='r')
    rc, out, _ = ov('tick')
    check('only a missing jump is repaired too', '-A POSTROUTING -j HV_OV_POST' in ipt_nat() and ipt_nat().count('-j HV_OV_POST') == 1)
    # a72d O1/O2: fw3 rebuilds FORWARD and raw PREROUTING (our two jumps there are gone, our chains stay) and the nat table
    before = ipt_mine()
    sh(['iptables', '-t', 'nat', '-F'], ns='r')
    sh(['iptables', '-t', 'nat', '-X'], ns='r')
    rc, _o, err = fw3_like()
    check('fw3 rebuild of FORWARD / raw / nat: our jumps are gone, the chains of the filter / raw tables stay',
          rc == 0 and not any(' -j HV_OV_' in l and ' -A ' in (' ' + l) and not l.split(' ')[1].startswith('-A HV_OV') for l in ipt_mine()), err=err.strip()[:100])
    rc, out, _ = ov('tick')
    after = ipt_mine()
    check('one tick repairs all four jumps and every rule (the same own part as before the reload)', after == before,
          extra=[l for l in after if l not in before][:6], missing=[l for l in before if l not in after][:6], out=out.strip()[-160:])
    fw = forward_rules()
    check('FORWARD again: our jump directly before GL last rule', fw[-2:] == ['-A FORWARD -j HV_OV_FWD', '-A FORWARD -j reject'], forward=fw[-3:])
    check('LAN works again after the fw3 rebuild', lan_ok() and leak() == l0, leak=leak() - l0)
    t0 = time.monotonic()
    time.sleep(2.5)
    g = dgaps(t0, time.monotonic())
    check('DNS answered again after the fw3 rebuild', g['sent'] >= 15 and g['lost'] == 0, **g)
    before = ipt_mine()
    ov('tick')
    check('and a second tick changes nothing', ipt_mine() == before)


GL_STANDIN_LOG = LAB + '/gl-dnsmasq.log'
# a12-82: GL's own dnsmasq on the router (port 53 of its LAN addresses, IPv4 and IPv6): it would answer through the WAN - every query it
# receives is logged (the source address); it answers by echoing the query (an answer is an answer for the client)
GL_STANDIN = ("import socket,threading\n"
              "def srv(fam,addr):\n"
              " s=socket.socket(fam,socket.SOCK_DGRAM);s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind((addr,53))\n"
              " while True:\n"
              "  d,a=s.recvfrom(4096);open(%r,'a').write(a[0]+'\\n');s.sendto(d,a)\n"
              "threading.Thread(target=srv,args=(socket.AF_INET6,'fd08::1'),daemon=True).start()\n"
              "srv(socket.AF_INET,'192.168.8.1')\n") % GL_STANDIN_LOG


def lan_ask(addr, six=False, port=53):
    """One DNS query from the LAN client -> True when ANY answer came back within 1.5 s."""
    code = ("import socket\ns=socket.socket(socket.AF_INET6 if %r else socket.AF_INET,socket.SOCK_DGRAM);s.settimeout(1.5)\n"
            "s.sendto(bytes.fromhex(%r),(%r,%d))\ntry:\n s.recvfrom(4096);print('yes')\nexcept Exception:\n print('no')\n"
            % (six, dns_q('example.com').hex(), addr, port))
    rc, out, _ = sh(['python3', '-c', code], ns='lan')
    return out.strip() == 'yes'


def standin_seen():
    try:
        return len(open(GL_STANDIN_LOG).read().split())
    except OSError:
        return 0


def our_rules():
    rc, out, _ = sh(['ip', '-4', 'rule', 'show'], ns='r')
    return sorted(l.strip() for l in out.splitlines() if l.split(':')[0].strip().isdigit() and 5200 <= int(l.split(':')[0]) <= 5299)


@scenario('a82-dns-deny-and-rules')
def s_a82_dns_deny():
    """a12-82 (Fable review of -81). A81-01: under the iptables backend (GL 4.11, MT3000) the DNS redirect lives in iptables nat (IPv4
    only) and GL's firewall reload flushes it; the deny in our nft chain `input` (untouched by fw3) drops every LAN query that reaches
    the router with port 53 still on it - GL's dnsmasq (here a stand-in that logs) never gets it, so nothing goes out through the WAN.
    The daemon's repair of the redirect is MEASURED (no time limit). A81-04: our ip rules deleted (netifd flush) -> one tick puts back
    exactly the same rules and says VPN-OWN-213."""
    open(GL_STANDIN_LOG, 'w').close()
    gl = subprocess.Popen(['ip', 'netns', 'exec', 'r', 'python3', '-c', GL_STANDIN])
    PROCS.append(gl)
    time.sleep(0.8)
    l0 = leak()
    ok4 = lan_ask('192.168.8.1')
    check('redirect in place: LAN IPv4 DNS to the router is answered by the module resolver, GL dnsmasq saw nothing',
          ok4 and standin_seen() == 0, answered=ok4, gl_seen=standin_seen())
    c0 = nft_counter('hv_ov_dns53') or 0
    ok6 = lan_ask('fd08::1', six=True)
    check('IPv6 LAN DNS to the router (never redirected under iptables): no answer, GL dnsmasq saw nothing, counted by our deny',
          not ok6 and standin_seen() == 0 and (nft_counter('hv_ov_dns53') or 0) > c0, answered=ok6, gl_seen=standin_seen(),
          deny=nft_counter('hv_ov_dns53'))
    sh(['iptables', '-t', 'nat', '-F'], ns='r')  # GL's firewall reload (fw3 rebuilds nat: our redirect chain and jump are gone)
    sh(['iptables', '-t', 'nat', '-X'], ns='r')
    c1 = nft_counter('hv_ov_dns53') or 0
    gone = lan_ask('192.168.8.1')
    check('redirect flushed: LAN IPv4 DNS to the router is DROPPED by our deny, never answered by GL dnsmasq (the WAN)',
          not gone and standin_seen() == 0 and (nft_counter('hv_ov_dns53') or 0) > c1, answered=gone, gl_seen=standin_seen(),
          deny=nft_counter('hv_ov_dns53'))
    ov('tick')
    back = lan_ask('192.168.8.1')
    check('one tick repairs the redirect: answered by the module again', back and standin_seen() == 0, answered=back, gl_seen=standin_seen())
    d = daemon_start()
    time.sleep(2)
    sh(['iptables', '-t', 'nat', '-F'], ns='r')
    sh(['iptables', '-t', 'nat', '-X'], ns='r')
    t0 = time.monotonic()
    w = wait_for(lambda: '-A PREROUTING -j HV_OV_DNS' in ipt_nat(), 60, step=0.1)
    window = round(time.monotonic() - t0, 2) if w is not None else None
    ans = lan_ask('192.168.8.1')
    daemon_stop(d)
    CUR['measured'] = {'redirect_repair_s': window, 'tick_s': BASE_SETTINGS['tick']}
    check('the daemon puts the redirect back by itself (measured, no time limit; meanwhile LAN DNS to the router is dropped, not leaked)',
          window is not None and ans and standin_seen() == 0, window_s=window, answered=ans, gl_seen=standin_seen())
    # A81-04
    before = our_rules()
    mark = ev_mark()
    for line in before:
        sh(['ip', 'rule', 'del', 'priority', line.split(':')[0].strip()], ns='r')
    check('our ip rules deleted (netifd flush stand-in)', our_rules() == [], left=our_rules())
    ov('tick')
    ev = ''.join(ev_since(mark))
    check('one tick puts back exactly the same ip rules', our_rules() == before, before=before, after=our_rules())
    check('the repair is said (VPN-OWN-213 with the missing rules)', 'VPN-OWN-213' in ev and 'rule:' in ev, events=ev[-400:])
    check('LAN works again, the ISP saw nothing outside WireGuard in the whole scenario', lan_ok() and leak() == l0, leak=leak() - l0)
    gl.kill()


FOREIGN_LOG = LAB + '/gl-dnsproxy.log'
# a12-85 R1: GL's secure DNS (dnsproxy) on port 5453 of the router, IPv4 and IPv6 - it would ask through the WAN; logs every query it gets
# and answers by echoing it
FOREIGN_STANDIN = ("import socket,threading\n"
                   "def srv(fam,addr):\n"
                   " s=socket.socket(fam,socket.SOCK_DGRAM);s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind((addr,5453))\n"
                   " while True:\n"
                   "  d,a=s.recvfrom(4096);open(%r,'a').write(a[0]+'\\n');s.sendto(d,a)\n"
                   "threading.Thread(target=srv,args=(socket.AF_INET6,'::'),daemon=True).start()\n"
                   "srv(socket.AF_INET,'0.0.0.0')\n") % FOREIGN_LOG
FOREIGN_RULES = [['-i', 'br-lan', '-p', p, '-m', p, '--dport', '53', '-j', 'REDIRECT', '--to-ports', '5453'] for p in ('udp', 'tcp')]


def foreign_seen():
    try:
        return len(open(FOREIGN_LOG).read().split())
    except OSError:
        return 0


@scenario('a85-dns-foreign-redirect')
def s_a85_dns_foreign():
    """a12-85 R1 (BOOT-DNS-84): GL's dns_dispatcher redirects the LAN's :53 to another port of the router (here 5453, GL's secure DNS) and
    stands ABOVE our HV_OV_DNS jump (GL's firewall reload put it first). hv_ov_dns53 sees port 5453 after NAT and lets it pass; the deny by
    the ORIGINAL destination port (hv_ov_dns53o, ct original proto-dst) drops it: the foreign resolver never gets the query, the LAN gets
    no answer. The module's own resolver keeps answering (its upstream answers are in the reply direction), and once the foreign
    redirect is gone the LAN is answered by the module again."""
    open(FOREIGN_LOG, 'w').close()
    px = subprocess.Popen(['ip', 'netns', 'exec', 'r', 'python3', '-c', FOREIGN_STANDIN])
    PROCS.append(px)
    time.sleep(0.8)
    l0 = leak()
    ok = lan_ask('192.168.8.1')
    check('before: LAN DNS answered by the module resolver through the tunnel (its upstream answers pass the ct deny), foreign saw nothing',
          ok and foreign_seen() == 0, answered=ok, foreign=foreign_seen())
    for r in FOREIGN_RULES:
        sh(['iptables', '-t', 'nat', '-I', 'PREROUTING', '1'] + r, ns='r')
    pre = [l for l in ipt_nat().splitlines() if l.startswith('-A PREROUTING')]
    check('the foreign redirect stands above our jump', bool(pre) and '--to-ports 5453' in pre[0] and '-A PREROUTING -j HV_OV_DNS' in pre, pre=pre)
    c0, c53 = nft_counter('hv_ov_dns53o') or 0, nft_counter('hv_ov_dns53') or 0
    ans = lan_ask('192.168.8.1')
    check('foreign redirect first: no answer, the foreign resolver saw nothing, dropped by the original-port deny (not by hv_ov_dns53)',
          not ans and foreign_seen() == 0 and (nft_counter('hv_ov_dns53o') or 0) > c0 and (nft_counter('hv_ov_dns53') or 0) == c53,
          answered=ans, foreign=foreign_seen(), dns53o=nft_counter('hv_ov_dns53o'), dns53=nft_counter('hv_ov_dns53'))
    ans6 = lan_ask('fd08::1', six=True)
    check('IPv6 LAN DNS to the router: no answer, the foreign resolver saw nothing', not ans6 and foreign_seen() == 0,
          answered=ans6, foreign=foreign_seen())
    for r in FOREIGN_RULES:
        sh(['iptables', '-t', 'nat', '-D', 'PREROUTING'] + r, ns='r')
    back = lan_ask('192.168.8.1')
    check('foreign redirect gone: answered by the module again', back and foreign_seen() == 0, answered=back, foreign=foreign_seen())
    check('the ISP saw nothing outside WireGuard in the whole scenario', lan_ok() and leak() == l0, leak=leak() - l0)
    px.kill()


@scenario('gl21-rollback-clean')
def s_gl21_rollback():
    """«Вернуть управление GL» (restore): every rule the module added is gone - the router namespace is byte-for-byte what it was
    before the first start (iptables-save + nft ruleset, counters ignored); GL is back."""
    ov('restore', 'lab')
    now = base_state()
    check('iptables: exactly the state before the module', now['iptables'] == BASELINE['iptables'],
          extra=[l for l in now['iptables'] if l not in BASELINE['iptables']][:6], missing=[l for l in BASELINE['iptables'] if l not in now['iptables']][:6])
    check('nft: exactly the state before the module', now['nft'] == BASELINE['nft'], extra=[l for l in now['nft'] if l not in BASELINE['nft']][:6])
    k = kern()
    check('no tunnel, no rule, no table, mode off', not k['links'] and not k['rules'] and not k['nft']
          and json.load(open(CONF + '/mode.json'))['mode'] == 'off')
    st = json.load(open(LAB + '/gl/store.json'))
    check('GL back (clients up)', st['running'] and all(st['up'].values()))
    g = gl_state()
    check('a12-72e: GL before == after (uci auto + route_policy.global, vpn-client links, hotplug, marker, GL route policy, ip rules)',
          g == GLBASE, before={k: v for k, v in GLBASE.items() if g.get(k) != v}, after={k: v for k, v in g.items() if GLBASE.get(k) != v})
    ev = open(RAM + '/events.log').read()
    check('a12-72e: the return named no difference (no VPN-OWN-158)', 'VPN-OWN-158' not in ev.split('VPN-OWN-156')[-1])


@scenario('gl-takeover-heals')
def s_takeover_heals():
    """a12-72e (owner 24.11 08:20): while the mode is on GL brings back what the module took (a firmware / GL package update, the GL
    pages): the failover hotplug, the vpn-client links, its route policy (option 1 + the marker + rtp2.sh rebuilt its rules). The daemon's
    healer takes every item again the same way (VPN-OWN-157), the observer shows it, the LAN keeps going through our tunnels."""
    if json.load(open(CONF + '/mode.json'))['mode'] != 'on':
        ov('enable')
    ev0 = len(open(RAM + '/events.log').read())
    open(GL_HP, 'w').write('# lab: GL failover trigger (brought back)\n')
    sh(['/etc/init.d/vpn-client', 'enable'], ns='r')
    sh(['uci', 'set', 'route_policy.global.enabled=1'], ns='r')
    open(GL_BOOTED, 'w').close()
    sh([GL_RTP], ns='r')
    rc_en, _, _ = sh(['/etc/init.d/vpn-client', 'enabled'], ns='r')
    gt = (status().get('gl_takeover') or {}).get('state')
    check('GL has everything back (the observer: state gl), its failover trigger would run again (vpn-client enabled)',
          gt == {'hotplug': 'gl', 'links': 'gl', 'rtp': 'gl', 'marker': 'gl', 'rules': 'off'} and rc_en == 0 and rule6000(), state=gt)
    t0 = time.monotonic()
    old = open(CONF + '/settings.json').read()
    s = json.loads(old)
    s['gl_watch'] = 5
    open(CONF + '/settings.json', 'w').write(json.dumps(s))
    d = subprocess.Popen(['ip', 'netns', 'exec', 'r'] + ov_argv('daemon'), stdout=open(LAB + '/daemon.out', 'a'),
                         stderr=subprocess.STDOUT)

    def healed():
        st = json.load(open(LAB + '/gl/store.json'))
        return (not os.path.exists(GL_HP) and not any(n.endswith('vpn-client') for n in os.listdir('/etc/rc.d'))
                and st['uci']['route_policy']['global'].get('enabled') == '0' and st.get('rtp') == 'clean'
                and not os.path.exists(GL_BOOTED) and not rule6000())
    took = wait_for(healed, 30)
    gt2 = status().get('gl_takeover') or {}
    daemon_stop(d)
    open(CONF + '/settings.json', 'w').write(old)
    new = open(RAM + '/events.log').read()[ev0:]
    items = re.findall(r'VPN-OWN-157 item=([a-z]+) ok=true', new)
    rc_en, _, _ = sh(['/etc/init.d/vpn-client', 'enabled'], ns='r')
    check('the healer took every item again (hotplug moved, links gone, option 0, GL rules gone, marker gone)', took is not None,
          seconds=None if took is None else round(took, 1))
    check('VPN-OWN-157 once per item, ok=true', sorted(items) == ['hotplug', 'links', 'rtp'], items=items, new=new[-400:])
    check('the observer: every item off again, the healed counts', gt2.get('state') == {'hotplug': 'off', 'links': 'off', 'rtp': 'off',
                                                                                       'marker': 'off', 'rules': 'off'}
          and all((gt2.get('healed') or {}).get(i, 0) >= 1 for i in ('hotplug', 'links', 'rtp')), gt=gt2)
    check('GL failover trigger would refuse again (vpn-client not enabled)', rc_en == 1)
    check('the LAN keeps going through our tunnels', lan_ok())
    g = gaps(t0, time.monotonic())
    check('no LAN packet lost while the healer worked', g['lost'] == 0, **g)
    check('the mode is still on', json.load(open(CONF + '/mode.json'))['mode'] == 'on')


# ----------------------------------------------------------------------------------------------------------------------
# a12-72e Ф6: OpenVPN servers (stand-ins of NordVPN hosts: openvpn 2.5 with a lab PKI, a login checked by a script, ping-restart 180
# pushed like NordVPN) and the GL OpenVPN client data as GL 4.11 keeps it on the stand (ovpnclient sections, one profile per host with
# ports 1231-1234 and verify-x509-name, the GL auth file, the tunnel server list /etc/vpn_profiles.d/profile<id>)
# ----------------------------------------------------------------------------------------------------------------------
# a12-72e merge: 10.31/10.32 (the FIX branch's WG walk servers sw1..sw7 took 10.21-27 in lab_net.sh - one subnet on two veths of
# `net` broke the routing to both)
OV_SERVERS = {'so1': '10.31.0.2', 'so2': '10.32.0.2'}
# a12-73: eight more OpenVPN hosts for the owner's scenario of ov_stops (10 OpenVPN hosts blocked one after another): 10.33..10.40
OV_EXTRA = {'so%d' % i: '10.%d.0.2' % (30 + i) for i in range(3, 11)}


def ov_key(name):
    return int(name[2:])
OV_PKI = LAB + '/ovpki'
OV_USER, OV_PASS = 'labuser', 'fake-lab-word'  # fictitious
OV_PROF = '/etc/openvpn/profiles/40354/%s.lab.udp.ovpn'
OV_AUTH = '/etc/openvpn/profiles/40354/auth/username_password.txt'
OV_LIST = '/etc/vpn_profiles.d/profile4192'
OV_STATE = {'up': False}
WG_PAIR = ('sa1', 'sa3', 'sb1', 'sd1')  # the WG servers of t1 (wgclient1, group 1; the pool-only peers are refused by the import)


# a12-73: GL 4.11 ships openvpn 2.6.12 built WITHOUT the management interface (stand -72e 24.11). The lab's openvpn 2.5.1 has it, so
# /usr/sbin/openvpn becomes a wrapper (the real binary moves to openvpn.real): with LAB/ovpn-nomgmt it refuses `--management` exactly
# like the stand (`Options error ... management (2.6.12)`); with LAB/ovpn-broken it also refuses every client launch (an openvpn that
# cannot run the module's options at all). The lab servers (no --client) always run the real binary.
OV_WRAP = '''#!/bin/bash
if [ -e %(lab)s/ovpn-nomgmt ] || [ -e %(lab)s/ovpn-broken ]; then
  for a in "$@"; do
    if [ "$a" = --management ]; then
      echo 'Options error: Unrecognized option or missing or extra parameter(s) in [CMD-LINE]:1: management (2.6.12)'
      echo 'Use --help for more information.'; exit 1
    fi
  done
fi
if [ -e %(lab)s/ovpn-broken ]; then
  for a in "$@"; do
    if [ "$a" = --data-ciphers ]; then
      echo 'Options error: Unrecognized option or missing or extra parameter(s) in [CMD-LINE]:1: data-ciphers (2.6.12)'
      echo 'Use --help for more information.'; exit 1
    fi
  done
fi
exec -a "$0" /usr/sbin/openvpn.real "$@"
''' % {'lab': LAB}


def ovpn_mode(mode):
    """a12-73: the lab openvpn behaves as 'mgmt' (2.5.1 as is), 'nomgmt' (GL 4.11) or 'broken' (refuses our client launch)."""
    if not os.path.exists('/usr/sbin/openvpn.real'):
        os.rename('/usr/sbin/openvpn', '/usr/sbin/openvpn.real')
        with open('/usr/sbin/openvpn', 'w') as f:
            f.write(OV_WRAP)
        os.chmod('/usr/sbin/openvpn', 0o755)
    for flag, on in (('ovpn-nomgmt', mode == 'nomgmt'), ('ovpn-broken', mode == 'broken')):
        path = LAB + '/' + flag
        if on:
            open(path, 'w').close()
        elif os.path.exists(path):
            os.remove(path)


def ovpn_lab_up(extra=False):
    """The two OpenVPN hosts in their own namespaces behind `net` (like the WG servers): 10.31.0.2 / 10.32.0.2 udp 1231 (the other
    three NordVPN ports of the profile have no listener). A dead host = its udp 1231-1234 dropped by the ISP fault set.
    a12-73: extra=True adds so3..so10 (10.33..10.40) for the owner's 10-host scenario (started once, then kept)."""
    if OV_STATE['up']:
        if extra and not OV_STATE.get('extra'):
            ovpn_hosts_up(OV_EXTRA)
            OV_STATE['extra'] = True
        return
    SERVERS.update(OV_SERVERS)
    if not os.path.exists('/dev/net/tun'):  # the router has it (kmod-tun); the container gets it here (docker allows c 10:200)
        os.makedirs('/dev/net', exist_ok=True)
        rc, _o, err = sh(['mknod', '/dev/net/tun', 'c', '10', '200'])
        note('mknod /dev/net/tun', rc=rc, err=err[-200:])
    os.makedirs(OV_PKI, exist_ok=True)
    script = ['set -e', 'cd ' + OV_PKI,
              'openssl req -x509 -newkey rsa:2048 -nodes -keyout ca.key -out ca.crt -days 2 -subj /CN=lab-ca 2>/dev/null',
              "printf 'basicConstraints=CA:FALSE\\nkeyUsage=digitalSignature,keyEncipherment\\nextendedKeyUsage=serverAuth\\n' > ext.cnf",
              'openvpn --genkey secret ta.key',
              "printf '#!/bin/sh\\n{ IFS= read -r u; IFS= read -r p; } < \"$1\"\\n[ \"$u\" = %s ] && [ \"$p\" = %s ] && exit 0\\nexit 1\\n' "
              "> verify.sh" % (OV_USER, OV_PASS), 'chmod 755 verify.sh']
    rc, out, err = sh(['sh', '-c', '\n'.join(script)], timeout=120)
    note('ovpn pki', rc=rc, err=err[-300:])
    rc, out, err = sh(['nft', 'add', 'rule', 'inet', 'lab_isp', 'forward', 'ip', 'daddr', '@dead', 'udp', 'dport', '1231-1234',
                       'counter', 'drop', 'comment', '"fault_dead_ovpn"'], ns='net')
    note('ovpn dead rule', rc=rc, err=err[-200:])
    ovpn_hosts_up(OV_SERVERS)
    OV_STATE['up'] = True
    if extra:
        ovpn_hosts_up(OV_EXTRA)
        OV_STATE['extra'] = True


def ovpn_hosts_up(hosts):
    """a12-73: the certificates, namespaces and openvpn servers of `hosts` {name: ip} (soN -> 10.(30+N).0.2, server net 10.(90+N))."""
    SERVERS.update(hosts)
    script = ['set -e', 'cd ' + OV_PKI]
    for name in sorted(hosts, key=ov_key):
        script += ['openssl req -newkey rsa:2048 -nodes -keyout %s.key -out %s.csr -subj /CN=%s.lab 2>/dev/null' % (name, name, name),
                   'openssl x509 -req -in %s.csr -CA ca.crt -CAkey ca.key -CAcreateserial -out %s.crt -days 2 -extfile ext.cnf '
                   '2>/dev/null' % (name, name)]
    rc, out, err = sh(['sh', '-c', '\n'.join(script)], timeout=180)
    note('ovpn host certificates', rc=rc, err=err[-300:], hosts=sorted(hosts, key=ov_key))
    for name in sorted(hosts, key=ov_key):
        idx = 30 + ov_key(name)
        cmds = ['ip netns add {n}', 'ip -n {n} link set lo up', 'ip link add n{n} netns net type veth peer name eth0 netns {n}',
                'ip -n net addr add 10.{i}.0.1/24 dev n{n}', 'ip -n net link set n{n} up',
                'ip -n {n} addr add 10.{i}.0.2/24 dev eth0', 'ip -n {n} link set eth0 up',
                'ip -n {n} route add default via 10.{i}.0.1', 'ip netns exec {n} sysctl -qw net.ipv4.ip_forward=1']
        for c in cmds:
            sh(['sh', '-c', c.format(n=name, i=idx)])
        sh(['nft', '-f', '-'], ns=name, stdin='table ip lab_srv {\n  chain postrouting { type nat hook postrouting priority 100; '
                                            'policy accept; oifname "eth0" masquerade; }\n}\n')
        conf = '\n'.join([
            'dev ovs0', 'dev-type tun', 'proto udp', 'local 10.%d.0.2' % idx, 'port 1231', 'topology subnet',
            'server 10.%d.0.0 255.255.255.0' % (90 + ov_key(name)), 'ca %s/ca.crt' % OV_PKI, 'cert %s/%s.crt' % (OV_PKI, name),
            'key %s/%s.key' % (OV_PKI, name), 'dh none', 'tls-auth %s/ta.key 0' % OV_PKI, 'auth SHA512', 'cipher AES-256-CBC',
            'data-ciphers AES-256-GCM:AES-128-GCM:AES-256-CBC', 'comp-lzo no', 'verify-client-cert none', 'username-as-common-name',
            'duplicate-cn', 'script-security 2', 'auth-user-pass-verify %s/verify.sh via-file' % OV_PKI, 'keepalive 10 60',
            'push "ping-restart 180"', 'push "redirect-gateway def1"', 'push "dhcp-option DNS 10.90.0.1"', 'verb 3',
            'log %s/%s.log' % (OV_PKI, name), ''])
        with open('%s/%s.conf' % (OV_PKI, name), 'w') as f:
            f.write(conf)
        PROCS.append(subprocess.Popen(['ip', 'netns', 'exec', name, 'openvpn', '--config', '%s/%s.conf' % (OV_PKI, name)],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    time.sleep(2)


def ovpn_profile(name, ip):
    """A GL / NordVPN profile as the stand keeps it: one host, four remotes 1231-1234, the certificate name, the GL auth file."""
    ca = open(OV_PKI + '/ca.crt').read().strip()
    ta = open(OV_PKI + '/ta.key').read().strip()
    ta = '\n'.join(l for l in ta.split('\n') if not l.startswith('#'))
    lines = ['client', 'dev tun', 'proto udp'] + ['remote %s %d' % (ip, p) for p in (1231, 1232, 1233, 1234)] + [
        'resolv-retry infinite', 'remote-random', 'nobind', 'tun-mtu 1500', 'persist-key', 'persist-tun', 'ping 15',
        'ping-restart 0', 'reneg-sec 0', 'comp-lzo no', 'verify-x509-name CN=%s.lab' % name, 'remote-cert-tls server',
        'auth-user-pass ' + OV_AUTH, 'verb 3', 'cipher AES-256-CBC', 'auth SHA512', '<ca>', ca, '</ca>', 'key-direction 1',
        '<tls-auth>', ta, '</tls-auth>']
    return '\n'.join(lines) + '\n'


def gl_store_f6(hosts=None):
    """The current GL store + the GL OpenVPN client of the stand: the pair = WG wgclient1 (rule r1) + OpenVPN ovpnclient1 (rule r2,
    server list profile4192 = both hosts); the files GL keeps under /etc. a12-73: hosts = {name: ip} (default the two so1/so2)."""
    hosts = hosts or OV_SERVERS
    st = json.load(open(LAB + '/gl/store.json'))
    u = st['uci']

    def sec(typ, opts):
        d = {'.type': typ, '.opts': [k for k, _ in opts]}
        d.update(dict(opts))
        return d
    if 'ovpnclient1' not in u['network']['.order']:
        u['network']['.order'].append('ovpnclient1')
    u['network']['ovpnclient1'] = sec('interface', [('proto', 'ovpnclient'), ('config', '40354_2001')])
    names = sorted(hosts, key=ov_key)
    u['ovpnclient'] = {'.order': ['g1'] + ['40354_200%d' % (i + 1) for i in range(len(names))],
                       'g1': sec('groups', [('group_id', '40354'), ('group_name', 'NordVPN')])}
    for i, n in enumerate(names):
        u['ovpnclient']['40354_200%d' % (i + 1)] = sec('clients', [('group_id', '40354'), ('client_id', '200%d' % (i + 1)),
                                                                   ('name', n + '.lab.udp'), ('path', OV_PROF % n)])
    rp = u['route_policy']
    r2 = rp['.order'][2]
    rp[r2] = sec('rule', [('enabled', '1'), ('killswitch', '1'), ('via_type', 'openvpn'), ('via', 'ovpnclient1'),
                          ('group_id', '40354'), ('client_id', '2001'), ('tunnel_id', '4192'), ('profiles', OV_LIST)])
    st['up']['ovpnclient1'] = True
    with open(LAB + '/gl/store.json', 'w') as f:
        json.dump(st, f, indent=1, sort_keys=True)
    files = {OV_LIST: '\n'.join('40354_200%d' % (i + 1) for i in range(len(names))) + '\n', OV_AUTH: OV_USER + '\n' + OV_PASS + '\n'}
    for n in names:
        files[OV_PROF % n] = ovpn_profile(n, hosts[n])
    for path, text in files.items():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            f.write(text)
    os.chmod(OV_AUTH, 0o600)


def ov_status():
    return (status().get('ovpn') or {}).get('v1') or {}


def ev_lines(mark, code=None):
    out = []
    for l in ev_since(mark):
        p = l.split()
        if len(p) > 1 and (code is None or p[1] == code):
            out.append((float(p[0]) if re.match(r'[0-9.]+\Z', p[0]) else 0.0, p[1], dict(x.split('=', 1) for x in p[2:] if '=' in x)))
    return out


def openvpn_pids():
    """-73 indep: the pids of every openvpn process of the router namespace side (the module's children; the lab servers run in their
    own namespaces with --config)."""
    out = []
    for pid in os.listdir('/proc'):
        if pid.isdigit():
            try:
                cmd = open('/proc/%s/cmdline' % pid, 'rb').read().split(b'\0')
            except OSError:
                continue
            if cmd and cmd[0].endswith(b'openvpn') and b'--config' not in cmd:
                out.append(int(pid))
    return out


def lab_hold_end():
    """a12-82: a return with hold_gl may leave the module holding its block (the lab's GL clients never get a VPN answer, so GL's VPN is
    never confirmed): the hold record goes and the interrupted return completes as before (mode off) - the next scenario starts clean."""
    if os.path.exists(CONF + '/gl-hold.json'):
        os.remove(CONF + '/gl-hold.json')
        settings()
        ov('restore', 'lab')


def openvpn_cmdlines():
    out = []
    for pid in os.listdir('/proc'):
        if pid.isdigit():
            try:
                cmd = open('/proc/%s/cmdline' % pid, 'rb').read().split(b'\0')
            except OSError:
                continue
            if cmd and cmd[0].endswith(b'openvpn') and b'--client' in cmd:  # a12-73: ours, with or without management
                out.append([x.decode(errors='replace') for x in cmd if x])
    return out


@scenario('f6-ovpn-scenario-b')
def s_f6():
    """a12-72e Ф6, the owner's scenario (б) «переходы между каналами»: the pair = WG wgclient1 + OpenVPN ovpnclient1 imported from the GL
    data (profiles, auth file, server list). (1) every WG server dead -> the walk tries EVERY WG server once (the account check opens
    after 3 silent ones and must not hold it), then OpenVPN (VPN-OWN-159, VPN-OWN-034); (2) the OpenVPN host goes silent (no process
    exit, the server pushed ping-restart 180) -> the module's own data-silence verdict -> the next host inside OpenVPN; (3) WG back ->
    the return per the setting (VPN-OWN-063 after return_after); (4) WG dead again -> OpenVPN; (5) every OpenVPN host dead and WG back
    -> the reverse switch to WG at once (VPN-OWN-034, not the return timer). LAN 100 ms + DNS 100 ms probes, ISP leak counter."""
    l0 = leak()
    ov('restore', 'lab')
    ovpn_lab_up()
    gl_store_f6()
    for f in ('model.json', 'secrets.json'):
        if os.path.exists(CONF + '/' + f):
            os.remove(CONF + '/' + f)
    ovpn_account_clean()
    rc, out, _ = ov('import')
    m = model() if os.path.exists(CONF + '/model.json') else {}
    v1 = next((e for e in m.get('openvpn') or [] if e.get('id') == 'v1'), {})
    pair = next((c for c in m.get('channels') or [] if c['role'] == 'pair'), {})
    sec = json.load(open(CONF + '/secrets.json')) if os.path.exists(CONF + '/secrets.json') else {}
    check('import: the GL OpenVPN client is a tunnel (both GL profiles of its list, 2 hosts x 4 ports, the GL auth file)',
          v1.get('kind') == 'ovpn' and len(v1.get('servers') or []) == 8 and pair.get('members') == ['t1', 'v1'],
          v1={k: v1.get(k) for k in ('kind', 'code', 'reason')}, servers=len(v1.get('servers') or []), pair=pair.get('members'),
          notes=[n for n in m.get('notes') or [] if n.get('code') in ('VPN-OWN-122', 'VPN-OWN-123', 'VPN-OWN-160', 'VPN-OWN-009')])
    check('the login is only in secrets.json (never in the model)', (sec.get('ovpn:v1') or {}).get('user') == OV_USER
          and OV_PASS not in json.dumps(m), have=sorted(sec))
    rc, out, _ = ov('enable')
    check('enable -> VPN-OWN-051', 'VPN-OWN-051' in out, out=out.strip()[-200:])
    # return_after 60 s: longer than the reverse switch of (5) (the OpenVPN walk of its hosts first, then WG), so (5) proves the
    # emergency path and (3) the return timer
    # a12-80: the strict core rule of (1) / (4) - bridge OFF (the bridge ON with this pair: `bridge-ovpn-walk`)
    d = daemon_start(server_first='on', check_after=3, attempts_per_min=6, jitter=0, return_primary='always', return_after=60,
                     block_steps=[30], hold=3, bridge='off')
    alive = wait_for(lambda: ov_status().get('verdict') == 'alive', 60, 0.5)
    check('the OpenVPN hot reserve is up and alive (GL profile + GL login)', alive is not None, seconds=alive, ovpn=ov_status())
    cmds = openvpn_cmdlines()
    flat = ' '.join(' '.join(c) for c in cmds)
    check('the process pins the certificate name, the password is not in its command line',
          bool(cmds) and '--verify-x509-name CN=so1.lab' in flat and OV_PASS not in flat, n=len(cmds), argv=flat[-300:])
    if NOMGMT['on']:  # a12-73: GL 4.11's openvpn: launched like GL (auth file 0600 in the RAM run dir, no management option)
        auths = [c[c.index('--auth-user-pass') + 1] for c in cmds if '--auth-user-pass' in c and c.index('--auth-user-pass') + 1 < len(c)]
        modes = sorted({oct(os.stat(a).st_mode & 0o777) for a in auths if os.path.exists(a)})
        logs = ''.join(open(os.path.dirname(a) + '/out.log', errors='replace').read() for a in auths
                       if os.path.exists(os.path.dirname(a) + '/out.log'))
        ev68 = [l for l in ev_since(0) if l.split()[1:2] == ['VPN-OWN-168']]
        check('n73: the launch without management (VPN-OWN-168 management=no; no --management; the login in a 0600 file of the RAM run dir)',
              bool(auths) and '--management' not in flat and modes == ['0o600'] and all(a.startswith(RAM) for a in auths)
              and any('management=no' in l for l in ev68), auths=auths, modes=modes, ev=ev68[-2:])
        check('n73: the password is in no process log', OV_PASS not in logs and len(logs) > 0, log_bytes=len(logs))
    srvf = open(RAM.rstrip('/') + '-dns/servers').read() if os.path.exists(RAM.rstrip('/') + '-dns/servers') else ''
    check('the module DNS asks through the live OpenVPN pair device too', '@ovo1' in srvf or '@ovo51' in srvf, servers=srvf[-200:])
    sids = {s['host']: s['id'] for s in m.get('servers') or []}
    others = sorted(sids[SERVERS[x]] for x in WG_PAIR[1:] if SERVERS[x] in sids)

    # (1) every WG server of the pair dead -> the walk through ALL of them -> OpenVPN
    mark, t0 = ev_mark(), time.monotonic()
    for s in WG_PAIR:
        dead(s)
    sw = wait_transition(lambda: carrier_tunnel() == 'v1', 180, 'walk-end-to-other', 0.5, frm='t1 (every WG server)', to='v1',
                         proto='wg->ovpn')
    t1 = time.monotonic()
    ok1 = lan_ok(30)
    ev = ev_lines(mark)
    tried = sorted({e[2].get('server') for e in ev if e[1] in ('VPN-OWN-012', 'VPN-OWN-055') and e[2].get('tunnel') == 't1'
                    and e[2].get('server')})
    i159 = next((i for i, e in enumerate(ev) if e[1] == 'VPN-OWN-159'), None)
    i34 = next((i for i, e in enumerate(ev) if e[1] == 'VPN-OWN-034'), None)
    g1 = gaps(t0, time.monotonic())
    CUR['measured']['b1_wg_dead_to_ovpn_s'] = None if sw is None else round(sw, 1)
    CUR['measured']['b1_lan'] = g1
    check('(1) every other WG server of the channel was tried before OpenVPN', tried == others, tried=tried, want=others)
    check('(1) the walk ended (VPN-OWN-159) and only then the pair moved to OpenVPN (VPN-OWN-034)',
          i159 is not None and i34 is not None and i159 < i34, seconds=None if sw is None else round(sw, 1),
          codes=[e[1] for e in ev][-30:])
    check('(1) the account check did not hold the walk (no VPN-OWN-095 pause of the pair before the switch)',
          not any(e[1] == 'VPN-OWN-095' and 'all_dead' in e[2] for e in ev[:i34 or len(ev)]))
    k = kern()
    rc, rt, _ = sh(['ip', '-4', 'route', 'show', 'table', '5201'], ns='r')
    check('(1) the LAN goes through OpenVPN (table 5201 default dev ovoN, blackhole kept)', ok1 and 'dev ovo' in rt and 'blackhole' in rt,
          route=rt.strip(), lan=g1)
    dok = wait_for(lambda: dgaps(time.monotonic() - 1.0, time.monotonic())['lost'] == 0, 15)
    check('(1) DNS answered through OpenVPN while every WG server is dead', dok is not None, seconds=dok)
    if PROFILE == 'gl21':  # the iptables backend: our filter/nat chains carry the OpenVPN devices too (FORWARD ends in reject)
        mine = ipt_mine()
        check('(1) gl21: HV_OV_FWD accepts LAN -> ovoN and HV_OV_POST masquerades into ovoN',
              any('HV_OV_FWD' in l and '-o ovo1' in l for l in mine) and any('HV_OV_POST' in l and '-o ovo1' in l for l in mine),
              mine=[l for l in mine if 'ovo' in l][:6])

    # (2) the OpenVPN host goes silent (its process does not exit: ping-restart 180 is pushed and filtered) -> next host in OpenVPN
    mark, t0 = ev_mark(), time.monotonic()
    host0 = ov_status().get('host')
    dead('so1' if host0 == OV_SERVERS['so1'] else 'so2')
    moved = wait_transition(lambda: ov_status().get('host') not in (None, host0) and ov_status().get('verdict') == 'alive', 90,
                            'server-change', 0.5, frm=host0, to='v1 next host', proto='ovpn')
    ok2 = lan_ok(20)
    g2 = gaps(t0, time.monotonic())
    CUR['measured']['b2_ovpn_host_silent_to_next_host_s'] = moved
    # owner 26.11: no speed limit; 180 s stays only as the MECHANISM bound - the pushed ping-restart is 180 s, a later move could be
    # OpenVPN's own restart and would prove nothing about the module's verdict
    check('(2) a silent OpenVPN host is judged by the module itself: the next host carries before the pushed 180 s ping-restart',
          moved is not None and moved < 180, seconds=moved, host=ov_status().get('host'))
    check('(2) the pair stayed on OpenVPN (WG still dead), LAN back', carrier_tunnel() == 'v1' and ok2, lan=g2)

    # (3) WG back -> the return per the user setting (healthy_primary = return after return_after s of health)
    mark, t0 = ev_mark(), time.monotonic()
    for s in WG_PAIR:
        dead(s, False)
    ret = wait_transition(lambda: carrier_tunnel() == 't1', 150, 'return-primary', 0.5, frm='v1', to='t1', proto='ovpn->wg')
    ev = ev_lines(mark)
    g3 = gaps(t0, time.monotonic())
    CUR['measured']['b3_return_s'] = ret
    check('(3) WG back -> return to the primary per the setting (VPN-OWN-063, not before return_after 60 s)',
          ret is not None and ret >= 55 and any(e[1] == 'VPN-OWN-063' for e in ev), seconds=ret, codes=[e[1] for e in ev][-12:])
    check('(3) the return costs at most a short probe gap (<= 1.5 s)', g3['gap_ms'] <= 1500, lan=g3)

    # (4) WG dead again -> the walk -> OpenVPN (the reserve is on the other host now)
    time.sleep(32)  # the WG blocks of (1) have ended: the walk tries every server again
    mark, t0 = ev_mark(), time.monotonic()
    for s in WG_PAIR:
        dead(s)
    sw4 = wait_transition(lambda: carrier_tunnel() == 'v1', 180, 'walk-end-to-other', 0.5, frm='t1 (every WG server)', to='v1',
                          proto='wg->ovpn')
    ok4 = lan_ok(30)
    check('(4) WG dead again -> OpenVPN after the walk', sw4 is not None and ok4, seconds=sw4)

    # (5) the reverse: every OpenVPN host dead while WG is back -> WG at once (the emergency switch, not the return timer)
    mark, t0 = ev_mark(), time.monotonic()
    for s in WG_PAIR:
        dead(s, False)
    for s in OV_SERVERS:
        dead(s)
    rev = wait_transition(lambda: carrier_tunnel() == 't1', 120, 'pair-switch', 0.5, frm='v1 (every host dead)', to='t1',
                          proto='ovpn->wg')
    ev = ev_lines(mark)
    ok5 = lan_ok(20)
    g5 = gaps(t0, time.monotonic())
    CUR['measured']['b5_ovpn_dead_to_wg_s'] = rev
    # owner 26.11: «before the return timer» is the MECHANISM, read from the events (034 emergency switch, no 063 return before it)
    i34_5 = next((i for i, e in enumerate(ev) if e[1] == 'VPN-OWN-034'), None)
    check('(5) every OpenVPN host dead -> back to WG by the emergency switch (VPN-OWN-034), not by the return timer (no 063 before it)',
          rev is not None and i34_5 is not None and not any(e[1] == 'VPN-OWN-063' for e in ev[:i34_5]) and ok5, seconds=rev,
          codes=[e[1] for e in ev][-15:], lan=g5)
    for s in OV_SERVERS:
        dead(s, False)
    daemon_stop(d)
    check('ISP leak counter unchanged over the whole scenario (b)', leak() == l0, leak=leak() - l0)
    rc, out, _ = ov('restore', 'lab')
    check('return to GL: our openvpn processes are gone', not openvpn_cmdlines(), left=len(openvpn_cmdlines()))
    if NOMGMT['on']:
        left = [os.path.join(dp, f) for dp, _d, fs in os.walk(RAM) for f in fs if f == 'auth']
        check('n73: no auth file is left after the return to GL', not left, left=left)
    settings()


@scenario('m72-walk-ten-ovpn-return')
def s_m72():
    m72_body()


def m72_body(broken=False):
    """a12-72e merge (the owner's golden rule after the merge of FIX + Ф6): the pair = WG wgclient1 (t1, its list grown to 10 servers)
    + OpenVPN ovpnclient1 (v1) imported from the GL data; the STORM GUARD ON (6 attempts per minute, the default) and the account
    check after 3 silent servers (the default). The carrying WG server is blocked one after another 10 times: every block moves t1
    to a server not blocked yet (never held by VPN-OWN-098 / 095, no failed attempt), the 10th (every WG server failed) ends the
    walk (VPN-OWN-159) and moves the pair to OpenVPN (VPN-OWN-034); the WG blocks end -> the return per the setting (always,
    return_after 60 s: VPN-OWN-063). LAN 100 ms probes, the ISP leak counter."""
    l0 = leak()
    ov('restore', 'lab')
    ovpn_lab_up()
    gl_store_f6()
    for f in ('model.json', 'secrets.json'):
        if os.path.exists(CONF + '/' + f):
            os.remove(CONF + '/' + f)
    ovpn_account_clean()
    ov('import')
    m = model() if os.path.exists(CONF + '/model.json') else {}
    pair = next((c for c in m.get('channels') or [] if c['role'] == 'pair'), {})
    t1 = next((t for t in m.get('tunnels') or [] if t['id'] == 't1'), None)
    if not check('import: the pair is WG t1 + OpenVPN v1', pair.get('members') == ['t1', 'v1'] and t1 is not None,
                 pair=pair.get('members')):
        return
    act = next(s for s in m['servers'] if s['id'] == t1['active'])
    others = {next((s['host'] for s in m['servers'] if s['id'] == t['active']), None) for t in m['tunnels'] if t['id'] != 't1'}

    def usable_ids():
        return [x for x in t1['servers'] if any(s['id'] == x and s.get('usable') and re.match(r'[0-9.]+$', s.get('host') or '')
                                                and s['host'] not in others for s in m['servers'])]
    for i, name in enumerate(WALK_EXTRA[:max(0, 10 - len(usable_ids()))]):
        s = dict(act)
        s.update({'id': 'w%d' % (i + 1), 'host': '10.2%d.0.2' % (i + 1), 'port': 51820, 'pub': pub(name), 'usable': True})
        s.pop('host_name', None)
        m['servers'].append(s)
        t1['servers'].append(s['id'])
    open(CONF + '/model.json', 'w').write(json.dumps(m))
    n_list = len(usable_ids())
    if broken:  # a12-73: imported as runnable, then the binary refuses the launch: the runtime path (VPN-OWN-167 once, no retries)
        ovpn_mode('broken')
    mark_en = ev_mark()
    rc, out, _ = ov('enable')
    check('enable -> VPN-OWN-051', 'VPN-OWN-051' in out, out=out.strip()[-200:])
    # the storm guard ON and tighter than the default 6 per minute (3): the lab walk changes a server every ~7-11 s, so a guard that
    # held the walk would show at the 4th change of a minute
    # a12-80: the strict core rule - bridge OFF (every WG server, then OpenVPN: 159 before 034)
    d = daemon_start(server_first='on', check_after=3, jitter=0, block_steps=[1800], warm='off', return_primary='always',
                     return_after=60, hold=3, attempts_per_min=3, bridge='off')
    blocked, steps = [], []
    try:
        if broken:
            st = wait_for(lambda: ov_status().get('code') == 'VPN-OWN-167', 30, 0.5)
            check('n73 broken: the OpenVPN member is dead with VPN-OWN-167 at once (not alive, not retried)', st is not None,
                  seconds=st, ovpn=ov_status())
        else:
            alive = wait_for(lambda: ov_status().get('verdict') == 'alive', 60, 0.5)
            check('the OpenVPN reserve is up and alive', alive is not None, seconds=alive)
        lan_ok()
        mark, t0 = ev_mark(), time.monotonic()
        for step in range(n_list):
            ep = carrier_endpoint()
            ip = ep.split(':')[0] if ep else None
            if ip is None or carrier_tunnel() != 't1':
                break
            dead_ip(ip)
            blocked.append(ip)
            if step < n_list - 1:
                took = wait_transition(lambda: carrier_endpoint() is not None and carrier_endpoint().split(':')[0] not in blocked
                                       and gaps(time.monotonic() - 1.0, time.monotonic())['lost'] == 0, 60, 'server-change', 0.5,
                                       frm=ip, to='t1 next', proto='wg', step=step + 1, ovpn='broken' if broken else 'working')
                steps.append({'step': step + 1, 'from': ip, 'to': (carrier_endpoint() or ':').split(':')[0], 'seconds': took,
                              'carrier': carrier_tunnel(), 'at': round(time.monotonic() - t0, 1)})
                if took is None:
                    break
                time.sleep(2)
            elif broken:  # the last WG server blocked, OpenVPN cannot run: the walk ends (159) and the kill switch holds
                took = wait_transition(lambda: any(l.split()[1:2] == ['VPN-OWN-159'] for l in ev_since(mark)), 60, 'walk-end', 0.5,
                                       frm=ip, to=None, proto='wg', step=step + 1, ovpn='broken')
                steps.append({'step': step + 1, 'from': ip, 'to': None, 'seconds': took, 'carrier': carrier_tunnel()})
            else:
                took = wait_transition(lambda: carrier_tunnel() == 'v1'
                                       and gaps(time.monotonic() - 1.0, time.monotonic())['lost'] == 0, 20, 'walk-end-to-other', 0.5,
                                       frm=ip, to='v1', proto='wg->ovpn', step=step + 1, ovpn='working')
                steps.append({'step': step + 1, 'from': ip, 'to': 'v1', 'seconds': took, 'carrier': carrier_tunnel()})
        walk_s = round(time.monotonic() - t0, 1)
        ev = ev_lines(mark)
        i34 = next((i for i, e in enumerate(ev) if e[1] == 'VPN-OWN-034'), None)
        if broken:  # a12-73: no OpenVPN to go to - the first walk ends at VPN-OWN-159; the next rounds keep the guard pauses by design
            i34 = next((i + 1 for i, e in enumerate(ev) if e[1] == 'VPN-OWN-159'), None)
        before = ev[:i34] if i34 is not None else ev
        if broken:  # the controller's own restarts of the dead OpenVPN member (tunnel v1, never started: VPN-OWN-167) keep its storm guard;
            # the WG walk is what must never be held
            before = [e for e in before if e[2].get('tunnel') != 'v1']
        codes = [e[1] for e in before]
        raw = ev_since(mark)
        endc = 'VPN-OWN-159' if broken else 'VPN-OWN-034'
        r34 = next((i for i, l in enumerate(raw) if l.split()[1:2] == [endc]), len(raw))
        rolled = [l for l in raw[:r34] if l.split()[1:2] in (['VPN-OWN-012'], ['VPN-OWN-055']) and 'ROLLED-BACK' in l]
        CUR['measured'].update({'servers': n_list, 'steps': steps, 'walk_seconds': walk_s, 'codes': sorted(set(codes)),
                                'lan_walk': gaps(t0, time.monotonic())})
        inner = [s for s in steps if s['to'] not in ('v1', None)]
        check('the WG carrier channel has 10 servers', n_list == 10, servers=n_list)
        # a12-73 (stand -72e: 51-76 s per WG step while the OpenVPN starts blocked the tick) - owner 26.11: no speed limit any more,
        # every WG step is measured (durations, kind server-change, ovpn working/broken) and compared there
        CUR['measured']['wg_step_max_s'] = max([s['seconds'] for s in inner if s['seconds'] is not None] or [None])
        check('n73: every WG server change of the walk happened (OpenVPN %s; seconds measured, hang cap %d s)'
              % ('broken' if broken else 'working', hang_cap(60)),
              all(s['seconds'] is not None for s in inner), max_s=CUR['measured']['wg_step_max_s'],
              steps=[s['seconds'] for s in inner])
        check('9 blocks: each time a new WG server not blocked yet carries (storm guard ON)',
              len(inner) == n_list - 1 and all(s['seconds'] is not None and s['carrier'] == 't1' for s in inner)
              and len({s['to'] for s in inner}) == len(inner), steps=steps)
        per_min = max([sum(1 for y in inner if x['at'] <= y['at'] < x['at'] + 60) for x in inner] or [0])
        # owner 26.11: the rate is a measurement now (it depends on the transition speed); the guard property itself is the next check
        CUR['measured'].update({'changes_max_per_minute': per_min, 'storm_guard_exercised': per_min > 3})
        check('never held by the storm guard or the account pause during the walk (no VPN-OWN-098 / 095)',
              'VPN-OWN-098' not in codes and 'VPN-OWN-095' not in codes, codes=sorted(set(codes)),
              held=[' '.join([e[1]] + ['%s=%s' % kv for kv in sorted(e[2].items())]) for e in before if e[1] in ('VPN-OWN-098', 'VPN-OWN-095')][:4])
        check('no failed attempt (never a blocked server while an untried one is left)', not rolled, rolled=rolled[:3])
        if broken:
            evb = ev_since(mark)
            n167 = sum(1 for l in ev_since(mark_en) if l.split()[1:2] == ['VPN-OWN-167'])
            n120 = sum(1 for l in evb if l.split()[1:2] == ['VPN-OWN-120'])
            CUR['measured'].update({'n167': n167, 'n120_walk': n120})
            check('n73 broken: VPN-OWN-167 said once for the member, no VPN-OWN-120 start storm, no OpenVPN process',
                  n167 == 1 and n120 == 0 and not openvpn_cmdlines(), n167=n167, n120=n120,
                  procs=len(openvpn_cmdlines()))
            i159 = next((i for i, l in enumerate(evb) if l.split()[1:2] == ['VPN-OWN-159']), None)
            check('n73 broken: the walk ended (VPN-OWN-159) and the pair did NOT pretend OpenVPN (no VPN-OWN-034 to v1)',
                  i159 is not None and not any(l.split()[1:2] == ['VPN-OWN-034'] for l in evb) and carrier_tunnel() != 'v1',
                  carrier=carrier_tunnel(), last=steps[-1] if steps else None)
            check('n73 broken: no leak while every WG server is blocked (kill switch)', leak() == l0, leak=leak() - l0)
        if not broken:
            i159 = next((i for i, e in enumerate(ev) if e[1] == 'VPN-OWN-159'), None)
            check('the 10th block: the walk ends (VPN-OWN-159) and only then OpenVPN (VPN-OWN-034) (measured)',
                  i159 is not None and i34 is not None and i159 < i34 and steps and steps[-1]['to'] == 'v1'
                  and steps[-1]['seconds'] is not None, last=steps[-1] if steps else None)
            check('the LAN runs through OpenVPN', lan_ok(30))
            # WG back -> the return per the user setting (always, return_after 60 s)
            mark, t0 = ev_mark(), time.monotonic()
            for ip in blocked:
                dead_ip(ip, False)
            blocked = []
            ret = wait_transition(lambda: carrier_tunnel() == 't1', 150, 'return-primary', 0.5, frm='v1', to='t1', proto='ovpn->wg')
            ev = ev_lines(mark)
            g = gaps(t0, time.monotonic())
            CUR['measured'].update({'return_s': ret, 'lan_return': g})
            check('WG back -> the return to WG per the setting (VPN-OWN-063, not before return_after 60 s)',
                  ret is not None and ret >= 55 and any(e[1] == 'VPN-OWN-063' for e in ev), seconds=ret,
                  codes=[e[1] for e in ev][-12:])
            check('the return costs at most a short probe gap (<= 1.5 s)', g['gap_ms'] <= 1500, lan=g)
    finally:
        for ip in blocked:
            dead_ip(ip, False)
        daemon_stop(d)
    check('ISP leak counter unchanged over the whole scenario', leak() == l0, leak=leak() - l0)
    ov('restore', 'lab')
    check('return to GL: our openvpn processes are gone', not openvpn_cmdlines(), left=len(openvpn_cmdlines()))
    settings()


STOPS = None  # a12-73: --stops default | off | only:<rule id> (the matrix of stops_matrix.sh; module settings, never a code edit)


def stops_setting():
    if STOPS in (None, 'default'):
        return {'master': 'on', 'rules': {}}
    if STOPS == 'off':
        return {'master': 'off', 'rules': {}}
    if STOPS.startswith('only:'):
        return {'master': 'off', 'rules': {STOPS[5:]: True}}
    raise ValueError(STOPS)


def ov_cpu_ticks():
    """utime + stime of every process of the module (the daemon and its children alive now), in clock ticks."""
    n = 0
    for pid in os.listdir('/proc'):
        if not pid.isdigit():
            continue
        try:
            cmd = open('/proc/%s/cmdline' % pid, 'rb').read()
            if b'ov_main' not in cmd:
                continue
            f = open('/proc/%s/stat' % pid).read().rsplit(')', 1)[1].split()
            n += int(f[11]) + int(f[12])
        except (OSError, ValueError, IndexError):
            continue
    return n


@scenario('m73-owner-walk')
def s_m73(gl_gone=False):
    """a12-73 (owner 24.11 15:00, ov_stops): the owner's scenario with 10 + 10 - the pair = WG t1 (10 servers) + OpenVPN v1 (10 hosts of
    the GL list, 4 ports each); the stop rules per --stops (default: all at their defaults). (1) the carrying WG server is blocked one
    after another 10 times: every WG server once, then OpenVPN (159, 034); (2) the carrying OpenVPN host is blocked one after another
    10 times: every OpenVPN host once; (3) everything failed: the kill switch holds the LAN (no leak), the next rounds; (4) every block
    ends: the pair returns to WireGuard (setting always, return_after 60 s). Per step: before -> after, seconds, the LAN gap (100 ms
    probes); storms (attempts per minute), overrides (165) and switched-off rules (166), the module's CPU."""
    l0 = leak()
    hosts = dict(OV_SERVERS, **OV_EXTRA)
    ov('restore', 'lab')
    ovpn_lab_up(extra=True)
    gl_store_f6(hosts)
    for f in ('model.json', 'secrets.json'):
        if os.path.exists(CONF + '/' + f):
            os.remove(CONF + '/' + f)
    ovpn_account_clean()
    ov('import')
    m = model() if os.path.exists(CONF + '/model.json') else {}
    pair = next((c for c in m.get('channels') or [] if c['role'] == 'pair'), {})
    t1 = next((t for t in m.get('tunnels') or [] if t['id'] == 't1'), None)
    v1 = next((e for e in m.get('openvpn') or [] if e.get('id') == 'v1'), {})
    ov_hosts = sorted({s.get('host') for s in v1.get('servers') or []})
    if not check('import: the pair is WG t1 + OpenVPN v1 with 10 OpenVPN hosts', pair.get('members') == ['t1', 'v1'] and t1 is not None
                 and len(ov_hosts) == 10, pair=pair.get('members'), ov_hosts=len(ov_hosts)):
        return
    act = next(s for s in m['servers'] if s['id'] == t1['active'])
    others = {next((s['host'] for s in m['servers'] if s['id'] == t['active']), None) for t in m['tunnels'] if t['id'] != 't1'}

    def usable_ids():
        return [x for x in t1['servers'] if any(s['id'] == x and s.get('usable') and re.match(r'[0-9.]+$', s.get('host') or '')
                                                and s['host'] not in others for s in m['servers'])]
    for i, name in enumerate(WALK_EXTRA[:max(0, 10 - len(usable_ids()))]):
        s = dict(act)
        s.update({'id': 'w%d' % (i + 1), 'host': '10.2%d.0.2' % (i + 1), 'port': 51820, 'pub': pub(name), 'usable': True})
        s.pop('host_name', None)
        m['servers'].append(s)
        t1['servers'].append(s['id'])
    open(CONF + '/model.json', 'w').write(json.dumps(m))
    n_list = len(usable_ids())
    if gl_gone:  # -73 indep: GL's VPN switched off entirely AND its config deleted after the import - the module runs from its copy
        gl_vpn_gone()
        before = open(CONF + '/model.json').read()
        rc, out, _ = ov('import')
        check('indep: GL has no VPN data - the import keeps the copy (VPN-OWN-171), model.json byte for byte the same',
              'VPN-OWN-171' in out and open(CONF + '/model.json').read() == before, out=out.strip()[-200:])
    rc, out, _ = ov('enable')
    check('enable -> VPN-OWN-051', 'VPN-OWN-051' in out, out=out.strip()[-200:])
    if gl_gone:
        st = json.load(open(LAB + '/gl/store.json'))
        check('indep: enabled with GL VPN off and deleted (no route_policy / wireguard / ovpnclient, no GL VPN files, no GL client)',
              not any(k in st['uci'] for k in ('route_policy', 'wireguard', 'ovpnclient')) and not os.path.exists(OV_LIST)
              and not os.path.exists(OV_AUTH) and not any(n.startswith(('wgclient', 'ovpnclient')) for n in st['uci']['network']))
    stops = stops_setting()
    if 'ovpn_login_pace' not in stops['rules'] and stops['master'] == 'on':
        # a12-80 (documented lab override): the OpenVPN half logs in 10 times within ~5 min (the reserve + 9 host changes) - more than
        # the account's pace allows (ovpn_login_pace: 6 per 10 min, VPN-OWN-174, exempt from the golden rule: the next login WAITS up
        # to 10 min). The scenario checks the walk ORDER (every host once), so the pace rule is switched off through the product's own
        # stop setting; the pace itself is covered by the unit suites (and by --stops only:ovpn_login_pace)
        stops = {'master': 'on', 'rules': dict(stops['rules'], ovpn_login_pace=False)}
    CUR['measured']['stops'] = stops
    # a12-80: the strict core rule of (1) - bridge OFF (the bridge ON with this pair: `bridge-ovpn-walk`)
    d = daemon_start(server_first='on', jitter=0, block_steps=[1800], warm='off', return_primary='always', return_after=60, hold=3,
                     stops=stops, bridge='off')
    blocked, steps, ov_steps = [], [], []
    cpu0, c0 = ov_cpu_ticks(), time.monotonic()
    try:
        alive = wait_for(lambda: ov_status().get('verdict') == 'alive', 90, 0.5)
        check('the OpenVPN reserve is up and alive', alive is not None, seconds=alive)
        lan_ok()
        mark0 = ev_mark()
        mark, t0 = ev_mark(), time.monotonic()
        # (1) WireGuard: the carrying server blocked one after another
        for step in range(n_list):
            ep = carrier_endpoint()
            ip = ep.split(':')[0] if ep else None
            if ip is None or carrier_tunnel() != 't1':
                break
            ts = time.monotonic()
            dead_ip(ip)
            blocked.append(ip)
            if step < n_list - 1:
                took = wait_transition(lambda: carrier_endpoint() is not None and carrier_endpoint().split(':')[0] not in blocked
                                       and gaps(time.monotonic() - 1.0, time.monotonic())['lost'] == 0, 90, 'server-change', 0.5,
                                       frm=ip, to='t1 next', proto='wg', step=step + 1)
                steps.append({'step': step + 1, 'from': ip, 'to': (carrier_endpoint() or ':').split(':')[0], 'seconds': took,
                              'carrier': carrier_tunnel(), 'at': round(ts - t0, 1), 'gap_ms': gaps(ts, time.monotonic())['gap_ms']})
                if took is None:
                    break
                time.sleep(2)
            else:
                took = wait_transition(lambda: carrier_tunnel() == 'v1'
                                       and gaps(time.monotonic() - 1.0, time.monotonic())['lost'] == 0, 90, 'walk-end-to-other', 0.5,
                                       frm=ip, to='v1', proto='wg->ovpn', step=step + 1)
                steps.append({'step': step + 1, 'from': ip, 'to': 'v1', 'seconds': took, 'carrier': carrier_tunnel(),
                              'at': round(ts - t0, 1), 'gap_ms': gaps(ts, time.monotonic())['gap_ms']})
        wg_s = round(time.monotonic() - t0, 1)
        ev = ev_lines(mark)
        i34 = next((i for i, e in enumerate(ev) if e[1] == 'VPN-OWN-034'), None)
        before = [e[1] for e in (ev[:i34] if i34 is not None else ev)]
        inner = [s for s in steps if s['to'] != 'v1']
        CUR['measured'].update({'wg_servers': n_list, 'wg_steps': steps, 'wg_seconds': wg_s})
        check('(1) WG: 9 blocks - each time a new WG server not blocked yet carries',
              len(inner) == n_list - 1 and all(s['seconds'] is not None and s['carrier'] == 't1' for s in inner)
              and len({s['to'] for s in inner}) == len(inner), steps=steps)
        i159 = next((i for i, e in enumerate(ev) if e[1] == 'VPN-OWN-159'), None)
        check('(1) WG: the 10th block ends the walk (159) and only then OpenVPN (034)',
              i159 is not None and i34 is not None and i159 < i34 and steps and steps[-1]['to'] == 'v1'
              and steps[-1]['seconds'] is not None, last=steps[-1] if steps else None)
        check('(1) WG: no guard held the walk (no 098 / 095 / 097 / 064 before 034)',
              not set(before) & {'VPN-OWN-098', 'VPN-OWN-095', 'VPN-OWN-097', 'VPN-OWN-064'}, codes=sorted(set(before)))
        # (2) OpenVPN: the carrying host blocked one after another (WG stays blocked)
        mark, t0 = ev_mark(), time.monotonic()
        ov_blocked = []
        for step in range(10):
            if carrier_tunnel() != 'v1':
                break
            host = ov_status().get('host')
            if host is None:
                break
            ts = time.monotonic()
            dead_ip(host)
            ov_blocked.append(host)
            if step < 9:
                took = wait_transition(lambda: ov_status().get('host') not in [None] + ov_blocked
                                       and ov_status().get('verdict') == 'alive'
                                       and gaps(time.monotonic() - 1.0, time.monotonic())['lost'] == 0, 150, 'server-change', 0.5,
                                       frm=host, to='v1 next host', proto='ovpn', step=step + 1)
                ov_steps.append({'step': step + 1, 'from': host, 'to': ov_status().get('host'), 'seconds': took,
                                 'carrier': carrier_tunnel(), 'at': round(ts - t0, 1), 'gap_ms': gaps(ts, time.monotonic())['gap_ms']})
                if took is None:
                    break
                time.sleep(2)
            else:
                ov_steps.append({'step': step + 1, 'from': host, 'to': None, 'at': round(ts - t0, 1)})
        ov_s = round(time.monotonic() - t0, 1)
        ev = ev_lines(mark)
        tried = [s['to'] for s in ov_steps if s.get('to')]
        CUR['measured'].update({'ov_steps': ov_steps, 'ov_seconds': ov_s})
        check('(2) OpenVPN: 9 blocks - each time a new OpenVPN host not blocked yet carries (every host once)',
              len([s for s in ov_steps if s.get('seconds') is not None]) == 9 and len(set(tried)) == len(tried) == 9,
              steps=ov_steps)
        # the dead WireGuard reserve's maintenance (an optional repair while OpenVPN carries) may be paced - only the OpenVPN walk counts
        ov_held = [(e[1], e[2].get('tunnel')) for e in ev if e[1] in ('VPN-OWN-098', 'VPN-OWN-111', 'VPN-OWN-113', 'VPN-OWN-097')
                   and e[2].get('tunnel') != 't1']
        CUR['measured']['ov_walk_held'] = ov_held
        CUR['measured']['ov_walk_held_full'] = [' '.join([e[1]] + ['%s=%s' % kv for kv in sorted(e[2].items())]) for e in ev
                                                if e[1] in ('VPN-OWN-098', 'VPN-OWN-174', 'VPN-OWN-111', 'VPN-OWN-113', 'VPN-OWN-097')][:8]
        CUR['measured']['reserve_held'] = len([e for e in ev if e[1] == 'VPN-OWN-098' and e[2].get('tunnel') == 't1'])
        check('(2) OpenVPN: no guard held the OpenVPN walk (no 098 / 111 / 113 / 097 of v1; the WG reserve maintenance may be paced)',
              not ov_held, held=ov_held[:5], codes=sorted({e[1] for e in ev}))
        # (3) everything failed: the kill switch holds; the next rounds for 45 s (storm / pacing measured)
        ts = time.monotonic()
        mark3 = ev_mark()
        time.sleep(45)
        g3 = gaps(ts + 10, time.monotonic())
        ev3 = ev_lines(mark3)
        att3 = len([e for e in ev3 if e[1] in ('VPN-OWN-012', 'VPN-OWN-065')])
        CUR['measured'].update({'killswitch_lan': g3, 'killswitch_attempts_45s': att3, 'killswitch_codes': sorted({e[1] for e in ev3})})
        check('(3) everything failed: the kill switch holds the LAN (no answer, no leak)', g3['sent'] > 0 and g3['lost'] == g3['sent']
              and leak() == l0, lan=g3, leak=leak() - l0)
        # (4) every block ends -> the return to WireGuard
        mark, t0 = ev_mark(), time.monotonic()
        for ip in blocked + ov_blocked:
            dead_ip(ip, False)
        blocked, ov_blocked = [], []
        ret = wait_transition(lambda: carrier_tunnel() == 't1' and gaps(time.monotonic() - 1.0, time.monotonic())['lost'] == 0, 240,
                              'return-primary', 0.5, frm='everything failed', to='t1', proto='->wg')
        ev = ev_lines(mark)
        g4 = gaps(t0, time.monotonic())
        CUR['measured'].update({'return_s': ret, 'lan_return': g4, 'return_codes': [e[1] for e in ev][-15:]})
        check('(4) everything back -> the pair is on WireGuard again', ret is not None, seconds=ret)
        evall = ev_lines(mark0)
        codes = [e[1] for e in evall]
        times = [e[0] for e in evall if e[1] in ('VPN-OWN-012', 'VPN-OWN-065')]
        per_min = max([sum(1 for y in times if x <= y < x + 60) for x in times] or [0])
        switches = [e[1] for e in evall if e[1] in ('VPN-OWN-034', 'VPN-OWN-063')]
        el = time.monotonic() - c0
        CUR['measured'].update({
            'attempts_total': len(times), 'attempts_max_per_minute': per_min, 'switches': switches,
            'override_165': codes.count('VPN-OWN-165'), 'off_166': codes.count('VPN-OWN-166'),
            'override_rules': sorted({e[2].get('rule') for e in evall if e[1] == 'VPN-OWN-165' and e[2].get('rule')}),
            'held_codes': {c: codes.count(c) for c in ('VPN-OWN-098', 'VPN-OWN-095', 'VPN-OWN-097', 'VPN-OWN-064', 'VPN-OWN-111',
                                                       'VPN-OWN-113', 'VPN-OWN-127', 'VPN-OWN-094') if c in codes},
            'cpu_percent': round(100.0 * (ov_cpu_ticks() - cpu0) / os.sysconf('SC_CLK_TCK') / el, 1) if el > 0 else None})
        st = status().get('stops') or {}
        check('status.stops shows the master switch and the last stops with their rule',
              st.get('master') == stops['master'] and isinstance(st.get('last'), list), master=st.get('master'),
              last=[(x.get('rule'), x.get('code')) for x in (st.get('last') or [])][-5:])
    finally:
        for ip in blocked:
            dead_ip(ip, False)
        for ip in locals().get('ov_blocked') or []:
            dead_ip(ip, False)
        daemon_stop(d)
    check('ISP leak counter unchanged over the whole scenario', leak() == l0, leak=leak() - l0)
    if gl_gone:  # owner 24.11 18:45: the module survives a reboot with GL's VPN gone (power cut: our kernel objects and RAM gone)
        power_cut_kernel()
        for pid in openvpn_pids():  # a power cut ends every process (the lab kills the module's openvpn children by pid)
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        ov('early')
        sh(['ip', 'link', 'set', 'br-lan', 'up'], ns='r')
        mark_b = ev_mark()
        d2 = daemon_start(server_first='on', jitter=0, block_steps=[1800], warm='off', return_primary='always', return_after=60, hold=3,
                          stops=stops, bridge='off')
        try:
            ok = lan_ok(40)
            alive = wait_for(lambda: ov_status().get('verdict') == 'alive', 90, 0.5)
            st = json.load(open(LAB + '/gl/store.json'))
            check('indep: after a simulated reboot the mode is on, the LAN goes through the own tunnels, the OpenVPN reserve is alive',
                  json.load(open(CONF + '/mode.json'))['mode'] == 'on' and ok and alive is not None and carrier_tunnel() == 't1',
                  boot=' '.join(l.split(' ')[1] for l in ev_since(mark_b) if ' ' in l)[:300], alive=alive, carrier=carrier_tunnel())
            check('indep: GL\'s VPN stays gone after the reboot (no GL VPN config, script, client, autostart link, hotplug)',
                  not any(k in st['uci'] for k in ('route_policy', 'wireguard', 'ovpnclient'))
                  and not any(os.path.lexists(x) for x in GL_SCRIPTS) and not os.path.exists(GL_HP)
                  and not any(n.endswith('vpn-client') for n in os.listdir('/etc/rc.d')) and not any(st['up'].values()))
            check('indep: no leak through the reboot', leak() == l0, leak=leak() - l0)
        finally:
            daemon_stop(d2)
    ov('restore', 'lab')
    check('return to GL: our openvpn processes are gone', not openvpn_cmdlines(), left=len(openvpn_cmdlines()))
    settings()


# a12-73 ----------------------------------------------------------------------------------------------------------------
NOMGMT = {'on': False}


def with_mode(mode, fn):
    ovpn_mode(mode)
    NOMGMT['on'] = mode == 'nomgmt'
    try:
        fn()
    finally:
        NOMGMT['on'] = False
        ovpn_mode('mgmt')


@scenario('n73-ovpn-nomgmt-scenario-b')
def s_n73_f6():
    """a12-73: scenario (б) with GL 4.11's openvpn (no management interface): the launch like GL, the same transitions."""
    with_mode('nomgmt', s_f6)


@scenario('n73-walk-ten-ovpn-nomgmt')
def s_n73_m72():
    """a12-73: the owner's walk (10 WG blocked one by one -> OpenVPN -> return) with GL 4.11's openvpn."""
    with_mode('nomgmt', m72_body)


@scenario('n73-walk-ten-ovpn-broken')
def s_n73_broken():
    """a12-73: (1) an openvpn that cannot run the module's launch at IMPORT: the GL OpenVPN client stays out of the pair (VPN-OWN-167);
    (2) imported as runnable, broken at enable: VPN-OWN-167 once, no start storm, and the WG walk keeps <= 20 s per server change
    (stand -72e: 51-76 s), after every WG server the walk ends (VPN-OWN-159) under the kill switch, the pair never pretends OpenVPN."""
    ov('restore', 'lab')
    ovpn_lab_up()
    gl_store_f6()
    ovpn_mode('broken')
    try:
        for f in ('model.json', 'secrets.json'):
            if os.path.exists(CONF + '/' + f):
                os.remove(CONF + '/' + f)
        rc, out, _ = ov('import')
        m = model() if os.path.exists(CONF + '/model.json') else {}
        pair = next((c for c in m.get('channels') or [] if c['role'] == 'pair'), {})
        notes = [n for n in m.get('notes') or [] if n.get('code') == 'VPN-OWN-167']
        check('n73 broken at import: the GL OpenVPN client is not a member (pair = WG only), VPN-OWN-167 names why',
              pair.get('members') == ['t1'] and not any(e.get('kind') == 'ovpn' for e in m.get('openvpn') or [])
              and any('options:data-ciphers' == n.get('detail') for n in notes), pair=pair.get('members'), notes=notes[:3],
              out=out.strip()[-200:])
    finally:
        ovpn_mode('nomgmt')
    with_mode('nomgmt', lambda: m72_body(broken=True))


GL_SAVED = LAB + '/gl-saved'


GL_SCRIPTS = ('/etc/init.d/vpn-client', GL_RTP)  # GL's VPN service + its route policy (glstub links in the lab)


def gl_save():
    """-73 indep: GL's whole VPN state of the lab (the store, GL's VPN files, scripts, links, hotplug) - put back by gl_put_back."""
    shutil.rmtree(GL_SAVED, ignore_errors=True)
    os.makedirs(GL_SAVED)
    shutil.copy(LAB + '/gl/store.json', GL_SAVED + '/store.json')
    for d in ('/etc/vpn_profiles.d', '/etc/openvpn'):
        if os.path.isdir(d):
            shutil.copytree(d, GL_SAVED + d)
    meta = {'links': sorted(n for n in os.listdir('/etc/rc.d') if n.endswith('vpn-client')),
            'hotplug': open(GL_HP).read() if os.path.exists(GL_HP) else None,
            'scripts': [x for x in GL_SCRIPTS if os.path.lexists(x)]}
    json.dump(meta, open(GL_SAVED + '/meta.json', 'w'))


def gl_put_back():
    shutil.copy(GL_SAVED + '/store.json', LAB + '/gl/store.json')
    for d in ('/etc/vpn_profiles.d', '/etc/openvpn'):
        shutil.rmtree(d, ignore_errors=True)
        if os.path.isdir(GL_SAVED + d):
            shutil.copytree(GL_SAVED + d, d)
    meta = json.load(open(GL_SAVED + '/meta.json'))
    for x in meta['scripts']:
        if not os.path.lexists(x):
            os.symlink(LAB + '/gl/glstub.py', x)
    for n in meta['links']:
        open('/etc/rc.d/' + n, 'w').close()
    if meta['hotplug'] is not None and not os.path.exists(GL_HP):
        open(GL_HP, 'w').write(meta['hotplug'])


def gl_vpn_gone():
    """-73 indep (the owner 24.11: «если я в GL вообще выключу VPN»): GL's VPN switched off entirely (the global switch and every rule
    '0', the clients' autostart '0', down), then its whole VPN config deleted: route_policy, wireguard, ovpnclient, the GL VPN clients of
    network, GL's server lists, OpenVPN profiles and auth file."""
    st = json.load(open(LAB + '/gl/store.json'))
    u = st['uci']
    rp = u.get('route_policy') or {}
    for n in rp:
        if n != '.order' and 'enabled' in rp[n]:
            rp[n]['enabled'] = '0'
    for n in [x for x in u['network'] if x != '.order' and u['network'][x].get('proto') in ('wgclient', 'ovpnclient')]:
        u['network'].pop(n)
        u['network']['.order'].remove(n)
        st['up'].pop(n, None)
    for cfg in ('route_policy', 'wireguard', 'ovpnclient'):
        u.pop(cfg, None)
    with open(LAB + '/gl/store.json', 'w') as f:
        json.dump(st, f, indent=1, sort_keys=True)
    for d in ('/etc/vpn_profiles.d', '/etc/openvpn'):
        shutil.rmtree(d, ignore_errors=True)
    # owner 24.11 18:45 («GL мы вообще не задействуем»): GL's VPN scripts removed entirely too - the service, its route policy, its
    # autostart links, its failover hotplug
    for x in GL_SCRIPTS:
        if os.path.lexists(x):
            os.remove(x)
    for n in os.listdir('/etc/rc.d'):
        if n.endswith('vpn-client'):
            os.remove('/etc/rc.d/' + n)
    if os.path.exists(GL_HP):
        os.remove(GL_HP)
    note('GL VPN off entirely and deleted', network=u['network']['.order'])


@scenario('indep-gl-off-owner-walk')
def s_indep_walk():
    """-73 indep (owner 24.11 ~15:15): the import, then GL's VPN switched off entirely AND its config deleted - the import keeps the
    module's copy (VPN-OWN-171), the mode enables and runs the owner's m73 walk (10 WG + 10 OpenVPN, the return) from the copy only."""
    ov('restore', 'lab')  # GL as GL (an earlier scenario may have left the mode on): the state put back afterwards
    ovpn_lab_up(extra=True)
    gl_store_f6(dict(OV_SERVERS, **OV_EXTRA))
    gl_save()
    try:
        s_m73(gl_gone=True)
    finally:
        gl_put_back()


@scenario('indep-return-restores-gl')
def s_indep_return():
    """-73 indep: enabling switches GL's VPN off ENTIRELY (every GL VPN rule off, the global switch, the clients, vpn-client, the failover
    hotplug); GL switching a rule on again is healed (VPN-OWN-157 item=rules); «Вернуть управление GL» restores GL exactly as before -
    the rules that were on are on, the rule that was off stays off (GL before == after, no VPN-OWN-158)."""
    ov('restore', 'lab')
    check('precondition: GL runs as GL (global switch on, rules present)', (json.load(open(LAB + '/gl/store.json'))['uci'].get(
        'route_policy') or {}).get('global', {}).get('enabled') == '1')
    st = json.load(open(LAB + '/gl/store.json'))
    rp = st['uci']['route_policy']
    rules = [n for n in rp['.order'] if rp[n].get('.type') == 'rule']
    rp[rules[-1]]['enabled'] = '0'  # one rule the owner keeps off in GL: it must stay off after the return
    with open(LAB + '/gl/store.json', 'w') as f:
        json.dump(st, f, indent=1, sort_keys=True)
    before = gl_state()
    nr0 = json.load(open(LAB + '/gl/store.json')).get('net_reloads', 0)
    rc, out, _ = ov('enable')
    st = json.load(open(LAB + '/gl/store.json'))
    rp = st['uci']['route_policy']
    check('stage V -72e (GL ip rules 800/6000/9910/9920, 12-13 dnsmasq in the mode): after the GL VPN rules and switch went off the '
          'kernel follows the GL config - one `ubus call network reload`', st.get('net_reloads', 0) == nr0 + 1,
          reloads=st.get('net_reloads', 0) - nr0)
    off = {n: rp[n].get('enabled') for n in rules}
    check('enable -> VPN-OWN-051, VPN-OWN-156 names the rules', 'VPN-OWN-051' in out and re.search(r'VPN-OWN-156 items=\S*rules', out),
          out=out.strip()[-300:])
    check('GL VPN off entirely: every GL VPN rule off, the global switch off, the clients down, vpn-client disabled, the hotplug moved',
          all(v == '0' for v in off.values()) and rp['global'].get('enabled') == '0' and not any(st['up'].values())
          and not any(n.endswith('vpn-client') for n in os.listdir('/etc/rc.d')) and not os.path.exists(GL_HP), rules=off, up=st['up'])
    gt = (status().get('gl_takeover') or {}).get('state') or {}
    check('the observer shows the rules taken (rules: off)', gt.get('rules') == 'off', state=gt)
    # GL switches one of its VPN rules on again (its pages / its button): the healer switches it off again
    rp[rules[0]]['enabled'] = '1'
    with open(LAB + '/gl/store.json', 'w') as f:
        json.dump(st, f, indent=1, sort_keys=True)
    old = open(CONF + '/settings.json').read()
    s2 = json.loads(old)
    s2['gl_watch'] = 5
    open(CONF + '/settings.json', 'w').write(json.dumps(s2))
    ev0 = len(open(RAM + '/events.log').read())
    d = subprocess.Popen(['ip', 'netns', 'exec', 'r'] + ov_argv('daemon'), stdout=open(LAB + '/daemon.out', 'a'),
                         stderr=subprocess.STDOUT)
    took = wait_for(lambda: json.load(open(LAB + '/gl/store.json'))['uci']['route_policy'][rules[0]].get('enabled') == '0', 30)
    daemon_stop(d)
    open(CONF + '/settings.json', 'w').write(old)
    new = open(RAM + '/events.log').read()[ev0:]
    check('GL switched a VPN rule on -> the healer switched it off again (VPN-OWN-157 item=rules ok=true)',
          took is not None and 'VPN-OWN-157 item=rules ok=true' in new, seconds=took, new=new[-300:])
    ev1 = len(open(RAM + '/events.log').read())
    rc, out, _ = ov('restore', 'lab')
    after = gl_state()
    check('«Вернуть управление GL»: GL before == after (rules as they were - the off one stays off, global switch, autostart, '
          'vpn-client links, hotplug, marker, GL rules, ip rules)', after == before,
          before={k: v for k, v in before.items() if after.get(k) != v}, after={k: v for k, v in after.items() if before.get(k) != v})
    check('the return named no difference (no VPN-OWN-158)', 'VPN-OWN-158' not in open(RAM + '/events.log').read()[ev1:])
    settings()


RID_N = [0]


def ownvpn_rpc(req):
    rc, out, err = sh(ov_argv('rpc', 'ownvpn'), ns='r', stdin=json.dumps(req))
    try:
        ans = json.loads(out.strip().split('\n')[-1])
    except (ValueError, IndexError):
        ans = {'done': None, 'out': out[-300:], 'err': err[-300:]}
    note('rpc ' + str(req.get('action')), ans={k: v for k, v in ans.items() if k not in ('servers', 'lines')}, err=err[-300:])
    return ans


def ownvpn_edit(*ops):
    RID_N[0] += 1
    rev = ownvpn_rpc({'action': 'servers_get'}).get('rev')
    return ownvpn_rpc({'action': 'edit', 'base': rev, 'rid': 'lab-%06d' % RID_N[0], 'ops': list(ops)})


def lost(t0, t1):
    g = gaps(t0, t1)
    return {'sent': g['sent'], 'lost': g['lost'], 'max_gap': g.get('max_gap')}


@scenario('srv81-edit')
def s_srv81():
    """a12-81 (owner 25.11, the page «Servers and lines»): the batch write «ownvpn edit» under a running daemon on the real kernel: the
    carrying server switched off / removed leaves by the normal change (make-before-break, the LAN never stops, the tunnel devices stay
    the same), no live server left in the protocol -> the pair moves (034), the owner's order is walked, a lane off / on, no leak."""
    l0 = leak()
    write_list(['203.0.113.10', 'lane.test'])
    settings(**F3_SETTINGS)
    if os.path.exists(LANE_LOG):
        os.rename(LANE_LOG, LANE_LOG + '.%d' % time.time())
    PROCS.append(subprocess.Popen(['ip', 'netns', 'exec', 'lan', 'python3', HERE + '/probe.py', 'send', '203.0.113.10:7007', LANE_LOG, '0.1']))
    out = reenable(True)
    check('enabled with a lane', 'VPN-OWN-051' in out, out=out[-200:])
    mark = ev_mark()
    d = daemon_start(**F3_SETTINGS)
    check('the LAN works', lan_ok(), carrier=carrier_endpoint())
    v = ownvpn_rpc({'action': 'servers_get'})
    sa1 = sid('10.1.0.2')
    row = next((x for x in v.get('servers') or [] if x['id'] == sa1), {})
    walk = next((m['walk'] for x in v.get('lines') or [] if x['line'] == 'c1' for m in x['members'] if m['tunnel'] == 't1'), [])
    check('servers_get: the carrier, its line, the real walk', row.get('state') == 'carrier' and row.get('carries') == ['c1'] and walk and sa1 not in walk,
          row=row, walk=walk)
    ids0 = kern()['links']
    # 1. the carrying server is switched off
    t0 = time.monotonic()
    a = ownvpn_edit({'op': 'enable', 'server': sa1, 'on': False})
    check('1 edit: the carrying server off -> VPN-OWN-179, leaving', a.get('done') is True and a.get('leaving') == [sa1]
          and (a.get('results') or [{}])[0].get('code') == 'VPN-OWN-179', ans=a)
    sw = wait_transition(lambda: carrier_endpoint() is not None and '10.1.0.2' not in carrier_endpoint(), 25, 'server-change', frm=sa1,
                         proto='wg', why='owner-off')  # a12-82 merge: measured, no time limit
    time.sleep(2)
    g = lost(t0, time.monotonic())
    ev = ' '.join(ev_since(mark))
    m = model()
    check('1 the normal change: another server of the walk (VPN-OWN-012), the pair stays on t1', sw is not None and carrier_tunnel() == 't1'
          and next(x['active'] for x in m['tunnels'] if x['id'] == 't1') == walk[0] and 'VPN-OWN-012' in ev, seconds=sw, to=carrier_endpoint(), walk=walk)
    check('1 the LAN never stopped (<= 2 lost probes of 100 ms), the tunnel devices are the same (nothing restarted)', g['lost'] <= 2
          and kern()['links'] == ids0, gaps=g, links=kern()['links'])
    v = ownvpn_rpc({'action': 'servers_get'})
    row = next(x for x in v['servers'] if x['id'] == sa1)
    check('1 the page: off, not leaving, not in any walk', row['state'] == 'off' and not row.get('leaving') and not any(
        sa1 in (q['walk'] or []) for x in v['lines'] for q in x['members']), row=row)
    # 2. the carrying server is removed; the first one comes back on
    cur = next(x['active'] for x in model()['tunnels'] if x['id'] == 't1')
    t0 = time.monotonic()
    a = ownvpn_edit({'op': 'enable', 'server': sa1, 'on': True}, {'op': 'remove', 'server': cur})
    sw = wait_transition(lambda: not any(s['id'] == cur for s in model()['servers']), 30, 'server-change', frm=cur, proto='wg',
                         why='owner-remove')
    time.sleep(2)
    g = lost(t0, time.monotonic())
    ev = ' '.join(ev_since(mark))
    k = kern()
    check('2 the removed carrier left by the normal change, then out of the copy (VPN-OWN-178); its peer is gone', a.get('leaving') == [cur] and sw is not None
          and 'VPN-OWN-178 server=' + cur in ev and len([x for x in k['peers'] if x['dev'] == 'ovw1']) == 1, ans=a, seconds=sw, peers=k['peers'])
    check('2 the LAN never stopped', g['lost'] <= 2 and k['links'] == ids0, gaps=g)
    check('2 tombstone: «Update from GL» does not bring it back', cur not in [x['id'] for x in (ov('refresh') and model())['servers']]
          and len(model()['own']['removed']) == 1, removed=model()['own'].get('removed'))
    # 3. no live server left in t1's protocol list -> the pair moves (034); t1 sleeps
    t1 = next(x for x in model()['tunnels'] if x['id'] == 't1')
    by = {s['id']: s for s in model()['servers']}
    rest = [i for i in t1['servers']]
    used2 = next(x['active'] for x in model()['tunnels'] if x['id'] == 't2')
    t0 = time.monotonic()
    a = ownvpn_edit(*[{'op': 'members', 'tunnel': 't1', 'servers': [t1['active']]}, {'op': 'enable', 'server': t1['active'], 'on': False}])
    check('3 edit accepted (the pair still has t2)', a.get('done') is True and a.get('leaving') == [t1['active']], ans=a, t2=by[used2]['host'], rest=rest)
    sw = wait_transition(lambda: carrier_tunnel() == 't2', 30, 'walk-end-to-other', frm='t1', to='t2', proto='wg->wg', why='owner-edit')
    time.sleep(2.5)
    g = lost(t0, time.monotonic())
    ev = ' '.join(ev_since(mark))
    check('3 no live server in the line -> the pair moved to the other member (VPN-OWN-034), the LAN never stopped', sw is not None
          and 'VPN-OWN-034' in ev and g['lost'] <= 2, seconds=sw, gaps=g)
    check('3 the tunnel without servers left the kernel, t2 and the lane untouched', wait_for(lambda: 'ovw1' not in kern()['links'], 15) is not None
          and {k2: v2 for k2, v2 in kern()['links'].items() if k2 != 'ovw1'} == {k2: v2 for k2, v2 in ids0.items() if k2 != 'ovw1'}, links=kern()['links'])
    # 4. the servers come back: t1 wakes as the reserve; the owner's order is walked
    others = [s['id'] for s in model()['servers'] if s.get('country') == 'de' and s.get('usable') and s['host'] != by[used2]['host']]
    a = ownvpn_edit({'op': 'members', 'tunnel': 't1', 'servers': others}, {'op': 'enable', 'server': t1['active'], 'on': True},
                    {'op': 'order', 'proto': 'wg', 'ids': list(reversed(others))}, {'op': 'mode', 'proto': 'wg', 'mode': 'list'})
    up = wait_for(lambda: 'ovw1' in kern()['links'], 20)
    check('4 t1 is back in the state as the hot reserve', a.get('done') is True and up is not None, ans=a, seconds=up)
    time.sleep(3)
    ov('switch', 'c1', 't1')
    check('4 the pair is on t1 again (the owner)', wait_transition(lambda: carrier_tunnel() == 't1', 10, 'owner-switch', frm='t2', to='t1') is not None and lan_ok(), carrier=carrier_endpoint())
    mm = model()
    t1 = next(x for x in mm['tunnels'] if x['id'] == 't1')
    i = t1['servers'].index(t1['active'])
    want = (t1['servers'][i + 1:] + t1['servers'][:i])
    name = next(n for n, ip in SERVERS.items() if ip == next(s['host'] for s in mm['servers'] if s['id'] == t1['active']))
    dead(name)
    sw = wait_transition(lambda: next(x['active'] for x in model()['tunnels'] if x['id'] == 't1') != t1['active'], 25, 'server-change',
                         frm=t1['active'], proto='wg', why='my-order')
    now = next(x['active'] for x in model()['tunnels'] if x['id'] == 't1')
    ok = lan_ok()
    dead(name, False)
    check('4 «my order»: the server after the failed one carries', sw is not None and now == want[0] and ok, order=t1['servers'], failed=t1['active'], now=now)
    # 5. the lane off and on
    ok, dl = lane_via('snl1', 2)
    c0, ids1 = lane_counters(), kern()['links']
    t0 = time.monotonic()
    a = ownvpn_edit({'op': 'lane', 'line': 'c2', 'on': False})
    off = wait_for(lambda: 'ovw3' not in kern()['links'], 20)
    time.sleep(1)
    c1 = lane_counters()
    time.sleep(2)
    c2 = delta(c1, lane_counters())
    rc, rl, _ = sh(['ip', '-j', '-4', 'rule', 'show'], ns='r')
    check('5 lane off (VPN-OWN-191): its tunnel and rule are gone, its traffic goes through the pair', a.get('done') is True and ok and off is not None
          and c2['lane_via_pair'] >= 5 and c2['lane_via_snl1'] == 0 and not any(x['priority'] == 5212 for x in json.loads(rl)), ans=a, delta=c2, before=dl)
    g = lost(t0, time.monotonic())
    check('5 the pair never noticed', g['lost'] <= 1 and kern()['links'].get('ovw1') == ids1['ovw1'] and kern()['links'].get('ovw2') == ids1['ovw2'], gaps=g)
    a = ownvpn_edit({'op': 'lane', 'line': 'c2', 'on': True})
    back = wait_transition(lambda: lane_any(1.0), 30, 'lane-change', to='c2', why='lane-on')
    check('5 lane on: its own tunnel carries it again', a.get('done') is True and back is not None, seconds=back)
    # 6. refusals
    a = ownvpn_rpc({'action': 'edit', 'base': 0, 'rid': 'lab-stale-1', 'ops': [{'op': 'mode', 'proto': 'wg', 'mode': 'list'}]})
    check('6 a stale revision is refused, nothing written', a.get('why') == 'revision', ans=a)
    a = ownvpn_edit(*[{'op': 'enable', 'server': s['id'], 'on': False} for s in model()['servers'] if s.get('usable')])
    check('6 a line without any server is refused (VPN-OWN-180)', a.get('done') is False and any(x['code'] == 'VPN-OWN-180' for x in a.get('errors') or []), ans=a)
    check('the daemon is alive, the LAN works', d.poll() is None and lan_ok())
    daemon_stop(d)
    check('ISP leak counters unchanged', leak() == l0 and lane_counters()['leak_lane'] == c0['leak_lane'], leak=leak() - l0)
    ov('restore', 'lab')
    lanes_store(False)
    os.remove(CONF + '/model.json')
    ov('import')
    ov('enable')
    settings()


@scenario('srv81-ovpn')
def s_srv81_ovpn():
    """a12-81: the same edits for OpenVPN hosts under a running daemon: an order / name / pin edit never touches a running process; a host
    switched off under the hot reserve and under the carrier leaves by the executor's own change; no host left -> the pair moves to
    WireGuard (034) and the processes stop; a .conf / .zip through the RPC; the measured ping of the carrier."""
    l0 = leak()
    ov('restore', 'lab')
    ovpn_lab_up()
    gl_store_f6()
    for f in ('model.json', 'secrets.json', 'ovpn-logins.json', 'ovpn-acct.json'):  # the earlier scenarios' logins: not this one's pace
        if os.path.exists(CONF + '/' + f):
            os.remove(CONF + '/' + f)
    ov('import')
    rc, out, _ = ov('enable')
    check('enable -> VPN-OWN-051', 'VPN-OWN-051' in out, out=out.strip()[-200:])
    d = daemon_start(server_first='on', attempts_per_min=20, jitter=0, return_primary='never', bridge='on')
    alive = wait_for(lambda: ov_status().get('verdict') == 'alive', 60, 0.5)
    check('the OpenVPN hot reserve is alive', alive is not None, seconds=alive, ovpn=ov_status())

    def view():
        return ownvpn_rpc({'action': 'servers_get'})

    def hosts(v=None):
        return {(x['host'], x['port']): x for x in (v or view()).get('servers') or [] if x['proto'] == 'ovpn'}

    def standing_host():
        return next((x['id'] for x in hosts().values() if x.get('reserves') or x.get('carries')), None)
    v = view()
    h = hosts(v)
    cur = standing_host()
    check('servers_get: 8 hosts with stable ids, the reserve host is named', len(h) == 8 and cur is not None, ids=sorted(x['id'] for x in h.values()), cur=cur)
    wait_for(lambda: any(x.get('ping_ms') is not None for x in view()['servers']), 15)
    pings = {x['id']: (x.get('ping_ms'), x.get('ping_ago')) for x in view()['servers'] if x.get('ping_ms') is not None}
    check('the measured ping of the carrying WireGuard server (and only of servers really measured)', bool(pings) and all(k.startswith('s') for k in pings), pings=pings)
    # 1 an edit that only orders / names
    pids, mark = openvpn_pids(), ev_mark()
    ids = [x['id'] for x in h.values()]
    a = ownvpn_edit({'op': 'order', 'proto': 'ovpn', 'ids': list(reversed(ids))}, {'op': 'mode', 'proto': 'ovpn', 'mode': 'list'},
                    {'op': 'edit', 'server': cur, 'name': 'Мост', 'country': 'de'}, {'op': 'pin', 'proto': 'ovpn', 'server': ids[-1]})
    time.sleep(6)
    check('1 order / mode / name / pin: the running process is the same one, still alive', a.get('done') is True and openvpn_pids() == pids
          and ov_status().get('verdict') == 'alive' and standing_host() == cur, ans=a, before=pids, after=openvpn_pids())
    # 2 the host of the hot reserve is switched off
    so = {k: [x['id'] for x in h.values() if x['host'] == ip] for k, ip in OV_SERVERS.items()}
    good = {k: next(x['id'] for x in h.values() if x['host'] == ip and x['port'] == 1231) for k, ip in OV_SERVERS.items()}
    other = next(k for k in good if good[k] != cur)
    a = ownvpn_edit({'op': 'mode', 'proto': 'ovpn', 'mode': 'fastest'}, {'op': 'pin', 'proto': 'ovpn', 'server': good[other]},
                    {'op': 'enable', 'server': cur, 'on': False})
    sw = wait_for(lambda: standing_host() == good[other] and ov_status().get('verdict') == 'alive', 60, 0.5)
    check('2 the host under the reserve off -> the executor moved to the next one (the pinned host)', a.get('leaving') == [cur] and sw is not None, ans=a, seconds=sw,
          now=standing_host(), want=good[other])
    # 3 the pair on OpenVPN; its host is removed
    ov('switch', 'c1', 'v1')
    check('3 the pair is on OpenVPN', wait_for(lambda: carrier_tunnel() == 'v1', 10) is not None and lan_ok(), ovpn=ov_status())
    first = next(k for k in good if k != other)
    t0 = time.monotonic()
    a = ownvpn_edit({'op': 'enable', 'server': good[first], 'on': True}, {'op': 'pin', 'proto': 'ovpn', 'server': good[first]},
                    {'op': 'remove', 'server': good[other]})
    sw = wait_for(lambda: standing_host() == good[first] and ov_status().get('verdict') == 'alive', 60, 0.5)
    back = wait_for(lambda: carrier_tunnel() == 'v1' and not status().get('bridge'), 60, 0.5)
    ok = lan_ok(30)
    g = lost(t0, time.monotonic())
    CUR['measured']['ovpn_carrier_removed'] = {'seconds': sw, 'back': back, 'lan': g}
    check('3 the removed carrying host: the LAN over the bridge, the change inside OpenVPN behind it, back on OpenVPN, nothing lost, the host is out of the copy',
          a.get('leaving') == [good[other]] and sw is not None and back is not None and ok and g['lost'] <= 2
          and wait_for(lambda: good[other] not in [x['id'] for x in hosts().values()], 15) is not None, ans=a, seconds=sw, back=back, lan=g, carrier=carrier_tunnel())
    # 4 no OpenVPN host left
    wait_for(lambda: carrier_tunnel() is not None, 5)
    t0 = time.monotonic()
    a = ownvpn_edit(*[{'op': 'enable', 'server': x['id'], 'on': False} for x in hosts().values() if x.get('leaving') != 'remove'])
    sw = wait_for(lambda: carrier_tunnel() == 't1', 40, 0.5)
    ok = lan_ok(20)
    time.sleep(1)
    gone = wait_for(lambda: not openvpn_pids(), 20)
    check('4 every OpenVPN host off -> the pair is on WireGuard (VPN-OWN-034), the processes are stopped', a.get('done') is True and sw is not None and ok and gone is not None,
          ans=a, seconds=sw, lan=lost(t0, time.monotonic()), pids=openvpn_pids())
    # 5 files through the RPC
    conf = '[Interface]\nPrivateKey = %s\nAddress = 10.66.0.2/32\n[Peer]\nPublicKey = %s\nAllowedIPs = 0.0.0.0/0\nEndpoint = %s:51820\n' % (
        key('i1'), pub('se1'), SERVERS['se1'])
    import io
    import zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('lab/de105.nordvpn.com.conf', conf)
    with open('/tmp/homensai-ov-upload', 'wb') as f:
        f.write(b.getvalue())
    pv = ownvpn_rpc({'action': 'parse', 'name': 'lab.zip'})
    row = (pv.get('items') or [{}])[0]
    check('5 a zip through the RPC: the account is recognised, no key in the answer, the file is erased', pv.get('done') is True and row.get('result') == 'account'
          and key('i1') not in json.dumps(pv) and not os.path.exists('/tmp/homensai-ov-upload'), row=row)
    a = ownvpn_edit({'op': 'add', 'from': {'token': pv.get('token'), 'n': 0}, 'lines': ['t1'], 'place': 'first'})
    new = (a.get('results') or [{}])[0].get('id')
    rc, out, _ = ov('server', 't1', str(new))
    check('5 the added server really carries (the owner chose it)', a.get('done') is True and carrier_endpoint() == SERVERS['se1'] + ':51820' and lan_ok(), ans=a,
          carrier=carrier_endpoint())
    check('the daemon is alive, no leak', d.poll() is None and leak() == l0, leak=leak() - l0)
    daemon_stop(d)
    ov('restore', 'lab')
    st = json.load(open(LAB + '/gl/store.json'))
    u = gl_store()['uci']
    st['uci']['network'], st['uci']['route_policy'], st['uci']['ovpnclient'] = u['network'], u['route_policy'], u['ovpnclient']
    json.dump(st, open(LAB + '/gl/store.json', 'w'), indent=1, sort_keys=True)
    for f in ('model.json', 'secrets.json', 'ovpn-logins.json', 'ovpn-acct.json'):
        if os.path.exists(CONF + '/' + f):
            os.remove(CONF + '/' + f)
    ov('import')
    ov('enable')
    settings()


BASELINE = {'iptables': [], 'nft': []}
GLBASE = {}


# a12-80 kernel fix ------------------------------------------------------------------------------------------------------------------
# owner 25.11 «мост» (setting bridge, product default ON): the carrying WireGuard tunnel dies -> the LAN goes AT ONCE through the live
# member of the other protocol (VPN-OWN-175) while the walk over the dead tunnel's remaining servers goes on behind it; a server that
# answers -> back to it (VPN-OWN-034 from the bridge member); none -> the walk ends (VPN-OWN-159 bridge=end) and the bridge member stays
# the carrier. The CORE RULE (every live server of the protocol before the other protocol) holds only if EVERY remaining server is
# really tried while the bridge carries - these scenarios list those attempts from the events.
def bridge_tried(ev, tid, i0, i1):
    """The servers of `tid` attempted between event indexes i0..i1 (VPN-OWN-012 server change / VPN-OWN-055 all-dead change), in order."""
    return [e[2].get('server') for e in ev[i0:i1] if e[1] in ('VPN-OWN-012', 'VPN-OWN-055') and e[2].get('tunnel') == tid
            and e[2].get('server')]


def ev_index(ev, code, start=0, **fields):
    return next((i for i, e in enumerate(ev) if i >= start and e[1] == code and all(e[2].get(k) == v for k, v in fields.items())), None)


def grow_t1(m, n=10):
    """t1's server list grown to n usable lab servers (WALK_EXTRA, identity i1); -> the usable ids in list order."""
    t1 = next(t for t in m['tunnels'] if t['id'] == 't1')
    act = next(s for s in m['servers'] if s['id'] == t1['active'])
    others = {next((s['host'] for s in m['servers'] if s['id'] == t['active']), None) for t in m['tunnels'] if t['id'] != 't1'}

    def usable():
        return [x for x in t1['servers'] if any(s['id'] == x and s.get('usable') and re.match(r'[0-9.]+$', s.get('host') or '')
                                                and s['host'] not in others for s in m['servers'])]
    for i, name in enumerate(WALK_EXTRA[:max(0, n - len(usable()))]):
        s = dict(act)
        s.update({'id': 'w%d' % (i + 1), 'host': '10.2%d.0.2' % (i + 1), 'port': 51820, 'pub': pub(name), 'usable': True})
        s.pop('host_name', None)
        m['servers'].append(s)
        t1['servers'].append(s['id'])
    return usable()


def bridge_round(mark, t0, hosts, member, want_back=None, timeout=300):
    """Wait for one bridge round after the blocks of the walked tunnel t1 were set at t0: VPN-OWN-175, then the way back to t1 on
    `want_back` (034) or - want_back None - the end of the walk (159 bridge=end). -> facts."""
    proto = 'wg->ovpn' if member == 'v1' else 'wg->wg'
    tb = wait_transition(lambda: ev_index(ev_lines(mark), 'VPN-OWN-175') is not None, BRIDGE_START_MAX, 'bridge-start', 0.3,
                         frm='t1', to=member, proto=proto)
    carrier_b = carrier_tunnel()
    t_b = time.monotonic()
    if want_back is not None:
        done = wait_transition(lambda: carrier_tunnel() == 't1' and (carrier_endpoint() or ':').split(':')[0] == hosts[want_back],
                               timeout, 'bridge-back', 0.5, frm=member, to='t1 ' + str(want_back),
                               proto='ovpn->wg' if member == 'v1' else 'wg->wg')
    else:
        done = wait_transition(lambda: ev_index(ev_lines(mark), 'VPN-OWN-159', tunnel='t1') is not None, timeout, 'bridge-walk-end', 0.5,
                               frm='t1 (every server)', to=member, proto=proto)
    t_d = time.monotonic()
    ev = ev_lines(mark)
    i175 = ev_index(ev, 'VPN-OWN-175')
    i_back = ev_index(ev, 'VPN-OWN-034', i175 or 0, to='t1', **{'from': member}) if i175 is not None else None
    i159 = ev_index(ev, 'VPN-OWN-159', i175 or 0, tunnel='t1') if i175 is not None else None
    i_end = i_back if want_back is not None else i159
    tried = bridge_tried(ev, 't1', i175 or 0, i_end if i_end is not None else len(ev))
    lan = gaps(t_b + 1.0, t_d - (1.0 if want_back is not None else 0.0))  # the walk itself: after the bridge carried, before the way back
    return {'bridge_s': tb, 'carrier_bridged': carrier_b, 'done_s': None if done is None else round(t_d - t0, 1), 'i175': i175,
            'e175': ev[i175][2] if i175 is not None else None, 'i_back': i_back, 'i159': i159,
            'e_back': ev[i_back][2] if i_back is not None else None,  # a12-82 L12: the way back says bridge=back
            'e159': ev[i159][2] if i159 is not None else None, 'tried': tried, 'lan_walk': lan, 'lan_all': gaps(t0, t_d),
            'codes': [e[1] for e in ev][-40:],
            # a12-83 lab: the attempts of t1 BEFORE the bridge start (a first server step can run before 175 when the member's
            # verdict is not in yet) and the whole event trail of the round (code + the fields that tell the order)
            'pre_tried': bridge_tried(ev, 't1', 0, i175) if i175 is not None else bridge_tried(ev, 't1', 0, len(ev)),
            'trail': [' '.join([e[1]] + ['%s=%s' % (k, e[2][k]) for k in ('tunnel', 'server', 'from', 'to', 'bridge', 'all_dead', 'why')
                                         if k in e[2]]) for e in ev][:80]}


def bridge_checks(tag, r, member, blocked_ids, first_id, want_back=None):
    check('%s the bridge started (VPN-OWN-175 t1 -> %s) after the block (measured), the LAN carried by %s'
          % (tag, member, member), r['bridge_s'] is not None
          and (r['e175'] or {}).get('to') == member and (r['e175'] or {}).get('from') == 't1' and r['carrier_bridged'] == member,
          seconds=r['bridge_s'], e175=r['e175'], carrier=r['carrier_bridged'])
    check('%s the LAN kept working during the walk behind the bridge (100 ms probes: no gap over 300 ms)' % tag,
          r['lan_walk']['sent'] > 0 and r['lan_walk']['gap_ms'] <= 300, lan=r['lan_walk'])
    tried = r['tried']
    check('%s every walked server was tried once, never the dead carrier server again, never a repeat' % tag,
          len(tried) == len(set(tried)) and first_id not in tried, tried=tried)
    if want_back is None:
        want = sorted(x for x in blocked_ids if x != first_id)
        check('%s EVERY remaining WG server of t1 was tried while the bridge carried (the core rule)' % tag, sorted(tried) == want,
              tried=tried, want=want)
        check('%s none answered: the walk ended (VPN-OWN-159 bridge=end) after the bridge start, no way back to t1' % tag,
              r['i159'] is not None and (r['e159'] or {}).get('bridge') == 'end' and r['i_back'] is None,
              e159=r['e159'], seconds=r['done_s'], codes=r['codes'])
    else:
        check('%s the servers tried before the live one were all dead ones (the walk went on behind the bridge)' % tag,
              all(x in blocked_ids for x in tried if x != want_back) and (not tried or tried[-1] == want_back),
              tried=tried, live=want_back)
        check('%s the live WG server answered: back to t1 on it (VPN-OWN-034 %s -> t1 = the way back of the bridge), no VPN-OWN-159' % (tag, member),
              r['i_back'] is not None and r['done_s'] is not None and r['i159'] is None, seconds=r['done_s'], codes=r['codes'])
        check('%s the way back line says bridge=back (a12-82 L12)' % tag, (r['e_back'] or {}).get('bridge') == 'back', e_back=r['e_back'])


@scenario('bridge-walk-wg')
def s_bridge_wg():
    """a12-80 (owner 25.11, the bridge ON - the product default): the pair t1 (10 WG servers) + t2. (A) the carrier server and 8 others of
    t1 blocked, one left alive: 175 at once (t2 carries), the walk over t1 goes on behind the bridge, the live one answers -> back to t1
    on it (034 t2 -> t1); (B) every t1 server blocked: 175, EVERY remaining t1 server tried while bridged, 159 bridge=end, t2 stays the
    carrier. LAN 100 ms probes during the walk, the ISP leak counter."""
    l0 = leak()
    if json.load(open(CONF + '/mode.json'))['mode'] != 'on':
        ov('enable')
    orig = open(CONF + '/model.json').read()
    m = json.loads(orig)
    ids = grow_t1(m)
    open(CONF + '/model.json', 'w').write(json.dumps(m))
    hosts = {s['id']: s['host'] for s in m['servers']}
    t1 = next(t for t in m['tunnels'] if t['id'] == 't1')
    check('the walked tunnel t1 has 10 servers in the lab', len(ids) == 10, servers=len(ids))
    first = t1['active']
    live = next(x for x in reversed(ids) if x != first)
    blocked = []
    try:
        # (A) one t1 server alive
        d = daemon_start(server_first='on', bridge='on', check_after=3, jitter=0, block_steps=[1800], warm='off')
        try:
            lan_ok()
            mark, t0 = ev_mark(), time.monotonic()
            for x in ids:
                if x != live:
                    dead_ip(hosts[x])
                    blocked.append(hosts[x])
            r = bridge_round(mark, t0, hosts, 't2', want_back=live)
            CUR['measured']['a'] = r
            bridge_checks('(A)', r, 't2', [x for x in ids if x != live], first, want_back=live)
            check('(A) the LAN works on the live t1 server after the way back', lan_ok(20))
        finally:
            daemon_stop(d)
        for ip in blocked:
            dead_ip(ip, False)
        blocked = []
        # (B) every t1 server blocked (a fresh controller: the blocks of (A) are not this round's)
        d = daemon_start(server_first='on', bridge='on', check_after=3, jitter=0, block_steps=[1800], warm='off')
        try:
            lan_ok()
            first_b = sid((carrier_endpoint() or ':').split(':')[0]) if carrier_tunnel() == 't1' else None
            check('(B) before the blocks: t1 carries', first_b in ids, carrier=carrier_tunnel(), server=first_b)
            mark, t0 = ev_mark(), time.monotonic()
            for x in ids:
                dead_ip(hosts[x])
                blocked.append(hosts[x])
            r = bridge_round(mark, t0, hosts, 't2')
            time.sleep(10)
            stay = carrier_tunnel()
            CUR['measured']['b'] = dict(r, carrier_after_end=stay)
            bridge_checks('(B)', r, 't2', ids, first_b)
            check('(B) after the end of the walk t2 stays the carrier and the LAN works', stay == 't2' and lan_ok(20), carrier=stay)
        finally:
            daemon_stop(d)
    finally:
        for ip in blocked:
            dead_ip(ip, False)
    if carrier_tunnel() != 't1':
        ov('switch', 'c1', 't1')
    ov('server', 't1', sid('10.1.0.2'))
    cur = json.loads(open(CONF + '/model.json').read())
    ok_back = next(t for t in cur['tunnels'] if t['id'] == 't1')['active'] == first
    if ok_back:
        open(CONF + '/model.json', 'w').write(orig)
    settings()
    check('back to the lab model (t1 on its first server, the pair on t1), the LAN works', ok_back and carrier_tunnel() == 't1'
          and lan_ok(30))
    check('ISP leak counter unchanged over the whole scenario (0 leaked packets while bridged and walking)', leak() == l0,
          leak=leak() - l0)


def walk_round(n, mark):
    """a12-82 W1: block the CARRYING t1 server again and again until the pair leaves t1 (or 12 blocks). -> (blocked ips, steps)."""
    blocked, steps = [], []
    for step in range(n + 2):
        ep = carrier_endpoint()
        ip = ep.split(':')[0] if ep else None
        if ip is None or carrier_tunnel() != 't1':
            break
        t0 = time.monotonic()
        dead_ip(ip)
        blocked.append(ip)
        took = wait_transition(lambda: carrier_tunnel() != 't1' or (carrier_endpoint() is not None and
                                                                     carrier_endpoint().split(':')[0] not in blocked), 90,
                               'server-change', 0.5, frm=ip, proto='wg', step=step + 1)  # a12-82 merge: measured
        steps.append({'step': step + 1, 'from': ip, 'carrier': carrier_tunnel(), 'to': (carrier_endpoint() or ':').split(':')[0],
                      'seconds': took if took is None else round(time.monotonic() - t0, 1)})
        if took is None:
            break
        time.sleep(3)
    return blocked, steps


@scenario('walk-again-soon')
def s_walk_again():
    """a12-82 W1 (stand 26.11 walkstat80, bridge off: round 2 ~5.5 min after an exhausted walk skipped s1-s5, round 3 left WireGuard 8 s
    after the carrier died with nine servers alive - the 30-minute failure memory of the previous walk). The pair t1 (10 servers) + t2:
    round 1 blocks the carrying t1 server one after another until the pair is on t2 (every server once, 159 tried=10, then 034); every
    block is removed and the return policy brings the pair back to t1; once t1 has worked walk_fresh s (20 s in the lab, product 120 s)
    without a break, round 2 - inside the 30-minute memory window - again tries EVERY other t1 server before the pair moves (159
    tried=10 before 034). No pass/fail time limits: measured."""
    l0 = leak()
    if json.load(open(CONF + '/mode.json'))['mode'] != 'on':
        ov('enable')
    orig = open(CONF + '/model.json').read()
    m = json.loads(orig)
    ids = grow_t1(m)
    open(CONF + '/model.json', 'w').write(json.dumps(m))
    check('the carrier channel t1 has 10 servers in the lab', len(ids) == 10, servers=len(ids))
    d = daemon_start(server_first='on', check_after=3, jitter=0, block_steps=[1800], warm='off', bridge='off', return_primary='always',
                     return_after=8, walk_fresh=20)
    rounds, all_blocked = [], []
    try:
        lan_ok()
        for k in (1, 2):
            mark, t0 = ev_mark(), time.monotonic()
            blocked, steps = walk_round(len(ids), mark)
            all_blocked += blocked
            ev = ev_lines(mark)
            i34 = ev_index(ev, 'VPN-OWN-034', to='t2')
            i159 = ev_index(ev, 'VPN-OWN-159', tunnel='t1')
            tried = [e[2].get('server') for e in ev[:i34 if i34 is not None else len(ev)] if e[1] == 'VPN-OWN-012'
                     and e[2].get('tunnel') == 't1']
            rounds.append({'round': k, 'steps': steps, 'tried': tried, 'e159': ev[i159][2] if i159 is not None else None,
                           'i159': i159, 'i34': i34, 'seconds': round(time.monotonic() - t0, 1)})
            for ip in blocked:
                dead_ip(ip, False)
            if k == 1:
                back = wait_transition(lambda: carrier_tunnel() == 't1' and lan_ok(2), 180, 'return-primary', 0.5, to='t1', why='walk-again')
                rounds[-1]['back_s'] = back
                if back is None:
                    break
                time.sleep(25)  # t1 up walk_fresh (20 s) without a break: the failure episode of round 1 is over
    finally:
        for ip in all_blocked:
            dead_ip(ip, False)
        daemon_stop(d)
    CUR['measured'] = {'rounds': rounds}
    for r in rounds:
        check('round %d: every other t1 server tried once before the pair moved (the walk memory never skips a server)' % r['round'],
              len(r['tried']) == len(set(r['tried'])) == len(ids) - 1, tried=r['tried'], steps=r['steps'])
        check('round %d: the walk ended with VPN-OWN-159 tried=10 and only then VPN-OWN-034 to t2' % r['round'],
              r['i159'] is not None and r['i34'] is not None and r['i159'] < r['i34'] and (r['e159'] or {}).get('tried') == '10',
              e159=r['e159'], seconds=r['seconds'])
    check('round 2 was run (the pair came back to t1 after round 1)', len(rounds) == 2, rounds=len(rounds))
    if carrier_tunnel() != 't1':
        ov('switch', 'c1', 't1')
    ov('server', 't1', sid('10.1.0.2'))
    cur = json.loads(open(CONF + '/model.json').read())
    ok_back = next(t for t in cur['tunnels'] if t['id'] == 't1')['active'] == next(t for t in json.loads(orig)['tunnels']
                                                                                  if t['id'] == 't1')['active']
    if ok_back:
        open(CONF + '/model.json', 'w').write(orig)
    settings()
    check('back to the lab model (t1 on its first server, the pair on t1), the LAN works', ok_back and carrier_tunnel() == 't1'
          and lan_ok(30))
    check('ISP leak counter unchanged', leak() == l0, leak=leak() - l0)


@scenario('bridge-ovpn-walk')
def s_bridge_ovpn():
    """a12-80 (owner 25.11, the bridge ON): the stand's pair WG t1 (4 servers) + OpenVPN v1 imported from the GL data. (1) every WG server
    dead: 175 at once (OpenVPN carries), EVERY other WG server tried while bridged, 159 bridge=end, OpenVPN stays the carrier; (2) WG
    back -> the return (setting always); then every WG server but one dead: 175, the walk reaches the live one -> back to WG on it
    (034 v1 -> t1). LAN 100 ms probes, the ISP leak counter."""
    l0 = leak()
    ov('restore', 'lab')
    ovpn_lab_up()
    gl_store_f6()
    for f in ('model.json', 'secrets.json'):
        if os.path.exists(CONF + '/' + f):
            os.remove(CONF + '/' + f)
    ovpn_account_clean()
    ov('import')
    m = model() if os.path.exists(CONF + '/model.json') else {}
    pair = next((c for c in m.get('channels') or [] if c['role'] == 'pair'), {})
    if not check('import: the pair is WG t1 + OpenVPN v1', pair.get('members') == ['t1', 'v1'], pair=pair.get('members')):
        return
    rc, out, _ = ov('enable')
    check('enable -> VPN-OWN-051', 'VPN-OWN-051' in out, out=out.strip()[-200:])
    hosts = {s['id']: s['host'] for s in m.get('servers') or []}
    wg = [sid(SERVERS[x]) for x in WG_PAIR if SERVERS[x] in hosts.values()]
    d = daemon_start(server_first='on', bridge='on', check_after=3, attempts_per_min=6, jitter=0, return_primary='always',
                     return_after=20, block_steps=[30], hold=3, warm='off')
    try:
        alive = wait_for(lambda: ov_status().get('verdict') == 'alive', 60, 0.5)
        check('the OpenVPN reserve is up and alive', alive is not None, seconds=alive)
        lan_ok()
        # (1) every WG server dead
        first = sid((carrier_endpoint() or ':').split(':')[0])
        mark, t0 = ev_mark(), time.monotonic()
        for s in WG_PAIR:
            dead(s)
        r = bridge_round(mark, t0, hosts, 'v1', timeout=240)
        time.sleep(10)
        stay = carrier_tunnel()
        CUR['measured']['one'] = dict(r, carrier_after_end=stay, first=first, wg=wg)
        bridge_checks('(1)', r, 'v1', wg, first)
        check('(1) after the end of the walk OpenVPN stays the carrier and the LAN works', stay == 'v1' and lan_ok(20), carrier=stay)
        # (2) WG back -> the return per the setting; then every WG server but one dead -> the walk behind the bridge finds it
        for s in WG_PAIR:
            dead(s, False)
        ret = wait_transition(lambda: carrier_tunnel() == 't1' and lan_ok(2), 150, 'return-primary', 0.5, frm='v1', to='t1',
                              proto='ovpn->wg')
        check('(2) WG back -> the pair returns to WG (return_primary always)', ret is not None, seconds=ret)
        time.sleep(32)  # the 30 s server blocks of (1) have ended: every WG server may be walked again
        first2 = sid((carrier_endpoint() or ':').split(':')[0])
        live = next(x for x in reversed(wg) if x != first2)
        mark, t0 = ev_mark(), time.monotonic()
        dead_names = [s for s in WG_PAIR if sid(SERVERS[s]) != live]
        for s in dead_names:
            dead(s)
        r = bridge_round(mark, t0, hosts, 'v1', want_back=live, timeout=180)
        CUR['measured']['two'] = dict(r, first=first2, live=live)
        bridge_checks('(2)', r, 'v1', [sid(SERVERS[s]) for s in dead_names], first2, want_back=live)
        check('(2) the LAN works on the live WG server after the way back', lan_ok(20))
        for s in dead_names:
            dead(s, False)
    finally:
        for s in WG_PAIR:
            dead(s, False)
        daemon_stop(d)
    check('ISP leak counter unchanged over the whole scenario (0 leaked packets while bridged and walking)', leak() == l0,
          leak=leak() - l0)
    # a12-82 integration: this return runs WITH the product default hold_gl (owner decision 14): GL is back, our kill switch holds until
    # GL's VPN is confirmed - and every own OpenVPN process must be gone at once (they are tunnels; the hold keeps only the block)
    settings(hold_gl=True)
    rc, out, _ = ov('restore', 'lab')
    left = openvpn_cmdlines()
    check('return to GL (hold_gl on): our openvpn processes are gone', not left, left=len(left), cmd=[' '.join(x[:6]) for x in left][:3],
          out=out.strip()[-300:], mode=_json_or_none(CONF + '/mode.json'), hold=os.path.exists(CONF + '/gl-hold.json'))
    lab_hold_end()
    settings()


def hold_watch(mark, until, cap, seen):
    """a12-82: sample the pair's carrier (tunnel, endpoint host) every 0.5 s until until(events) or the hang cap -> seconds | None."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < cap:
        k = kern()
        ep = carrier_endpoint(k)
        seen.append((round(time.monotonic() - t0, 1), carrier_tunnel(), (ep or ':').split(':')[0]))
        if until(ev_lines(mark)):
            return round(time.monotonic() - t0, 1)
        time.sleep(0.5)
    return None


@scenario('hold-country')
def s_hold_country():
    """a12-82 (owner 26.11 «Держать страну»): the pair t1 holds de (5 de servers; its other-country servers x4 pl, x5 nl) beside t2 standing
    on an nl server, the bridge ON. (1) every de server blocked: no bridge to nl, the de walk, then the wait VPN-OWN-194 - the LAN has no
    internet, nothing leaks to the ISP, no carrier of another country ever; (2) one de server unblocked: the LAN works on it (VPN-OWN-196);
    (3) «after N minutes allow leaving per the list» ON with N = 1 min (the lab value) and the order pl, nl: every de server blocked ->
    194 -> 195 to=pl -> the LAN on the pl server, never nl first; (4) the pl server blocked too -> 195 to=nl -> the LAN on an nl carrier.
    Owner 26.11: no pass/fail time limits - the durations are measured and recorded (CUR['measured']); the caps only stop a hang. Order and
    leak checks are strict."""
    l0 = leak()
    if json.load(open(CONF + '/mode.json'))['mode'] != 'on':
        ov('enable')
    orig = open(CONF + '/model.json').read()
    m = json.loads(orig)
    by = {s['id']: s for s in m['servers']}
    t1 = next(t for t in m['tunnels'] if t['id'] == 't1')
    t2 = next(t for t in m['tunnels'] if t['id'] == 't2')
    c1 = next(c for c in m['channels'] if c['role'] == 'pair')
    act = by[t1['active']]
    sb1 = sid(SERVERS['sb1'])

    def lab_srv(i, name, cc):
        s = dict(act)
        s.update({'id': 'h%d' % i, 'host': '10.2%d.0.2' % i, 'port': 51820, 'pub': pub(name), 'usable': True, 'country': cc})
        s.pop('host_name', None)
        m['servers'].append(s)
        return s['id']
    de = [sid(SERVERS['sa1']), sid(SERVERS['sa3'])] + [lab_srv(i, 'sw%d' % i, 'de') for i in (1, 2, 3)]
    pl, nl = lab_srv(4, 'sw4', 'pl'), lab_srv(5, 'sw5', 'nl')
    for s in m['servers']:
        if s['id'] == sb1:
            s['country'] = 'nl'
        elif s['id'] in de:
            s['country'] = 'de'
    t1.update({'servers': de, 'other': [pl, nl], 'countries': ['de'], 'active': de[0]})
    t2.update({'servers': [sb1], 'countries': ['nl'], 'active': sb1})
    t2.pop('other', None)
    c1['hold'] = {'on': True, 'country': 'de', 'leave': False, 'after': 1, 'to': ['pl', 'nl']}
    c1.update({'active': 't1', 'primary': 't1'})
    open(CONF + '/model.json', 'w').write(json.dumps(m))
    hosts = {s['id']: s['host'] for s in m['servers']}
    foreign = {hosts[pl]: 'pl', hosts[nl]: 'nl', hosts[sb1]: 'nl'}
    lab = dict(server_first='on', bridge='on', check_after=99, attempts_per_min=99, jitter=0, block_steps=[20], warm='off',
               return_primary='never')
    blocked = []

    def block(ids, on=True):
        for x in ids:
            dead_ip(hosts[x], on)
            if on and hosts[x] not in blocked:
                blocked.append(hosts[x])
            if not on and hosts[x] in blocked:
                blocked.remove(hosts[x])

    def has(code, **f):
        return lambda ev: ev_index(ev, code, 0, **f) is not None
    meas = CUR['measured']
    try:
        d = daemon_start(**lab)
        try:
            check('the pair holds de and carries on t1 / de', lan_ok(30) and carrier_tunnel() == 't1'
                  and (carrier_endpoint() or ':').split(':')[0] == hosts[de[0]], carrier=carrier_endpoint())
            # (1) every de server blocked
            mark, seen = ev_mark(), []
            block(de)
            w = hold_watch(mark, has('VPN-OWN-194', channel='c1', country='de'), 420, seen)
            meas['wait_194_s'] = w
            t_obs = time.monotonic()
            hold_watch(mark, lambda ev: False, 30, seen)  # 30 s of the wait itself
            g = gaps(t_obs + 1, time.monotonic())
            ev = ev_lines(mark)
            tried = [e[2].get('server') for e in ev if e[1] in ('VPN-OWN-012', 'VPN-OWN-055') and e[2].get('server')]
            meas['one'] = {'tried': tried, 'lan_in_wait': g, 'codes': [e[1] for e in ev][-30:]}
            check('(1) the de walk ended in the wait VPN-OWN-194 channel=c1 country=de (measured, no time limit)', w is not None, seconds=w)
            check('(1) never a carrier of another country: t1 only, never the nl tunnel t2, never an nl / pl server',
                  all(x[1] == 't1' and x[2] not in foreign for x in seen), foreign=[x for x in seen if x[1] != 't1' or x[2] in foreign][:5])
            check('(1) no bridge (175), no move to the other member (034), no leave (195); every attempt on a de server',
                  not any(e[1] in ('VPN-OWN-175', 'VPN-OWN-034', 'VPN-OWN-195') for e in ev) and tried and all(x in de for x in tried), tried=tried)
            check('(1) the LAN waits without internet (every 100 ms probe of the wait lost)', g['sent'] > 0 and g['lost'] == g['sent'], lan=g)
            check('(1) ISP leak counter unchanged during the wait', leak() == l0, leak=leak() - l0)
            # (2) one de server back
            mark, t0 = ev_mark(), time.monotonic()
            block([de[-1]], False)
            back = wait_transition(lambda: lan_ok(2) and (carrier_endpoint() or ':').split(':')[0] == hosts[de[-1]], 30, 'hold-back', 0.5,
                                   to=de[-1], proto='wg')  # a12-82 merge: measured (hang cap 300 s as before)
            meas['back_s'] = back
            check('(2) one de server unblocked: the LAN works on it (measured, no time limit)', back is not None and carrier_tunnel() == 't1',
                  seconds=back, carrier=carrier_endpoint())
            check('(2) back in the held country: VPN-OWN-196 channel=c1', wait_for(lambda: has('VPN-OWN-196', channel='c1')(ev_lines(mark)), 10)
                  is not None, codes=[e[1] for e in ev_lines(mark)][-10:])
        finally:
            daemon_stop(d)
        # (3) the leave setting on, N = 1 min (the lab value), order pl, nl
        block(de, False)
        c1['hold'] = {'on': True, 'country': 'de', 'leave': True, 'after': 1, 'to': ['pl', 'nl']}
        t1['active'] = de[0]
        open(CONF + '/model.json', 'w').write(json.dumps(m))
        d = daemon_start(**lab)
        try:
            check('(3) the pair carries on t1 / de again', lan_ok(30) and carrier_tunnel() == 't1', carrier=carrier_endpoint())
            mark, seen = ev_mark(), []
            t0 = time.monotonic()
            block(de)
            w = hold_watch(mark, has('VPN-OWN-194', channel='c1'), 420, seen)
            w2 = hold_watch(mark, has('VPN-OWN-195', channel='c1'), 300, seen)
            t195 = time.monotonic()
            ev = ev_lines(mark)
            e195 = ev[ev_index(ev, 'VPN-OWN-195')][2] if ev_index(ev, 'VPN-OWN-195') is not None else {}
            i194 = ev_index(ev, 'VPN-OWN-194')
            onpl = wait_transition(lambda: lan_ok(2) and (carrier_endpoint() or ':').split(':')[0] == hosts[pl], 30, 'hold-leave', 0.5,
                                   to=pl, proto='wg')
            meas['three'] = {'wait_194_s': w, 'wait_195_after_194_s': w2, 'e195': e195, 'lan_on_pl_after_195_s': onpl,
                             'wait_waited_s': round(ev[ev_index(ev, 'VPN-OWN-195')][0] - ev[i194][0], 1) if i194 is not None and e195 else None}
            check('(3) 194, then 195 to=pl minutes=1 (the first country of the list)', w is not None and w2 is not None and e195.get('to') == 'pl'
                  and e195.get('minutes') == '1', e195=e195, waited=meas['three']['wait_waited_s'])
            check('(3) the leave came after the N minutes of waiting, not before', meas['three']['wait_waited_s'] is not None
                  and meas['three']['wait_waited_s'] >= 59, waited=meas['three']['wait_waited_s'])
            check('(3) the LAN works on the pl server of t1 (measured, no time limit)', onpl is not None and carrier_tunnel() == 't1',
                  seconds=onpl, carrier=carrier_endpoint())
            check('(3) never an nl carrier while pl was let: the order of the list holds (the bridge too)',
                  all(x[2] not in (hosts[nl], hosts[sb1]) and x[1] == 't1' for x in seen), bad=[x for x in seen if x[1] != 't1' or x[2] in (hosts[nl], hosts[sb1])][:5])
            check('(3) no bridge before the leave', ev_index(ev, 'VPN-OWN-175') is None, codes=[e[1] for e in ev][-20:])
            # (4) the pl server dies too -> the next country of the list
            mark, seen = ev_mark(), []
            block([pl])
            w3 = hold_watch(mark, has('VPN-OWN-195', channel='c1', to='nl'), 300, seen)
            onnl = wait_transition(lambda: lan_ok(2) and foreign.get((carrier_endpoint() or ':').split(':')[0] if carrier_tunnel() == 't1' else hosts[sb1]) == 'nl'
                                   and (carrier_tunnel() == 't2' or (carrier_endpoint() or ':').split(':')[0] == hosts[nl]), 30, 'hold-leave', 0.5,
                                   to='nl')
            ev = ev_lines(mark)
            meas['four'] = {'wait_195_nl_s': w3, 'lan_on_nl_s': onnl, 'carrier': carrier_tunnel(), 'endpoint': carrier_endpoint(),
                            'codes': [e[1] for e in ev][-20:]}
            check('(4) pl exhausted -> 195 to=nl (the next country of the list)', w3 is not None, seconds=w3)
            check('(4) the LAN works on an nl carrier (t2 / sb1 or t1 / x5)', onnl is not None, seconds=onnl, carrier=carrier_tunnel(),
                  endpoint=carrier_endpoint())
        finally:
            daemon_stop(d)
    finally:
        for ip in list(blocked):
            dead_ip(ip, False)
    open(CONF + '/model.json', 'w').write(orig)
    settings()
    if carrier_tunnel() != 't1':
        ov('switch', 'c1', 't1')
    ov('server', 't1', sid('10.1.0.2'))
    check('back to the lab model (the pair on t1), the LAN works', carrier_tunnel() == 't1' and lan_ok(30))
    check('ISP leak counter unchanged over the whole scenario (0 leaked packets while holding, waiting and leaving)', leak() == l0,
          leak=leak() - l0)


ORDER = [s_gate, s_enable, s_ipv6, s_suppress, s_a82_guest, s_golden_servers_first, s_dns, s_server_same, s_server_other, s_dead, s_switch, s_conntrack,
         s_faults, s_faults_f2, s_kill, s_boot_faults, s_restart_stuck, s_return, s_wan_down, s_proof,
         s_a_raw, s_a_mtu, s_a_passive, s_a_clock,
         s_lanes_enable, s_lane_dns, s_lane_failover, s_lane_a5, s_lane_stable, s_lane_budget, s_lane_conntrack,
         s_lane_faults, s_wan_tcp, s_lane_boot, s_lane_dead_ovpn_member, s_lane_off_carrier89, s_lanes_off, s_srv81,  # a12-87: lane WG + OpenVPN (L87-1)
         s_all_dead, s_a_account, s_walk_ten, s_persist_walk, s_bridge_wg, s_hold_country, s_walk_again, s_watchdog, s_restore_slow, s_takeover_heals, s_offload, s_f6, s_bridge_ovpn,
         s_m72, s_m73,
         s_n73_f6, s_n73_m72, s_n73_broken,
         s_indep_walk, s_indep_return,
         s_srv81_ovpn]  # a12-81: last - its OpenVPN logins count in the account's login pace of the later scenarios
GL21_FUNCS = {'gl21-environment': s_gl21_env, 'gl21-nat-path': s_gl21_nat, 'gl21-forward-and-dns': s_gl21_fwd_dns, 'gl21-daemon-restart-keeps-tunnels': s_gl21_daemon_restart,
              'gl21-firewall-reload-heals': s_gl21_reload, 'a82-dns-deny-and-rules': s_a82_dns_deny, 'a85-dns-foreign-redirect': s_a85_dns_foreign,
              'gl21-rollback-clean': s_gl21_rollback}


def main():
    global IMPL, CUR, PROFILE, BASELINE, GLBASE, STOPS, EVENTS
    args = sys.argv[1:]
    out = LAB + '/out/result.json'
    only = None
    while args:
        if args[0] == '--profile':
            PROFILE = args[1]
        elif args[0] == '--impl':
            IMPL = args[1]
        elif args[0] == '--out':
            out = args[1]
        elif args[0] == '--only':
            only = args[1].split(',')
        elif args[0] == '--stops':
            STOPS = args[1]
        elif args[0] == '--events':
            EVENTS = args[1]
        args = args[2:]
    RESULTS['impl'] = IMPL
    RESULTS['stops'] = STOPS
    rc, ver, _ = sh(['uname', '-r'])
    RESULTS['kernel'] = ver.strip()
    lab_up()
    order = ORDER
    if PROFILE == 'gl21':
        BASELINE = base_state()  # before the first module command: what the return to GL must give back
        GLBASE = gl_state()  # a12-72e: GL's own state of everything the module takes over
        RESULTS['profile'] = PROFILE
        byname = {fn.scenario: fn for fn in ORDER}
        byname.update(GL21_FUNCS)
        order = [byname[n] for n in GL21_ORDER]
    if only:
        # a12-83 lab (lab83): a lane scenario needs the lanes of 'lanes-enable' and leaves them to 'lanes-off' - picked with --only
        # alone it ran without lanes (no lane probe log: JSONDecodeError) and left the lanes question to the next scenarios
        names = [fn.scenario for fn in order]
        if 'lanes-enable' in names and 'lanes-off' in names:
            block = names[names.index('lanes-enable') + 1:names.index('lanes-off')]
            if any(n in block for n in only):
                only = only + ['lanes-enable', 'lanes-off']
    try:
        for fn in order:
            if only and fn.scenario not in only and fn.scenario not in ('enable',):
                continue
            CUR = {'name': fn.scenario, 'checks': [], 'log': [], 'measured': {}}
            RESULTS['scenarios'].append(CUR)
            print('== %s [%s]' % (fn.scenario, IMPL), flush=True)
            t0 = time.monotonic()
            emark = ev_mark()
            if os.path.exists(CONF + '/' + WALK_FILE):  # a12-96: the walk memory of an earlier scenario is not this one's
                os.remove(CONF + '/' + WALK_FILE)
            try:
                fn()
            except Exception as e:  # evidence: the exception is a failed check, the suite goes on
                check('scenario raised', False, error=repr(e)[:300], where=traceback.format_exc()[-1200:])  # a12-83 lab: the place
            # a12-83 lab (lab83: lane-failover-countries raised and its daemon ran on under the next scenarios - two controllers,
            # every later walk scenario failed on both twins): a daemon the scenario left running is stopped here, said as a failure
            left = [d for d in DAEMONS if d.poll() is None]
            del DAEMONS[:]
            for d in left:
                daemon_stop(d)
            if left:
                check('the scenario stopped its own daemon (a daemon left running was stopped by the suite)', False, left=len(left))
            CUR['seconds'] = round(time.monotonic() - t0, 1)
            if EVENTS == 'all' or not all(c['ok'] for c in CUR['checks']):  # evidence: the module's own events of the scenario
                try:
                    CUR['events'] = ev_since(emark)[-1500:]
                except OSError:
                    pass
    finally:
        for p in PROCS:
            p.kill()
        os.makedirs(os.path.dirname(out), exist_ok=True)
        RESULTS['ok'] = all(c['ok'] for s in RESULTS['scenarios'] for c in s['checks'])
        RESULTS['checks'] = sum(len(s['checks']) for s in RESULTS['scenarios'])
        RESULTS['failed'] = [s['name'] + ': ' + c['check'] for s in RESULTS['scenarios'] for c in s['checks']
                             if not c['ok']]
        json.dump(RESULTS, open(out, 'w'), indent=1, sort_keys=True)
        print('RESULT impl=%s ok=%s checks=%d failed=%d' % (IMPL, RESULTS['ok'], RESULTS['checks'],
                                                             len(RESULTS['failed'])))
    return 0 if RESULTS['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
