# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-73: OpenVPN WITHOUT the management interface - pure functions, no I/O.
Lua twin: lua/ov_ovnm.lua (tests/test_ov_n73.py replays the same inputs on both twins).

Stand -72e (24.11 15:58): GL 4.11 ships openvpn 2.6.12 built without the management interface (`Options error: Unrecognized
option or missing or extra parameter(s) in [CMD-LINE]:1: management`). Every start of the management design failed, the Lua
executor waited 5 s for a pid file that never came (x3 members = the tick blocked 15 s, every WG step 51-76 s).
- caps: ONE probe per boot (and at every import): `openvpn --management <path> unix --version` - the option is parsed before
  `--version` prints and exits, so a build without management answers «Options error ... management» and a build with it
  prints its version; nothing starts, no socket is made. Then the FULL argv of the chosen launch mode + `--version`: an
  option the binary rejects (an old openvpn without --data-ciphers, ...) = it cannot run at all (VPN-OWN-167).
- launch without management = like GL itself: `--auth-user-pass <run dir>/auth` (0600 file in the 0700 RAM run dir, removed
  with the run dir when the process stops and on module exit; never in an argv or a log), control by the pid (SIGTERM, wait
  <= 3 s, SIGKILL), the state from the process log (stdout of the process = <run dir>/out.log), the liveness from the ovoN
  counters (/sys/class/net/<dev>/statistics) + the module's own probe - exactly the O8 data silence of the management design.
