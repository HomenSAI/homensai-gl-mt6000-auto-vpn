# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage G (phase F6): OpenVPN driven by the module itself - pure functions, no I/O.
Lua twin: lua/ov_ovpn.lua (tests/test_ov_g.py replays ov_cases_g.json on both).

Lessons (PROTOCOL-CODE-LESSONS O1-O10, PROTOCOL-DOCS-LESSONS R12-R25, stand X2/X3 22.11):
- one openvpn process per host (O7 auth-token is per process), ONE remote, `nobind` (O9: a fresh source port, never the
  old server instance or its 5 s single-session window);
- management = a unix socket in a 0700 directory (R15: never TCP, never --management-client: a restart of our daemon must
  not drop tunnels); `--management-hold` (O3: the process never retries by itself) and `--management-query-passwords` +
  `--auth-nocache` (R21: the login and password never on disk and never in argv, only through the socket);
- `--auth-retry none` (O4/R22): GL ovpnclient retried every ~7 s and made 74 AUTH storms on the stand - the module
  decides;
- AUTH_FAILED (lesson 11, stand X2 22.11: NordVPN refuses logins by a RATE LIMIT of the account, not a session limit):
  every refusal pauses NEW logins of the whole account in steps auth_backoff = 300 -> 600 -> 1200 -> 1800 s after the
  last refusal (a user setting with these defaults; the row is forgotten auth_window s after the last refusal or on a
  CONNECTED); refusals on 2 different hosts (or at the account session limit) = VPN-OWN-113 «вход ограничен аккаунтом
  или частотой входов»; no server is ever penalised or excluded (VPN-OWN-112 is no longer produced); running tunnels
  are not touched; the А7 session budget / storm guard apply;
- `explicit-exit-notify 2` on UDP (O1/R13, Nord pushes it anyway); stop = `signal SIGTERM`, wait for EXITING and the exit up
  to 3 s, SIGKILL only after that (then the host pause >= 60 s: the server may keep the old instance);
- `server-poll-timeout 10`, `hand-window 20`, `connect-retry-max 1` (O5/R16); `persist-tun` (R19); `route-nopull`,
  `route-noexec` + pull-filter (R20: the module owns routes and DNS); `ping 10` / `ping-restart 180` as insurance only and
  `pull-filter ignore "ping-restart"` + `"ping"` (R17; a12-96: the pushed «ping 60» made it «ping 60, ping-restart 60» - no margin,
  every WAN-path gap > 60 s killed the sessions; a dead tunnel with a live WAN is the module's own verdict long before: bytecount
  VPN-OWN-121, the probes); `reneg-sec 0` (R24); `script-security 1`;
- `data-ciphers AES-256-GCM:AES-128-GCM:CHACHA20-POLY1305`, `data-ciphers-fallback AES-256-CBC` (or the profile cipher),
  comp-lzo kept exactly as the profile has it (R23, X3: GCM is negotiated by default, ~30 % less CPU than CBC);
