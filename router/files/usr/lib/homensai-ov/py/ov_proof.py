# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Ф2: NordVPN server address proof (K13; lessons J-11:11 «pool address with one server's key»,
J-11:25 «check and fix addresses automatically», ROADMAP 17 key pinning). Pure; Lua twin: lua/ov_proof.lua.

A GL peer whose address is a provider city POOL (`*.wg.nordhold.net`) but whose key belongs to ONE server is refused by
the import (VPN-OWN-006, `proposed_host` = the server name, e.g. de1234.nordvpn.com): connecting to a pool with one
server's key makes the handshake random. The proof asks the provider database THROUGH a working tunnel (curl --interface
<carrier device>) for exactly that server name and accepts it only when
  name == the record's hostname  AND  our server key == the record's WireGuard public key  AND  the station is IPv4
(never a name, never a pool). Stage A: every record of the answer must be whole (VPN-OWN-099 otherwise - the whole
answer is refused) and the server must be suitable: status online, WireGuard technology with pivot status online, a
public key (VPN-OWN-100 otherwise). Then the server gets the station address, becomes usable and keeps the old address for the
rollback: a proven address that gives no handshake on its first use is reverted (VPN-OWN-070).

candidates(model)            -> [server id] (refused as a pool, a valid proposed name, not tried yet)
query_url(base, name)        -> the database URL (filters[hostname]=<name>, brackets percent-encoded)
verify(server, text)         -> {'ok', 'code', 'station', 'reason'}  (text = the database answer, JSON)
apply(model, sid, station)   -> new model (host = station, usable, 'proof' record with the old address)
refuse(model, sid, reason)   -> new model (the server stays unusable, the refusal is recorded: not asked again)
mark_ok(model, sid)          -> new model (the proven address gave a handshake)
revert(model, sid)           -> new model (old address back, unusable again)
The NordVPN API filter name and answer fields are from the public v1 API; the stand check V1 must confirm them (Ф5)."""
import copy
import json
import re

import ov_codes
import ov_import

NAME = re.compile(r'[a-z]{2}[0-9]{1,5}\.nordvpn\.com\Z')
WG_TECH = ('wireguard_udp',)


def C(key):
    return ov_codes.code(key)


def _by_id(items, i):
    for x in items:
        if x.get('id') == i:
            return x
    return None


def candidates(model):
    out = []
    for s in model.get('servers', []):
        if s.get('code') == C('OWN-WG-ENDPOINT-POOL') and s.get('proof') is None and isinstance(s.get('proposed_host'), str) \
                and NAME.match(s['proposed_host']):
            out.append(s['id'])
    return out


def query_url(base, name):
    if not isinstance(name, str) or not NAME.match(name):
        return None
    return '%s?filters%%5Bhostname%%5D=%s' % (base, name)


# Codex 22.11 M4: size caps (bytes in ov_main.cmd_prove, structure here) -> VPN-OWN-138
MAX_BYTES = 262144
MAX_RECORDS = 50
MAX_ITEMS = 64


def too_big(v):
    """-> None | 'records' | 'technologies' | 'metadata' (the same order of checks as the Lua twin)."""
    if len(v) > MAX_RECORDS:
        return 'records'
    for x in v:
        techs = x.get('technologies') if isinstance(x, dict) else None
        if isinstance(techs, list):
            if len(techs) > MAX_ITEMS:
                return 'technologies'
            for t in techs:
                if isinstance(t, dict) and isinstance(t.get('metadata'), list) and len(t['metadata']) > MAX_ITEMS:
                    return 'metadata'
    return None


def valid_record(x):
    """Stage A (lesson №4): the minimal shape of one database record - hostname, station, status (strings) and a list of
    technology objects with a string identifier."""
    if not isinstance(x, dict):
        return False
    for k in ('hostname', 'station', 'status'):
        if not isinstance(x.get(k), str) or not x[k]:
            return False
    techs = x.get('technologies')
    if techs == {}:  # Codex 22.11 M3: the Lua twin's raw JSON cannot tell {} from []: both are an empty list
        techs = []
    if not isinstance(techs, list):
        return False
    return all(isinstance(t, dict) and isinstance(t.get('identifier'), str) for t in techs)


def verify(server, text):
    name = server.get('proposed_host') if isinstance(server, dict) else None
    out = {'ok': False, 'code': C('OWN-PROOF-UNAVAILABLE'), 'station': None, 'reason': 'answer'}
    if not isinstance(name, str) or not NAME.match(name):
        out.update({'code': C('OWN-PROOF-MISMATCH'), 'reason': 'name'})
        return out
    try:
        v = json.loads(text) if isinstance(text, str) else None
    except ValueError:
        v = None
    if isinstance(v, dict) and isinstance(v.get('servers'), list):
        v = v['servers']
    if v == {}:  # the Lua twin's JSON cannot tell {} from []: both are an empty answer
        v = []
    if not isinstance(v, list):
        return out
    big = too_big(v)
    if big:
        out.update({'code': C('OWN-API-TOO-BIG'), 'reason': big})
        return out
    # stage A (lesson №4, Nord Servers.Validate): ONE broken record = the whole answer is refused (no address or key is
    # ever taken from a partly damaged answer)
    if not all(valid_record(x) for x in v):
        out.update({'code': C('OWN-API-BAD'), 'reason': 'broken'})
        return out
    item = None
    for x in v:
        if x['hostname'].lower() == name:
            item = x
            break
    if item is None:
        out.update({'code': C('OWN-PROOF-MISMATCH'), 'reason': 'no-name'})
        return out
    station = item.get('station')
    if ov_import.ipv4(station) is None:  # never a name, never a pool
        out.update({'code': C('OWN-PROOF-MISMATCH'), 'reason': 'station'})
        return out
    # stage A (lesson №3, Nord IsConnectableVia): suitable = the server online AND its WireGuard technology online AND a
    # public key
    if item.get('status') != 'online':
        out.update({'code': C('OWN-SERVER-UNSUITABLE'), 'reason': 'offline'})
        return out
    pubs, wg = [], False
    for t in item['technologies']:
        if t.get('identifier') not in WG_TECH:
            continue
        if not isinstance(t.get('pivot'), dict) or t['pivot'].get('status') != 'online':
            continue
        wg = True
        for m in t.get('metadata') if isinstance(t.get('metadata'), list) else []:
            if isinstance(m, dict) and m.get('name') == 'public_key' and isinstance(m.get('value'), str) and m['value']:
                pubs.append(m['value'])
    if not wg:
        out.update({'code': C('OWN-SERVER-UNSUITABLE'), 'reason': 'no-wg'})
        return out
    if not pubs:
        out.update({'code': C('OWN-SERVER-UNSUITABLE'), 'reason': 'no-key'})
        return out
    if server.get('pub') not in pubs:
        out.update({'code': C('OWN-PROOF-MISMATCH'), 'reason': 'key'})
        return out
    out.update({'ok': True, 'code': C('OWN-PROOF-OK'), 'station': station, 'reason': None})
    return out


def apply(model, sid, station):
    m = copy.deepcopy(model)
    s = _by_id(m.get('servers', []), sid)
    if s is None:
        return m
    for o in m['servers']:  # the same server is already known with this address: nothing to add (A-6 one host once)
        if o['id'] != sid and o.get('pub') == s.get('pub') and o.get('host') == station and o.get('port') == s.get('port'):
            s['proof'] = {'name': s.get('proposed_host'), 'refused': 'duplicate'}
            return m
    s['proof'] = {'name': s.get('proposed_host'), 'station': station, 'old_host': s['host'], 'old_code': s.get('code'),
                  'ok': False}
    s['host'] = station
    s['usable'] = True
    s.pop('code', None)
    return m


def refuse(model, sid, reason):
    m = copy.deepcopy(model)
    s = _by_id(m.get('servers', []), sid)
    if s is not None:
        s['proof'] = {'name': s.get('proposed_host'), 'refused': reason}
    return m


def mark_ok(model, sid):
    m = copy.deepcopy(model)
    s = _by_id(m.get('servers', []), sid)
    if s is not None and isinstance(s.get('proof'), dict) and 'old_host' in s['proof']:
        s['proof']['ok'] = True
    return m


# a12-111 walkfix R3 (review A R3 / cross B: on the MT6000 every WireGuard server of the pair is a proven one - one silent first use during
# a general NordVPN outage reverted it FOR EVER and the pair lost its bridge): a proven server is reverted only after PROOF_FAILS failed
# uses OUTSIDE a general outage (every member of the pair dead = nobody's fault); its first handshake still keeps it (mark_ok)
PROOF_FAILS = 3


def failed(model, sid, outage=False):
    """A failed use of a proven, not yet confirmed server -> (model2, 'reverted' | 'counted' | 'outage' | None). outage = every member of the
    pair was dead (not counted); the PROOF_FAILS-th failure reverts it (revert, VPN-OWN-070 by the caller). Lua twin: M.failed."""
    s = _by_id(model.get('servers', []), sid)
    if s is None or not isinstance(s.get('proof'), dict) or 'old_host' not in s['proof'] or s['proof'].get('ok'):
        return model, None
    if outage:
        return model, 'outage'
    m = copy.deepcopy(model)
    p = _by_id(m['servers'], sid)['proof']
    n = (p['fails'] if isinstance(p.get('fails'), int) and not isinstance(p.get('fails'), bool) and p['fails'] > 0 else 0) + 1
    if n >= PROOF_FAILS:
        return revert(m, sid), 'reverted'
    p['fails'] = n
    return m, 'counted'


def revert(model, sid):
    m = copy.deepcopy(model)
    s = _by_id(m.get('servers', []), sid)
    if s is None or not isinstance(s.get('proof'), dict) or 'old_host' not in s['proof']:
        return m
    p = s['proof']
    if p.get('old_host') is not None:  # a12-111 mt6000fit F3: a keyless server keeps the station (it had no address before)
        s['host'] = p['old_host']
    if p.get('swap'):  # a12-111 mt6000fit F1: the pool swap - the old name and key back
        s.update(pub=p.get('old_pub'), name=p.get('old_name'), proposed_host=p.get('old_proposed'))
        s.pop('host_name', None)
    s['usable'] = False
    s['code'] = p.get('old_code') or C('OWN-WG-ENDPOINT-POOL')
    s['proof'] = {'name': p.get('name'), 'refused': 'no-handshake', 'station': p.get('station')}
    if p.get('keyless'):
        s['proof']['keyless'] = True
    return m


# ----------------------------------------------------------------------------------------------------------------------------------
# a12-111 mt6000fit (F1/F3, MT6000 01.12): the proof by the COUNTRY server list + the keyless servers + the tunnel made when proven.
# The product verified the NordVPN API live on 19.11.2026 (homensai-vpn/wg_endpoint_fix.py, de1554): `filters[hostname]` is IGNORED by
# the API (query_url above gets the default first servers, never the asked one), the working form is the country id from
# /v1/servers/countries, then ONE list per country filtered to wireguard_udp with the fields hostname, station, technologies.identifier and
# technologies.metadata (DE = 281 servers, ~186 KB). With those fields there is no status / pivot: when present they must be 'online';
# a server the list does not carry is unsuitable now (retried), never refused. The proven address / key is judged again by the first
# handshake (proof_outcome: none = reverted, VPN-OWN-070). Every request: through a live VPN device only (ov_main), HTTPS, the name pinned.
COUNTRY_ALIAS = {'uk': 'GB'}  # NordVPN host names say uk, the country code is GB
LIST_MAX_BYTES = 2097152
LIST_MAX_RECORDS = 3000
MAX_COUNTRIES = 4  # server lists (a city or a country) per proof run (bounded traffic)
MAX_WANT = 40  # servers judged per proof run
EVERY_FAIL = 900  # the next run after a failed one (no VPN, DNS, network, a bad answer)
RUN_STALE = 180  # a run older than this is over (its process died)
KEY = re.compile(r'[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=\Z')
POOL_PLACE = re.compile(r'([a-z-]{1,40})\.([a-z]{2})\.wg\.nordhold\.net\Z')  # berlin.de.wg.nordhold.net
BASE = re.compile(r'(https?)://([a-z0-9.-]{1,253})(?::([0-9]{1,5}))?(/[A-Za-z0-9/._-]{0,200})\Z')


def api_base(url):
    """The setting proof_url -> {'scheme', 'host', 'port', 'path', 'ip'} | None. http only for an IPv4 host (the test lab)."""
    m = BASE.match(url) if isinstance(url, str) else None
    if not m:
        return None
    port = int(m.group(3)) if m.group(3) else (443 if m.group(1) == 'https' else 80)
    ip = ov_import.ipv4(m.group(2))
    if not 1 <= port <= 65535 or (m.group(1) == 'http' and ip is None):
        return None
    return {'scheme': m.group(1), 'host': m.group(2), 'port': port, 'path': m.group(4).rstrip('/'), 'ip': ip}


def _origin(b):
    dflt = 443 if b['scheme'] == 'https' else 80
    return '%s://%s%s%s' % (b['scheme'], b['host'], '' if b['port'] == dflt else ':%d' % b['port'], b['path'])


def countries_url(b):
    return _origin(b) + '/countries'


def servers_url(b, cid, city=False):
    """One list of WireGuard servers: of a CITY (filters[country_city_id], coordinator 01.12 17:10: Berlin 2181458 -> 32 servers, Kyiv
    8626766 -> 12 - a small answer) or of a country (filters[country_id], the product's form verified 19.11)."""
    return ('%s?limit=0&filters[%s]=%d&filters[servers_technologies][identifier]=wireguard_udp'
            '&fields[servers.hostname]&fields[servers.station]&fields[servers.status]&fields[servers.technologies.identifier]'
            '&fields[servers.technologies.metadata]') % (_origin(b), 'country_city_id' if city else 'country_id', cid)


def fetch_argv(dev, url, b, ip):
    """One GET bound to the VPN device (`if!<dev>`: a vanished device is an error, never a host name), IPv4, no redirect, the name
    pinned to the address found through the same tunnel (ip None = the host is an IPv4 address), the size cap; -g: the brackets as is."""
    argv = ['curl', '-q', '-g', '-sS', '-4', '--max-redirs', '0', '--connect-timeout', '8', '--max-time', '20', '--max-filesize',
            str(LIST_MAX_BYTES), '--interface', 'if!' + dev]
    if b['scheme'] == 'https':
        argv += ['--proto', '=https']
    if ip is not None and b['ip'] is None:
        argv += ['--resolve', '%s:%d:%s' % (b['host'], b['port'], ip)]
    return argv + [url]


def country_code(name):
    """'de1554.nordvpn.com' -> 'DE' (uk -> GB) | None."""
    m = re.match(r'([a-z]{2})[0-9]{1,5}\.nordvpn\.com\Z', name) if isinstance(name, str) else None
    return COUNTRY_ALIAS.get(m.group(1), m.group(1).upper()) if m else None


def parse_countries(text):
    """GET /v1/servers/countries -> {'DE': 81, 'DE/berlin': 2181458, ...} (a city by its dns_name, when the answer carries the cities)
    | None (no list, too big, nothing usable)."""
    try:
        v = json.loads(text) if isinstance(text, str) else None
    except (ValueError, RecursionError):
        return None
    if not isinstance(v, list) or len(v) > 400:
        return None
    out = {}
    for x in v:
        if isinstance(x, dict) and _id_ok(x.get('id')) and isinstance(x.get('code'), str) and re.match(r'[A-Za-z]{2}\Z', x['code']):
            cc = x['code'].upper()
            out[cc] = int(x['id'])
            cities = x.get('cities') if isinstance(x.get('cities'), list) else []
            for c in cities[:400]:
                if isinstance(c, dict) and _id_ok(c.get('id')) and isinstance(c.get('dns_name'), str) \
                        and re.match(r'[a-z-]{1,40}\Z', c['dns_name']):
                    out['%s/%s' % (cc, c['dns_name'])] = int(c['id'])
    return out or None


def _id_ok(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and 0 < v < 100000000 and v == int(v)  # Nano F5: 81.0 = 81 (Lua)


def area_of(item, cmap):
    """The list an item is judged by: 'DE/berlin' (a pool server: the city of its pool address, when the countries answer knows it),
    else its country 'DE' | None (unknown)."""
    cc = country_code(item.get('name'))
    m = POOL_PLACE.match(item.get('host') or '') if isinstance(item.get('host'), str) else None
    if m and cc is not None and m.group(2).upper() == cc and '%s/%s' % (cc, m.group(1)) in (cmap or {}):
        return '%s/%s' % (cc, m.group(1))
    return cc if cc is not None and cc in (cmap or {}) else None


def doh_nx(body):
    """A dns.google JSON answer says NXDOMAIN (Status 3) -> True (the name does not exist), else False."""
    try:
        x = json.loads(body) if isinstance(body, str) and len(body) <= 65536 else None
    except (ValueError, RecursionError):
        return False
    return isinstance(x, dict) and x.get('Status') == 3 and not isinstance(x.get('Status'), bool)


def by_station(recs, ip):
    """The record of the list whose station is `ip` (one IP = one server: RESOLVE-RULES) -> (hostname, record) | (None, None)."""
    for k in sorted(recs or {}):
        if recs[k].get('station') == ip:
            return k, recs[k]
    return None, None


def apply_swap(model, sid, station, name, pub):
    """F1 (RESOLVE-RULES rule 2): the named server of a pool peer is gone (retired by NordVPN), the pool now answers with another server of
    the city: the peer becomes THAT server (name, station, key from the list; the account key works with every NordVPN server); the old
    name / key / address are kept for the rollback (revert). The same server already in the copy = nothing ('refused': 'duplicate')."""
    m = copy.deepcopy(model)
    s = _by_id(m.get('servers', []), sid)
    if s is None:
        return m
    for o in m['servers']:
        if o['id'] != sid and o.get('pub') == pub and o.get('host') == station and o.get('port') == s.get('port'):
            s['proof'] = {'name': s.get('proposed_host'), 'refused': 'duplicate'}
            return m
    s['proof'] = {'name': name, 'station': station, 'old_host': s['host'], 'old_code': s.get('code'), 'old_pub': s.get('pub'),
                  'old_name': s.get('name'), 'old_proposed': s.get('proposed_host'), 'swap': True, 'ok': False}
    s.update(host=station, pub=pub, name=name, proposed_host=name, host_name=name, usable=True)
    s.pop('code', None)
    return m


def parse_list(text):
    """The server list of one country -> ({hostname: record}, None) | (None, {'code', 'reason'}). Stage A: ONE broken record = the
    whole answer refused (VPN-OWN-099); the size caps (VPN-OWN-138)."""
    try:
        v = json.loads(text) if isinstance(text, str) else None
    except (ValueError, RecursionError):
        v = None
    if isinstance(v, dict) and (isinstance(v.get('servers'), list) or v.get('servers') == {}):
        v = v['servers']  # Nano F4: {"servers": {}} = an empty list, as the Lua twin reads it
    if v == {}:  # the Lua twin's JSON cannot tell {} from []
        v = []
    if not isinstance(v, list):
        return None, {'code': C('OWN-PROOF-UNAVAILABLE'), 'reason': 'answer'}
    if len(v) > LIST_MAX_RECORDS:
        return None, {'code': C('OWN-API-TOO-BIG'), 'reason': 'records'}
    for x in v:
        techs = x.get('technologies') if isinstance(x, dict) else None
        if isinstance(techs, list) and len(techs) > MAX_ITEMS:
            return None, {'code': C('OWN-API-TOO-BIG'), 'reason': 'technologies'}
        for t in techs if isinstance(techs, list) else []:
            if isinstance(t, dict) and isinstance(t.get('metadata'), list) and len(t['metadata']) > MAX_ITEMS:
                return None, {'code': C('OWN-API-TOO-BIG'), 'reason': 'metadata'}
    out = {}
    for x in v:
        if not isinstance(x, dict) or not isinstance(x.get('hostname'), str) or not x['hostname'] or not isinstance(x.get('station'), str) \
                or ('status' in x and not isinstance(x['status'], str)):
            return None, {'code': C('OWN-API-BAD'), 'reason': 'broken'}
        techs = x.get('technologies')
        if techs == {}:
            techs = []
        if not isinstance(techs, list) or not all(isinstance(t, dict) and isinstance(t.get('identifier'), str) for t in techs):
            return None, {'code': C('OWN-API-BAD'), 'reason': 'broken'}
        out.setdefault(x['hostname'].lower(), x)
    return out, None


def judge(rec, name, pub):
    """One server against its record of the list -> {'ok', 'code', 'station', 'pub', 'reason'}. pub = the key GL holds (a pool
    server: it must be the record's key) or None (a keyless server: the record's ONE WireGuard key is taken)."""
    out = {'ok': False, 'code': C('OWN-SERVER-UNSUITABLE'), 'station': None, 'pub': None, 'reason': 'no-name'}
    if not isinstance(rec, dict):
        return out  # not in the list now (offline, no WireGuard): asked again at the next run, never refused
    station = ov_import.ipv4(rec.get('station'))
    if station is None:
        out.update({'code': C('OWN-PROOF-MISMATCH'), 'reason': 'station'})
        return out
    if 'status' in rec and rec.get('status') != 'online':
        out['reason'] = 'offline'
        return out
    pubs, wg = [], False
    for t in rec.get('technologies') or []:
        if t.get('identifier') not in WG_TECH:
            continue
        if 'pivot' in t and not (isinstance(t['pivot'], dict) and t['pivot'].get('status') == 'online'):
            continue
        wg = True
        for m in t.get('metadata') if isinstance(t.get('metadata'), list) else []:
            if isinstance(m, dict) and m.get('name') == 'public_key' and isinstance(m.get('value'), str) and KEY.match(m['value']) \
                    and m['value'] not in pubs:
                pubs.append(m['value'])
    if not wg:
        out['reason'] = 'no-wg'
        return out
    if not pubs:
        out['reason'] = 'no-key'
        return out
    if pub is not None and pub not in pubs:
        out.update({'code': C('OWN-PROOF-MISMATCH'), 'reason': 'key'})
        return out
    if pub is None and len(pubs) != 1:
        out['reason'] = 'keys'
        return out
    out.update({'ok': True, 'code': C('OWN-PROOF-OK'), 'station': station, 'pub': pub if pub is not None else pubs[0], 'reason': None})
    return out


def waits(model):
    return [w for w in (model or {}).get('wait') or [] if isinstance(w, dict) and isinstance(w.get('gl_iface'), str)]


def wanted(model):
    """The servers a proof run asks for -> [{'k': 'pool', 'sid', 'name', 'pub'} | {'k': 'key', 'name', 'iface'}] (pool first), at most
    MAX_WANT; a keyless server once refused (mismatch, duplicate) is not asked again until the next import."""
    out = []
    for sid in candidates(model):  # candidates() gives only records with a NordVPN proposed_host (Nano nordkeys D-proof F2: .get anyway)
        s = _by_id(model.get('servers') or [], sid) or {}
        if isinstance(s.get('proposed_host'), str):
            out.append({'k': 'pool', 'sid': sid, 'name': s['proposed_host'], 'pub': s.get('pub'), 'host': s.get('host')})
    for w in waits(model):
        for x in w.get('keyless') or []:
            if isinstance(x, dict) and isinstance(x.get('name'), str) and NAME.match(x['name']) and not isinstance(x.get('refused'), str):
                out.append({'k': 'key', 'name': x['name'], 'iface': w['gl_iface']})
    return out[:MAX_WANT]


def countries_of(items, cmap):
    """The lists (area_of) a run needs, in the order of the items, at most MAX_COUNTRIES."""
    out = []
    for x in items:
        a = area_of(x, cmap)
        if a is not None and a not in out and len(out) < MAX_COUNTRIES:
            out.append(a)
    return out


def apply_key(model, iface, name, station, pub):
    """A keyless server proven: a new server record (the next id, own.next) with the record's key and station, usable, its 'proof'
    {'keyless': True} (the first handshake judges it, revert); it goes to the wait entry's 'proven' (join() puts it into the line).
    -> (model, sid | None). The same server already in the copy (key + address + port) = nothing added ('refused': 'duplicate')."""
    m = copy.deepcopy(model)
    w = next((x for x in waits(m) if x['gl_iface'] == iface), None)
    k = next((x for x in (w or {}).get('keyless') or [] if isinstance(x, dict) and x.get('name') == name), None)
    if k is None:
        return m, None
    if any(s.get('pub') == pub and s.get('host') == station and s.get('port') == (k.get('port') or ov_import.NORD_PORT)
           for s in m.get('servers') or [] if isinstance(s, dict)):  # Nano nordkeys D-proof F1: no port in the record = NordLynx 51820
        k['refused'] = 'duplicate'
        return m, None
    sid = ov_import.next_id(m, 's')
    if not isinstance(m.get('servers'), list):  # Nano nordkeys D-proof F4: the Lua twin writes an empty list as {}
        m['servers'] = []
    m['servers'].append({'id': sid, 'source': k.get('source'), 'name': name, 'host': station, 'port': k.get('port') or ov_import.NORD_PORT, 'pub': pub,
                         'psk': False, 'identity': k.get('identity'), 'keepalive': k.get('keepalive'), 'country': k.get('country'),
                         'city': k.get('city'), 'group': k.get('group'), 'usable': True, 'provider': 'nordvpn', 'host_name': name,
                         'proof': {'name': name, 'station': station, 'old_host': None, 'old_code': C('OWN-WG-KEY-MISSING'),
                                   'ok': False, 'keyless': True}})
    w['keyless'] = [x for x in w['keyless'] if x is not k]
    w.setdefault('proven', []).append(sid)
    ov_import.own_append(m, 'wg', sid)
    return m, sid


def refuse_key(model, iface, name, reason):
    m = copy.deepcopy(model)
    w = next((x for x in waits(m) if x['gl_iface'] == iface), None)
    for k in (w or {}).get('keyless') or []:
        if isinstance(k, dict) and k.get('name') == name:
            k['refused'] = reason
    return m


def _home(t, s):
    return t.get('countries') is None or s.get('country') in t['countries']


def join(model):
    """The proven servers into the lines -> (model, [{'tunnel', 'new', 'ids', 'other'}]). A wait entry with a tunnel of the copy (the
    same GL client): its proven servers join that tunnel (its country -> servers, another one -> other; at most MAX_SERVERS each).
    Without a tunnel (F1: every server of the GL tunnel was a pool one): when one of them is usable now, the tunnel is made like the
    import makes it (t<N> / ovw<N> above the copy's numbers, the account of its first server, the country of it in strict mode) and
    joins the PAIR as its second member - the current carrier and the primary stay (no switch by a proof); no pair / a full pair /
    MAX_TUNNELS = it waits. A wait entry with nothing left to wait for goes."""
    m = copy.deepcopy(model)
    by = {s['id']: s for s in m.get('servers') or [] if isinstance(s, dict) and isinstance(s.get('id'), str)}
    done = []
    keep = []
    if not isinstance(m.get('tunnels'), list):  # Nano F3: the Lua twin writes an empty list as {}
        m['tunnels'] = []
    for x in m['tunnels']:
        if isinstance(x, dict):
            for k in ('servers', 'other'):
                if k in x and not isinstance(x[k], list):
                    x[k] = []
    for w in waits(m):
        proven = [i for i in w.get('proven') or [] if i in by]
        t = next((x for x in m.get('tunnels') or [] if x.get('kind', 'wg') == 'wg' and x.get('gl_iface') == w['gl_iface']), None)
        if t is None and w.get('role') == 'pair':
            ready = [i for i in (w.get('servers') or []) + proven if i in by and by[i].get('usable')]
            pair = next((c for c in m.get('channels') or [] if c.get('role') == 'pair'), None)
            if ready and pair is not None and len(pair.get('members') or []) < 2 \
                    and len([x for x in m.get('tunnels') or [] if isinstance(x, dict)]) < ov_import.MAX_TUNNELS:
                act = ready[0]
                n = 1 + max([ov_import._numof(x.get('id'), 't') for x in m['tunnels']] + [0])
                dn = 1 + max([ov_import._numof(x.get('dev'), ov_import.DEV_PREFIX) for x in m['tunnels']] + [0])
                countries = [by[act]['country']] if m.get('country_mode', 'strict') == 'strict' and by[act].get('country') else None
                home, other = [], []
                for i in [x for x in w.get('servers') or [] if x in by] + proven:
                    if i in home or i in other:
                        continue
                    if countries is None or by[i].get('country') in countries:
                        if len(home) < ov_import.MAX_SERVERS:
                            home.append(i)
                    elif by[i].get('country') is not None and len(other) < ov_import.MAX_SERVERS:
                        other.append(i)
                t = {'id': 't%d' % n, 'dev': '%s%d' % (ov_import.DEV_PREFIX, dn), 'kind': 'wg', 'gl_iface': w['gl_iface'],
                     'identity': by[act]['identity'], 'servers': home, 'active': act, 'countries': countries, 'cost': 0}
                if other:
                    t['other'] = other
                m['tunnels'].append(t)
                pair['members'] = list(pair.get('members') or []) + [t['id']]
                done.append({'tunnel': t['id'], 'new': 1, 'ids': home + other, 'other': len(other)})
                w['tunnel'], w['servers'], w['proven'] = t['id'], [], []
        elif t is not None and proven:
            got = []
            for i in proven:
                if i in (t.get('servers') or []) or i in (t.get('other') or []):
                    continue
                lst = t['servers'] if _home(t, by[i]) else t.setdefault('other', [])
                if len(lst) < ov_import.MAX_SERVERS:
                    lst.append(i)
                    got.append(i)
            w['proven'] = []
            if got:
                done.append({'tunnel': t['id'], 'new': 0, 'ids': got, 'other': len([i for i in got if not _home(t, by[i])])})
        if (w.get('keyless') or []) and any(not isinstance(k.get('refused'), str) for k in w['keyless'] if isinstance(k, dict)) \
                or w.get('proven') or (t is None and w.get('servers')):
            keep.append(w)
    if keep:
        m['wait'] = keep
    else:
        m.pop('wait', None)
    return m, done


NOVPN_GAP = 180  # the next run when no VPN device was live (the carrier may be just coming up)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


def due(st, now, every):
    """Is a proof run due? st = <ram>/proof.json {t, why, run}; every = the setting proof_every (s, at least 600; default 6 h). Not while
    a run goes (RUN_STALE); never run = now; after a good run every s, after no VPN NOVPN_GAP s, after another failure EVERY_FAIL s."""
    st = st if isinstance(st, dict) else {}
    every = int(every) if _num(every) and every >= 600 else 21600
    run = st.get('run')
    if _num(run) and 0 <= now - run < RUN_STALE:
        return False
    t = st.get('t')
    if not _num(t) or now < t:
        return True
    why = st.get('why')
    gap = every if why in (None, '', 'none') else NOVPN_GAP if why == 'no-vpn' else EVERY_FAIL
    return now - t >= gap
