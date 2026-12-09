# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Ф3: lanes - target lists, our own nft sets, the lane resolver's DNS packets (pure). Lua twin:
lua/ov_lanes.lua (shared cases tests/ov_cases_f3.json).

A lane = a channel with its own tunnel, its own server list and probes; its targets come from the GL list file
(route_policy to_list_external) and from the lane resolver:
- networks of the list (IPv4 / CIDR) go into the interval set `lane_<set>_n`, refilled in ONE atomic nft transaction
  (`flush set` + `add element` in one `nft -f`: the packet path never sees an empty set) - no DNS restart (W7);
- domains of the list are answered by the module's own lane resolver (ov_lanedns): it asks ONLY through the lane tunnel
  (C-2) and puts every A answer into the timeout set `lane_<set>` BEFORE the client gets the answer; the element timeout is
  max(TTL, ttl_min) + grace (the client keeps the address a little longer than the TTL). A domain change = a new resolver
  configuration file and a servers-file SIGHUP of the module dnsmasq, never a restart.
- LAN / local / private networks NEVER go into a lane (wish N4): refused here (list and answers) and excluded again by
  the nft mark rule (ov_plan.nft_text), and the suppress rule 5200 sends every local subnet through main first.
The element refresh `add` + `delete` + `add ... timeout` runs in ONE transaction: a re-added element gets the new timeout
without a moment in which the address is missing from the set (kernel lab Ф3)."""
import re

import ov_stops as S

NFT_TABLE = 'homensai_ov'
LANE_SPORT_BASE = 5360   # the lane resolver asks upstream from 5360 + lane number (the nft output chain marks it)
MAX_NETS = 2048
MAX_DOMAINS = 512
MIN_PREFIX = 8           # a list entry broader than /8 is refused (a /0 would put the whole internet into the lane)
TTL_CAP = 86400
CHARACTERS = ('normal', 'stable', 'fast')
# never into a lane: this network, private, CGNAT, loopback, link-local, IETF protocol assignments, private 172.16/12,
# 192.168/16, benchmark, multicast + reserved + broadcast
PRIVATE = (('0.0.0.0', 8), ('10.0.0.0', 8), ('100.64.0.0', 10), ('127.0.0.0', 8), ('169.254.0.0', 16),
           ('172.16.0.0', 12), ('192.0.0.0', 24), ('192.168.0.0', 16), ('198.18.0.0', 15), ('224.0.0.0', 3))
LABEL = re.compile(r'[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\Z')
SETNAME = re.compile(r'[A-Za-z0-9_]{1,31}\Z')


def ip_int(s):
    """'a.b.c.d' (no leading zeros) -> int, else None."""
    if not isinstance(s, str):
        return None
    parts = s.split('.')
    if len(parts) != 4:
        return None
    n = 0
    for p in parts:
        if not re.match(r'(0|[1-9][0-9]{0,2})\Z', p) or int(p) > 255:
            return None
        n = n * 256 + int(p)
    return n


def int_ip(n):
    return '%d.%d.%d.%d' % ((n // 16777216) % 256, (n // 65536) % 256, (n // 256) % 256, n % 256)


def _span(prefix):
    return 2 ** (32 - prefix)


def _private_ranges():
    out = []
    for base, pre in PRIVATE:
        b = ip_int(base)
        out.append((b, b + _span(pre) - 1))
    return out


PRIVATE_RANGES = _private_ranges()


def private(start, end):
    """True when [start, end] touches any network that must never go into a lane."""
    for a, b in PRIVATE_RANGES:
        if start <= b and end >= a:
            return True
    return False


def net(token):
    """'a.b.c.d' or 'a.b.c.d/n' (n MIN_PREFIX..32) -> [start, end] (aligned to the prefix) or None."""
    if not isinstance(token, str):
        return None
    ip, sep, pre = token.partition('/')
    n = ip_int(ip)
    if n is None:
        return None
    if not sep:
        return [n, n]
    if not re.match(r'[0-9]{1,2}\Z', pre) or not MIN_PREFIX <= int(pre) <= 32:
        return None
    size = _span(int(pre))
    start = n - n % size
    return [start, start + size - 1]


def domain(token):
    """A lane domain: lower case, no trailing dot, at least two labels, every label valid -> text or None."""
    if not isinstance(token, str):
        return None
    d = token.lower()
    if d.startswith('*.'):
        d = d[2:]
    if d.endswith('.'):
        d = d[:-1]
    if len(d) < 3 or len(d) > 253 or re.match(r'[0-9.]+\Z', d):
        return None
    labels = d.split('.')
    if len(labels) < 2 or not all(LABEL.match(l) for l in labels):
        return None
    return d


def merge(nets):
    """Sorted, overlapping/adjacent ranges joined (an nft interval set refuses overlapping elements)."""
    out = []
    for a, b in sorted([list(x) for x in nets]):
        if out and a <= out[-1][1] + 1:
            if b > out[-1][1]:
                out[-1][1] = b
        else:
            out.append([a, b])
    return out


def range_text(a, b):
    """A CIDR when [a, b] is one aligned block, else 'a-b'."""
    size = b - a + 1
    pre = 32
    while pre > 0 and _span(pre) < size:
        pre -= 1
    if _span(pre) == size and a % size == 0:
        return int_ip(a) if pre == 32 else '%s/%d' % (int_ip(a), pre)
    return '%s-%s' % (int_ip(a), int_ip(b))


def parse_list(text):
    """The GL list file -> {'nets': merged [[a, b]], 'domains': sorted unique, 'refused': first 20 refused entries,
    'refused_n': all refused}. Separators: new line, space, comma; comments '#' and ';'. Private/local networks and
    broad prefixes are refused (never into a lane)."""
    nets, doms, refused = [], [], []
    n_ref = 0
    for line in (text if isinstance(text, str) else '').split('\n'):
        line = re.split(r'[#;]', line, 1)[0]
        for tok in re.split(r'[\s,]+', line):
            if not tok:
                continue
            r = net(tok) if re.match(r'[0-9./]+\Z', tok) else None
            d = None if r is not None or re.match(r'[0-9./]+\Z', tok) else domain(tok)
            if r is not None and not private(r[0], r[1]) and len(nets) < MAX_NETS:
                nets.append(r)
            elif d is not None and len(doms) < MAX_DOMAINS:
                if d not in doms:
                    doms.append(d)
            else:
                n_ref += 1
                if len(refused) < 20:
                    refused.append(tok[:64])
    return {'nets': merge(nets), 'domains': sorted(doms), 'refused': refused, 'refused_n': n_ref}


LIST_TEXT_MAX = 48000  # -81: an address list sent by the page (the RPC request is at most 64 KiB)
LIST_BAD_SHOWN = 20


def check_list(text):
    """-81 the owner's address list of a lane, strictly checked -> {'items': canonical entries in the given order, 'domains': n, 'nets': n,
    'dup': dropped repeats, 'bad': first LIST_BAD_SHOWN [line, why], 'bad_n'}. why: form (neither a domain nor an IPv4 / CIDR) | local (a
    private / local network) | broad (wider than /8) | limit (more than MAX_DOMAINS / MAX_NETS). Same separators and comments as
    parse_list; ASCII only (an IDN goes as punycode)."""
    items, seen, bad = [], set(), []
    n = {'domains': 0, 'nets': 0}
    dup = bad_n = 0
    for i, line in enumerate((text if isinstance(text, str) else '').split('\n'), 1):
        for tok in re.split(r'[ \t\r\f\v,]+', re.split(r'[#;]', line, 1)[0]):
            if not tok:
                continue
            why, v, kind = None, None, 'domains'
            if re.match(r'[0-9./]+\Z', tok):
                kind = 'nets'
                r = net(tok)
                m = re.match(r'([0-9.]+)/([0-9]{1,2})\Z', tok)
                if r is None:
                    why = 'broad' if m and ip_int(m.group(1)) is not None and int(m.group(2)) < MIN_PREFIX else 'form'
                elif private(r[0], r[1]):
                    why = 'local'
                else:
                    v = range_text(r[0], r[1])
            else:
                v = domain(tok) if all(ord(c) < 128 for c in tok) else None
                why = 'form' if v is None else None
            if why is None and v in seen:
                dup += 1
                continue
            if why is None and n[kind] >= (MAX_NETS if kind == 'nets' else MAX_DOMAINS):
                why = 'limit'
            if why is None:
                seen.add(v)
                items.append(v)
                n[kind] += 1
            else:
                bad_n += 1
                if len(bad) < LIST_BAD_SHOWN:
                    bad.append([i, why])
    return {'items': items, 'domains': n['domains'], 'nets': n['nets'], 'dup': dup, 'bad': bad, 'bad_n': bad_n}


def list_rev(source, items):
    """-81 the revision of a lane list (the same on both twins; change detection, not security): '<source>:<length + djb2>'."""
    return source + ':' + text_hash(source + '\n' + '\n'.join(items))


def text_hash(text):
    data = text.encode('utf-8')
    h = 5381
    for b in data:
        h = (h * 33 + b) % 4294967296
    return '%04x%04x%04x' % (len(data) % 65536, h // 65536, h % 65536)


def set_names(setname):
    """-> (timeout set of the resolver, interval set of the list networks)."""
    return 'lane_' + setname, 'lane_' + setname + '_n'


def nets_fill_text(setname, nets):
    """ONE nft transaction: the interval set gets exactly the list networks (flush + add, atomic)."""
    s = set_names(setname)[1]
    lines = ['flush set inet %s %s' % (NFT_TABLE, s)]
    if nets:
        lines.append('add element inet %s %s { %s }' % (NFT_TABLE, s, ', '.join(range_text(a, b) for a, b in nets)))
    return '\n'.join(lines) + '\n'


def element_timeout(ttl, ttl_min, grace):
    t = ttl if isinstance(ttl, int) and not isinstance(ttl, bool) and ttl > 0 else 0
    lo = ttl_min if isinstance(ttl_min, int) and not isinstance(ttl_min, bool) and ttl_min > 0 else 0
    g = grace if isinstance(grace, int) and not isinstance(grace, bool) and grace > 0 else 0
    return min(max(t, lo) + g, TTL_CAP) or 1


def addr_fill_text(setname, items):
    """items [[ip, timeout s]] -> ONE nft transaction per answer: add (exists or new) + delete + add with the new timeout,
    so a known address gets its timeout refreshed and is never missing from the set. Private addresses are skipped."""
    s = set_names(setname)[0]
    lines = []
    seen = []
    for ip, tmo in items:
        n = ip_int(ip)
        if n is None or private(n, n) or ip in seen:
            continue
        seen.append(ip)
        lines.append('add element inet %s %s { %s }' % (NFT_TABLE, s, ip))
        lines.append('delete element inet %s %s { %s }' % (NFT_TABLE, s, ip))
        lines.append('add element inet %s %s { %s timeout %ds }' % (NFT_TABLE, s, ip, max(1, min(int(tmo), TTL_CAP))))
    return '\n'.join(lines) + '\n' if lines else ''


def lane_sport(mark):
    """The resolver's upstream source port of a lane = LANE_SPORT_BASE + lane number (the mark's byte)."""
    if not isinstance(mark, str) or not re.match(r'0x[0-9a-fA-F]{1,8}\Z', mark):
        return None
    return LANE_SPORT_BASE + (int(mark, 16) // 65536) % 256


def _ips(v, default):
    if isinstance(v, list) and v and all(isinstance(x, str) and ip_int(x) is not None for x in v):
        return list(v)[:4]
    return list(default)


# owner 23.11: the product's returns of a lane to its home country per character (Help «Характеры полос»): 15 / 5 / 2 min
CHAR_RETURN = S.val('lane_return')  # a12-73: from ov_stops


def lane_cfg(lanes, setname, defaults):
    """The user settings of one lane (settings 'lanes': {set: {...}}) over the defaults; a wrong value -> the default.
    character: 'normal' (default) | 'stable' (Строгая: the same country only, one more failure to confirm) | 'fast'
    (Быстрая: one failure less); other_country: another country when the own country has no live server - allowed only
    for normal/fast, default ON like the product (owner 23.11, the stage-V test behaves LIKE THE PRODUCT; 'stable' never;
    a lane's explicit false keeps it in its own country); probe_targets / dns_servers: the lane's own; return_after: s on a
    foreign server before a home server is tried again (0 = never); not set = per character like the product (CHAR_RETURN:
    stable 15 / normal 5 / fast 2 min; a defaults value > 0 (setting lane_return_after) replaces that); other_protocol (default OFF = as before, owner 23.11): when
    nothing is left inside the lane's channel it may move to a channel member of ANOTHER protocol."""
    d = defaults if isinstance(defaults, dict) else {}
    x = lanes.get(setname) if isinstance(lanes, dict) else None
    x = x if isinstance(x, dict) else {}
    ch = x.get('character') if x.get('character') in CHARACTERS else 'normal'
    oc = x.get('other_country') if isinstance(x.get('other_country'), bool) else True  # owner 23.11: ON like the product
    ra = x.get('return_after')
    if not (isinstance(ra, (int, float)) and not isinstance(ra, bool) and ra >= 0):
        dd = d.get('return_after')
        ra = dd if isinstance(dd, (int, float)) and not isinstance(dd, bool) and dd > 0 else CHAR_RETURN[ch]
    op = x.get('other_protocol') if isinstance(x.get('other_protocol'), bool) else False  # owner 23.11: default = as before
    return {'character': ch, 'other_country': oc and ch != 'stable', 'other_protocol': op,
            'probe_targets': _ips(x.get('probe_targets'), d.get('probe_targets') or []),
            'dns_servers': _ips(x.get('dns_servers'), d.get('dns_servers') or []), 'return_after': ra}


def match_lane(qname, lanes):
    """qname -> the set name of the lane whose domain is its longest suffix match, or None.
    lanes: [{'set', 'domains'}]."""
    if not isinstance(qname, str):
        return None
    q = qname.lower().rstrip('.')
    best, blen = None, -1
    for l in lanes:
        for d in l.get('domains') or []:
            if (q == d or q.endswith('.' + d)) and len(d) > blen:
                best, blen = l['set'], len(d)
    return best


# ---------------------------------------------------------------------------------------------------------------------
# DNS packets (RFC 1035): only what the lane resolver needs. Bytes in Python, strings in Lua; the shared cases use hex.
# ---------------------------------------------------------------------------------------------------------------------
def _u16(b, i):
    return b[i] * 256 + b[i + 1]


def _name(b, i):
    """-> (name, offset after the name in the original position) or (None, None); compression pointers followed, at most
    64 jumps/labels."""
    labels, end, jumps = [], None, 0
    while True:
        if i >= len(b) or jumps > 64:
            return None, None
        n = b[i]
        if n == 0:
            return '.'.join(labels).lower(), (end if end is not None else i + 1)
        if n >= 192:
            if i + 1 >= len(b):
                return None, None
            if end is None:
                end = i + 2
            i = (n - 192) * 256 + b[i + 1]
            jumps += 1
            continue
        if n > 63 or i + 1 + n > len(b):
            return None, None
        labels.append(b[i + 1:i + 1 + n].decode('ascii', 'replace'))
        i += 1 + n
        jumps += 1


def parse_query(b):
    """-> {'id', 'qname', 'qtype'} of a standard query with one question, or None."""
    if not isinstance(b, (bytes, bytearray)) or len(b) < 17:
        return None
    flags = _u16(b, 2)
    if flags & 0x8000 or (flags >> 11) & 15 != 0 or _u16(b, 4) != 1:
        return None
    name, i = _name(b, 12)
    if name is None or i + 4 > len(b):
        return None
    return {'id': _u16(b, 0), 'qname': name, 'qtype': _u16(b, i)}


def _question(b):
    """-> (raw question bytes in lower case, offset after the question) of a message with exactly one question, or None.
    a12-97 SEC-01: the question is compared as raw bytes (ASCII case folded, compression pointers are not followed - a question
    never needs one), so both twins decide alike for any byte."""
    if not isinstance(b, (bytes, bytearray)) or len(b) < 12 or _u16(b, 4) != 1:
        return None
    i = 12
    while True:
        if i >= len(b):
            return None
        n = b[i]
        if n == 0:
            i += 1
            break
        if n > 63:
            return None
        i += 1 + n
    if i + 4 > len(b):
        return None
    return bytes(b[12:i + 4]).lower(), i + 4


CHAIN_MAX = 16  # CNAME links followed from the question name


def answers(b, query=None):
    """A response -> {'id', 'rcode', 'a': [[ip, ttl]]} (class IN type A of the answer section), or None.
    a12-97 SEC-01 (security review of -96): with `query` (the query this answer is for) the response must carry exactly that
    question (name, type, class) - otherwise None - and only the A records whose owner is the question name or a name the
    CNAME records of the answer lead to from it (at most CHAIN_MAX links) are returned: a record for any other name never
    reaches the lane set."""
    if not isinstance(b, (bytes, bytearray)) or len(b) < 12:
        return None
    flags = _u16(b, 2)
    if not flags & 0x8000:
        return None
    want = None
    if query is not None:
        q, a = _question(query), _question(b)
        if q is None or a is None or q[0] != a[0]:
            return None
        want, _i = _name(query, 12)
        if want is None:
            return None
    qd, an = _u16(b, 4), _u16(b, 6)
    i = 12
    for _ in range(qd):
        _n, i = _name(b, i)
        if i is None or i + 4 > len(b):
            return None
        i += 4
    recs, cnames = [], []
    for _ in range(an):
        owner, i = _name(b, i)
        if i is None or i + 10 > len(b):
            return None
        typ, cls = _u16(b, i), _u16(b, i + 2)
        ttl = ((b[i + 4] * 256 + b[i + 5]) * 256 + b[i + 6]) * 256 + b[i + 7]
        rdlen = _u16(b, i + 8)
        i += 10
        if i + rdlen > len(b):
            return None
        if typ == 1 and cls == 1 and rdlen == 4:
            recs.append([owner, '%d.%d.%d.%d' % (b[i], b[i + 1], b[i + 2], b[i + 3]), ttl if ttl < 2 ** 31 else 0])
        elif typ == 5 and cls == 1 and want is not None:
            target, _e = _name(b, i)
            if target is not None:
                cnames.append([owner, target])
        i += rdlen
    if want is None:
        out = [[ip, ttl] for _o, ip, ttl in recs]
    else:
        chain = [want]
        for _ in range(CHAIN_MAX):
            nxt = [t for o, t in cnames if o in chain and t not in chain]
            if not nxt:
                break
            chain.append(nxt[0])
        out = [[ip, ttl] for o, ip, ttl in recs if o in chain]
    return {'id': _u16(b, 0), 'rcode': flags & 15, 'a': out}


def with_id(b, qid):
    return bytes([(qid // 256) % 256, qid % 256]) + bytes(b[2:])


def error_reply(query, rcode):
    """A reply to `query` with only its question and rcode (2 SERVFAIL: the lane set could not be filled - fail closed;
    5 REFUSED: not a lane domain)."""
    q = parse_query(query)
    if q is None:
        return None
    _n, i = _name(query, 12)
    rd = query[2] & 1
    return bytes(query[0:2]) + bytes([0x80 | rd, 0x80 | rcode, 0, 1, 0, 0, 0, 0, 0, 0]) + bytes(query[12:i + 4])


def resolver_conf(lanes, port, ttl_min, grace):
    """The lane resolver configuration (RAM file lanedns.json; the resolver re-reads it when it changes - no restart).
    lanes: [{'set', 'domains', 'servers', 'sport'}] (only lanes with domains)."""
    return {'port': port, 'ttl_min': ttl_min, 'grace': grace,
            'lanes': [{'set': l['set'], 'domains': list(l['domains']), 'servers': list(l['servers']), 'sport': l['sport']}
                      for l in lanes if l.get('domains') and SETNAME.match(l.get('set') or '')]}