- liveness by `bytecount` like the WG rx (O8): rx grew = alive (the controller names it VPN-OWN-091 when its probe
  failed), tx without rx >= 20 s = dead (ping 10 x 2, VPN-OWN-121), a late tick resets the counters (VPN-OWN-093)."""
import math
import re

import ov_codes
import ov_stops as S

C = ov_codes.code

# a12-73: every stop / limit value comes from ov_stops (the ONE table, its defaults; see its header)
SESSION_LIMIT = 'Maximum connection limit reached'  # a12-111 (c): = ov_prov.SESSION_LIMIT (Proton, VPN-OWN-569)

CFG = {'auth_backoff': S.val('ovpn_auth_pause'), 'auth_account_hosts': 2, 'auth_window': 3600,
       'login_pace': S.val('ovpn_login_pace'), 'login_window': 600,  # owner 25.11: the rule ovpn_login_pace (VPN-OWN-174)
       'stop_wait': S.val('ovpn_stop_wait'), 'kill_pause': S.val('ovpn_kill_pause'),
       # А7 values (ov_ctl.CFG): the provider session limit, the sessions used by others, attempts per minute
       'account_sessions': S.val('session_budget'), 'sessions_others': S.knob('sessions_others'), 'attempts_per_min': S.val('storm'),
       # stage G part 3 (coordinator decision 22.11): a NON-password failure of a host (TLS error, silence/server_poll,
       # the probe through ovoN failed) holds the host 60 -> 120 -> 300 s on repeats within soft_window; never counted
       # while the WAN is down (VPN-OWN-127); a user setting. Owner 23.11: the whole host was excluded 30 min like the product; owner
       # 30.11 (a12-112): the whole host is held 180 s (the rule ovpn_soft_backoff = the page key ovpn_fail_hold, 60..1800 s); the 30-min
       # failure memory (failed_memory, the walk order) and the WireGuard server block (block_steps) are separate rules
       'soft_backoff': S.val('ovpn_soft_backoff'), 'soft_window': S.val('ovpn_soft_window'),
       # a12-82 (owner 26.11, Fable -81 L4/L1): the least gap between two logins of the account, the pause after an unclean end of a
       # session (never shorter than the gap), the calm retry of the only host of a member (settings ovpn.login_gap / unclean_pause /
       # self_retry; 0 = no gap / no pause)
       'login_gap': S.val('ovpn_login_gap'), 'unclean_pause': S.val('ovpn_unclean_pause'), 'self_retry': S.val('ovpn_self_retry'),
       'linger': S.val('ovpn_session_linger'),  # a12-103: the window after a boot that interrupted our own session (0 = off)
       'later_gap': S.val('ovpn_later_round'),  # a12-111 lateround (owner 01.12): a later round's login spacing (0 = off)
       # a12-111 sessgap (owner 01.12): the least pause between the exit of the account's last OpenVPN process and its next login
       # (settings ovpn.session_gap, 0..120 s; 0 = no pause, the default until the owner chooses the value)
       'session_gap': S.val('ovpn_session_gap'),
       # a12-111 onesession (owner 01.12 ~12:40): the OpenVPN sessions of an account of an unknown provider (1..20); rc4 (owner 02.12 ~09:15): 2
       'sessions_default': 2,
       'stops': {}}  # a12-73: the stop module settings {master, rules} (ov_stops.conf)
LISTS = ('auth_backoff', 'soft_backoff', 'self_retry')
ZERO_OK = ('login_gap', 'unclean_pause', 'linger', 'later_gap', 'session_gap')  # a12-82: 0 = the rule never waits (like switching it off)
SAVE_EVERY = 60  # F79-6: a live pause / logins carried over a reboot are written again at most this often (s)
LATE = S.val('late_tick')
TXNORX = S.val('ovpn_txnorx')
CIPHERS = 'AES-256-GCM:AES-128-GCM:CHACHA20-POLY1305'
FALLBACK = 'AES-256-CBC'
COMP = ('yes', 'no', 'adaptive')
CBC_OK = ('AES-256-CBC', 'AES-128-CBC', 'AES-256-GCM', 'AES-128-GCM', 'CHACHA20-POLY1305')
AUTH_OK = ('SHA1', 'SHA256', 'SHA384', 'SHA512')
# pushed options the module never lets the server apply (it owns routes, DNS and the dead verdict; IPv4 only).
# a12-96 (stand analysis ANALYSIS-OVPN-DROPS-20261128): + 'ping' - NordVPN pushes «ping 60, ping-restart 180»; with only ping-restart
# filtered the pushed ping 60 replaced our --ping 10 and openvpn ran «ping 60, ping-restart 60» = no margin: every WAN-path gap > 60 s
# killed every OpenVPN session (exit 116, 8 drops/h on the stand). Our ping 10 keeps the NAT open, our ping-restart 180 is the insurance
# a12-97 SEC-02 (security review of -96: a hijacked server could still push these): + 'inactive' (the server would end the session
# after N idle seconds - the module owns the dead verdict), 'echo' (commands for a GUI), 'tun-mtu' (the module keeps the profile MTU),
# 'redirect-private' (a route request like redirect-gateway). None of them is needed by a NordVPN / GL profile: the module takes from
# the push only the tunnel address (ifconfig), the cipher / peer-id negotiation and topology; routes and DNS are its own.
PULL_IGNORE = ('redirect-gateway', 'route', 'route-ipv6', 'ifconfig-ipv6', 'dhcp-option', 'dns', 'ping-restart', 'ping',
               'block-outside-dns', 'register-dns', 'inactive', 'echo', 'tun-mtu', 'redirect-private')
# a12-97 SEC-02: the compression framing. A profile that names comp-lzo fixes the framing itself (--comp-lzo exactly as the profile):
# a pushed comp-lzo / compress is ignored then. A profile without comp-lzo keeps the server's framing (a pushed «comp-lzo no» /
# «compress» stub must still apply, or the data channel would not match). In both cases --allow-compression forbids the client to
# COMPRESS (VORACLE): 'no' (openvpn refuses a pushed real compression = the attempt fails, never a compressed tunnel), 'asym' only for
# a profile that itself says comp-lzo yes / adaptive (openvpn refuses 'no' with them: decompress only, never compress what we send).
PULL_IGNORE_COMP = ('comp-lzo', 'compress')
# a12-97 SEC-02: a pushed tunnel address inside a network of the router (LAN, guest, WAN: a connected route via ovoN would take that
# network - route-noexec does not stop the ifconfig route) is REJECTED by openvpn before it is applied (--pull-filter reject, matched
# as the start of the pushed line): the attempt ends with VPN-OWN-356 and the module goes on with another server. local_nets() reads
# the networks (`ip -j -4 addr show`, not lo / not our ov* devices); ifconfig_rejects() turns them into line starts.
NETS_MAX = 32
REJECT_MAX = 64
REJECT_SPLIT = 16  # a network not on an octet border is split into at most this many line starts, else the wider octet border is used
PUSH_REJECTED = 'Pushed option rejected by filter'
# STATE detail (O6) -> the kind of the failure. Lab L8 (openvpn 2.5.1): on AUTH_FAILED with auth-retry none + EEN the
# EXITING detail is 'exit-with-notification', NOT 'auth-failure' - the login refusal is known only from
# `>PASSWORD:Verification Failed` (event_code), and 'stopped' is our stop only when the module itself sent SIGTERM
DETAIL = {'auth-failure': 'auth', 'tls-error': 'tls', 'server_poll': 'silent', 'connection-timeout': 'silent',
          'ping-restart': 'ping', 'remote-exit': 'remote-exit', 'no-push-reply': 'push',
          'SIGTERM': 'stopped', 'exit-with-notification': 'stopped', 'SIGINT': 'stopped'}
KIND_CODE = {'auth': 'OWN-OVPN-AUTH-FAILED', 'tls': 'OWN-OVPN-TLS-ERROR', 'silent': 'OWN-OVPN-TLS-ERROR',
             'push': 'OWN-OVPN-TLS-ERROR', 'ping': 'OWN-OVPN-PING-RESTART', 'remote-exit': 'OWN-OVPN-REMOTE-EXIT',
             'pushlan': 'OWN-OVPN-PUSH-LAN'}  # a12-97 SEC-02

_DEV = re.compile(r'ovo[0-9]{1,2}')
_OCT = r'(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])'
_IPV4 = re.compile(_OCT + r'(\.' + _OCT + r'){3}')
_PATH = re.compile(r'/[A-Za-z0-9._/-]{1,200}')
# a12-72e Ф6: verify-x509-name of the GL / NordVPN profile (CN=de1556.nordvpn.com; Nano p2 X1: any printable name of an X.509 subject,
# spaces too - one argv item, never a shell word; no quote, backslash or leading '-')
_X509 = re.compile(r'[ !#-&(-\[\]-~]{1,256}')


def x509_ok(v):
    return isinstance(v, str) and _X509.fullmatch(v) is not None and not v.startswith('-') and v.strip() == v
X509_TYPES = ('subject', 'name', 'name-prefix')


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _int(v):
    return _num(v) and v == int(v)


def _digits(s):
    return s != '' and all('0' <= ch <= '9' for ch in s)  # ASCII only (str.isdigit takes other scripts too)


def _path(p):
    return isinstance(p, str) and _PATH.fullmatch(p) is not None and '..' not in p.split('/')


def _net_ok(v):
    """'a.b.c.d/p' (p 0..32) -> (address int, prefix) | None."""
    if not isinstance(v, str) or v.count('/') != 1:
        return None
    ip, p = v.split('/')
    if _IPV4.fullmatch(ip) is None or not _digits(p) or len(p) > 2 or int(p) > 32:
        return None
    o = [int(x) for x in ip.split('.')]
    return ((o[0] * 256 + o[1]) * 256 + o[2]) * 256 + o[3], int(p)


def local_nets(text):
    """a12-97 SEC-02: `ip -j -4 addr show` -> ['a.b.c.d/p'] the IPv4 networks of the router (network address, prefix), every device
    but lo and our own ov* devices (ovoN / ovwN), in order, no duplicates, at most NETS_MAX. Unreadable -> []."""
    import json
    try:
        v = json.loads(text) if isinstance(text, str) and text else None
    except ValueError:
        return []
    out = []
    for x in v if isinstance(v, list) else []:
        name = x.get('ifname') if isinstance(x, dict) else None
        if not isinstance(name, str) or name == 'lo' or name.startswith('ov'):
            continue
        for a in x.get('addr_info') if isinstance(x.get('addr_info'), list) else []:
            if not isinstance(a, dict) or a.get('family') != 'inet' or not isinstance(a.get('local'), str):
                continue
            pl = a.get('prefixlen')
            if not isinstance(pl, int) or isinstance(pl, bool) or not 0 <= pl <= 32:
                continue
            n = _net_ok('%s/%d' % (a['local'], pl))
            if n is None:
                continue
            base = n[0] - n[0] % (2 ** (32 - pl))
            t = '%d.%d.%d.%d/%d' % (base // 16777216, base // 65536 % 256, base // 256 % 256, base % 256, pl)
            if t not in out and len(out) < NETS_MAX:
                out.append(t)
    return out


def ifconfig_rejects(nets):
    """a12-97 SEC-02: networks ['a.b.c.d/p'] -> the starts of a pushed `ifconfig <address> ...` line inside them ('ifconfig 192.168.8.')
    for --pull-filter reject (openvpn compares the start of the line). A /8 /16 /24 is one start, a /32 the address and a space; a
    network between octet borders is split into the starts of the next border when that gives <= REJECT_SPLIT starts, otherwise the
    wider border is used (rejects a little more, never less). /0 - /3 are skipped. At most REJECT_MAX starts, no duplicates."""
    out = []
    for v in nets if isinstance(nets, list) else []:
        n = _net_ok(v)
        if n is None:
            continue
        p = n[1]
        base = n[0] - n[0] % (2 ** (32 - p))
        k = p
        if p % 8:
            k = (p // 8 + 1) * 8
            if 2 ** (k - p) > REJECT_SPLIT:
                k = p // 8 * 8
        if k == 0:
            continue
        for j in range(2 ** (k - p) if k > p else 1):
            a = base + j * 2 ** (32 - k)
            o = [a // 16777216, a // 65536 % 256, a // 256 % 256, a % 256][:k // 8]
            t = 'ifconfig ' + '.'.join(str(x) for x in o) + ('.' if k < 32 else ' ')
            if t not in out and len(out) < REJECT_MAX:
                out.append(t)
    return out


def check(spec, run_dir):
    """-> None when the spec is safe, otherwise the reason (a short English word) for VPN-OWN-118."""
    if not isinstance(spec, dict):
        return 'spec'
    if not isinstance(spec.get('dev'), str) or not _DEV.fullmatch(spec['dev']):
        return 'dev'
    if not isinstance(spec.get('host'), str) or not _IPV4.fullmatch(spec['host']):
        return 'host'  # IPv4 literal only (А3): openvpn never resolves a name by itself
    if not _int(spec.get('port')) or not 1 <= spec['port'] <= 65535:
        return 'port'
    if spec.get('proto') not in ('udp', 'tcp'):
        return 'proto'
    if not _path(run_dir):
        return 'run_dir'
    if not _path(spec.get('ca')):
        return 'ca'
    for k in ('tls_auth', 'tls_crypt'):
        if spec.get(k) is not None and not _path(spec[k]):
            return k
    if spec.get('tls_auth') is not None and spec.get('tls_crypt') is not None:
        return 'tls_both'
    kd = spec.get('key_direction')
    if kd is not None and (not _int(kd) or kd not in (0, 1)):
        return 'key_direction'
    if spec.get('comp_lzo') is not None and spec['comp_lzo'] not in COMP:
        return 'comp_lzo'
    if spec.get('cipher') is not None and spec['cipher'] not in CBC_OK:
        return 'cipher'
    if spec.get('auth') is not None and spec['auth'] not in AUTH_OK:
        return 'auth'
    if spec.get('mark') is not None and (not _int(spec['mark']) or not 0 < spec['mark'] < 2 ** 32):
        return 'mark'
    if spec.get('mtu') is not None and (not _int(spec['mtu']) or not 1280 <= spec['mtu'] <= 1500):
        return 'mtu'
    if spec.get('x509') is not None and not x509_ok(spec['x509']):
        return 'x509'
    if spec.get('x509_type') is not None and (spec.get('x509') is None or spec['x509_type'] not in X509_TYPES):
        return 'x509'
    ln = spec.get('lan_nets')  # a12-97 SEC-02: the router's networks (local_nets), optional
    if ln is not None and (not isinstance(ln, list) or len(ln) > NETS_MAX or any(_net_ok(x) is None for x in ln)):
        return 'lan_nets'
    return None


def argv(spec, run_dir):
    """-> (argv list, None) or (None, {'code': VPN-OWN-118, 'reason'}). run_dir = the 0700 RAM directory of this process
    (the caller creates it with mode 0700 before the start); the socket and the pid file live inside it."""
    why = check(spec, run_dir)
    if why is not None:
        return None, {'code': C('OWN-OVPN-SPEC-BAD'), 'reason': why}
    d = run_dir.rstrip('/')
    a = ['openvpn', '--client', '--dev', spec['dev'], '--dev-type', 'tun', '--nobind',
         '--remote', spec['host'], str(int(spec['port'])), spec['proto'], '--proto', spec['proto'],
         '--resolv-retry', '0', '--connect-retry', '1', '5', '--connect-retry-max', '1',
         '--server-poll-timeout', '10', '--hand-window', '20',
         '--management', d + '/mgmt.sock', 'unix', '--management-hold', '--management-query-passwords',
         '--auth-user-pass', '--auth-nocache', '--auth-retry', 'none',
         '--persist-tun', '--persist-key', '--route-nopull', '--route-noexec']
    for opt in ifconfig_rejects(spec.get('lan_nets') or []):  # a12-97 SEC-02: before the ignores (the first matching filter wins)
        a += ['--pull-filter', 'reject', opt]
    for opt in PULL_IGNORE + (PULL_IGNORE_COMP if spec.get('comp_lzo') is not None else ()):
        a += ['--pull-filter', 'ignore', opt]
    a += ['--allow-compression', 'asym' if spec.get('comp_lzo') in ('yes', 'adaptive') else 'no']  # a12-97 SEC-02 (VORACLE)
    a += ['--ping', '10', '--ping-restart', '180', '--reneg-sec', '0', '--script-security', '1',  # a12-96: 180 (see PULL_IGNORE)
          '--remote-cert-tls', 'server', '--ca', spec['ca'],
          '--data-ciphers', CIPHERS, '--data-ciphers-fallback', spec.get('cipher') or FALLBACK]
    if spec['proto'] == 'udp':
        a += ['--explicit-exit-notify', '2']  # UDP only: openvpn refuses it on TCP
    if spec.get('tls_auth') is not None:
        kd = spec.get('key_direction')
        a += ['--tls-auth', spec['tls_auth'], str(int(kd) if kd is not None else 1)]
    if spec.get('tls_crypt') is not None:
        a += ['--tls-crypt', spec['tls_crypt']]
    if spec.get('auth') is not None:
        a += ['--auth', spec['auth']]
    if spec.get('comp_lzo') is not None:
        a += ['--comp-lzo', spec['comp_lzo']]  # exactly as the profile: the server may expect the compression frame
    if spec.get('mark') is not None:
        a += ['--mark', str(int(spec['mark']))]
    if spec.get('mtu') is not None:
        a += ['--tun-mtu', str(int(spec['mtu']))]
    if spec.get('x509') is not None:  # a12-72e Ф6: the server certificate must carry the name of the chosen server
        a += ['--verify-x509-name', spec['x509']] + ([spec['x509_type']] if spec.get('x509_type') is not None else [])
    a += ['--writepid', d + '/pid', '--verb', '3']
    return a, None


def argv_tokens(a):
    """a12-98 (stand -97 28.11: two adopted -96 processes ran without the new --pull-filter / --allow-compression): an openvpn command line
    -> the sorted set of its options as tokens `--opt value...`; a value that is a path (starts with '/') is `<path>` (run dirs and file
    names are not options), a `--pull-filter reject ifconfig <net>` is `--pull-filter reject ifconfig` (the router's networks of the
    moment are not a change of the launch)."""
    a = [x for x in a if isinstance(x, str)] if isinstance(a, list) else []
    out, i = set(), 1
    while i < len(a):
        if not a[i].startswith('--'):
            i += 1
            continue
        j = i + 1
        while j < len(a) and not a[j].startswith('--'):
            j += 1
        vals = ['<path>' if v.startswith('/') else v for v in a[i + 1:j]]
        if a[i] == '--pull-filter' and len(vals) >= 2 and vals[0] == 'reject' and vals[1].startswith('ifconfig '):
            vals = ['reject', 'ifconfig']
        out.add(' '.join([a[i]] + vals))
        i = j
    return sorted(out)


def argv_drift(want, have):
    """a12-98: what the launch the module builds NOW (`want`) changes against a running process's command line (`have`) -> sorted
    ['+token' (missing in the process), '-token' (the process has it, the module no longer)], [] = the same launch."""
    w, h = set(argv_tokens(want)), set(argv_tokens(have))
    return sorted(['+' + x for x in w - h] + ['-' + x for x in h - w])


def boot_lines():
    """R14: the order of the owner client right after it connects to the socket (before `hold release`)."""
    return ['state on all', 'bytecount 1', 'log on all', 'hold release']


def adopt_lines():
    """a12-82 (A81-13): the order of the owner client to an ADOPTED process: the real-time events only (no history: an old CONNECTED or a
    password request must not be judged again) and no `hold release` (a held process is an attempt that is over)."""
    return ['state on', 'bytecount 1', 'log on']


def _quote(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


def auth_reply(user, password):
    """`>PASSWORD:Need 'Auth'` -> (lines to send, None) or (None, VPN-OWN-119). The result holds the secret: the caller
    writes it to the socket only, never to a journal or a log."""
    for v in (user, password):
        if not isinstance(v, str) or v == '' or len(v.encode('utf-8')) > 256                 or any(ord(ch) < 32 or ord(ch) == 127 for ch in v):
            return None, C('OWN-OVPN-SECRET-BAD')
    return ['username "Auth" ' + _quote(user), 'password "Auth" ' + _quote(password)], None


def parse(line):
    """One management line -> an event dict. Secrets never leave this function: an auth-token line keeps no value.
    Texts are cut to 200 characters (the Lua twin cuts bytes: management texts are ASCII)."""
    if not isinstance(line, str):
        return {'ev': 'other'}
    s = line.rstrip('\r\n')
    if s.startswith('>STATE:'):
        f = s[7:].split(',')
        while len(f) < 6:
            f.append('')
        t = int(f[0]) if _digits(f[0]) else None
        ev = {'ev': 'state', 't': t, 'state': f[1], 'detail': f[2], 'local': f[3] or None,
              'remote': f[4] or None, 'rport': int(f[5]) if _digits(f[5]) else None}
        if f[1] in ('EXITING', 'RECONNECTING'):
            ev['kind'] = DETAIL.get(f[2], 'other')
        return ev
    if s.startswith('>BYTECOUNT:'):
        f = s[11:].split(',')
        if len(f) == 2 and _digits(f[0]) and _digits(f[1]):
            return {'ev': 'bytes', 'rx': int(f[0]), 'tx': int(f[1])}
        return {'ev': 'other'}
    if s.startswith('>PASSWORD:'):
        body = s[10:]
        if body.startswith("Need 'Auth'"):
            return {'ev': 'need_auth'}
        if body.startswith("Verification Failed: 'Auth'"):
            if SESSION_LIMIT.lower() in body.lower():  # a12-111 (Nano X2): a reason carried by the notification itself
                return {'ev': 'auth_failed', 'session_limit': True}
            return {'ev': 'auth_failed'}
        if body.startswith('Auth-Token:'):
            return {'ev': 'auth_token'}
        return {'ev': 'password_other'}
    if s.startswith('>HOLD:'):
        return {'ev': 'hold'}
    if s.startswith('>FATAL:'):
        return {'ev': 'fatal', 'text': s[7:][:200]}
    if s.startswith('>LOG:'):
        f = s[5:].split(',', 2)
        text = f[2] if len(f) == 3 else ''
        out = {'ev': 'log', 'text': text[:200], 'auth_failed': 'AUTH_FAILED' in text}
        if 'AUTH_FAILED' in text and SESSION_LIMIT.lower() in text.lower():
            out['session_limit'] = True  # a12-111 (c): the account's connection limit (VPN-OWN-569), not the password / the rate
        return out
    if s.startswith('>INFO:'):
        return {'ev': 'info'}
    if s.startswith('SUCCESS:'):
        return {'ev': 'reply', 'ok': True}
    if s.startswith('ERROR:'):
        return {'ev': 'reply', 'ok': False}
    return {'ev': 'other'}


def event_code(ev):
    """A parsed event -> the VPN-OWN code (CONNECTED / a failure kind / AUTH_FAILED / FATAL) or None (normal steps, our
    own stop, counters)."""
    if not isinstance(ev, dict):
        return None
    if ev.get('ev') == 'auth_failed' or ev.get('ev') == 'log' and ev.get('auth_failed') is True:
        return C('OWN-OVPN-AUTH-FAILED')
    if ev.get('ev') == 'fatal':
        return C('OWN-OVPN-FATAL')
    if ev.get('ev') != 'state':
        return None
    if ev.get('state') == 'CONNECTED':
        return C('OWN-OVPN-CONNECTED') if ev.get('detail') == 'SUCCESS' else C('OWN-OVPN-TLS-ERROR')
    k = KIND_CODE.get(ev.get('kind'))
    return C(k) if k else None


def _cfg(cfg):
    out = dict(CFG)
    if isinstance(cfg, dict):
        for k, v in cfg.items():
            if k == 'stops':
                if isinstance(v, dict):
                    out[k] = S.conf(v)
            elif k in CFG and (k in LISTS and isinstance(v, list) and v and all(_int(x) and x > 0 for x in v)
                               or k not in LISTS and _int(v) and (v >= 1 or k in ZERO_OK and v == 0)):
                out[k] = v
    # a login pause never below 60 s (R13: a lost EEN keeps the old instance; X2: a quick retry extends the limit)
    out['auth_backoff'] = [max(x, 60) for x in out['auth_backoff']]
    return out


def _st(st):
    st = st if isinstance(st, dict) else {}
    fails = {h: n for h, n in (st.get('fails') or {}).items() if _int(n) and n > 0} \
        if isinstance(st.get('fails'), dict) else {}
    paused = {h: t for h, t in st['paused'].items() if _num(t)} if isinstance(st.get('paused'), dict) else {}
    recent = [r for r in (st.get('recent') or []) if isinstance(r, list) and len(r) == 2 and isinstance(r[0], str)
              and _num(r[1])] if isinstance(st.get('recent'), list) else []
    acc = st.get('account') if isinstance(st.get('account'), dict) else {}
    acc = {'n': acc['n'] if _int(acc.get('n')) and acc['n'] >= 0 else 0,
           'until': acc['until'] if _num(acc.get('until')) else None,
           'last': acc['last'] if _num(acc.get('last')) else None,
           'hosts': sorted(set(h for h in acc['hosts'] if isinstance(h, str)))
           if isinstance(acc.get('hosts'), list) else [],
           'acct': acc.get('acct') is True}
    att = [t for t in (st.get('att') or []) if _num(t)] if isinstance(st.get('att'), list) else []
    logins = [t for t in (st.get('logins') or []) if _num(t)] if isinstance(st.get('logins'), list) else []  # owner 25.11
    held = {h: t for h, t in st['held'].items() if _num(t)} if isinstance(st.get('held'), dict) else {}
    soft = {h: [r[0], r[1]] for h, r in st['soft'].items() if isinstance(r, list) and len(r) == 2 and _int(r[0])
            and r[0] > 0 and _num(r[1])} if isinstance(st.get('soft'), dict) else {}
    # lesson 11: an old state's 'excluded' list (the 3rd-refusal exclusion) is dropped - a refusal is a rate limit of the
    # account, never a fault of the host; 'fails'/'recent' are only read from old states and are no longer written
    out = {'fails': fails, 'paused': paused, 'excluded': [], 'recent': recent, 'account': acc, 'att': att,
           'held': held, 'soft': soft, 'logins': logins}
    # a12-82: 'last' = the last process start of the account (the anchor of login_gap, any outcome), 'unclean' = the last unclean end of
    # a session of the account (the anchor of unclean_pause); present only when known (the Lua twin keeps no nil keys).
    # a12-111 sessgap: 'closed' = the exit time of the account's last OpenVPN process (clean or killed; the anchor of session_gap) - RAM only
    for k in ('last', 'unclean', 'closed'):
        if _num(st.get(k)):
            out[k] = st[k]
    # a12-97 (critic CRITIC-96-A A-07): 'ltry' {host: t} = a start of a process to the host failed LOCALLY (no space, no fork, the binary
    # refused the launch): the host counts as tried (the walk goes on to the next one) without a hold or a failure record - not the
    # host's fault; RAM only (never in the flash walk memory); present only when known (the Lua twin keeps no empty tables in the state)
    lt = {h: t for h, t in st['ltry'].items() if isinstance(h, str) and _num(t)} if isinstance(st.get('ltry'), dict) else {}
    if lt:
        out['ltry'] = lt
    g = glcool_norm(st.get('glcool'))  # a12-97 (C1/C2): the hosts GL's OpenVPN client just left - RAM only, like ltry
    if g is not None:
        out['glcool'] = g
    lg = linger_norm(st.get('linger'))  # a12-103: a boot interrupted our own session - RAM only, like glcool
    if lg is not None:
        out['linger'] = lg
    return out


# a12-103 (stand -102 trans102 S1: the power went while the pair moved WG -> OpenVPN; after the boot the first login at h1 (uptime 123 s)
# was refused, VPN-OWN-111 why=auth, the account paused 300 s; the same case 8 min later logged in at once): the provider still held the
# session of our killed process (no exit notification at a power cut; with sessions_others = 2 the account is near its session limit).
# st['linger'] = {'at': the uptime of the boot the daemon found the flash mark «our OpenVPN session ran» (ov_main.linger_boot), 'used':
# the one retry is spent}: the FIRST refusal within the rule ovpn_session_linger s of that boot is that old session - no account pause,
# the same host again (ov_ovrun: Tunnel.again) under the normal login gap and the login pace (may_try); a second refusal = the pause.
def linger_norm(g):
    """-> {'at', 'used'} or None."""
    if not isinstance(g, dict) or not _num(g.get('at')):
        return None
    return {'at': g['at'], 'used': g.get('used') is True}


# a12-97 (C1/C2, the internal design notes §3; stand -95 07:11 and -96 11:26): the enable stops GL's own OpenVPN
# client and the provider keeps that session for a while (no exit notification arrives) - our first login 4 s later at the SAME host
# was refused (AUTH_FAILED), the account paused 300 s, VPN-OWN-126, 5 min without OpenVPN. st['glcool'] = {'at': the uptime of the GL
# client stop, 'hosts': the hosts it used, 'any': its host could not be read} (ov_main.gl_cool_write / _ovlogins_in):
#   C1  may_try: no login to such a host (any=True: to any host) before at + gl_cool_wait() - a wait of the account's own rule
#       ovpn_unclean_pause (the provider may still hold the old session; switched off or 0 = no wait), VPN-OWN-360;
#   C2  auth_failed: a refusal at such a host within GL_COOL_AUTH s of the stop is GL's session, not the password or the login rate - no
#       account pause, that host is held until the window ends (a soft record: tried in the walk), VPN-OWN-361.
GL_COOL = 180  # s: the provider's hold of an un-notified session (NordVPN pushes ping 60 / ping-restart 180)
GL_COOL_AUTH = 2 * GL_COOL


def glcool_norm(g):
    """-> {'at', 'hosts' (sorted, each once), 'any'} or None."""
    if not isinstance(g, dict) or not _num(g.get('at')):
        return None
    hosts = sorted(set(h for h in g['hosts'] if isinstance(h, str) and h)) if isinstance(g.get('hosts'), list) else []
    return {'at': g['at'], 'hosts': hosts, 'any': g.get('any') is True}


def gl_cool_wait(cfg=None):
    """C1: how long a login to a host GL's client just left waits after the GL stop: GL_COOL, never less than unclean_wait(); 0 when the
    rule ovpn_unclean_pause is off or 0 (the owner's switch)."""
    up = unclean_wait(cfg)
    return max(GL_COOL, up) if up > 0 else 0


def _glcool_host(s, host):
    g = s.get('glcool')
    return g if g is not None and (g['any'] or host in g['hosts']) else None


def _before(r, ep):
    """a12-83 R82-06: the soft record `r` of a host is older than the current failure episode `ep` of its member (None = no episode)."""
    return _num(ep) and r is not None and r[1] < ep


def tried(st, host, now=None, ep=None):
    """a12-73: a host the walk already tried - it failed not on the password (a soft record younger than the walk memory
    failed_memory, 30 min like a WireGuard server; any age without `now`) or its login was refused (the account row).
    a12-83 R82-06 (W1, the owner's golden rule): ep = the start of the member's current failure episode (ov_ctl walk_ep) - a failure of an
    EARLIER episode never makes a host «tried» in this one (it only orders it: ov_ovprof.candidates).
    a12-95 F95G-02 (Fable -95): inside an episode a host that failed after its start stays tried for the WHOLE episode (no failed_memory
    expiry: 15+ hosts x the 120-s login gap outlast the 30 min, the walk never ended and the other protocol never got its turn). The soft
    record is per server address (one IP = one host record), so «every distinct IP once»."""
    s = _st(st)
    r = s['soft'].get(host)
    if r is not None and not _before(r, ep) and (now is None or 0 <= now - r[1] < S.val('failed_memory')
                                                 or (_num(ep) and now >= r[1] >= ep)):
        return True
    lt = s.get('ltry', {}).get(host)  # a12-97 A-07: a local start error - tried in this episode alike, no hold
    if lt is not None and not (_num(ep) and lt < ep) and (now is None or 0 <= now - lt < S.val('failed_memory')
                                                          or (_num(ep) and now >= lt >= ep)):
        return True
    return host in s['account']['hosts']


def start_failed(st, host, now):
    """a12-97 (critic CRITIC-96-A A-07): the start of a process to `host` failed LOCALLY (ENOSPC, fork, the binary refused the launch -
    the tunnel backs off, VPN-OWN-120 / 167): the host is tried in this episode (the next start takes another one, the walk never sticks
    to the first untried host, review O1-02) but gets no soft hold and no failure record (it is not the host's fault; nothing for flash)."""
    s = _st(st)
    s.setdefault('ltry', {})[host] = now
    return s


def has_failed(st, host):
    """a12-95 (Fable, -96 restore): `host` has a failure record (its time may be <= 0 on this boot's clock after a restore from another
    boot - never judged by the sign of the time)."""
    return _st(st)['soft'].get(host) is not None


def failed_at(st, host):
    """a12-73: when `host` last failed not on the password (its soft record), 0 = never (the next round takes the longest failed first)."""
    r = _st(st)['soft'].get(host)
    return r[1] if r is not None else 0


def may_try(st, host, now, cfg=None, facts=None):
    """Before a start of a process to `host`: -> (True, None, None) or (False, code, retry_at|None).
    a12-73: every refusal is a rule of ov_stops (ovpn_auth_pause, ovpn_kill_pause, ovpn_soft_backoff, storm, session_budget); an
    UNTRIED host (tried() false) is never refused by a rule that could hold the walk (the golden rule; facts['ev'] gets the override
    record VPN-OWN-165), a switched-off rule never refuses (VPN-OWN-166)."""
    cfg = _cfg(cfg)
    s = _st(st)
    f = facts if isinstance(facts, dict) else {}
    ep = f.get('ep') if _num(f.get('ep')) else None  # a12-83 R82-06: the member's failure episode
    untried = not tried(s, host, now, ep)
    prev = _before(s['soft'].get(host), ep)  # its hold comes from an earlier episode: the walk of this one tries it once
    ev = f.get('ev') if isinstance(f.get('ev'), list) else None
    a = s['account']

    def held(rid, wait, fresh=untried):
        return not S.decide(rid, {'untried': fresh, 'wait': wait, 'ev': ev, 'extra': {'host': host}}, cfg)[0]
    # a12-111 (owner 30.11, BACKLOG-110 item 28): the provider's limit of simultaneous sessions of the ACCOUNT (Proton Free: 1) - a NEW
    # session (a member without a process) never makes more than the account may hold (a provider limit: never walked through, no rule
    # switches it off); a host change of a running member is break-before-make and adds none (facts acct_new False)
    mx = f.get('acct_max')
    if f.get('acct_new') is True and (f.get('acct_slot') is False or
                                      _int(mx) and mx > 0 and _int(f.get('acct_open')) and f['acct_open'] + 1 > mx):
        # a12-111 onesession: acct_slot False = the session plan gave the account's sessions to members of a higher rank (session_plan)
        return False, C('OWN-OVPN-ACCT-SESSIONS'), (math.floor(now / SESSIONS_RETRY) + 1) * SESSIONS_RETRY
    if a['until'] is not None and now < a['until'] and held('ovpn_auth_pause', a['until']):
        # the login pause is for the whole account (X2): one refusing host = VPN-OWN-111, more (or an old state) = 113
        one = len(a['hosts']) == 1 and not a['acct']
        return False, C('OWN-OVPN-AUTH-PAUSE' if one else 'OWN-OVPN-AUTH-ACCOUNT'), a['until']
    g = _glcool_host(s, host)
    if g is not None:  # a12-97 C1: the provider still holds GL's session at this host (exempt like may_login: a provider limit)
        gw = gl_cool_wait(cfg)
        if gw > 0 and 0 <= now - g['at'] < gw and \
                not S.decide('ovpn_unclean_pause', {'untried': False, 'wait': g['at'] + gw, 'ev': ev, 'extra': {'host': host}}, cfg)[0]:
            return False, C('OWN-OVPN-GL-SESSION'), g['at'] + gw
    if host in s['paused'] and now < s['paused'][host] and held('ovpn_kill_pause', s['paused'][host]):
        return False, C('OWN-OVPN-AUTH-PAUSE'), s['paused'][host]
    if f.get('testing') is True:
        # a12-110 (owner 30.11 ~16:30): every member of the pair is dead - the hosts are TESTED continuously at the account's pace; a host
        # that failed silently / by TLS in a total outage is no evidence against it (the path failed), so no soft hold / self-retry wait;
        # the account's rules below (the pause after a refusal, the kill pause, GL's session, the login pace and gap) still hold
        pass
    elif f.get('single') is True:
        # a12-82 (Fable -81 L1): the ONLY host of a member is never held for good - after a failure it is tried again after the calm
        # backoff ovpn_self_retry (n = the failures in a row of the soft record) instead of the 30-minute soft hold
        r = s['soft'].get(host)
        if r is not None:
            # a12-112 outage (owner 30.11): never longer than the hold of a failed host (ovpn_fail_hold, 180 s) - no 30-minute pause
            at = r[1] + min(S.next_wait('ovpn_self_retry', r[0], cfg, cfg['self_retry']), fail_hold(cfg))
            if now < at and not prev and held('ovpn_self_retry', at, False):
                return False, C('OWN-OVPN-HOST-PAUSE'), at
    elif host in s['held'] and now < s['held'][host] and not prev and held('ovpn_soft_backoff', s['held'][host], False):
        return False, C('OWN-OVPN-HOST-PAUSE'), s['held'][host]
    # owner 25.11: the login pace of the account (ovpn_login_pace, exempt from the golden rule: a refusal is the provider's)
    lg = sorted(t for t in s['logins'] if 0 <= now - t < cfg['login_window'])
    if cfg['login_pace'] > 0 and len(lg) >= cfg['login_pace'] and held('ovpn_login_pace', lg[len(lg) - cfg['login_pace']] + cfg['login_window']):
        return False, C('OWN-OVPN-LOGIN-PACE'), lg[len(lg) - cfg['login_pace']] + cfg['login_window']
    if f.get('testing') is True and not untried and cfg['login_pace'] > 0 and lg:
        # a12-110: the continuous test's LATER rounds are spread evenly over the pace (one login per login_window / login_pace s, 100 s by
        # default) - never a burst of six that leaves the next 8 minutes without any OpenVPN test
        at = lg[-1] + cfg['login_window'] / cfg['login_pace']
        if now < at and held('ovpn_login_pace', at, False):
            return False, C('OWN-OVPN-LOGIN-PACE'), at
    # a12-82: the gap / the unclean pause of the account; a12-98 X2: the external-death retry of THIS host is exempt from its own mark
    ok, code, at = may_login(s, now, cfg, {'ev': ev, 'ext_unclean': f.get('ext_unclean') if f.get('ext_host') == host else None})
    if not ok:
        return False, code, at
    if not untried and f.get('testing') is not True and cfg['later_gap'] > 0 and _num(s.get('last')):
        # a12-111 lateround (owner 01.12 ~07:00, after the -112 harness: a dead reserve's 180-s retries of 4 hosts used every pace slot and
        # the next real outage waited for the pace - 44 -> 410 s): a LATER round (the host was tried in this episode) outside the continuous
        # test logs in at most once per later_gap s after the account's last login. The untried walk and the test's spread are untouched
        at = s['last'] + cfg['later_gap']
        if now < at and not S.decide('ovpn_later_round', {'untried': False, 'wait': at, 'ev': ev, 'extra': {'host': host}}, cfg)[0]:
            return False, C('OWN-OVPN-HOST-PAUSE'), at
    att = [t for t in s['att'] if now - t < 60]
    ok, rid, wait = S.may_try({'untried': untried, 'now': now, 'ev': ev, 'extra': {'host': host},
                               'storm_until': min(att) + 60 if len(att) >= cfg['attempts_per_min'] else None,
                               'session_over': _num(f.get('sessions'))
                               and f['sessions'] + 1 > cfg['account_sessions'] - cfg['sessions_others']}, cfg)
    if not ok:
        return False, C(S.rule(rid)['code']), wait
    return True, None, None


def unclean_wait(cfg=None):
    """a12-82: how long new logins of the account wait after an unclean end: ovpn_unclean_pause, never shorter than the active login gap;
    0 = no pause (the value 0 or the rule switched off)."""
    cfg = _cfg(cfg)
    if cfg['unclean_pause'] <= 0 or not S.active('ovpn_unclean_pause', cfg):
        return 0
    return max(cfg['unclean_pause'], cfg['login_gap'] if S.active('ovpn_login_gap', cfg) else 0)


def may_login(st, now, cfg=None, facts=None):
    """a12-82 (owner 26.11, Fable -81 L4; stand 26.11: NordVPN refused the 4th login within 70 s): the timing rules of the ACCOUNT before
    any process start, whatever its cause -> (True, None, None) or (False, code, retry_at). login_gap (VPN-OWN-243): not before
    login_gap s after the last process start of the account ('last', any outcome); unclean_pause (VPN-OWN-244): not before unclean_wait()
    s after the last unclean end ('unclean'); a12-111 sessgap, session_gap (VPN-OWN-586): not before session_wait() s after the exit of the
    account's last OpenVPN process ('closed', clean or killed). All are exempt from the golden rule (a provider limit is never walked through).
    a12-98 (Nano core98 X2, owner 28.11 O-1): facts 'ext_unclean' = the unclean mark of an EXTERNAL death of a healthy carrier (the
    process was killed / crashed, the server did nothing): that very mark holds no login - the one immediate retry of the same host
    (ov_ovrun.Tunnel._ext_death); a later unclean end, the login gap and the pace still hold."""
    cfg = _cfg(cfg)
    s = _st(st)
    f = facts if isinstance(facts, dict) else {}
    ev = f.get('ev') if isinstance(f.get('ev'), list) else None
    xu = f.get('ext_unclean') if _num(f.get('ext_unclean')) else None

    def held(rid, wait):
        return not S.decide(rid, {'untried': False, 'wait': wait, 'ev': ev}, cfg)[0]
    gap = cfg['login_gap']
    if gap > 0 and 'last' in s and 0 <= now - s['last'] < gap and held('ovpn_login_gap', s['last'] + gap):
        return False, C('OWN-OVPN-LOGIN-GAP'), s['last'] + gap
    up = unclean_wait(cfg)
    if up > 0 and 'unclean' in s and 0 <= now - s['unclean'] < up and not (xu is not None and s['unclean'] == xu) \
            and held('ovpn_unclean_pause', s['unclean'] + up):
        return False, C('OWN-OVPN-UNCLEAN'), s['unclean'] + up
    sg = session_wait(cfg)
    if sg > 0 and 'closed' in s and now - s['closed'] < sg and s['closed'] - now < sg and held('ovpn_session_gap', s['closed'] + sg):
        # a12-111 sessgap (VPN-OWN-586): the exit of the last process may lie a moment AHEAD of `now` (the stop of a plan step waited for
        # the process after the tick's clock was read) - the wait then counts from that exit
        return False, C('OWN-OVPN-SESSION-GAP'), s['closed'] + sg
    return True, None, None


def session_wait(cfg=None):
    """a12-111 sessgap (owner 01.12): how long a new login of the account waits after the exit of its last OpenVPN process: ovpn_session_gap;
    0 = no wait (the value 0, the default, or the rule switched off)."""
    cfg = _cfg(cfg)
    return cfg['session_gap'] if cfg['session_gap'] > 0 and S.active('ovpn_session_gap', cfg) else 0


def session_end(st, t):
    """a12-111 sessgap (owner 01.12, stand 30.11-01.12: the new login 0.1-0.2 s after the close of the old session was refused about once
    per series, 20-40 s later never): an OpenVPN process of the account exited at `t` (a clean stop, SIGKILL, a process that died by itself,
    a refused login, an orphan) - the anchor of session_gap; the latest exit wins. RAM only (the daemon keeps it in <ram>, never on flash)."""
    s = _st(st)
    if _num(t) and ('closed' not in s or t > s['closed']):
        s['closed'] = t
    return s


def unclean_end(st, t):
    """a12-82: a session of the account ended uncleanly at `t` (SIGKILL, a dead tunnel, a process that died by itself, an orphan)."""
    s = _st(st)
    if _num(t) and ('unclean' not in s or t > s['unclean']):
        s['unclean'] = t
    return s


def unreached(st, t0):
    """a12-82 (Fable -81 L9 / L5): the attempt started at t0 never reached the provider's login (no answer of the host, or the WAN was
    down) - it leaves the login pace; it stays the anchor of the login gap ('last')."""
    s = _st(st)
    if t0 in s['logins']:
        s['logins'].remove(t0)
    return s


def login_keep(cfg=None):
    """Fable a1279 L5: how long a login is remembered: the pace's own window (settings ovpn.login_window), never less than 10 min."""
    return max(600, _cfg(cfg)['login_window'])


# a12-82 (the page «Настройки», section OpenVPN): the account's login values the owner sets - {page key: (settings.ovpn key, min, max)}.
# 0 = no gap / no pause (ZERO_OK); the pace needs at least 1 login; a refused-login pause is never below 60 s (_cfg)
PAGE = {'ovpn_login_gap': ('login_gap', 0, 900), 'ovpn_login_pace': ('login_pace', 1, 20),
        'ovpn_auth_pause': ('auth_backoff', 60, 1800), 'ovpn_unclean_pause': ('unclean_pause', 0, 900),
        # a12-112 outage (owner 30.11 ~18:50 «убрать 30-минутную паузу OpenVPN»): the hold of a failed host (the rule ovpn_soft_backoff)
        'ovpn_fail_hold': ('soft_backoff', 60, 1800),
        # a12-111 lateround (owner 01.12): a later round's login spacing (0 = off)
        'ovpn_later_round': ('later_gap', 0, 1800),
        # a12-111 sessgap (owner 01.12): the pause between the exit of the last session and the next login (0 = none, the default)
        'ovpn_session_gap': ('session_gap', 0, 120),
        # a12-111 onesession (owner 01.12 ~12:40): the simultaneous OpenVPN sessions of a new / unknown account (one account: op sessions)
        'ovpn_sessions_default': ('sessions_default', 1, 20)}


def cfg_now(cfg=None):
    """a94 B5: the whole config the module runs with (settings.ovpn over the defaults; ov_main.stops_now reads it)."""
    return _cfg(cfg)


def fail_hold(cfg=None):
    """a12-112 outage (owner 30.11 ~18:50: «убрать 30-минутную паузу OpenVPN; если за 10 минут можно 3 сервера проверить - каждые 3 минуты
    проверяем»): the longest hold of a failed OpenVPN host (the rule ovpn_soft_backoff = the page key ovpn_fail_hold, 180 s by default) -
    also the cap of the single host's calm retry ovpn_self_retry (no 30-minute OpenVPN pause anywhere)."""
    return max(_cfg(cfg)['soft_backoff'])


# a12-111 lanespare (stand -110 01.12 07:41: the spare v2 died, VPN-OWN-120, and the reason went with its RAM log at the power cut): the
# last words of an OpenVPN process that ended by itself go into the persistent journal (glog, VPN-OWN-585) - never a line that could carry
# a login, a password, a session token or a pushed option: such a line is dropped whole (counted in cut=)
EXIT_TAIL_LINES = 20
EXIT_TAIL_BYTES = 8192  # bytes read from the end of the process log
EXIT_SECRET = ('auth', 'pass', 'token', 'secret', 'user', 'cookie', 'crv1', 'challenge', 'push', 'sess', 'private', 'credential')
_TS_ISO = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2} ')
_TS_C = re.compile(r'[A-Z][a-z]{2} [A-Z][a-z]{2} [ 0-9][0-9] [0-9]{2}:[0-9]{2}:[0-9]{2} [0-9]{4} ')


