# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-111 rc4 (owner 02.12 ~09:15): «DNS-сторож» - the DNS watchdog of the router's resolvers. Pure; Lua twin: lua/ov_dnswd.lua.

Every EVERY s (the daemon loop, mode «on», setting dns_watch = 1 by default) one short background process (`timeout 28 sh -c`, the
output in a RAM file; the daemon never waits for it) asks every dnsmasq the LAN's DNS really reaches:
  main   - the router's dnsmasq on the LAN address, port 53;
  glNNNN - each GL per-tunnel dnsmasq instance the LAN DNS is redirected to. GL 4.11 (stand MT3000 02.12, the DNS-FOLLOWS-CHANNEL
           finding 01.11): PREROUTING br-lan/br-guest :53 -> chain dns_dispatcher -> aw_redirect / adg_redirect / policy_redirect /
           dns_redirect; policy_redirect holds `-m mark --mark 0x1000 -j REDIRECT --to-ports 2153` (no «dns» in the line). So the
           ports = REDIRECT --to-ports of every chain reachable from dns_dispatcher (nat_ports), and only those that are a dnsmasq
           instance of uci dhcp (dhcp.<name>.port: wgclient1 2153, ovpnclient1 4153 ...; dhcp_ports) - AdGuard Home (3053,
           adg_redirect) is not a dnsmasq and is never asked or restarted. The module's own ports (HV_OV_DNS 5358, the lane port) are
           skipped as GL ports.
  own    - the module's own dnsmasq (the resolver the LAN really uses in «Own VPN»: HV_OV_DNS -> the LAN address : dns_port 5358),
           asked while it runs AND its conf answers localhost itself (ov_dns.LOCALHOST = OWN_MARK; it has no-hosts, so without that
           line localhost went upstream through the tunnels - stand 02.12: TTL 10800); localhost only, never an external name. Its
           restart = ONLY its own process killed (dns_ensure starts it again in the next tick), never the init script. The lane
           resolver (lane_dns_port 5357, ov_lanedns) is no dnsmasq (lane domains only): not asked.
The query: `dig +time=1 +tries=1 -p PORT @ADDR localhost` when the router has dig (GL 4.11: /usr/bin/dig on the MT3000 and the MT6000);
without dig busybox nslookup, which takes no port (stand: «Invalid NS server address "a:2153"»): only port 53, the others = no
verdict. «localhost» is answered by dnsmasq itself from /etc/hosts (GL instances: domainneeded + local=/lan/ - a plain name is never
forwarded), so the verdict never depends on AdGuard / the upstream / a tunnel (stand: main 0.09 s). rc4b (critics A LOW-1 /
B LOW-3): the daemon asks no external name any more (ext = None: it never changed the verdict and left the router every 30 s;
probe_argv still takes one). rc4b (critics A MED-2 / B MED-1): the GL instances are asked only while the setting dns != tunnel (the
LAN DNS goes through GL). ANY DNS reply (an address, NXDOMAIN, SERVFAIL, REFUSED - dig «status: ...») = the resolver process is alive; a timeout or a refused connection (nothing listens on the
port: a crashed instance - stand: dig «communications error to a#2153: connection refused») = it does not answer; no tool / an
argument the tool refuses = no verdict.
A resolver that did not answer FAILS checks in a row WHILE the module is otherwise healthy (mode on, no open internet-loss episode, the
WAN up and a carrier answering - so never because the internet / a tunnel is down, never during a walk or an outage) -> one restart:
`/etc/init.d/dnsmasq restart` for main / glNNNN, the module's own instance is stopped and started again by dns_ensure. At most one
restart per GAP s and HOUR_MAX per hour; at the hourly cap the watchdog pauses (VPN-OWN-696, once) until the hour frees.
Codes: VPN-OWN-694 restart done, 695 the restart did not help (the same resolver silent FAILS checks after it), 696 paused by the
rate limit, 697 answers again after a restart (journal only).
OWNER DECISION 02.12: this restart of the router dnsmasq is an exception the owner chose, contrary to the module principle «no
dnsmasq restart» (ov_plan.py docstring, lessons 1.2, 5/H1) - only for a dnsmasq that is dead while everything else is healthy.
Independent review 02.12 (rc4): the module's own ports (dns_port 5358 / lane_dns_port: its own HV_OV_DNS redirect rule on the iptables
backend) are never a GL instance; the module's own dnsmasq only with its local localhost (above); after «did not help» that resolver is never restarted again until
it answers once (nohelp); the verdict «healthy» needs this loop's fresh tick observation; the restart runs in the background."""

