# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Ф1: the LIVE kernel -> the plan's `observed` form (pure parsers). Lua twin: lua/ov_kernel.lua.

The executor reads (each one child process, argv lists, read-only):
  'wg'     `wg show all dump`              (the private key column of an interface line is dropped HERE, never kept)
  'addr'   `ip -j addr show`               (links: name, mtu, UP flag, IPv4 addresses)
  'routes' `ip -j -4 route show table all` (only our tables 5200..5299: device default routes and blackholes)
  'rules'  `ip -j -4 rule show`            (only our priorities 5200..5299; a13-137: only the shapes of ours, a foreign rule apart)
  'nft'    `nft list table inet homensai_ov` (None = the table does not exist). a72c B5: the PLAIN text listing (GL 4.11.0
           ships nftables-nojson: `nft -j` fails with "JSON support not compiled-in"); the old JSON form is still read when
           the text starts with `{` (the shared cases of the earlier stages)
  'ipt'    a72c B7: `iptables-save -t nat` (only when the firewall backend is iptables; None otherwise)
observe(raw, model, idpub, hint) -> {'code', 'observed', 'handshakes': {dev: {pub: unix}}, 'leak_packets'}
  Only OUR objects are read (devices ovwN, our tables/priorities, our nft table): nothing else is ever planned against.
  idpub: {identity id: its public key} (the executor derives it once with `wg pubkey`, the key goes through stdin).
  hint:  {'nft_texts': [texts this module applied or was applying], 'peers': [peers of the last record]}:
         - the kernel cannot give back our nft TEXT; when the live table allows exactly the devices and lane sets of one
           candidate text, that text is the observed one; otherwise observed nft = None, so the next plan re-applies the
           whole text (`add table` + `flush chain` is idempotent on an existing table) - never a guess;
         - the kernel shows an endpoint as IP:port; a host NAME of the record is kept when the same peer has the same port.
  A read that cannot be parsed -> code VPN-OWN-033 and observed None: no plan is built from a half-read kernel (A-4).