def exit_tail(text, n=EXIT_TAIL_LINES):
    """a12-111 lanespare: the last `n` non-empty lines of an OpenVPN process log (its own timestamp cut off) -> {'lines': [the lines
    without any secret-like word], 'cut': how many of those n lines were dropped}. The journal line (ov_journal.line) makes each one safe
    and at most 96 characters. Lua twin: exit_tail."""
    rows = []
    for ln in (text if isinstance(text, str) else '').split('\n'):
        ln = ln.replace('\r', '').strip()
        m = _TS_ISO.match(ln) or _TS_C.match(ln)
        if m:
            ln = ln[m.end():].strip()
        if ln:
            rows.append(ln)
    rows = rows[-n:] if n > 0 else []
    out = [x for x in rows if not any(w in x.lower() for w in EXIT_SECRET)]
    return {'lines': out, 'cut': len(rows) - len(out)}


def page_view(cfg=None):
    """a12-82: the values the module runs with (settings.ovpn over the ov_stops defaults) under the page's keys; ovpn_auth_pause = the
    first step of the pause after a refused login (it grows by the rule's own steps up to 1800 s)."""
    c = _cfg(cfg)
    return {'ovpn_login_gap': c['login_gap'], 'ovpn_login_pace': c['login_pace'], 'ovpn_auth_pause': c['auth_backoff'][0],
            'ovpn_unclean_pause': c['unclean_pause'], 'ovpn_fail_hold': fail_hold(c), 'ovpn_later_round': c['later_gap'],
            'ovpn_session_gap': c['session_gap'],
            'ovpn_sessions_default': min(SESSIONS_MAX, c['sessions_default'])}