SETTINGS = {'dns_watch': 1}
BOUNDS = {'dns_watch': (0, 1)}
KEYS = ('dns_watch',)
MIN = {k: b[0] for k, b in BOUNDS.items()}
MAX = {k: b[1] for k, b in BOUNDS.items()}
FILE = 'dnswd.json'  # <ram>: the watchdog state (survives a daemon restart, not a reboot)
OUT = 'dnswd.out'  # <ram>: the last probe's output
EVERY = 30  # s between two checks
FAILS = 3  # checks in a row without an answer = dead
RESTART_GAP = 600  # s: the least time between two restarts
HOUR_MAX = 3  # restarts per hour, then the pause
WAIT = 2  # s one query may take (dig +time=1 inside)
RUN_MAX = 28  # s the whole probe process may take (`timeout`)
ORPHAN = 3  # rc4b: rounds in a row the previous round's .tmp may stand (RUN_MAX < EVERY): then it is an orphan, removed
MAX_PORTS = 8  # GL instances probed at most (the stand: 5 configured, wgclient1/2, ovpnclient1..3)
LOCAL_NAME = 'localhost'
OWN_MARK = 'address=/localhost/'  # the module dnsmasq answers localhost itself (ov_dns.LOCALHOST): only then it is asked
EXT_DOMAIN = 'example.com'
OK = ('name:', "can't find", 'nxdomain', 'servfail', 'no answer', 'status: ')  # stand 02.12: + dig («status: NOERROR / NXDOMAIN ...»)
BAD = ('timed out', 'no servers could be reached', 'connection refused', 'connection reset', 'network unreachable')
NONE = ("can't resolve '", 'invalid ns server', 'no-dig')  # the tool refused its argument / no dig for a port other than 53
BUILTIN = ('REDIRECT', 'ACCEPT', 'RETURN', 'DROP', 'DNAT', 'SNAT', 'MASQUERADE', 'MARK', 'CONNMARK', 'LOG', 'REJECT', 'CT', 'NETMAP')


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def new():
    return {'v': 1, 'bad': {}, 'r': [], 'after': None, 'paused': False, 'ports': [], 't': None, 'nohelp': []}


def clean(x):
    """a state read from the RAM file -> a well-formed one (anything foreign = new)"""
    s = new()
    if not isinstance(x, dict) or x.get('v') != 1:
        return s
    if isinstance(x.get('bad'), dict):
        s['bad'] = {k: v for k, v in x['bad'].items() if isinstance(k, str) and _int(v) and v >= 0}
    if isinstance(x.get('r'), list):
        s['r'] = [t for t in x['r'] if _num(t)][-HOUR_MAX * 2:]
    a = x.get('after')
    if isinstance(a, dict) and _num(a.get('t')) and isinstance(a.get('ids'), list):
        s['after'] = {'t': a['t'], 'ids': [i for i in a['ids'] if isinstance(i, str)]}
    s['paused'] = x.get('paused') is True
    if isinstance(x.get('nohelp'), list):
        s['nohelp'] = sorted(set(i for i in x['nohelp'] if isinstance(i, str)))[:MAX_PORTS + 2]
    if isinstance(x.get('ports'), list):
        s['ports'] = [p for p in x['ports'] if _int(p) and 0 < p < 65536][:MAX_PORTS]
    if _num(x.get('t')):
        s['t'] = x['t']
    return s


