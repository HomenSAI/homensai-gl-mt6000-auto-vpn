# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module: ONE read-only import of the GL VPN configuration into our model. Lua twin: lua/ov_import.lua.

import_gl(texts, opts) -> (model, secrets)
  texts: {'network', 'wireguard', 'ovpnclient', 'route_policy'}: the `uci -q show <config>` texts (read-only; nothing is
         written, no GL provider script is called - lesson W5 / 19.11 10:56).
  opts:  {'country_mode': 'strict' (default: the channel keeps the country of its first server, lesson 6) | 'any'}
  model: public (no private key, no preshared key): identities, servers, tunnels, channels, openvpn, notes.
  secrets: {'key:<identity>': private key, 'psk:<server>': preshared key}; only the executor reads it, a plan names the
           references ('key:i1') and passes the value through stdin (never argv).

Model (N tunnels with roles, never «exactly 2» - lessons O1/L6):
  identity  = one WireGuard private key + tunnel address (+ MTU): many servers of one provider account share it.
  server    = one peer: public key + its OWN address host:port (a provider city pool with one server's key is refused until
              proven - lesson 19.11 11:11) + country/city (lesson 6).
  tunnel    = one interface we own (ovwN): an identity and an ordered server list (the base peer, then the other peers of
              the same GL group within the allowed countries); a server change = `wg set peer`, never ifdown/ifup (H1).
  channel   = one routing target: 'pair' (all LAN traffic; members = main, reserve) or 'lane' (a destination set); its own
              table, rule priority and (lanes) mark.
WireGuard only in this phase (owner 21.11.2026): GL OpenVPN clients are recorded with VPN-OWN-009.
a12-72e Ф6 (OpenVPN on the real GL 4.11 data): texts may also hold the files cmd_import read for the OpenVPN clients -
  'ovpn_lists' {rule section: text of route_policy.<rule>.profiles (/etc/vpn_profiles.d/profile<tunnel_id>, one
  ovpnclient section per line)}, 'ovpn_profiles' {ovpnclient section: .ovpn text (ovpnclient.<sec>.path)}, 'ovpn_auth'
  {auth file: text} and 'lane_lists' {to_list_external path: text}. The OpenVPN tunnel = the client's profile + every
  profile of its GL server list (ov_ovprof.merge: one host per profile); the login = the profile's own (inline block /
  GL auth file) else ovpnclient.<client|group>.username/password. Two lane rules with the same target list and members
  of DIFFERENT protocols (WG 676 + OpenVPN 9231 on the stand) become ONE lane with two members (VPN-OWN-161), like the
  product's lane signature. The paths to read: ovpn_list_paths / ovpn_profile_paths / ovpn_auth_paths / lane_list_paths.
a12-72e merge (s14, stage V: the module walked 11 servers of the GL group, GL walks the 10 of its tunnel list): texts may also hold
  'wg_lists' {rule section: text of route_policy.<rule>.profiles of a WireGuard rule (lines '<group_id>_<peer_id>')} - the tunnel's
  GL list is the source of its server list (wg_list_paths); the GL group only when the rule has no readable list (VPN-OWN-164
  names the group peers left out).