def page_set(ovpn, name, val):
    """a12-82: the page's `set:<name>` with the number val -> the new settings.ovpn dict (the other keys kept) or None (refused: not a
    page key or out of range). ovpn_auth_pause N -> auth_backoff [N, then the rule's default steps above N] (the pause still grows to 1800)."""
    if name not in PAGE or not _int(val):
        return None
    key, lo, hi = PAGE[name]
    if not lo <= val <= hi:
        return None
    out = dict(ovpn) if isinstance(ovpn, dict) else {}
    out[key] = [val] + [x for x in CFG['auth_backoff'] if x > val] if key == 'auth_backoff' else ([val] if key == 'soft_backoff' else val)
    return out


# a12-111 (owner 30.11, BACKLOG-110 item 28; the internal design notes, NORDVPN-PACE-EXPERIMENT.ru.md): the PROVIDER
# PROFILE of an OpenVPN account - the login pace (logins per window, the least gap between two logins), the simultaneous sessions the
# account may hold, whether the provider still serves OpenVPN. Every number carries its mark: 'measured' (src: provider, date, version,
# router), 'official' (the provider's own documentation) or 'none' (not measured).
# THE ONE TABLE of the per-provider numbers (owner 30.11 ~22:15: the OpenVPN timings are the owner's decision, made later). Until then
# pace / window / gap are None = the module's own settings and defaults (ovpn_login_pace 6 per 10 min, ovpn_login_gap 120 s - ov_stops)
# for EVERY provider; info_* are only shown on the page («замерено: …» / «предложение, ждёт решения владельца»). The owner's final numbers
# are a one-line change here (pace / window / gap of the provider; both twins). sessions = the provider's official limit of simultaneous
# sessions of one account - ENFORCED (a NEW session never makes more: Proton Free 1).
# a12-111 onesession (owner 01.12 ~11:00, the stand: a second persistent OpenVPN session of the same NordVPN account made AUTH_FAILED already on
# the 2nd login): NordVPN was ONE OpenVPN session per account. rc4 (owner 02.12 ~09:15: NordVPN allows 10 devices): NordVPN = 2 (mark
# 'owner'), an unknown provider 2 too (setting ovpn_sessions_default); Proton Free 1 / Plus 10. The owner lowers it to 1 or raises it (1..20)
# per account or module-wide. The executor enforces it module-wide (session_plan: the pair carrier, then the lane carriers, then the spares).
PROVIDERS = {
    'nordvpn': {'pace': None, 'window': None, 'gap': None, 'pace_mark': 'measured', 'info_pace': 5, 'info_window': 600, 'info_gap': 60,
                'info_src': 'NordVPN OpenVPN, 30.11.2026, -109, MT3000', 'sessions': 2, 'sessions_mark': 'owner', 'ovpn': True},
    'proton': {'pace': None, 'window': None, 'gap': None, 'pace_mark': 'none', 'info_pace': 3, 'info_window': 600, 'info_gap': None,
               'info_src': None, 'plans': {'free': 1, 'plus': 10}, 'sessions_mark': 'official', 'ovpn': True},
    'mullvad': {'pace': None, 'window': None, 'gap': None, 'pace_mark': 'none', 'info_pace': 3, 'info_window': 600, 'info_gap': None,
                'info_src': None, 'sessions': 5, 'sessions_mark': 'official', 'ovpn': False, 'ovpn_end': '15.01.2026'},
    'other': {'pace': None, 'window': None, 'gap': None, 'pace_mark': 'none', 'info_pace': 3, 'info_window': 600, 'info_gap': None,
              'info_src': None, 'sessions': 2, 'sessions_mark': 'none', 'ovpn': True},
}
PROVIDER_IDS = ('nordvpn', 'proton', 'mullvad', 'other')
PLANS = ('free', 'plus')
# the words a provider leaves in its server names / file names / CA subject (the CA is searched in its decoded DER bytes)
PROVIDER_MARKS = (('nordvpn', ('nordvpn', 'nordhold')), ('proton', ('protonvpn', 'proton')), ('mullvad', ('mullvad',)))
SESSIONS_MAX = 20  # a12-111 onesession (owner 01.12 ~12:40): the sessions of one account are configurable 1..20
SESSIONS_RETRY = 60  # s: a member at the account's session limit looks again at the next whole minute (VPN-OWN-583 said once per wait)
_B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'