def due(s, now):
    t = s.get('t')
    return not _num(t) or now < t or now - t >= EVERY


def _rules(text):
    """`iptables -t nat -S` -> [(chain, jump target, the line lowered)] of the -A lines"""
    out = []
    for ln in (text if isinstance(text, str) else '').split('\n'):
        w = ln.split()
        if len(w) >= 2 and w[0] == '-A':
            j = w[w.index('-j') + 1] if '-j' in w and w.index('-j') + 1 < len(w) else None
            out.append((w[1], j, ln.lower()))
    return out


def nat_ports(text):
    """`iptables -t nat -S` lines -> the ports the LAN DNS is redirected to: REDIRECT --to-ports N in dns_dispatcher or any chain
    reachable from it (GL: aw_redirect / adg_redirect / policy_redirect / dns_redirect), or in a --dport 53 rule of another chain
    (never the module's own HV_OV_DNS); sorted, never 53, at most MAX_PORTS"""
    rows = _rules(text)
    chains = ['dns_dispatcher']
    grew = True
    while grew:
        grew = False
        for c, j, _ in rows:
            if c in chains and j and j not in BUILTIN and j not in chains:
                chains.append(j)
                grew = True
    out = []
    for c, j, low in rows:
        if j != 'REDIRECT' or '--to-ports' not in low or c == 'HV_OV_DNS':
            continue
        if c not in chains and 'dport 53' not in low:
            continue
        w = low.split('--to-ports', 1)[1].strip().split(' ')[0].split('-')[0].split(':')[0]
        if w.isdigit():
            p = int(w)
            if 0 < p < 65536 and p != 53 and p not in out:
                out.append(p)
    return sorted(out)[:MAX_PORTS]


def dhcp_ports(text):
    """`uci show dhcp` lines -> the ports of the dnsmasq instances (dhcp.<name>.port='N'), sorted"""
    out = []
    for ln in (text if isinstance(text, str) else '').split('\n'):
        ln = ln.strip()
        if not ln.startswith('dhcp.') or '.port=' not in ln:
            continue
        v = ln.split('.port=', 1)[1].strip().strip("'").strip('"')
        if v.isdigit() and 0 < int(v) < 65536 and int(v) not in out:
            out.append(int(v))
    return sorted(out)


def targets(ports, own_port=None, skip=None):
    """-> [[id, server]]: main (the LAN address, port 53), gl<port> (the LAN address : port), own (the LAN address : the module's port).
    «$L» = the LAN address the probe process reads itself (uci network.lan.ipaddr). skip = the module's own ports (dns_port,
    lane_dns_port: its own redirect rule HV_OV_DNS is never a GL instance)."""
    out = [['main', '$L']]
    sk = [x for x in (skip if isinstance(skip, (list, tuple)) else []) if _int(x)]
    for p in ports if isinstance(ports, list) else []:
        if _int(p) and 0 < p < 65536 and p != 53 and p not in sk:
            out.append(['gl%d' % p, '$L:%d' % p])
    if _int(own_port) and 0 < own_port < 65536:
        out.append(['own', '$L:%d' % own_port])  # the way the LAN reaches it (HV_OV_DNS -> br-lan :dns_port)
    return out


def ext_name(now, pid):
    n = int((now if _num(now) else 0) * 1000) % 1000000000
    return 'hw%d-%d.%s' % (n, (pid if _int(pid) else 0) % 100000, EXT_DOMAIN)


def ask_cmd(srv, name):
    """one query of one target -> its shell text (the reply in $o, the exit code in $r): dig with the port when the router has it, else
    busybox nslookup for port 53 only (it takes no port: another port = «no-dig», no verdict)"""
    host, _, port = srv.rpartition(':')
    if not (host and port.isdigit()):
        host, port = srv, '53'
    dig = 'o=$(timeout %d dig +time=1 +tries=1 -p %s @"%s" %s 2>&1); r=$?' % (WAIT, port, host, name)
    other = ('o=$(timeout %d nslookup %s "%s" 2>&1); r=$?' % (WAIT, name, host)) if port == '53' else 'o=no-dig; r=0'
    return 'if command -v dig >/dev/null 2>&1; then %s; else %s; fi' % (dig, other)


