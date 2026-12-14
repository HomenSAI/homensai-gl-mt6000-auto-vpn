# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage G part 2 (phase F6): the OpenVPN tunnel MODEL (kind 'ovpn', device ovoN), the import of a GL /
NordVPN .ovpn profile into the ov_ovpn spec, the server order (host -> port -> protocol), the routes and the kill switch
in our own tables (like WG) and the make-before-break server change - pure functions, no I/O.
Lua twin: lua/ov_ovprof.lua (tests/test_ov_g2.py replays ov_cases_g2.json on both). The I/O is py/ov_ovrun.py.

- A profile is never passed to openvpn: we read only the directives below and build the argv ourselves (ov_ovpn.argv),
  so `up`/`down`/`plugin`/`script-security 2` of a foreign profile can never run. Unknown directives are ignored.
- Accepted: remote (IPv4 literal only, А3: a name is skipped and counted), proto, port, cipher / data-ciphers-fallback,
  auth, comp-lzo, key-direction, tun-mtu, dev tun, auth-user-pass, INLINE <ca>, <tls-auth>, <tls-crypt> (a key or ca in a
  separate file, a client certificate/key, tls-crypt-v2, pkcs12, compress, dev tap -> VPN-OWN-123 with the reason).
- a12-72e Ф6 (the GL profiles on the stand, /etc/openvpn/profiles/<group>/<host>.udp.ovpn): `auth-user-pass <file>` is
  accepted ONLY for a file of GL's own OpenVPN store (/etc/openvpn/..., never `..`): the import names it (prof
  'auth_file') and ov_main reads it (two lines: login, password - the secrets store, never the model); an inline
  <auth-user-pass> block is the same two lines; `verify-x509-name <name> [type]` pins the server certificate name per
  server (servers 'x509', 'x509_type'; argv --verify-x509-name). merge() joins the profiles of one GL tunnel server list
  (one profile = one host) into ONE tunnel entry; a profile with other keys / cipher / login is skipped (VPN-OWN-160).
- The model entry is public: servers, options, the device. The ca, the tls key and the login/password are «blobs» for
  the secrets store (a 0600 JSON file in RAM, py/ov_ovrun.save_secrets); a process gets the ca/tls key as 0600 files in
  its 0700 run directory and the login/password only through the management socket (R21).
- The server order after `cur` (R18): other HOSTS first (same port/protocol first), then other ports of the same host,
  then the other protocol of the same host - another host is always a new process (never `remote MOD`).
