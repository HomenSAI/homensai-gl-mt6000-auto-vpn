# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module a13-162: what the ping cannot see. Two pure parts the daemon calls; Lua twin: lua/ov_watch.lua.

1. The BIG PACKET check of a carrier. Matrix 29.12.2026: large packets lost in the tunnel (PMTU black hole) - the ping answered, the
   module's small requests passed, the module said «VPN works» for 148 s while a LAN client opened no site at all. A target is asked
   twice over HTTPS through the tunnel: as usual and with a PAD-byte header (full-size packets; over HTTP/2 the header is compressed,
   PAD leaves it above one packet). One target every EVERY s; when its padded request alone timed out («suspect»), both are asked next.
   A round is «bad» only when on TWO targets the usual request answered FAST (under FAST s - a slow or lossy link is not this fault) and
   the padded one did not finish in BIG_TMO s; «good» when any padded request answered. CONFIRM bad rounds in a row = this server does
   not carry large packets; it stays said of this server (the tunnel is checked on, carrier or not) until a good round. Two different
   servers of ONE channel in a row (no good round between) = it is the path, not the server: the check of that channel keeps quiet for
   SUSPEND s instead of walking the whole pool. What it sees: full-size packets lost on the way OUT (the matrix fault); lost on the way
   in, the HTTPS requests themselves fail and the round is «unknown». Cost: about 14 KB per round, about 60 MB a day per carrier.