def probe_argv(tg, ext, path):
    """the argv of one probe round (the output into path.tmp, then moved to path; the whole round under `timeout RUN_MAX`): the LAN
    address, the nat rules (@nat), the dnsmasq instances of uci (@dhcp), then every query (@q id kind / reply / @rc).
    rc4b (critic A HIGH-1): ['sh', '-c', WRAP, BODY] - the round's text is its OWN argument ($0 of the wrapper, run by
    `sh -c "$0"`), never quoted into the wrapper: ov_exec.argv_problem refuses a single quote in any argument (VPN-OWN-383, rc 126 -
    the rc4 probe never ran). Neither part holds a quote or a newline."""
    q = []
    for tid, srv in tg:
        for kind, name in (('l', LOCAL_NAME),) + ((('x', ext),) if tid == 'main' and isinstance(ext, str) and ext else ()):
            q.append('echo "@q %s %s"; %s; echo "$o" | head -c 400; echo; echo "@rc $r"' % (tid, kind, ask_cmd(srv, name)))
    body = ('L=$(uci -q get network.lan.ipaddr); L=${L%%/*}; echo "@lan $L"; echo "@nat"; '
            '{ iptables-save -t nat 2>/dev/null || iptables -w 2 -t nat -S 2>/dev/null; } | grep -e "^-A" | head -n 300; echo "@dhcp"; '
            'uci -q show dhcp 2>/dev/null | grep -e "\\.port=" | head -n 20; ' + '; '.join(q) + '; echo "@end"')
    return ['sh', '-c', '(timeout %d sh -c "$0" >"%s.tmp" 2>&1; mv -f "%s.tmp" "%s") >/dev/null 2>&1 &' % (RUN_MAX, path, path, path), body]


def own_cmdline(cmd, conf):
    """rc5 (critic A2 LOW-2): /proc/<pid>/cmdline (NUL-separated bytes or str) -> True only for the module's own dnsmasq: started by
    dns_ensure with --conf-file=<conf> (the exact path, never a prefix of another); a GL dnsmasq (its /var/etc/dnsmasq.conf.*) never"""
    if isinstance(cmd, str):
        cmd = cmd.encode('utf-8', 'replace')
    if not isinstance(cmd, bytes) or not isinstance(conf, str) or not conf:
        return False
    args = cmd.rstrip(b'\0').split(b'\0')
    # -112: dnsmasq is a program argument (its basename), never a substring of an argument - our conf path itself carries 'dnsmasq'
    return any(a.rsplit(b'/', 1)[-1] == b'dnsmasq' for a in args) and (b'--conf-file=' + conf.encode('utf-8')) in args


def judge(text, rc):
    """one dig / nslookup -> True (a DNS reply: alive) | False (a timeout / a refused connection: nothing answers) | None (no verdict)"""
    low = text.lower() if isinstance(text, str) else ''
    if rc in (124, 143):
        return False
    if rc == 127 or any(n in low for n in NONE):
        return None  # no tool / the tool refused its server argument / no dig for a port other than 53
    if any(n in low for n in BAD):
        return False
    if any(n in low for n in OK):
        return True
    return None