-73 indep (owner 24.11 ~15:15 «если я в GL вообще выключу VPN... чтобы наш VPN работал без GL»): «enabled» in GL never decides what
  the module may use - every route_policy rule is a data source, the enabled ones first (GL order), then the disabled ones (VPN-OWN-172
  names each disabled rule taken). The module keeps its OWN copy (ov_main: model.json + secrets.json 0600 + lists/<set>.list) and runs
  from it; GL is read again only on «Обновить из GL» or by the daemon's comparison (gl_sync). Pure helpers of that copy: own_lists
  (the lane target lists into the module's store), compare (GL now vs the copy: new / gone servers, new / gone tunnels, changed lists),
  merge_new (only ADDITIONS - new servers of a tunnel of the same account, new OpenVPN hosts of the same login - into the copy while
  the mode runs; nothing is ever removed or restructured), known_names (the copy's resolved names, so a comparison never waits on DNS)."""
import copy
import re

import ov_codes
import ov_lanes
import ov_ovprof
import ov_uci

DEV_PREFIX = 'ovw'
MAX_TUNNELS = 8
MAX_CHANNELS = 8
MAX_SERVERS = 32
TABLE_BASE = 5200
LANE_PRIO_BASE = 5210
PAIR_PRIO = 5290
SUPPRESS_PRIO = 5200  # Ф2 (N4): iif br-lan lookup main suppress_prefixlength 0 - local subnets never into a tunnel
MARK_SHIFT = 16
MARK_MASK = '0x00ff0000'
DEFAULT_MTU = 1420
DEFAULT_KEEPALIVE = 25
LAN = 'br-lan'

KEY = re.compile(r'[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=\Z')
LABEL = re.compile(r'[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\Z')
PORT = re.compile(r'[0-9]{1,5}\Z')
SETNAME = re.compile(r'[A-Za-z0-9_]{1,31}\Z')
LISTPATH = re.compile(r'/etc/[A-Za-z0-9_./-]{1,200}\Z')
DISPLAY = re.compile(r'[A-Za-z0-9 #._()+-]{1,64}\Z')
UNSAFE = re.compile(r'[\x00-\x1f\x7f`$;|&<>"\'\\]')
COUNTRY = re.compile(r'[a-z]{2}\Z')
SERVER_NAME = re.compile(r'([a-z]{2})[0-9]{1,5}\.[a-z0-9.-]+\Z')          # de1554.nordvpn.com
RELAY_NAME = re.compile(r'([a-z]{2})-([a-z]{3})-wg-[0-9]{1,4}\.[a-z0-9.-]+\Z')  # de-fra-wg-001.relays.example
POOL = re.compile(r'[a-z0-9.-]+\.wg\.nordhold\.net\Z')                       # product rule (wg_endpoint_fix.valid_pool)
POOL_PLACE = re.compile(r'([a-z-]+)\.([a-z]{2})\.wg\.nordhold\.net\Z')        # berlin.de.wg.nordhold.net
GL_WG_CLIENT = re.compile(r'wgclient[1-9][0-9]{0,3}\Z')
GL_OVPN_CLIENT = re.compile(r'ovpnclient[1-9][0-9]{0,3}\Z')
PEER_SECTION = re.compile(r'peer_[0-9]{1,9}\Z')
VPN_LIST = re.compile(r'/etc/vpn_profiles\.d/profile[0-9]{1,9}\Z')  # a12-72e Ф6: GL's server list of a tunnel
WG_LIST_LINE = re.compile(r'(?:[0-9]{1,9}_|peer_)([0-9]{1,9})\Z')  # a12-72e merge (s14): '10004_2079' (the stand) / 'peer_2079'
OVPN_PATH = re.compile(r'/etc/openvpn/[A-Za-z0-9._/-]{1,200}\Z')      # GL's OpenVPN store (profiles, auth files)
LIST_SEC = re.compile(r'[A-Za-z0-9_]{1,40}\Z')
MAX_LIST = 32
# a12-111 mt6000fit (F1/F3, MT6000 01.12): a NordVPN server NAME (the address proof asks the provider database for exactly this name)
NORD_NAME = re.compile(r'[a-z]{2}[0-9]{1,5}\.nordvpn\.com\Z')
NORD_PORT = 51820  # NordLynx: the port of every NordVPN WireGuard server (GL writes it into the end_point of the chosen peer)
LOCATION = re.compile(r'[A-Za-z .-]{1,40},([A-Za-z .-]{1,40})\Z')  # GL 'location' of a provider peer: 'Germany,Berlin'


def C(key):
    return ov_codes.code(key)


def valid_key(v):
    return isinstance(v, str) and KEY.match(v) is not None


def ipv4(v):
    """Dotted IPv4 (no leading zeros) or None; 0.x, 127.x, >= 224.x and 169.254.x are refused (product rule wg_seed)."""
    if not isinstance(v, str):
        return None
    parts = v.split('.')
    if len(parts) != 4:
        return None
    out = []
    for p in parts:
        if not re.match(r'(0|[1-9][0-9]{0,2})\Z', p) or int(p) > 255:
            return None
        out.append(int(p))
    if out[0] == 0 or out[0] == 127 or out[0] >= 224 or (out[0] == 169 and out[1] == 254):
        return None
    return '%d.%d.%d.%d' % tuple(out)


def valid_host(h):
    if not isinstance(h, str) or len(h) < 1 or len(h) > 253 or re.match(r'[0-9.]+\Z', h):
        return False
    labels = h.split('.')
    return len(labels) >= 2 and all(LABEL.match(l) for l in labels)


def endpoint(v):
    """'host:port' -> (host, port) or None. One colon only (IPv6 endpoints are a separate acceptance)."""
    if not isinstance(v, str) or v.count(':') != 1:
        return None
    host, port = v.split(':')
    host = host.lower()
    if not PORT.match(port) or not 1 <= int(port) <= 65535:
        return None
    if ipv4(host) is None and not valid_host(host):
        return None
    return host, int(port)


def address(v):
    """'10.5.0.2' or '10.5.0.2/32' -> '10.5.0.2/32' or None."""
    if not isinstance(v, str):
        return None
    ip, _, pre = v.partition('/')
    if ipv4(ip) is None:
        return None
    if pre == '' and '/' not in v:
        return ip + '/32'
    if not re.match(r'(0|[1-9][0-9]?)\Z', pre) or int(pre) > 32:
        return None
    return ip + '/' + pre


def bounded_int(v, lo, hi, default):
    v = ov_uci.one(v)
    if isinstance(v, str) and re.match(r'[0-9]{1,6}\Z', v) and lo <= int(v) <= hi:
        return int(v)
    return default


def place(name, host, explicit):
    """(country, city) of a server: explicit GL field, then the server name, the relay name, the pool host; else None."""
    country, city = None, None
    if isinstance(explicit, str) and COUNTRY.match(explicit.lower()):
        country = explicit.lower()
    for text in (name, host):
        if country is not None or not isinstance(text, str):
            continue
        t = text.lower()
        m = SERVER_NAME.match(t)
        if m:
            country = m.group(1)
            continue
        m = RELAY_NAME.match(t)
        if m:
            country, city = m.group(1), m.group(2)
            continue
        m = POOL_PLACE.match(t)
        if m:
            country, city = m.group(2), m.group(1)
    if city is None and isinstance(host, str):
        m = POOL_PLACE.match(host.lower())
        if m and m.group(2) == country:
            city = m.group(1)
    return country, city


def provider_of(name, host):
    """Ф2 (owner decision #7, provider-neutral model): 'nordvpn' for NordVPN server names/hosts and its pools, otherwise
    'wg' (any WireGuard .conf). Later importers add 'proton', 'surfshark', 'mullvad', 'own', 'tailscale'."""
    for v in (host, name):
        if isinstance(v, str):
            v = v.lower()
            if v.endswith('.nordvpn.com') or (POOL.match(v) and len(v) > len('.wg.nordhold.net')):
                return 'nordvpn'
    import ov_prov  # a12-111 item 31: Proton (its hosts, its Free server names US-FREE#125, proton-* names) - the reserve provider
    for v in (host, name):
        if isinstance(v, str) and ov_prov.provider_of(v, None) == 'proton':
            return 'proton'
    return 'wg'


def group_identity(identities, peer_groups, group):
    """a12-111 mt6000fit (Nano nordkeys D-hook F6): the NordVPN account of a GL group -> the id of the first NordVPN identity the import
    made from a peer of that group (peer_groups {peer section: group_id}), or None. NordLynx: one private key + address per ACCOUNT, so
    a group's keyless peers take the account of its keyed peer even when that peer is in another GL tunnel."""
    if group is None:
        return None
    for x in identities or []:
        src = x.get('source') if isinstance(x, dict) else None
        sec = src[len('wireguard:'):] if isinstance(src, str) and src.startswith('wireguard:') else None
        if x.get('provider') == 'nordvpn' and isinstance(x.get('id'), str) and sec is not None and peer_groups.get(sec) == group:
            return x['id']
    return None


def _note(notes, key, source, detail=None):
    n = {'code': C(key), 'source': source}
    if detail is not None:
        n['detail'] = detail
    notes.append(n)


def read_peer(sec, resolve=None):
    """A GL `wireguard.peer_N` section -> (server_fields, identity_fields, refusal_key). Pure; secrets stay in the fields
    'private_key' / 'psk' and are moved out by import_gl.
    a72c B3: GL stores the end_point of its WireGuard servers by NAME (de1402.nordvpn.com:51820). `resolve(name)` (given by
    import_gl: a name -> IPv4 text or None) turns it into the address `wg set` needs (a name must never reach `wg set`, stage A
    T8); the name stays in server['resolved_from']. Without a resolver, or when the name does not resolve, the old refusal
    VPN-OWN-104 stays. A city POOL address is never resolved (its key belongs to one server)."""
    raw = {}
    for opt in ('private_key', 'public_key', 'presharedkey', 'preshared_key', 'end_point', 'endpoint', 'address_v4',
                'address', 'name', 'country', 'group_id', 'mtu', 'persistent_keepalive', 'dns'):
        if opt in sec:
            raw[opt] = sec[opt]
    for opt in ('private_key', 'public_key', 'presharedkey', 'preshared_key', 'end_point', 'endpoint', 'name', 'country',
                'group_id'):
        v = ov_uci.one(raw.get(opt))
        if v is not None and UNSAFE.search(v):
            return None, None, 'OWN-VALUE-UNSAFE'
    for v in ov_uci.many(raw.get('address_v4')) + ov_uci.many(raw.get('address')) + ov_uci.many(raw.get('dns')):
        if UNSAFE.search(v):
            return None, None, 'OWN-VALUE-UNSAFE'
    priv, pub = ov_uci.one(raw.get('private_key')), ov_uci.one(raw.get('public_key'))
    psk = ov_uci.one(raw.get('presharedkey')) or ov_uci.one(raw.get('preshared_key')) or None
    if not priv or not pub:
        return None, None, 'OWN-WG-KEY-MISSING'
    if not valid_key(priv) or not valid_key(pub) or (psk is not None and not valid_key(psk)) or priv == pub:
        return None, None, 'OWN-WG-KEY-BAD'
    ep = endpoint(ov_uci.one(raw.get('end_point')) or ov_uci.one(raw.get('endpoint')))
    if ep is None:
        return None, None, 'OWN-WG-ENDPOINT-BAD'
    addrs = ov_uci.many(raw.get('address_v4')) or [a for a in ov_uci.many(raw.get('address')) if ':' not in a]
    addrs = [address(a) for a in addrs]
    if not addrs or any(a is None for a in addrs):
        return None, None, 'OWN-WG-ADDRESS-BAD'
    name = ov_uci.one(raw.get('name'))
    name = name if isinstance(name, str) and DISPLAY.match(name) else None
    country, city = place(name, ep[0], ov_uci.one(raw.get('country')))
    dns = [d for d in (ipv4(x) for x in ov_uci.many(raw.get('dns'))) if d is not None]
    server = {'name': name, 'host': ep[0], 'port': ep[1], 'pub': pub, 'psk': psk, 'country': country, 'city': city,
              'group': ov_uci.one(raw.get('group_id')),
              'keepalive': bounded_int(raw.get('persistent_keepalive'), 0, 65535, DEFAULT_KEEPALIVE)}
    identity = {'private_key': priv, 'address': addrs, 'mtu': bounded_int(raw.get('mtu'), 1280, 1500, DEFAULT_MTU),
                'dns': dns}
    if POOL.match(ep[0]) and len(ep[0]) > len('.wg.nordhold.net'):
        server['proposed_host'] = name.lower() if name and SERVER_NAME.match(name.lower()) else None
        return server, identity, 'OWN-WG-ENDPOINT-POOL'
    if ipv4(ep[0]) is None:  # stage A (T8): a name never reaches `wg set` (wg would resolve it itself for >= 72 s)
        ip = ipv4(resolve(ep[0])) if resolve is not None else None
        if ip is None:
            return server, identity, 'OWN-HOST-NOT-IPV4'
        server['host'] = ip
        server['resolved_from'] = ep[0]
    return server, identity, None


def _rule_shape(r):
    """'pair' (all traffic), 'lane' (destination set) or None (unsupported)."""
    def empty(k):
        v = r.get(k)
        return v is None or v == '' or v == []
    if not empty('from_type') or not empty('from'):
        return None
    if empty('to_type') and empty('to') and empty('to_list_external') and (empty('to_manual') or r.get('to_manual') == '0'):
        return 'pair'
    if r.get('to_type') == 'ipset' and isinstance(r.get('to'), str) and SETNAME.match(r['to']):
        lst = r.get('to_list_external')
        if lst is None or (isinstance(lst, str) and LISTPATH.match(lst) and '..' not in lst):
            return 'lane'
    return None


def list_secs(text):
    """a12-72e Ф6: a GL server list file (/etc/vpn_profiles.d/profile<id>: one uci section per line) -> the section names
    in order, each once, at most MAX_LIST (an unreadable line is skipped)."""
    out = []
    for line in text.split('\n') if isinstance(text, str) else []:
        x = line.strip()
        if LIST_SEC.match(x) and x not in out and len(out) < MAX_LIST:
            out.append(x)
    return out


def _rules(route_policy):
    """-73 indep: every route_policy rule - the ENABLED ones first (GL order), then the disabled ones (GL order). «enabled» in GL only
    orders them (the pair's primary is the rule GL runs); it never decides what the module may use (the module's hand-off switches every
    GL rule off itself, the owner may switch GL's VPN off entirely - the data stays usable)."""
    rules = [r for r in route_policy or [] if r.get('.type') == 'rule']
    return [r for r in rules if r.get('enabled') == '1'] + [r for r in rules if r.get('enabled') != '1']


def lane_gl_id(rp_text, setname, gl_list):
    """-81: the identity of the GL rule behind a lane: '<tunnel_id>.<via_type>.<hash of the rule's name>' | None (GL has no such rule). GL
    names the set by the tunnel id (dst_net<id>), so the id alone never tells a new rule that got the same number: protocol + name do."""
    ids = []  # two rules with one set: the smallest identity (GL's order / the on-off state never changes it)
    for r in _rules(ov_uci.parse_show(rp_text if isinstance(rp_text, str) else '')[0]):
        if r.get('to') == setname and ov_uci.one(r.get('to_list_external')) == gl_list:
            tid, via, name = (ov_uci.one(r.get(k)) for k in ('tunnel_id', 'via_type', 'name'))
            part = [x if isinstance(x, str) and re.match(r'[A-Za-z0-9_]{1,31}\Z', x) else '-' for x in (tid, via)]
            ids.append('%s.%s.%s' % (part[0], part[1], ov_lanes.text_hash(name if isinstance(name, str) else '')))
    return min(ids) if ids else None


def lane_ids(model, rp_text):
    """-81: targets['gl_id'] of every lane of a just imported model (changed in place)."""
    for c in (model or {}).get('channels') or []:
        t = c.get('targets') if c.get('role') == 'lane' else None
        if isinstance(t, dict):
            gid = lane_gl_id(rp_text, t.get('set'), t.get('gl_list') or t.get('list'))
            if gid is not None:
                t['gl_id'] = gid


def _parsed(texts):
    out = {}
    for cfg in ('network', 'ovpnclient', 'route_policy'):
        t = texts.get(cfg) if isinstance(texts, dict) else None
        out[cfg] = ov_uci.parse_show(t if isinstance(t, str) else '')[0]
    return out


def _net_by(parsed):
    return {x['.name']: x for x in parsed['network'] if x.get('.type') == 'interface'}


def rule_via(rule, net_by):
    """a12-111 mt6000fit F4: the GL client of a route_policy rule. GL may keep a rule without `via` (MT6000 01.12: the switched-off
    «Ютуб_через_Германию» has via_type openvpn, group_id 96690, client_id 9, no via). Then the client is derived: the ONE GL interface
    whose network config is the rule's client (openvpn: '<group_id>_<client_id>' with proto ovpnclient, wireguard: 'peer_<peer_id>'
    with proto wgclient). No such interface (GL makes it only when the rule is switched on) or two of them -> None: never a guess, the
    rule stays named by VPN-OWN-029 (detail via_type=..., client=...)."""
    via = ov_uci.one(rule.get('via'))
    if via is not None:
        return via
    vt = ov_uci.one(rule.get('via_type'))
    if vt == 'openvpn':
        gid, cid = ov_uci.one(rule.get('group_id')), ov_uci.one(rule.get('client_id'))
        ok = all(isinstance(x, str) and re.match(r'[0-9]{1,9}\Z', x) for x in (gid, cid))
        cfg, proto, rx = ('%s_%s' % (gid, cid) if ok else None), 'ovpnclient', GL_OVPN_CLIENT
    elif vt == 'wireguard':
        pid = ov_uci.one(rule.get('peer_id'))
        ok = isinstance(pid, str) and re.match(r'[0-9]{1,9}\Z', pid) is not None
        cfg, proto, rx = ('peer_' + pid if ok else None), 'wgclient', GL_WG_CLIENT
    else:
        return None
    if cfg is None:
        return None
    hits = sorted(n for n, x in (net_by or {}).items() if rx.match(n) and x.get('proto') == proto and ov_uci.one(x.get('config')) == cfg)
    return hits[0] if len(hits) == 1 else None


def rule_client(rule):
    """a12-111 mt6000fit F4: the GL client a rule without `via` names ('96690_9' / 'peer_2008') for the VPN-OWN-029 detail, or None."""
    vt = ov_uci.one(rule.get('via_type'))
    if vt == 'openvpn':
        gid, cid = ov_uci.one(rule.get('group_id')), ov_uci.one(rule.get('client_id'))
        if all(isinstance(x, str) and re.match(r'[0-9]{1,9}\Z', x) for x in (gid, cid)):
            return '%s_%s' % (gid, cid)
    elif vt == 'wireguard':
        pid = ov_uci.one(rule.get('peer_id'))
        if isinstance(pid, str) and re.match(r'[0-9]{1,9}\Z', pid):
            return 'peer_' + pid
    return None


def _ovpn_rules(parsed):
    """The route_policy rules (-73 indep: enabled or not, _rules order) through a GL OpenVPN client -> [(rule, via, network config)]."""
    net_by = _net_by(parsed)
    out = []
    for r in _rules(parsed['route_policy']):
        via = rule_via(r, net_by)  # a12-111 mt6000fit F4
        if isinstance(via, str) and GL_OVPN_CLIENT.match(via):
            out.append((r, via, ov_uci.one(net_by.get(via, {}).get('config'))))
    return out


def read_ok(path, kind):
    """a12-72e Ф6 (Nano p3 D3, defence in depth): may cmd_import read this GL file? kind 'list' = a GL server list
    (/etc/vpn_profiles.d/profileN), 'ovpn' = a profile or an auth file of GL's OpenVPN store (/etc/openvpn/...), 'lane' = a lane
    target list (/etc/...); never a path with `..`."""
    if not isinstance(path, str) or '..' in path:
        return False
    rx = {'list': VPN_LIST, 'ovpn': OVPN_PATH, 'lane': LISTPATH}.get(kind)
    return rx is not None and rx.match(path) is not None


def ovpn_list_paths(texts):
    """a12-72e Ф6 (pure): the GL server lists cmd_import reads -> {rule section: path} (only /etc/vpn_profiles.d/profileN)."""
    out = {}
    for r, _via, _cfg in _ovpn_rules(_parsed(texts)):
        path = ov_uci.one(r.get('profiles'))
        if isinstance(path, str) and VPN_LIST.match(path):
            out[r['.name']] = path
    return out


def wg_list_paths(texts):
    """a12-72e merge (s14, pure): the GL server lists of the WireGuard rules (-73 indep: enabled or not) cmd_import reads -> {rule
    section: path} (only /etc/vpn_profiles.d/profileN). GL's own walk (tunnel-switch.sh) takes a WireGuard tunnel's servers from this list."""
    out = {}
    parsed = _parsed(texts)
    net_by = _net_by(parsed)
    for r in _rules(parsed['route_policy']):
        via = rule_via(r, net_by)  # a12-111 mt6000fit F4
        if isinstance(via, str) and GL_WG_CLIENT.match(via):
            path = ov_uci.one(r.get('profiles'))
            if isinstance(path, str) and VPN_LIST.match(path):
                out[r['.name']] = path
    return out


def wg_list_peers(text):
    """a12-72e merge (s14): a GL WireGuard server list (one line per server, '<group_id>_<peer_id>': the stand's profile5841 has
    '10004_2079') -> the wireguard peer sections in the list order (peer_<peer_id>), each once; a line 'peer_N' is taken as is."""
    out = []
    for x in list_secs(text):
        m = WG_LIST_LINE.match(x)
        if m and 'peer_' + m.group(1) not in out:
            out.append('peer_' + m.group(1))
    return out


def _sec_path(sections, sec):
    x = next((y for y in sections if y.get('.name') == sec), None)
    path = ov_uci.one(x.get('path')) if x else None
    return path if isinstance(path, str) and OVPN_PATH.match(path) and '..' not in path.split('/') else None


def ovpn_profile_paths(texts, lists=None):
    """a12-72e Ф6 (pure): {ovpnclient section: profile path} cmd_import reads - the current client of every OpenVPN rule
    and every section of its server list (lists = {rule section: list text}); only GL's store /etc/openvpn/...."""
    parsed = _parsed(texts)
    out = {}
    for r, _via, cfg in _ovpn_rules(parsed):
        for sec in _ovpn_secs(cfg, r['.name'], lists):
            path = _sec_path(parsed['ovpnclient'], sec)
            if path is not None:
                out[sec] = path
    return out


def ovpn_auth_paths(profiles):
    """a12-72e Ф6 (pure): the GL auth files the read profiles name (auth-user-pass /etc/openvpn/...), sorted, each once."""
    out = set()
    for text in (profiles or {}).values() if isinstance(profiles, dict) else []:
        prof, _b, bad = ov_ovprof.parse_profile(text)
        a = prof.get('auth_file') if bad is None else None
        if isinstance(a, str) and OVPN_PATH.match(a) and '..' not in a.split('/'):  # Nano merge72e p2 X1: GL's store only
            out.add(a)
    return sorted(out)


def lane_list_paths(texts):
    """a12-72e Ф6 (pure): the target lists of the lane rules (-73 indep: enabled or not; their content decides one lane, two
    protocols, and the module keeps its own copy of each)."""
    out = []
    for r in _rules(_parsed(texts)['route_policy']):
        if _rule_shape(r) == 'lane':
            path = ov_uci.one(r.get('to_list_external'))
            if isinstance(path, str) and LISTPATH.match(path) and '..' not in path and path not in out:
                out.append(path)
    return sorted(out)


def _ovpn_secs(cfg, rule, lists):
    secs = [cfg] if isinstance(cfg, str) and LIST_SEC.match(cfg) else []
    for x in list_secs((lists or {}).get(rule) if isinstance(lists, dict) else None):
        if x not in secs:
            secs.append(x)
    return secs


def _ovpn_login(sections, cfg, prof, blobs, auths):
    """-> (user, password, source) - the profile's own login first (what GL's openvpn uses: the inline block, the GL auth
    file), then ovpnclient.<client>.username/password, then the client's group section (type 'groups')."""
    if isinstance(blobs.get('auth'), str):
        u, p = ov_ovprof.login_text(blobs['auth'])
        if u is not None:
            return u, p, 'inline'
    if prof.get('auth_file'):
        u, p = ov_ovprof.login_text((auths or {}).get(prof['auth_file']) if isinstance(auths, dict) else None)
        if u is not None:
            return u, p, 'file'
    sec = next((x for x in sections if x.get('.name') == cfg), {})
    u, p = ov_uci.one(sec.get('username')), ov_uci.one(sec.get('password'))
    if u and p:
        return u, p, 'client'
    gid = ov_uci.one(sec.get('group_id'))
    g = next((x for x in sections if x.get('.type') == 'groups' and gid is not None
              and ov_uci.one(x.get('group_id')) == gid), None) if gid else None
    if g is not None and ov_uci.one(g.get('username')) and ov_uci.one(g.get('password')):
        return ov_uci.one(g.get('username')), ov_uci.one(g.get('password')), 'group'
    return u, p, None


def _ovpn_entry(via, cfg, shape, sections, texts, n, secrets, notes, rule=None, unrun=None):
    """Stage G part 2: a GL OpenVPN client -> the ov_ovprof model entry (kind 'ovpn', device ovoN) when the executor read
    its profile (texts['ovpn_profiles'][<network config>] = the .ovpn text) and the login was found; otherwise the
    stage-1 record VPN-OWN-009. a12-72e Ф6: + every profile of the rule's GL server list (texts['ovpn_lists'][rule]) -
    one tunnel walks all of them (the golden rule inside the protocol); the login per _ovpn_login.
    a12-73: unrun = why the openvpn binary cannot run at all (opts['ovpn_unrunnable'], ov_ovrun.caps): the client stays out of the
    pair and the lanes (VPN-OWN-167) - the model never pretends an OpenVPN member that can never start."""
    source = 'ovpnclient:' + (cfg or '?')
    base = {'gl_iface': via, 'source': source, 'role': shape, 'code': C('OWN-OVPN-DEFERRED')}
    if isinstance(unrun, str) and unrun:
        _note(notes, 'OWN-OVPN-UNRUNNABLE', source, unrun)
        base.update(code=C('OWN-OVPN-UNRUNNABLE'), reason=unrun)
        return base
    profiles = texts.get('ovpn_profiles') if isinstance(texts.get('ovpn_profiles'), dict) else {}
    # a profile of the list that could not be read stays in the items (merge names it: VPN-OWN-123 reason unread)
    items = [{'sec': x, 'text': profiles.get(x)} for x in _ovpn_secs(cfg, rule, texts.get('ovpn_lists'))]
    if not any(isinstance(x['text'], str) for x in items):
        return base
    prof, blobs, mnotes = ov_ovprof.merge(items)
    bad = None
    if prof is None:
        bad = {'code': C('OWN-OVPN-PROFILE-BAD'), 'reason': mnotes[0][2] if mnotes else 'text'}
    else:
        for key, sec, reason in mnotes:
            _note(notes, key, 'ovpnclient:' + str(sec), reason)
        tid = 'v%d' % n
        u, p, how = _ovpn_login(sections, cfg, prof, blobs, texts.get('ovpn_auth'))
        got, why = ov_ovprof.secrets_of(tid, blobs, u, p)
        if why is not None:
            bad = {'code': C('OWN-OVPN-PROFILE-BAD'), 'reason': 'credentials'}
    if bad is not None:
        _note(notes, 'OWN-OVPN-PROFILE-BAD', source, bad['reason'])
        base['reason'] = bad['reason']
        return base
    secrets.update(got)
    detail = 'servers=%d' % len(prof['servers'])
    if len(items) > 1:
        detail += ' profiles=%d' % len(items)
    if how != 'client':
        detail += ' login=%s' % how
    _note(notes, 'OWN-OVPN-IMPORTED', source, detail)
    return ov_ovprof.describe(prof, tid, 'ovo%d' % n, via, source, shape)


def _resolver(opts):
    """a72c B3: opts['resolved'] (a ready {name: ip} map) and/or opts['resolve'] (a function name -> ip | None, called once per
    name) -> (resolver or None, counters). A broken resolver is "not resolved", never an exception."""
    known = opts.get('resolved') if isinstance(opts.get('resolved'), dict) else {}
    fn = opts.get('resolve') if callable(opts.get('resolve')) else None
    stat = {'ok': 0, 'fail': 0}
    if not known and fn is None:
        return None, stat
    cache = {}

    def resolve(name):
        if name not in cache:
            ip = None
            if name in known:
                ip = known[name]
            elif fn is not None:
                try:
                    ip = fn(name)
                except Exception:  # noqa: BLE001 - any failure of the resolver = the name did not resolve
                    ip = None
            ip = ipv4(ip) if isinstance(ip, str) else None
            cache[name] = ip
            stat['ok' if ip else 'fail'] += 1
        return cache[name]
    return resolve, stat


def parse_nslookup(text):
    """`nslookup <name>` text (busybox / bind style) -> the IPv4 addresses of the ANSWER (the resolver's own address before the
    first `Name:` line is skipped), in order, each once. Unreadable -> []."""
    out, seen_name = [], False
    if not isinstance(text, str):
        return out
    for line in text.split('\n'):
        line = line.strip()
        if line.startswith('Name:'):
            seen_name = True
            continue
        m = re.match(r'Address(?: [0-9]+)?:\s*([0-9.]+)(?:[#:][0-9]+)?(?:\s.*)?\Z', line)
        if m and seen_name:
            ip = ipv4(m.group(1))
            if ip is not None and ip not in out:
                out.append(ip)
    return out


def parse_resolveip(text):
    """`resolveip -4 <name>` (one address per line) -> IPv4 list."""
    out = []
    for line in text.split('\n') if isinstance(text, str) else []:
        ip = ipv4(line.strip())
        if ip is not None and ip not in out:
            out.append(ip)
    return out


def _list_key(text):
    """The content of a lane target list as a comparable key (lines trimmed, comments and blanks dropped, sorted, once);
    None = unread or empty (never merged)."""
    if not isinstance(text, str):
        return None
    rows = sorted(set(x.strip() for x in text.split('\n') if x.strip() != '' and not x.strip().startswith('#')))
    return '\n'.join(rows) if rows else None


def import_gl(texts, opts=None):
    texts = texts if isinstance(texts, dict) else {}
    opts = opts if isinstance(opts, dict) else {}
    country_mode = 'any' if opts.get('country_mode') == 'any' else 'strict'
    resolver, rstat = _resolver(opts)
    notes = []
    parsed = {}
    for cfg in ('network', 'wireguard', 'ovpnclient', 'route_policy'):
        text = texts.get(cfg)
        secs, bad = ov_uci.parse_show(text if isinstance(text, str) else '')
        parsed[cfg] = secs
        if bad:
            _note(notes, 'OWN-UCI-UNREADABLE', cfg, 'lines=%d' % bad)
    model = {'schema': 1, 'country_mode': country_mode, 'identities': [], 'servers': [], 'tunnels': [], 'channels': [],
             'openvpn': [], 'notes': notes}
    secrets = {}
    if not parsed['route_policy'] or not parsed['network']:
        _note(notes, 'OWN-UCI-UNREADABLE', 'route_policy' if not parsed['route_policy'] else 'network', 'empty')
        return model, secrets
    peers = [s for s in parsed['wireguard'] if s.get('.type') == 'peers' and PEER_SECTION.match(s['.name'])]
    peer_by = {s['.name']: s for s in peers}
    net_by = {s['.name']: s for s in parsed['network'] if s.get('.type') == 'interface'}

    server_by_source, identity_by_key, srv_by_id = {}, {}, {}
    peer_cache = {}

    def peer_read(section):
        if section not in peer_cache:
            peer_cache[section] = read_peer(peer_by[section], resolver)
        return peer_cache[section]

    def server_of(section):
        """Server id for a GL peer (imported once) or None with the refusal noted once."""
        source = 'wireguard:' + section
        if source in server_by_source:
            return server_by_source[source]
        srv, ident, refusal = peer_read(section)
        if srv is None:
            server_by_source[source] = None
            _note(notes, refusal, source)
            return None
        for other in model['servers']:
            if other['pub'] == srv['pub'] and other['host'] == srv['host'] and other['port'] == srv['port']:
                server_by_source[source] = None
                _note(notes, 'OWN-DUP-SERVER', source, other['id'])
                return None
        if len(model['servers']) >= MAX_TUNNELS * MAX_SERVERS:
            server_by_source[source] = None
            _note(notes, 'OWN-LIMIT', source, 'servers')
            return None
        ikey = (ident['private_key'], tuple(ident['address']), ident['mtu'])
        if ikey not in identity_by_key:
            iid = 'i%d' % (len(model['identities']) + 1)
            identity_by_key[ikey] = iid
            model['identities'].append({'id': iid, 'source': source, 'address': list(ident['address']),
                                        'mtu': ident['mtu'], 'dns': ident['dns'],
                                        'provider': provider_of(srv['name'], srv.get('resolved_from') or srv['host'])})
            secrets['key:' + iid] = ident['private_key']
        sid = 's%d' % (len(model['servers']) + 1)
        entry = {'id': sid, 'source': source, 'name': srv['name'], 'host': srv['host'], 'port': srv['port'],
                 'pub': srv['pub'], 'psk': srv['psk'] is not None, 'identity': identity_by_key[ikey],
                 'keepalive': srv['keepalive'], 'country': srv['country'], 'city': srv['city'], 'group': srv['group'],
                 'usable': refusal is None, 'provider': provider_of(srv['name'], srv.get('resolved_from') or srv['host'])}
        if srv.get('resolved_from') is not None:
            entry['host_name'] = srv['resolved_from']
        if refusal is not None:
            entry['code'] = C(refusal)
            entry['proposed_host'] = srv.get('proposed_host')
            _note(notes, refusal, source)
        if srv['psk'] is not None:
            secrets['psk:' + sid] = srv['psk']
        model['servers'].append(entry)
        srv_by_id[sid] = entry
        server_by_source[source] = sid
        return sid

    tunnel_by_iface = {}

    def keyless(sec, group, iid):
        """a12-111 mt6000fit: the HOOK of F3 (a GL provider peer with a NordVPN server name and NO key - MT6000 01.12 16:53: GL keeps the
        key and the address of the CHOSEN peer only). F3 lives on fix/a12-111-nordkeys: it returns here the record that waits for the
        public key and the station from the NordVPN country list through a tunnel ({'name', 'source', 'identity', 'port', 'keepalive',
        'country', 'city', 'group', 'provider'}; ov_proof.wanted / judge(pub=None) / apply_key / join take it from model['wait']).
        integ -111: F3 is in (ov_nordkeys.hook; the setting nord_keys off / a refusal = None: the peer stays skipped with VPN-OWN-003)."""
        import ov_nordkeys
        return ov_nordkeys.hook(peer_by.get(sec), group, iid, opts, lambda k, s: _note(notes, k, s))

    def wait_of(iface, order, ids, base, group, shape, tid):
        """a12-111 mt6000fit F1/F3: what of this GL tunnel waits for the proof through a tunnel -> a model['wait'] entry or None.
        servers = the pool-refused servers (VPN-OWN-006) of a tunnel without a usable server yet (F1: the tunnel is made when the first
        one is proven - only for the pair), keyless = the peers without a key (F3). The proof itself never goes past a tunnel
        (ov_main.cmd_prove: only through a live VPN device)."""
        sv = [srv_by_id[i] for i in ids if i in srv_by_id]  # Nano nordkeys D-hook F3: only known records
        pool = [s['id'] for s in sv if s.get('code') == C('OWN-WG-ENDPOINT-POOL')
                and isinstance(s.get('proposed_host'), str) and NORD_NAME.match(s['proposed_host'])]
        iid = (srv_by_id.get(base) or {}).get('identity') if base is not None else None
        if iid is None:
            iid = next((s.get('identity') for s in sv if s.get('provider') == 'nordvpn' and s.get('identity') is not None), None)
        if iid is not None and next((x for x in model['identities'] if x.get('id') == iid), {}).get('provider') != 'nordvpn':
            iid = None
        if iid is None:  # Nano nordkeys D-hook F6: the account of the GL GROUP (its keyed peer may sit in another GL tunnel)
            iid = group_identity(model['identities'], {k: ov_uci.one(v.get('group_id')) for k, v in peer_by.items()}, group)
        known = set()
        for x in model['servers']:
            for k in ('name', 'host_name', 'proposed_host'):
                if isinstance(x.get(k), str):
                    known.add(x[k].lower())
        kl = []
        for sec in order:
            if peer_read(sec)[2] != 'OWN-WG-KEY-MISSING':
                continue
            r = keyless(sec, group, iid)
            if r is not None and r['name'] not in known and len(kl) < MAX_SERVERS:
                known.add(r['name'])
                kl.append(r)
        if tid is None and (shape != 'pair' or not (pool or kl)):
            return None
        if tid is not None and not kl:
            return None
        w = {'gl_iface': iface, 'role': shape, 'tunnel': tid, 'servers': pool if tid is None else [], 'keyless': kl}
        model.setdefault('wait', []).append(w)
        _note(notes, 'OWN-PROOF-WAIT', 'network:' + iface, 'tunnel=%s pool=%d keyless=%d' % (tid or '-', len(w['servers']), len(kl)))
        return w

    def tunnel_of(rule, iface):
        if iface in tunnel_by_iface:
            return tunnel_by_iface[iface]
        net = net_by.get(iface, {})
        section = ov_uci.one(net.get('config'))
        if section not in peer_by:
            pid = ov_uci.one(rule.get('peer_id'))
            section = 'peer_' + pid if isinstance(pid, str) and re.match(r'[0-9]{1,9}\Z', pid) else None
        if section not in peer_by:
            tunnel_by_iface[iface] = None
            _note(notes, 'OWN-NO-WG-SERVER', 'network:' + iface, 'no peer')
            return None
        base = server_of(section)
        group = ov_uci.one(peer_by[section].get('group_id'))
        same_group = [s['.name'] for s in peers if s['.name'] != section and group is not None
                      and ov_uci.one(s.get('group_id')) == group]
        wl = texts.get('wg_lists') if isinstance(texts.get('wg_lists'), dict) else {}
        glist = [x for x in wg_list_peers(wl.get(rule.get('.name'))) if x in peer_by]
        out_of_list = []
        if glist:
            # a12-72e merge (s14): the tunnel's GL list (route_policy.<rule>.profiles) is the source of truth - GL walks exactly
            # it; the current GL peer first (what GL runs now), then the list order; group peers outside the list are left out
            order = [section] + [x for x in glist if x != section]
            out_of_list = [x for x in same_group if x not in order]
        else:
            order = [section] + same_group  # no readable GL list: every peer of the same GL group (as before)
        ids = []
        for sec in order:
            sid = server_of(sec)
            if sid is not None and sid not in ids:
                ids.append(sid)
        usable = [i for i in ids if srv_by_id[i]['usable']]
        if not usable:
            tunnel_by_iface[iface] = None
            w = wait_of(iface, order, ids, base, group, _rule_shape(rule), None)  # a12-111 mt6000fit F1: the tunnel comes when proven
            _note(notes, 'OWN-NO-WG-SERVER', 'network:' + iface, 'wait=proof' if w is not None else None)
            return None
        first = base if base in usable else usable[0]
        countries = None
        if country_mode == 'strict' and srv_by_id[first]['country'] is not None:
            countries = [srv_by_id[first]['country']]
        unknown = country_mode == 'strict' and countries is None  # Nano D9: «same country» never silently off
        if unknown:
            _note(notes, 'OWN-COUNTRY-UNKNOWN', srv_by_id[first]['source'], 'tunnel=' + iface)
        listed, other = [], []
        for i in ids:
            s = srv_by_id[i]
            if countries is not None and s['country'] not in countries:
                _note(notes, 'OWN-COUNTRY-OUTSIDE', s['source'], 'tunnel=' + iface)
                if s['country'] is not None:
                    other.append(i)  # Ф3: a lane may use them when its own country is dead (character normal/fast only)
                continue
            if unknown and s['host'] != srv_by_id[first]['host']:
                continue
            listed.append(i)
        if len(listed) > MAX_SERVERS:
            _note(notes, 'OWN-LIMIT', 'network:' + iface, 'servers')
            listed = listed[:MAX_SERVERS]
        # s14: the group peers the tunnel would have taken without its GL list (same country - the others never were in it)
        skipped = [x for x in out_of_list if peer_read(x)[0] is not None
                   and (countries is None or peer_read(x)[0]['country'] in countries)]
        if skipped:
            _note(notes, 'OWN-WG-GL-LIST', 'network:' + iface, 'list=%s servers=%d skipped=%s' % (
                ov_uci.one(rule.get('profiles')), len(listed), ','.join(skipped[:8])))
        if len(model['tunnels']) >= MAX_TUNNELS:
            tunnel_by_iface[iface] = None
            _note(notes, 'OWN-LIMIT', 'network:' + iface, 'tunnels')
            return None
        tid = 't%d' % (len(model['tunnels']) + 1)
        model['tunnels'].append({'id': tid, 'dev': '%s%d' % (DEV_PREFIX, len(model['tunnels']) + 1), 'kind': 'wg',
                                 'gl_iface': iface, 'identity': srv_by_id[first]['identity'], 'servers': listed,
                                 'active': first, 'countries': countries, 'cost': 0})
        if other:  # only when there are some (an empty list is the same in both twins: absent)
            model['tunnels'][-1]['other'] = other[:MAX_SERVERS]
        tunnel_by_iface[iface] = tid
        wait_of(iface, order, ids, base, group, _rule_shape(rule), tid)  # a12-111 mt6000fit F3: the keyless peers of this tunnel
        return tid

    pair_members, lanes = [], []
    seen_ovpn = set()
    for r in _rules(parsed['route_policy']):
        via = rule_via(r, net_by)  # a12-111 mt6000fit F4: a rule without `via` - its client derived (or None)
        rid = 'route_policy:' + r['.name']
        shape = _rule_shape(r)
        if shape is None:
            _note(notes, 'OWN-RULE-UNSUPPORTED', rid)
            continue
        if isinstance(via, str) and GL_OVPN_CLIENT.match(via):
            if via not in seen_ovpn and len(model['openvpn']) >= MAX_TUNNELS:
                # Nano a47f7baa X1: at most MAX_TUNNELS OpenVPN clients (ovo1..ovo49 + twins: devs() is empty from 50 on)
                _note(notes, 'OWN-OVPN-DEFERRED', rid, via)
                continue
            if via not in seen_ovpn:
                seen_ovpn.add(via)
                net = net_by.get(via, {})
                model['openvpn'].append(_ovpn_entry(via, ov_uci.one(net.get('config')), shape, parsed['ovpnclient'],
                                                    texts, len(model['openvpn']) + 1, secrets, notes, r['.name'],
                                                    opts.get('ovpn_unrunnable')))
            ov = next(e for e in model['openvpn'] if e.get('gl_iface') == via)
            if ov.get('kind') == 'ovpn':
                # stage G part 3: an imported OpenVPN tunnel is a channel member like a WG tunnel (pair: primary WG +
                # reserve OpenVPN as in the product; or a lane). Its device/route belong to the OpenVPN executor
                tid = ov['id']
            else:
                # every rule named (Nano D8), the model entry is one per client; a12-73: the binary cannot run -> VPN-OWN-167
                _note(notes, 'OWN-OVPN-UNRUNNABLE' if ov.get('code') == C('OWN-OVPN-UNRUNNABLE') else 'OWN-OVPN-DEFERRED', rid, via)
                continue
        elif not isinstance(via, str) or not GL_WG_CLIENT.match(via) or net_by.get(via, {}).get('proto') != 'wgclient':
            cl = rule_client(r) if ov_uci.one(r.get('via')) is None else None  # F4: which GL client has no interface
            _note(notes, 'OWN-RULE-UNSUPPORTED', rid, 'via' if cl is None else 'via via_type=%s client=%s' % (
                ov_uci.one(r.get('via_type')), cl))
            continue
        else:
            tid = tunnel_of(r, via)
        if tid is None:
            continue
        if r.get('enabled') != '1':  # -73 indep: a rule switched off in GL is still the module's data (named, never silent)
            _note(notes, 'OWN-GL-RULE-OFF', rid, via)
        if shape == 'pair':
            if tid not in pair_members:
                pair_members.append(tid)
        else:
            lanes.append((r, tid))
    n = 0
    if pair_members:
        n += 1
        model['channels'].append({'id': 'c%d' % n, 'role': 'pair', 'table': TABLE_BASE + n, 'prio': PAIR_PRIO,
                                  'mark': None, 'targets': None, 'members': pair_members[:2], 'active': pair_members[0],
                                  'primary': pair_members[0]})
        if len(pair_members) > 2:
            _note(notes, 'OWN-LIMIT', 'pair', 'members')
    # a12-72e Ф6: two lane rules with the same target list and members of different protocols = one lane, two members
    llists = texts.get('lane_lists') if isinstance(texts.get('lane_lists'), dict) else {}
    ovids = [e['id'] for e in model['openvpn'] if e.get('kind') == 'ovpn']
    groups = []
    for r, tid in lanes:
        key = _list_key(llists.get(ov_uci.one(r.get('to_list_external'))))
        host = next((g for g in groups if key is not None and g[2] == key and len(g[1]) == 1
                     and (g[1][0] in ovids) != (tid in ovids)), None)
        if host is not None:
            host[1].append(tid)
            # Nano merge72e p2 X2: the lane keeps the host rule's targets; another set name of this rule is named, never silent
            s2, s1 = ov_uci.one(r.get('to')), ov_uci.one(host[0].get('to'))
            _note(notes, 'OWN-LANE-MERGED', 'route_policy:' + r['.name'], 'lane=' + host[0]['.name'] + (
                ' set_not_used=%s' % s2 if isinstance(s2, str) and s2 != s1 else ''))
            continue
        groups.append([r, [tid], key])
    for r, members, _key in groups:
        if n >= MAX_CHANNELS:
            _note(notes, 'OWN-LIMIT', 'route_policy:' + r['.name'], 'channels')
            break
        n += 1
        model['channels'].append({'id': 'c%d' % n, 'role': 'lane', 'table': TABLE_BASE + n, 'prio': LANE_PRIO_BASE + n,
                                  'mark': '0x%08x' % (n << MARK_SHIFT),
                                  'targets': {'set': r['to'], 'list': ov_uci.one(r.get('to_list_external'))},
                                  'members': members, 'active': members[0]})
    if rstat['ok'] or rstat['fail']:
        _note(notes, 'OWN-HOST-RESOLVED', 'wireguard', 'ok=%d failed=%d' % (rstat['ok'], rstat['fail']))
    return model, secrets


# ----------------------------------------------------------------------------------------------------------------------------------
# -73 indep: the module's own copy of the GL data (pure; ov_main reads / writes the files). Python = Lua twin (lua/ov_import.lua),
# shared cases tests/ov_cases_indep.json.
LIST_DIR = 'lists'
# The format version of the module's copy (model.json 'store.schema'). A copy of another version (a model of an older build after a
# package upgrade - stage V -72e Н4: the -75 model stayed after the upgrade and the enable ran on it) is refreshed from GL at the next
# «enable» while GL has VPN data (GL empty: the old copy is used, VPN-OWN-171). Raise it whenever the import or the copy changes.
STORE_SCHEMA = 2


def store_stale(model):
    """Is the module's copy of another format version (or of a build before the copy existed)?"""
    st = (model or {}).get('store')
    return not (isinstance(st, dict) and st.get('schema') == STORE_SCHEMA)
OVPN_SAME = ('cipher', 'auth', 'comp_lzo', 'key_direction', 'tls', 'mtu')
# a12-81 (the page «Servers and lines», private/ownvpn/ui-servers-mockup): the owner's edits live IN the copy, in fields an older build
# ignores, so store.schema stays 2 (a raised schema would make an older build - and this one - replace an edited copy from GL):
#   model['own'] = {'v': 1, 'rev': n (grows with every change of the copy; the page's edit.base), 'edits': True once the owner changed
#     something (then GL only ADDS: merge_new), 'next': {'s','i','h': the next free id number - an id is never given twice},
#     'order': {'wg'|'ovpn': {'mode': 'fastest'|'list', 'pin': id, 'ids': [ids]}}, 'removed': [{key, proto, name, host, port}]}
#   server record (WireGuard servers[] / OpenVPN entry.servers[]): 'enabled' False, 'del' True (removed but still some tunnel's active
#     server: purged after the normal change), 'label', 'origin' 'manual'|'file' (absent = GL), 'country_by' 'user'
#   OpenVPN host: a stable 'id' 'h<N>' (one per host:port:proto, the same in every profile that has it), 'name', 'country'
#   tunnel / entry: 'out' (members the owner took out of the line: server ids / host records), 'countries', 'fallback'; entry 'mode', 'pin'
#   lane channel: 'enabled' False, 'label', 'fallback', 'other_protocol'
# Downgrade: an older build ignores all of it (off servers walk again; removed ones stay away until its «Update from GL»).
OWN_V = 1
X509_HOST = re.compile(r'(?:.*CN=)?([a-z0-9][a-z0-9.-]{0,250})\Z')


def own_of(model):
    o = (model or {}).get('own')
    return o if isinstance(o, dict) else {}


def own_rev(model):
    r = own_of(model).get('rev')
    return int(r) if isinstance(r, (int, float)) and not isinstance(r, bool) and r >= 0 else 0


def wg_key(s):
    """The name of a WireGuard server in own.removed (its public key: GL's address of one server may move)."""
    return 'wg:%s' % s.get('pub')


def ov_key(s):
    return 'ovpn:%s:%s:%s' % (s.get('host'), s.get('port'), s.get('proto'))


def removed_keys(model):
    r = own_of(model).get('removed')
    return set(x['key'] for x in r if isinstance(x, dict) and isinstance(x.get('key'), str)) if isinstance(r, list) else set()


def ov_entries(model):
    return [e for e in (model or {}).get('openvpn') or [] if isinstance(e, dict) and e.get('kind') == 'ovpn']


def ov_hosts(entry):
    """Every host record of an OpenVPN entry: its walk list + the ones the owner took out of the line."""
    out = [s for s in entry.get('servers') or [] if isinstance(s, dict)]
    return out + [s for s in entry.get('out') or [] if isinstance(s, dict)] if isinstance(entry.get('out'), list) else out


def id_top(items, prefix):
    """The next free number of the ids `<prefix><n>` of the records."""
    nums = [int(x['id'][1:]) for x in items if isinstance(x, dict) and isinstance(x.get('id'), str)
            and re.match(prefix + r'[0-9]{1,6}\Z', x['id'])]
    return max(nums or [0]) + 1


def id_items(model, prefix):
    """The records that carry the ids `<prefix><n>`: WireGuard servers (removed ones too), identities, OpenVPN hosts (also 'out')."""
    model = model if isinstance(model, dict) else {}
    if prefix == 's':
        return model.get('servers') or []
    if prefix == 'i':
        return model.get('identities') or []
    return [s for e in ov_entries(model) for s in ov_hosts(e)]


def _next_num(v):
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 1 <= v <= 999999 else 1


def seal_ids(model, prev=None):
    """a12-84 (stand -83, chan83 b6: «remove s10», then «add» gave s10 again): own.next of every prefix is raised above every id the copy
    holds NOW and above every id of `prev` (the copy this one replaces: «Обновить из GL», a full GL refresh), before anything can leave
    the copy (a removed record is purged later). A copy without own.next (an import, an older build) so never gives a known or once known
    id again: the controller's memory (failed_at, rank) is keyed by the id. Changes `model` in place (-> model), idempotent."""
    o = model.get('own')
    if not isinstance(o, dict):
        o = model['own'] = {'v': OWN_V, 'rev': 0}
    nx = o.get('next')
    if not isinstance(nx, dict):
        nx = o['next'] = {}
    pn = own_of(prev).get('next') if isinstance(prev, dict) else None
    pn = pn if isinstance(pn, dict) else {}
    for prefix in ('s', 'i', 'h'):
        nx[prefix] = max(id_top(id_items(model, prefix), prefix), _next_num(nx.get(prefix)), _next_num(pn.get(prefix)),
                         id_top(id_items(prev, prefix), prefix))
    return model


def next_id(model, prefix):
    """Takes the next id of 's' | 'i' | 'h' (own.next: an id once given is never given again, the controller's memory is keyed by it)."""
    nx = seal_ids(model)['own']['next']
    n = nx[prefix]
    nx[prefix] = n + 1
    return '%s%d' % (prefix, n)


def _ikey(ident, key):
    """The identity of an account across copies: its private key (secrets.json), addresses and MTU (like import_gl's identity_by_key).
    key False = no key (a12-85 Nano n85ids X1: the replaced copy's secrets.json unreadable / without this key): addresses and MTU only."""
    if not isinstance(key, str) and key is not False:
        return None
    addr = ident.get('address') if isinstance(ident.get('address'), list) else []
    return '%s|%s|%s' % (key if key is not False else '', ','.join(_txt(a) for a in addr), _txt(ident.get('mtu')))


def secrets_fit(prev, prev_secrets):
    """a12-85 (Nano n85ids X1): does the replaced copy's secrets.json fit it? None = yes (a key for every account of the copy) |
    'unreadable' (missing, damaged, not an object) | 'mismatch' (an account of the copy has no key in it: a power cut between the writes
    of model.json and secrets.json, a hand edit). renumber then recognises those accounts by their addresses and MTU (VPN-OWN-291)."""
    if not isinstance(prev, dict):
        return None
    if not isinstance(prev_secrets, dict):
        return 'unreadable'
    for x in id_items(prev, 'i'):
        if isinstance(x, dict) and isinstance(x.get('id'), str) and not isinstance(prev_secrets.get('key:' + x['id']), str):
            return 'mismatch'
    return None


def _txt(v):
    """A key part the same on both twins: a number as a whole number, anything else as text ('-' = absent)."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return '%.0f' % v
    return v if isinstance(v, str) else '-'


def renumber(model, secrets, prev, prev_secrets=None):
    """a12-85 (Nano review n84small X1): a FULL import (import_gl numbers its servers / identities s1.. / i1.. by position, upgrade gives
    the OpenVPN hosts h<N> from 1) replacing an existing copy could hand a NEW server an id of the replaced copy - and with it the
    controller's memory (failed_at, rank) of another server. Here, before anything stores or references the fresh copy, every record
    gets ITS id across copies: the same WireGuard server (public key + address + port, else the public key alone), the same account
    (private key + addresses + MTU), the same OpenVPN host (host:port:proto) keeps the id it had in `prev`; every other record gets a new
    id above everything `prev` ever gave (its records - removed ones too - and its own.next). The references follow (tunnels: servers,
    active, other, out, identity; servers: identity; secrets psk:<sid> / key:<iid>; the OWN-DUP-SERVER note). -> (model, secrets) new,
    the inputs are never changed; own.next is sealed above both copies. prev None / not a copy: the import's own ids, sealed."""
    m = copy.deepcopy(model)
    sec = dict(secrets) if isinstance(secrets, dict) else {}
    if not isinstance(prev, dict):
        return seal_ids(m), sec
    psec = prev_secrets if isinstance(prev_secrets, dict) else {}
    top = {p: max(id_top(id_items(prev, p), p), _next_num((own_of(prev).get('next') or {}).get(p))
                  if isinstance(own_of(prev).get('next'), dict) else 1) for p in ('s', 'i', 'h')}

    def fresh_id(p):
        n = top[p]
        top[p] = n + 1
        return '%s%d' % (p, n)

    def assign(recs, keyfns, prevrecs, p):
        """recs / prevrecs: [(record, [key per keyfn])] -> {index in recs: new id}; each id of prev is taken once."""
        out, used = {}, set()
        for j in range(len(keyfns)):
            known = {}
            for r, ks in prevrecs:
                if ks[j] is not None and ks[j] not in known and isinstance(r.get('id'), str):
                    known[ks[j]] = r['id']
            for i, (_r, ks) in enumerate(recs):
                if i not in out and ks[j] is not None and known.get(ks[j]) is not None and known[ks[j]] not in used:
                    out[i] = known[ks[j]]
                    used.add(known[ks[j]])
        for i in range(len(recs)):
            if i not in out:
                out[i] = fresh_id(p)
        return out

    def wkeys(s):
        return ['%s|%s|%s' % (_txt(s.get('pub')), _txt(s.get('host')), _txt(s.get('port'))), s.get('pub') if isinstance(s.get('pub'), str) else None]
    srv = [s for s in m.get('servers') or [] if isinstance(s, dict)]
    got = assign([(s, wkeys(s)) for s in srv], (0, 1), [(s, wkeys(s)) for s in id_items(prev, 's') if isinstance(s, dict)], 's')
    smap = {s['id']: got[i] for i, s in enumerate(srv) if isinstance(s.get('id'), str)}
    idn = [x for x in m.get('identities') or [] if isinstance(x, dict)]
    # pass 1: the same private key + addresses + MTU; pass 2 (a12-85 Nano n85ids X1): an account of the replaced copy whose key is not
    # readable (secrets_fit) is recognised by its addresses and MTU alone - one with a readable, different key is another account
    pk = [(x, psec.get('key:%s' % x.get('id'))) for x in id_items(prev, 'i') if isinstance(x, dict)]
    got = assign([(x, [_ikey(x, sec.get('key:%s' % x.get('id'))), _ikey(x, False)]) for x in idn], (0, 1),
                 [(x, [_ikey(x, k), None if isinstance(k, str) else _ikey(x, False)]) for x, k in pk], 'i')
    imap = {x['id']: got[i] for i, x in enumerate(idn) if isinstance(x.get('id'), str)}
    # OpenVPN hosts: one id per host:port:proto in every profile (as upgrade); the prev's id of the same host, else a new one
    known = {}
    for s in id_items(prev, 'h'):
        if isinstance(s, dict) and isinstance(s.get('id'), str):
            known.setdefault(ov_key(s), s['id'])
    hid = {}
    for e in ov_entries(m):
        for s in ov_hosts(e):
            k = ov_key(s)
            if k not in hid:
                hid[k] = known[k] if k in known else fresh_id('h')
            s['id'] = hid[k]
    for s in srv:
        if s.get('id') in smap:
            s['id'] = smap[s['id']]
        if s.get('identity') in imap:
            s['identity'] = imap[s['identity']]
    for x in idn:
        if x.get('id') in imap:
            x['id'] = imap[x['id']]
    for t in m.get('tunnels') or []:
        if not isinstance(t, dict):
            continue
        for k in ('servers', 'other', 'out'):
            if isinstance(t.get(k), list):
                t[k] = [smap.get(v, v) if isinstance(v, str) else v for v in t[k]]
        if isinstance(t.get('active'), str):
            t['active'] = smap.get(t['active'], t['active'])
        if isinstance(t.get('identity'), str):
            t['identity'] = imap.get(t['identity'], t['identity'])
    for w in m.get('wait') or []:  # a12-111 mt6000fit: the entries waiting for the proof follow the new ids too
        if not isinstance(w, dict):
            continue
        for k in ('servers', 'proven'):
            if isinstance(w.get(k), list):
                w[k] = [smap.get(v, v) if isinstance(v, str) else v for v in w[k]]
        for x in w.get('keyless') or []:
            if isinstance(x, dict) and isinstance(x.get('identity'), str):
                x['identity'] = imap.get(x['identity'], x['identity'])
    for n in m.get('notes') or []:
        if isinstance(n, dict) and n.get('code') == C('OWN-DUP-SERVER') and isinstance(n.get('detail'), str):
            n['detail'] = smap.get(n['detail'], n['detail'])
    out = {}
    for k, v in sec.items():
        if k.startswith('psk:') and k[4:] in smap:
            out['psk:' + smap[k[4:]]] = v
        elif k.startswith('key:') and k[4:] in imap:
            out['key:' + imap[k[4:]]] = v
        else:
            out[k] = v
    o = m.get('own')
    if isinstance(o, dict):
        o.pop('next', None)  # the import's own counter knew only its positional ids
    seal_ids(m, prev)
    nx = m['own']['next']
    for p in ('s', 'i', 'h'):
        nx[p] = max(nx[p], top[p])
    return m, out


def host_place(s):
    """(name, country) of an OpenVPN host from the certificate name its profile pins (CN=de1554.nordvpn.com), else (None, None)."""
    v = s.get('x509')
    m = X509_HOST.match(v) if isinstance(v, str) else None
    name = m.group(1) if m and '.' in m.group(1) else None
    return name, place(name, None, None)[0] if name else None


def upgrade(model):
    """a12-81 (pure, deterministic, idempotent): a copy of an older build gets the 'own' block and the stable ids of its OpenVPN hosts ->
    the new model (the input is never changed). Nothing else of the copy is touched: the walk stays exactly as it was."""
    m = copy.deepcopy(model)
    if not isinstance(m.get('own'), dict):
        m['own'] = {'v': OWN_V, 'rev': 0}
    for x in list(m.get('tunnels') or []) + ov_entries(m):  # the Lua twin writes an empty list as {}
        if isinstance(x, dict) and not isinstance(x.get('servers'), list):
            x['servers'] = []
    ids = {}
    for e in ov_entries(m):
        for s in ov_hosts(e):
            if isinstance(s.get('id'), str):
                ids.setdefault(ov_key(s), s['id'])
    for e in ov_entries(m):
        for s in ov_hosts(e):
            if not isinstance(s.get('id'), str):
                k = ov_key(s)
                if k not in ids:
                    ids[k] = next_id(m, 'h')
                s['id'] = ids[k]
            name, country = host_place(s)
            if name is not None and s.get('name') is None:
                s['name'] = name
            if country is not None and s.get('country') is None and s.get('country_by') is None:
                s['country'] = country
    return seal_ids(m)  # a12-84: every id the copy holds is in own.next before a removal can purge it


def own_lists(model, lane_lists, conf_dir):
    """The module's own copy of every lane target list -> {copy path: text}. A lane channel whose GL list was read gets
    targets['gl_list'] = GL's path (kept for the comparison with GL) and targets['list'] = its copy <conf>/lists/<set>.list (the
    lane runs from the copy even when GL's file is deleted). A list GL could not give keeps its GL path (nothing to copy)."""
    out = {}
    ll = lane_lists if isinstance(lane_lists, dict) else {}
    for c in (model or {}).get('channels') or []:
        t = c.get('targets') if c.get('role') == 'lane' else None
        if not isinstance(t, dict) or not isinstance(t.get('set'), str) or not SETNAME.match(t['set']):
            continue
        gl = t.get('gl_list') if isinstance(t.get('gl_list'), str) else t.get('list')
        text = ll.get(gl) if isinstance(gl, str) else None
        if not isinstance(text, str):
            continue
        path = '%s/%s/%s.list' % (conf_dir.rstrip('/'), LIST_DIR, t['set'])
        t['gl_list'], t['list'] = gl, path
        out[path] = text
    return out


def _wg_by_iface(model):
    """{gl_iface: {pub: server}} of the WireGuard tunnels of a model (its servers and its other-country servers)."""
    by_id = {s['id']: s for s in (model or {}).get('servers') or [] if isinstance(s, dict) and isinstance(s.get('id'), str)}
    out = {}
    for t in (model or {}).get('tunnels') or []:
        if t.get('kind', 'wg') != 'wg' or not isinstance(t.get('gl_iface'), str):
            continue
        x = out.setdefault(t['gl_iface'], {})
        for sid in list(t.get('servers') or []) + list(t.get('other') or []) + list(t.get('out') or []):  # a12-81: 'out' = known, not walked
            s = by_id.get(sid)
            if s is not None and isinstance(s.get('pub'), str):
                x.setdefault(s['pub'], s)
    return out


def _ov_by_iface(model):
    """{gl_iface: ['host:port:proto', ...]} of the imported OpenVPN tunnels of a model."""
    out = {}
    for e in (model or {}).get('openvpn') or []:
        if isinstance(e, dict) and e.get('kind') == 'ovpn' and isinstance(e.get('gl_iface'), str):
            out[e['gl_iface']] = ['%s:%s:%s' % (s.get('host'), s.get('port'), s.get('proto')) for s in ov_hosts(e)]
    return out


def _chan_sigs(model):
    """Nano indep p1 X1: {channel key ('pair' | 'lane:<set>'): sorted GL clients of its members} - the structure of the channels."""
    iface = {t['id']: t.get('gl_iface') for t in (model or {}).get('tunnels') or [] if isinstance(t, dict) and 'id' in t}
    iface.update({e['id']: e.get('gl_iface') for e in (model or {}).get('openvpn') or [] if isinstance(e, dict) and 'id' in e})
    out = {}
    for c in (model or {}).get('channels') or []:
        key = 'pair' if c.get('role') == 'pair' else 'lane:%s' % ((c.get('targets') or {}).get('set'))
        out[key] = sorted(str(iface.get(m)) for m in c.get('members') or [])
    return out


def _tomb_ifaces(stored, fresh, rm, ca):
    """a12-86: the GL clients of `fresh` that only lanes the owner removed (own.removed 'lane:<set>', absent in the copy) use."""
    iface = {t['id']: t.get('gl_iface') for t in (fresh or {}).get('tunnels') or [] if isinstance(t, dict) and 'id' in t}
    iface.update({e['id']: e.get('gl_iface') for e in (fresh or {}).get('openvpn') or [] if isinstance(e, dict) and 'id' in e})
    dead, live = set(), set()
    for c in (fresh or {}).get('channels') or []:
        key = 'pair' if c.get('role') == 'pair' else lane_key((c.get('targets') or {}).get('set'))
        to = dead if key in rm and key not in ca else live
        to.update(iface.get(m) for m in c.get('members') or [])
    return dead - live


def compare(stored, fresh, own=None, gl=None):
    """GL now (`fresh`, an import_gl model) vs the module's copy (`stored`) -> {'new': n servers GL has and the copy has not (WireGuard
    by public key, OpenVPN by host:port:proto, per GL client), 'usable': n of them usable now (an unresolved name / a pool is not),
    'gone': n servers of the copy GL no longer has, 'tunnels_new' / 'tunnels_gone': [GL clients], 'lists': [lane sets whose GL list
    differs from the copy]}. own = {copy path: text}, gl = {GL path: text}; a GL list that cannot be read is no difference (GL gone is
    not newer). A copy is never compared with an empty GL (the caller says VPN-OWN-171 instead)."""
    out = {'new': 0, 'usable': 0, 'gone': 0, 'tunnels_new': [], 'tunnels_gone': [], 'lists': [], 'channels': []}
    rm = removed_keys(stored)  # a12-81: what the owner removed is no news; what the owner added himself is not «gone» in GL
    mine = set(ov_key(s)[5:] for e in ov_entries(stored) for s in ov_hosts(e) if s.get('origin') in ('manual', 'file'))
    ca, cb = _chan_sigs(stored), _chan_sigs(fresh)  # Nano indep p1 X1: a lane / the pair added, removed or with other members in GL
    # a12-86: a lane the owner removed (own.removed 'lane:<set>') is no news
    # a12-111: a lane the owner created on the page (targets.origin 'owner', no GL rule behind it) is no difference with GL either
    made = {lane_key(c['targets'].get('set')) for c in (stored or {}).get('channels') or []
            if c.get('role') == 'lane' and isinstance(c.get('targets'), dict) and c['targets'].get('origin') == 'owner'}
    out['channels'] = sorted(k for k in set(ca) | set(cb) if ca.get(k) != cb.get(k) and not (k not in ca and k in rm)
                             and not (k in made and k not in cb))
    a, b = _wg_by_iface(stored), _wg_by_iface(fresh)
    oa, ob = _ov_by_iface(stored), _ov_by_iface(fresh)
    gone = _tomb_ifaces(stored, fresh, rm, ca)
    for iface in sorted(set(b) | set(ob)):
        if iface not in a and iface not in oa and iface not in gone:  # a12-86: a GL client only a removed lane uses is no news
            out['tunnels_new'].append(iface)
    for iface in sorted(set(a) | set(oa)):
        if iface not in b and iface not in ob:
            out['tunnels_gone'].append(iface)
    for iface in sorted(set(a) & set(b)):
        for pub in sorted(b[iface]):
            if pub not in a[iface] and 'wg:' + pub not in rm:
                out['new'] += 1
                out['usable'] += 1 if b[iface][pub].get('usable') else 0
        out['gone'] += len([p for p in a[iface] if p not in b[iface] and a[iface][p].get('origin') not in ('manual', 'file')])
    for iface in sorted(set(oa) & set(ob)):
        new = [k for k in ob[iface] if k not in oa[iface] and 'ovpn:' + k not in rm]
        out['new'] += len(new)
        out['usable'] += len(new)
        out['gone'] += len([k for k in oa[iface] if k not in ob[iface] and k not in mine])
    own = own if isinstance(own, dict) else {}
    gl = gl if isinstance(gl, dict) else {}
    for c in (stored or {}).get('channels') or []:
        t = c.get('targets') if c.get('role') == 'lane' else None
        if not isinstance(t, dict) or not isinstance(t.get('gl_list'), str) or t.get('list') == t['gl_list']:
            continue
        g = _list_key(gl.get(t['gl_list']))
        if g is not None and g != _list_key(own.get(t.get('list'))):
            out['lists'].append(t.get('set'))
    return out


def diff_any(d):
    """compare() found something?"""
    return isinstance(d, dict) and bool(d['new'] or d['gone'] or d['tunnels_new'] or d['tunnels_gone'] or d['lists']
                                        or d.get('channels'))


def diff_key(d):
    """A compare() result as a stable text (the same difference is reported once; the same text on both twins)."""
    return '|'.join(['%d' % d['new'], '%d' % d['usable'], '%d' % d['gone'], ','.join(d['tunnels_new']), ','.join(d['tunnels_gone']),
                     ','.join(x for x in d['lists'] if isinstance(x, str)), ','.join(d.get('channels') or [])])


def own_append(model, proto, sid):
    """A new server goes to the end of the owner's order of its protocol (no order given = nothing to do)."""
    x = (own_of(model).get('order') or {}).get(proto)
    ids = x.get('ids') if isinstance(x, dict) else None
    if isinstance(ids, list) and ids and sid not in ids:
        ids.append(sid)


def merge_new(stored, ssec, fresh, fsec):
    """Only ADDITIONS from GL into the module's copy (the mode may run; nothing of the copy is removed, renamed or restructured) ->
    (model, secrets, added [server ids / 'v1:host:port:proto']). A new WireGuard server (by public key) of a GL client the copy has a
    tunnel for joins that tunnel when it is usable: its servers when its country is the tunnel's (else its other-country list), at most
    MAX_SERVERS; its key (identity: private key + address + MTU) is the copy's identity with the same key, or a new identity of the copy
    (like import_gl: a tunnel may hold servers of several identities); the private key and its preshared key go to the secrets under the
    new ids. A new OpenVPN host joins the copy's OpenVPN tunnel of the same GL client when the login, the CA / TLS key and the options are
    the same, at most ov_ovprof.MAX_SERVERS. Inputs are never changed.
    a12-81: a server the owner removed (own.removed) or took out of the line ('out') never comes back; a server the copy already has
    (the same public key, address, port and account) joins under its own id, with the owner's name / country / switch; a new one goes to
    the end of the line and of the owner's order; ids are never given twice (own.next)."""
    m = upgrade(stored)
    rm = removed_keys(m)
    sec = dict(ssec) if isinstance(ssec, dict) else {}
    fsec = fsec if isinstance(fsec, dict) else {}
    fresh = fresh if isinstance(fresh, dict) else {}
    added = []

    m.setdefault('identities', [])
    m.setdefault('servers', [])

    def kof(key, i):
        return '%s\n%s\n%s' % (key, ','.join(i.get('address') or []), i.get('mtu'))
    ikey = {}
    for i in m['identities']:
        if isinstance(i, dict) and isinstance(sec.get('key:%s' % i.get('id')), str):
            ikey.setdefault(kof(sec['key:' + i['id']], i), i['id'])
    fby = {s['id']: s for s in fresh.get('servers') or [] if isinstance(s, dict)}
    fid_by = {i['id']: i for i in fresh.get('identities') or [] if isinstance(i, dict)}
    have = _wg_by_iface(m)
    for t in m.get('tunnels') or []:
        if t.get('kind', 'wg') != 'wg' or not isinstance(t.get('gl_iface'), str):
            continue
        ft = next((x for x in fresh.get('tunnels') or [] if x.get('kind', 'wg') == 'wg' and x.get('gl_iface') == t['gl_iface']),
                  None)
        if ft is None:
            continue
        pubs = have.get(t['gl_iface'], {})
        for fid in list(ft.get('servers') or []) + list(ft.get('other') or []):
            fs = fby.get(fid)
            if fs is None or not fs.get('usable') or not isinstance(fs.get('pub'), str) or fs['pub'] in pubs or wg_key(fs) in rm:
                continue
            fi = fid_by.get(fs.get('identity'))
            key = fsec.get('key:' + fi['id']) if fi is not None else None
            if not isinstance(key, str):
                continue
            home = t.get('countries') is None or fs.get('country') in t['countries']
            lst = t['servers'] if home else t.setdefault('other', [])
            if len(lst) >= MAX_SERVERS:
                continue
            k = kof(key, fi)
            if k not in ikey:
                ikey[k] = next_id(m, 'i')
                ni = copy.deepcopy(fi)
                ni['id'] = ikey[k]
                m['identities'].append(ni)
                sec['key:' + ikey[k]] = key
            # nanohigh (Nano A-hunt H05): a record the owner switched OFF is the same record too (it joins this line still off) - before, a
            # second, switched-on record of the same server was made: the owner's switch was walked past and its walk memory (id) lost
            known = next((x for x in m['servers'] if x.get('pub') == fs['pub'] and x.get('host') == fs.get('host')
                          and x.get('port') == fs.get('port') and x.get('identity') == ikey[k] and x.get('del') is not True), None)
            if known is not None:  # a12-81: the copy has it (another line, the owner's own): the same record, never a second one
                home = t.get('countries') is None or known.get('country') in t['countries']
                (t['servers'] if home else t.setdefault('other', [])).append(known['id'])
                pubs[fs['pub']] = known
                added.append(known['id'])
                continue
            sid = next_id(m, 's')
            e = copy.deepcopy(fs)
            e.update({'id': sid, 'identity': ikey[k]})
            m['servers'].append(e)
            lst.append(sid)
            if fs.get('psk') and isinstance(fsec.get('psk:' + fid), str):
                sec['psk:' + sid] = fsec['psk:' + fid]
            pubs[fs['pub']] = e
            added.append(sid)
            own_append(m, 'wg', sid)
    for e in m.get('openvpn') or []:
        if not isinstance(e, dict) or e.get('kind') != 'ovpn' or not isinstance(e.get('gl_iface'), str):
            continue
        fe = next((x for x in fresh.get('openvpn') or [] if isinstance(x, dict) and x.get('kind') == 'ovpn'
                   and x.get('gl_iface') == e['gl_iface']), None)
        if fe is None or any(fe.get(k) != e.get(k) for k in OVPN_SAME):
            continue
        a, b = sec.get(e.get('secrets')), fsec.get(fe.get('secrets'))
        if not isinstance(a, dict) or a != b:
            continue  # another login / CA / TLS key: never mixed into this tunnel
        for sv in fe.get('servers') or []:
            if len(e['servers']) >= ov_ovprof.MAX_SERVERS or ov_key(sv) in rm or any(ov_key(sv) == ov_key(x) for x in ov_hosts(e)):
                continue
            nh = copy.deepcopy(sv)
            same = next((x for e2 in ov_entries(m) for x in ov_hosts(e2) if ov_key(x) == ov_key(sv)), None)
            if same is not None:  # another profile has the host: the same id, name, country and switch
                for f in ('id', 'name', 'country', 'country_by', 'label', 'enabled'):
                    if same.get(f) is not None:
                        nh[f] = same[f]
            else:
                nh['id'] = next_id(m, 'h')
                name, country = host_place(nh)
                if name is not None and nh.get('name') is None:
                    nh['name'] = name
                if country is not None and nh.get('country') is None:
                    nh['country'] = country
                own_append(m, 'ovpn', nh['id'])
            e['servers'].append(nh)
            added.append('%s:%s:%s:%s' % (e['id'], sv.get('host'), sv.get('port'), sv.get('proto')))
    for st in lanes_new(m, sec, fresh, fsec):  # a12-86: the lanes GL has and the copy lacks (never one the owner removed)
        added.append(lane_key(st))
    return m, sec, added


def lane_key(setname):
    """a12-86: the name of a lane in own.removed and in compare()'s channels ('lane:<set>': the lane is its GL target set)."""
    return 'lane:%s' % setname


def _numof(v, prefix):
    """'c12' (prefix 'c') -> 12; anything else -> 0."""
    m = re.match(prefix + r'([0-9]{1,6})\Z', v) if isinstance(v, str) else None
    return int(m.group(1)) if m else 0


def _int(v):
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def chan_num(c):
    """a12-86: the number N a channel stands on (id c<N>, table TABLE_BASE+N, lane prio LANE_PRIO_BASE+N, mark N<<MARK_SHIFT): the
    highest of them, so a lane added later never takes the table, the priority or the mark of a channel the copy has."""
    if not isinstance(c, dict):
        return 0
    n = max(_numof(c.get('id'), 'c'), _int(c.get('table')) - TABLE_BASE if _int(c.get('table')) > TABLE_BASE else 0,
            _int(c.get('n')))
    if c.get('role') == 'lane' and _int(c.get('prio')) > LANE_PRIO_BASE:
        n = max(n, _int(c.get('prio')) - LANE_PRIO_BASE)
    mk = c.get('mark')
    if isinstance(mk, str) and re.match(r'0x[0-9a-fA-F]{1,8}\Z', mk):
        n = max(n, int(mk, 16) >> MARK_SHIFT)
    return n


def _in_channel(m, tid):
    """a12-92 (Nano n90c9 X4): is tunnel `tid` a member of a channel of the copy `m` (the pair or a lane)?"""
    return any(isinstance(c, dict) and tid in (c.get('members') or []) for c in m.get('channels') or [])


def lanes_new(m, sec, fresh, fsec):
    """a12-86 (stand -83, LANES-C0-ANALYSIS: an edited copy could never get the lanes GL has - «Обновить из GL» on it only added
    servers): every lane channel of `fresh` (an import_gl model) whose GL target set the copy `m` has no lane for and the owner did not
    remove (own.removed 'lane:<set>') joins the copy as a fresh import builds it - switched on, its members in GL's order, its targets
    GL's set and list (the caller copies the list: own_lists). A member is the copy's tunnel of the same GL client when it has one
    (WireGuard tunnel / OpenVPN entry, with the owner's servers and edits as they are), else a new one built from GL's: WireGuard servers
    through the copy's records and accounts (the same server = the same id; a new one gets the next id, own.next, and its keys go to
    the secrets), OpenVPN hosts with their stable ids (a host another profile has keeps its id, name, country and switch); a server or
    host the owner removed never comes back. New ids are above everything the copy holds: tunnel t<N> / device ovw<N>, OpenVPN v<N> /
    ovo<N> (at most 49), channel c<N> with table, priority and mark of the same N (chan_num; a removed lane's number is kept in its
    tombstone 'n'). Limits: MAX_CHANNELS channels, MAX_TUNNELS tunnels of each kind, a lane priority below the pair's. A lane left
    without a member that can run is not added (VPN-OWN-169 still names it). Changes `m` / `sec` in place -> [sets added]."""
    fresh = fresh if isinstance(fresh, dict) else {}
    fsec = fsec if isinstance(fsec, dict) else {}
    rm = removed_keys(m)
    m.setdefault('channels', [])
    m.setdefault('tunnels', [])
    have = set((c.get('targets') or {}).get('set') for c in m['channels'] if isinstance(c, dict) and c.get('role') == 'lane')
    tomb = [r for r in own_of(m).get('removed') or [] if isinstance(r, dict) and r.get('proto') == 'lane'] \
        if isinstance(own_of(m).get('removed'), list) else []
    fby = {s['id']: s for s in fresh.get('servers') or [] if isinstance(s, dict) and isinstance(s.get('id'), str)}
    fid_by = {i['id']: i for i in fresh.get('identities') or [] if isinstance(i, dict) and isinstance(i.get('id'), str)}
    ft_by = {t['id']: t for t in fresh.get('tunnels') or [] if isinstance(t, dict) and t.get('kind', 'wg') == 'wg'
             and isinstance(t.get('id'), str)}
    fe_by = {e['id']: e for e in ov_entries(fresh) if isinstance(e.get('id'), str)}

    def kof(key, i):
        return '%s\n%s\n%s' % (key, ','.join(i.get('address') or []), i.get('mtu'))
    ikey = {}
    for i in m.get('identities') or []:
        if isinstance(i, dict) and isinstance(sec.get('key:%s' % i.get('id')), str):
            ikey.setdefault(kof(sec['key:' + i['id']], i), i['id'])
    taken = {}  # fresh server id -> the copy's server id (one record per server in every new tunnel)

    def take_wg(fid):
        if fid in taken:
            return taken[fid]
        fs = fby.get(fid)
        taken[fid] = None
        if fs is None or not isinstance(fs.get('pub'), str) or wg_key(fs) in rm:
            return None
        fi = fid_by.get(fs.get('identity'))
        key = fsec.get('key:' + fi['id']) if fi is not None else None
        if not isinstance(key, str):
            return None
        k = kof(key, fi)
        if k not in ikey:
            ikey[k] = next_id(m, 'i')
            ni = copy.deepcopy(fi)
            ni['id'] = ikey[k]
            m.setdefault('identities', []).append(ni)
            sec['key:' + ikey[k]] = key
        known = next((x for x in m.setdefault('servers', []) if isinstance(x, dict) and x.get('pub') == fs['pub']
                      and x.get('host') == fs.get('host') and x.get('port') == fs.get('port') and x.get('identity') == ikey[k]
                      and x.get('del') is not True), None)
        if known is not None:  # the copy has it (another line): the same record - the owner's name and switch hold in the new lane too
            taken[fid] = known['id']
            return known['id']
        sid = next_id(m, 's')
        e = copy.deepcopy(fs)
        e.update({'id': sid, 'identity': ikey[k]})
        m['servers'].append(e)
        if fs.get('psk') and isinstance(fsec.get('psk:' + fid), str):
            sec['psk:' + sid] = fsec['psk:' + fid]
        own_append(m, 'wg', sid)
        taken[fid] = sid
        return sid

    def new_wg(ft):
        if len([t for t in m['tunnels'] if isinstance(t, dict)]) >= MAX_TUNNELS:
            return None
        lists = {'servers': [], 'other': []}
        for k in ('servers', 'other'):
            for fid in ft.get(k) or []:
                sid = take_wg(fid)
                if sid is not None and sid not in lists['servers'] and sid not in lists['other'] and len(lists[k]) < MAX_SERVERS:
                    lists[k].append(sid)
        by = {s['id']: s for s in m.get('servers') or [] if isinstance(s, dict) and isinstance(s.get('id'), str)}
        usable = [i for i in lists['servers'] if by[i].get('usable') and ov_ovprof.on(by[i])]
        if not usable:
            return None
        act = taken.get(ft.get('active'))
        act = act if act in usable else usable[0]
        n = 1 + max([_numof(t.get('id'), 't') for t in m['tunnels'] if isinstance(t, dict)] + [0])
        d = 1 + max([_numof(t.get('dev'), DEV_PREFIX) for t in m['tunnels'] if isinstance(t, dict)] + [0])
        t = {'id': 't%d' % n, 'dev': '%s%d' % (DEV_PREFIX, d), 'kind': 'wg', 'gl_iface': ft.get('gl_iface'),
             'identity': by[act].get('identity'), 'servers': lists['servers'], 'active': act,
             'countries': copy.deepcopy(ft.get('countries')), 'cost': ft.get('cost') if isinstance(ft.get('cost'), int) else 0}
        if lists['other']:
            t['other'] = lists['other']
        m['tunnels'].append(t)
        return t['id']

    def new_ovpn(fe):
        blob = fsec.get(fe.get('secrets')) if isinstance(fe.get('secrets'), str) else None
        if len(ov_entries(m)) >= MAX_TUNNELS or not isinstance(blob, dict):
            return None
        hosts, fresh_ids = [], []
        for sv in fe.get('servers') or []:
            if not isinstance(sv, dict) or ov_key(sv) in rm or any(ov_key(sv) == ov_key(x) for x in hosts) \
                    or len(hosts) >= ov_ovprof.MAX_SERVERS:
                continue
            nh = copy.deepcopy(sv)
            same = next((x for e2 in ov_entries(m) for x in ov_hosts(e2) if ov_key(x) == ov_key(sv)), None)
            if same is not None:  # another profile has the host: the same id, name, country and switch
                for f in ('id', 'name', 'country', 'country_by', 'label', 'enabled'):
                    if same.get(f) is not None:
                        nh[f] = same[f]
            else:
                nh['id'] = next_id(m, 'h')
                name, country = host_place(nh)
                if name is not None and nh.get('name') is None:
                    nh['name'] = name
                if country is not None and nh.get('country') is None:
                    nh['country'] = country
                fresh_ids.append(nh['id'])
            hosts.append(nh)
        if not any(ov_ovprof.host_ok(fe, h) for h in hosts):  # a12-89 F88-02: none switched on (the owner's switches hold) = no member
            return None
        for i in fresh_ids:
            own_append(m, 'ovpn', i)
        ent = [e for e in m.get('openvpn') or [] if isinstance(e, dict)]
        n = 1 + max([_numof(e.get('id'), 'v') for e in ent] + [_numof(e.get('dev'), 'ovo') for e in ent] + [0])
        if n > 49:
            return None
        e = copy.deepcopy(fe)
        tid = 'v%d' % n
        e.update({'id': tid, 'dev': 'ovo%d' % n, 'servers': hosts, 'active': 0, 'secrets': 'ovpn:' + tid})
        sec['ovpn:' + tid] = copy.deepcopy(blob)
        m.setdefault('openvpn', []).append(e)
        return tid

    def cur_wg(ft):
        """a12-89 (Fable F88-02): the copy's WireGuard tunnel of the same GL client only while it has a switched-on usable server
        (the condition of new_wg); its active server becomes such a server when the active one is off / removed. A tunnel left after a
        lane removal whose servers the owner switched off or removed is not taken (a new one is built from GL's data, where his switches
        and removals hold) -> tunnel id | None."""
        if not isinstance(ft.get('gl_iface'), str):
            return None
        by = {x['id']: x for x in m.get('servers') or [] if isinstance(x, dict) and isinstance(x.get('id'), str)}
        for t in m['tunnels']:
            if not (isinstance(t, dict) and t.get('kind', 'wg') == 'wg' and t.get('gl_iface') == ft['gl_iface']):
                continue
            ok = [i for i in t.get('servers') or [] if i in by and by[i].get('usable') and ov_ovprof.on(by[i])]
            if ok:
                # a12-92 (Nano n90c9 X4): a tunnel another channel already uses (the pair's carrier, another lane) is shared as it is -
                # its active server is the walk's business, never rewritten by an import / «Обновить из GL»
                if t.get('active') not in ok and not _in_channel(m, t['id']):
                    t['active'] = ok[0]
                    t['identity'] = by[ok[0]].get('identity')
                return t['id']
        return None

    def cur_ovpn(fe):
        """a12-89 (Fable F88-02): the copy's OpenVPN entry of the same GL client only while one of its hosts may be walked
        (ov_ovprof.host_ok: switched on, not away, of the line's countries); its active host becomes such a host -> entry id | None."""
        if not isinstance(fe.get('gl_iface'), str):
            return None
        for e in ov_entries(m):
            if e.get('gl_iface') != fe['gl_iface']:
                continue
            hs = e.get('servers') if isinstance(e.get('servers'), list) else []
            ok = [k for k, h in enumerate(hs) if isinstance(h, dict) and ov_ovprof.host_ok(e, h)]
            if ok:
                if e.get('active') not in ok and not _in_channel(m, e['id']):  # a12-92 (Nano n90c9 X4): see cur_wg
                    e['active'] = ok[0]
                return e['id']
        return None

    out = []
    for fc in fresh.get('channels') or []:
        if not isinstance(fc, dict) or fc.get('role') != 'lane' or not isinstance(fc.get('targets'), dict):
            continue
        st = fc['targets'].get('set')
        if not isinstance(st, str) or not SETNAME.match(st) or st in have or lane_key(st) in rm:
            continue
        n = 1 + max([chan_num(c) for c in m['channels']] + [_int(r.get('n')) for r in tomb] + [0])
        if len(m['channels']) >= MAX_CHANNELS or LANE_PRIO_BASE + n >= PAIR_PRIO:
            continue
        fmap, members = {}, []
        for fm in fc.get('members') or []:
            if fm in ft_by:
                ft = ft_by[fm]
                cur = cur_wg(ft)
                tid = cur if cur is not None else new_wg(ft)
            elif fm in fe_by:
                fe = fe_by[fm]
                cur = cur_ovpn(fe)
                tid = cur if cur is not None else new_ovpn(fe)
            else:
                tid = None
            if tid is not None and tid not in members:
                fmap[fm] = tid
                members.append(tid)
        if not members:
            continue
        act = fmap.get(fc.get('active'))
        m['channels'].append({'id': 'c%d' % n, 'role': 'lane', 'table': TABLE_BASE + n, 'prio': LANE_PRIO_BASE + n,
                              'mark': '0x%08x' % (n << MARK_SHIFT), 'targets': {'set': st, 'list': fc['targets'].get('list')},
                              'members': members, 'active': act if act in members else members[0]})
        have.add(st)
        out.append(st)
    return out


def known_names(model):
    """{host name: IPv4} the copy resolved at its import (servers with 'host_name'): the daemon's comparison passes it as
    opts['resolved'] - a known name never waits on DNS."""
    out = {}
    for s in (model or {}).get('servers') or []:
        if isinstance(s, dict) and isinstance(s.get('host_name'), str) and ipv4(s.get('host')) is not None:
            out[s['host_name']] = s['host']
    return out