2. The counter of LAN packets that leave NOT through a tunnel of the module (table inet homensai_watch, after the guard's chain): the
   journal shows every second whether anything went past the VPN. It only counts, it never drops."""
import re

import ov_import

TARGETS = ('1.0.0.1', '9.9.9.9')
PAD = 2400  # bytes of the extra header: the request then needs a full-size packet at any tunnel MTU, compressed (HTTP/2) too
TMO = 4
BIG_TMO = 6
FAST = 2.0  # s: the usual request slower than this judges nothing
EVERY = 20
AGAIN = 3  # s between the rounds while one is bad
CONFIRM = 2
WINDOW = 600  # s: a second server of the channel confirmed bad within it, no good round between = the path
SUSPEND = 1800
WATCH_HOLD = 60  # s: a13-164, see unproven
DEV = re.compile(r'^[A-Za-z0-9_.-]{1,15}\Z')
NFT_TABLE = 'homensai_watch'
BYPASS_EVERY = 10
BYPASS_SAY = 3600
_PRIVATE4 = '0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/3'
_PRIVATE6 = '::1/128, fc00::/7, fe80::/10, ff00::/8'


def targets(given):
    """the two addresses of a round: the tunnel's own ping targets when they are two different IPv4, else TARGETS"""
    out = []
    for ip in (given if isinstance(given, (list, tuple)) else ()):
        if ov_import.ipv4(ip) and ip not in out:
            out.append(ip)
    return tuple(out[:2]) if len(out) >= 2 else TARGETS


def script(dev, given=None, n=2, turn=0):
    """n = 2 both targets, 1 = one of them (turn picks it)"""
    dev = str(dev or '')
    if not DEV.match(dev):
        return None
    parts = []
    both = targets(given)
    for ip in (both if n >= 2 else (both[turn % 2],)):
        parts.append("( r=$(curl -q -s -m %d --max-filesize 65536 --noproxy '*' --interface 'if!%s' -w '\\nT=%%{time_total}' "
                     "https://%s/cdn-cgi/trace 2>/dev/null); e=$?; t=$(printf '%%s\\n' \"$r\" | sed -n 's/^T=\\([0-9.]*\\)$/\\1/p'); "
                     "echo \"S %s $e ${t:-99}\"; printf '%%s\\n' \"$r\" | sed -n 's/^loc=\\([A-Z][A-Z]\\)$/L \\1/p' ) &" % (TMO, dev, ip, ip))
        parts.append("( curl -q -s -o /dev/null -m %d --noproxy '*' --interface 'if!%s' -H 'X-Pad: %s' https://%s/cdn-cgi/trace "
                     "2>/dev/null; echo \"B %s $?\" ) &" % (BIG_TMO, dev, 'a' * PAD, ip, ip))
    return ' '.join(parts) + ' wait\n'


def parse(text):
    """-> {'round': 'good' | 'bad' | 'suspect' | 'unknown', 'loc': 'DE' | None} | None (the check did not finish)"""
    small, big, loc = {}, {}, None
    for ln in str(text or '').split('\n'):
        m = re.match(r'^S ([0-9.]+) ([0-9]{1,3}) ([0-9]{1,4}(?:\.[0-9]{1,9})?)\s*$', ln)
        if m:
            small[m.group(1)] = (int(m.group(2)), float(m.group(3)))
            continue
        m = re.match(r'^B ([0-9.]+) ([0-9]{1,3})\s*$', ln)
        if m:
            big[m.group(1)] = int(m.group(2))
            continue
        m = re.match(r'^L ([A-Z]{2})\s*$', ln)
        if m:
            loc = m.group(1)
    if not big or set(small) != set(big):
        return None
    lost_big = sum(1 for ip in big if big[ip] == 28 and small[ip][0] == 0 and small[ip][1] < FAST)
    if any(rc == 0 for rc in big.values()):
        verdict = 'good'
    elif lost_big >= 2:
        verdict = 'bad'
    elif len(big) == 1 and lost_big == 1:
        verdict = 'suspect'
    else:
        verdict = 'unknown'
    return {'round': verdict, 'loc': loc}


def server(key):
    """a13-164 (Codex r163 #3): the SERVER behind a key. An OpenVPN member's key carries its device and process (online_ovpn_idn): a
    reconnect to the same host is the same server, never a «second server»; the full key only tells a late result from a fresh one"""
    parts = str(key).split('|')
    return 'ovpn|' + parts[2] if len(parts) == 4 and parts[0] == 'ovpn' and parts[2] else key


def carried(st):
    """the record a WAN outage leaves of a watched tunnel: nothing measured; a replacement keeps its server and the start of its hold (the
    outage does not start the WATCH_HOLD s again); the lossy server itself gets its hold when the WAN is back"""
    since = None if st.get('bad') else st.get('since')
    out = fresh(st, st.get('key') if since is not None else '')
    if since is not None:
        out['since'] = since
    return out


def unproven(book, scope, tid, key, now):
    """a13-164 (Codex r163 #2): the server that replaced a lossy one has not passed the check yet - no automatic move of the LAN onto it
    (it is probed and checked as usual); at most WATCH_HOLD s when the check reaches no verdict"""
    st = (book.get('tun') or {}).get(tid)
    if not st or suspended(book, scope, now):
        return False
    if st.get('key') != server(key):
        return bool(st.get('bad') or st.get('watch'))
    since = st.get('since')
    return bool(st.get('watch') and not st.get('bad') and since is not None and 0 <= now - since < WATCH_HOLD)


def due(st, key, now):
    if not st or st.get('key') != server(key) or st.get('t') is None:
        return True
    gap = AGAIN if st.get('ask') == 2 else EVERY
    return now - st['t'] >= gap or now < st['t']


def suspended(book, scope, now):
    until = (book.get('until') or {}).get(scope)
    return until is not None and until - SUSPEND <= now < until


def fresh(old, key):
    """the record of a tunnel's new server: `watch` = the server before it lost large packets (or was itself only watched), so this one
    is checked at once, carrier or not - the LAN never returns to it unchecked"""
    return {'key': key, 'streak': 0, 'bad': False, 't': None, 'loc': None, 'watch': bool(old and (old.get('bad') or old.get('watch')))}


def step(book, scope, tid, key, res, now):
    """one finished round of one tunnel into book {'tun': {tid: st}, 'hits': {scope: [[t, key]]}, 'until': {scope: t}}; scope = the
    channel of the tunnel -> None | 'lost' (this server has just been confirmed) | 'path' (the channel's check is now suspended)"""
    key = server(key)
    tun = book.setdefault('tun', {})
    st = tun.get(tid)
    if not st or st.get('key') != key:
        st = tun[tid] = fresh(st, key)
    st['scope'] = scope
    if res is None:
        return None
    if res.get('loc'):
        st['loc'] = res['loc']
    st['ask'] = 2 if res['round'] in ('suspect', 'bad') and not st['bad'] else 1
    if res['round'] == 'suspect':
        return None
    if res['round'] != 'bad':
        st['streak'] = 0
        if res['round'] == 'good':
            st['bad'] = st['watch'] = False
            book.setdefault('hits', {}).pop(scope, None)
        return None
    if suspended(book, scope, now):
        st['streak'] = 0
        return None
    book.setdefault('until', {}).pop(scope, None)
    st['streak'] += 1
    if st['bad'] or st['streak'] < CONFIRM:
        return None
    hits = [h for h in book.setdefault('hits', {}).get(scope, []) if 0 <= now - h[0] < WINDOW]
    if any(h[1] != key for h in hits):
        book['until'][scope] = now + SUSPEND
        book['hits'].pop(scope, None)
        for x in tun.values():
            if x.get('scope') == scope:
                x['bad'] = x['watch'] = False
                x['streak'] = 0
        return 'path'
    book['hits'][scope] = hits + [[now, key]]
    st['bad'] = True
    st['ask'] = 1  # confirmed: from now the usual pace, one target
    return 'lost'


def lost(book, scope, tid, key, now):
    """is this tunnel's present server confirmed as not carrying large packets"""
    st = (book.get('tun') or {}).get(tid)
    if suspended(book, scope, now):
        return False
    return bool(st and st.get('key') == server(key) and st.get('bad'))


def exits(book, current=None):
    """current = {tid: the server on the tunnel now - an OpenVPN member: its identity (online_ovpn_idn) while its device is alive}:
    a country is said only for the server it was seen through (a13-164)"""
    out = {}
    for tid, st in (book.get('tun') or {}).items():
        now_on = (current or {}).get(tid)
        if st.get('loc') and (current is None or (isinstance(now_on, str) and st.get('key') == server(now_on))):
            out[tid] = st['loc']
    return out


def nft_setup(ins=('br-lan',), keep=(), wan=()):
    """ins = the LAN-side devices routed into the tunnels; keep = other devices a packet may leave through (the owner's local / direct
    ones): from ins to anything that is neither a tunnel of ours nor one of these = past the VPN. wan = the provider's devices: from ins
    to one of them = past the VPN WHATEVER the address (a13-164, Codex r163 #4: a private address of the provider is past the VPN too), and
    a WAN device named among the local ones is never exempt (ov_model drops it there as well)"""
    wan = sorted({x for x in wan if DEV.match(str(x))})
    ins = sorted({x for x in ins if DEV.match(str(x))}) or ['br-lan']
    out = sorted(set(ins) | {x for x in keep if DEV.match(str(x)) and x not in wan})
    iif = 'iifname { %s }' % ', '.join('"%s"' % x for x in ins)
    head = '%s oifname != "ovw*" oifname != "ovo*"%s' % (iif, ''.join(' oifname != "%s"' % x for x in sorted(set(out) | set(wan))))
    last = '  %s oifname { %s } counter comment "hv_ov_bypass_wan"\n' % (iif, ', '.join('"%s"' % x for x in wan)) if wan else ''
    return ('table inet %s\ndelete table inet %s\ntable inet %s {\n chain forward {\n  type filter hook forward priority 250; policy accept;\n'
            '  %s ip daddr != { %s } counter comment "hv_ov_bypass"\n  %s ip6 daddr != { %s } counter comment "hv_ov_bypass6"\n%s }\n}\n'
            % (NFT_TABLE, NFT_TABLE, NFT_TABLE, head, _PRIVATE4, head, _PRIVATE6, last))


def nft_count(text, wan=False):
    """the packets of our rules in `nft list table` (both address families; wan = + the WAN one) | None (not ours or not whole)"""
    got = re.findall(r'counter packets ([0-9]+) bytes [0-9]+ comment "hv_ov_bypass([0-9a-z_]*)"', str(text or ''))
    if sorted(k for _n, k in got) != (['', '6', '_wan'] if wan else ['', '6']):
        return None
    return sum(int(n) for n, _k in got)