def parse(text):
    """the probe file -> {'done': the round finished (@end), 'lan', 'ports' (the redirect ports that are a dnsmasq instance:
    nat_ports of @nat in dhcp_ports of @dhcp), 'res': {id: True | False | None}}"""
    out = {'done': False, 'lan': None, 'ports': [], 'res': {}}
    if not isinstance(text, str):
        return out
    nat, dhcp, cur, buf, per = [], [], None, [], {}
    mode = None
    for ln in text.split('\n'):
        if ln.startswith('@lan'):
            v = ln[4:].strip()
            out['lan'] = v or None
            mode = None
        elif ln == '@nat':
            mode = 'nat'
        elif ln == '@dhcp':
            mode = 'dhcp'
        elif ln.startswith('@q '):
            mode = 'q'
            w = ln[3:].split(' ')
            cur, buf = (w[0] if w else None), []
        elif ln.startswith('@rc '):
            if mode == 'q' and isinstance(cur, str) and cur:
                rc = ln[4:].strip()
                per.setdefault(cur, []).append(judge('\n'.join(buf), int(rc) if rc.isdigit() else None))
            mode, cur = None, None
        elif ln == '@end':
            out['done'] = True
            mode = None
        elif mode == 'nat':
            nat.append(ln)
        elif mode == 'dhcp':
            dhcp.append(ln)
        elif mode == 'q':
            buf.append(ln)
    dp = dhcp_ports('\n'.join(dhcp))
    out['ports'] = [x for x in nat_ports('\n'.join(nat)) if x in dp]
    for k, v in per.items():
        out['res'][k] = True if True in v else (False if False in v else None)
    return out


def _who(ids):
    return ','.join(sorted(ids))


def step(s, now, res, healthy):
    """one judged round -> {'restart': [ids] | None, 'ev': [[code key, fields]]}. Restarts only while healthy; the counters of a round
    while not healthy start again (never a restart because the internet / a tunnel is down, a walk or an outage is open)."""
    s['t'] = now
    res = res if isinstance(res, dict) else {}
    out = {'restart': None, 'ev': []}
    s['r'] = [t for t in s['r'] if _num(t) and 0 <= now - t < 3600]
    if not healthy:
        s['bad'] = {}
        return out
    for k in sorted(res):
        if res[k] is True:
            s['bad'][k] = 0
            if k in s['nohelp']:
                s['nohelp'].remove(k)  # it answered once: a later death may be restarted again
        elif res[k] is False:
            s['bad'][k] = s['bad'].get(k, 0) + 1
    for k in list(s['bad']):
        if k not in res:
            s['bad'].pop(k)
    dead = sorted(k for k, n in s['bad'].items() if n >= FAILS and k not in s['nohelp'])
    a = s['after']
    if a is not None:
        ids = a['ids']
        secs = int(max(0, now - a['t']))
        if ids and all(res.get(i) is True for i in ids):
            out['ev'].append(['OWN-DNSWD-BACK', [['who', _who(ids)], ['seconds', secs]]])
            s['after'] = None
        elif any(i in dead for i in ids):
            nh = [i for i in ids if i in dead]
            out['ev'].append(['OWN-DNSWD-NO-HELP', [['who', _who(nh)], ['seconds', secs], ['n', len(s['r'])]]])
            s['nohelp'] = sorted(set(s['nohelp'] + nh))
            dead = [i for i in dead if i not in nh]
            s['after'] = None
        elif not any(i in res for i in ids) or now - a['t'] >= 3600:
            s['after'] = None  # the resolver is no longer asked (GL dropped the instance) / an hour without a verdict
        if s['after'] is not None:
            return out
    if not dead:
        if s['paused'] and len(s['r']) < HOUR_MAX:
            s['paused'] = False
        return out
    last = max(s['r']) if s['r'] else None
    if len(s['r']) >= HOUR_MAX:
        if not s['paused']:
            s['paused'] = True
            nxt = int(max(0, 3600 - (now - min(s['r']))))
            out['ev'].append(['OWN-DNSWD-PAUSED', [['who', _who(dead)], ['n', len(s['r'])], ['next', nxt]]])
        return out
    if last is not None and now - last < RESTART_GAP:
        return out  # the 10-minute gap: a quiet wait
    s['paused'] = False
    s['r'].append(now)
    for k in dead:
        s['bad'][k] = 0
    s['after'] = {'t': now, 'ids': dead}
    out['restart'] = dead
    return out
