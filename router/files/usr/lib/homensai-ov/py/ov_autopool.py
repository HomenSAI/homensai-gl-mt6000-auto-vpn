# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 nordpool: «Автопул провайдера» (owner 01.12 ~17:15: «если сервер отваливается - забираем у NordVPN другие
серверы этой страны и сами себе прописываем, автономно и автоматически ... храним у себя и постоянно проверяем, что живые»).
Lua twin: lua/ov_autopool.lua (must answer alike).

What is «in use» (areas): the cities (else the countries) and the protocols of the OWNER's NordVPN servers of the copy - the WireGuard
servers (GL, added on the page, proven by ov_proof) and the OpenVPN hosts; the auto-pool's own servers never make an area. For every
area and protocol the module asks the public NordVPN server list (no account login; ov_proof.fetch_argv: ONLY through a live VPN device
of the module, `--interface if!<dev>`, HTTPS, the name pinned by DNS over HTTPS through the same device, size and time capped; the
countries map is cached in RAM) and keeps up to `autopool_max` servers of that area and protocol in the module copy, marked
origin 'autopool' («из автопула провайдера» on the page). GL's configuration is never written.
  WireGuard: station + public key from the list; the account (private key, address) = the identity of the owner's NordVPN server of
             the same tunnel (NordLynx: one key per account works with every server); port 51820.
  OpenVPN:   NordVPN publishes one .ovpn per server (downloads.nordcdn.com/configs/files/ovpn_udp|ovpn_tcp/servers/<host>.<proto>.ovpn):
             every file carries the SAME CA and tls-auth key and differs only in `remote <station> <port>` and `verify-x509-name
             CN=<host>` (the owner's MT6000 01.12: GL's 7 NordVPN profiles merged into ONE tunnel - ov_ovprof.merge joins profiles only
             with equal CA / TLS key / options). So a new host = the station of the list + the ports and the certificate-name form of the
             owner's own NordVPN host of that tunnel (same CA, TLS key and login - already in the copy); no file is downloaded and no
             login is added: the pre-auth probe (VPN-OWN-664) judges each host before any login.
