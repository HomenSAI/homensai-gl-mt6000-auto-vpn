# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module a13-130: the JUDGE of a tunnel's liveness - ONE pure function the daemon calls when a WireGuard tunnel's ping did not
answer (owner 07.12: «отдельная функция в отдельном файле, вызвали - обработала - выдала живой или мёртвый»). Lua twin: lua/ov_judge.lua.

Why: MT6000 night 06->07.12 - 18 of 18 pair bridges were false (11 KB - 19 MB of data per 10 s kept arriving, the handshake was fresh,
the LAN client never lost the internet; only one ping per tick to 1.1.1.1 / 9.9.9.9 was silent).

judge(ev) -> {'verdict': 'alive' | 'dead' | 'unknown', 'kind': 'active' | 'traffic' | 'partial' | None, 'need_sites': bool, 'why': str}
  ev = {'ping': bool, 'rx10': bytes of transport data over the last 10 s | None, 'hs_age': s | None, 'txnorx': bool,
        'sites': web_parse() of a FRESH check | None, 'wan': True | False | None,
        'quiet': s since the tunnel's receive counter last grew | None, 'age': s since that check started}
  rules, the first that matches decides (design reviewed with Codex 07.12):
    1 the WAN is down            -> unknown (no tunnel is judged without the provider)
    2 the ping answered          -> alive / active
    3 three or more of six sites answered with their expected response -> alive / active
    4 rx10 >= TRAFFIC_MIN -> alive / traffic (WireGuard keepalives and handshakes stay far below this threshold)
    5 one or two sites answered -> unknown / partial; keep the current carrier and renew its evidence before expiry
    6 all six sites failed on the network and RX is known -> dead
    7 a13-150 M1: no site was reached for want of an address (the module DNS goes through this very tunnel, so a dead one never gives
      any), the known addresses the ping asks timed out over HTTPS too, and the tunnel received NOTHING for RX_WIN s and since the check
      began -> dead. One byte received, one address that answers in any way, a check that failed for another reason = no such verdict
    8 otherwise -> unknown, need_sites
  «active» counts everywhere a ping answer counts (the answer window, a bridge-back, a reserve); «traffic» only keeps the tunnel in the
  role it has (the daemon marks the probe passive without the cap).
web_script(dev, dns_port, tmo) -> the shell command for the six parallel requests; web_parse(text) -> {'ok', 'net', 'asked'} | None"""
import re

import ov_import
import ov_stops

# (host, path, expected status, the exact body of a 200 page - a captive page answers 200 too)
SITES = (('nmcheck.gnome.org', '/check_network_status.txt', '200', 'NetworkManager is online'),
         ('firefox-portal-detection.com', '/generate_204', '204', ''),
         ('fedoraproject.org', '/static/hotspot.txt', '200', 'OK'),
         ('cp.cloudflare.com', '/generate_204', '204', ''),
         ('captive.apple.com', '/hotspot-detect.html', '200', '<HTML><HEAD><TITLE>Success</TITLE></HEAD><BODY>Success</BODY></HTML>'),
         ('www.msftconnecttest.com', '/connecttest.txt', '200', 'Microsoft Connect Test'))
SITE_QUORUM = 3
DNS_GRACE = 120  # seconds after the positive TTL, in memory only
DNS_TTL_MAX = 3600
WEB_TMO = 3  # seconds per site, checked in parallel
WEB_FRESH = 12  # s from its start, renewed at half age to allow time for a check before the result expires.
# A newer result replaces it at once. Keep the lifetime within the ping window so stale evidence cannot move the LAN.
WAIT_MAX = 30  # s: a verdict waits at most this long for the sites (then the old rule)
TRAFFIC_EVERY = 120  # s: with silent pings and a tunnel alive by its traffic the sites are checked this often (diagnostic, no verdict)
TRAFFIC_MIN = 1024  # bytes of transport data over 10 s
RX_WIN = 10  # s: the window of rx10
ADDR_MIN = 2  # a13-150 M1: known addresses that must all time out (the pair's ping targets: two independent operators)
HS_FRESH = ov_stops.val('hs_fresh')  # s: WireGuard rekeys every ~120 s; older = no session (ONE table, as ov_ctl - glm53 R2)
DEV = re.compile(r'^[A-Za-z0-9_.-]{1,15}\Z')
LINE = re.compile(r'^W ([a-z0-9.-]+) ([0-9a-z]+)$')
# curl exit codes of a NETWORK failure (no connection / timeout / TLS / empty or broken reply) = the site did not answer; any other code
# (no such device, a bad option, the size limit, ...) is a failure of the check itself = «err»
NET_FAIL = (7, 28, 35, 52, 55, 56)
TEMPLATE = ("( reply=$(dig +noall +comments +answer +time=1 +tries=1 @127.0.0.1 -p @PORT@ @HOST@ A 2>/dev/null); "
            "set -- $(printf '%s\\n' \"$reply\" | awk '$4==\"A\" && $2 ~ /^[0-9]+$/ && $5 ~ /^[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+$/ { print $5,$2; exit }'); "
            "ip=${1-}; ttl=${2-}; port=80; scheme=http; "
            "if [ -z \"$ip\" ]; then case \"$reply\" in *'status: NXDOMAIN,'*|*'status: NOERROR,'*) echo 'N @HOST@' ;; "
            "*) ip='@CACHED@'; port=443; scheme=https ;; esac; fi; "
            "if [ -n \"$ip\" ]; then r=$(curl -q -s -m @TMO@ --max-filesize 65536 --noproxy '*' -w '\\n%{http_code}' --interface 'if!@DEV@' "
            "--resolve @HOST@:$port:$ip $scheme://@HOST@@PATH@ 2>/dev/null); e=$?; case $e in 0) c=$(printf '%s\\n' \"$r\" | tail -n 1); "
            "[ -n \"$c\" ] || c=err;@CHK@ ;; @NET@) c=000 ;; *) c=err ;; esac; "
            "if [ \"$port\" = 443 ]; then if [ \"$c\" = '@WANT@' ]; then echo 'H @HOST@'; else c=dns; fi; "
            "elif [ \"$c\" = '@WANT@' ]; then echo \"D @HOST@ $ip $ttl\"; fi; else c=dns; fi; echo \"W @HOST@ ${c:-err}\" ) &")
# a13-150: HTTPS to an address the ping already asks (its certificate names the address): needs no DNS. 28 = no reply at all (M1: the only
# outcome that is evidence of a dead tunnel); 0 = a reply with a valid certificate, any status (F16: addr_proven)
ADDR_TEMPLATE = ("( curl -q -s -o /dev/null -m @TMO@ --noproxy '*' --interface 'if!@DEV@' https://@IP@/ 2>/dev/null; echo \"A @IP@ $?\" ) &")
ADDR_LINE = re.compile(r'^A ([0-9.]+) ([0-9]+)$')
CHK = (" [ \"$c\" = 200 ] && { b=$(printf '%s\\n' \"$r\" | sed '$d' | tr -d '\\r\\n'); [ \"$b\" = '@BODY@' ] || c=body; };")


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


def judge(ev):
    ev = ev if isinstance(ev, dict) else {}
    s = ev.get('sites') if isinstance(ev.get('sites'), dict) else None

    def out(verdict, kind, why, need=False):
        return {'verdict': verdict, 'kind': kind, 'need_sites': need, 'why': why}
    if ev.get('wan') is False:
        return out('unknown', None, 'wan')
    if ev.get('ping') is True:
        return out('alive', 'active', 'ping')
    answered = s['ok'] if s is not None and s.get('asked') == len(SITES) and _num(s.get('ok')) else 0
    if SITE_QUORUM <= answered <= len(SITES):
        return out('alive', 'active', 'sites')
    # trio 07.12 (dsflash F4, glm53 R2): an UNKNOWN handshake age (the clock not synced yet) does not veto the data - handshakes alone
    # never reach TRAFFIC_MIN; a KNOWN old / impossible age does
    # all-variants 2 (dsflash F1, the owner's rule «трафик идёт - туннель не может быть нерабочим»): data arriving is alive whatever
    # the measured handshake age says - WireGuard takes no data without a live session (Reject-After-Time 180 s), so >= 1 KB of it with
    # an «old» age means the age is the stale number, never the tunnel
    if _num(ev.get('rx10')) and ev['rx10'] >= TRAFFIC_MIN:
        return out('alive', 'traffic', 'traffic')
    if 0 < answered < SITE_QUORUM:
        return out('unknown', 'partial', 'sites-partial')
    if s is not None and s.get('asked') == len(SITES) and s.get('net') == len(SITES) and s.get('ok') == 0 and _num(ev.get('rx10')):
        return out('dead', None, 'sites')  # every site failed on the network and the data window is known
    if s is not None and s.get('asked') == len(SITES) and s.get('ok') == 0 and s.get('net', 0) + s.get('dns', 0) == len(SITES) \
            and s.get('addr', 0) >= ADDR_MIN and s.get('addr_net') == s['addr'] and _num(ev.get('rx10')) and ev['rx10'] == 0 \
            and _num(ev.get('quiet')) and _num(ev.get('age')) and ev['quiet'] >= max(RX_WIN, ev['age']):
        return out('dead', None, 'address')  # a13-150 M1: nothing at all comes back through this tunnel (rule 7)
    # trio 07.12 (Codex F02 / dsflash F3): a complete check that proved nothing (dns / err / body / a mix) asks for the next one too - the
    # controller's WAIT_MAX bounds the wait, never the chance of an inconclusive answer
    return out('unknown', None, 'tx' if ev.get('txnorx') else 'silent', need=True)


def web_script(dev, dns_port, tmo=WEB_TMO, cached=None, only=None, addrs=None):
    """every site at once through `dev`: its address from the module DNS ONLY (127.0.0.1#dns_port: through the pair tunnels; never the
    router resolver - that one asks over the WAN), or a recent positive address from the same probe path during a DNS failure.
    A fresh DNS address uses HTTP as before. A cached address requires a fresh, certificate-verified HTTPS response.
    W is the site result, D learns an address, N discards an address and H records a successful cache hit.
    000 = the site did not answer (a network failure), err = the check itself failed, dns = no address, body = a 200 page that is not
    the site's own. Run by `sh -s` (the text on stdin: an argv with a quote is refused by ov_exec).
    addrs (a13-150 M1, the judge's own check): the tunnel's ping targets, the first ADDR_MIN are asked over HTTPS too: A <address> <curl's code>."""
    if not DEV.match(str(dev or '')) or not _num(dns_port):
        return None
    if only is not None and not (_num(only) and 0 <= only < len(SITES) and int(only) == only):
        return None
    parts = []
    for host, path, _want, body in (SITES if only is None else (SITES[int(only)],)):
        chk = CHK.replace('@BODY@', body) if body else ''
        address = ov_import.ipv4((cached or {}).get(host)) or ''
        parts.append(TEMPLATE.replace('@CHK@', chk).replace('@PORT@', str(int(dns_port))).replace('@TMO@', str(int(tmo)))
                     .replace('@DEV@', dev).replace('@PATH@', path).replace('@NET@', '|'.join(str(x) for x in NET_FAIL))
                     .replace('@CACHED@', address).replace('@WANT@', _want).replace('@HOST@', host))
    for ip in list(dict.fromkeys(x for x in addrs or [] if ov_import.ipv4(x)))[:ADDR_MIN]:
        parts.append(ADDR_TEMPLATE.replace('@TMO@', str(int(tmo))).replace('@DEV@', dev).replace('@IP@', ip))
    return ' '.join(parts) + ' wait\n'


def web_parse(text, only=None):
    """-> {'ok': sites that gave their own page, 'net': sites that failed on the network, 'asked': 6, 'dns': sites without an address
    (only when > 0), 'cache_hits', 'addr' / 'addr_net': known addresses asked / without any reply (only when asked), 'addr_ok': replied with a valid certificate (> 0)} | None (not every site
    reported once,
    or one site reported twice differently: the check did not run - unknown). only = the index of the one site of a light check
    (ov_online): asked 1, every other site's line is ignored"""
    if only is not None and not (_num(only) and 0 <= only < len(SITES) and int(only) == only):
        return None
    want = {h: w for h, _p, w, _m in (SITES if only is None else (SITES[int(only)],))}
    seen, hits, addr, bad = {}, set(), {}, set()
    for ln in str(text or '').splitlines():
        m = LINE.match(ln.strip())
        if m and m.group(1) in want:
            if m.group(1) in seen and seen[m.group(1)] != m.group(2):
                return None
            seen[m.group(1)] = m.group(2)
        elif ln.startswith('H ') and ln[2:] in want:
            hits.add(ln[2:])
        elif ADDR_LINE.match(ln.strip()):
            a = ADDR_LINE.match(ln.strip())
            addr[a.group(1)] = a.group(2) == '28' and addr.get(a.group(1), True)
            if a.group(2) != '0':
                bad.add(a.group(1))
    if len(seen) < len(want):
        return None
    out = {'ok': sum(1 for h, c in seen.items() if c == want[h]), 'net': sum(1 for c in seen.values() if c == '000'),
           'asked': len(want)}
    cache_hits = sum(seen[h] == want[h] for h in hits)
    if cache_hits:
        out['cache_hits'] = cache_hits
    dns = sum(1 for c in seen.values() if c == 'dns')  # a13-137 F2: sites never tried through the tunnel (no address): only when some
    if dns:
        out['dns'] = dns
    if addr:
        out['addr'], out['addr_net'] = len(addr), sum(addr.values())
        if len(addr) > len(bad):  # a13-152: addresses that replied over HTTPS with a valid certificate (ov_online.note)
            out['addr_ok'] = len(addr) - len(bad)
    return out


def addr_proven(text):
    """a13-150 F16: every site that did not open had no usable address (the DNS answered nothing at all) and BOTH known addresses replied through
    the tunnel over HTTPS with a valid certificate -> True. Only for the case ov_main.App.pin_case names"""
    s = web_parse(text)
    ips = [ln.split() for ln in text.splitlines() if ADDR_LINE.match(ln.strip())]
    return s is not None and s.get('dns', 0) + s['ok'] == len(SITES) and not re.search(r'(?m)^N ', text) and len({x[1] for x in ips}) >= ADDR_MIN \
        and all(x[2] == '0' for x in ips)


def dns_learn(text, now):
    """Learn only positive records emitted after successful fresh-address probes."""
    hosts = {site[0] for site in SITES}
    out = {}
    for line in text.splitlines():
        m = re.fullmatch(r'D ([a-z0-9.-]+) ([0-9.]+) ([0-9]{1,10})', line)
        if m and m[1] in hosts and ov_import.ipv4(m[2]) and int(m[3]) > 0:
            out[m[1]] = (m[2], now, min(int(m[3]), DNS_TTL_MAX) + DNS_GRACE)
    return out


def dns_cached(entry, key, now):
    if not entry or entry['key'] != key:
        return {}
    return {host: ip for host, (ip, start, lifetime) in entry['hosts'].items() if 0 <= now-start < lifetime}


def dns_fresh(last, now):
    """how many sites have an address some tunnel learned within its lifetime (a site that does not open there is evidence)"""
    return sum(1 for _ip, start, lifetime in (last or {}).values() if 0 <= now - start < lifetime)


def dns_known(last, entry, key, now):
    """a13-150 F16: the addresses a check may fall back to when the DNS gives no answer: the tunnel's own recent ones, else the last one any
    tunnel learned (last {host: (address, start, lifetime)}, one per site, used past its lifetime too). With the main provider dead the module DNS reaches no server, so a
    reserve on a new server had no address and never got a «yes». A stale address can only miss: the reply counts over verified HTTPS."""
    return dict({h: x[0] for h, x in (last or {}).items()}, **dns_cached(entry, key, now))


def dns_forget(text, entry, key):
    if entry and entry['key'] == key:
        for line in text.splitlines():
            if line.startswith('N '):
                entry['hosts'].pop(line[2:], None)
