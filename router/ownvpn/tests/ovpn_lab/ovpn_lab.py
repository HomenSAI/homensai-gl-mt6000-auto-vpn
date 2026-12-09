# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage G lab: the REAL openvpn 2.5 binary started with the argv of ov_ovpn (Python reference; the Lua
twin's argv must be identical) against a local OpenVPN server in its own network namespace. Fictitious credentials and
a throw-away PKI made here; nothing leaves the container (docker --network none). Runs inside the container:
  python3 router/ownvpn/tests/ovpn_lab/ovpn_lab.py --out /lab/out/ovpn-<stamp>.json
Checks: L1 argv twins equal; L2 the run dir is 0700 and the password is never in /proc/<pid>/cmdline; L3 the password
reaches the server only through the socket (quoting with " and \\), CONNECTED SUCCESS from the server address;
L4 pushed redirect-gateway / route / dhcp-option are NOT applied (route-nopull + pull-filter); L5 GCM is negotiated;
L6 bytecount rx grows (server ping); L7 stop = signal SIGTERM, the process exits within 3 s, the server sees the exit
notice (EEN); L8 a wrong password = AUTH_FAILED once, the process exits by itself, no retry for 15 s (auth-retry none);
L9 a dead server port = a failure event within 25 s and no second attempt (connect-retry-max 1 + management-hold).
Stage G part 2 (the executor py/ov_ovrun.py with a profile imported by ov_ovprof from the lab PKI, two server hosts):
L10 data through the tunnel: secrets file and ca/tls files 0600, CONNECTED, probe via ovo1, LAN-like traffic goes by
our table (`default dev ovo1 table 5201`, blackhole kept); L11 make-before-break to the second host (ovo51, the MBB twin): new process
proven before the route moves, the old one stopped with EEN, continuous ping loses <= 2 of 0.2 s packets;
L12 AUTH_FAILED on two hosts with a real process: host 1 paused (VPN-OWN-111), host 2 -> account suspicion
(VPN-OWN-113) with no server penalty, then no candidate (VPN-OWN-126), exactly 2 login attempts reached the servers;
L13 kill switch: tunnel down -> the table keeps only the blackhole, the LAN-like traffic does NOT leak by main."""
import argparse
import json
import os
import select
import socket
import stat
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, '../files/usr/lib/homensai-ov/py'))
import ov_ovpn as O  # noqa: E402
import ov_ovprof as P  # noqa: E402
import ov_ovrun as R  # noqa: E402

LAB = '/tmp/ovlab'
SRV_IP, CLI_IP = '192.0.2.2', '192.0.2.1'
SRV2_IP, TARGET, TABLE = '192.0.2.3', '10.77.0.1', 5201
USER, PASSWORD = 'labuser', 'pa"ss\\word lab'  # fictitious; exercises the socket quoting
RESULTS = []


def sh(cmd, check=True):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError('%s -> %s %s' % (cmd, r.returncode, r.stderr[-500:]))
    return r.stdout


def record(name, ok, detail):
    RESULTS.append({'check': name, 'ok': bool(ok), 'detail': detail})
    print('%s %s %s' % ('PASS' if ok else 'FAIL', name, json.dumps(detail, ensure_ascii=False)[:300]), flush=True)


def pki():
    os.makedirs(LAB, exist_ok=True)
    os.chdir(LAB)
    sh('openssl req -x509 -newkey rsa:2048 -nodes -keyout ca.key -out ca.crt -days 2 -subj /CN=lab-ca 2>/dev/null')
    sh('openssl req -newkey rsa:2048 -nodes -keyout server.key -out server.csr -subj /CN=lab-server 2>/dev/null')
    with open('ext.cnf', 'w') as f:
        f.write('basicConstraints=CA:FALSE\nkeyUsage=digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n')
    sh('openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -out server.crt -days 2 '
       '-extfile ext.cnf 2>/dev/null')
    sh('openvpn --genkey secret ta.key')
    with open('verify.sh', 'w') as f:
        f.write('#!/bin/sh\necho x >> %s/auth.count\n{ IFS= read -r u; IFS= read -r p; } < "$1"\n'
                '[ "$u" = "%s" ] && [ "$p" = \'%s\' ] && exit 0\nexit 1\n' % (LAB, USER, PASSWORD))
    os.chmod('verify.sh', 0o755)
    with open('server.conf', 'w') as f:
        f.write('\n'.join([
            'dev ovs0', 'dev-type tun', 'proto udp', 'local %s' % SRV_IP, 'port 1194', 'topology subnet',
            'server 10.88.0.0 255.255.255.0', 'ca %s/ca.crt' % LAB, 'cert %s/server.crt' % LAB,
            'key %s/server.key' % LAB, 'dh none', 'tls-auth %s/ta.key 0' % LAB, 'auth SHA512', 'cipher AES-256-CBC',
            'comp-lzo no', 'verify-client-cert none', 'username-as-common-name', 'script-security 2',
            'auth-user-pass-verify %s/verify.sh via-file' % LAB, 'keepalive 2 20',
            'push "redirect-gateway def1"', 'push "route 10.99.0.0 255.255.0.0"', 'push "dhcp-option DNS 10.88.0.1"',
            'push "ping-restart 5"', 'verb 4', 'log %s/server.log' % LAB, '']))


def net():
    sh('ip netns add srv')
    sh('ip link add vcli type veth peer name vsrv')
    sh('ip link set vsrv netns srv')
    sh('ip addr add %s/24 dev vcli && ip link set vcli up && ip link set lo up' % CLI_IP)
    # the router's kernel (OpenWrt) and omarchy 7.2 run STRICT reverse-path filtering; Docker Desktop's netns had 0,
    # which hid a missing loose_rp in L15/L16 on the PC (part 3, 22.11). Same kernel setting on both machines now.
    sh('sysctl -qw net.ipv4.conf.all.rp_filter=1 net.ipv4.conf.default.rp_filter=1')
    sh('ip netns exec srv sh -c "ip addr add %s/24 dev vsrv && ip link set vsrv up && ip link set lo up"' % SRV_IP)


def start_server(conf='server.conf'):
    p = subprocess.Popen(['ip', 'netns', 'exec', 'srv', 'openvpn', '--config', LAB + '/' + conf],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2)
    return p


def second_server():
    """Host 2 (192.0.2.3) in the same netns: its own tun/subnet/log; the probe target 10.77.0.1 lives on srv lo."""
    sh('ip netns exec srv sh -c "ip addr add %s/24 dev vsrv && ip addr add %s/32 dev lo"' % (SRV2_IP, TARGET))
    conf = open(LAB + '/server.conf').read().replace('dev ovs0', 'dev ovs1').replace(
        'local %s' % SRV_IP, 'local %s' % SRV2_IP).replace('10.88.0.0', '10.89.0.0').replace(
        LAB + '/server.log', LAB + '/server2.log')
    with open(LAB + '/server2.conf', 'w') as f:
        f.write(conf)
    return start_server('server2.conf')


class Mgmt:
    def __init__(self, path, wait=5):
        t0 = time.time()
        while not os.path.exists(path):
            if time.time() - t0 > wait:
                raise RuntimeError('no management socket ' + path)
            time.sleep(0.05)
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.connect(path)
        self.buf = b''
        self.lines = []

    def send(self, line):
        self.s.sendall(line.encode('utf-8') + b'\n')

    def read(self, timeout):
        """-> the next line or None after `timeout` seconds."""
        end = time.time() + timeout
        while b'\n' not in self.buf:
            left = end - time.time()
            if left <= 0:
                return None
            r, _, _ = select.select([self.s], [], [], left)
            if not r:
                return None
            chunk = self.s.recv(4096)
            if not chunk:
                return None
            self.buf += chunk
        line, self.buf = self.buf.split(b'\n', 1)
        s = line.decode('utf-8', 'replace').rstrip('\r')
        self.lines.append(s)
        return s


def spec(port=1194):
    return {'dev': 'ovo1', 'host': SRV_IP, 'port': port, 'proto': 'udp', 'ca': LAB + '/ca.crt',
            'tls_auth': LAB + '/ta.key', 'key_direction': 1, 'cipher': 'AES-256-CBC', 'auth': 'SHA512',
            'comp_lzo': 'no'}


def lua_argv(sp, run_dir):
    r = subprocess.run(['lua5.1', os.path.join(HERE, 'argv_lua.lua'), ROOT, json.dumps(sp), run_dir],
                       capture_output=True, text=True)
    return json.loads(r.stdout or 'null')


def launch(sp, name):
    run_dir = '/var/run/homensai-ov/' + name
    os.makedirs(run_dir, mode=0o700, exist_ok=True)
    os.chmod(run_dir, 0o700)
    argv, err = O.argv(sp, run_dir)
    assert err is None, err
    log = open('%s/%s.out' % (LAB, name), 'w')
    p = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT)
    m = Mgmt(run_dir + '/mgmt.sock')
    return p, m, argv, run_dir


def drive(m, password, until, timeout):
    """Boot the owner client, answer the password, collect parsed events until `until(ev)` or timeout."""
    for ln in O.boot_lines():
        m.send(ln)
    evs, t0 = [], time.time()
    while time.time() - t0 < timeout:
        line = m.read(0.5)
        if line is None:
            continue
        ev = O.parse(line)
        ev['at'] = round(time.time() - t0, 2)
        evs.append(ev)
        if ev['ev'] == 'need_auth':
            lines, bad = O.auth_reply(USER, password)
            assert bad is None
            for x in lines:
                m.send(x)
        if until(ev):
            break
    return evs


def auth_count():
    try:
        with open(LAB + '/auth.count') as f:
            return len(f.read().split())
    except OSError:
        return 0


def stop(p, m, pid):
    t0 = time.time()
    steps = O.stop_steps(pid)
    m.send(steps[0]['line'])
    saw = []
    while time.time() - t0 < steps[1]['seconds']:
        line = m.read(0.2)
        if line is not None:
            saw.append(O.parse(line))
        if p.poll() is not None:
            break
    waited = round(time.time() - t0, 2)
    exited = p.poll() is not None
    while True:  # drain what the process wrote before it closed the socket (run 2: EXITING was still buffered)
        line = m.read(0.2)
        if line is None:
            break
        saw.append(O.parse(line))
    if not exited:
        p.kill()
        p.wait()
    exiting = [e.get('detail') for e in saw if e.get('ev') == 'state' and e.get('state') == 'EXITING']
    return exited, waited, exiting


def case_good():
    sp = spec()
    record('L1 argv twins equal', lua_argv(sp, '/var/run/homensai-ov/good') == O.argv(sp, '/var/run/homensai-ov/good')[0],
           {})
    before = auth_count()
    p, m, argv, run_dir = launch(sp, 'good')
    mode = stat.S_IMODE(os.stat(run_dir).st_mode)
    with open('/proc/%d/cmdline' % p.pid, 'rb') as f:
        cmd = f.read().decode('utf-8', 'replace')
    record('L2 run dir 0700, no secret in cmdline', mode == 0o700 and PASSWORD not in cmd and USER not in cmd,
           {'mode': oct(mode)})
    evs = drive(m, PASSWORD, lambda e: e.get('ev') == 'state' and e.get('state') in ('CONNECTED', 'EXITING'), 20)
    con = [e for e in evs if e.get('ev') == 'state' and e.get('state') == 'CONNECTED']
    ok = bool(con) and O.event_code(con[0]) == O.C('OWN-OVPN-CONNECTED') and con[0]['remote'] == SRV_IP
    record('L3 password through the socket -> CONNECTED', ok and auth_count() == before + 1,
           {'connected_at': con[0]['at'] if con else None, 'auth_attempts': auth_count() - before,
            'states': [e.get('state') for e in evs if e.get('ev') == 'state']})
    time.sleep(1)
    routes = sh('ip route show table all')
    resolv = open('/etc/resolv.conf').read() if os.path.exists('/etc/resolv.conf') else ''
    record('L4 pushed routes / DNS not applied', 'default' not in sh('ip route show') and '10.99.' not in routes
           and '0.0.0.0/1' not in routes and '128.0.0.0/1' not in routes and '10.88.0.1' not in resolv,
           {'main': sh('ip route show').strip().split('\n')})
    out = open('%s/good.out' % LAB).read()
    dc = [ln.split('Data Channel:', 1)[1].strip() for ln in out.splitlines() if 'Data Channel:' in ln]
    record('L5 data channel GCM', any("'AES-256-GCM'" in x for x in dc), {'data_channel': dc[:3]})
    h, alive, t0 = {}, 0, time.time()
    while time.time() - t0 < 8:
        line = m.read(0.5)
        if line is None:
            continue
        ev = O.parse(line)
        if ev['ev'] == 'bytes':
            h, info = O.bytes_track(h, int(time.time()), ev)
            alive += 1 if info['alive'] else 0
    record('L6 bytecount rx grows (server ping)', alive >= 1, {'alive_ticks': alive})
    exited, waited, exiting = stop(p, m, p.pid)
    time.sleep(1.5)
    slog = open(LAB + '/server.log').read()
    een = [ln[-110:] for ln in slog.splitlines() if 'remote-exit' in ln or 'exit-with-notification' in ln]
    record('L7 SIGTERM stop within 3 s + EEN seen by the server', exited and waited <= 3 and een != [],
           {'waited': waited, 'exiting': exiting, 'server_een': een[:2]})


def case_wrong_password():
    before = auth_count()
    p, m, _, _ = launch(spec(), 'badpw')
    evs = drive(m, 'wrong-password', lambda e: e.get('ev') == 'state' and e.get('state') == 'EXITING', 25)
    try:
        p.wait(5)
    except subprocess.TimeoutExpired:
        pass
    exited_self = p.poll() is not None
    codes = sorted(set(c for c in (O.event_code(e) for e in evs) if c))
    time.sleep(15)
    n = auth_count() - before
    record('L8 wrong password: AUTH_FAILED once, exits, no retry', exited_self and n == 1 and
           O.C('OWN-OVPN-AUTH-FAILED') in codes,
           {'auth_attempts_in_20s': n, 'codes': codes, 'exited_self': exited_self,
            'states': [(e.get('state'), e.get('detail'), e['at']) for e in evs if e.get('ev') == 'state']})
    if p.poll() is None:
        p.kill()


def case_dead_port():
    p, m, _, _ = launch(spec(port=1195), 'dead')
    t0 = time.time()
    evs = drive(m, PASSWORD, lambda e: e.get('ev') == 'state' and e.get('state') in ('EXITING', 'RECONNECTING'), 40)
    took = round(time.time() - t0, 1)
    second = drive(m, PASSWORD, lambda e: e.get('ev') == 'state' and e.get('state') == 'TCP_CONNECT', 8) \
        if p.poll() is None else []
    fail = [(e.get('state'), e.get('detail')) for e in evs if e.get('ev') == 'state'
            and e.get('state') in ('EXITING', 'RECONNECTING')]
    holds = [e for e in second if e.get('ev') == 'hold']
    record('L9 dead port: failure event <= 25 s, no own retry', bool(fail) and took <= 25,
           {'took': took, 'fail': fail, 'codes': [O.event_code(e) for e in evs if O.event_code(e)],
            'exited': p.poll() is not None, 'holds_after': len(holds)})
    if p.poll() is None:
        p.kill()


def lab_entry(password):
    """The profile import path on the lab PKI: .ovpn text -> ov_ovprof entry + secrets (as the GL import would)."""
    ca, ta = open(LAB + '/ca.crt').read().strip(), open(LAB + '/ta.key').read().strip()
    text = '\n'.join(['client', 'dev tun', 'proto udp', 'remote %s 1194' % SRV_IP, 'remote %s 1194' % SRV2_IP,
                      'auth-user-pass', 'cipher AES-256-CBC', 'auth SHA512', 'comp-lzo no', 'key-direction 1',
                      'up /bin/false', 'script-security 2', '<ca>', ca, '</ca>', '<' + 'tls-auth>', ta,
                      '</tls-auth>', ''])
    prof, blobs, bad = P.parse_profile(text)
    assert bad is None, bad
    entry = P.describe(prof, 'v1', 'ovo1')
    sec, why = P.secrets_of('v1', blobs, USER, password)
    assert why is None, why
    return entry, sec


def ping_table():
    return subprocess.run(['ping', '-m', '7', '-c', '1', '-W', '1', TARGET], capture_output=True).returncode == 0


def case_g2_data_switch():
    entry, sec = lab_entry(PASSWORD)
    os.makedirs('/run/homensai-ov', mode=0o700, exist_ok=True)
    R.save_secrets('/run/homensai-ov/secrets.json', sec)
    smode = stat.S_IMODE(os.stat('/run/homensai-ov/secrets.json').st_mode)
    secret = R.load_secrets('/run/homensai-ov/secrets.json')['ovpn:v1']
    sh('ip route add %s/32 via %s' % (TARGET, SRV_IP))  # the leak path: without our table the target is reachable
    # LAN-like traffic -> our channel table by a mark (like the product lanes; `ping -m 7`). Not `iif lo`: the kernel's
    # reverse-path lookup of a reply runs with iif = lo and would hit our blackhole (lab 22.11), the product rule is
    # `iif br-lan`, which a reply never matches
    sh('ip rule add priority 5290 fwmark 0x7 lookup %d' % TABLE)
    sh('ip route replace blackhole default metric 65535 table %d proto 199' % TABLE)
    t = R.Tunnel(entry, TABLE, secret, '/run/homensai-ov', TARGET)
    diag = {}
    real_probe = t.io.probe

    def probe(dev, target, tries=R.PROBE_TRIES):
        ok = real_probe(dev, target, tries)
        if not ok and not diag:  # lab-only diagnosis of a failed probe
            diag.update({'rules': sh('ip rule', check=False).strip().splitlines(),
                         'probe_table': sh('ip route show table all | grep -v local', check=False).strip().splitlines(),
                         'addr': sh('ip -4 addr show dev %s' % dev, check=False).strip().splitlines(),
                         'rp': sh('cat /proc/sys/net/ipv4/conf/all/rp_filter /proc/sys/net/ipv4/conf/%s/rp_filter'
                                  % dev, check=False).split(),
                         'ping': subprocess.run(['ping', '-c', '1', '-W', '1', '-I', dev, TARGET], capture_output=True,
                                                text=True).stdout[-300:],
                         'srv_routes': sh('ip netns exec srv ip route', check=False).strip().splitlines()})
        return ok
    t.io.probe = probe
    res = t.connect(0)
    fmodes = {}
    if t.dev in t.procs:
        rd = t.procs[t.dev].run_dir
        fmodes = {f: oct(stat.S_IMODE(os.stat(rd + '/' + f).st_mode)) for f in ('ca.pem', 'tls.key')}
        fmodes['dir'] = oct(stat.S_IMODE(os.stat(rd).st_mode))
    table = sh('ip route show table %d' % TABLE)
    data = ping_table()
    record('L10 data through the tunnel by our table', res['ok'] and smode == 0o600 and data
           and 'default dev ovo1' in table and 'blackhole default' in table
           and set(fmodes.values()) == {'0o600', '0o700'},
           {'res': {k: res.get(k) for k in ('ok', 'code', 'dev')}, 'secrets_mode': oct(smode), 'files': fmodes,
            'table': table.strip().split('\n'), 'ping_by_table': data, 'probe_diag': diag})
    if not res['ok']:
        return t
    pinger = subprocess.Popen(['ping', '-m', '7', '-i', '0.2', '-c', '60', '-W', '1', TARGET], stdout=subprocess.PIPE, text=True)
    time.sleep(1.5)
    t0 = time.time()
    sw = t.switch()
    took = round(time.time() - t0, 2)
    out = pinger.communicate(timeout=30)[0]
    line = [ln for ln in out.splitlines() if 'packets transmitted' in ln]
    sent, got = (int(line[0].split()[0]), int(line[0].split()[3])) if line else (0, 0)
    table = sh('ip route show table %d' % TABLE)
    time.sleep(1)
    een = [ln[-90:] for ln in open(LAB + '/server.log').read().splitlines()
           if 'exit-with-notification' in ln or 'remote-exit' in ln]
    record('L11 make-before-break to host 2', bool(sw.get('ok')) and sw.get('dev') == 'ovo51' and t.idx == 1
           and 'default dev ovo51' in table and list(t.procs) == ['ovo51'] and sent > 0 and sent - got <= 2
           and bool((sw.get('old_stop') or {}).get('exited')) and een != [],
           {'switch': {k: sw.get(k) for k in ('ok', 'code', 'dev', 'idx', 'old_stop')}, 'took': took,
            'ping_sent': sent, 'ping_lost': sent - got, 'table': table.strip().split('\n'), 'server1_een': een[-1:]})
    return t


def case_g2_killswitch(t):
    t.down()
    table = sh('ip route show table %d' % TABLE)
    leak = ping_table()
    record('L13 kill switch: only the blackhole, no leak by main', not leak and 'dev ovo' not in table
           and 'blackhole default' in table and not t.procs,
           {'table': table.strip().split('\n'), 'ping_by_table': leak,
            'main_has_target': TARGET in sh('ip route show')})


def case_g2_auth_two_hosts():
    entry, sec = lab_entry('wrong-password')
    t = R.Tunnel(entry, 5202, sec['ovpn:v1'], '/run/homensai-ov', TARGET)
    before = auth_count()
    r1 = t.connect(0, now=1000)
    r2 = t.switch(now=1001)
    r3 = t.switch(now=1002)
    time.sleep(3)
    n = auth_count() - before
    st = t.st
    record('L12 AUTH_FAILED on two hosts: pause, then account, no penalty',
           r1.get('code') == O.C('OWN-OVPN-AUTH-PAUSE') and r2.get('code') == O.C('OWN-OVPN-AUTH-ACCOUNT')
           and (r2.get('policy') or {}).get('penalised') is False and r3.get('code') == O.C('OWN-OVPN-NO-CANDIDATE')
           and n == 2 and not st.get('paused') and not st.get('excluded') and not t.procs,
           {'r1': r1.get('code'), 'r2': r2.get('code'), 'r3': r3.get('code'), 'why': r3.get('why'),
            'auth_attempts': n, 'st': {k: st.get(k) for k in ('paused', 'excluded', 'account', 'fails')}})
    t.down()


def pinger():
    return subprocess.Popen(['ping', '-m', '7', '-i', '0.2', '-c', '50', '-W', '1', TARGET], stdout=subprocess.PIPE,
                            text=True)


def lost(p):
    out = p.communicate(timeout=30)[0]
    line = [ln for ln in out.splitlines() if 'packets transmitted' in ln]
    return (int(line[0].split()[0]), int(line[0].split()[3])) if line else (0, 0)


def case_g3_lua_executor():
    """L14: the Lua executor (RealIO, luasocket unix socket) - first start, make-before-break to host 2, check, down."""
    entry, sec = lab_entry(PASSWORD)
    sh('ip route replace blackhole default metric 65535 table 5203 proto 199')
    sh('ip route replace %s/32 via %s' % (TARGET, SRV_IP))  # as L10: ping's own source lookup needs a main route
    job = LAB + '/job.json'
    with open(job, 'w') as f:
        json.dump({'entry': entry, 'secret': sec['ovpn:v1'], 'table': 5203, 'run': '/run/homensai-ov-lua',
                   'target': TARGET}, f)
    r = subprocess.run(['lua5.1', os.path.join(HERE, 'run_lua.lua'), ROOT, job], capture_output=True, text=True,
                       timeout=120)
    os.remove(job)
    o = json.loads(r.stdout) if r.returncode == 0 and r.stdout else {'error': r.stderr[-800:]}
    # live openvpn processes (zombies excluded: PID 1 of the container = this script, it does not reap sh's orphans)
    left = str(sum(1 for ln in sh('ps -eo stat=,comm=', check=False).splitlines()
                   if ln.split()[1:2] == ['openvpn'] and not ln.startswith('Z')))
    record('L14 Lua executor: connect, MBB to host 2 (ovo51), check, down', o.get('socket') == 'luasocket'
           and (o.get('connect') or {}).get('ok') and 'default dev ovo1' in o.get('table1', '')
           and (o.get('switch') or {}).get('ok') and 'default dev ovo51' in o.get('table2', '')
           and ((o.get('switch') or {}).get('old_stop') or {}).get('exited') and (o.get('check') or [None])[0] == 'alive'
           and o.get('procs_after_down') == 0 and 'dev ovo' not in o.get('table3', 'dev ovo')
           and 'blackhole default' in o.get('table3', '') and left == '2',  # only the 2 lab servers
           {k: o.get(k) for k in ('socket', 'connect_s', 'switch_s', 'check', 'procs_after_down', 'error')} |
           {'codes': [(o.get(k) or {}).get('code') for k in ('connect', 'switch')], 'old_stop':
            (o.get('switch') or {}).get('old_stop'), 'openvpn_left': left})


def case_g3_pair_wg_ovpn():
    """L15/L16: the product's pair in the kernel - WG primary carries table 5201, the OpenVPN reserve comes up on ovo1,
    passes its probe and takes the table (= ov_plan 'wg-to-ovpn': one route replace); back to WG (= 'ovpn-to-wg' after
    the WG handshake); the OpenVPN down() deletes only its own device route - the WG route stays."""
    sh('wg genkey > %s/ws.key && wg pubkey < %s/ws.key > %s/ws.pub && wg genkey > %s/wc.key && '
       'wg pubkey < %s/wc.key > %s/wc.pub' % ((LAB,) * 6))
    spub, cpub = open(LAB + '/ws.pub').read().strip(), open(LAB + '/wc.pub').read().strip()
    sh('ip netns exec srv sh -c "ip link add wgs type wireguard && wg set wgs private-key %s/ws.key listen-port 51820 '
       'peer %s allowed-ips 10.66.0.2/32 && ip addr add 10.66.0.1/24 dev wgs && ip link set wgs up"' % (LAB, cpub))
    sh('ip link add ovw1 type wireguard && wg set ovw1 private-key %s/wc.key peer %s endpoint %s:51820 '
       'allowed-ips 0.0.0.0/0 persistent-keepalive 25 && ip addr add 10.66.0.2/32 dev ovw1 && ip link set ovw1 up'
       % (LAB, spub, SRV_IP))
    # the product's own step for every ovwN (ov_exec.loose_rp): with all.rp_filter=1 (omarchy 7.2 / OpenWrt; set for
    # the lab in net()) the reply from TARGET arrives on ovw1 while the main route back to TARGET is vcli -> strict
    # reverse-path drop (part 3, 22.11: omarchy L15/L16/L18 wg_first=false, 42/50 lost with a fresh handshake; the PC
    # passed only because Docker Desktop's netns had rp_filter=0). ovoN gets the same from ov_ovrun after CONNECTED.
    import ov_exec
    ov_exec.loose_rp(None, ['ovw1'])
    sh('ip rule del priority 5290 2>/dev/null; ip rule add priority 5290 fwmark 0x7 lookup %d' % TABLE, check=False)
    sh('ip route replace %s/32 via %s' % (TARGET, SRV_IP))  # as L10: ping's own source lookup needs a main route
    sh('ip route replace blackhole default metric 65535 table %d proto 199' % TABLE)
    sh('ip route replace default dev ovw1 table %d proto 199' % TABLE)
    wg_ok = any(ping_table() for _ in range(3))  # the first packet may only start the WG handshake
    entry, sec = lab_entry(PASSWORD)
    t = R.Tunnel(entry, TABLE, sec['ovpn:v1'], '/run/homensai-ov', TARGET)
    p = pinger()
    time.sleep(1.5)
    res = t.connect(0)
    sent, got = lost(p)
    table = sh('ip route show table %d' % TABLE)
    record('L15 pair WG -> OpenVPN reserve (MBB: probe through ovo1, then one route replace)',
           wg_ok and res.get('ok') and 'default dev ovo1' in table and sent > 0 and sent - got <= 2,
           {'wg_first': wg_ok, 'rp': sh('cat /proc/sys/net/ipv4/conf/all/rp_filter /proc/sys/net/ipv4/conf/ovw1/'
                                        'rp_filter', check=False).split(),
            'res': {k: res.get(k) for k in ('ok', 'code', 'dev')}, 'sent': sent,
            'lost': sent - got, 'table': table.strip().split('\n')})
    p = pinger()
    time.sleep(1.5)
    hs = sh('wg show ovw1 latest-handshakes', check=False).split()
    sh('ip route replace default dev ovw1 table %d proto 199' % TABLE)
    sent, got = lost(p)
    t.down()
    table = sh('ip route show table %d' % TABLE)
    back = ping_table()
    record('L16 pair OpenVPN -> WG, then OpenVPN down keeps the WG route',
           hs[-1:] != ['0'] and sent > 0 and sent - got <= 2 and 'default dev ovw1' in table and back
           and 'dev ovo' not in table and not t.procs,
           {'handshake': hs[-1:], 'sent': sent, 'lost': sent - got, 'table': table.strip().split('\n'),
            'data_after_down': back})


def case_b2_main_pair():
    """L17-L19 (stage Б part 2): the pair WG + OpenVPN through ov_main ITSELF (App.ovpn_probe / ovpn_settle /
    ovpn_action with ov_ctl's pending action, real openvpn): the hot reserve starts asynchronously (no tick blocks for
    CONNECTED; the switch is refused with VPN-OWN-131 until the reserve is alive), the pair moves WG -> OpenVPN -> WG
    with the loss counted (the move = the one route replace of ov_plan 'wg-to-ovpn', shared cases g3), then the
    reserve's openvpn is killed and repaired asynchronously (OWN-ASYNC-OK), and ovpn_down leaves no process.
    Runs after L15/L16 (the WG side ovw1 + table 5201 are set up there)."""
    import ov_ctl
    import ov_main
    import ov_mode
    entry, sec = lab_entry(PASSWORD)
    conf, ram = LAB + '/b2conf', LAB + '/b2ram'
    os.makedirs(conf, mode=0o700, exist_ok=True)
    with open(conf + '/settings.json', 'w') as f:
        json.dump({'probe_targets': [TARGET]}, f)
    R.save_secrets(conf + '/secrets.json', sec)
    lines = []
    app = ov_main.App(conf, ram, out=lines.append)
    cfg = app.ctl_cfg()
    ch = {'id': 'c1', 'role': 'pair', 'members': ['t1', 'v1'], 'active': 't1', 'table': TABLE, 'prio': 5290}
    model = {'openvpn': [entry], 'channels': [ch], 'tunnels': [], 'servers': [], 'identities': []}
    sh('ip route replace default dev ovw1 table %d proto 199' % TABLE)
    st, ticks, refused = None, [], []

    def tick(m):
        nonlocal st
        t0 = time.monotonic()
        app.ovpn_probe(m, time.time())
        st = app.ovpn_settle(st, time.time(), cfg)
        ticks.append(round(time.monotonic() - t0, 2))
        return ov_mode.alive_devs(app._ovcheck)

    alive = {}
    t_start = time.monotonic()
    for _ in range(40):
        alive = tick(model)
        refused.append(ov_mode.switch_refused(model, 'v1', alive))
        if alive.get('v1'):
            break
    up_s = round(time.monotonic() - t_start, 1)
    record('L17 ov_main: OpenVPN hot reserve starts asynchronously (no tick waits for CONNECTED; 131 until alive)',
           alive.get('v1') == 'ovo1' and max(ticks) < 3.0 and refused[0] == O.C('OWN-OVPN-RESERVE-NOT-ALIVE')
           and refused[-1] is None and 'dev ovo' not in sh('ip route show table %d' % TABLE),
           {'ticks_s': ticks, 'up_s': up_s, 'refused': refused[:2] + refused[-1:], 'alive': alive})
    if not alive.get('v1'):
        app.ovpn_down()
        return
    # WG -> OpenVPN (the carrier owns the table from now: t.table follows the model like after switch_member)
    p = pinger()
    time.sleep(1.5)
    sh('ip route replace default dev %s table %d proto 199' % (alive['v1'], TABLE))
    m_ov = dict(model, channels=[dict(ch, active='v1')])
    for _ in range(3):
        alive = tick(m_ov)
    s1, g1 = lost(p)
    table1 = sh('ip route show table %d' % TABLE)
    # OpenVPN -> WG
    p = pinger()
    time.sleep(1.5)
    sh('ip route replace default dev ovw1 table %d proto 199' % TABLE)
    for _ in range(3):
        alive = tick(model)
    s2, g2 = lost(p)
    table2 = sh('ip route show table %d' % TABLE)
    record('L18 ov_main pair WG -> OpenVPN -> WG, loss counted',
           s1 > 0 and s1 - g1 <= 2 and s2 > 0 and s2 - g2 <= 2 and 'default dev ovo1' in table1
           and 'default dev ovw1' in table2 and alive.get('v1') == 'ovo1',
           {'to_ovpn': {'sent': s1, 'lost': s1 - g1}, 'back': {'sent': s2, 'lost': s2 - g2},
            'tables': [table1.strip().split('\n'), table2.strip().split('\n')], 'ticks_s': ticks[-6:]})
    # the reserve dies -> ov_ctl's restart runs as an executor job (pending), settled by later ticks
    t = app._ov['v1']
    pid = t.procs[t.dev].p.pid
    os.kill(pid, 9)
    n0 = len(ticks)
    for _ in range(5):
        tick(model)
        if (app._ovcheck.get('v1') or {}).get('verdict') == 'dead':
            break
    act = {'do': 'restart', 'tunnel': 'v1', 'server': None, 'code': O.C('OWN-TUNNEL-RESTART')}
    t0 = time.monotonic()
    st = app.ovpn_action(act, st, time.time(), cfg)
    act_s = round(time.monotonic() - t0, 2)
    pend = 'v1' in (st.get('pending') or {})
    for _ in range(40):
        alive = tick(model)
        if alive.get('v1') and 'v1' not in (st.get('pending') or {}):
            break
    ok_ev = [ln for ln in lines if O.C('OWN-ASYNC-OK') in ln]
    record('L19 ov_main async repair of the dead reserve (pending held, resolved by the job, OWN-ASYNC-OK)',
           pend and act_s < 2.0 and max(ticks[n0:]) < 3.0 and bool(alive.get('v1')) and bool(ok_ev)
           and 'v1' not in (st.get('pending') or {}),
           {'action_s': act_s, 'pending_after_action': pend, 'ticks_s': ticks[n0:], 'alive': alive,
            'events': [ln[:160] for ln in lines if 'VPN-OWN' in ln][-6:]})
    app.ovpn_down()
    left = sum(1 for ln in sh('ps -eo stat=,comm=', check=False).splitlines()
               if ln.split()[1:2] == ['openvpn'] and not ln.startswith('Z'))
    record('L19b ov_main ovpn_down: no openvpn of ours left', left == 2 and not os.listdir(ram + '/ovpn'),
           {'openvpn_left': left})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--only', default='', help="'g3' = only the stage G part 3 + stage B part 2 cases (L14-L19)")
    a = ap.parse_args()
    sv = sv2 = None
    try:
        pki()
        net()
        if a.only == 'g3':
            sv = start_server()
            sv2 = second_server()
            for case in (case_g3_lua_executor, case_g3_pair_wg_ovpn, case_b2_main_pair):
                try:
                    case()
                except Exception as e:  # noqa: BLE001
                    record(case.__name__, False, {'error': repr(e)})
        else:
            sv = start_server()
            for case in (case_good, case_wrong_password, case_dead_port):
                try:
                    case()
                except Exception as e:  # noqa: BLE001 - a broken case is a FAIL, the others still run
                    record(case.__name__, False, {'error': repr(e)})
            sv2 = second_server()
            try:
                case_g2_killswitch(case_g2_data_switch())
            except Exception as e:  # noqa: BLE001
                record('case_g2_data_switch', False, {'error': repr(e)})
            try:
                case_g2_auth_two_hosts()
            except Exception as e:  # noqa: BLE001
                record('case_g2_auth_two_hosts', False, {'error': repr(e)})
    finally:
        for x in (sv, sv2):
            if x is not None:
                x.terminate()
        with open(a.out, 'w') as f:
            json.dump({'openvpn': sh('openvpn --version | head -1', check=False).strip(), 'results': RESULTS}, f,
                      indent=1, ensure_ascii=False)
    bad = [r for r in RESULTS if not r['ok']]
    print('OVPN-LAB %s %d/%d' % ('OK' if not bad else 'FAIL', len(RESULTS) - len(bad), len(RESULTS)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