Liveness: WireGuard by the background handshake check (VPN-OWN-149: a fail newer than its last answer = dead), OpenVPN by the pre-auth
probe (ovprobe.json: dead twice in a row / refused). A dead auto server leaves the copy (never the one a tunnel carries now) and is not
taken again for DEAD_KEEP s; an auto server the list no longer offers (retired by NordVPN, offline, no such technology) leaves at the
next refresh. The refresh runs every `autopool_every` s and at once (KICK_GAP) when an auto server died. The golden rule is not touched:
the auto servers only extend the lists, at their END (the owner's servers stay first in the list order and in own.order); OpenVPN
logins stay as they are (the probe picks, a host is a candidate like any other).
Settings: autopool 0/1 (default 1), autopool_max 1..50 (default 10) per area and protocol, autopool_every 3600..604800 s (default 24 h).
Codes: VPN-OWN-684 OWN-AUTOPOOL-CHANGED (one summary per run, only when something changed), VPN-OWN-685 OWN-AUTOPOOL-FAIL (said once
per streak), VPN-OWN-686 OWN-AUTOPOOL-OFF (the setting is off: the auto servers left the copy).
State (RAM, no secret): <ram>/autopool.json {v, t, why, run, code, dead {proto:name: t}, n {proto:area: n}, added, removed}.
autopool-low (e2e SL-A2/F2/G, 01.12): the dead memory is also kept in the copy, own.apdead {proto:name: wall s}, written ONLY with a
write of the copy that happens anyway (a dead mark is added only when a dead server leaves = a write of the copy): no extra flash write,
a boot keeps it (a wrong wall clock only shortens it: the old behaviour). With the API unreachable a failed run still does the local
part (dead servers leave, the cap is applied; nothing is added) and retries every FAIL_GAP (15 min; no 10 min kicks while failing). A
lowered autopool_max trims the lists at the next tick (over(): the carried ones and the most recently good kept, never an owner's)."""
import copy
import re

import ov_codes
import ov_exec
import ov_import
import ov_ovprof
import ov_proof

SETTINGS = {'autopool': 1, 'autopool_max': 10, 'autopool_every': 86400}
BOUNDS = {'autopool': (0, 1), 'autopool_max': (1, 50), 'autopool_every': (3600, 604800)}
KEYS = ('autopool', 'autopool_max', 'autopool_every')
MIN = {k: b[0] for k, b in BOUNDS.items()}
MAX = {k: b[1] for k, b in BOUNDS.items()}
FILE = 'autopool.json'
ORIGIN = 'autopool'
TECH = {'wg': 'wireguard_udp', 'udp': 'openvpn_udp', 'tcp': 'openvpn_tcp'}
PROTOS = ('wg', 'udp', 'tcp')
OV_PORT = {'udp': 1194, 'tcp': 443}  # NordVPN's ports when the owner's tunnel shows none of that protocol
MAX_AREAS = 6  # areas (a city or a country) per run
MAX_LISTS = 8  # server lists asked per run (an area x WireGuard / OpenVPN)
KICK_GAP = 600  # an immediate refresh (an auto server died) at most every 10 min
FAIL_GAP = 900  # after a failed run
NOVPN_GAP = 180  # after a run without a live VPN device
RUN_STALE = 300  # a run older than this is over (its process died)
DEAD_KEEP = 86400  # a dead auto server is not taken again for 24 h
DEAD_MAX = 200
DEAD_KEY = 'apdead'  # own.apdead {proto:name: wall s} (autopool-low SL-A2)
FINE = (None, '', 'none', 'off')  # the last run's why that is no failure
ALIVE = ('alive', 'unverified')  # ov_ovprobe.ALIVE_ST
CITY = re.compile(r'[a-z-]{1,40}\Z')
NAME = ov_proof.NAME


def C(key):
    return ov_codes.code(key)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


def _int(v):
    return _num(v) and v == int(v)


def cfg_of(settings):
    s = settings if isinstance(settings, dict) else {}
    out = {}
    for k in KEYS:
        v = s.get(k)
        out[k] = int(v) if _int(v) and BOUNDS[k][0] <= v <= BOUNDS[k][1] else SETTINGS[k]
    return out


def on(settings):
    return cfg_of(settings)['autopool'] == 1


def _list(v):
    return v if isinstance(v, list) else []


def is_auto(x):
    return isinstance(x, dict) and x.get('origin') == ORIGIN


def host_name(h):
    """An OpenVPN host -> its NordVPN server name (the certificate name it pins, else its name) | None."""
    n = h.get('name') if isinstance(h, dict) else None
    if isinstance(n, str) and NAME.match(n.lower()):
        return n.lower()
    nm = ov_import.host_place(h)[0] if isinstance(h, dict) else None
    return nm.lower() if isinstance(nm, str) and NAME.match(nm.lower()) else None


def wg_name(s):
    for k in ('name', 'host_name', 'proposed_host'):
        v = s.get(k)
        if isinstance(v, str) and NAME.match(v.lower()):
            return v.lower()
    return None


def _city(v):
    return v if isinstance(v, str) and CITY.match(v) else None


def _key(cc, city):
    return '%s/%s' % (cc, city) if city else cc


def _owner_wg(model):
    return [s for s in _list((model or {}).get('servers')) if isinstance(s, dict) and not is_auto(s) and s.get('del') is not True
            and isinstance(s.get('id'), str) and wg_name(s) is not None]


def _owner_ov(model):
    out = []
    for e in ov_import.ov_entries(model):
        for h in _list(e.get('servers')):
            if isinstance(h, dict) and not is_auto(h) and h.get('del') is not True and h.get('proto') in ('udp', 'tcp') \
                    and host_name(h) is not None:
                out.append((e, h))
    return out


def areas(model):
    """The areas in use -> [{'key': 'DE/berlin' | 'DE', 'cc', 'city', 'protos': [...]}] sorted by key, at most MAX_AREAS. A WireGuard
    server gives its city (GL's location / the pool place); an OpenVPN host gives the one city the owner's WireGuard servers of its
    country have, else its country."""
    acc = {}
    wcity = {}
    for s in _owner_wg(model):
        cc = ov_proof.country_code(wg_name(s))
        city = _city(s.get('city'))
        if city:
            wcity.setdefault(cc, [])
            if city not in wcity[cc]:
                wcity[cc].append(city)
        k = _key(cc, city)
        a = acc.setdefault(k, {'key': k, 'cc': cc, 'city': city, 'protos': []})
        if 'wg' not in a['protos']:
            a['protos'].append('wg')
    for _e, h in _owner_ov(model):
        cc = ov_proof.country_code(host_name(h))
        cs = wcity.get(cc) or []
        city = _city(h.get('city')) or (cs[0] if len(cs) == 1 else None)
        k = _key(cc, city)
        a = acc.setdefault(k, {'key': k, 'cc': cc, 'city': city, 'protos': []})
        if h['proto'] not in a['protos']:
            a['protos'].append(h['proto'])
    out = []
    for k in sorted(acc):
        a = acc[k]
        a['protos'] = [p for p in PROTOS if p in a['protos']]
        out.append(a)
    return out[:MAX_AREAS]


def lists_of(ars, cmap):
    """The server lists one run asks -> [{'area', 'proto_set', 'tech', 'id', 'city'}] (WireGuard; OpenVPN by UDP when the owner uses UDP,
    else TCP - the record says which of the two a server offers), at most MAX_LISTS. A city the countries answer does not know = its
    country (the fallback)."""
    out = []
    for a in ars:
        ck = '%s/%s' % (a['cc'], a['city']) if a['city'] else None
        if ck is not None and ck in (cmap or {}):
            lid, city = cmap[ck], True
        elif a['cc'] in (cmap or {}):
            lid, city = cmap[a['cc']], False
        else:
            continue
        ov = [p for p in a['protos'] if p in ('udp', 'tcp')]
        for tech, ps in (('wireguard_udp', ['wg'] if 'wg' in a['protos'] else []), (TECH[ov[0]] if ov else None, ov)):
            if ps and len(out) < MAX_LISTS:
                out.append({'area': a['key'], 'protos': ps, 'tech': tech, 'id': lid, 'city': city})
    return out


def list_url(b, lid, city, tech):
    """ov_proof.servers_url with the technology of the list and the load field."""
    u = ov_proof.servers_url(b, lid, city)
    return u.replace('identifier]=wireguard_udp', 'identifier]=' + tech) + '&fields[servers.load]'


def offered(recs, proto):
    """The servers of a parsed list (ov_proof.parse_list) that offer `proto` now -> [{'name', 'station', 'pub', 'load'}], the least
    loaded first (then by name). WireGuard: the record's ONE public key (ov_proof.judge); online when the record says a status."""
    out = []
    for name in sorted(recs or {}):
        r = recs[name]
        if not NAME.match(name) or not isinstance(r, dict):
            continue
        if 'status' in r and r.get('status') != 'online':
            continue
        st = ov_import.ipv4(r.get('station'))
        if st is None:
            continue
        pub = None
        if proto == 'wg':
            v = ov_proof.judge(r, name, None)
            if not v['ok']:
                continue
            pub = v['pub']
        elif not any(isinstance(t, dict) and t.get('identifier') == TECH[proto] for t in _list(r.get('technologies'))):
            continue
        ld = r.get('load')
        out.append({'name': name, 'station': st, 'pub': pub, 'load': int(ld) if _int(ld) and 0 <= ld <= 100 else 100})
    out.sort(key=lambda x: (x['load'], x['name']))
    return out


def autos(model):
    """[(proto, record, entry | None)] of the auto servers of the copy (WireGuard servers, OpenVPN hosts)."""
    out = [('wg', s, None) for s in _list((model or {}).get('servers')) if is_auto(s)]
    for e in ov_import.ov_entries(model):
        out += [(h.get('proto'), h, e) for h in _list(e.get('servers')) if is_auto(h)]
    return out


def carried(model):
    """The ids a tunnel carries now (a WireGuard tunnel's active server, an OpenVPN entry's active host): never removed."""
    out = set(t['active'] for t in _list((model or {}).get('tunnels')) if isinstance(t, dict) and isinstance(t.get('active'), str))
    for e in ov_import.ov_entries(model):
        srv = _list(e.get('servers'))
        a = e.get('active')
        if _int(a) and 0 <= a < len(srv) and isinstance(srv[a], dict) and isinstance(srv[a].get('id'), str):
            out.add(srv[a]['id'])
    return out


def removable(model):
    """The auto servers that may leave now (not carried) -> [ids]."""
    busy = carried(model)
    return [x.get('id') for _p, x, _e in autos(model) if x.get('id') not in busy]


def counts(model):
    """{'wg:DE/berlin': n, 'udp:UA/kyiv': n} - the auto servers per protocol and area (an OpenVPN server once, not once per port)."""
    out, seen = {}, set()
    for p, x, _e in autos(model):
        k = '%s:%s' % (p, x.get('ap'))
        nm = '%s|%s' % (k, x.get('name'))
        if nm in seen:
            continue
        seen.add(nm)
        out[k] = out.get(k, 0) + 1
    return out


def dead(model, ctl, ps):
    """The auto servers judged dead -> [(proto, id, name)]: WireGuard - the background check's fail newer than its last answer
    (VPN-OWN-149), OpenVPN - the pre-auth probe says refused, or dead twice in a row (one lost UDP exchange is no verdict)."""
    warm = (ctl or {}).get('warm') if isinstance(ctl, dict) else None
    warm = warm if isinstance(warm, dict) else {}
    fail = warm.get('fail') if isinstance(warm.get('fail'), dict) else {}
    ok = warm.get('ok') if isinstance(warm.get('ok'), dict) else {}
    hosts = (ps or {}).get('hosts') if isinstance(ps, dict) else None
    hosts = hosts if isinstance(hosts, dict) else {}
    out, seen = [], set()
    for p, x, _e in autos(model):
        if p == 'wg':
            f, o = fail.get(x.get('id')), ok.get(x.get('id'))
            bad = _num(f) and not (_num(o) and o >= f)
        else:
            h = hosts.get(x.get('host'))
            bad = isinstance(h, dict) and (h.get('state') == 'refused' or (h.get('state') == 'dead' and _int(h.get('dead_n'))
                                                                           and h['dead_n'] >= 2))
        if bad and x.get('id') not in seen:
            seen.add(x.get('id'))
            out.append((p, x.get('id'), x.get('name')))
    return out


def remove(model, ids, busy=None):
    """The auto servers / hosts `ids` leave the copy (never an owner's record, never one a tunnel carries now: the WireGuard tunnel's
    active server, an OpenVPN entry's active host, an id in `busy`) -> (model, [removed ids]). The OpenVPN entry keeps its active host."""
    m = copy.deepcopy(model)
    ids = set(i for i in ids or [] if isinstance(i, str))
    busy = set(busy or [])
    for t in _list(m.get('tunnels')):
        if isinstance(t, dict) and isinstance(t.get('active'), str):
            busy.add(t['active'])
    gone = []
    keep = []
    for s in _list(m.get('servers')):
        if is_auto(s) and s.get('id') in ids and s['id'] not in busy:
            gone.append(s['id'])
        else:
            keep.append(s)
    if gone:
        m['servers'] = keep
        for t in _list(m.get('tunnels')):
            if isinstance(t, dict):
                for k in ('servers', 'other'):
                    if isinstance(t.get(k), list):
                        t[k] = [i for i in t[k] if i not in gone]
    for e in ov_import.ov_entries(m):
        srv = _list(e.get('servers'))
        act = e.get('active') if _int(e.get('active')) and 0 <= e['active'] < len(srv) else None
        cur = srv[act] if act is not None else None
        nl = []
        for h in srv:
            if is_auto(h) and h.get('id') in ids and h['id'] not in busy and h is not cur:
                gone.append(h['id'])
            else:
                nl.append(h)
        if len(nl) != len(srv):
            e['servers'] = nl
            if cur is not None:
                e['active'] = next(i for i, h in enumerate(nl) if h is cur)
    if gone:
        order = ov_import.own_of(m).get('order')
        for p in ('wg', 'ovpn'):
            x = order.get(p) if isinstance(order, dict) else None
            if isinstance(x, dict) and isinstance(x.get('ids'), list):
                x['ids'] = [i for i in x['ids'] if i not in gone]
    return m, gone


def _wg_tunnel(m, cc):
    """The WireGuard tunnel of the owner's NordVPN server of country `cc` (the first in the copy's order) and the account of that
    server -> (tunnel, identity id) | (None, None)."""
    by = {s['id']: s for s in _owner_wg(m)}
    idp = {i.get('id'): i.get('provider') for i in _list(m.get('identities')) if isinstance(i, dict)}
    for t in _list(m.get('tunnels')):
        if not isinstance(t, dict) or t.get('kind', 'wg') != 'wg':
            continue
        for i in _list(t.get('servers')) + _list(t.get('other')):
            s = by.get(i)
            if s is not None and ov_proof.country_code(wg_name(s)) == cc and isinstance(s.get('identity'), str) \
                    and idp.get(s['identity']) == 'nordvpn':
                return t, s['identity']
    return None, None


def _ov_entry(m, cc, proto):
    """The OpenVPN entry of the owner's NordVPN host of country `cc` and protocol `proto` with a certificate name -> (entry, sibling
    host, [ports]) | (None, None, None). The ports: the owner's ports of that protocol in that entry (NordVPN's default when none)."""
    for e, h in _owner_ov(m):
        if h['proto'] != proto or ov_proof.country_code(host_name(h)) != cc or not isinstance(h.get('x509'), str):
            continue
        if not h['x509'].lower().endswith(host_name(h)):
            continue
        ports = sorted(set(x['port'] for x in _list(e.get('servers')) if isinstance(x, dict) and not is_auto(x)
                           and x.get('proto') == proto and _int(x.get('port')) and 0 < x['port'] < 65536 and host_name(x) is not None))
        return e, h, ports or [OV_PORT[proto]]
    return None, None, None


def _have(m, proto, name, station, pub):
    """Is this server in the copy already (any origin, removed by the owner too)?"""
    rm = ov_import.removed_keys(m)
    if proto == 'wg':
        if ov_import.wg_key({'pub': pub}) in rm:
            return True
        return any(isinstance(s, dict) and (s.get('pub') == pub or wg_name(s) == name) for s in _list(m.get('servers')))
    for e in ov_import.ov_entries(m):
        for h in ov_import.ov_hosts(e):
            if isinstance(h, dict) and h.get('proto') == proto and (h.get('host') == station or host_name(h) == name):
                return True
    return any(k.startswith('ovpn:%s:' % station) for k in rm)


def fill(model, area, proto, offer, cap, dead_names):
    """One area and protocol of a fetched list -> (model, added ids, gone ids, why | None). First the auto servers the list no longer
    offers leave (retired by NordVPN / offline / no such technology), then up to `cap` auto servers of the area are kept: the least
    loaded offered ones not in the copy, not dead lately. why: 'no-tunnel' / 'no-entry' (the owner has no tunnel of that country and
    protocol to put them into), 'full' (the tunnel's list is at its limit)."""
    m = copy.deepcopy(model)
    names = set(o['name'] for o in offer)
    pubs = {o['name']: o['pub'] for o in offer}
    mine = [(p, x) for p, x, _e in autos(m) if p == proto and x.get('ap') == area['key']]
    stale = [x['id'] for p, x in mine if x.get('name') not in names or (proto == 'wg' and pubs.get(x.get('name')) != x.get('pub'))]
    m, gone = remove(m, stale)
    have = set(x.get('name') for p, x, _e in autos(m) if p == proto and x.get('ap') == area['key'])
    added, why = [], None
    if len(have) >= cap:
        return m, added, gone, why
    cc = area['cc']
    if proto == 'wg':
        t, iid = _wg_tunnel(m, cc)
        if t is None:
            return m, added, gone, 'no-tunnel'
        for o in offer:
            if len(have) >= cap:
                break
            if o['name'] in have or ('wg:' + o['name']) in dead_names or _have(m, 'wg', o['name'], o['station'], o['pub']):
                continue
            country = o['name'][:2]
            home = t.get('countries') is None or country in _list(t.get('countries'))
            k = 'servers' if home else 'other'  # Nano np-lua F3: the list of the server's own side (= Lua)
            if not isinstance(t.get(k), list):
                t[k] = []
            lst = t[k]
            if len(lst) >= ov_import.MAX_SERVERS:
                why = 'full'
                break
            sid = ov_import.next_id(m, 's')
            if not isinstance(m.get('servers'), list):
                m['servers'] = []
            m['servers'].append({'id': sid, 'source': ORIGIN, 'origin': ORIGIN, 'ap': area['key'], 'name': o['name'],
                                 'host': o['station'], 'port': ov_import.NORD_PORT, 'pub': o['pub'], 'psk': False, 'identity': iid,
                                 'keepalive': 25, 'country': country, 'usable': True, 'provider': 'nordvpn', 'host_name': o['name']})
            if area['city']:
                m['servers'][-1]['city'] = area['city']
            lst.append(sid)
            ov_import.own_append(m, 'wg', sid)
            have.add(o['name'])
            added.append(sid)
        return m, added, gone, why
    e, sib, ports = _ov_entry(m, cc, proto)
    if e is None:
        return m, added, gone, 'no-entry'
    sname = host_name(sib)
    for o in offer:
        if len(have) >= cap:
            break
        if o['name'] in have or ('%s:%s' % (proto, o['name'])) in dead_names or _have(m, proto, o['name'], o['station'], None):
            continue
        if len(_list(e.get('servers'))) + len(ports) > ov_ovprof.MAX_SERVERS:
            why = 'full'
            break
        x509 = sib['x509'][:len(sib['x509']) - len(sname)] + o['name']
        for port in ports:
            h = {'id': ov_import.next_id(m, 'h'), 'host': o['station'], 'port': port, 'proto': proto, 'x509': x509,
                 'name': o['name'], 'country': o['name'][:2], 'origin': ORIGIN, 'ap': area['key']}
            if isinstance(sib.get('x509_type'), str):
                h['x509_type'] = sib['x509_type']
            e['servers'].append(h)
            ov_import.own_append(m, 'ovpn', h['id'])
            added.append(h['id'])
        have.add(o['name'])
    return m, added, gone, why


# a12-111 walkfix R4 (review A R4 / B M2; owner 01.12: the MT6000 case - a server NordVPN retires mid-week stayed in the walk for ever, the
# owner never told): an OWNER's NordVPN WireGuard server of a fetched area that the list does not offer now is checked by its NAME through
# the tunnel (DNS over HTTPS, ov_main.proof_doh: never the WAN) - NXDOMAIN and not in the list = retired (VPN-OWN-681 once, usable False:
# out of the walk until the next import; the hint is the code's text); the name still resolving = only a mark (api_missing, nothing said:
# offline now / no WireGuard now). At most MISS_MAX names per run (bounded traffic).
MISS_MAX = 4


def _wg_key(s):
    return 'wg:' + _key(ov_proof.country_code(wg_name(s)), _city(s.get('city')))


def missing(model, got):
    """-> [(id, name)] of the owner's usable NordVPN WireGuard servers (no proof pending) whose fetched list (got 'wg:<area>') does not
    offer them now, sorted by id, at most MISS_MAX. Lua twin: M.missing."""
    out = []
    for s in _owner_wg(model):
        if s.get('usable') is False or (isinstance(s.get('proof'), dict) and 'old_host' in s['proof'] and s['proof'].get('ok') is not True):
            continue
        k = _wg_key(s)
        if not isinstance((got or {}).get(k), list) or wg_name(s) in [o.get('name') for o in got[k] if isinstance(o, dict)]:
            continue
        out.append([s['id'], wg_name(s)])
    return sorted(out)[:MISS_MAX]


def judge_missing(model, got, checks):
    """checks = {name: 'nx' | 'live'} (the DoH answers through the tunnel) -> (model2, retired [[id, name]], changed). NXDOMAIN = retired
    (usable False, code VPN-OWN-681); still resolving = the mark api_missing; a server the list offers again loses the mark."""
    m = copy.deepcopy(model)
    retired, changed = [], False
    ch = checks if isinstance(checks, dict) else {}
    for s in _owner_wg(m):
        k = _wg_key(s)
        if s.get('api_missing') is True and isinstance((got or {}).get(k), list) \
                and wg_name(s) in [o.get('name') for o in got[k] if isinstance(o, dict)]:
            s.pop('api_missing')
            changed = True
    by = {s['id']: s for s in _owner_wg(m)}
    for i, n in missing(m, got):
        s, v = by.get(i), ch.get(n)
        if s is None:
            continue
        if v == 'nx':
            s['usable'] = False
            s['code'] = C('OWN-SERVER-RETIRED')
            s.pop('api_missing', None)
            retired.append([i, n])
            changed = True
        elif v == 'live' and s.get('api_missing') is not True:
            s['api_missing'] = True
            changed = True
    return m, retired, changed


def check_missing(app, dev, model, got):
    """The network part of R4: the DoH answer of each missing name through `dev` -> {name: 'nx' | 'live'} (no answer = not judged)."""
    out = {}
    for _i, n in missing(model, got):
        ip, nx = app.proof_doh(dev, n)
        if nx:
            out[n] = 'nx'
        elif ip:
            out[n] = 'live'
    return out


def track(model, proto, offer):
    """Owner 01.12 «чтобы не было вопросов при смене адресов»: the servers of the copy (the owner's and the auto ones) that the fetched list
    names are compared with it -> (model, moved [(id, name, old, new)], rekeyed [(id, name)]). The station moved (same name, same key) = the
    address is updated in the copy at once (VPN-OWN-692; an OpenVPN server: every port of it); a WireGuard key changed on an OWNER's
    server = VPN-OWN-690 (the server is not used until the next import - the auto ones leave by fill()). Only a server with an IPv4 address
    and no proof pending (a pool address is ov_proof's, F1); a server the list does not offer now is not judged here."""
    m = copy.deepcopy(model)
    by = {o['name']: o for o in offer}
    moved, rekeyed = [], []
    if proto == 'wg':
        hosts = set(s.get('host') for s in _list(m.get('servers')) if isinstance(s, dict))
        for s in _list(m.get('servers')):
            if not isinstance(s, dict) or s.get('del') is True or s.get('usable') is False:
                continue
            o = by.get(wg_name(s) or '')
            if o is None or ov_import.ipv4(s.get('host')) is None or (isinstance(s.get('proof'), dict) and s['proof'].get('ok') is False):
                continue
            if s.get('pub') != o['pub']:
                if not is_auto(s):
                    s['usable'] = False
                    s['code'] = C('OWN-SERVER-KEY-CHANGED')
                    rekeyed.append((s['id'], o['name']))
                continue
            if s.get('host') != o['station'] and o['station'] not in hosts:
                moved.append((s['id'], o['name'], s['host'], o['station']))
                hosts.add(o['station'])
                s['host'] = o['station']
        return m, moved, rekeyed
    for e in ov_import.ov_entries(m):
        srv = _list(e.get('servers'))
        taken = set((h.get('host'), h.get('port'), h.get('proto')) for h in srv if isinstance(h, dict))
        for h in srv:
            if not isinstance(h, dict) or h.get('proto') != proto or h.get('del') is True:
                continue
            o = by.get(host_name(h) or '')
            if o is None or ov_import.ipv4(h.get('host')) is None or h['host'] == o['station'] \
                    or (o['station'], h.get('port'), proto) in taken:
                continue
            moved.append((h.get('id'), o['name'], h['host'], o['station']))
            taken.add((o['station'], h.get('port'), proto))
            h['host'] = o['station']
    return m, moved, rekeyed


def owner_failed(model, ctl, since):
    """An owner's NordVPN WireGuard server (IPv4 address) whose background check failed after `since` and gave no answer after -> True
    (the refresh then runs at once: its address or key may have changed)."""
    warm = (ctl or {}).get('warm') if isinstance(ctl, dict) else None
    warm = warm if isinstance(warm, dict) else {}
    fail = warm.get('fail') if isinstance(warm.get('fail'), dict) else {}
    ok = warm.get('ok') if isinstance(warm.get('ok'), dict) else {}
    for s in _owner_wg(model):
        f, o = fail.get(s['id']), ok.get(s['id'])
        if _num(f) and f > since and not (_num(o) and o >= f) and ov_import.ipv4(s.get('host')) is not None:
            return True
    return False


def orphans(model, ars):
    """The auto servers whose area / protocol the owner no longer uses -> [ids]."""
    use = set('%s:%s' % (p, a['key']) for a in ars for p in a['protos'])
    return [x.get('id') for p, x, _e in autos(model) if '%s:%s' % (p, x.get('ap')) not in use]


def dead_mem(st, now, model=None, wall=None):
    """The dead memory of the state without the entries older than DEAD_KEEP -> {'proto:name': t}; with the copy and the wall clock
    also the marks kept in the copy (own.apdead, wall s: they survive a boot) as uptime s. The RAM mark wins."""
    d = st.get('dead') if isinstance(st, dict) and isinstance(st.get('dead'), dict) else {}
    out = {k: v for k, v in d.items() if isinstance(k, str) and _num(v) and 0 <= now - v < DEAD_KEEP}
    pd = ov_import.own_of(model).get(DEAD_KEY) if isinstance(model, dict) and _num(wall) else None
    for k, v in (pd if isinstance(pd, dict) else {}).items():
        if isinstance(k, str) and k not in out and _num(v) and 0 <= wall - v < DEAD_KEEP:
            out[k] = now - (wall - v)
    return out


def dead_keep(model, dm, now, wall):
    """The dead memory into the copy before its write (own.apdead {proto:name: wall s}; none = no key). Never writes by itself."""
    o = model.get('own') if isinstance(model, dict) else None
    if not isinstance(o, dict) or not _num(wall):
        return
    pd = {k: int(wall - (now - v)) for k, v in (dm or {}).items() if isinstance(k, str) and _num(v)}
    if pd:
        o[DEAD_KEY] = pd
    else:
        o.pop(DEAD_KEY, None)


def over(model, cap, ctl=None, ps=None, got=None):
    """autopool-low SL-G (owner: «доделай»): autopool_max lowered -> the ids of the auto servers above the cap of their area and
    protocol that leave now. Kept first: the carried ones, then the most recently good (WireGuard: the background check's last answer;
    OpenVPN: the probe's last alive answer), then the least loaded of a fetched list, then the older place. Never an owner's server,
    never a carried one (they only count). Lua twin: M.over."""
    warm = (ctl or {}).get('warm') if isinstance(ctl, dict) else None
    warm = warm if isinstance(warm, dict) else {}
    ok = warm.get('ok') if isinstance(warm.get('ok'), dict) else {}
    hosts = (ps or {}).get('hosts') if isinstance(ps, dict) else None
    hosts = hosts if isinstance(hosts, dict) else {}
    busy = carried(model)
    groups = {}
    for pos, (p, x, _e) in enumerate(autos(model)):
        k = '%s:%s' % (p, x.get('ap'))
        nm = x.get('name') if isinstance(x.get('name'), str) else '#%s' % x.get('id')
        g = groups.setdefault(k, {})
        r = g.get(nm)
        if r is None:
            r = g[nm] = {'ids': [], 'pos': pos, 'busy': False, 'good': -1, 'name': nm}
        r['ids'].append(x.get('id'))
        if x.get('id') in busy:
            r['busy'] = True
        if p == 'wg':
            v = ok.get(x.get('id'))
        else:
            h = hosts.get(x.get('host'))
            v = h.get('at') if isinstance(h, dict) and h.get('state') in ALIVE else None
        if _num(v) and v > r['good']:
            r['good'] = v
    out = []
    for k in sorted(groups):
        rs = list(groups[k].values())
        if len(rs) <= cap:
            continue
        load = {o.get('name'): o.get('load') for o in _list((got or {}).get(k)) if isinstance(o, dict) and _int(o.get('load'))}
        rs.sort(key=lambda r: (0 if r['busy'] else 1, -r['good'], load.get(r['name'], 100), r['pos']))
        for r in rs[cap:]:
            if not r['busy']:
                out += [i for i in r['ids'] if isinstance(i, str)]
    return out


def due(st, now, settings, model, ctl=None, ps=None):
    """Is a run due? -> 'off' (the setting is off and auto servers are left: they leave, nothing is fetched) | 'run' | None."""
    st = st if isinstance(st, dict) else {}
    run = st.get('run')
    if _num(run) and 0 <= now - run < RUN_STALE:
        return None
    cfg = cfg_of(settings)
    if cfg['autopool'] != 1:
        return 'off' if removable(model) else None
    if not areas(model) and not autos(model):
        return None
    t = st.get('t')
    if not _num(t) or now < t:
        return 'run'
    why = st.get('why')
    gap = cfg['autopool_every'] if why in FINE else NOVPN_GAP if why == 'no-vpn' else FAIL_GAP
    if now - t >= gap:
        return 'run'
    if why not in FINE:
        return None  # autopool-low SL-F2: a failing run (the API / no VPN) is retried only after its gap (15 min), no 10 min kicks
    if over(model, cfg['autopool_max'], ctl, ps):
        return 'run'  # autopool-low SL-G: a lowered cap trims at once
    if now - t >= KICK_GAP and (dead(model, ctl, ps) or owner_failed(model, ctl, t)):
        return 'run'
    prev = st.get('n')
    if now - t >= KICK_GAP and not autos(model) and isinstance(prev, dict) and any(_int(v) and v > 0 for v in prev.values()):
        return 'run'  # the copy was replaced from GL (its auto servers are gone): filled again without waiting the period
    return None


def view(st, model, settings, now):
    """The status (page / main-page indicator): {on, n_by_proto_city, total, last_refresh_ago, last_error_code, why, max, every}."""
    st = st if isinstance(st, dict) else {}
    cfg = cfg_of(settings)
    n = counts(model)
    t = st.get('t')
    return {'on': cfg['autopool'], 'n_by_proto_city': n, 'total': sum(n.values()),
            'last_refresh_ago': max(0, int(now - t)) if _num(t) and now >= t else None,
            'last_error_code': st.get('code') if isinstance(st.get('code'), str) else None,
            'why': st.get('why') if isinstance(st.get('why'), str) else None, 'max': cfg['autopool_max'], 'every': cfg['autopool_every']}


# The daemon side (ov_main calls only these; never raises) ------------------------------------------------------------------------------
def state(app):
    x = ov_exec.read_json(app.r(FILE))
    return x if isinstance(x, dict) else {}


def _note(app, st, now, why, code=None, **kw):
    st = dict(st)
    st.pop('run', None)
    st.update(v=1, t=now, why=why or '', code=code)
    st.update(kw)
    ov_exec.write_json(app.r(FILE), st, sync=False)
    return st


def _facts(app):
    ctl = ov_exec.read_json(app.r('ctl.json'))
    ps = ov_exec.read_json(app.r('ovprobe.json'))
    return (ctl if isinstance(ctl, dict) else {}), (ps if isinstance(ps, dict) else {})


def tick(app):
    """The daemon (mode on): `autopool-bg` when a run is due (looked at most every 60 s)."""
    try:
        now = app.ctx.clock()
        nxt = getattr(app, '_autopool_next', None)
        if nxt is not None and now < nxt:
            return False
        app._autopool_next = now + 60
        if app.mode() != 'on':
            return False
        model = app.model()
        if model is None:
            return False
        st = state(app)
        ctl, ps = _facts(app)
        if due(st, now, app.settings, model, ctl, ps) is None:
            return False
        ov_exec.write_json(app.r(FILE), dict(st, run=now), sync=False)
        return app.autopool_spawn()
    except Exception:  # noqa: BLE001 - the auto-pool never breaks the daemon
        return False


def fetch(app, dev, ars):
    """The network part (no model write) -> (why | None, {'proto:area': offered list}). Every request through `dev` only."""
    b = ov_proof.api_base(app.settings.get('proof_url'))
    if b is None:
        return 'answer', {}
    ip = None
    if b['ip'] is None:
        ip = app.proof_doh(dev, b['host'])[0]
        if ip is None:
            return 'dns', {}
    cache = ov_exec.read_json(app.r('proof-countries.json'))
    cmap = cache.get('map') if isinstance(cache, dict) and isinstance(cache.get('map'), dict) and cache['map'] else None
    if not cmap:
        rc, out, _ = app.ctx.run(ov_proof.fetch_argv(dev, ov_proof.countries_url(b), b, ip), timeout=25, max_out=ov_proof.LIST_MAX_BYTES)
        cmap = ov_proof.parse_countries(out) if rc == 0 else None
        if not cmap:
            return ('net' if rc != 0 else 'answer'), {}
        ov_exec.write_json(app.r('proof-countries.json'), {'map': cmap}, sync=False)
    got, why = {}, None
    for ls in lists_of(ars, cmap):
        rc, out, _ = app.ctx.run(ov_proof.fetch_argv(dev, list_url(b, ls['id'], ls['city'], ls['tech']), b, ip), timeout=25,
                                 max_out=ov_proof.LIST_MAX_BYTES)
        if rc != 0 or len(out or '') > ov_proof.LIST_MAX_BYTES:
            why = why or 'net'
            continue
        recs, bad = ov_proof.parse_list(out)
        if recs is None:
            why = why or 'answer'
            continue
        for p in ls['protos']:
            got['%s:%s' % (p, ls['area'])] = offered(recs, p)
    return why, got


def commit(app, got, now, st, checks=None):
    """Under the lock: the copy as it is NOW -> the dead and orphan auto servers leave, every fetched area and protocol is filled; the
    summary said once (VPN-OWN-684) when something changed -> (code, st fields)."""
    model = app.model()
    if model is None:
        return app.say(C('OWN-UCI-UNREADABLE')), {}
    model = ov_import.upgrade(model)
    cfg = cfg_of(app.settings)
    ctl, ps = _facts(app)
    wall = app.ctx.wall()
    dm = dead_mem(st, now, model, wall)
    ars = areas(model)
    dd = dead(model, ctl, ps)
    model, gone_dead = remove(model, [i for _p, i, _n in dd])
    for p, i, n in dd:
        if i in gone_dead and isinstance(n, str):
            dm['%s:%s' % (p, n)] = now
    model, gone_orph = remove(model, orphans(model, ars))
    model, gone_cap = remove(model, over(model, cfg['autopool_max'], ctl, ps, got))  # autopool-low SL-G
    added, gone_list, full, moved, rekeyed = [], [], [], [], []
    for a in ars:
        for p in a['protos']:
            k = '%s:%s' % (p, a['key'])
            if k not in got:
                continue
            model, mv, rk = track(model, p, got[k])
            moved += mv
            rekeyed += rk
            model, ad, gn, why = fill(model, a, p, got[k], cfg['autopool_max'], dm)
            added += ad
            gone_list += gn
            if why is not None:
                full.append('%s=%s' % (k, why))
    model, retired, mchg = judge_missing(model, got, checks)  # walkfix R4
    if len(dm) > DEAD_MAX:
        dm = dict(sorted(dm.items(), key=lambda kv: (-kv[1], kv[0]))[:DEAD_MAX])
    code = C('OWN-PLAN-NOOP')
    for i, n in retired:  # once per server (it leaves the walk: never missing again until the next import)
        code = app.say(C('OWN-SERVER-RETIRED'), [['server', i], ['name', n], ['reason', 'nxdomain'], ['via', 'autopool']])
    for i, n, old, new in moved:
        code = app.say(C('OWN-SERVER-MOVED'), [['server', i], ['name', n], ['old', old], ['new', new]])
    for i, n in rekeyed:
        code = app.say(C('OWN-SERVER-KEY-CHANGED'), [['server', i], ['name', n], ['reason', 'key']])
    big = added or gone_dead or gone_orph or gone_list or gone_cap
    if (moved or rekeyed or mchg) and not big:
        o = model.get('own')
        if isinstance(o, dict):
            o['rev'] = ov_import.own_rev(model) + 1
        dead_keep(model, dm, now, wall)
        app.save_model(model)
    if big:
        o = model.get('own')
        if isinstance(o, dict):
            o['rev'] = ov_import.own_rev(model) + 1
        dead_keep(model, dm, now, wall)  # SL-A2: the dead memory rides on this write (no write of its own)
        app.save_model(model)
        n = counts(model)
        rm = len(gone_dead) + len(gone_orph) + len(gone_list) + len(gone_cap)
        fl = [['reason', '+%d -%d' % (len(added), rm)], ['added', len(added)], ['dead', len(gone_dead)], ['gone', len(gone_list)],
              ['unused', len(gone_orph)]]
        if gone_cap:
            fl.append(['trimmed', len(gone_cap)])  # SL-G: only when the cap took some (the other lines stay as they were)
        code = app.say(C('OWN-AUTOPOOL-CHANGED'), fl + [['total', sum(n.values())],
                                                        ['areas', ','.join('%s=%d' % (k, n[k]) for k in sorted(n))[:200]],
                                                        ['skipped', ','.join(full)[:120] or None]])
    return code, {'dead': dm, 'n': counts(model), 'added': len(added),
                  'removed': len(gone_dead) + len(gone_orph) + len(gone_list) + len(gone_cap)}


def _local(app, now, st, bg):
    """autopool-low SL-F2/G: no list fetched (the API unreachable / no VPN) -> only the local part under the lock (the dead auto
    servers leave the walk at once, the cap applies; nothing is added until the API answers) -> st fields | {} (lock busy: next run)."""
    if bg and not app.lock(15):
        return {}
    try:
        return commit(app, {}, now, st, {})[1]
    finally:
        if bg:
            app.unlock()


def _local_due(app, model, dead_too):
    ctl, ps = _facts(app)
    return bool((dead_too and dead(model, ctl, ps)) or over(model, cfg_of(app.settings)['autopool_max'], ctl, ps))


def run(app, bg=False):
    """`autopool` (the owner / the CLI, under the module lock) | `autopool-bg` (the daemon's process: the lock for its write only)."""
    now = app.ctx.clock()
    st = state(app)
    model = app.model()
    if model is None:
        _note(app, st, now, 'model', C('OWN-UCI-UNREADABLE'))
        return app.say(C('OWN-UCI-UNREADABLE'))
    if not on(app.settings):  # off: nothing is fetched; the auto servers leave the copy
        if not removable(model):
            _note(app, st, now, 'off', None, n=counts(model))
            return C('OWN-PLAN-NOOP')
        if bg and not app.lock(15):
            _note(app, st, now, 'busy', C('OWN-GATE-BUSY'))
            return app.say(C('OWN-GATE-BUSY'), [['lock', 'autopool']])
        try:
            m = app.model()
            m2, gone = remove(ov_import.upgrade(m), [x.get('id') for _p, x, _e in autos(m)])
            if gone:
                o = m2.get('own')
                if isinstance(o, dict):
                    o['rev'] = ov_import.own_rev(m2) + 1
                app.save_model(m2)
            code = app.say(C('OWN-AUTOPOOL-OFF'), [['removed', len(gone)], ['left', len(autos(m2))]]) if gone else C('OWN-PLAN-NOOP')
        finally:
            if bg:
                app.unlock()
        _note(app, st, now, 'off', None, n=counts(m2))
        return code
    ars = areas(model)
    if not ars and not autos(model):
        _note(app, st, now, 'none')
        return app.say(C('OWN-PLAN-NOOP'), [['autopool', 'none']])
    via, dev = app.news_carrier()
    if dev is None:
        again = bg and st.get('why') == 'no-vpn'
        extra = _local(app, now, st, bg) if _local_due(app, model, False) else {}  # SL-G: the cap needs no network
        _note(app, st, now, 'no-vpn', C('OWN-AUTOPOOL-FAIL'), **extra)
        if again:
            return C('OWN-AUTOPOOL-FAIL')
        return app.say(C('OWN-AUTOPOOL-FAIL'), [['reason', 'no-vpn'], ['mode', app.mode()], ['areas', len(ars)]])
    try:
        why, got = fetch(app, dev, ars)
    except Exception:  # noqa: BLE001 - any failure of the network part = a failed run (the Lua twin's pcall)
        why, got = 'net', {}
    if why is not None and not got:
        again = bg and st.get('why') == why
        extra = _local(app, now, st, bg) if _local_due(app, model, True) else {}  # SL-F2: dead ones leave the walk at once
        _note(app, st, now, why, C('OWN-AUTOPOOL-FAIL'), **extra)
        if again:
            return C('OWN-AUTOPOOL-FAIL')
        return app.say(C('OWN-AUTOPOOL-FAIL'), [['reason', why], ['via', dev], ['areas', len(ars)]])
    try:  # walkfix R4: the missing owner servers' names through the tunnel (outside the lock, bounded)
        checks = check_missing(app, dev, model, got)
    except Exception:  # noqa: BLE001 - no answer = not judged (the Lua twin's pcall)
        checks = {}
    if bg and not app.lock(15):
        _note(app, st, now, 'busy', C('OWN-GATE-BUSY'))
        return app.say(C('OWN-GATE-BUSY'), [['lock', 'autopool']])
    try:
        code, extra = commit(app, got, now, st, checks)
    except Exception:
        _note(app, st, now, 'error', C('OWN-AUTOPOOL-FAIL'))
        raise
    finally:
        if bg:
            app.unlock()
    _note(app, st, now, why, C('OWN-AUTOPOOL-FAIL') if why else None, **extra)
    return code


def status(app, st, model=None):
    """The status: st['autopool'] (the page / the main-page indicator) and the three settings rows."""
    try:
        mdl = model if isinstance(model, dict) else (app.model() or {})
        st['autopool'] = view(state(app), mdl, app.settings, app.ctx.clock())
    except Exception:  # noqa: BLE001 - Nano np-lua F5: the status never fails on the auto-pool (= the Lua twin's pcall)
        st['autopool'] = None
    s = st.get('settings')
    if isinstance(s, dict):
        c = cfg_of(app.settings)
        for k in KEYS:
            s[k] = c[k]