- Routes: `default dev ovoN table T proto 199` replaces the tunnel route; the table blackhole (metric 65535) is the
  kill switch and never leaves. A probe table per device (`oif ovoN lookup 5300+N`, prio 5100+N) lets `ping -I ovoN`
  prove a NEW process before the traffic moves (make-before-break)."""
import re

import ov_codes
import ov_ovpn as O
import ov_stops as S

C = ov_codes.code

MAX_TEXT = 65536
MAX_BLOB = 16384
MAX_REMOTES = 32
RT_PROTO = '199'  # = ov_plan.RT_PROTO
BLACKHOLE_METRIC = '65535'  # = ov_plan.BLACKHOLE_METRIC
PROBE_TABLE = 5300
PROBE_PRIO = 5100
DEAD_PROBES = S.val('ovpn_dead_probes')
BLOCKS = ('ca', 'tls-auth', 'tls-crypt', 'auth-user-pass')
MAX_SERVERS = 64  # a12-72e Ф6: servers of one merged tunnel (10 GL profiles x 4 NordVPN ports = 40)
AUTH_PATH = re.compile(r'/etc/openvpn/[A-Za-z0-9._/-]{1,200}')  # GL's own OpenVPN store - the only auth file ever read
X509_TYPES = ('subject', 'name', 'name-prefix')


def x509_args(ln):
    """Nano p2 X1: the arguments of a `verify-x509-name` line as openvpn reads them - a name in double quotes may hold spaces
    ("CN=Example Inc,O=Org"), then an optional type. -> [name] / [name, type] or None (unreadable / unsafe: the profile is
    refused - never a weaker certificate check than GL's own)."""
    rest = ln[len('verify-x509-name'):].strip()
    if rest.startswith('"'):
        end = rest.find('"', 1)
        if end < 0:
            return None
        name, tail = rest[1:end], rest[end + 1:].split()
    else:
        w = rest.split()
        if not w:
            return None
        name, tail = w[0], w[1:]
    if not O.x509_ok(name) or len(tail) > 1 or tail and tail[0] not in X509_TYPES:
        return None
    return [name] + tail
SAME = ('cipher', 'auth', 'comp_lzo', 'key_direction', 'tls', 'mtu', 'auth_file')
REFUSED_BLOCKS = ('cert', 'key', 'tls-crypt-v2', 'pkcs12', 'extra-certs', 'secret', 'http-proxy-user-pass')
PROTO = {'udp': 'udp', 'udp4': 'udp', 'tcp': 'tcp', 'tcp-client': 'tcp', 'tcp4': 'tcp', 'tcp4-client': 'tcp'}
PEM_CA = '-----BEGIN CERTIFICATE-----'
PEM_KEY = '-----BEGIN OpenVPN Static key V1-----'
_DEVN = re.compile(r'ovo([0-9]{1,2})')
_TID = re.compile(r'[tv][0-9]{1,2}')


def _bad(reason):
    return None, None, {'code': C('OWN-OVPN-PROFILE-BAD'), 'reason': reason}


def _port(s):
    return int(s) if O._digits(s) and len(s) <= 5 and 1 <= int(s) <= 65535 else None


def parse_profile(text):
    """.ovpn text -> (prof, blobs, None) or (None, None, {'code': VPN-OWN-123, 'reason'}).
    prof = {'servers': [{'host', 'port', 'proto'}], 'cipher', 'auth', 'comp_lzo', 'key_direction', 'tls', 'mtu',
    'names': skipped name remotes}; blobs = {'ca': text, 'tls': text|None}."""
    if not isinstance(text, str) or text == '' or len(text.encode('utf-8')) > MAX_TEXT:
        return _bad('text')
    blobs, block, buf = {}, None, []
    opt = {'proto': 'udp', 'port': 1194, 'cipher': None, 'auth': None, 'comp_lzo': None, 'key_direction': None,
           'mtu': None, 'auth_user_pass': False, 'auth_file': None, 'x509': None}
    remotes, names, tls_inline = [], 0, {}
    for raw in text.split('\n'):
        ln = raw.strip()
        if block is not None:
            if ln == '</' + block + '>':
                body = '\n'.join(buf) + '\n'
                if len(body.encode('utf-8')) > MAX_BLOB:
                    return _bad('blob')
                blobs[block] = body
                block, buf = None, []
            else:
                buf.append(ln)
            continue
        if ln == '' or ln[0] in '#;':
            continue
        m = re.fullmatch(r'<([a-z0-9-]{1,24})>', ln)
        if m:
            name = m.group(1)
            if name in REFUSED_BLOCKS:
                return _bad('client_cert' if name in ('cert', 'key', 'pkcs12', 'extra-certs') else name)
            if name not in BLOCKS or name in blobs:
                return _bad('block')
            block = name
            continue
        w = ln.split()
        k, args = w[0], w[1:]
        if k == 'remote':
            if not args or len(remotes) + names >= MAX_REMOTES:
                return _bad('remote')
            port = _port(args[1]) if len(args) > 1 else None
            proto = PROTO.get(args[2]) if len(args) > 2 else None
            if len(args) > 1 and port is None or len(args) > 2 and proto is None:
                return _bad('remote')
            if O._IPV4.fullmatch(args[0]) is None:
                names += 1  # А3: openvpn never resolves a name by itself; a name remote is skipped, counted
                continue
            remotes.append((args[0], port, proto))
        elif k == 'proto':
            if not args or args[0] not in PROTO:
                return _bad('proto')
            opt['proto'] = PROTO[args[0]]
        elif k == 'port':
            if not args or _port(args[0]) is None:
                return _bad('port')
            opt['port'] = _port(args[0])
        elif k in ('cipher', 'data-ciphers-fallback'):
            if not args or args[0].upper() not in O.CBC_OK:
                return _bad('cipher')
            opt['cipher'] = args[0].upper()
        elif k == 'auth':
            if not args or args[0].upper() not in O.AUTH_OK:
                return _bad('auth')
            opt['auth'] = args[0].upper()
        elif k == 'comp-lzo':
            v = args[0] if args else 'adaptive'
            if v not in O.COMP:
                return _bad('comp_lzo')
            opt['comp_lzo'] = v
        elif k == 'compress':
            return _bad('compress')
        elif k == 'key-direction':
            if not args or args[0] not in ('0', '1'):
                return _bad('key_direction')
            opt['key_direction'] = int(args[0])
        elif k == 'tun-mtu':
            if not args or not O._digits(args[0]) or not 1280 <= int(args[0]) <= 1500:
                return _bad('mtu')
            opt['mtu'] = int(args[0])
        elif k == 'dev':
            if not args or not args[0].startswith('tun'):
                return _bad('tap')
        elif k == 'dev-type':
            if not args or args[0] != 'tun':
                return _bad('tap')
        elif k in ('ca', 'tls-auth', 'tls-crypt'):
            if not args or args[0] != '[inline]':
                return _bad('key_file')
            if k == 'tls-auth' and len(args) > 1:
                if args[1] not in ('0', '1'):
                    return _bad('key_direction')
                tls_inline['dir'] = int(args[1])
        elif k in ('cert', 'key', 'pkcs12', 'tls-crypt-v2', 'secret'):
            return _bad('client_cert' if k in ('cert', 'key', 'pkcs12') else k)
        elif k == 'auth-user-pass':
            if args:
                # a12-72e Ф6: only a file of GL's own OpenVPN store is ever read (a foreign path is refused as before)
                if AUTH_PATH.fullmatch(args[0]) is None or '..' in args[0].split('/'):
                    return _bad('auth_file')
                opt['auth_file'] = args[0]
            opt['auth_user_pass'] = True
        elif k == 'verify-x509-name':
            x5 = x509_args(ln)
            if x5 is None:
                return _bad('x509')
            opt['x509'] = x5
    if block is not None:
        return _bad('block')
    if 'ca' not in blobs or PEM_CA not in blobs['ca']:
        return _bad('ca')
    if 'tls-auth' in blobs and 'tls-crypt' in blobs:
        return _bad('tls_both')
    tls = 'auth' if 'tls-auth' in blobs else 'crypt' if 'tls-crypt' in blobs else None
    if tls is not None and PEM_KEY not in blobs['tls-' + tls]:
        return _bad('tls_key')
    if 'auth-user-pass' in blobs:
        opt['auth_user_pass'] = True  # a12-72e Ф6: an inline login block (two lines) - a secret like the keys
    if not opt['auth_user_pass']:
        return _bad('no_auth')  # this phase: login/password providers only (NordVPN, GL profiles)
    if not remotes:
        return _bad('remote')
    servers = []
    for host, port, proto in remotes:
        s = {'host': host, 'port': port or opt['port'], 'proto': proto or opt['proto']}
        if s not in servers:
            servers.append(s)
    if opt['x509'] is not None:  # a12-72e Ф6: the certificate name of this profile's server
        for s in servers:
            s['x509'] = opt['x509'][0]
            if len(opt['x509']) == 2:
                s['x509_type'] = opt['x509'][1]
    kd = opt['key_direction']
    if kd is None and 'dir' in tls_inline:
        kd = tls_inline['dir']
    if tls == 'auth' and kd is None:
        kd = 1  # a client without key-direction: 1 (the provider default; the server side is 0)
    prof = {'servers': servers, 'cipher': opt['cipher'], 'auth': opt['auth'], 'comp_lzo': opt['comp_lzo'],
            'key_direction': kd if tls == 'auth' else None, 'tls': tls, 'mtu': opt['mtu'], 'names': names}
    out = {'ca': blobs['ca'], 'tls': blobs.get('tls-' + tls) if tls else None}
    if opt['auth_file'] is not None:
        prof['auth_file'] = opt['auth_file']
    if 'auth-user-pass' in blobs:
        out['auth'] = blobs['auth-user-pass']
    return prof, out, None


def on(rec):
    """a12-81: the owner's switch of a server record (WireGuard or OpenVPN): off ('enabled' False) or removed ('del') = no candidate.
    A copy without the fields (an older build, a copy never edited) = on."""
    return isinstance(rec, dict) and rec.get('enabled') is not False and rec.get('del') is not True


def host_ok(entry, s):
    """a12-81: may the walk of this OpenVPN tunnel take the host `s` (the owner's switch, the countries of the line)?"""
    c = entry.get('countries') if isinstance(entry, dict) else None
    return on(s) and s.get('away') is not True and (not isinstance(c, list) or not c or s.get('country') in c)


SOFT = ('servers', 'out', 'mode', 'pin', 'countries', 'active', 'hold', 'provider', 'provider_auto', 'sessions_max')  # a12-111: + provider (the account's profile, read before each login); a12-81: entry fields no running process depends on (a12-82: hold)


def adopt(old, new, idx):
    """a12-81: the copy of a running OpenVPN tunnel changed. -> (True, index of the running host | None, the entry to run with) when only
    the host list / order / switches changed: a running process is not touched. A host that left the list stays at the end of the
    running entry, marked 'away' (never a candidate): the controller makes the normal change. (False, None, None): the profile itself
    changed - the old processes go first, as before."""
    if any(old.get(k) != new.get(k) for k in set(old) | set(new) if k not in SOFT):
        return False, None, None
    if idx is None:
        return True, None, new
    srv = old.get('servers') or []
    if not 0 <= idx < len(srv):
        return False, None, None
    c = srv[idx]
    for i, s in enumerate(new.get('servers') or []):
        if _same_server(s, c) and s.get('x509') == c.get('x509') and s.get('x509_type') == c.get('x509_type'):
            return True, i, new
    run = dict(new, servers=list(new.get('servers') or []) + [dict(c, away=True)])
    return True, len(run['servers']) - 1, run


def _same_server(a, b):
    return a['host'] == b['host'] and a['port'] == b['port'] and a['proto'] == b['proto']


def merge(items):
    """a12-72e Ф6: the profiles of one GL tunnel server list (items [{'sec': ovpnclient section, 'text': .ovpn text | None}],
    the current client first) -> (prof, blobs, notes): the first profile that parses is the base (its keys, cipher, login
    source); every other one with the same keys/options adds its servers (host, port, protocol, certificate name; a repeat
    is dropped, at most MAX_SERVERS); a profile that does not parse -> note VPN-OWN-123 + reason, one with other keys / options
    -> VPN-OWN-160. notes = [[key, sec, reason]]. No profile parses -> (None, None, notes)."""
    base, bblobs, servers, notes = None, None, [], []
    for it in items if isinstance(items, list) else []:
        sec = it.get('sec') if isinstance(it, dict) else None
        text = it.get('text') if isinstance(it, dict) else None
        if not isinstance(text, str):
            notes.append(['OWN-OVPN-PROFILE-BAD', sec, 'unread'])
            continue
        prof, blobs, bad = parse_profile(text)
        if bad is not None:
            notes.append(['OWN-OVPN-PROFILE-BAD', sec, bad['reason']])
            continue
        if base is None:
            base, bblobs = prof, blobs
        elif any(prof.get(k) != base.get(k) for k in SAME) or blobs['ca'] != bblobs['ca'] \
                or blobs.get('tls') != bblobs.get('tls') or blobs.get('auth') != bblobs.get('auth'):
            notes.append(['OWN-OVPN-PROFILE-MIXED', sec, 'differs'])
            continue
        for sv in prof['servers']:
            if any(_same_server(sv, x) for x in servers):
                continue
            if len(servers) >= MAX_SERVERS:
                notes.append(['OWN-LIMIT', sec, 'servers'])
                break
            servers.append(sv)
    if base is None:
        return None, None, notes
    out = dict(base)
    out['servers'] = servers
    return out, bblobs, notes


def login_text(text):
    """a12-72e Ф6: an auth-user-pass file / inline block (line 1 login, line 2 password, as openvpn reads it) -> (user,
    password) or (None, None)."""
    if not isinstance(text, str) or len(text.encode('utf-8')) > 1024:
        return None, None
    rows = text.replace('\r', '').split('\n')
    if len(rows) < 2 or rows[0] == '' or rows[1] == '':
        return None, None
    return rows[0], rows[1]


def describe(prof, tid, dev, gl_iface=None, source=None, role=None):
    """The public model entry of one OpenVPN tunnel (kind 'ovpn'). -> entry or None (bad id/device)."""
    if not isinstance(prof, dict) or not isinstance(tid, str) or not _TID.fullmatch(tid) \
            or not isinstance(dev, str) or not _DEVN.fullmatch(dev):
        return None
    e = {'id': tid, 'kind': 'ovpn', 'dev': dev, 'servers': [dict(s) for s in prof['servers']], 'active': 0,
         'cipher': prof.get('cipher'), 'auth': prof.get('auth'), 'comp_lzo': prof.get('comp_lzo'),
         'key_direction': prof.get('key_direction'), 'tls': prof.get('tls'), 'mtu': prof.get('mtu'),
         'secrets': 'ovpn:' + tid, 'code': C('OWN-OVPN-IMPORTED')}
    for k, v in (('gl_iface', gl_iface), ('source', source), ('role', role)):
        if v is not None:
            e[k] = v
    return e


def secrets_of(tid, blobs, user, password):
    """-> ({'ovpn:<tid>': {'ca', 'tls', 'user', 'password'}}, None) or (None, VPN-OWN-119 / VPN-OWN-123). Only the
    executor reads it (0600 file in RAM); nothing of it enters the model, a plan, a journal or a log."""
    if not isinstance(blobs, dict) or not isinstance(blobs.get('ca'), str):
        return None, C('OWN-OVPN-PROFILE-BAD')
    _, bad = O.auth_reply(user, password)
    if bad is not None:
        return None, bad
    return {'ovpn:' + tid: {'ca': blobs['ca'], 'tls': blobs.get('tls'), 'user': user, 'password': password}}, None


def files(entry, run_dir):
    """The 0600 files a process needs inside its 0700 run dir: [{'path', 'blob'}] ('blob' = the key of the secret)."""
    d = run_dir.rstrip('/')
    out = [{'path': d + '/ca.pem', 'blob': 'ca'}]
    if entry.get('tls') in ('auth', 'crypt'):
        out.append({'path': d + '/tls.key', 'blob': 'tls'})
    return out


def spec(entry, idx, dev, run_dir, mark=None):
    """The ov_ovpn spec of server `idx` of the tunnel for one process on `dev` (a second process of a server change
    gets another ovoN). -> spec or None."""
    if not isinstance(entry, dict) or not isinstance(idx, int) or isinstance(idx, bool) \
            or not 0 <= idx < len(entry.get('servers') or []) or not isinstance(run_dir, str):
        return None
    s = entry['servers'][idx]
    d = run_dir.rstrip('/')
    sp = {'dev': dev, 'host': s['host'], 'port': s['port'], 'proto': s['proto'], 'ca': d + '/ca.pem'}
    if entry.get('tls') == 'auth':
        sp['tls_auth'] = d + '/tls.key'
        sp['key_direction'] = entry.get('key_direction') if entry.get('key_direction') is not None else 1
    elif entry.get('tls') == 'crypt':
        sp['tls_crypt'] = d + '/tls.key'
    for k in ('cipher', 'auth', 'comp_lzo', 'mtu'):
        if entry.get(k) is not None:
            sp[k] = entry[k]
    for k in ('x509', 'x509_type'):  # a12-72e Ф6: the certificate name of THIS server (verify-x509-name of its profile)
        if s.get(k) is not None:
            sp[k] = s[k]
    if mark is not None:
        sp['mark'] = mark
    return sp


def order(entry, cur):
    """Server indexes to try after `cur` (R18): other hosts (same port+protocol first, then the rest, list order), then
    other ports of the same host (same protocol), then the other protocol of the same host."""
    srv = entry.get('servers') or [] if isinstance(entry, dict) else []
    if not isinstance(cur, int) or isinstance(cur, bool) or not 0 <= cur < len(srv):
        return list(range(len(srv)))
    c = srv[cur]
    rank = []
    for i, s in enumerate(srv):
        if i == cur:
            continue
        if s['host'] != c['host']:
            r = 0 if s['port'] == c['port'] and s['proto'] == c['proto'] else 1
        elif s['proto'] == c['proto']:
            r = 2
        else:
            r = 3
        rank.append((r, i))
    return [i for _, i in sorted(rank)]


def candidates(entry, cur, st, now, ep=None, probe=None):
    """The server indexes the walk takes after `cur`, in order.
    a12-73 (the golden rule, the OpenVPN walk memory): every host not tried yet first (order() among them), the tried ones after -
    a host that failed (or died while carrying) is never taken again while an untried one is left, whatever the holds say
    the next round (every host tried): the longest failed first (like walk_pick of WireGuard), never the same host again and again.
    a12-81: only hosts the owner left on, in the countries of the line; entry 'mode' 'list' = the owner's order, after `cur`, wrapping;
    entry 'pin' = that host first among the untried ones. a12-83 R82-06: ep = the member's current failure episode - a host that failed only
    in an EARLIER episode is untried in this one: after the never-failed ones (the longest failed first), before the ones of this episode.
    a12-111 probewalk (owner 01.12, DESIGN ovprobe §2.1-2.2): probe = probe_view() of the pre-auth liveness probe - a server row with a FRESH
    «dead» answer is no candidate at all (skipped without a login, never marked tried: no walk memory, no 203 tried, no login pace - like a
    WireGuard server the background check knows dead), a row with a fresh «alive» answer goes first among the untried ones (the order kept
    otherwise); None (the probe off / no fresh answer) = exactly as before."""
    srv = entry.get('servers') or []
    pd, pa = _probe_sets(probe)
    if entry.get('mode') == 'list':
        at = cur if isinstance(cur, int) and not isinstance(cur, bool) and 0 <= cur < len(srv) else -1
        cands = list(range(at + 1, len(srv))) + list(range(0, max(at, 0)))
    else:
        cands = order(entry, cur)
    cands = [i for i in cands if host_ok(entry, srv[i]) and i not in pd]
    fresh = [i for i in cands if not O.tried(st, srv[i]['host'], now, ep)]
    rest = sorted((i for i in cands if i not in fresh), key=lambda i: (O.failed_at(st, srv[i]['host']), cands.index(i)))
    old = sorted((i for i in fresh if O.tried(st, srv[i]['host'], now)), key=lambda i: (O.failed_at(st, srv[i]['host']), cands.index(i)))
    fresh = [i for i in fresh if i not in old] + old
    if pa:  # a12-111 probewalk: the hosts that answered the probe first among the untried ones (stable: all alive = the order as before)
        fresh = [i for i in fresh if i in pa] + [i for i in fresh if i not in pa]
    pin = entry.get('pin')
    first = [i for i in fresh if isinstance(pin, str) and srv[i].get('id') == pin]
    out = first + [i for i in fresh if i not in first] + rest
    # a12-82 (Fable -81 L1): the CURRENT server comes back last once it carries a failure record (the tunnel died on it) - never «excluded
    # forever»: it is taken when every other one is held and its own hold has ended (a single host: after ovpn_self_retry), always under the
    # login gap / pace (ov_ovpn.may_try). A current server without a failure record (it works, or it died and was not judged yet) is no
    # candidate of the walk away from it
    if isinstance(cur, int) and not isinstance(cur, bool) and 0 <= cur < len(srv) and cur not in out and host_ok(entry, srv[cur]) \
            and cur not in pd and O.has_failed(st, srv[cur]['host']):
        out.append(cur)
    return out


PROBE_FRESH = 600  # s: a12-111 probewalk - the default of the setting ovpn_probe_fresh (a probe answer older than it is no evidence)
PROBE_AHEAD = 4  # the untried hosts of a walking member the controller asks the probe for ahead of its logins (DESIGN §6: <= 4 at once)
PROBE_RENEW = 120  # s: an answer this close to its end is asked for again (a dead host does not come back as «unknown» between two probes)
IPV4 = re.compile(r'^[0-9]+[.][0-9]+[.][0-9]+[.][0-9]+$')


def _pnum(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _probe_sets(probe):
    """probe_view() -> (dead row indexes, alive row indexes) as sets; anything else -> two empty sets."""
    if not isinstance(probe, dict):
        return set(), set()
    return (set(i for i in probe.get('dead') or [] if _pnum(i)), set(i for i in probe.get('alive') or [] if _pnum(i)))


def probe_alive(s, rec, now, fresh):
    """a12-111 probewalk: the verdict of the probe record `rec` (facts ovprobe[host] = {alive, at, rtt_ms, proto, port}) for the server row
    `s` -> True (answered) | False (dead / refused) | None (unknown: no record, older than `fresh` s, from the future, or for another
    protocol / port of the host - a host dead on UDP 1194 says nothing about TCP 443)."""
    if not isinstance(rec, dict) or not isinstance(rec.get('alive'), bool) or not _pnum(rec.get('at')) or not isinstance(s, dict):
        return None
    if not 0 <= now - rec['at'] < fresh:
        return None
    port, proto = probe_ep(s)  # a13-137 C10: the endpoint exactly as ov_ovprobe.targets probes it (ip + port + protocol)
    if rec.get('proto') is not None and rec['proto'] != proto:
        return None
    if rec.get('port') is not None and not (_pnum(rec['port']) and rec['port'] == port):
        return None
    return rec['alive']


def probe_ep(s):
    """a13-137 C10 (Codex 12.12): the port + protocol of server row `s` as the probe targets it (ov_ovprobe.targets: no valid port =
    1194, any tcp* = tcp, else udp) - one identity for every reader of the probe (probe_view, the held spare's verdict)"""
    p = s.get('port')
    port = p if isinstance(p, int) and not isinstance(p, bool) and 0 < p < 65536 else 1194
    return port, 'tcp' if str(s.get('proto') or 'udp').startswith('tcp') else 'udp'


def _fresh_s(fresh):
    return fresh if _pnum(fresh) and fresh > 0 else PROBE_FRESH


def probe_view(entry, ovprobe, now, fresh=None, cal=None, ep=None):
    """a12-111 probewalk: the probe's view of an OpenVPN member -> {'dead': [row index...], 'alive': [row index...]} | None (nothing fresh).
    Only rows the walk may take (host_ok). The calibration guard (DESIGN §3/§5, contract: facts ovprobe_cal[tid]): a «dead» answer counts
    only when the member's static key is known right - its calibration is 'ok' or a host of THIS member answered alive now; otherwise
    (not calibrated, nothing answered) every «dead» is unknown and the walk logs in as before (a wrong key looks like «every host dead»).
    ep (R2 critic M-1, golden rule): the start of the member's failure episode - a «dead» answer from BEFORE it is not applied (the host
    may have come back; probe_ahead asks for it again at once): a walk never skips a host, nor ends (159 why=probe_dead), on an answer
    older than the failure. An older «alive» still orders the walk (it never skips anything)."""
    if not isinstance(ovprobe, dict) or not isinstance(entry, dict):
        return None
    fr = _fresh_s(fresh)
    dead, alive = [], []
    for i, s in enumerate(entry.get('servers') or []):
        if not isinstance(s, dict) or not isinstance(s.get('host'), str) or not host_ok(entry, s):
            continue
        rec = ovprobe.get(s['host'])
        v = probe_alive(s, rec, now, fr)
        if v is True:
            alive.append(i)
        elif v is False and not (_pnum(ep) and rec['at'] < ep):
            dead.append(i)
    if not alive and cal != 'ok':
        dead = []
    return {'dead': dead, 'alive': alive} if dead or alive else None


def probe_skipped(entry, cur, st, now, ep, probe):
    """a12-111 probewalk: how many distinct hosts the walk skips now only by the probe - rows candidates() would offer as UNTRIED in the
    member's episode `ep`, fresh «dead» (ov_ctl: VPN-OWN-159 why=probe_dead when nothing untried is left)."""
    pd, _pa = _probe_sets(probe)
    if not pd or not isinstance(entry, dict):
        return 0
    srv = entry.get('servers') or []
    return len(set(srv[i]['host'] for i in candidates(entry, cur, st, now, ep) if i in pd and not O.tried(st, srv[i]['host'], now, ep)))


def probe_ahead(entry, cur, st, now, ep, ovprobe, fresh=None, n=PROBE_AHEAD):
    """a12-111 probewalk: the next untried hosts of the member's walk (candidates() order, the episode `ep`; a fresh «dead» one too - its
    answer is renewed before it ends) whose probe answer is missing or ends within PROBE_RENEW s -> [IPv4...] (at most `n`, each once). The
    controller asks for them (facts ovprobe_req) while the member walks: the next login goes to a host that answered.
    Reconcile -111: an answer from BEFORE the episode `ep` began (the failure) is asked for again too - it says nothing about the host
    after the failure (the order of the walk may still use it; the producer's host gap decides when the new probe goes)."""
    if not isinstance(entry, dict):
        return []
    fr = _fresh_s(fresh)
    keep = fr - min(PROBE_RENEW, fr / 2)
    op = ovprobe if isinstance(ovprobe, dict) else {}
    srv = entry.get('servers') or []
    out = []
    for i in candidates(entry, cur, st, now, ep):
        h = srv[i]['host']
        if len(out) >= n:
            break
        rec = op.get(h)
        old = isinstance(rec, dict) and _pnum(ep) and _pnum(rec.get('at')) and rec['at'] < ep
        if isinstance(h, str) and IPV4.match(h) and h not in out and not O.tried(st, h, now, ep) \
                and (old or probe_alive(srv[i], rec, now, keep) is None):
            out.append(h)
    return out


def adopt_match(entry, dev, run_dir, argv):
    """a12-82 (owner rule 3, A81-13): is the command line `argv` (a list) of a live process OUR openvpn of this tunnel on `dev`?
    -> (server index, None) or (None, why): 'foreign' (not openvpn / not `--writepid <run_dir>/pid`), 'dev' (another device), 'host'
    (its `--remote host port proto` is no server of this tunnel the owner left on)."""
    a = [x for x in argv if isinstance(x, str)] if isinstance(argv, list) else []
    d = run_dir.rstrip('/') if isinstance(run_dir, str) else ''

    def after(opt, n=1):
        for i in range(len(a) - n):
            if a[i] == opt:
                return a[i + 1:i + 1 + n]
        return None
    if not a or 'openvpn' not in a[0] or after('--writepid') != [d + '/pid']:
        return None, 'foreign'
    if after('--dev') != [dev]:
        return None, 'dev'
    r = after('--remote', 3)
    srv = entry.get('servers') or [] if isinstance(entry, dict) else []
    for i, s in enumerate(srv):
        if r is not None and s.get('host') == r[0] and str(s.get('port')) == r[1] and s.get('proto') == r[2] and host_ok(entry, s):
            return i, None
    return None, 'host'


def adopt_keep(entry, argv):
    """a12-108 (stand -106 29.11 restart82, the owner's rule «a daemon restart costs no login»): the live process of the earlier run whose
    host is no longer one the walk may take (adopt_match 'host': the owner switched the host off / took it out of the line / out of the
    countries, the held country, a server change of the lane while the daemon was down) is ADOPTED like a running daemon keeps it
    (ov_ovprof.adopt): its row stays - or comes back at the end, marked 'away' (never a candidate), built from the process's own
    `--remote host port proto` and `--verify-x509-name` - and the normal change (ov_main.own_gone / own_leave) moves the member under the
    login gap. Before: stopped at once as an unclean end (VPN-OWN-246 why=host + VPN-OWN-244) - the channel dark for the whole gap and pause.
    -> (the entry to run with, index of the process's host) | (None, None) when the command line names no remote."""
    a = [x for x in argv if isinstance(x, str)] if isinstance(argv, list) else []
    r, x = None, None
    for i in range(len(a)):
        if a[i] == '--remote' and r is None and i + 3 < len(a):
            r = a[i + 1:i + 4]
        elif a[i] == '--verify-x509-name' and x is None and i + 1 < len(a):
            x = [a[i + 1]] + ([a[i + 2]] if i + 2 < len(a) and not a[i + 2].startswith('--') else [])
    if r is None or not r[0] or not r[1] or any(c not in '0123456789' for c in r[1]) or not r[2] or not isinstance(entry, dict):
        return None, None
    srv = [s for s in entry.get('servers') or []]
    for i, s in enumerate(srv):
        if isinstance(s, dict) and s.get('host') == r[0] and str(s.get('port')) == r[1] and s.get('proto') == r[2]:
            return entry, i
    row = {'host': r[0], 'port': int(r[1]), 'proto': r[2], 'away': True}
    if x is not None:
        row['x509'] = x[0]
        if len(x) > 1:
            row['x509_type'] = x[1]
    return dict(entry, servers=srv + [row]), len(srv)


def single_host(entry):
    """a12-82 (Fable -81 L1): every server row the owner left on is the SAME host (one host, maybe several ports / protocols) - such a
    member retries it after the calm backoff ovpn_self_retry instead of the 30-minute hold (it has nothing else to walk)."""
    srv = entry.get('servers') or [] if isinstance(entry, dict) else []
    hosts = set(s.get('host') for s in srv if isinstance(s, dict) and host_ok(entry, s))
    return len(hosts) == 1


def pick(entry, cur, st, now, cfg=None, facts=None):
    """The next allowed server after `cur` by order() and the AUTH policy (ov_ovpn.may_try per host).
    -> (idx, None, []) or (None, VPN-OWN-126, [{'idx', 'code', 'at'}...]) - the current route is then untouched."""
    why = []
    f = dict(facts) if isinstance(facts, dict) else {}
    f['single'] = single_host(entry)  # a12-82: the only host of a member is retried by ovpn_self_retry
    for i in candidates(entry, cur, st, now, f.get('ep'), f.get('probe')):  # a12-111 probewalk: + the probe's view
        ok, code, at = O.may_try(st, entry['servers'][i]['host'], now, cfg, f)
        if ok:
            return i, None, why
        why.append({'idx': i, 'code': code, 'at': at})
        # a12-73: no early end on an account/storm/budget refusal - it holds only a TRIED host; an untried one later in the order
        # passes (the golden rule, ov_stops)
    return None, C('OWN-OVPN-NO-CANDIDATE'), why


def free_dev(used):
    """The smallest ovoN (1..99) not in `used`."""
    u = set(used or [])
    for n in range(1, 100):
        if 'ovo%d' % n not in u:
            return 'ovo%d' % n
    return None


def _devn(dev):
    m = _DEVN.fullmatch(dev) if isinstance(dev, str) else None
    return int(m.group(1)) if m else None


def devs(entry):
    """Stage G part 3: the TWO devices of one OpenVPN tunnel - its own ovoN and the make-before-break twin ovo(N+50)
    (N = 1..49). Fixed per tunnel, so two tunnels (pair reserve + a lane) never take the same device and the kill switch
    allows exactly these names in every state. -> [dev, twin] or []."""
    n = _devn(entry.get('dev')) if isinstance(entry, dict) else None
    if n is None or not 1 <= n <= 49:
        return []
    return ['ovo%d' % n, 'ovo%d' % (n + 50)]


def mbb_dev(entry, used):
    """The device of the next process of the tunnel: the one of devs(entry) no process holds now (None = both busy)."""
    u = set(used or [])
    return next((d for d in devs(entry) if d not in u), None)


def route_steps(dev, table):
    """Our tunnel route (replace, never add: the old ovoN route is replaced atomically) + the kill switch blackhole that
    stays in the table. -> [argv] or None."""
    if _devn(dev) is None or not isinstance(table, int) or isinstance(table, bool) or not 1 <= table < 2 ** 31:
        return None
    t = str(table)
    return [['ip', 'route', 'replace', 'blackhole', 'default', 'metric', BLACKHOLE_METRIC, 'table', t, 'proto', RT_PROTO],
            ['ip', 'route', 'replace', 'default', 'dev', dev, 'table', t, 'proto', RT_PROTO]]


def killswitch_steps(table, dev):
    """The tunnel is gone (no candidate / stop): the device route of `dev` leaves, the blackhole stays -> fail closed.
    Deleted BY DEVICE: `ip route del default table T metric 0` would match ANY metric (0 = wildcard in the kernel) and
    remove the blackhole itself (lab L13, 22.11)."""
    t = str(table)
    out = [['ip', 'route', 'replace', 'blackhole', 'default', 'metric', BLACKHOLE_METRIC, 'table', t, 'proto', RT_PROTO]]
    if _devn(dev) is not None:
        out.append(['ip', 'route', 'del', 'default', 'dev', dev, 'table', t, 'proto', RT_PROTO])
    return out


def probe_steps(dev):
    """The probe table of a device: `ping -I ovoN` finds `default dev ovoN` whatever the channel table holds.
    -> {'add': [argv], 'del': [argv]} or None."""
    n = _devn(dev)
    if n is None:
        return None
    t, p = str(PROBE_TABLE + n), str(PROBE_PRIO + n)
    return {'add': [['ip', 'route', 'replace', 'default', 'dev', dev, 'table', t, 'proto', RT_PROTO],
                    ['ip', 'rule', 'add', 'priority', p, 'oif', dev, 'lookup', t]],
            # a12-105 (Nano -104 HIGH): the full spec - RealIO.start deletes a leftover blind, a foreign rule at priority p is never touched
            'del': [['ip', 'rule', 'del', 'priority', p, 'oif', dev, 'lookup', t],
                    ['ip', 'route', 'flush', 'table', t]]}


def probe_argv(dev, targets):
    """One probe through `dev`: one ping (1 s); with two targets both at once, answered by the FIRST answer (like probe_many of
    WireGuard: one lost packet or one silent target is no failed probe; the wait stays 1 s). Every word of the script is a checked
    device / IPv4 literal. -> argv or None."""
    ts = [x for x in (targets if isinstance(targets, list) else [targets]) if isinstance(x, str) and O._IPV4.fullmatch(x)][:2]
    if _devn(dev) is None or not ts:
        return None
    pings = ['ping -c 1 -W 1 -I %s %s' % (dev, t) for t in ts]
    if len(pings) == 1:
        return pings[0].split(' ')
    return ['sh', '-c', 'r=0; trap "r=1" USR1; ( %s >/dev/null 2>&1 && kill -USR1 $$ ) & a=$!; ( %s >/dev/null 2>&1 && kill -USR1 $$ ) & '
            'b=$!; [ $r = 1 ] || wait; kill $a $b 2>/dev/null; [ $r = 1 ]' % tuple(pings)]


def live(fails, info, probe):
    """Active probe + passive bytecount (O8, like WG): -> (fails, verdict 'alive'|'wait'|'dead', code|None).
    probe ok -> alive; probe failed but rx grew -> alive (VPN-OWN-091); tx without rx >= 20 s -> dead (VPN-OWN-121);
    DEAD_PROBES failed probes in a row -> dead (VPN-OWN-125)."""
    f = fails if isinstance(fails, int) and not isinstance(fails, bool) and fails >= 0 else 0
    i = info if isinstance(info, dict) else {}
    if probe is True:
        return 0, 'alive', None
    if i.get('code') == C('OWN-OVPN-TX-NO-RX'):
        return f + 1, 'dead', C('OWN-OVPN-TX-NO-RX')
    if i.get('alive') is True:
        return 0, 'alive', C('OWN-PASSIVE-ALIVE')
    if probe is False:
        f += 1
        if f >= DEAD_PROBES:
            return f, 'dead', C('OWN-OVPN-PROBE-FAIL')
    return f, 'wait', None


def switch_plan(entry, old_dev, new_idx, new_dev, table, run_base):
    """a12-73: BREAK-before-make (NordVPN: one session per account login at a time); was make-before-break (plan п.4, R18): the new process on a SECOND ovoN must be CONNECTED and pass the probe through
    its own device before the channel route moves; only then the old process stops (SIGTERM + EEN).
    -> {'steps': [...], 'on_fail': [...]} or None. A failed 'wait'/'probe' runs on_fail: the new process stops, the
    old route and process stay (the traffic never moves to a server that did not answer)."""
    run_dir = run_base.rstrip('/') + '/' + str(new_dev) if isinstance(run_base, str) else None
    sp = spec(entry, new_idx, new_dev, run_dir) if run_dir else None
    # stage Б: table None = a HOT RESERVE (the member does not carry its channel now): the process connects and is probed
    # through its own device, the channel route stays where it is (ov_plan moves it on a pair switch, ovpn_dev)
    rt = route_steps(new_dev, table) if table is not None else []
    pr = probe_steps(new_dev)
    if sp is None or rt is None or pr is None or new_dev == old_dev or O.check(sp, run_dir) is not None:
        return None
    # a12-73 (stand 24.11): BREAK-before-make. NordVPN refuses a second concurrent login of the same account (AUTH_FAILED
    # with the right password, MT3000 probe 18:36 and the walk 19:55), so the old process stops FIRST: one session per channel
    steps = []
    if old_dev is not None:
        old = probe_steps(old_dev)
        steps.append({'do': 'stop', 'dev': old_dev})
        if old is not None:
            steps.append({'do': 'cmds', 'argv': old['del']})
    steps += [{'do': 'files', 'dev': new_dev, 'run_dir': run_dir, 'files': files(entry, run_dir)},
              {'do': 'start', 'dev': new_dev, 'idx': new_idx, 'spec': sp, 'run_dir': run_dir},
              {'do': 'wait', 'dev': new_dev, 'for': 'connected', 'seconds': 30},
              {'do': 'cmds', 'argv': pr['add']},
              {'do': 'probe', 'dev': new_dev}] + ([{'do': 'cmds', 'argv': rt}] if rt else []) + \
        [{'do': 'active', 'idx': new_idx, 'dev': new_dev}]
    return {'steps': steps, 'on_fail': [{'do': 'stop', 'dev': new_dev}, {'do': 'cmds', 'argv': pr['del']}],
            'code': C('OWN-OVPN-SWITCH') if old_dev is not None else C('OWN-OVPN-CONNECTED')}