Lessons: A-4/B-1/B-3 (truth = the kernel, not a journal phase name), D-6 (named fields, never by position)."""
import json
import re

import ov_codes
import ov_import

DEV = re.compile(r'ovw[0-9]{1,2}\Z')
# stage G part 3: an OpenVPN device of ours (ovoN / its MBB twin). Its link and process belong to the OpenVPN
# executor (ov_ovrun), never to a plan: only a route on it in our table is ours, never foreign
OVPN_DEV = re.compile(r'ovo[0-9]{1,2}\Z')
TABLE_MIN, TABLE_MAX = 5200, 5299
NFT_TABLE = 'homensai_ov'
BLACKHOLE_METRIC = 65535
RT_PROTO = '199'  # = ov_plan.RT_PROTO (stage A: our routes carry this proto)
HS_LINE = re.compile(r'^add rule inet homensai_ov raw .* comment "hv_ov_hs72 ([0-9.]+)"$', re.M)  # stage A (T3)
SET_LINE = re.compile(r'^add set inet homensai_ov (lane_[A-Za-z0-9_]+) ', re.M)
ACCEPT_LINE = re.compile(r'^add rule inet homensai_ov forward iifname "br-lan" oifname \{ ([^}]*) \} accept$', re.M)
LOCAL_LINE = re.compile(r'^add rule inet homensai_ov forward iifname "br-lan" oifname \{ ([^}]*) \} accept comment '
                        r'"hv_ov_local"$', re.M)
DNS_LINE = re.compile(r'^add rule inet homensai_ov dstnat iifname "br-lan" udp dport 53 counter redirect to :([0-9]+)$', re.M)
# a72c B5: the plain `nft list table` text (nftables 0.9.x prints one rule per line, a counter as `counter packets N bytes M`)
T_SET = re.compile(r'^\s*set (lane_[A-Za-z0-9_]+) \{\s*$')
T_CHAIN = re.compile(r'^\s*chain ([a-z_0-9]+) \{\s*$')
T_DEVS = r'(\{[^}]*\}|"[^"]*")'
T_ACCEPT = re.compile(r'^iifname "br-lan" oifname ' + T_DEVS + r' (?:counter packets [0-9]+ bytes [0-9]+ )?accept(?: comment "([^"]*)")?$')
T_LEAK = re.compile(r'^iifname "br-lan" (?:counter packets ([0-9]+) bytes [0-9]+ )?drop comment "hv_ov_leak"$')
T_MARKED = re.compile(r' ip daddr @(lane_[A-Za-z0-9_]+) meta mark set ')
T_SPORT = re.compile(r'^udp sport ([0-9]+) meta mark set ')
T_HS72 = re.compile(r' comment "hv_ov_hs72 ([0-9.]+)"$')
T_DNS = re.compile(r'^iifname "br-lan" udp dport 53 (?:counter packets [0-9]+ bytes [0-9]+ )?redirect to :([0-9]+)$')
T_MASQ = re.compile(r'^oifname ' + T_DEVS + r' (?:counter packets [0-9]+ bytes [0-9]+ )?masquerade$')
T_SPOOF = re.compile(r'^ip daddr ([0-9.]+) iifname != ' + T_DEVS + r' .*comment "hv_ov_spoof"$')
MARK_LINE = re.compile(r'^add rule inet homensai_ov prerouting .* ip daddr @(lane_[A-Za-z0-9_]+) meta mark set ', re.M)
MASQ_LINE = re.compile(r'^add rule inet homensai_ov postrouting oifname \{ ([^}]*) \} masquerade$', re.M)
SPOOF_LINE = re.compile(r'^add rule inet homensai_ov raw ip daddr ([0-9.]+) iifname != \{ ([^}]*) \} fib saddr type != local '
                        r'counter drop comment "hv_ov_spoof"$', re.M)
DENY_LINE = re.compile(r'^add rule inet homensai_ov input .*\b(udp|tcp) dport 53 counter drop comment "(hv_ov_dns53|hv_ov_dns6)"$', re.M)
FWD_GUARD_LINE = re.compile(r'^add rule inet homensai_ov forward (?:.* )?counter drop comment "(hv_ov_leak6|hv_ov_out)"$', re.M)
T_FWD_GUARD = re.compile(r'(?:^| )(?:counter packets [0-9]+ bytes [0-9]+ )?drop comment "(hv_ov_leak6|hv_ov_out)"$')
T_DENY = re.compile(r'\b(udp|tcp) dport 53 (?:counter packets [0-9]+ bytes [0-9]+ )?drop comment "(hv_ov_dns53|hv_ov_dns6)"$')
# a12-85 R1: the deny by the ORIGINAL destination port (ct original proto-dst, ov_plan.deny_orig_rule) is part of the table's identity;
# in a listing only the comment is read (the printed form of the match differs between nft releases - 0.9.8 drops the `meta l4proto <p>`
# that `<p> dport` implies; the comment is ours and exact). One entry PER RULE (one rule per protocol): a missing rule is a drift
DENYO_LINE = re.compile(r'^add rule inet homensai_ov input .* ct original proto-dst .* counter drop comment "(hv_ov_dns53o|hv_ov_dns6o)"$', re.M)
T_DENYO = re.compile(r'(?:^| )(?:counter packets [0-9]+ bytes [0-9]+ )?drop comment "(hv_ov_dns53o|hv_ov_dns6o)"$')
# a12-107: a carried LAN-side network (ov_plan.nft_text carry): its accept into our tunnels and its DNS redirect
CARRY_LINE = re.compile(r'^add rule inet homensai_ov forward iifname "([A-Za-z0-9_.-]+)" oifname \{ [^}]* \} accept comment "hv_ov_carry"$', re.M)
CDNS_LINE = re.compile(r'^add rule inet homensai_ov dstnat iifname "([A-Za-z0-9_.-]+)" udp dport 53 counter redirect to :[0-9]+$', re.M)
T_CARRY = re.compile(r'^iifname "([A-Za-z0-9_.-]+)" oifname ' + T_DEVS + r' (?:counter packets [0-9]+ bytes [0-9]+ )?accept comment "hv_ov_carry"$')
T_CDNS = re.compile(r'^iifname "([A-Za-z0-9_.-]+)" udp dport 53 (?:counter packets [0-9]+ bytes [0-9]+ )?redirect to :[0-9]+$')
SPORT_LINE = re.compile(r'^add rule inet homensai_ov output udp sport ([0-9]+) meta mark set ', re.M)  # Ф3 lane resolver


def C(key):
    return ov_codes.code(key)


def _int(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str) and re.match(r'[0-9]{1,10}\Z', v):
        return int(v)
    return None


def _wg_bytes(v):
    """WireGuard byte counters are unsigned 64-bit decimals (12.12.2026: an 11-digit RX broke the 10-digit _int)."""
    if isinstance(v, str) and re.match(r'[0-9]{1,20}\Z', v) and int(v) <= 18446744073709551615:
        return int(v)
    return None


def parse_wg_dump(text):
    """-> {dev: {'pub': str|None, 'peers': [...]}} or None (unreadable). Interface line: dev priv pub port fwmark (5
    fields, the private key is dropped); peer line: dev pub psk endpoint allowed handshake rx tx keepalive (9 fields)."""
    if not isinstance(text, str):
        return None
    out = {}
    for line in text.split('\n'):
        if not line.strip():
            continue
        f = line.split('\t')
        if len(f) == 5:
            out.setdefault(f[0], {'pub': None, 'peers': []})['pub'] = f[2] if f[2] != '(none)' else None
        elif len(f) == 9:
            ep = f[3]
            host, port = None, None
            m = re.match(r'(.+):([0-9]{1,5})\Z', ep)
            if ep != '(none)' and m:
                host, port = m.group(1), int(m.group(2))
            hs, ka = _int(f[5]), (0 if f[8] == 'off' else _int(f[8]))
            if hs is None or ka is None or _wg_bytes(f[6]) is None or _wg_bytes(f[7]) is None:
                return None
            out.setdefault(f[0], {'pub': None, 'peers': []})['peers'].append(
                {'pub': f[1], 'psk': f[2] != '(none)', 'host': host, 'port': port,
                 'allowed': '0.0.0.0/0' in f[4].split(','), 'handshake': hs, 'rx': _wg_bytes(f[6]), 'tx': _wg_bytes(f[7]),
                 'keepalive': ka})
        else:
            return None
    return out


def _json(text):
    try:
        v = json.loads(text)
    except (TypeError, ValueError):
        return None
    return v


def parse_addr(text):
    """-> {dev: {'mtu', 'up', 'address': ['a/p']}} for our devices, or None."""
    v = _json(text)
    if not isinstance(v, list):
        return None
    out = {}
    for x in v:
        if not isinstance(x, dict) or not isinstance(x.get('ifname'), str):
            return None
        if not DEV.match(x['ifname']):
            continue
        addrs = []
        for a in x.get('addr_info') or []:
            if isinstance(a, dict) and a.get('family') == 'inet' and isinstance(a.get('local'), str):
                addrs.append('%s/%d' % (a['local'], _int(a.get('prefixlen')) or 32))
        out[x['ifname']] = {'mtu': _int(x.get('mtu')), 'up': 'UP' in (x.get('flags') or []), 'address': addrs}
    return out


def _table(v):
    t = _int(v)
    return t if t is not None and TABLE_MIN <= t <= TABLE_MAX else None


def parse_routes(text):
    """-> (routes [{table, dev}], blackholes [table], foreign [{table, dst, dev}]) of our tables (sorted by table), or
    None. Stage A (lesson №13): a route in our table that is neither ours by `proto 199` nor on our device / our
    blackhole is FOREIGN - the executor refuses to plan over it (never overwrite someone else's route silently)."""
    v = _json(text)
    if not isinstance(v, list):
        return None
    routes, holes, foreign = [], [], []
    # a13-137 R11 (Codex 6.3 r11 CRITICAL): a foreign MULTIPATH route has no top-level dev - it is deleted by dst + proto (+ metric),
    # only when dst + proto name ONE route of the table, whatever its metric (never one of ours by the same key)
    keys = {}
    for x in v:
        if isinstance(x, dict) and _table(x.get('table')) is not None:
            kk = (_table(x.get('table')), x.get('dst'), str(x.get('protocol')))  # any metric: `del` without one takes the first
            keys[kk] = keys.get(kk, 0) + 1
    for x in v:
        if not isinstance(x, dict):
            return None
        t = _table(x.get('table'))
        if t is None:
            continue
        ours = str(x.get('protocol')) == RT_PROTO
        hole = x.get('type') == 'blackhole' and x.get('dst') == 'default' and _int(x.get('metric')) == BLACKHOLE_METRIC
        dev_ours = x.get('type') in (None, 'unicast') and isinstance(x.get('dev'), str) and \
            (DEV.match(x['dev']) is not None or OVPN_DEV.match(x['dev']) is not None)
        if not (ours or hole or dev_ours):
            foreign.append({'table': t, 'dst': x['dst'] if isinstance(x.get('dst'), str) else '?',
                            # R12 (Codex 6.3 r12 CRITICAL): a unicast route without a top-level dev is a multipath one ('?': by proto),
                            # never `del unicast <dst>` (that takes the first route of the dst - ours too)
                            'dev': x['dev'] if isinstance(x.get('dev'), str) else
                            (x['type'] if isinstance(x.get('type'), str) and x['type'] != 'unicast' else '?'),
                            'proto': str(x['protocol']) if isinstance(x.get('protocol'), (str, int)) and
                            not isinstance(x.get('protocol'), bool) else None, 'metric': _int(x.get('metric')),
                            'one': keys.get((t, x.get('dst'), str(x.get('protocol')))) == 1})
        if x.get('dst') != 'default':
            continue
        if x.get('type') == 'blackhole':
            if _int(x.get('metric')) == BLACKHOLE_METRIC and t not in holes:
                holes.append(t)
        elif x.get('type') in (None, 'unicast') and isinstance(x.get('dev'), str):
            routes.append({'table': t, 'dev': x['dev']})
    return (sorted(routes, key=lambda r: (r['table'], r['dev'])), sorted(holes),
            sorted(foreign, key=lambda r: (r['table'], r['dst'], r['dev'])))


def foreign_marks(text):
    """Stage A (lesson №14, pbr/keen-pbr use the lane mask 0x00ff0000 too): -> sorted priorities of the rules OUTSIDE our
    priority range that match a fwmark whose mask touches 0x00ff0000, or None (unreadable)."""
    v = _json(text)
    if not isinstance(v, list):
        return None
    out = []
    for x in v:
        if not isinstance(x, dict):
            return None
        p = _int(x.get('priority'))
        if p is None or TABLE_MIN <= p <= TABLE_MAX or x.get('fwmark') is None:
            continue
        try:
            mask = int(x.get('fwmask', '0xffffffff'), 16) if isinstance(x.get('fwmask', '0xffffffff'), str) else 0
            mark = int(x['fwmark'], 16) if isinstance(x['fwmark'], str) else 0
        except ValueError:
            continue
        if mask & 0x00ff0000 and mark & 0x00ff0000 and p not in out:
            out.append(p)
    return sorted(out)


def _mark(v, marks):
    try:
        n = int(v, 16) if isinstance(v, str) else None
    except ValueError:
        return None
    if n is None:
        return None
    for m in marks:
        if int(m, 16) == n:
            return m
    return '0x%08x' % n


# a13-137 C6/C7 (independent audit 12.12): the keys `ip -j rule show` prints for the rule shapes the module adds (iproute2 print_rule):
# a rule with any other key (from/to/not/tos/oif/uidrange/ipproto/ports/goto/action/realms ...) is not a rule of ours - it was read
# as ours (`from 10.0.0.0/8 lookup 5220`: no selector -> the Lua twin crashed on a nil mark, Python KeyError 'mark') and deleted
RULE_KEYS = frozenset(('priority', 'src', 'table', 'iif', 'iif_detached', 'fwmark', 'fwmask', 'suppress_prefixlen', 'protocol'))


def _rule_own(x, p, marks):
    """C6/C7: one `ip -j rule show` record at priority p (inside 5200..5299) -> the rule dict of ours, or None (foreign). Ours = exactly
    a shape the module adds (ov_model.desired): `iif DEV lookup T` / `fwmark M/MASK lookup T` with T one of the module's tables (5200..5299),
    or the suppress rule `iif DEV lookup main suppress_prefixlength 0` at SUPPRESS_PRIO. Ownership by the full rule, never by the priority:
    GL or another package may put a rule in the range (`priority 5221 iif guest lookup 100`) - it is never deleted (VPN-OWN-711)."""
    if any(k not in RULE_KEYS for k in x) or x.get('src', 'all') != 'all':
        return None
    iif, fwm = x.get('iif'), x.get('fwmark')
    if isinstance(iif, str) == (fwm is not None):  # exactly one selector
        return None
    t = _table(x.get('table'))
    sup = x.get('suppress_prefixlen')
    if x.get('table') == 'main':  # Ф2: the suppress rule looks up main
        if not isinstance(iif, str) or p != ov_import.SUPPRESS_PRIO or _int(sup) != 0:
            return None
        return {'prio': p, 'table': 'main', 'iif': iif, 'suppress': 0}
    if t is None or sup is not None:
        return None
    if isinstance(iif, str):
        return {'prio': p, 'table': t, 'iif': iif}
    mark = _mark(fwm, marks)
    mask = _mark(x.get('fwmask', '0xffffffff'), (ov_import.MARK_MASK,))
    if mark is None or mask is None:
        return None
    return {'prio': p, 'table': t, 'mark': mark, 'mask': mask}


def _rule_key(r):
    return (r['prio'], r.get('iif') or '', r.get('mark') or '', r.get('suppress', -1), str(r['table']))


def split_rules(text, marks=()):
    """C6/C7: -> (ours, foreign) of our priority range, or None (unreadable). ours = parse_rules; foreign = [{prio, table, keys}] of the
    rules in 5200..5299 that are not a shape of ours (table = the printed table or '?', keys = the sorted printed keys) - never planned
    against, never deleted, said once per change (VPN-OWN-711, App.tick_guard)."""
    v = _json(text)
    if not isinstance(v, list):
        return None
    out, foreign = [], []
    for x in v:
        if not isinstance(x, dict):
            return None
        p = _int(x.get('priority'))
        if p is None or not (TABLE_MIN <= p <= TABLE_MAX):
            continue
        r = _rule_own(x, p, marks)
        if r is not None:
            out.append(r)
            continue
        t = x.get('table')
        foreign.append({'prio': p, 'table': t if isinstance(t, str) else (str(t) if _int(t) is not None else '?'),
                        'keys': ','.join(sorted(k for k in x if isinstance(k, str)))})
    return (sorted(out, key=_rule_key),
            sorted(foreign, key=lambda r: (r['prio'], r['table'], r['keys'])))


def parse_rules(text, marks=()):
    """-> [{prio, table, iif} | {prio, table, mark, mask}] of our rules (sorted), or None. A mark is written like
    the model writes it ('0x00010000', mask '0x00ff0000'); the kernel prints '0x10000'/'0xff0000'. a13-137 C6/C7: only the rules of
    ours (_rule_own); a foreign rule in the range is in split_rules' second list. Two identical rules (C13) are both listed."""
    s = split_rules(text, marks)
    return None if s is None else s[0]


def nft_meta_text(text):
    """Our own nft text -> {'owned': sorted devices, 'lanes': sorted set names, 'local': sorted LAN-side devices,
    'dns': redirect port | None} (None when it is not our text)."""
    if not isinstance(text, str) or not text.startswith('add table inet ' + NFT_TABLE):
        return None
    mq = MASQ_LINE.search(text)
    sp = sorted('%s=%s' % (ip, ','.join(sorted(re.findall(r'"([^"]+)"', devs)))) for ip, devs in SPOOF_LINE.findall(text))
    m = ACCEPT_LINE.search(text)
    owned = sorted(re.findall(r'"([^"]+)"', m.group(1))) if m else []
    lm = LOCAL_LINE.search(text)
    dm = DNS_LINE.search(text)
    return {'owned': owned, 'lanes': sorted(SET_LINE.findall(text)),
            'local': sorted(re.findall(r'"([^"]+)"', lm.group(1))) if lm else [], 'dns': int(dm.group(1)) if dm else None,
            'sports': sorted(int(x) for x in SPORT_LINE.findall(text)), 'marked': sorted(MARK_LINE.findall(text)),
            'hosts': sorted(HS_LINE.findall(text)), 'masq': sorted(re.findall(r'"([^"]+)"', mq.group(1))) if mq else [],
            'spoof': sp, 'deny': sorted(['%s/%s' % x for x in DENY_LINE.findall(text)] + ['fwd/' + x for x in FWD_GUARD_LINE.findall(text)]
                                 + ['ct/' + x for x in DENYO_LINE.findall(text)]),
            'carry': sorted(set(CARRY_LINE.findall(text))),  # a12-107
            'carry_dns': sorted(set(x for x in CDNS_LINE.findall(text) if x != ov_import.LAN)),
            'fsec': fwd_sec([x[len(FWD_RULE):] for x in text.split('\n') if x.startswith(FWD_RULE)])}  # a13-137 R12


def _names(group):
    """`{ "a", "b" }` or `"a"` -> ['a', 'b']."""
    return re.findall(r'"([^"]*)"', group or '')


def nft_meta_list(text):
    """a72c B5: the PLAIN `nft list table inet homensai_ov` text -> the same dict as nft_meta_json (+ 'masq' = devices of the
    postrouting masquerade rule, 'spoof' = ["ip=dev,dev"] of the anti-spoof rules; the helper device `lo` of the no-fib
    form is dropped from it) or None (not a listing of our table). Only OUR rule shapes count (the text is generated by
    ov_plan.nft_text; any other line of the table is ignored, like the JSON reader did)."""
    if not isinstance(text, str) or not re.match(r'\s*table inet ' + NFT_TABLE + r' \{', text):
        return None
    owned, lanes, local, dns, leak, packets = [], [], [], None, False, 0
    sports, marked, hosts, masq, spoof, deny = [], [], [], [], [], []
    carry, cdns = set(), set()  # a12-107
    fwd = []  # a13-137 R12: the forward chain's rules (fwd_sec)
    chain = None
    for raw in text.split('\n'):
        m = T_SET.match(raw)
        if m:
            lanes.append(m.group(1))
            continue
        m = T_CHAIN.match(raw)
        if m:
            chain = m.group(1)
            continue
        line = raw.strip()
        if chain == 'forward':
            fwd.append(line)
            m = T_ACCEPT.match(line)
            if m:
                if m.group(2) == 'hv_ov_local':
                    local = _names(m.group(1))
                elif m.group(2) is None:
                    owned = _names(m.group(1))
                continue
            m = T_CARRY.match(line)  # a12-107
            if m:
                carry.add(m.group(1))
                continue
            m = T_LEAK.match(line)
            if m:
                leak = True
                packets = int(m.group(1)) if m.group(1) else 0
                continue
            m = T_FWD_GUARD.search(line)  # owner 26.11 (16): the all-network IPv6 drop is part of the table's identity
            if m:
                deny.append('fwd/' + m.group(1))
        elif chain == 'prerouting':
            m = T_MARKED.search(line)
            if m:
                marked.append(m.group(1))
        elif chain == 'output':
            m = T_SPORT.match(line)
            if m:
                sports.append(int(m.group(1)))
        elif chain == 'raw':
            m = T_HS72.search(line)
            if m:
                hosts.append(m.group(1))
                continue
            m = T_SPOOF.match(line)
            if m:
                spoof.append('%s=%s' % (m.group(1), ','.join(sorted(d for d in _names(m.group(2)) if d != 'lo'))))
        elif chain == 'dstnat':
            m = T_DNS.match(line)
            if m:
                dns = int(m.group(1))
                continue
            m = T_CDNS.match(line)  # a12-107
            if m and m.group(1) != ov_import.LAN:
                cdns.add(m.group(1))
        elif chain == 'postrouting':
            m = T_MASQ.match(line)
            if m:
                masq = _names(m.group(1))
        elif chain == 'input':  # A81-01
            m = T_DENY.search(line)
            if m:
                deny.append('%s/%s' % m.groups())
                continue
            m = T_DENYO.search(line)  # a12-85 R1
            if m:
                deny.append('ct/' + m.group(1))
    return {'owned': sorted(owned), 'lanes': sorted(lanes), 'local': sorted(local), 'dns': dns, 'leak': leak,
            'leak_packets': packets, 'sports': sorted(sports), 'marked': sorted(marked), 'hosts': sorted(hosts),
            'masq': sorted(masq), 'spoof': sorted(spoof), 'deny': sorted(deny), 'carry': sorted(carry), 'carry_dns': sorted(cdns),
            'fsec': fwd_sec(fwd)}


T_FWD_HOOK = re.compile(r'^type filter hook forward priority ')
# a13-137 R11 (Codex 6.3 r11 CRITICAL): a forward rule that ENDS the packet's walk with a pass (accept / return in a base chain = the
# policy accept / a jump or goto elsewhere) and the device names of an `oifname` match (a set or one name)
T_FWD_PASS = re.compile(r'(?:^| )(?:accept|return)$|(?:^| )(?:jump|goto|queue|vmap|fwd)(?: |$)')  # + a userspace queue / a verdict map
T_OIF = re.compile(r'(?:^| )oifname (!= )?(\{ [^}]* \}|"[^"]*"|[^ {}"]+)')
T_COMMENT = re.compile(r' comment "[^"]*"$')


def _oif_names(v):
    return set(re.findall(r'"([^"]*)"', v)) if v.startswith('{') or v.startswith('"') else {v}


T_IIF = re.compile(r'(?:^| )iifname (!= )?(\{ [^}]* \}|"[^"]*"|[^ {}"]+)')
T_CMT = re.compile(r' comment "([^"]*)"$')
FWD_RULE = 'add rule inet ' + NFT_TABLE + ' forward '
# a13-137 R12 (Codex 6.3 r12 CRITICAL): the exact shapes of the two all-network drops (an exemption prefix of direct devices only)
T_L6_OK = re.compile(r'^(?:iifname != (?:\{ [^}]* \}|"[^"]*") oifname != (?:\{ [^}]* \}|"[^"]*") )?meta nfproto ipv6 '
                     r'(?:counter (?:packets [0-9]+ bytes [0-9]+ )?)?drop comment "hv_ov_leak6"$')
T_OUT_OK = re.compile(r'^(?:iifname != (?:\{ [^}]* \}|"[^"]*") )?oifname != (?:\{ [^}]* \}|"[^"]*") '
                      r'(?:counter (?:packets [0-9]+ bytes [0-9]+ )?)?drop comment "hv_ov_out"$')


def _fld(rx, body):
    """the `iifname` / `oifname` matches of a rule -> '' (none) | '!a,b' (negative) | 'a,b' | '?' (more than one)"""
    o = rx.findall(body)
    if not o:
        return ''
    if len(o) > 1:
        return '?'
    return ('!' if o[0][0] else '') + ','.join(sorted(_oif_names(o[0][1])))


def fwd_sec(bodies):
    """a13-137 R12 (Codex 6.3 r12 CRITICAL): the security signature of the forward chain - its two all-network drops (their device
    exemptions, the IPv6 match) and every pass (accept / return / jump / goto / queue / vmap / fwd: its in and out devices), in the same
    form from our own text and from the kernel's listing (device names only: the printed form of a set differs between nft releases).
    A table whose signature is none of the texts we wrote is NOT our kill switch, whatever its comments say."""
    out = []
    for b in bodies:
        b = b.strip()
        m = T_CMT.search(b)
        c = m.group(1) if m else None
        body = T_CMT.sub('', b)
        if c == 'hv_ov_out':
            out.append('out:%s:%s' % (_fld(T_IIF, body), _fld(T_OIF, body)))
        elif c == 'hv_ov_leak':  # R13: its place among the passes is part of the chain
            out.append('leak:%s' % _fld(T_IIF, body))
        elif c == 'hv_ov_leak6':
            out.append('l6:%s:%s:%s' % (_fld(T_IIF, body), _fld(T_OIF, body), 'v6' if ' meta nfproto ipv6 ' in ' ' + body + ' ' else '?'))
        elif T_FWD_PASS.search(body):
            out.append('pass:%s:%s:%s' % (_fld(T_IIF, body), _fld(T_OIF, body), body.split(' ')[-1] if body else ''))
    return out  # R13 (Codex 6.3 r13 HIGH): IN ORDER - a drop moved below an accept is another chain


def nft_guard(text):
    """a13-137 C2 (independent audit 12.12): an EMPTY `table inet homensai_ov { }` (or one that lost its forward chain / drops) was read
    as «our table present» - the guard (tick_guard, the status) was green while nothing blocked the LAN. -> True when the PLAIN listing
    holds the LAN-blocking part of the kill switch: the chain `forward` hooked at forward with the LAN drop hv_ov_leak, the all-network
    drop hv_ov_out and the IPv6 drop hv_ov_leak6 (ov_plan.nft_text writes them in every state, also fw_nft_text under the iptables
    backend); False when one is missing; None = not a plain listing of our table (the JSON form of the earlier stages: not judged)."""
    if not isinstance(text, str) or not re.match(r'\s*table inet ' + NFT_TABLE + r' \{', text):
        return None
    chain, hooked, leak, guard = None, False, False, set()
    out_ok, passes, l6_seen = None, [], False
    if re.search(r'(?m)^\s*flags (?:[a-z]+, )*dormant\b', text):
        return False  # a13-137 R12 (Codex 6.3 r12): a DORMANT table filters nothing
    for raw in text.split('\n'):
        m = T_CHAIN.match(raw)
        if m:
            chain = m.group(1)
            continue
        if chain != 'forward':
            continue
        line = raw.strip()
        if T_FWD_HOOK.match(line):
            hooked = True
        elif T_LEAK.match(line):
            leak = True
        else:
            m = T_FWD_GUARD.search(line)
            if m:
                # a13-137 R12 (Codex 6.3 r12): only the EXACT shape counts (IPv6 replaced by IPv4, a narrowing match = not our drop)
                if (T_L6_OK if m.group(1) == 'hv_ov_leak6' else T_OUT_OK).match(line):
                    guard.add(m.group(1))
                if m.group(1) == 'hv_ov_leak6' and T_L6_OK.match(line):
                    l6_seen = True  # R14 (Codex 6.3 r14 HIGH): only a CORRECT IPv6 drop opens the passes
                if m.group(1) == 'hv_ov_out':
                    o = T_OIF.findall(line)
                    out_ok = _oif_names(o[0][1]) if len(o) == 1 and o[0][0] else set()
            else:
                body = T_COMMENT.sub('', line)
                if T_FWD_PASS.search(body):
                    passes.append(body)
                    if not l6_seen:
                        return False  # R13 (Codex 6.3 r13 HIGH): the IPv6 drop comes before every pass (ov_plan.nft_text order)
    if not (hooked and leak and guard == {'hv_ov_leak6', 'hv_ov_out'}):
        return False
    # a13-137 R11: every pass of the forward chain names its out devices (a positive `oifname`) and only those the all-network drop
    # hv_ov_out lets through - `iifname "br-lan" accept` (no device) or an accept to the WAN before the drops is a hole, not our table
    for body in passes:
        o = T_OIF.findall(body)
        if len(o) != 1 or o[0][0] or not _oif_names(o[0][1]) or not _oif_names(o[0][1]) <= (out_ok or set()):
            return False
    return True


def nft_meta(text):
    """The kernel's table listing in either form (plain text, or the JSON of the earlier stages) -> meta dict or None."""
    if isinstance(text, str) and text.lstrip().startswith('{'):
        return nft_meta_json(text)
    return nft_meta_list(text)


# a72c B7: the iptables part (nat table) the module owns when the firewall backend is iptables: two own chains with a jump
# from PREROUTING / POSTROUTING each (ov_plan.IPT_*). a72d O1/O2: plus HV_OV_FWD (filter, jump from FORWARD) and HV_OV_RAW (raw, jump
# from PREROUTING). The text read = the `iptables-save` of the three tables one after the other (the chain/jump names are unique).
# a12-107 (critic 107 HIGH-2): plus HV_OV_IN (filter, jump from INPUT): the carried networks' DNS accept at the resolver's port
IPT_CHAIN_DNS, IPT_CHAIN_POST, IPT_CHAIN_FWD, IPT_CHAIN_RAW, IPT_CHAIN_IN = 'HV_OV_DNS', 'HV_OV_POST', 'HV_OV_FWD', 'HV_OV_RAW', 'HV_OV_IN'
IPT_JUMPS = {('PREROUTING', IPT_CHAIN_DNS), ('POSTROUTING', IPT_CHAIN_POST), ('FORWARD', IPT_CHAIN_FWD), ('PREROUTING', IPT_CHAIN_RAW),
             ('INPUT', IPT_CHAIN_IN)}
I_JUMP = re.compile(r'^-A (PREROUTING|POSTROUTING|FORWARD|INPUT) -j (HV_OV_DNS|HV_OV_POST|HV_OV_FWD|HV_OV_RAW|HV_OV_IN)\s*$')
I_MASQ = re.compile(r'^-A HV_OV_POST -o ([A-Za-z0-9_.-]+) -j MASQUERADE\s*$')
I_DNS = re.compile(r'^-A HV_OV_DNS -i br-lan -p udp(?: -m udp)? --dport 53 -j REDIRECT --to-ports ([0-9]+)\s*$')
I_FWD_OUT = re.compile(r'^-A HV_OV_FWD -i br-lan -o ([A-Za-z0-9_.-]+) -j ACCEPT\s*$')
I_FWD_IN = re.compile(r'^-A HV_OV_FWD -i ([A-Za-z0-9_.-]+) -o br-lan -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT\s*$')
I_RAW = re.compile(r'^-A HV_OV_RAW -i br-lan -p udp(?: -m udp)? --dport 53 -j ACCEPT\s*$')
# a12-107: the rules of a carried LAN-side network (any input device but br-lan)
I_CDNS = re.compile(r'^-A HV_OV_DNS -i ([A-Za-z0-9_.-]+) -p udp(?: -m udp)? --dport 53 -j REDIRECT --to-ports [0-9]+\s*$')
I_CFWD_OUT = re.compile(r'^-A HV_OV_FWD -i ([A-Za-z0-9_.-]+) -o ([A-Za-z0-9_.-]+) -j ACCEPT\s*$')
I_CFWD_IN = re.compile(r'^-A HV_OV_FWD -i ([A-Za-z0-9_.-]+) -o ([A-Za-z0-9_.-]+) -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT\s*$')
I_CRAW = re.compile(r'^-A HV_OV_RAW -i ([A-Za-z0-9_.-]+) -p udp(?: -m udp)? --dport 53 -j ACCEPT\s*$')
I_CIN = re.compile(r'^-A HV_OV_IN -i ([A-Za-z0-9_.-]+) -p (udp|tcp)(?: -m (?:udp|tcp))? --dport ([0-9]+) -j ACCEPT\s*$')


def ipt_meta(text):
    """a72c B7: `iptables-save` (nat [+ filter + raw]) -> {'present': any of our chains/jumps exists, 'hooked': all four chains and all
    four jumps, 'masq': sorted devices, 'dns': redirect port | None, 'fwd': sorted devices both directions of HV_OV_FWD cover,
    'raw_dns': HV_OV_RAW accepts the LAN DNS, a12-107: 'carry_in' = the carried devices HV_OV_IN accepts (udp AND tcp) at the redirect
    port} (a rule counts only when its chain is hooked) or None (unreadable)."""
    if not isinstance(text, str):
        return None
    chains, jumps, masq, dns, fwd_out, fwd_in, raw_dns = set(), set(), [], None, set(), set(), False
    cdns, craw, cout, cin, cacc = set(), set(), set(), set(), set()  # a12-107
    for raw in text.split('\n'):
        line = raw.strip()
        if line.startswith(':'):
            name = line[1:].split(' ')[0]
            if name in (IPT_CHAIN_DNS, IPT_CHAIN_POST, IPT_CHAIN_FWD, IPT_CHAIN_RAW, IPT_CHAIN_IN):
                chains.add(name)
            continue
        m = I_JUMP.match(line)
        if m:
            jumps.add((m.group(1), m.group(2)))
            continue
        m = I_MASQ.match(line)
        if m:
            masq.append(m.group(1))
            continue
        m = I_DNS.match(line)
        if m:
            dns = int(m.group(1))
            continue
        m = I_FWD_OUT.match(line)
        if m:
            fwd_out.add(m.group(1))
            continue
        m = I_FWD_IN.match(line)
        if m:
            fwd_in.add(m.group(1))
            continue
        if I_RAW.match(line):
            raw_dns = True
            continue
        m = I_CDNS.match(line)  # a12-107: the carried networks (br-lan matched above)
        if m:
            cdns.add(m.group(1))
            continue
        m = I_CFWD_OUT.match(line)
        if m:
            cout.add(m.group(1) + '>' + m.group(2))
            continue
        m = I_CFWD_IN.match(line)
        if m:
            cin.add(m.group(2) + '>' + m.group(1))
            continue
        m = I_CRAW.match(line)
        if m:
            craw.add(m.group(1))
            continue
        m = I_CIN.match(line)
        if m:
            cacc.add((m.group(1), m.group(2), int(m.group(3))))
    hooked = chains == {IPT_CHAIN_DNS, IPT_CHAIN_POST, IPT_CHAIN_FWD, IPT_CHAIN_RAW, IPT_CHAIN_IN} and jumps == IPT_JUMPS
    cin_ok = sorted(d for d in set(x[0] for x in cacc) if (d, 'udp', dns) in cacc and (d, 'tcp', dns) in cacc)
    return {'present': bool(chains or jumps), 'hooked': hooked, 'masq': sorted(set(masq)) if hooked else [],
            'dns': dns if hooked else None, 'fwd': sorted(fwd_out & fwd_in) if hooked else [], 'raw_dns': raw_dns and hooked,
            'carry_dns': sorted(cdns) if hooked else [], 'carry_raw': sorted(craw) if hooked else [],
            'carry_fwd': sorted(cout & cin) if hooked else [], 'carry_in': cin_ok if hooked else []}


def nft_meta_json(text):
    """`nft -j list table inet homensai_ov` -> {'owned', 'lanes', 'local', 'dns', 'leak', 'leak_packets'} or None
    (unreadable). leak = the counted drop rule «hv_ov_leak» exists (the kill switch is closed). Ф2: local = devices of the
    accept rule commented «hv_ov_local»; dns = the port of the LAN DNS redirect (udp dport 53) in the dstnat chain."""
    v = _json(text)
    if not isinstance(v, dict) or not isinstance(v.get('nftables'), list):
        return None
    owned, lanes, local, dns, leak, packets, sports, marked, hosts = [], [], [], None, False, 0, [], [], []
    for item in v['nftables']:
        if not isinstance(item, dict):
            continue
        s = item.get('set')
        if isinstance(s, dict) and isinstance(s.get('name'), str) and s['name'].startswith('lane_'):
            lanes.append(s['name'])
        r = item.get('rule')
        if isinstance(r, dict) and r.get('chain') == 'raw':  # stage A (T3): the candidate endpoints counted
            f = r.get('comment').split(' ') if isinstance(r.get('comment'), str) else []
            if len(f) == 2 and f[0] == 'hv_ov_hs72':
                hosts.append(f[1])
            continue
        if isinstance(r, dict) and r.get('chain') == 'prerouting' and isinstance(r.get('expr'), list):
            for e in r['expr']:  # Ф3: the lane sets the mark rules really use (a text without them must not match)
                mt = e.get('match') if isinstance(e, dict) else None
                if isinstance(mt, dict) and isinstance(mt.get('right'), str) and mt['right'].startswith('@lane_'):
                    marked.append(mt['right'][1:])
            continue
        if isinstance(r, dict) and r.get('chain') == 'output' and isinstance(r.get('expr'), list):
            for e in r['expr']:  # Ф3: the lane resolver's source port marked into a lane
                mt = e.get('match') if isinstance(e, dict) else None
                if isinstance(mt, dict) and isinstance(mt.get('left'), dict) and                         isinstance(mt['left'].get('payload'), dict) and mt['left']['payload'].get('protocol') == 'udp'                         and mt['left']['payload'].get('field') == 'sport' and _int(mt.get('right')) is not None:
                    sports.append(_int(mt['right']))
            continue
        if isinstance(r, dict) and r.get('chain') == 'dstnat' and isinstance(r.get('expr'), list):
            udp53, port = False, None
            for e in r['expr']:
                if not isinstance(e, dict):
                    continue
                mt = e.get('match')
                if isinstance(mt, dict) and isinstance(mt.get('left'), dict) and mt.get('right') == 53 and \
                        isinstance(mt['left'].get('payload'), dict) and mt['left']['payload'].get('protocol') == 'udp' \
                        and mt['left']['payload'].get('field') == 'dport':
                    udp53 = True
                if isinstance(e.get('redirect'), dict):
                    port = _int(e['redirect'].get('port'))
            if udp53 and port is not None:
                dns = port
            continue
        if not isinstance(r, dict) or r.get('chain') != 'forward' or not isinstance(r.get('expr'), list):
            continue
        lan, devs, verdict, counter = False, None, None, None
        for e in r['expr']:
            if not isinstance(e, dict):
                continue
            mt = e.get('match')
            if isinstance(mt, dict) and isinstance(mt.get('left'), dict):
                key = (mt['left'].get('meta') or {}).get('key') if isinstance(mt['left'].get('meta'), dict) else None
                right = mt.get('right')
                if key == 'iifname' and right == ov_import.LAN:
                    lan = True
                elif key == 'oifname':
                    if isinstance(right, str):
                        devs = [right]
                    elif isinstance(right, dict) and isinstance(right.get('set'), list):
                        devs = [d for d in right['set'] if isinstance(d, str)]
            if 'accept' in e:
                verdict = 'accept'
            if 'drop' in e:
                verdict = 'drop'
            if isinstance(e.get('counter'), dict):
                counter = _int(e['counter'].get('packets'))
        if lan and verdict == 'accept' and devs is not None and r.get('comment') == 'hv_ov_local':
            local = devs
        elif lan and verdict == 'accept' and devs is not None:
            owned = devs
        if lan and verdict == 'drop' and r.get('comment') == 'hv_ov_leak':
            leak = True
            packets = counter or 0
    return {'owned': sorted(owned), 'lanes': sorted(lanes), 'local': sorted(local), 'dns': dns, 'leak': leak,
            'leak_packets': packets, 'sports': sorted(sports), 'marked': sorted(marked), 'hosts': sorted(hosts)}


def _server_of(model, pub, host, port):
    first = None
    for s in model.get('servers', []):
        if s.get('pub') != pub:
            continue
        if s.get('host') == host and s.get('port') == port:
            return s
        if first is None:
            first = s
    return first


def observe(raw, model, idpub=None, hint=None):
    raw = raw if isinstance(raw, dict) else {}
    idpub = idpub if isinstance(idpub, dict) else {}
    hint = hint if isinstance(hint, dict) else {}
    wg = parse_wg_dump(raw.get('wg'))
    addr = parse_addr(raw.get('addr'))
    rt = parse_routes(raw.get('routes'))
    marks = [c['mark'] for c in model.get('channels', []) if c.get('mark')]
    sr = split_rules(raw.get('rules'), marks)  # a13-137 C6/C7: our rules + the foreign ones of the range (never planned against)
    rules = sr[0] if sr is not None else None
    meta = None
    if raw.get('nft') is not None:
        meta = nft_meta(raw['nft'])  # a72c B5: the plain text listing (or the JSON of the earlier stages)
    ipt = ipt_meta(raw['ipt']) if raw.get('ipt') is not None else None
    if raw.get('ipt') is not None and ipt is None:
        return {'code': C('OWN-STATE-UNKNOWN'), 'observed': None, 'handshakes': {}, 'leak_packets': None}
    if meta is not None and ipt is not None:  # a72c B7: the nat part lives in iptables - meta is the union of both parts
        meta = dict(meta, dns=ipt['dns'], masq=ipt['masq'], carry_dns=ipt['carry_dns'])  # a12-107: + the carried DNS redirects
    if wg is None or addr is None or rt is None or rules is None or (raw.get('nft') is not None and meta is None):
        return {'code': C('OWN-STATE-UNKNOWN'), 'observed': None, 'handshakes': {}, 'leak_packets': None}
    by_pub = {v: k for k, v in sorted(idpub.items())}
    links, peers, hs, xfer = [], [], {}, {}
    hint_peers = [p for p in hint.get('peers') or [] if isinstance(p, dict)]
    for dev in sorted(addr):
        a = addr[dev]
        w = wg.get(dev)
        links.append({'dev': dev, 'identity': by_pub.get(w['pub']) if w and w['pub'] else None,
                      'address': a['address'], 'mtu': a['mtu'], 'up': a['up']})
        for p in (w['peers'] if w else []):
            hs.setdefault(dev, {})[p['pub']] = p['handshake']
            xfer.setdefault(dev, {})[p['pub']] = [p['rx'], p['tx']]  # stage A (№1/R1): passive liveness
            host = p['host']
            for h in hint_peers:
                if h.get('dev') == dev and h.get('pub') == p['pub'] and h.get('port') == p['port']:
                    host = h.get('host')
                    break
            s = _server_of(model, p['pub'], host, p['port'])
            peers.append({'dev': dev, 'server': s['id'] if s else None, 'pub': p['pub'], 'host': host, 'port': p['port'],
                          'keepalive': p['keepalive'], 'psk': p['psk'], 'allowed': p['allowed']})
    nft = None
    leak = None
    # a72d O1/O2: «hooked» also means the content of the filter / raw chains is the one the kernel table asks for (every owned tunnel has
    # both forward rules, the DNS accept of the raw table exists exactly when the redirect does); a drift = the text is not recognised
    # (observed nft None) = the next plan writes the whole iptables part again
    ipt_ok = ipt is None or (ipt['hooked'] and meta is not None and ipt['fwd'] == sorted(set(meta['owned']) | set(meta.get('local') or []))
                             and ipt['raw_dns'] == (ipt['dns'] is not None)
                             # a12-107: every carried network reaches every owned tunnel both ways; its raw DNS accept = its redirect
                             and ipt['carry_fwd'] == sorted('%s>%s' % (c, d) for c in meta.get('carry') or [] for d in set(meta['owned']))
                             and ipt['carry_raw'] == ipt['carry_dns']
                             and ipt['carry_in'] == ipt['carry_dns'])  # critic 107 HIGH-2: its DNS accept at the resolver's port
    if meta is not None:
        leak = meta['leak_packets']
        for t in hint.get('nft_texts') or []:
            mt = nft_meta_text(t)
            if mt is not None and ipt_ok and meta['leak'] and all(
                    mt[x] == meta[x] for x in ('owned', 'lanes', 'local', 'dns', 'sports', 'marked', 'hosts', 'masq', 'spoof', 'deny',
                                               'carry', 'carry_dns', 'fsec')
                    if x in meta):  # the JSON reader of the earlier stages knows no masq/spoof: they are compared when read
                nft = t
                break
    routes, holes, foreign = rt
    observed = {'links': links, 'peers': peers, 'routes': routes, 'blackholes': holes, 'rules': rules,
                'nft': nft, 'nft_present': meta is not None}
    # a13-137 R12 (Codex 6.3 r12 CRITICAL): a forward chain whose security signature (fwd_sec: the drops' exemptions, every pass) is
    # none of the texts we wrote or were writing - a device added to the exemption + an early accept - is a broken kill switch
    # R13: the texts that may vouch (ov_main.hint sec_texts: a finished transition's other texts never); the recognition list otherwise
    sec = [nft_meta_text(t) for t in (hint['sec_texts'] if isinstance(hint.get('sec_texts'), list) else hint.get('nft_texts') or [])]
    sec = [x['fsec'] for x in sec if x is not None]
    sec_bad = meta is not None and 'fsec' in meta and bool(sec) and meta['fsec'] not in sec
    if meta is not None and (nft_guard(raw['nft']) is False or sec_bad):  # a13-137 C2: our table without its LAN-blocking part
        observed['nft_broken'] = True
        # a13-137 F1 (review C1): a broken table is NEVER «the text we wrote» - its metadata comments can still match (a forward chain
        # that kept its rules but lost its hook), and a recognised text made the plan skip the nft write; unknown text = rewritten
        observed['nft'] = None
    if ipt is not None:  # a72c B7: only under the iptables backend (the other observed records stay as they were)
        ok = ipt['hooked'] and ipt_ok
        observed.update({'ipt_present': ipt['present'], 'ipt_hooked': ok})
    out = {'code': C('OWN-PLAN-NOOP'), 'observed': observed,
           'handshakes': hs, 'transfer': xfer, 'foreign_routes': foreign, 'leak_packets': leak}
    if sr[1]:  # a13-137 C6/C7: only when there is one (VPN-OWN-711)
        out['foreign_rules'] = sr[1]
    return out


def rx_of(text, dev, pub):
    """Stage A: `wg show all transfer` (dev pub rx tx) -> the peer's received bytes, None = absent/unreadable."""
    if not isinstance(text, str):
        return None
    for line in text.split('\n'):
        f = line.split('\t')
        if len(f) == 4 and f[0] == dev and f[1] == pub:
            return _wg_bytes(f[2])  # 136: uint64 like the dump
    return None


def handshake_of(wg_text, dev, pub):
    """`wg show <dev> latest-handshakes` or a dump -> unix seconds of the peer's last handshake (0 = never), None = absent."""
    if not isinstance(wg_text, str):
        return None
    for line in wg_text.split('\n'):
        f = line.split('\t')
        if len(f) == 2 and f[0] == pub:
            return _int(f[1])
        if len(f) == 9 and f[0] == dev and f[1] == pub:
            return _int(f[5])
    return None