- the same argv as the management design otherwise (ov_ovpn.argv): one remote, nobind, auth-retry none, pull-filter, ping 10 /
  ping-restart 60 insurance, verify-x509-name of the server, writepid (the sweep finds our processes by it)."""
import ov_codes
import ov_ovpn as O

C = ov_codes.code
# the management probe: a path in a directory that never exists (the option is only parsed, nothing is created)
PROBE_SOCK = '/var/run/homensai-ov/no-such-dir/probe.sock'
MGMT_ONLY = ('--management-hold', '--management-query-passwords')
LOG_MAX = 65536  # bytes of new process log read per look (the rest waits for the next look)
LINE_MAX = 400
# a12-73: repeated start failures of a tunnel (the process could not be started / died without a TLS or login answer) back off
# 5 -> 10 -> 20 -> 40 -> 80 -> 120 s, so a broken OpenVPN never costs the tick a start per second
BACKOFF = [5, 10, 20, 40, 80, 120]


def caps_probe_argv():
    return ['openvpn', '--management', PROBE_SOCK, 'unix', '--version']


def version_of(text):
    """'OpenVPN 2.6.12 aarch64...' -> '2.6.12' | None (digits and dots right after 'OpenVPN ')."""
    i = text.find('OpenVPN ')
    while i >= 0:
        j = i + 8
        k = j
        while k < len(text) and (text[k] == '.' or '0' <= text[k] <= '9'):
            k += 1
        v = text[j:k]
        if k > j and '0' <= v[0] <= '9' and '.' in v:
            return v
        i = text.find('OpenVPN ', i + 1)
    return None


def option_of(text):
    """The option an `Options error` names ('[CMD-LINE]:1: management (2.6.12)' -> 'management'), '' when not readable."""
    i = text.find('[CMD-LINE]:')
    if i < 0:
        return ''
    j = i + 11
    while j < len(text) and '0' <= text[j] <= '9':
        j += 1
    if text[j:j + 2] != ': ':
        return ''
    j += 2
    k = j
    while k < len(text) and (text[k] == '-' or 'a' <= text[k] <= 'z' or 'A' <= text[k] <= 'Z' or '0' <= text[k] <= '9'):
        k += 1
    return text[j:k][:40]


def caps_of(rc, out):
    """The answer of caps_probe_argv() -> {'mgmt': bool, 'run': bool, 'why': str, 'version': str|None}.
    'run' False = no openvpn answered at all (missing binary); the options of the launch are checked by run_check."""
    text = out if isinstance(out, str) else ''
    ver = version_of(text)
    if 'Options error' in text:
        return {'mgmt': False, 'run': True, 'why': 'no-management', 'version': ver}
    if ver is not None and rc == 0:
        return {'mgmt': True, 'run': True, 'why': 'management', 'version': ver}
    return {'mgmt': False, 'run': False, 'why': 'missing' if rc == 127 or not text.strip() else 'no-answer',
            'version': ver}


def run_check(rc, out):
    """The answer of `<launch argv> --version` -> (True, None) or (False, why): every option of the launch is accepted."""
    text = out if isinstance(out, str) else ''
    if 'Options error' in text:
        o = option_of(text)
        return False, 'options:' + o if o else 'options'
    if version_of(text) is not None and rc == 0:
        return True, None
    return False, 'missing' if rc == 127 or not text.strip() else 'no-answer'


def probe_spec():
    """A spec with every option a GL profile can give a process (the run check parses them, nothing connects)."""
    return {'dev': 'ovo99', 'host': '192.0.2.1', 'port': 1194, 'proto': 'udp', 'ca': '/dev/null', 'tls_auth': '/dev/null',
            'key_direction': 1, 'cipher': 'AES-256-CBC', 'auth': 'SHA512', 'comp_lzo': 'no', 'mtu': 1420,
            'x509': 'CN=probe', 'x509_type': 'name'}


def argv(spec, run_dir):
    """The launch WITHOUT management -> (argv, None) or (None, {'code': VPN-OWN-118, 'reason'}): ov_ovpn.argv without the
    management options, the login from the 0600 file <run dir>/auth (auth-nocache: openvpn drops it from memory after use)."""
    a, err = O.argv(spec, run_dir)
    if err is not None:
        return None, err
    d = run_dir.rstrip('/')
    out, i = [], 0
    while i < len(a):
        x = a[i]
        if x == '--management':
            i += 3
            continue
        if x in MGMT_ONLY:
            i += 1
            continue
        out.append(x)
        if x == '--auth-user-pass':
            out.append(d + '/auth')
        i += 1
    # a12-80 (lab, openvpn 2.6 and 2.5): after CONNECTED a soft restart (SIGUSR1: ping-restart, a restart pushed by the server, a TLS
    # reset) made the process log in AGAIN by itself (connect-retry-max counts only failures) - a login no pace and no pause saw. The
    # management launch is held there (--management-hold); without it the soft restart is an exit and the module decides
    return out + ['--remap-usr1', 'SIGTERM'], None


def probe_argv(launch, run_dir):
    """The run check of a launch mode ('mgmt' | 'nomgmt'): its full argv for probe_spec() + `--version`."""
    sp = probe_spec()
    a, err = argv(sp, run_dir) if launch == 'nomgmt' else O.argv(sp, run_dir)
    return None if err is not None else a + ['--version']


def auth_text(user, password):
    """The 0600 auth file text -> (text, None) or (None, VPN-OWN-119); the same checks as ov_ovpn.auth_reply (no control
    character: one line each, no injected line). The result holds the secret: it goes to the file only."""
    for v in (user, password):
        if not isinstance(v, str) or v == '' or len(v.encode('utf-8')) > 256 or any(ord(ch) < 32 or ord(ch) == 127 for ch in v):
            return None, C('OWN-OVPN-SECRET-BAD')
    return user + '\n' + password + '\n', None


def session(host, port):
    return {'host': host, 'port': port, 'phase': 'start', 'remote': None, 'rport': None, 'kind': None,
            'auth_failed': False, 'stopping': False}


def _detail(text):
    """'SIGUSR1[soft,ping-restart] received' -> 'ping-restart' ('' when the line has no signal detail)."""
    for sig in ('SIGUSR1[', 'SIGTERM[', 'SIGINT[', 'SIGHUP['):
        i = text.find(sig)
        if i >= 0:
            j = text.find(']', i)
            body = text[i + len(sig):j] if j > i else ''
            c = body.find(',')
            return body[c + 1:] if c >= 0 else body
    return ''


def _remote(text):
    """'Peer Connection Initiated with [AF_INET]10.31.0.2:1231' -> ('10.31.0.2', 1231) | (None, None)."""
    i = text.find('[AF_INET]')
    if i < 0:
        return None, None
    s = text[i + 9:]
    c = s.find(':')
    if c <= 0:
        return None, None
    ip = s[:c]
    k = c + 1
    while k < len(s) and '0' <= s[k] <= '9':
        k += 1
    port = int(s[c + 1:k]) if k > c + 1 else None
    if O._IPV4.fullmatch(ip) is None:
        return None, None
    return ip, port


def _end(s, kind):
    """The attempt is over (the process restarts or exits) -> the verdict, or None when already judged / our own stop."""
    ended = s['phase'] in ('down', 'exited')
    if ended or s['stopping']:
        return None
    if s['auth_failed']:
        return {'code': C('OWN-OVPN-AUTH-FAILED'), 'decide': True}
    k = O.DETAIL.get(kind) if kind else None
    if k == 'auth':  # `SIGTERM[soft,auth-failure]` without the AUTH_FAILED line before it
        s['auth_failed'] = True
        return {'code': C('OWN-OVPN-AUTH-FAILED'), 'decide': True, 'auth': True}
    if k in (None, 'stopped', 'other'):
        k = s['kind']
    code = O.KIND_CODE.get(k) if k else None
    return {'code': C(code) if code else C('OWN-OVPN-FATAL'), 'decide': True}


def line(sess, text):
    """One line of the process log -> (sess, verdict|None). Verdicts like ov_ovpn.session_step: CONNECTED (+ remote,
    mismatch), the first AUTH_FAILED ({'auth': True}), one 'decide' verdict per attempt end; an `Options error` =
    VPN-OWN-167 (the binary cannot run this launch). Texts are matched, never stored (the log holds no secret)."""
    s = dict(sess) if isinstance(sess, dict) else session(None, None)
    t = text if isinstance(text, str) else ''
    t = t[:LINE_MAX]
    if 'Options error' in t:
        prev = s['phase']
        s['phase'] = 'exited'
        if prev in ('down', 'exited'):
            return s, None
        o = option_of(t)
        return s, {'code': C('OWN-OVPN-UNRUNNABLE'), 'decide': True, 'why': 'options:' + o if o else 'options'}
    if 'openvpn: not found' in t or 'openvpn: No such file' in t:  # the shell that started it found no binary
        prev = s['phase']
        s['phase'] = 'exited'
        return s, (None if prev in ('down', 'exited') else {'code': C('OWN-OVPN-UNRUNNABLE'), 'decide': True, 'why': 'missing'})
    if 'AUTH_FAILED' in t:
        if not s['auth_failed']:
            s['auth_failed'] = True
            return s, {'code': C('OWN-OVPN-AUTH-FAILED'), 'auth': True}
        return s, None
    if 'Peer Connection Initiated with' in t:
        s['remote'], s['rport'] = _remote(t)
        return s, None
    if 'Initialization Sequence Completed' in t:
        if s['phase'] in ('down', 'exited'):
            return s, None
        s['phase'] = 'up'
        mm = s['remote'] is not None and (s['remote'] != s['host'] or s['rport'] != s['port'])
        return s, {'code': C('OWN-OVPN-CONNECTED'), 'remote': s['remote'], 'rport': s['rport'], 'mismatch': mm}
    if O.PUSH_REJECTED in t:  # a12-97 SEC-02: openvpn rejected a pushed tunnel address inside a router network (VPN-OWN-356)
        s['kind'] = 'pushlan'
        return s, None
    if 'TLS Error' in t or 'TLS key negotiation failed' in t or 'TLS handshake failed' in t or 'VERIFY ERROR' in t \
            or 'VERIFY X509NAME ERROR' in t:
        s['kind'] = 'tls'
        return s, None
    if 'Server poll timeout' in t:
        s['kind'] = 'silent'
        return s, None
    if 'Inactivity timeout' in t:
        s['kind'] = 'ping'
        return s, None
    if 'SIGTERM received, sending exit notification' in t:  # a12-80: the attempt is over now (the EEN takes 1-2 s more); our stop: None
        v = _end(s, None)
        if s['phase'] != 'exited':
            s['phase'] = 'down'
        return s, v
    if 'process restarting' in t or 'Restart pause' in t:
        v = _end(s, _detail(t))
        if s['phase'] not in ('exited',):
            s['phase'] = 'down'
        return s, v
    if 'process exiting' in t or 'Exiting due to fatal error' in t or 'unsuccessful, exiting' in t:
        v = _end(s, _detail(t))
        s['phase'] = 'exited'
        return s, v
    return s, None


REACHED_LINES = ('TLS: Initial packet from', 'Peer Connection Initiated with', 'AUTH_FAILED', 'Initialization Sequence Completed')


def reached(text):
    """a12-82 (Fable -81 L9): a log line of a process without management that proves the HOST answered (its first TLS packet came,
    or later) - only such an attempt is a login of the account for the pace."""
    t = text[:LINE_MAX] if isinstance(text, str) else ''
    return any(x in t for x in REACHED_LINES)


def gone(sess):
    """The process is gone without an exit line we judged -> (sess, verdict|None)."""
    s = dict(sess) if isinstance(sess, dict) else session(None, None)
    v = _end(s, None)
    s['phase'] = 'exited'
    return s, v


def stopping(sess):
    s = dict(sess) if isinstance(sess, dict) else session(None, None)
    s['stopping'] = True
    return s


def backoff_wait(n):
    """The pause after the n-th start failure in a row (n >= 1)."""
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        return 0
    return BACKOFF[min(n, len(BACKOFF)) - 1]