def b64_text(text):
    """a12-111: the base64 lines of a PEM block -> the decoded bytes as latin-1 text ('' = nothing). Every character outside the alphabet is
    skipped (line ends, '='), a line that begins with '-' is the PEM armour (skipped whole); a broken tail gives the whole bytes it has -
    the same on both twins."""
    if not isinstance(text, str):
        return ''
    out, acc, bits = [], 0, 0
    for line in text.split('\n'):
        if line.lstrip(' \t\r').startswith('-'):
            continue
        for ch in line:
            v = _B64.find(ch) if ch else -1
            if v < 0:
                continue
            acc, bits = (acc * 64 + v) % 16777216, bits + 6
            if bits >= 8:
                bits -= 8
                out.append(chr((acc // (2 ** bits)) % 256))
    return ''.join(out)


def _lower(v):
    """ASCII letters only (the Lua twin's %u): the provider words are ASCII."""
    return ''.join(chr(ord(c) + 32) if 'A' <= c <= 'Z' else c for c in v)


def provider_detect(names, ca=None):
    """a12-111: the provider of an OpenVPN profile from its file name, its server names (remote / verify-x509-name) and its CA (the words of
    its subject in the decoded certificate) -> (provider id, plan | None). Proton: plan 'free' when a name says FREE (CH-FREE#1,
    proton-ch-free-1.udp.ovpn). Nothing known = 'other'."""
    low = [_lower(n) for n in (names or []) if isinstance(n, str)]
    der = _lower(b64_text(ca)) if isinstance(ca, str) else ''
    pid = next((p for p, words in PROVIDER_MARKS if any(w in n for n in low for w in words)), None)
    if pid is None and der:
        pid = next((p for p, words in PROVIDER_MARKS if any(w in der for w in words)), None)
    pid = pid or 'other'
    plan = 'free' if pid == 'proton' and any('free' in n for n in low) else None
    return pid, plan


def provider_of_entry(e, ca=None):
    """a12-111: the provider of an OpenVPN entry of the copy -> {'id', 'plan', 'by': 'user' | 'file' | 'auto'}: the owner's choice on the page
    (entry 'provider'), the detection made when the .ovpn was uploaded (entry 'provider_auto'), else detected now from the names of its
    hosts and its CA (ca: the certificate text of the secrets; a GL import: NordVPN names its servers de1043.nordvpn.com)."""
    e = e if isinstance(e, dict) else {}
    for k, by in (('provider', 'user'), ('provider_auto', 'file')):
        p = e.get(k)
        if isinstance(p, dict) and p.get('id') in PROVIDER_IDS:
            return {'id': p['id'], 'plan': p.get('plan') if p.get('plan') in PLANS else None, 'by': by}
    names = []
    for s in [y for k in ('servers', 'out') if isinstance(e.get(k), list) for y in e[k]]:
        if isinstance(s, dict):
            names += [s[k] for k in ('host_name', 'x509', 'name', 'label') if isinstance(s.get(k), str)]
    pid, plan = provider_detect(names, ca)
    return {'id': pid, 'plan': plan, 'by': 'auto'}


def limits(prov):
    """a12-111: the provider profile {'id', 'plan', 'by'} -> the account's limits {'provider', 'plan', 'by', 'pace', 'window', 'gap' (None =
    the module's settings), 'pace_mark', 'info_pace', 'info_window', 'info_gap', 'info_src', 'decided' (the table gives a pace of its own),
    'sessions', 'sessions_mark', 'plan_known', 'ovpn', 'ovpn_end'}. Proton: the sessions of its plan (Free 1, Plus 10); a plan not known yet
    counts as Free (one session - a second one would be refused)."""
    prov = prov if isinstance(prov, dict) else {}
    pid = prov.get('id') if prov.get('id') in PROVIDER_IDS else 'other'
    p = PROVIDERS[pid]
    plan = prov.get('plan') if prov.get('plan') in PLANS and 'plans' in p else None
    sess = p['plans'][plan or 'free'] if 'plans' in p else p['sessions']
    return {'provider': pid, 'plan': plan, 'by': prov.get('by') if prov.get('by') in ('user', 'file', 'auto') else 'auto',
            'pace': p['pace'], 'window': p['window'], 'gap': p['gap'], 'pace_mark': p['pace_mark'], 'info_pace': p['info_pace'],
            'info_window': p['info_window'], 'info_gap': p['info_gap'], 'info_src': p['info_src'], 'decided': p['pace'] is not None,
            'sessions': sess, 'sessions_mark': p['sessions_mark'], 'plan_known': plan is not None or 'plans' not in p,
            'ovpn': p['ovpn'], 'ovpn_end': p.get('ovpn_end')}


def account_cfg(cfg, lim):
    """a12-111: the executor's config of ONE account: the module's settings (settings.ovpn as written + stops) and, for every login value the
    owner did not set himself, the provider table's own value when it has one (login_pace / login_window; the gap never below the provider's
    least gap); a None of the table = the module's setting. -> dict for _cfg (an owner's value always wins)."""
    out = dict(cfg) if isinstance(cfg, dict) else {}
    lim = lim if isinstance(lim, dict) else limits(None)
    if 'login_pace' not in out and _int(lim.get('pace')):
        out['login_pace'] = lim['pace']
    if 'login_window' not in out and _int(lim.get('window')):
        out['login_window'] = lim['window']
    if 'login_gap' not in out and _int(lim.get('gap')) and lim['gap'] > CFG['login_gap']:
        out['login_gap'] = lim['gap']
    return out


# a12-111 onesession: the ranks of the OpenVPN members for the account's sessions (lower = first): the pair's carrier, a lane's carrier, a
# spare of the pair, a spare of a lane
RANK_PAIR, RANK_LANE, RANK_PAIR_SPARE, RANK_LANE_SPARE = 0, 1, 2, 3


def session_plan(rows):
    """a12-111 onesession (owner 01.12): who may HOLD or OPEN an OpenVPN session. rows = [{'tid', 'key' (the account: its login),
    'max' (the provider's sessions of one account; None / 0 = no limit), 'rank' (RANK_*), 'holds' (has a process now)}] -> {tid: True |
    False}. Per account the best rank first (a member that holds its session before one that would open a new one, then the member id), at
    most max of them; the others stay down (a spare's liveness then comes from the probe without a login). Lua twin: M.session_plan."""
    out, used = {}, {}
    rs = [r for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict) and isinstance(r.get('tid'), str)]
    for r in sorted(rs, key=lambda r: (r.get('rank') if _int(r.get('rank')) else 9, 0 if r.get('holds') is True else 1, r['tid'])):
        k, mx = r.get('key') if isinstance(r.get('key'), str) else '', r.get('max')
        if _int(mx) and mx > 0 and used.get(k, 0) >= mx:
            out[r['tid']] = False
        else:
            out[r['tid']] = True
            used[k] = used.get(k, 0) + 1
    return out


def account_sessions(e, ca=None, cfg=None):
    """a12-111 onesession (owner 01.12 ~12:40, configurable): the simultaneous OpenVPN sessions of the account of entry e -> (n 1..SESSIONS_MAX,
    by): 'account' = the owner's value of this account (entry 'sessions_max', the page «Одновременных сессий OpenVPN»), 'settings' = an
    unknown provider takes the module's ovpn_sessions_default (2), 'provider' = the provider table (NordVPN 2, Proton Free 1 / Plus 10)."""
    v = e.get('sessions_max') if isinstance(e, dict) else None
    if _int(v) and 1 <= v <= SESSIONS_MAX:
        return int(v), 'account'
    prov = provider_of_entry(e, ca)
    if prov['id'] == 'other':
        return max(1, min(SESSIONS_MAX, _cfg(cfg)['sessions_default'])), 'settings'
    n = limits(prov)['sessions']
    return (max(1, min(SESSIONS_MAX, n)) if _int(n) else 1), 'provider'


def provider_view(e, cfg=None, ca=None):
    """a12-111: what the page shows of an account (no secret): its limits and the pace the executor really uses with the module's settings;
    onesession: 'sessions' = the value the executor enforces, 'sessions_by' where it comes from, 'sessions_own' = the owner's value."""
    lim = limits(provider_of_entry(e, ca))
    c = _cfg(account_cfg(cfg, lim))
    own = isinstance(cfg, dict) and any(k in cfg for k in ('login_pace', 'login_window'))
    n, by = account_sessions(e, ca, cfg)
    v = e.get('sessions_max') if isinstance(e, dict) else None
    return dict(lim, pace_now=c['login_pace'], window_now=c['login_window'], gap_now=c['login_gap'],
                pace_by='provider' if lim['decided'] and not own else 'settings', sessions=n, sessions_by=by,
                sessions_own=int(v) if by == 'account' else None, sessions_max=SESSIONS_MAX)


def started(st, now, cfg=None):
    """A process start was spent (counts for the storm guard)."""
    s = _st(st)
    s['att'] = [t for t in s['att'] if now - t < 60] + [now]
    s['logins'] = [t for t in s['logins'] if 0 <= now - t < login_keep(cfg)] + [now]  # owner 25.11: the login pace window
    s['last'] = now  # a12-82: the anchor of the login gap (every start, whatever it reaches)
    return s


def unstarted(st, now):
    """Nano X2 (25.11): the process of started(st, now) was never spawned (no fork / no binary) - it is no login of the account. The
    storm guard keeps the attempt. a12-82: nor is it the anchor of the login gap (the previous login is again)."""
    s = _st(st)
    if now in s['logins']:
        s['logins'].remove(now)
    if s.get('last') == now:
        if s['logins']:
            s['last'] = max(s['logins'])
        else:
            s.pop('last')
    return s


# F79-6: the flash copies of the account's logins (ovpn-logins.json) and login pauses (ovpn-acct.json). Every time in them is the module
# clock = UPTIME (ctx.clock()), so a file names the boot it was written in and the uptime of the write ('boot', 't'). In another boot the
# only fact without a trusted wall clock is: at least `now` (the uptime) seconds passed since the write - the saved times move by -t (the
# write becomes the moment of the boot). An age is then never overstated (no burst over the pace), a wait is never longer than what was
# left at the write (a login <= 600 s, a pause <= its own step); the wall clock is not used at all.
def _base(saved, boot, now):
    t = saved['t']
    return 0 if saved.get('boot') == boot and 0 <= t <= now else t


def logins_file(logins, boot, now, marks=None):
    """a12-82: marks = {'last', 'unclean'} of the account (the anchors of the login gap and the unclean pause) go into the same file."""
    out = {'boot': boot, 't': now, 'logins': list(logins)}
    for k in ('last', 'unclean'):
        if isinstance(marks, dict) and _num(marks.get(k)):
            out[k] = marks[k]
    return out


def marks_load(saved, boot, now, keep=1800):
    """a12-82: -> {'last', 'unclean'} of a logins file on this boot's clock (the same move as logins_load: in another boot the write is
    the moment of the boot, so a wait is never longer than what was left at the write); older than `keep` s = forgotten."""
    out = {}
    if isinstance(saved, dict) and _num(saved.get('t')):
        base = _base(saved, boot, now)
        for k in ('last', 'unclean'):
            x = saved.get(k)
            if _num(x):
                x = min(x, saved['t']) - base
                if 0 <= now - x < keep:
                    out[k] = x
    return out


def logins_load(saved, boot, now, keep=600):
    """-> (the account's logins of the last `keep` s on this boot's clock, True = the file is of this boot)."""
    if isinstance(saved, dict) and _num(saved.get('t')):
        t, lg = saved['t'], saved.get('logins') if isinstance(saved.get('logins'), list) else []
        base = _base(saved, boot, now)
        xs = [min(x, t) - base for x in lg if _num(x)]
        same = base == 0
    else:  # the list of -79: the clock of an unknown boot; a time ahead of the uptime is of an earlier boot (age >= the uptime)
        xs = [x if x <= now else 0 for x in (saved if isinstance(saved, list) else []) if _num(x)]
        same = False
    return sorted(x for x in xs if 0 <= now - x < keep), same


def account_row(st):
    """The account row of a state, normalised (a fresh copy)."""
    return _st(st)['account']


def accounts_file(rows, boot, now):
    return {'boot': boot, 't': now, 'accounts': rows}


def accounts_load(saved, boot, now, cfg=None):
    """-> ({name: live account row on this boot's clock}, True = the file is of this boot)."""
    if not isinstance(saved, dict):
        return {}, False
    new = _num(saved.get('t')) and isinstance(saved.get('accounts'), dict)
    base = _base(saved, boot, now) if new else 0
    cap = max(_cfg(cfg)['auth_backoff'])
    out = {}
    for name, row in (saved['accounts'] if new else saved).items():
        a = account_row({'account': row})
        if a['until'] is None:
            continue
        length = min(cap, a['until'] - a['last']) if a['last'] is not None and a['until'] > a['last'] else cap
        a['until'] = min(a['until'] - base, now + length)  # never longer than the pause itself, whatever the file says
        if a['last'] is not None:
            a['last'] = min(a['last'] - base, now)
        if a['until'] > now:
            out[name] = a
    return out, bool(new and base == 0)


def auth_failed(st, host, now, cfg=None, facts=None):
    """AUTH_FAILED of `host` (auth-retry none + management-hold: the process exits, nothing retries by itself)
    -> (st, {'code', 'retry_at', 'host', 'penalised': False, 'n'}).
    Lesson 11 (stand X2): a refusal is a rate limit of the account - NEW logins of every host wait auth_backoff[n-1] s
    after this (the last) refusal; n = refusals in the row (forgotten auth_window s after the previous refusal or on a
    CONNECTED). Two different hosts in the row (or the account at its session limit) -> VPN-OWN-113 «вход ограничен
    аккаунтом или частотой входов»; one host -> VPN-OWN-111. No host is paused, counted against or excluded."""
    cfg = _cfg(cfg)
    s = _st(st)
    g = _glcool_host(s, host)
    if g is not None and 0 <= now - g['at'] < GL_COOL_AUTH:
        # a12-97 C2: GL's own session at this host (its client stopped g['at']) - not the password, not the login rate: the account is
        # not paused; the host is held until the window ends (never the 30-min soft hold: the host is not at fault) and counts as tried
        # (a soft record: the walk takes the next host at once)
        prev = s['soft'].get(host)
        n = prev[0] + 1 if prev and now - prev[1] < cfg['soft_window'] else 1
        s['soft'][host] = [n, now]
        s['held'][host] = max(s['held'].get(host, 0), g['at'] + GL_COOL_AUTH)
        return s, {'code': C('OWN-OVPN-GL-SESSION-AUTH'), 'retry_at': s['held'][host], 'host': host, 'penalised': False,
                   'n': n, 'gl_session': True}
    lg = s.get('linger')
    if lg is not None and not lg['used'] and cfg['linger'] > 0 and 0 <= now - lg['at'] < cfg['linger']:
        # a12-103: the old session of our own process killed by the power cut - one retry of the same host after the login gap
        s['linger'] = {'at': lg['at'], 'used': True}
        back = (s['last'] if 'last' in s and s['last'] <= now else now) + cfg['login_gap']
        return s, {'code': C('OWN-OVPN-SESSION-LINGER'), 'retry_at': back, 'host': host, 'penalised': False, 'n': 0, 'linger': True}
    a = s['account']
    if a['last'] is None or now - a['last'] >= cfg['auth_window']:
        a = {'n': 0, 'hosts': [], 'acct': False}
    f = facts if isinstance(facts, dict) else {}
    # a12-80: the pause is one for the account - a login already under way when the last refusal came is no new try (no longer step)
    n = a['n'] if a['n'] > 0 and _num(f.get('t0')) and f['t0'] < a['last'] else a['n'] + 1
    hosts = sorted(set(a['hosts']) | {host})
    until = now + S.next_wait('ovpn_auth_pause', n, cfg, cfg['auth_backoff'])  # a12-73: the rule ovpn_auth_pause
    at_limit = _num(f.get('sessions')) and f['sessions'] >= cfg['account_sessions'] - cfg['sessions_others']
    acct = bool(a['acct'] or len(hosts) >= cfg['auth_account_hosts'] or at_limit)
    s['account'] = {'n': n, 'until': until, 'last': now, 'hosts': hosts, 'acct': acct}
    s['fails'] = {}  # old states only (the 3rd-refusal exclusion is gone)
    s['recent'] = []
    code = C('OWN-OVPN-AUTH-ACCOUNT' if acct else 'OWN-OVPN-AUTH-PAUSE')
    return s, {'code': code, 'retry_at': until, 'host': host, 'penalised': False, 'n': n}


def soft_failed(st, host, now, cfg=None, facts=None):
    """A NON-password failure of `host` (TLS error, silence/server_poll, the probe through ovoN failed): the host is held
    soft_backoff[n-1] s (default [180] = 180 s, owner 30.11; n = repeats within soft_window), so 'all hosts silent' never loops at the storm
    limit. facts {'wan_up': False}: the WAN itself is down - nothing is counted, nobody is held.
    -> (st, {'code': VPN-OWN-127|None, 'retry_at', 'host', 'n', 'wan_down'?})."""
    cfg = _cfg(cfg)
    s = _st(st)
    f = facts if isinstance(facts, dict) else {}
    if f.get('wan_up') is False:
        return s, {'code': None, 'retry_at': None, 'host': host, 'n': 0, 'wan_down': True}
    prev = s['soft'].get(host)
    n = prev[0] + 1 if prev and now - prev[1] < cfg['soft_window'] else 1
    until = now + S.next_wait('ovpn_soft_backoff', n, cfg, cfg['soft_backoff'])  # a12-73: the rule ovpn_soft_backoff
    s['soft'][host] = [n, now]
    s['held'][host] = max(s['held'].get(host, 0), until)
    return s, {'code': C('OWN-OVPN-HOST-PAUSE'), 'retry_at': s['held'][host], 'host': host, 'n': n}


def wan_restored(st, since=None):
    """The WAN came back after an outage: a host that went silent around it is not guilty - its soft record and hold end.
    a12-96 (review O1-01): since = the WAN-down verdict minus WAN_GRACE (on the same clock as the records): only the records made since
    then are forgiven - the walk memory of the episode before the outage (and the one restored from flash) stays, so a WAN blip or a
    boot before the WAN never restarts the OpenVPN walk from zero. since None = every record (the old rule, no verdict time known)."""
    s = _st(st)
    if not _num(since):
        s['held'] = {}
        s['soft'] = {}
        return s
    for h in sorted(s['soft']):
        if s['soft'][h][1] >= since:
            s['soft'].pop(h)
            s['held'].pop(h, None)
    return s


def connected(st, host):
    """CONNECTED (+ the module's own probe): the login works - the failure row of the host and the account suspicion end.
    An excluded host stays excluded until the user changes the credentials (clear_excluded)."""
    s = _st(st)
    s['fails'].pop(host, None)
    s['paused'].pop(host, None)
    s['held'].pop(host, None)
    s['soft'].pop(host, None)
    s['recent'] = []
    s['account'] = {'n': 0, 'until': None}
    return s


def clear_excluded(st):
    """The user saved new credentials: every exclusion by AUTH_FAILED is forgotten."""
    s = _st(st)
    s['excluded'] = []
    s['fails'] = {}
    s['paused'] = {}
    s['recent'] = []
    s['account'] = {'n': 0, 'until': None}
    return s


def stop_steps(pid, cfg=None):
    """O1/R13: the only stop. SIGTERM through the socket (the kill -TERM fallback when the socket is gone), wait for
    EXITING and the process end up to 3 s, SIGKILL only after that."""
    cfg = _cfg(cfg)
    p = str(pid) if _int(pid) and pid > 1 else None
    steps = [{'kind': 'mgmt', 'line': 'signal SIGTERM', 'fallback': ['kill', '-TERM', p] if p else None},
             {'kind': 'wait', 'for': 'exit', 'seconds': cfg['stop_wait']}]
    if p:
        steps.append({'kind': 'kill', 'argv': ['kill', '-KILL', p], 'only_if': 'alive'})
    return steps


def stop_result(host, saw_exiting, exited, waited, st=None, now=None, cfg=None):
    """-> (st, code|None). A process that needed SIGKILL may leave the server instance without EEN: the host pauses
    >= 60 s before a new session to it (VPN-OWN-117)."""
    cfg = _cfg(cfg)
    s = _st(st)
    if exited and _num(waited) and waited <= cfg['stop_wait']:
        return s, None
    if _num(now) and S.active('ovpn_kill_pause', cfg):  # a12-73: the rule ovpn_kill_pause
        s['paused'][host] = max(s['paused'].get(host, 0), now + cfg['kill_pause'])
    return s, C('OWN-OVPN-STOP-KILL')


def bytes_track(h, now, ev, tick=1):
    """O8: passive liveness of an OpenVPN tunnel by `>BYTECOUNT` (like the WG rx). h = {'rx', 'tx', 't', 'txt'}.
    -> (h, info {'alive', 'txnorx', 'reset', 'code'})."""
    h = h if isinstance(h, dict) else {}
    old = {k: (h.get(k) if _num(h.get(k)) else None) for k in ('rx', 'tx', 't', 'txt')}
    rx = ev.get('rx') if isinstance(ev, dict) and _int(ev.get('rx')) else None
    tx = ev.get('tx') if isinstance(ev, dict) and _int(ev.get('tx')) else None
    late = old['t'] is not None and (now - old['t'] >= LATE or now < old['t'])
    reset = late or rx is None or tx is None or old['rx'] is None or old['tx'] is None or rx < old['rx'] \
        or tx < old['tx']
    alive = not reset and rx > old['rx']
    txt = None if reset or alive else old['txt']
    if not reset and not alive and tx > old['tx'] and txt is None:
        txt = now - tick
    txnorx = (now - txt) if txt is not None else None
    code = None
    if late:
        code = C('OWN-TICK-LATE')
    elif txnorx is not None and txnorx >= TXNORX:
        code = C('OWN-OVPN-TX-NO-RX')
    return {'rx': rx, 'tx': tx, 't': now, 'txt': txt}, {'alive': alive, 'txnorx': txnorx, 'reset': reset, 'code': code}


def session(host, port):
    """A new management session of one process (the caller sends boot_lines() right after it connects)."""
    return {'host': host, 'port': port, 'phase': 'boot', 'holds': 0, 'asked': 0, 'answered_since_up': False,
            'auth_failed': False, 'stopping': False}


def session_step(sess, ev, now):
    """One parsed management event -> (sess, actions, verdict|None). Actions: {'do': 'auth'} (answer with auth_reply),
    {'do': 'stop'} (stop_steps). The module, never the process, decides on a retry: the first HOLD is the start hold
    (released by boot_lines), every later HOLD = «the attempt is over, decide»; a second password request without a
    CONNECTED in between is a retry by the process itself -> stopped (the AUTH storm of GL ovpnclient).
    One verdict per attempt end ('decide': True); the AUTH policy (auth_failed) is applied only for the verdict with
    'auth': True (the first refusal line), never again for the EXITING that follows."""
    s = dict(sess) if isinstance(sess, dict) else session(None, None)
    acts, verdict = [], None
    e = ev if isinstance(ev, dict) else {}
    kind = e.get('ev')
    if kind == 'hold':
        s['holds'] += 1
        if s['holds'] > 1 and not s['stopping'] and s['phase'] not in ('down', 'exited'):
            s['phase'] = 'down'
            verdict = {'code': C('OWN-OVPN-AUTH-FAILED') if s['auth_failed'] else C('OWN-OVPN-TLS-ERROR'),
                       'decide': True}
    elif kind == 'need_auth':
        s['asked'] += 1
        if s['stopping']:
            pass  # a stop is already running: never answer, nothing new to decide
        elif s['answered_since_up']:
            acts.append({'do': 'stop'})
            s['stopping'] = True
            verdict = {'code': C('OWN-ATTEMPT-STORM'), 'decide': True}
        else:
            acts.append({'do': 'auth'})
            s['answered_since_up'] = True
            s['phase'] = 'auth'
    elif kind == 'state' and e.get('state') == 'CONNECTED':
        code = event_code(e)
        if code == C('OWN-OVPN-CONNECTED'):
            s['phase'] = 'up'
            s['answered_since_up'] = False
            verdict = {'code': code, 'remote': e.get('remote'), 'rport': e.get('rport'),
                       'mismatch': e.get('remote') != s['host'] or e.get('rport') != s['port']}
            if verdict['mismatch']:
                acts.append({'do': 'stop'})  # R25: the process reached another server than the module asked for
                s['stopping'] = True
        else:
            s['phase'] = 'down'
            verdict = {'code': code, 'decide': True}
    elif kind == 'state' and e.get('state') in ('RECONNECTING', 'EXITING'):
        ended = s['phase'] in ('down', 'exited')  # the end of this attempt was already judged
        s['phase'] = 'exited' if e['state'] == 'EXITING' else 'down'
        if ended:
            pass
        elif s['auth_failed']:
            verdict = {'code': C('OWN-OVPN-AUTH-FAILED'), 'decide': True}
        elif not s['stopping']:
            code = C('OWN-OVPN-PUSH-LAN') if s.get('kind') == 'pushlan' else event_code(e)  # a12-97 SEC-02
            # an exit we did not ask for, without a known kind, is still a failure the module must judge
            verdict = {'code': code or C('OWN-OVPN-FATAL'), 'decide': True}
    elif kind in ('auth_failed', 'log') and event_code(e) == C('OWN-OVPN-AUTH-FAILED'):
        first = not s['auth_failed']
        s['auth_failed'] = True
        late = e.get('session_limit') is True and not first and s.get('session_limit') is not True
        if e.get('session_limit') is True:
            s['session_limit'] = True  # a12-111 (c)
        if first:
            verdict = {'code': C('OWN-OVPN-AUTH-FAILED'), 'auth': True}
            if s.get('session_limit') is True:
                verdict['session_limit'] = True
        elif late:  # Nano X2: the reason (LOG) came after the PASSWORD refusal - a note verdict (no auth / decide: never judged twice)
            verdict = {'code': C('OWN-OVPN-AUTH-FAILED'), 'session_limit': True}
    elif kind == 'log' and PUSH_REJECTED in (e.get('text') or ''):
        s['kind'] = 'pushlan'  # a12-97 SEC-02: openvpn rejected a pushed tunnel address inside a router network; the restart follows
    elif kind == 'fatal':
        s['phase'] = 'exited'
        verdict = {'code': C('OWN-OVPN-FATAL'), 'decide': True}
    return s, acts, verdict


REACHED_STATES = ('AUTH', 'GET_CONFIG', 'ASSIGN_IP', 'ADD_ROUTES', 'CONNECTED')


def reached(ev):
    """a12-82 (Fable -81 L9): a management event that proves the HOST answered (the TLS handshake began: state AUTH and later, or a
    refusal of the login) - only such an attempt is a login of the account for the pace. The password request itself proves nothing:
    openvpn may ask for it before it sends anything to the host."""
    if not isinstance(ev, dict):
        return False
    if ev.get('ev') == 'state':
        return ev.get('state') in REACHED_STATES
    return event_code(ev) == C('OWN-OVPN-AUTH-FAILED')


def stopping(sess):
    """The module itself starts a stop (stop_steps): the EXITING that follows is not a failure."""
    s = dict(sess) if isinstance(sess, dict) else session(None, None)
    s['stopping'] = True
    return s
