# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-81 (owner 25.11: the page «Servers and lines»): the owner's edits of the module's own copy - pure functions, no I/O.
Lua twin: lua/ov_servers.lua. The fields are described in ov_import (OWN_V); the contract with the page:
private/ownvpn/ui-servers-mockup/API-CONTRACT.ru.md.

edit(model, secrets, ops, ctx) -> {'ok', 'why', 'errors', 'results', 'notes', 'leaving', 'model', 'secrets'}: one batch, all or nothing.
  ctx: {'mode': 'on' | 'off', 'busy': {OpenVPN tunnel id: [ids of the hosts its processes stand on]}, 'resolved': {name: IPv4}, 'stable': [lane sets of
  character «stable»], 'foreign': {lane set: may it use another country}, 'stash': {token: {n: parsed upload item}}}
  The model in the answer is complete (order, pin and mode written into the tunnels and the OpenVPN entries); with the mode off it is also
  settled (another active server, removed ones purged) - nothing runs. With the mode on the active servers stay: a server taken away under
  a tunnel leaves by the controller (ov_model.leaving -> ov_ctl.decide_leave), the result says VPN-OWN-179.
names_of(ops) -> host names the caller resolves BEFORE it takes the module lock.
view(model, facts) -> the read answer of the page (no secrets).
purgeable(model, busy) / purge(model, secrets, busy) -> a removed server leaves the copy once nothing stands on it."""
import copy
import math
import re

import ov_codes
import ov_ctl
import ov_import
import ov_lanes
import ov_loss  # a12-112 loss: the WAN loss / rtt per server row
import ov_model
import ov_ovpn
import ov_ovprof
import ov_prov  # a12-111 item 31: the reserve provider (op provider_reserve, providers_view)

C = ov_codes.code
OPS_MAX = 200
NAME_MAX = 64          # characters of a shown name
TOTAL_MAX = 256        # servers of one protocol in the copy
TEXT_MAX = 48000       # bytes of a .conf / .ovpn sent in the request
UPLOAD_MAX = 2097152   # bytes of the uploaded file
ZIP_FILES = 100
ZIP_UNPACKED = 1048576
TOKEN_TTL = 900
RID = re.compile(r'[A-Za-z0-9-]{8,40}\Z')
MODES = ('fastest', 'list')
PROTOS = ('wg', 'ovpn')


# ----------------------------------------------------------------------------------------------------------------------- small helpers
def _by_id(items, i):
    for x in items or []:
        if x.get('id') == i:
            return x
    return None


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _int(v):
    """A whole number of the request (the Lua twin cannot tell 443 from 443.0)."""
    return _num(v) and v == v and abs(v) < 1e15 and v == int(v)


def _rnd(v):
    return int(math.floor(v + 0.5))


def _keep(items, gone):
    return [x for x in items if x not in gone]


def _set(rec, k, items):
    """A list field: an empty list = no field (the Lua twin cannot tell [] from {})."""
    if items:
        rec[k] = items
    else:
        rec.pop(k, None)


def _list(v):
    """A list of strings of the request (an empty value = []), None = not one."""
    if v == '' or v is None or v == {}:
        return []
    return v if isinstance(v, list) and all(isinstance(x, str) for x in v) else None


def name_ok(v):
    """A shown name: text without control characters, 1..NAME_MAX characters."""
    if not isinstance(v, str) or not 1 <= len(v) <= NAME_MAX or v != v.strip(' '):
        return False
    try:
        v.encode('utf-8')
    except UnicodeEncodeError:
        return False
    return not any(ord(c) < 32 or ord(c) == 127 for c in v)


def country_ok(v):
    return isinstance(v, str) and ov_import.COUNTRY.match(v) is not None


def clean(v):
    """The request with null = '' (the Lua twin cannot tell a null from an absent key)."""
    if v is None:
        return ''
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, list):
        return [clean(x) for x in v]
    return v


def _tunnel(m, tid):
    return _by_id(m.get('tunnels'), tid)


def _entry(m, tid):
    return _by_id(ov_import.ov_entries(m), tid)


def _hosts(m, hid):
    """Every record of one OpenVPN host id (a host several profiles have)."""
    return [s for e in ov_import.ov_entries(m) for s in ov_import.ov_hosts(e) if s.get('id') == hid]


def _recs(m, sid):
    """-> (proto, [records]) of a server id that is not removed, or (None, [])."""
    if not isinstance(sid, str):
        return None, []
    s = _by_id(m.get('servers'), sid)
    if s is not None and s.get('del') is not True:
        return 'wg', [s]
    h = [x for x in _hosts(m, sid) if x.get('del') is not True]
    return ('ovpn', h) if h else (None, [])


def proto_ids(m, proto):
    """Every server id of a protocol in the owner's order (no order given: the order of the lines, then the rest of the copy)."""
    if proto == 'wg':
        cur = [x for t in m.get('tunnels') or [] for k in ('servers', 'other', 'out') for x in (t.get(k) if isinstance(t.get(k), list) else [])]
        cur += [s['id'] for s in m.get('servers') or []]
        ok = {s['id'] for s in m.get('servers') or [] if s.get('del') is not True}
    else:
        hs = [s for e in ov_import.ov_entries(m) for s in ov_import.ov_hosts(e)]
        cur = [s.get('id') for s in hs]
        ok = {s.get('id') for s in hs if s.get('del') is not True}
    ids = ov_model.order_of(m, proto).get('ids')
    out = []
    for x in (ids if isinstance(ids, list) else []) + cur:
        if x in ok and x not in out:
            out.append(x)
    return out


def _order(m, proto):
    """The owner's order block of a protocol, created."""
    o = m['own'].setdefault('order', {})
    if not isinstance(o.get(proto), dict):
        o[proto] = {}
    return o[proto]


# ----------------------------------------------------------------------------------------------------------------------- purge / settle
def _wg_gone(model):
    """Removed WireGuard servers no tunnel stands on (the active server of a tunnel always exists in the copy)."""
    act = [t.get('active') for t in model.get('tunnels') or []]
    return [s['id'] for s in model.get('servers') or [] if isinstance(s, dict) and s.get('del') is True and s.get('id') not in act]


def _ov_gone(model, busy):
    out = []
    for e in ov_import.ov_entries(model):
        for s in ov_import.ov_hosts(e):
            if s.get('del') is True and s.get('id') not in (busy or []) and s.get('id') not in out:
                out.append(s.get('id'))
    return out


def purgeable(model, busy=None):
    return bool(_wg_gone(model) or _ov_gone(model, busy))


def purge(model, secrets=None, busy=None, only=None):
    """-> (model, secrets, [ids], secrets changed?). busy = the ids of the OpenVPN hosts a process stands on now. a12-111: only = purge
    just these removed WireGuard servers (an account removal takes its own removed servers along; nothing of OpenVPN)."""
    m = copy.deepcopy(model)
    sec = dict(secrets) if isinstance(secrets, dict) else {}
    wg, ov = _wg_gone(m), _ov_gone(m, busy)
    if only is not None:
        wg, ov = [i for i in wg if i in only], []
    if wg or ov:  # a12-84: the ids that leave the copy stay known to own.next (a copy of an older build may have none yet)
        ov_import.seal_ids(m)
    m['servers'] =[s for s in m.get('servers') or [] if s.get('id') not in wg]
    for t in m.get('tunnels') or []:
        t['servers'] = _keep(t.get('servers') or [], wg)
        for k in ('other', 'out'):
            if isinstance(t.get(k), list):
                _set(t, k, _keep(t[k], wg))
    for e in ov_import.ov_entries(m):
        e['servers'] = [s for s in e.get('servers') or [] if s.get('id') not in ov]
        if isinstance(e.get('out'), list):
            _set(e, 'out', [s for s in e['out'] if s.get('id') not in ov])
    changed = False
    for sid in wg:
        if sec.pop('psk:' + sid, None) is not None:
            changed = True
    for proto, gone in (('wg', wg), ('ovpn', ov)):
        x = ov_model.order_of(m, proto)
        if isinstance(x.get('ids'), list):
            _set(x, 'ids', _keep(x['ids'], gone))
        if x.get('pin') in gone:
            x.pop('pin')
    for e in ov_import.ov_entries(m):
        if e.get('pin') in ov:
            e.pop('pin')
    return m, sec, wg + ov, changed


def materialize(m):
    """The owner's order / mode / pin of each protocol written where the walk reads them: the lists of the tunnels and the entries."""
    ids = ov_model.order_of(m, 'wg').get('ids')
    if isinstance(ids, list) and ids:
        pos = {x: i for i, x in enumerate(ids)}
        for t in m.get('tunnels') or []:
            for k in ('servers', 'other', 'out'):
                if isinstance(t.get(k), list):
                    t[k] = sorted(t[k], key=lambda x: pos.get(x, len(pos)))
    o = ov_model.order_of(m, 'ovpn')
    ids = o.get('ids')
    pos = {x: i for i, x in enumerate(ids)} if isinstance(ids, list) else {}
    for e in ov_import.ov_entries(m):
        if pos:
            for k in ('servers', 'out'):
                if isinstance(e.get(k), list):
                    e[k] = sorted(e[k], key=lambda s: pos.get(s.get('id'), len(pos)))
        for k in ('mode', 'pin'):
            if isinstance(o.get(k), str):
                e[k] = o[k]
            else:
                e.pop(k, None)


def partition(m, t):
    """The members of a WireGuard tunnel split by its countries: 'servers' (walked) and 'other' (kept, not walked)."""
    by = {s['id']: s for s in m.get('servers') or []}
    ids = list(t.get('servers') or []) + [x for x in (t.get('other') if isinstance(t.get('other'), list) else [])]
    cs = t.get('countries')
    home = [x for x in ids if cs is None or (by.get(x) or {}).get('country') in cs]
    t['servers'] = home
    _set(t, 'other', [x for x in ids if x not in home])


def _settle(m, t):
    """No packet runs through the tunnel now: its active server is simply the next one of the walk (none left: the record stays)."""
    cand = ov_model.ranked(m, t['id'], {})
    if cand:
        pin = ov_model.pin_of(m, 'wg')
        t['active'] = pin if pin in cand else cand[0]
        t['identity'] = _by_id(m['servers'], t['active'])['identity']


def line_empty(m, c, foreign):
    """Has the line no switched-on server in any protocol?"""
    for tid in c.get('members') or []:
        t = _tunnel(m, tid)
        if t is not None:
            ids = list(t.get('servers') or [])
            if c.get('role') == 'lane' and foreign:
                # nanohigh (Nano B-twin H39): an empty list = no limit, like select_server and the Lua twin (an empty list is {} there)
                fb = t.get('fallback') if isinstance(t.get('fallback'), list) and t['fallback'] else None
                ids += [x for x in (t.get('other') or []) if fb is None or (_by_id(m['servers'], x) or {}).get('country') in fb]
            for x in ids:
                s = _by_id(m.get('servers'), x)
                if s is not None and s.get('usable') and ov_ovprof.on(s) and ov_import.ipv4(s.get('host')) is not None:
                    return False
            continue
        e = _entry(m, tid)
        if e is None or any(ov_ovprof.host_ok(e, s) for s in e.get('servers') or []):
            return False
    return True


def hold_empty(m, c):
    """a12-82: has a line that holds its country no switched-on server of that country in any protocol (it could never carry)?"""
    h = ov_model.hold_of(c)
    if h is None:
        return False
    for tid in c.get('members') or []:
        t = _tunnel(m, tid)
        if t is not None:
            for x in t.get('servers') or []:
                q = _by_id(m.get('servers'), x)
                if q is not None and q.get('country') == h['country'] and q.get('usable') and ov_ovprof.on(q) \
                        and ov_import.ipv4(q.get('host')) is not None:
                    return False
            continue
        e = _entry(m, tid)
        if e is not None and any(q.get('country') == h['country'] and ov_ovprof.host_ok(e, q) for q in e.get('servers') or []):
            return False
    return True


# ----------------------------------------------------------------------------------------------------------------------- the operations
class Refused(Exception):
    def __init__(self, field, key, why, **extra):
        Exception.__init__(self, why)
        self.err = dict({'field': field, 'code': C(key), 'why': why}, **extra)


def _bad(field, why, key='OWN-EDIT-REFUSED', **extra):
    raise Refused(field, key, why, **extra)


def _bool(op, k):
    if not isinstance(op.get(k), bool):
        _bad(k, 'form')
    return op[k]


def _server(x, op, k='server'):
    sid = op.get(k)
    if isinstance(sid, str) and sid in x['refs']:
        sid = x['refs'][sid]
    proto, recs = _recs(x['m'], sid)
    if proto is None:
        _bad(k, 'unknown', 'OWN-UNKNOWN-ID')
    return sid, proto, recs


def _line(x, op, lane=False):
    c = _by_id(x['m'].get('channels'), op.get('line'))
    if c is None:
        _bad('line', 'unknown', 'OWN-UNKNOWN-ID')
    if lane and c.get('role') != 'lane':
        _bad('line', 'pair')
    return c


def _line_tunnel(x, op):
    tid = op.get('tunnel')
    t, e = _tunnel(x['m'], tid), _entry(x['m'], tid)
    if t is None and e is None:
        _bad('tunnel', 'unknown', 'OWN-UNKNOWN-ID')
    return t, e


def _tomb(m, proto, s):
    """The removed server's name for «Обновить из GL» (never brought back)."""
    key = ov_import.wg_key(s) if proto == 'wg' else ov_import.ov_key(s)
    rm = m['own'].get('removed')
    rm = rm if isinstance(rm, list) else []
    rec = {'key': key, 'proto': proto, 'host': s.get('host'), 'port': s.get('port')}
    n = s.get('label') or s.get('name')
    if n:
        rec['name'] = n
    if not any(r.get('key') == key for r in rm):
        rm.append(rec)
    m['own']['removed'] = rm


def _untomb(m, key):
    rm = m['own'].get('removed')
    rm = rm if isinstance(rm, list) else []
    left = [r for r in rm if r.get('key') != key]
    _set(m['own'], 'removed', left)
    return len(left) != len(rm)


def op_enable(x, op):
    sid, _p, recs = _server(x, op)
    on = _bool(op, 'on')
    for s in recs:
        if on:
            s.pop('enabled', None)
        else:
            s['enabled'] = False
    return 'OWN-STORE-SAVED', sid


def op_remove(x, op):
    sid, proto, recs = _server(x, op)
    _tomb(x['m'], proto, recs[0])
    for s in recs:
        s['del'] = True
        s['usable'] = False  # an older build never walks to it either
    o = ov_model.order_of(x['m'], proto)
    if o.get('pin') == sid:
        o.pop('pin')
    return 'OWN-EDIT-REMOVED', sid


def op_restore(x, op):
    if not isinstance(op.get('key'), str) or not _untomb(x['m'], op['key']):
        _bad('key', 'unknown', 'OWN-UNKNOWN-ID')
    return 'OWN-STORE-SAVED', op['key']


def op_pin(x, op):
    proto = op.get('proto')
    if proto not in PROTOS:
        _bad('proto', 'form')
    o = _order(x['m'], proto)
    if op.get('server') in ('', None):
        o.pop('pin', None)
        return 'OWN-EDIT-ORDER', proto
    sid, p, _r = _server(x, op)
    if p != proto:
        _bad('server', 'unknown', 'OWN-UNKNOWN-ID')
    o['pin'] = sid
    return 'OWN-EDIT-ORDER', sid


def op_order(x, op):
    proto, ids = op.get('proto'), _list(op.get('ids'))
    if proto not in PROTOS:
        _bad('proto', 'form')
    if not ids or len(set(ids)) != len(ids):
        _bad('ids', 'form')
    ids = [x['refs'].get(i, i) for i in ids]
    have = proto_ids(x['m'], proto)
    for i in ids:
        if i not in have:
            _bad('ids', 'unknown', 'OWN-UNKNOWN-ID', id=i)
    _order(x['m'], proto)['ids'] = ids + [i for i in have if i not in ids]
    return 'OWN-EDIT-ORDER', proto


def op_mode(x, op):
    if op.get('proto') not in PROTOS:
        _bad('proto', 'form')
    if op.get('mode') not in MODES:
        _bad('mode', 'form')
    _order(x['m'], op['proto'])['mode'] = op['mode']
    return 'OWN-EDIT-ORDER', op['proto']


def op_primary(x, op):
    c = _line(x, op)
    if c.get('role') != 'pair' or op.get('tunnel') not in (c.get('members') or []):
        _bad('tunnel', 'unknown', 'OWN-UNKNOWN-ID')
    c['primary'] = op['tunnel']
    return 'OWN-STORE-SAVED', c['id']


def _set_country(m, recs, v):
    for s in recs:
        if v == '':
            if s.pop('country_by', None) is not None:
                s['country'] = s.pop('country_gl', None)
            continue
        if s.get('country_by') != 'user':
            if s.get('country') is not None:
                s['country_gl'] = s['country']
            s['country_by'] = 'user'
        s['country'] = v


def _addr(x, host):
    """-> (IPv4, host name | None) of a host given by the owner."""
    if not isinstance(host, str) or len(host) > 253 or not host.isascii():
        _bad('host', 'host')
    h = host.strip(' ').lower()
    ip = ov_import.ipv4(h)
    if ip is not None:
        return ip, None
    if not ov_import.valid_host(h):
        _bad('host', 'host')
    if ov_import.POOL.match(h):
        _bad('host', 'pool', 'OWN-WG-ENDPOINT-POOL')
    ip = ov_import.ipv4((x['ctx'].get('resolved') or {}).get(h))
    if ip is None:
        _bad('host', 'resolve', 'OWN-HOST-NOT-IPV4')
    x['notes'].append({'i': x['i'], 'code': C('OWN-EDIT-RESOLVED'), 'host_name': h, 'host': ip})
    return ip, h


def _port(op):
    p = op.get('port')
    if not _int(p) or not 1 <= p <= 65535:
        _bad('port', 'port')
    return int(p)


def _key(op, k, need=True):
    v = op.get(k)
    if v in ('', None) and not need:
        return None
    if not ov_import.valid_key(v):
        _bad(k, 'psk' if k == 'psk' else 'key', 'OWN-EDIT-KEY-BAD')
    return v


def _name(op, k='name'):
    v = op.get(k)
    if v in ('', None):
        return None
    v = v.strip(' ') if isinstance(v, str) else v
    if not name_ok(v):
        _bad(k, 'name')
    return v


def _country(op):
    v = op.get('country')
    if v in ('', None):
        return ''
    v = v.lower() if isinstance(v, str) and v.isascii() else v
    if not country_ok(v):
        _bad('country', 'country')
    return v


def _wg_dup(m, pub, host, port, skip=None):
    """A removed record (del, a ghost until the daemon purges it) is no duplicate: the owner may bring the server back at once, exactly as
    the upload preview promises (ov_upload.items)."""
    for s in m.get('servers') or []:
        if s.get('id') != skip and s.get('del') is not True and s.get('pub') == pub and s.get('host') == host and s.get('port') == port:
            _bad('host', 'dup', 'OWN-EDIT-DUP', id=s['id'])


def _x509(x, op, e, host_name):
    """The certificate name check of a new host: as strict as the profile's other hosts (never a weaker one)."""
    v = op.get('x509')
    ref = next((s for s in ov_import.ov_hosts(e) if isinstance(s.get('x509'), str)), None)
    if v not in ('', None):
        if not isinstance(v, str) or not ov_ovpn.x509_ok(v):
            _bad('x509', 'x509')
        if op.get('origin') == 'file':
            return v, op.get('x509_type') if op.get('x509_type') in ov_ovpn.X509_TYPES else None
        return v, (ref or {}).get('x509_type')
    if ref is None:
        return None, None
    name = ov_import.host_place(ref)[0]
    if name is None or host_name is None or not ref['x509'].endswith(name):
        _bad('x509', 'x509')
    return ref['x509'][:len(ref['x509']) - len(name)] + host_name, ref.get('x509_type')


def op_edit(x, op):
    sid, proto, recs = _server(x, op)
    m = x['m']
    net = [k for k in ('host', 'port', 'pub', 'psk', 'transport', 'x509') if k in op]
    if net and sid in x['stand']:
        _bad(net[0], 'carrying', 'OWN-EDIT-REFUSED')
    if 'name' in op:
        n = _name(op)
        for s in recs:
            if n is None:
                s.pop('label', None)
            else:
                s['label'] = n
    if 'country' in op:
        _set_country(m, recs, _country(op))
        if proto == 'wg':
            for t in m.get('tunnels') or []:
                if t.get('countries') is not None and (sid in (t.get('servers') or []) or sid in (t.get('other') or [])):
                    partition(m, t)
    if not net:
        return 'OWN-STORE-SAVED', sid
    s = recs[0]
    old = ov_import.wg_key(s) if proto == 'wg' else ov_import.ov_key(s)
    host, hname = (s['host'], s.get('host_name')) if 'host' not in op else _addr(x, op['host'])
    port = s['port'] if 'port' not in op else _port(op)
    if proto == 'wg':
        if 'transport' in op or 'x509' in op:
            _bad('transport' if 'transport' in op else 'x509', 'form')
        pub = s['pub'] if 'pub' not in op else _key(op, 'pub')
        _wg_dup(m, pub, host, port, sid)
        if ('host' in op or 'pub' in op) and ov_import.wg_key({'pub': pub}) != old and s.get('origin') not in ('manual', 'file'):
            _tomb(m, 'wg', s)
        s.update(host=host, port=port, pub=pub)
        if 'psk' in op:
            k = _key(op, 'psk', False)
            if k is None:
                x['sec'].pop('psk:' + sid, None)
            else:
                x['sec']['psk:' + sid] = k
            s['psk'] = k is not None
        s['usable'] = True
        s.pop('code', None)
    else:
        if 'pub' in op or 'psk' in op:
            _bad('pub' if 'pub' in op else 'psk', 'form')
        tr = s.get('proto') if 'transport' not in op else op['transport']
        if tr not in ('udp', 'tcp'):
            _bad('transport', 'form')
        new = {'host': host, 'port': port, 'proto': tr}
        if any(h.get('id') != sid and ov_import.ov_key(h) == ov_import.ov_key(new)
               for e in ov_import.ov_entries(m) for h in ov_import.ov_hosts(e)):
            _bad('host', 'dup', 'OWN-EDIT-DUP', id=next(h['id'] for e in ov_import.ov_entries(m) for h in ov_import.ov_hosts(e)
                                                        if ov_import.ov_key(h) == ov_import.ov_key(new)))
        if ov_import.ov_key(new) != old and s.get('origin') not in ('manual', 'file'):
            _tomb(m, 'ovpn', s)
        for e in ov_import.ov_entries(m):
            for h in ov_import.ov_hosts(e):
                if h.get('id') == sid:
                    if 'x509' in op or ('host' in op and h.get('x509') is not None):
                        v, ty = _x509(x, op, e, hname)
                        h.pop('x509', None)
                        h.pop('x509_type', None)
                        if v is not None:
                            h['x509'] = v
                            if ty is not None:
                                h['x509_type'] = ty
                    h.update(new)
    if 'host' in op:
        for r in recs:
            r.pop('host_name', None)
            if hname is not None:
                r['host_name'] = hname
    return 'OWN-STORE-SAVED', sid


def _place(op):
    p = op.get('place')
    p = 'last' if p in ('', None) else p
    if p not in ('last', 'first'):
        _bad('place', 'form')
    return p


def _placed(m, proto, sid, place):
    o = _order(m, proto) if place == 'first' else ov_model.order_of(m, proto)
    ids = o.get('ids')
    if place == 'first':
        o['ids'] = [sid] + [i for i in proto_ids(m, proto) if i != sid]
    elif isinstance(ids, list) and ids and sid not in ids:
        ids.append(sid)


def _stash(x, op):
    """The parsed upload item an `add` refers to -> the op with the item's fields."""
    f = op.get('from')
    if f in ('', None):  # only a parsed file says these (a12-111: and a new OpenVPN profile - its CA / keys never come in a request)
        return {k: v for k, v in op.items() if k not in ('origin', 'x509_type', 'keepalive', 'newprof')}
    if not isinstance(f, dict):
        _bad('from', 'form')
    st = (x['ctx'].get('stash') or {}).get(f.get('token')) if isinstance(f.get('token'), str) else None
    items = st.get('items') if isinstance(st, dict) else None
    it = items.get(str(int(f['n']))) if isinstance(items, dict) and _int(f.get('n')) else None
    if not isinstance(it, dict):
        _bad('from', 'token')
    out = dict(it)
    for k in ('lines', 'place', 'ref', 'name', 'country', 'login', 'provider', 'plan'):  # a12-111: + the page's login / provider of a new account
        if k in op and not (k in ('name', 'country') and op[k] == ''):
            out[k] = op[k]
    out['origin'] = 'file'
    return out


def op_add(x, op):
    op = _stash(x, op)
    m = x['m']
    if op.get('proto') not in PROTOS:
        _bad('proto', 'form')
    lines = _list(op.get('lines'))
    if lines is None or len(set(lines)) != len(lines):
        _bad('lines', 'lines')
    place, name, country = _place(op), _name(op), _country(op)
    x['made'] = False
    sid = (_add_wg if op['proto'] == 'wg' else _add_ovpn)(x, op, lines, name, country)
    _placed(m, op['proto'], sid, place)
    if isinstance(op.get('ref'), str) and op['ref']:
        x['refs'][op['ref']] = sid
    return ('OWN-OVPN-ACCOUNT-NEW' if x['made'] else 'OWN-EDIT-ADDED'), sid


def _identity(x, op):
    """The account of a new WireGuard server: an existing identity, or a new one from its private key + tunnel address."""
    m, a = x['m'], op.get('account')
    if isinstance(a, str) and a:
        i = _by_id(m.get('identities'), a)
        if i is None:
            _bad('account', 'account', 'OWN-UNKNOWN-ID')
        return i['id']
    if not isinstance(a, dict):
        _bad('account', 'account')
    priv = a.get('private_key')
    if not ov_import.valid_key(priv):
        _bad('account', 'key', 'OWN-EDIT-KEY-BAD')
    if priv == op.get('pub'):
        _bad('account', 'key', 'OWN-EDIT-KEY-BAD')
    addrs = _list(a.get('address'))
    addrs = [ov_import.address(v) for v in addrs or []]
    if not addrs or any(v is None for v in addrs) or len(addrs) > 4:
        _bad('account', 'address')
    mtu = a.get('mtu')
    mtu = ov_import.DEFAULT_MTU if mtu in ('', None) else mtu
    if not _int(mtu) or not 1280 <= mtu <= 1500:
        _bad('account', 'form')
    for i in m.get('identities') or []:
        if x['sec'].get('key:%s' % i.get('id')) == priv:
            if list(i.get('address') or []) != addrs:
                _bad('account', 'address')
            return i['id']
    iid = ov_import.next_id(m, 'i')
    m.setdefault('identities', []).append({'id': iid, 'source': 'manual', 'address': addrs, 'mtu': int(mtu),
                                           'provider': ov_import.provider_of(op.get('name') if isinstance(op.get('name'), str) else None,
                                                                             op.get('host') if isinstance(op.get('host'), str) else None)})
    x['sec']['key:' + iid] = priv
    return iid


def _add_wg(x, op, lines, name, country):
    m = x['m']
    pub, psk = _key(op, 'pub'), _key(op, 'psk', False)
    host, hname = _addr(x, op.get('host'))
    port = _port(op)
    _wg_dup(m, pub, host, port)
    ts = []
    for tid in lines:
        t = _tunnel(m, tid)
        if t is None:
            _bad('lines', 'unknown', 'OWN-UNKNOWN-ID', id=tid)
        ts.append(t)
    if len(m.get('servers') or []) >= TOTAL_MAX:
        _bad('lines', 'limit', 'OWN-LIMIT')
    iid = _identity(x, op)
    sid = ov_import.next_id(m, 's')
    ka = op.get('keepalive')
    s = {'id': sid, 'source': 'manual', 'host': host, 'port': port, 'pub': pub, 'psk': psk is not None, 'identity': iid,
         'keepalive': int(ka) if _int(ka) and 1 <= ka <= 65535 else ov_import.DEFAULT_KEEPALIVE, 'usable': True,
         'provider': ov_import.provider_of(name, hname or host), 'origin': op.get('origin') if op.get('origin') == 'file' else 'manual'}
    if name is not None:
        s['label'] = name
    if hname is not None:
        s['host_name'] = hname
    if country:
        s['country'], s['country_by'] = country, 'user'
    else:
        c, city = ov_import.place(name, hname, None)
        if c is not None:
            s['country'] = c
        if city is not None:
            s['city'] = city
    if psk is not None:
        x['sec']['psk:' + sid] = psk
    m.setdefault('servers', []).append(s)
    for t in ts:
        home = t.get('countries') is None or s.get('country') in t['countries']
        lst = t['servers'] if home else t.setdefault('other', [])
        if len(lst) >= ov_import.MAX_SERVERS:
            _bad('lines', 'limit', 'OWN-LIMIT', id=t['id'])
        lst.append(sid)
    _untomb(m, ov_import.wg_key(s))
    return sid


def same_profile(m, sec, a, b):
    """May a host of OpenVPN profile `a` be used by profile `b` (the same options, CA and TLS key)?"""
    if a is b:
        return True
    if any(a.get(k) != b.get(k) for k in ov_import.OVPN_SAME):
        return False
    x, y = sec.get(a.get('secrets')), sec.get(b.get('secrets'))
    return isinstance(x, dict) and isinstance(y, dict) and x.get('ca') == y.get('ca') and x.get('tls') == y.get('tls')


def _numof(v, prefix):
    return int(v[len(prefix):]) if isinstance(v, str) and re.match(prefix + r'[0-9]{1,6}\Z', v) else 0


def _provider_op(op):
    """a12-111: the provider / plan the page chose for an account -> {'id', 'plan'?} | None ('' / absent / 'auto' = the detection)."""
    pid, plan = op.get('provider'), op.get('plan')
    if pid in ('', None, 'auto'):
        return None
    if pid not in ov_ovpn.PROVIDER_IDS or plan not in ('', None) and plan not in ov_ovpn.PLANS:
        _bad('provider', 'form')
    return dict({'id': pid}, **({'plan': plan} if plan in ov_ovpn.PLANS and pid == 'proton' else {}))


def _new_profile(x, op):
    """a12-111 (owner 30.11, BACKLOG-110 item 30): the OpenVPN profile of a .ovpn of a NEW provider / account (op 'newprof' from the
    stash) -> (entry, created?). The login: the file's own block, else the page's form (op 'login' {user, password}; any text, a Proton
    suffix like +b:0 too) - it goes ONLY into the secrets (ovpn:<id>), never into the model or an answer. An entry of the copy with the
    same options, CA, TLS key and login is the same account (reused, never a twin). The new entry is in no line: its hosts are its own
    list (shown, not walked until a line takes it)."""
    m, np = x['m'], op.get('newprof')
    opts = np.get('opts') if isinstance(np.get('opts'), dict) else None
    if opts is None or not isinstance(np.get('ca'), str):
        _bad('from', 'token')
    u, p = ov_ovprof.login_text(np['auth']) if isinstance(np.get('auth'), str) else (None, None)
    if u is None:
        lg = op.get('login')
        if not isinstance(lg, dict) or lg.get('user') in ('', None) or lg.get('password') in ('', None):
            _bad('login', 'login', 'OWN-OVPN-LOGIN-NEEDED')
        u, p = lg['user'], lg['password']
    if ov_ovpn.auth_reply(u, p)[1] is not None:
        _bad('login', 'login_bad', 'OWN-OVPN-LOGIN-NEEDED')
    tls = np.get('tls') if isinstance(np.get('tls'), str) else None
    for e in ov_import.ov_entries(m):
        s = x['sec'].get(e.get('secrets'))
        if isinstance(s, dict) and all(e.get(k) == opts.get(k) for k in ov_import.OVPN_SAME) and s.get('ca') == np['ca'] \
                and s.get('tls') == tls and s.get('user') == u and s.get('password') == p:
            return e, False
    ents = [e for e in m.get('openvpn') or [] if isinstance(e, dict)]
    n = 1 + max([_numof(e.get('id'), 'v') for e in ents] + [_numof(e.get('dev'), 'ovo') for e in ents] + [0])
    if n > 49:
        _bad('profile', 'limit', 'OWN-LIMIT')
    tid = 'v%d' % n
    prof = {k: opts.get(k) for k in ov_import.OVPN_SAME}
    prof['servers'] = []
    e = ov_ovprof.describe(prof, tid, 'ovo%d' % n, None, 'page')
    e['origin'] = 'file'
    auto = {'id': np['provider'] if np.get('provider') in ov_ovpn.PROVIDER_IDS else 'other'}
    if np.get('plan') in ov_ovpn.PLANS:
        auto['plan'] = np['plan']
    e['provider_auto'] = auto
    pv = _provider_op(op)
    if pv is not None:
        e['provider'] = pv
    m.setdefault('openvpn', []).append(e)
    x['sec']['ovpn:' + tid] = {'ca': np['ca'], 'tls': tls, 'user': u, 'password': p}
    return e, True


def _add_ovpn(x, op, lines, name, country):
    m = x['m']
    fresh = isinstance(op.get('newprof'), dict) and op.get('profile') in ('', None)
    if fresh:  # a12-111: a new provider / account from a .ovpn - its hosts are its own list, no line of another profile takes them
        e, x['made'] = _new_profile(x, op)
        lines = [tid for tid in lines if tid != e['id']]
    else:
        e = _entry(m, op.get('profile'))
    if e is None:
        _bad('profile', 'profile', 'OWN-UNKNOWN-ID')
    if op.get('transport') not in ('udp', 'tcp'):
        _bad('transport', 'form')
    host, hname = _addr(x, op.get('host'))
    new = {'host': host, 'port': _port(op), 'proto': op['transport']}
    for s in (s for e2 in ov_import.ov_entries(m) for s in ov_import.ov_hosts(e2)):
        if ov_import.ov_key(s) == ov_import.ov_key(new):
            _bad('host', 'dup', 'OWN-EDIT-DUP', id=s['id'])
    v, ty = _x509(x, op, e, hname)
    if v is not None:
        new['x509'] = v
        if ty is not None:
            new['x509_type'] = ty
    es = []
    for tid in lines:
        e2 = _entry(m, tid)
        if e2 is None:
            _bad('lines', 'unknown', 'OWN-UNKNOWN-ID', id=tid)
        if not same_profile(m, x['sec'], e, e2):
            _bad('lines', 'profile', 'OWN-EDIT-REFUSED', id=tid)
        if len(e2.get('servers') or []) >= ov_ovprof.MAX_SERVERS:
            _bad('lines', 'limit', 'OWN-LIMIT', id=tid)
        es.append(e2)
    if len(proto_ids(m, 'ovpn')) >= TOTAL_MAX:
        _bad('lines', 'limit', 'OWN-LIMIT')
    new['id'] = ov_import.next_id(m, 'h')
    new['origin'] = op.get('origin') if op.get('origin') == 'file' else 'manual'
    if name is not None:
        new['label'] = name
    if hname is not None:
        new['host_name'] = hname
    n2, c2 = ov_import.host_place(new)
    if n2 is not None:
        new['name'] = n2
    if country:
        new['country'], new['country_by'] = country, 'user'
    elif c2 is not None or ov_import.place(name, hname, None)[0] is not None:
        new['country'] = c2 if c2 is not None else ov_import.place(name, hname, None)[0]
    for e2 in es:
        e2['servers'].append(copy.deepcopy(new))
    if not es and fresh:
        if len(e['servers']) >= ov_ovprof.MAX_SERVERS:
            _bad('lines', 'limit', 'OWN-LIMIT', id=e['id'])
        e['servers'].append(new)
    elif not es:
        e['out'] = (e.get('out') if isinstance(e.get('out'), list) else []) + [new]
    _untomb(m, ov_import.ov_key(new))
    return new['id']


def op_provider(x, op):
    """a12-111 (owner 30.11, BACKLOG-110 item 28): the owner's provider / plan of an OpenVPN account {profile, provider: nordvpn | proton |
    mullvad | other | auto (= the detection again), plan: free | plus (Proton)} - the account's login pace and session limit follow it."""
    e = _entry(x['m'], op.get('profile'))
    if e is None:
        _bad('profile', 'unknown', 'OWN-UNKNOWN-ID')
    pv = _provider_op(op)
    if pv is None:
        e.pop('provider', None)
    else:
        e['provider'] = pv
    return 'OWN-OVPN-PROVIDER-SET', e['id']


def op_sessions(x, op):
    """a12-111 onesession (owner 01.12 ~12:40): the owner's simultaneous OpenVPN sessions of an account {profile, sessions: 1..20 | '' (the
    provider's / the module's default again)} - the executor's session plan follows it (VPN-OWN-584)."""
    e = _entry(x['m'], op.get('profile'))
    if e is None:
        _bad('profile', 'unknown', 'OWN-UNKNOWN-ID')
    v = op.get('sessions')
    if v in ('', None):
        e.pop('sessions_max', None)
    elif _int(v) and 1 <= v <= ov_ovpn.SESSIONS_MAX:
        e['sessions_max'] = int(v)
    else:
        _bad('sessions', 'form')
    return 'OWN-OVPN-PROVIDER-SET', e['id']  # the account's settings (VPN-OWN-584)


def op_members(x, op):
    t, e = _line_tunnel(x, op)
    ids = _list(op.get('servers'))
    if ids is None or len(set(ids)) != len(ids):
        _bad('servers', 'form')
    ids = [x['refs'].get(i, i) for i in ids]
    m = x['m']
    if t is not None:
        for i in ids:
            if _recs(m, i)[0] != 'wg':
                _bad('servers', 'unknown', 'OWN-UNKNOWN-ID', id=i)
        have = [i for k in ('servers', 'other', 'out') for i in (t.get(k) if isinstance(t.get(k), list) else [])]
        ghosts = [i for i in have if (_by_id(m['servers'], i) or {}).get('del') is True]
        keep = [i for i in have if i in ids] + [i for i in ids if i not in have]
        t['servers'] = keep
        t.pop('other', None)
        partition(m, t)
        if len(t['servers']) > ov_import.MAX_SERVERS or len(t.get('other') or []) > ov_import.MAX_SERVERS:
            _bad('servers', 'limit', 'OWN-LIMIT')
        _set(t, 'out', [i for i in have if i not in ids and i not in ghosts])
        return 'OWN-STORE-SAVED', t['id']
    pool = {}
    for e2 in [e] + [z for z in ov_import.ov_entries(m) if z is not e]:
        for s in ov_import.ov_hosts(e2):
            if s.get('del') is not True and s.get('id') not in pool:
                pool[s['id']] = (e2, s)
    for i in ids:
        if i not in pool:
            _bad('servers', 'unknown', 'OWN-UNKNOWN-ID', id=i)
        if not same_profile(m, x['sec'], pool[i][0], e):
            _bad('servers', 'profile', 'OWN-EDIT-REFUSED', id=i)
    if len(ids) > ov_ovprof.MAX_SERVERS:
        _bad('servers', 'limit', 'OWN-LIMIT')
    have = ov_import.ov_hosts(e)
    mine = [s['id'] for s in have]
    out = [s for s in have if s['id'] not in ids]  # (a host a process stands on leaves by the normal change: ov_ovprof.adopt)
    e['servers'] = [s for s in have if s['id'] in ids] + [copy.deepcopy(pool[i][1]) for i in ids if i not in mine] \
        + [s for s in out if s.get('del') is True]
    _set(e, 'out', [s for s in out if s.get('del') is not True])
    return 'OWN-STORE-SAVED', e['id']


def op_countries(x, op):
    t, e = _line_tunnel(x, op)
    v = op.get('countries')
    if v in ('', None):
        cs = None
    else:
        cs = _list(v)
        if not cs or not all(country_ok(c) for c in cs) or len(set(cs)) != len(cs):
            _bad('countries', 'country')
    if t is not None:
        t['countries'] = cs
        if cs is None:
            t.pop('countries')
        partition(x['m'], t)
        if len(t['servers']) > ov_import.MAX_SERVERS or len(t.get('other') or []) > ov_import.MAX_SERVERS:
            _bad('countries', 'limit', 'OWN-LIMIT')
        return 'OWN-STORE-SAVED', t['id']
    if cs is None:
        e.pop('countries', None)
    else:
        e['countries'] = cs
    return 'OWN-STORE-SAVED', e['id']


def op_fallback(x, op):
    c = _line(x, op, True)
    on = _bool(op, 'on')
    if (c.get('targets') or {}).get('set') in (x['ctx'].get('stable') or []):
        _bad('line', 'stable')
    v = op.get('countries')
    cs = None if v in ('', None) else _list(v) or []
    if cs is not None and (not cs or not all(country_ok(q) for q in cs) or len(set(cs)) != len(cs)):
        _bad('countries', 'country')
    c['fallback'] = {'on': on}
    for tid in c.get('members') or []:
        t = _tunnel(x['m'], tid)
        if t is not None:
            _set(t, 'fallback', list(cs or []))
    return 'OWN-STORE-SAVED', c['id']


def _carrier_country(x, c):
    """The country of the server that carries line `c` now (WireGuard: its active server; OpenVPN: the host its process stands on)."""
    t, e = _tunnel(x['m'], c.get('active')), _entry(x['m'], c.get('active'))
    if t is not None:
        return (_by_id(x['m'].get('servers'), t.get('active')) or {}).get('country')
    busy = x['ctx'].get('busy') if isinstance(x['ctx'].get('busy'), dict) else {}
    for h in busy.get(c.get('active')) or [] if e is not None else []:
        return (_by_id(e.get('servers'), h) or {}).get('country')
    return None


def op_hold(x, op):
    """a12-82 (owner 26.11 «Держать страну»): the hold of a line (the pair or a lane): on; country (absent = the country of the server that
    carries the line now - unknown: why 'country'); leave + after (minutes 1..HOLD_AFTER_MAX) = «after N minutes allow leaving per the
    list»; countries = the PAIR's leave order (null = any other country; a lane leaves by its fallback countries: why 'lane')."""
    c = _line(x, op)
    h = dict(c.get('hold')) if isinstance(c.get('hold'), dict) else {}
    h['on'] = _bool(op, 'on')
    if op.get('country') not in ('', None):
        if not country_ok(op['country']):
            _bad('country', 'country')
        h['country'] = op['country']
    elif h['on'] and not country_ok(h.get('country')):
        cc = _carrier_country(x, c)
        if not country_ok(cc):
            _bad('country', 'country')
        h['country'] = cc
    if 'leave' in op:
        h['leave'] = _bool(op, 'leave')
        if h['leave'] and c.get('role') == 'lane' and (c.get('targets') or {}).get('set') in (x['ctx'].get('stable') or []):
            _bad('leave', 'stable')  # «Стабильная» keeps its country (like the fallback)
    if 'after' in op:
        a = op['after']
        if not _int(a) or not 1 <= a <= ov_model.HOLD_AFTER_MAX:
            _bad('after', 'form')
        h['after'] = int(a)
    if 'countries' in op:
        if c.get('role') == 'lane':
            _bad('countries', 'lane')
        cs = _list(op['countries'])
        if cs is None or not all(country_ok(q) for q in cs) or len(set(cs)) != len(cs):
            _bad('countries', 'country')
        _set(h, 'to', cs)
    c['hold'] = h
    return 'OWN-STORE-SAVED', c['id']


def op_other_protocol(x, op):
    c = _line(x, op, True)
    c['other_protocol'] = _bool(op, 'on')
    return 'OWN-STORE-SAVED', c['id']


def op_lane(x, op):
    c = _line(x, op, True)
    if _bool(op, 'on'):
        c.pop('enabled', None)
    else:
        c['enabled'] = False
    return 'OWN-LANE-ONOFF', c['id']


def op_lane_remove(x, op):
    """a12-86 (owner: channels and lanes added and removed at run time): the lane leaves the copy - its traffic goes with the pair, exactly
    as a lane switched off (LANE_OFF 'pair'; with the mode on the daemon's next plan takes its rule, set and table away). Its tunnels stay
    in the copy (the owner's servers of them are kept; nothing runs them while no line names them). The tombstone own.removed
    {'key': 'lane:<set>', 'proto': 'lane', 'name', 'line', 'n'} keeps «Обновить из GL» from bringing it back (ov_import.lanes_new) and
    keeps its number from a later lane (chan_num); «Разрешить из GL» (op restore with the key) lifts it (VPN-OWN-321)."""
    c = _line(x, op, True)
    m = x['m']
    st = (c.get('targets') or {}).get('set')
    key = ov_import.lane_key(st)
    rm = m['own'].get('removed')
    rm = rm if isinstance(rm, list) else []
    if not any(isinstance(r, dict) and r.get('key') == key for r in rm):
        rec = {'key': key, 'proto': 'lane', 'line': c.get('id'), 'n': ov_import.chan_num(c)}
        n = c.get('label') or st
        if n:
            rec['name'] = n
        rm.append(rec)
    m['own']['removed'] = rm
    m['channels'] = [y for y in m.get('channels') or [] if y is not c]
    if lane_origin(c) == 'owner':  # a12-111: the list of a lane the owner created goes with it (the caller removes <set>.own)
        x['lists_gone'].append(st)
    return 'OWN-LANE-REMOVED', c.get('id')


def op_lane_order(x, op):
    ids = _list(op.get('lines'))
    lanes = [c['id'] for c in x['m'].get('channels') or [] if c.get('role') == 'lane']
    if not ids or sorted(ids) != sorted(lanes):
        _bad('lines', 'lines')
    by = {c['id']: c for c in x['m']['channels']}
    nxt = iter(ids)
    x['m']['channels'] = [by[next(nxt)] if c.get('role') == 'lane' else c for c in x['m']['channels']]
    return 'OWN-STORE-SAVED', 'lanes'


def op_lane_name(x, op):
    c = _line(x, op, True)
    n = _name(op)
    if n is None:
        c.pop('label', None)
    else:
        c['label'] = n
    return 'OWN-STORE-SAVED', c['id']


# ----------------------------------------------------------------------------------------------------------------------- a12-111
# The Proton lane test 30.11 (the internal design notes, BACKLOG-110 item 32): an account could never leave the copy (its
# private key stayed in secrets.json and secrets.prev.json for good) and the page could not create a lane (unsupported: lane_create).
def account_users(m, iid):
    """What stands on account (WireGuard identity) `iid` -> [ids]: its servers (a removed one too while a tunnel still stands on it) and
    the tunnels whose key it is now. A removed server nothing stands on is no user: it leaves the copy with the account."""
    act = [t.get('active') for t in m.get('tunnels') or []]
    out = [s['id'] for s in m.get('servers') or [] if isinstance(s, dict) and s.get('identity') == iid
           and (s.get('del') is not True or s.get('id') in act)]
    return out + [t['id'] for t in m.get('tunnels') or [] if t.get('identity') == iid and t['id'] not in out]


def op_account_remove(x, op):
    """«Удалить аккаунт» {account}: the account leaves the copy with its private key (secrets 'key:<id>'; the caller also takes the key out
    of secrets.prev.json - the answer's 'forget'). Only an account nothing uses: else refused VPN-OWN-661 with 'users' (servers /
    tunnels: the owner removes or moves them first). Its removed servers nothing stands on leave the copy with it now."""
    m = x['m']
    iid = op.get('account')
    if not isinstance(iid, str) or _by_id(m.get('identities'), iid) is None:
        _bad('account', 'unknown', 'OWN-UNKNOWN-ID')
    users = account_users(m, iid)
    if users:
        _bad('account', 'in_use', 'OWN-ACCOUNT-IN-USE', users=users)
    ghosts = [s['id'] for s in m.get('servers') or [] if isinstance(s, dict) and s.get('identity') == iid]
    if ghosts:
        m2, x['sec'], _g, _c = purge(m, x['sec'], None, ghosts)
        m.clear()
        m.update(m2)
    m['identities'] = [i for i in m.get('identities') or [] if i.get('id') != iid]
    x['sec'].pop('key:' + iid, None)
    x['forget'].append('key:' + iid)
    return 'OWN-ACCOUNT-REMOVED', iid


LANE_SET = 'own%d'  # the set of a lane the owner created (GL names its sets dst_net<id>: never the same name)


def lane_origin(c):
    """'owner' = a lane the owner created on the page (no GL rule behind it), else 'gl'."""
    return 'owner' if isinstance(c.get('targets'), dict) and c['targets'].get('origin') == 'owner' else 'gl'


def _lane_reserve(c, op):
    """a12-111 item 31 (spec 2.8 / G19, owner В2): the per-lane «use the reserve provider» flag (default OFF) - the same flag as
    ov_prov.set_lane_reserve / lane_reserve read (c['reserve'] True only; absent = off). The provider level uses it (ov_provctl.decide_lane_reserve)."""
    if op.get('reserve') in ('', None):
        return
    if _bool(op, 'reserve'):
        c['reserve'] = True
    else:
        c.pop('reserve', None)


def op_lane_reserve(x, op):
    """a12-111 item 31: the lane row «use the reserve provider» on / off."""
    c = _line(x, op, True)
    _lane_reserve(c, {'reserve': _bool(op, 'on')})
    return 'OWN-STORE-SAVED', c['id']


# a12-111 item 31 (blocker of -111: ov_prov.set_reserve had no caller - the owner could never choose a reserve provider)
def _account_of(m, acc):
    """An account of the page ('wg:<identity>' / 'ovpn:<entry>' = ov_ctl.account_of, or the bare identity / entry id) -> (provider name,
    account key) by ov_prov.providers; (None, None) when the copy has no such account."""
    for p in ov_prov.providers(m):
        for a in p['accounts']:
            if acc == a or acc == a.split(':', 1)[1]:
                return p['name'], a
    return None, None


def _account_runs(m, a):
    """Has account `a` ('wg:<identity>' | 'ovpn:<entry>') a server / host of its own the reserve could run on?"""
    kind, ref = a.split(':', 1)
    if kind == 'wg':
        return any(isinstance(s, dict) and s.get('identity') == ref and s.get('usable') is not False and s.get('enabled') is not False
                   and not s.get('del') for s in m.get('servers') or [])
    e = _entry(m, ref)
    return e is not None and any(h.get('del') is not True for h in ov_import.ov_hosts(e))


RESERVE_WHY = {'OWN-PROVIDER-SAME-ACCOUNT': 'same_account', 'OWN-PROVIDER-NO-RESERVE': 'no_servers'}


def op_provider_reserve(x, op):
    """a12-111 item 31: «Сделать резервным» / «Убрать резерв» {provider: nordvpn | proton | mullvad | other, or account: 'wg:<identity>' |
    'ovpn:<entry>' (or the bare id), on: true | false} -> ov_prov.set_reserve (the decision logic stays there and in ov_provctl). Refused:
    the primary provider / an account sharing its hosts VPN-OWN-576 (why same_account), a provider / account without a server or host of
    its own VPN-OWN-571 (why no_servers), no such provider / account OWN-UNKNOWN-ID, «off» for a provider that is not the reserve (why
    not_reserve). The model keeps only model['providers'] (role 'reserve'); the daemon attaches the reserve tier on its next tick, and the
    reserve released while it carries is the controller's VPN-OWN-570 (G22)."""
    m = x['m']
    on = _bool(op, 'on')
    pid, acc = op.get('provider'), op.get('account')
    field = 'provider'
    if acc not in ('', None):
        field = 'account'
        if not isinstance(acc, str):
            _bad('account', 'form')
        name, akey = _account_of(m, acc)
        if name is None:
            _bad('account', 'unknown', 'OWN-UNKNOWN-ID')
        if pid not in ('', None) and pid != name:
            _bad('provider', 'account')
    elif pid not in ('', None):
        name, akey = pid, None
        if not isinstance(pid, str) or pid not in [p['name'] for p in ov_prov.providers(m)]:
            _bad('provider', 'unknown', 'OWN-UNKNOWN-ID')
    else:
        if on:
            _bad('provider', 'form')
        name, akey = None, None
    cur = ov_prov.reserve_name(m)
    if not on:
        if name is not None and name != cur:
            _bad(field, 'not_reserve')
        m2, _k = ov_prov.set_reserve(m, None)
        if m2.get('providers'):
            m['providers'] = m2['providers']
        else:
            m.pop('providers', None)
        # a13-122 (found 04.12 on the MT6000): the reserve a provider move SAVED into the pair (c['reserve'] with its kept tunnel) stayed after the reserve
        # provider was removed - the controller kept the Proton tunnel up (ovw4, handshakes) and its key worked on two routers at once. Removing the
        # reserve provider clears that record (the daemon builds the reserve view again from model['providers'] each tick).
        c0 = _pair(m)
        if c0 is not None:
            c0.pop('reserve', None)
            c0.pop('tier2', None)
            m.pop('variants', None)
        return 'OWN-STORE-SAVED', cur
    if name == ov_prov.primary_name(m):
        _bad(field, 'same_account', 'OWN-PROVIDER-SAME-ACCOUNT')
    if akey is not None and not _account_runs(m, akey):
        _bad(field, 'no_servers', 'OWN-PROVIDER-NO-RESERVE')
    m2, key = ov_prov.set_reserve(m, name)
    if key in RESERVE_WHY:
        _bad(field, RESERVE_WHY[key], key)
    m['providers'] = m2['providers']
    if name != cur:  # Nano X2: another reserve provider than the order's 3rd variant - the owner's choice wins, the order's reserve tier goes
        c0 = _pair(m)
        if c0 is not None:
            c0.pop('reserve', None)
            c0.pop('tier2', None)
        m.pop('variants', None)
    return 'OWN-PROVIDER-PROFILE', name


def op_variant_first(x, op):
    """a13-119 (owner 03.12 «произвольный порядок вариантов»): {provider, proto: 'wg' | 'ovpn'} - the variant «provider + protocol» a provider
    STARTS with. The main provider: its pair member of that kind becomes the pair's primary (the same as op primary, found by the protocol);
    the reserve provider: model['providers'] entry 'proto' (the daemon attaches the reserve with that member first). The order inside a
    provider is free; the order BETWEEN providers is the main one first, then the reserve (the golden rule walks a provider through before
    the next one). Refused: another provider (not main, not reserve) why not_reserve; a protocol the provider has no member / server of
    why no_member / no_servers (VPN-OWN-571)."""
    m = x['m']
    name, proto = op.get('provider'), op.get('proto')
    if proto not in ('wg', 'ovpn'):
        _bad('proto', 'form')
    if not isinstance(name, str) or name not in [p['name'] for p in ov_prov.providers(m)]:
        _bad('provider', 'unknown', 'OWN-UNKNOWN-ID')
    if name == ov_prov.primary_name(m):
        c = _pair(m)
        if c is None:
            _bad('provider', 'unknown', 'OWN-UNKNOWN-ID')
        want = [tid for tid in c.get('members') or [] if (_tunnel(m, tid) is not None) == (proto == 'wg')]
        if not want:
            _bad('proto', 'no_member', 'OWN-UNKNOWN-ID')
        c['primary'] = want[0]
        return 'OWN-STORE-SAVED', c['id']
    if name != ov_prov.reserve_name(m):
        _bad('provider', 'not_reserve')
    wg, ov = ov_prov._usable(m, name)
    if not (wg if proto == 'wg' else ov):
        _bad('proto', 'no_servers', 'OWN-PROVIDER-NO-RESERVE')
    for p in m.get('providers') or []:
        if isinstance(p, dict) and p.get('name') == name and p.get('role') == 'reserve':
            p['proto'] = proto
    return 'OWN-PROVIDER-PROFILE', name


def op_variants(x, op):
    """a13-122 (owner 04.12 «порядок каналов задаю я»): {order: [{provider, proto: 'wg' | 'ovpn'}, ...]} 2..4 variants in the owner's order: the
    1st = the pair's main channel, the 2nd = its second channel (the bridge), the 3rd and 4th = the reserve tier; the walk inside a channel, the
    bridge and the way back are the controller's as before (ov_prov.apply_variants). Refused: not 2..4 {provider, proto} (form), an unknown
    provider (OWN-UNKNOWN-ID), a variant twice (duplicate), a provider without servers of that protocol (no_member, VPN-OWN-571). Never while
    the mode is on and the carrying channel would leave the pair... the daemon moves the LAN with its usual make-before-break (the pair's
    active stays when it is still a member)."""
    m = x['m']
    new, why = ov_prov.apply_variants(m, op.get('order'))
    if why is not None:
        if why == 'unknown':
            _bad('provider', 'unknown', 'OWN-UNKNOWN-ID')
        if why == 'no_member':
            _bad('order', 'no_member', 'OWN-PROVIDER-NO-RESERVE')
        _bad('order', why)
    for k in ('channels', 'tunnels', 'providers', 'variants'):
        if k in new:
            m[k] = new[k]
        else:
            m.pop(k, None)
    c = _pair(m)
    return 'OWN-STORE-SAVED', c['id'] if c is not None else None


def op_provider_prefer(x, op):
    """a13-120 (owner 04.12 «произвольный порядок / Proton основной, Nord резерв — постоянно»): {provider, on: true | false} - the RESERVE provider
    the module PREFERS: it takes the network from the main provider after provider_return_after s of steady answers and keeps it (the main provider
    is the way back when the preferred one dies; see ov_provctl._prefer_reserve). model['providers'] entry 'prefer'. Refused: a provider that is not
    the reserve (why not_reserve), an unknown one (OWN-UNKNOWN-ID), no boolean (form)."""
    m = x['m']
    name, on = op.get('provider'), _bool(op, 'on')
    if not isinstance(name, str) or name not in [p['name'] for p in ov_prov.providers(m)]:
        _bad('provider', 'unknown', 'OWN-UNKNOWN-ID')
    if name != ov_prov.reserve_name(m):
        _bad('provider', 'not_reserve')
    for p in m.get('providers') or []:
        if isinstance(p, dict) and p.get('name') == name and p.get('role') == 'reserve':
            if on:
                p['prefer'] = True
            else:
                p.pop('prefer', None)
    return 'OWN-PROVIDER-PROFILE', name


def _prov_hosts(m, a):
    """The servers (WireGuard) / hosts (OpenVPN) of account `a` the copy keeps (not removed)."""
    kind, ref = a.split(':', 1)
    if kind == 'wg':
        return len([s for s in m.get('servers') or [] if isinstance(s, dict) and s.get('identity') == ref and not s.get('del')])
    e = _entry(m, ref)
    return len([h for h in ov_import.ov_hosts(e) if h.get('del') is not True]) if e is not None else 0


def _prov_ovpn(m, accs):
    """a13-149: the OpenVPN servers of a provider = its different hosts: the pair and every line keep their own entry of the same list, the
    page counted them once per entry (192 for 48 servers)"""
    out = set()
    for a in accs:
        e = _entry(m, a['id'].split(':', 1)[1]) if a['kind'] == 'ovpn' else None
        out |= {str(h.get('host')) for h in (ov_import.ov_hosts(e) if e is not None else []) if h.get('del') is not True}
    return len(out)


def _pair(m):
    for c in m.get('channels') or []:
        if isinstance(c, dict) and c.get('role') == 'pair':
            return c
    return None


def server_now_phase(model, code, tid, stage=None):
    """review A02: what the answer of the RPC server_now really is. {'phase': 'COMMITTED' (a WireGuard server change is committed) | 'REQUESTED'
    (accepted, the daemon / the tick does it: an OpenVPN host change, a move onto the reserve provider) | 'REFUSED', 'accepted': bool, 'moves_lan':
    does the request carry the LAN onto that channel (a member of the pair / of the reserve)}. `done` of the RPC stays as it was (compat)."""
    m = model if isinstance(model, dict) else {}
    ovpn = any(isinstance(e, dict) and e.get('id') == tid for e in m.get('openvpn') or [])
    if code in (C('OWN-PROVIDER-FAILOVER'), C('OWN-OWNER-WALK')):  # a13-131: the owner walk goes on in the daemon
        phase = 'REQUESTED'
    elif code in (C('OWN-JOURNAL-COMMITTED'), C('OWN-SERVER-SAME')):
        phase = 'REQUESTED' if ovpn else 'COMMITTED'
    else:
        phase = 'REFUSED'
    pair = _pair(m)
    moves = bool(pair is not None and tid in (pair.get('members') or []))
    if not moves and phase != 'REFUSED' and not ovpn:
        try:
            r = (_pair(ov_prov.attach_reserve(m, 0, None)) or {}).get('reserve') or {}
        except Exception:  # noqa: BLE001 - a malformed model never breaks the answer
            r = {}
        moves = tid in (r.get('members') or [])
    # round 2 A02: the TWO stages the owner command went through - the server change of the channel and the move of the LAN onto it - so a half done
    # command is told as it is («сервер сменён, трафик не переведён»); the same server already chosen is a NOOP, not a refusal
    st = stage if isinstance(stage, dict) else {}
    out = {'phase': phase, 'accepted': phase != 'REFUSED', 'moves_lan': moves, 'lan_phase': st.get('lan') if isinstance(st.get('lan'), str) else 'NONE'}
    if isinstance(st.get('server'), str):
        out['server_phase'] = st['server']
        # Actual execution stages take precedence over membership inferred from the model.
        out['moves_lan'] = out['lan_phase'] in ('REQUESTED', 'COMMITTED', 'CARRIER')
    if code == C('OWN-SERVER-SAME') and out['lan_phase'] in ('NONE', 'CARRIER'):
        out['phase'] = 'NOOP'
    return out


def providers_view(model, facts=None):
    """a12-111 item 31 (the page block «Резервный провайдер» and the status): the providers of the copy and the reserve's state -> {
    'primary', 'reserve' (name | None), 'state': 'none' (не выбран) | 'empty' (chosen, nothing to run: VPN-OWN-571) | 'off' (the setting
    provider_failover is off) | 'ready' (chosen; the mode is off) | 'starting' (the mode on, the kept tunnel not answered yet) | 'kept'
    (kept up and answering, VPN-OWN-567) | 'down' (the kept tunnel does not answer, VPN-OWN-565) | 'carrying' (carries the LAN, VPN-OWN-560
    / as a bridge 562), 'code', 'bridge' (carrying as a bridge), 'for_s' (seconds on the reserve), 'members' / 'keep' ([tunnel ids]),
    'keep_kind' (['wg' | 'ovpn']), 'settings' (ov_prov.cfg_of), 'list': [{'name', 'title', 'role', 'accounts': [{'id', 'kind', 'servers'}],
    'wg', 'ovpn', 'ok' (may be chosen as the reserve), 'why', 'code'}]}. facts: mode, now, cfg (ov_ctl), prov (ctl.json 'prov' as the daemon
    wrote it), prov_cfg (the module settings). Pure; no secret."""
    f = facts if isinstance(facts, dict) else {}
    m = model if isinstance(model, dict) else {}
    pc = ov_prov.cfg_of(f.get('prov_cfg'))
    prim, res = ov_prov.primary_name(m), ov_prov.reserve_name(m)
    rows, res_ok = [], False
    # R3 A03: match server_now's actual paths, not the broader variant preference order.
    lan_ids = set((_pair(ov_model.effective(m)) or {}).get('members') or [])
    try:
        if ov_prov.reserve_name(m) is not None:
            reserve_ids = ((_pair(ov_prov.attach_reserve(m, pc['reserve_keep'], pc['reserve_plan'])) or {}).get('reserve') or {}).get('members') or []
            lan_ids |= {tid for tid in reserve_ids if _tunnel(m, tid) is not None}
    except Exception:  # noqa: BLE001 - a malformed model never breaks the view
        pass
    for p in ov_prov.providers(m):
        accs = [{'id': a, 'kind': a.split(':', 1)[0], 'servers': _prov_hosts(m, a)} for a in p['accounts']]
        key = 'OWN-PROVIDER-SAME-ACCOUNT' if p['role'] == 'primary' else ov_prov.set_reserve(m, p['name'])[1]
        ok = key == 'OWN-PROVIDER-PROFILE'
        if p['role'] == 'reserve':
            res_ok = ok
        go = {}  # review A03: the channel that runs the variant «provider + protocol» (the pair's channels first, never a lane's, never a mixed tunnel)
        for pk in ('wg', 'ovpn'):
            gt = ov_prov.variant_member(m, p['name'], pk, False)
            if gt:
                go[pk] = gt
        first = None  # a13-119: the protocol the provider starts with ('wg' | 'ovpn'; op variant_first)
        if p['role'] == 'primary':
            c0 = _pair(m)
            if c0 is not None and c0.get('primary') is not None:
                first = 'wg' if _tunnel(m, c0['primary']) is not None else 'ovpn'
        elif p['role'] == 'reserve':
            first = (ov_prov._roles(m).get(p['name']) or {}).get('proto')
            first = first if first in ('wg', 'ovpn') else ('wg' if any(a['kind'] == 'wg' for a in accs) else 'ovpn')
        rows.append({'name': p['name'], 'first': first, 'prefer': p['role'] == 'reserve' and (ov_prov._roles(m).get(p['name']) or {}).get('prefer') is True, 'title': ov_prov.TITLE.get(p['name']) or ov_prov.TITLE['other'], 'role': p['role'], 'accounts': accs,
                     'wg': sum(a['servers'] for a in accs if a['kind'] == 'wg'), 'ovpn': _prov_ovpn(m, accs),
                     'ok': ok, 'why': None if ok else ('primary' if p['role'] == 'primary' else RESERVE_WHY.get(key)),
                     'code': None if ok else C(key), **({'go': go, 'go_lan': {k: v in lan_ids for k, v in go.items()}} if go else {})})
    out = {'primary': prim, 'reserve': res, 'state': 'none', 'code': None, 'bridge': False, 'for_s': None, 'members': [], 'keep': [],
           'keep_kind': [], 'settings': pc, 'list': rows,
           'variants': [dict(v) for v in m.get('variants') or [] if isinstance(v, dict)]}  # a13-122: the owner's order of the variants ([] = the default)
    if res is None:
        return out
    ma = ov_prov.attach_reserve(m, pc['reserve_keep'], pc['reserve_plan'])  # a new reserve tunnel exists only in this view
    c = _pair(ma)
    r = c.get('reserve') if c is not None and isinstance(c.get('reserve'), dict) else {}
    pv = f.get('prov') if isinstance(f.get('prov'), dict) else {}
    keep = [t for t in pv.get('up') or [] if t in (r.get('members') or [])] if isinstance(pv.get('up'), list) else []
    out['members'] = list(r.get('members') or [])
    out['keep'] = keep or list(r.get('keep') or [])
    tids = {t.get('id') for t in ma.get('tunnels') or [] if isinstance(t, dict)}
    out['keep_kind'] = ['wg' if t in tids else 'ovpn' for t in out['keep']]
    if not (res_ok or res == prim) or not out['members']:  # Nano X3: res == prim = the order's 3rd variant is the main provider's (a valid reserve tier)
        out.update(state='empty', code=C('OWN-PROVIDER-NO-RESERVE'))
    elif pc['provider_failover'] != 1:
        out['state'] = 'off'
    elif f.get('mode') != 'on':
        out['state'] = 'ready'
    elif pv.get('on') == 'reserve':
        out.update(state='carrying', bridge=pv.get('mode') == 'bridge',
                   code=C('OWN-PROVIDER-BRIDGE' if pv.get('mode') == 'bridge' else 'OWN-PROVIDER-FAILOVER'))
        if _num(pv.get('since')) and _num(f.get('now')) and f['now'] >= pv['since']:
            out['for_s'] = _rnd(f['now'] - pv['since'])
    else:
        rst = pv.get('rst') if isinstance(pv.get('rst'), dict) else {}
        fails = rst.get('fails') if isinstance(rst.get('fails'), dict) else {}
        need = ov_ctl._cfg(f.get('cfg'))['fails_needed']
        dead = any(_num(fails.get(t)) and fails[t] >= need for t in out['keep'])
        if pv.get('rdown') is True or (dead and pv.get('ready') is not True):
            out.update(state='down', code=C('OWN-PROVIDER-RESERVE-DOWN'))
        elif pv.get('ready') is True:
            out.update(state='kept', code=C('OWN-PROVIDER-RESERVE-READY'))
        else:
            out['state'] = 'starting'
    return out


def _new_wg(x, op):
    """A new WireGuard tunnel of a created lane from the copy's WireGuard servers new_wg [ids / refs of this batch] -> tunnel id (ids
    and device above everything the copy has, like ov_import.lanes_new)."""
    m = x['m']
    ids = _list(op.get('new_wg'))
    if not ids or len(set(ids)) != len(ids):
        _bad('new_wg', 'form', 'OWN-LANE-CREATE-REFUSED')
    ids = [x['refs'].get(i, i) for i in ids]
    for i in ids:
        if _recs(m, i)[0] != 'wg':
            _bad('new_wg', 'unknown', 'OWN-UNKNOWN-ID', id=i)
    if len(ids) > ov_import.MAX_SERVERS:
        _bad('new_wg', 'limit', 'OWN-LIMIT')
    ts = [t for t in m.get('tunnels') or [] if isinstance(t, dict)]
    if len(ts) >= ov_import.MAX_TUNNELS:
        _bad('new_wg', 'tunnels', 'OWN-LIMIT')
    by = {s['id']: s for s in m.get('servers') or []}
    ok = [i for i in ids if by[i].get('usable') and ov_ovprof.on(by[i]) and ov_import.ipv4(by[i].get('host')) is not None]
    if not ok:
        _bad('new_wg', 'empty_line', 'OWN-EDIT-EMPTY-LINE')
    n = 1 + max([ov_import._numof(t.get('id'), 't') for t in ts] + [0])
    d = 1 + max([ov_import._numof(t.get('dev'), ov_import.DEV_PREFIX) for t in ts] + [0])
    t = {'id': 't%d' % n, 'dev': '%s%d' % (ov_import.DEV_PREFIX, d), 'kind': 'wg', 'identity': by[ok[0]].get('identity'), 'servers': ids,
         'active': ok[0], 'cost': 0}
    m.setdefault('tunnels', []).append(t)
    return t['id']


def op_lane_create(x, op):
    """«Создать полосу» {name, list (the sites: domains / IPv4 / CIDR as text or a list of lines), members [tunnel ids: at most one per
    protocol], new_wg [WireGuard server ids / refs: a new WireGuard tunnel for the lane, first member], place first | last (among the
    lanes), other_protocol, on, reserve (TODO hook, off only), ref}: a lane the owner made, without a GL rule (targets.origin 'owner',
    set own<N>; «Обновить из GL» never touches or reports it). Its number N (id c<N>, table, priority, mark) is above every channel and
    every removed lane (ov_import.chan_num); its list is checked like the lane address window (ov_lanes.check_list) and written by the
    caller as <conf>/lists/<set>.own (the answer's 'lists'). Refused VPN-OWN-663 (why: form | list_form | list_empty | size | proto |
    no_tunnel | reserve), OWN-LIMIT (channels / tunnels), OWN-UNKNOWN-ID; a lane without a switched-on server: VPN-OWN-180 (the edit's check)."""
    m = x['m']
    chans = m.setdefault('channels', [])
    name = _name(op)
    text = op.get('list')
    if isinstance(text, list) and all(isinstance(v, str) for v in text):
        text = '\n'.join(text)
    if not isinstance(text, str):
        _bad('list', 'form', 'OWN-LANE-CREATE-REFUSED')
    if len(text.encode('utf-8', 'surrogatepass')) > ov_lanes.LIST_TEXT_MAX:
        _bad('list', 'size', 'OWN-LANE-CREATE-REFUSED')
    r = ov_lanes.check_list(text)
    if r['bad_n']:
        _bad('list', 'list_form', 'OWN-LANE-CREATE-REFUSED', bad=r['bad'])
    if not r['items']:
        _bad('list', 'list_empty', 'OWN-LANE-CREATE-REFUSED')
    body = '\n'.join(r['items']) + '\n'
    if len(body) > ov_lanes.LIST_TEXT_MAX:
        _bad('list', 'size', 'OWN-LANE-CREATE-REFUSED')
    mem = _list(op.get('members'))
    if mem is None or len(set(mem)) != len(mem):
        _bad('members', 'form', 'OWN-LANE-CREATE-REFUSED')
    protos = []
    for tid in mem:
        if _tunnel(m, tid) is not None:
            protos.append('wg')
        elif _entry(m, tid) is not None:
            protos.append('ovpn')
        else:
            _bad('members', 'unknown', 'OWN-UNKNOWN-ID', id=tid)
    fresh = op.get('new_wg') not in ('', None)
    if fresh:
        protos.append('wg')
    if not protos:
        _bad('members', 'no_tunnel', 'OWN-LANE-CREATE-REFUSED')
    if len(set(protos)) != len(protos):
        _bad('new_wg' if fresh and protos.count('wg') > 1 else 'members', 'proto', 'OWN-LANE-CREATE-REFUSED')
    tomb = [r2 for r2 in ov_import.own_of(m).get('removed') or [] if isinstance(r2, dict) and r2.get('proto') == 'lane'] \
        if isinstance(ov_import.own_of(m).get('removed'), list) else []
    n = 1 + max([ov_import.chan_num(c) for c in chans] + [ov_import._int(r2.get('n')) for r2 in tomb] + [0])
    if len(chans) >= ov_import.MAX_CHANNELS or ov_import.LANE_PRIO_BASE + n >= ov_import.PAIR_PRIO:
        _bad('line', 'limit', 'OWN-LIMIT')
    place = _place(op)
    c = {'id': 'c%d' % n, 'role': 'lane', 'table': ov_import.TABLE_BASE + n, 'prio': ov_import.LANE_PRIO_BASE + n,
         'mark': '0x%08x' % (n << ov_import.MARK_SHIFT)}
    if op.get('other_protocol') not in ('', None):
        c['other_protocol'] = _bool(op, 'other_protocol')
    if op.get('on') not in ('', None) and not _bool(op, 'on'):
        c['enabled'] = False
    _lane_reserve(c, op)
    if fresh:
        mem = [_new_wg(x, op)] + mem
    st = LANE_SET % n
    c.update(targets={'set': st, 'gl_id': 'own:' + st, 'origin': 'owner'}, members=mem, active=mem[0])
    if name is not None:
        c['label'] = name
    lanes = [i for i, y in enumerate(chans) if y.get('role') == 'lane']
    if place == 'first' and lanes:
        chans.insert(lanes[0], c)
    else:
        chans.append(c)
    x['lists'][st] = '# lane-id: own:%s\n' % st + body
    if isinstance(op.get('ref'), str) and op['ref']:
        x['refs'][op['ref']] = c['id']
    return 'OWN-LANE-CREATED', c['id']


OPS = {'enable': op_enable, 'remove': op_remove, 'restore': op_restore, 'edit': op_edit, 'pin': op_pin, 'order': op_order, 'mode': op_mode,
       'primary': op_primary, 'add': op_add, 'members': op_members, 'countries': op_countries, 'fallback': op_fallback,
       'other_protocol': op_other_protocol, 'lane': op_lane, 'lane_order': op_lane_order, 'lane_name': op_lane_name, 'hold': op_hold,
       'lane_remove': op_lane_remove, 'account_remove': op_account_remove, 'lane_create': op_lane_create, 'provider': op_provider, 'sessions': op_sessions,
       'lane_reserve': op_lane_reserve, 'provider_reserve': op_provider_reserve, 'variant_first': op_variant_first,
       'provider_prefer': op_provider_prefer, 'variants': op_variants}  # a12-111 item 31; a13-119: variant_first
CUTS = ('enable', 'remove', 'members', 'countries', 'fallback', 'lane', 'edit', 'hold', 'lane_create')  # operations that can leave a line without servers


def names_of(ops):
    """The host names of an edit (add / edit operations), each once, in order."""
    out = []
    for op in ops if isinstance(ops, list) else []:
        h = op.get('host') if isinstance(op, dict) and op.get('op') in ('add', 'edit') else None
        h = h.strip(' ').lower() if isinstance(h, str) and len(h) <= 253 and h.isascii() else None
        if h is not None and ov_import.ipv4(h) is None and ov_import.valid_host(h) and not ov_import.POOL.match(h) and h not in out:
            out.append(h)
    return out


def standing(model, ctx):
    """The servers something stands on now: the active server of every tunnel in the state + the OpenVPN hosts of live processes."""
    if ctx.get('mode') != 'on':
        return []
    e = ov_model.effective(model)
    used = [x for c in e.get('channels') or [] for x in c.get('members') or []]
    busy = ctx.get('busy') if isinstance(ctx.get('busy'), dict) else {}
    return [t['active'] for t in e.get('tunnels') or [] if t['id'] in used] + [h for k in sorted(busy) for h in busy[k]]


def _members_leaving(eff, ctx, tid, gone):
    """a12-111: the servers that leave tunnel / OpenVPN entry `tid` after a members change (the mode on): the WireGuard tunnel's active
    server when the tunnel must leave it, the hosts a process of the entry stands on that may not be walked any more."""
    t = _tunnel(eff, tid)
    if t is not None:
        return [t['active']] if t['id'] in ov_model.leaving(eff) and t['active'] in gone else []
    busy = ctx.get('busy') if isinstance(ctx.get('busy'), dict) else {}
    return [h for h in busy.get(tid) or [] if h in gone]


def edit(model, secrets, ops, ctx=None):
    ctx = ctx if isinstance(ctx, dict) else {}
    ops = clean(ops)
    ans = {'ok': False, 'why': None, 'errors': [], 'results': [], 'notes': [], 'leaving': []}
    if not isinstance(ops, list) or not 1 <= len(ops) <= OPS_MAX:
        ans['why'] = 'form'
        return ans
    m = ov_import.upgrade(model)
    x = {'m': m, 'sec': dict(secrets) if isinstance(secrets, dict) else {}, 'ctx': ctx, 'refs': {}, 'notes': ans['notes'], 'i': 0,
         'forget': [], 'lists': {}, 'lists_gone': []}
    stand = standing(model, ctx)
    x['stand'] = stand
    foreign = ctx.get('foreign') if isinstance(ctx.get('foreign'), dict) else {}

    def may_foreign(c):
        on = ov_model.lane_fallback(c).get('on')
        n = (c.get('targets') or {}).get('set')
        return (on if isinstance(on, bool) else foreign.get(n) is not False) and n not in (ctx.get('stable') or [])
    was = {c['id']: ov_model.lane_on(c) and line_empty(m, c, may_foreign(c)) for c in m.get('channels') or []}
    was_hold = {c['id']: hold_empty(m, c) for c in m.get('channels') or []}
    last = None
    for i, op in enumerate(ops):
        x['i'] = i
        fn = OPS.get(op.get('op')) if isinstance(op, dict) and isinstance(op.get('op'), str) else None
        if fn is None:
            ans['errors'].append({'i': i, 'field': 'op', 'code': C('OWN-EDIT-REFUSED'), 'why': 'op'})
            continue
        if op['op'] in CUTS:
            last = i
        try:
            key, rid = fn(x, op)
            ans['results'].append({'i': i, 'code': C(key), 'id': rid})
        except Refused as e:
            ans['errors'].append(dict(e.err, i=i))
    for c in m.get('channels') or [] if not ans['errors'] else []:
        if ov_model.lane_on(c) and not was.get(c['id']) and line_empty(m, c, may_foreign(c)):
            ans['errors'].append({'i': last if last is not None else len(ops) - 1, 'field': 'line', 'code': C('OWN-EDIT-EMPTY-LINE'),
                                  'why': 'empty_line', 'line': c['id']})
        elif ov_model.lane_on(c) and not was_hold.get(c['id']) and hold_empty(m, c):
            # a12-82: a line that holds its country would keep no switched-on server of it (it would stand on a switched-off one)
            ans['errors'].append({'i': last if last is not None else len(ops) - 1, 'field': 'line', 'code': C('OWN-EDIT-EMPTY-LINE'),
                                  'why': 'hold', 'line': c['id'], 'country': ov_model.hold_of(c)['country']})
    if ans['errors']:
        ans.update(why='ops', results=[], notes=[])
        return ans
    materialize(m)
    m['own']['edits'] = True
    used0 = [q for c in ov_model.effective(model).get('channels') or [] for q in c.get('members') or []]
    for t in m.get('tunnels') or []:  # a tunnel nothing runs through now: simply the next server
        if (ctx.get('mode') != 'on' or t['id'] not in used0) and ov_model.must_leave(m, t):
            _settle(m, t)
    sec = x['sec']
    if ctx.get('mode') != 'on':
        m, sec, _gone, _ch = purge(m, sec, [])
    eff = ov_model.effective(m)
    gone = [t['active'] for t in eff.get('tunnels') or [] if t['id'] in ov_model.leaving(eff)] if ctx.get('mode') == 'on' else []
    if ctx.get('mode') == 'on':
        busy = ctx.get('busy') if isinstance(ctx.get('busy'), dict) else {}
        for e in ov_import.ov_entries(m):
            for h in busy.get(e['id']) or []:
                s = _by_id(e.get('servers'), h)
                if s is None or not ov_ovprof.host_ok(e, s):
                    gone.append(h)
    ans['leaving'] = sorted(set(gone))
    for r in ans['results']:
        if ops[r['i']]['op'] in ('enable', 'remove') and r['id'] in gone:
            r['code'] = C('OWN-EDIT-LEAVING')
        elif ops[r['i']]['op'] == 'members' and ctx.get('mode') == 'on':
            # a12-111 (Proton lane test 30.11, finding 4): a server that leaves the walk through the members of its tunnel is named like a
            # switched-off / removed one - VPN-OWN-179 (a note per server: the result's id is the tunnel)
            for sid in _members_leaving(eff, ctx, r['id'], gone):
                ans['notes'].append({'i': r['i'], 'code': C('OWN-EDIT-LEAVING'), 'server': sid, 'tunnel': r['id']})
    for k in ('forget', 'lists', 'lists_gone'):  # a12-111: only when there is some (the answer of every older batch is as it was)
        if x[k]:
            ans[k] = x[k]
    ans.update(ok=True, model=m, secrets=sec)
    return ans


# ----------------------------------------------------------------------------------------------------------------------- the read answer
def hold_line(c, st, now):
    """a12-82: «Держать страну» of a line for the page: the setting + the state of the wait (ov_ctl.hold_track) - state 'off' | 'hold'
    (holding, all well) | 'wait' (VPN-OWN-194: no live server of the country, the traffic waits) | 'out' (VPN-OWN-195: let leave per the
    list) | 'away' (the carrier stands outside the country: on its way home by the normal change); waited / left = seconds."""
    h = c.get('hold') if isinstance(c.get('hold'), dict) else {}
    on = ov_model.hold_of(c)
    hs = st.get('hold') if isinstance(st.get('hold'), dict) else {}
    r = hs.get(c['id']) if isinstance(hs.get(c['id']), dict) else {}
    r = r if on is not None and r.get('cc') == on['country'] else {}
    state = 'off' if on is None else 'out' if _num(r.get('out')) else 'wait' if _num(r.get('since')) else         'away' if _num(r.get('away')) else 'hold'
    a = h.get('after')
    out = {'on': on is not None, 'country': h.get('country') if country_ok(h.get('country')) else None, 'leave': h.get('leave') is True,
           'after': int(a) if _int(a) and 1 <= a <= ov_model.HOLD_AFTER_MAX else ov_model.HOLD_AFTER,
           'to': [q for q in h['to'] if country_ok(q)] if isinstance(h.get('to'), list) and c.get('role') != 'lane' else None,
           'state': state, 'code': C('OWN-HOLD-WAIT') if state == 'wait' else C('OWN-HOLD-LEFT') if state == 'out' else None,
           'waited': None, 'left': None}
    if state == 'wait':
        w = now - r['since'] - (r.get('pz') or 0) - (now - r['wd'] if _num(r.get('wd')) else 0)
        out['waited'] = max(0, _rnd(w))
        if on['leave']:
            out['left'] = max(0, _rnd(on['after'] * 60 - w))
    return out


def _walk_wg(model, st, t, now, cfg, lane, foreign):
    """The candidates of a WireGuard tunnel in the order the controller would take them now (its own functions)."""
    if lane:
        skip = ov_ctl._skip(st, now, cfg)
        out = []
        avoid = [h for h in (ov_ctl._host(model, o['id']) for o in model['tunnels'] if o['id'] != t['id']) if h]
        for _ in range(64):
            sel = ov_ctl._lane_select(model, st, t['id'], now, cfg, dict(skip, **{i: now + 1 for i in out}), avoid, foreign)
            if sel.get('code') != C('OWN-SERVER-CHANGE'):
                return out
            out.append(sel['to'])
        return out
    s = dict(st, failed_at={k: dict(v) for k, v in (st.get('failed_at') or {}).items()})
    avoid = [h for h in (ov_ctl._host(model, o['id']) for o in model['tunnels'] if o['id'] != t['id']) if h]
    skip, out = ov_ctl._skip(s, now), []
    for _ in range(64):
        to, _f, _l = ov_ctl.walk_pick(model, s, t['id'], now, cfg, skip, avoid, True, True)
        if to is None:
            return out
        out.append(to)
        ov_ctl._mark_failed(s, t['id'], to, now)
    return out


def view(model, facts):
    """facts: {'mode', 'now', 'ctl' (the pruned controller state), 'cfg', 'ovpn' (<ram>/ovpn.json), 'lanes' (App.lanes_cfg), 'ping'
    {id: [ms, t]}, 'login' [ids of OpenVPN entries with a saved login]} -> the read answer (no secrets, no keys)."""
    m = ov_import.upgrade(model)
    now, st, ov = facts['now'], facts['ctl'], facts.get('ovpn') if isinstance(facts.get('ovpn'), dict) else {}
    cfg = ov_ctl._cfg(facts.get('cfg'))
    lcfg = facts.get('lanes') if isinstance(facts.get('lanes'), dict) else {}
    running = facts.get('mode') == 'on'
    eff = ov_model.effective(m)
    members_eff = {c['id']: list(c.get('members') or []) for c in eff.get('channels') or []}
    need = cfg['fails_needed']
    carr, resv, state, cur = {}, {}, {}, {}

    def stand_of(tid):
        """-> (server id | None, alive?) the tunnel stands on now."""
        t = _tunnel(m, tid)
        if t is not None:
            return t['active'], int(st['fails'].get(tid) or 0) < need
        e, o = _entry(m, tid), ov.get(tid) if isinstance(ov.get(tid), dict) else {}
        n = o.get('now')
        if e is None or not o.get('dev') or not isinstance(n, list) or len(n) != 3:
            return None, False
        h = next((s for s in ov_import.ov_hosts(e) if [s.get('host'), s.get('port'), s.get('proto')] == n), None)
        return (h['id'] if h else None), o.get('verdict') == 'alive'
    for c in m.get('channels') or []:
        for tid in c.get('members') or []:
            sid, alive = stand_of(tid) if running and tid in members_eff.get(c['id'], []) else (None, False)
            cur[(c['id'], tid)] = sid
            if sid is None:
                continue
            (carr if c.get('active') == tid else resv).setdefault(sid, []).append(c['id'])
            if not alive:
                state[sid] = 'dead'
    ping = facts.get('ping') if isinstance(facts.get('ping'), dict) else {}
    # a12-112 loss: facts 'loss' = the result table {ip: [loss %, rtt ms | -1, t]} (ov_lossd.read), 'loss_bad' = the setting
    ltab = facts.get('loss') if isinstance(facts.get('loss'), dict) else {}
    lbad = facts.get('loss_bad') if _num(facts.get('loss_bad')) else ov_loss.SETTINGS['loss_bad']
    lstale = facts.get('loss_stale') if _num(facts.get('loss_stale')) else ov_loss.STALE_S  # a12-113: max(2700, 3 * loss_every)
    rank = st.get('rank') if isinstance(st.get('rank'), dict) else {}
    held = {}
    for tid, o in ov.items():
        for h, u in (o.get('held') or {}).items() if isinstance(o, dict) and isinstance(o.get('held'), dict) else []:
            if _num(u) and u > now:
                held[h] = max(held.get(h, 0), u)
    order = {}
    for proto in PROTOS:
        o = ov_model.order_of(m, proto)
        order[proto] = {'mode': ov_model.order_mode(m, proto, cfg['server_order']), 'mode_own': o.get('mode') in MODES,
                        'pin': o.get('pin') if isinstance(o.get('pin'), str) else None, 'ids': proto_ids(m, proto)}
    lines, in_line = [], {}
    n_lane = 0
    for c in m.get('channels') or []:
        lane = c.get('role') == 'lane'
        name = (c.get('targets') or {}).get('set') if lane else None
        x = lcfg.get(name) if isinstance(lcfg.get(name), dict) else {}
        foreign = x.get('other_country') is True
        ms, fbc = [], None
        for tid in c.get('members') or []:
            t, e = _tunnel(m, tid), _entry(m, tid)
            live = tid in members_eff.get(c['id'], [])
            if t is not None:
                servers = [i for i in t.get('servers') or [] if (_by_id(m['servers'], i) or {}).get('del') is not True]
                other = [i for i in t.get('other') or [] if (_by_id(m['servers'], i) or {}).get('del') is not True]
                walk = _walk_wg(eff, st, t, now, cfg, lane, foreign) if live else []
                recs = [_by_id(m['servers'], i) for i in servers]
                ons = [s['id'] for s in recs if ov_ovprof.on(s) and s.get('usable')]
                fbc = t.get('fallback') if isinstance(t.get('fallback'), list) and t.get('fallback') else fbc
                cs = t.get('countries')
                alive = len([i for i in ons if i in carr or i in resv or ov_ctl.warm_state(st, i, now, cfg) == 'live'])
            elif e is not None:
                hs = [s for s in e.get('servers') or [] if s.get('del') is not True]
                cset = e.get('countries') if isinstance(e.get('countries'), list) and e.get('countries') else None
                servers = [s['id'] for s in hs if cset is None or s.get('country') in cset]
                other = [s['id'] for s in hs if s['id'] not in servers]
                o = ov.get(tid) if isinstance(ov.get(tid), dict) else {}
                idx = next((i for i, s in enumerate(e.get('servers') or []) if s.get('id') == cur.get((c['id'], tid))), None)
                cand = ov_ovprof.candidates(e, idx, {'soft': o.get('soft')} if isinstance(o.get('soft'), dict) else {}, now)
                walk = [e['servers'][i]['id'] for i in cand if e['servers'][i].get('host') not in held] if live else []
                ons = [s['id'] for s in hs if ov_ovprof.host_ok(e, s)]
                cs = cset
                alive = len([i for i in ons if i in carr or i in resv])
            else:
                continue
            recs_all = servers + other
            for i in recs_all:
                in_line.setdefault(i, []).append({'line': c['id'], 'tunnel': tid, 'other': i in other})
            ms.append({'tunnel': tid, 'proto': 'wg' if t is not None else 'ovpn', 'dev': (t or e).get('dev'),
                       'server': cur.get((c['id'], tid)) if running else (t['active'] if t is not None else None),
                       'countries': cs, 'servers': servers, 'other': other, 'walk': walk, 'enabled_n': len(ons), 'alive_n': alive,
                       'dormant': not live and ov_model.lane_on(c)})
        if lane:
            n_lane += 1
        lines.append({'line': c['id'], 'role': c.get('role'), 'set': name, 'name': c.get('label') or name,
                      'enabled': ov_model.lane_on(c), 'order': n_lane if lane else 0, 'active': c.get('active'),
                      'primary': c.get('primary') if not lane else None, 'end': 'block', 'off': ov_model.LANE_OFF,
                      'fallback': {'on': foreign, 'countries': fbc, 'locked': x.get('character') == 'stable'} if lane else None,
                      'other_protocol': x.get('other_protocol') is True if lane else None,
                      'reserve': c.get('reserve') is True if lane else None,  # a12-111 item 31: «use the reserve provider»
                      'character': x.get('character') if lane else None, 'members': ms, 'hold': hold_line(c, st, now)})
    rows = []
    going = ov_model.leaving(eff)
    hosts = {}
    for e in ov_import.ov_entries(m):
        for s in ov_import.ov_hosts(e):
            if s.get('id') not in hosts:
                hosts[s['id']] = [s, []]
            hosts[s['id']][1].append(e['id'])
    for proto in PROTOS:
        n = 0
        all_ids = order[proto]['ids'] + [i for i in carr if i not in order[proto]['ids']] + [i for i in resv if i not in order[proto]['ids']]
        for sid in all_ids:
            s = _by_id(m.get('servers'), sid) if proto == 'wg' else (hosts.get(sid) or [None])[0]
            if s is None or any(r['id'] == sid for r in rows):
                continue
            own = ov_ovprof.on(s)
            stands = sid in carr or sid in resv
            usable = proto == 'ovpn' or s.get('usable') is True or s.get('del') is True
            lns = []
            for q in in_line.get(sid, []):
                why = 'off' if not own else 'unusable' if not usable else 'country' if q['other'] else None
                lns.append({'line': q['line'], 'tunnel': q['tunnel'], 'walk': why is None, 'why': why})
            if own and usable and lns:
                n += 1
            paused = st['blocked'].get(sid) if proto == 'wg' else held.get(s.get('host'))
            paused = paused - now if _num(paused) and paused > now else None
            wm = ov_ctl.warm_state(st, sid, now, cfg) if proto == 'wg' else None
            w = st.get('warm') or {}
            at = [v for v in ((w.get('ok') or {}).get(sid), (w.get('fail') or {}).get(sid)) if _num(v)]
            lamp = state.get(sid) if stands and state.get(sid) else 'carrier' if sid in carr else 'reserve' if sid in resv else \
                'off' if not own else 'pause' if paused is not None else 'alive' if wm == 'live' else 'dead' if wm == 'dead' else 'unknown'
            leave = None
            if stands:
                if s.get('del') is True:
                    leave = 'remove'
                elif not own or (proto == 'wg' and any(t.get('active') == sid and t['id'] in going for t in m.get('tunnels') or [])) or (
                        proto == 'ovpn' and any(cur.get((c['id'], e['id'])) == sid and not any(
                            s2.get('id') == sid and ov_ovprof.host_ok(e, s2) for s2 in e.get('servers') or [])
                            for c in m.get('channels') or [] for e in ov_import.ov_entries(m) if e['id'] in (c.get('members') or []))):
                    leave = 'off'
            rk = rank.get(sid) if isinstance(rank.get(sid), list) else None
            pg = ping.get(sid) if isinstance(ping.get(sid), list) and len(ping.get(sid)) == 2 else None
            row = ov_loss.view_row(ltab, s.get('host'), now, lbad, lstale)  # a12-112 loss: loss_pct, loss_rtt_ms, loss_ago, loss_old, loss_bad
            rows.append({**row, 'id': sid, 'proto': proto, 'name': s.get('label') or s.get('name'), 'host': s.get('host'),
                         'host_name': s.get('host_name'), 'port': s.get('port'), 'transport': 'udp' if proto == 'wg' else s.get('proto'),
                         'country': s.get('country'), 'country_by': 'user' if s.get('country_by') == 'user' else
                         'gl' if s.get('country') is not None else None,
                         'account': s.get('identity') if proto == 'wg' else None, 'profiles': hosts[sid][1] if proto == 'ovpn' else None,
                         'psk': s.get('psk') is True if proto == 'wg' else None,
                         'origin': s.get('origin') if s.get('origin') in ('manual', 'file', 'autopool') else 'gl', 'enabled': own,  # a12-111 nordpool: + autopool
                         'pin': order[proto]['pin'] == sid, 'usable': usable, 'code': s.get('code') if proto == 'wg' and not usable else None,
                         'leaving': leave, 'state': lamp, 'pause_left': _rnd(paused) if paused is not None else None,
                         'checked_ago': max(0, _rnd(now - max(at))) if at else None, 'n': n if own and usable and lns else None,
                         'lines': lns, 'carries': carr.get(sid), 'reserves': resv.get(sid),
                         'answers': rk[0] if rk else None, 'failures': rk[1] if rk else None, 'first_answer_s': rk[2] if rk and rk[0] else None,
                         'ping_ms': pg[0] if pg else None, 'ping_ago': max(0, _rnd(now - pg[1])) if pg else None})
    login = facts.get('login') if isinstance(facts.get('login'), list) else []
    acct = facts.get('ovpn_acct') if isinstance(facts.get('ovpn_acct'), dict) else {}  # a12-111 onesession: {profile: account id}
    nd = facts.get('ovpn_need') if isinstance(facts.get('ovpn_need'), dict) else {}

    def need_of(tid):
        x = nd.get(tid)
        if not isinstance(x, dict) or not _int(x.get('need')) or not _int(x.get('allowed')):
            return None
        return {'need': int(x['need']), 'allowed': int(x['allowed']),
                'wait': [c for c in (x.get('wait') or []) if isinstance(c, str)] if isinstance(x.get('wait'), list) else []}

    def sess_open(e):
        """The OpenVPN sessions its account holds now (every profile of the same login with a process)."""
        a = acct.get(e['id'])
        return len([e2 for e2 in ov_import.ov_entries(m) if (acct.get(e2['id']) == a if a is not None else e2['id'] == e['id'])
                    and isinstance(ov.get(e2['id']), dict) and ov[e2['id']].get('dev')])
    own = ov_import.own_of(m)
    return {'api': 1, 'rev': ov_import.own_rev(m), 'mode': facts.get('mode'), 'clock': math.floor(now * 10 + 0.5) / 10.0,
            'limits': {'servers_per_wg': ov_import.MAX_SERVERS, 'servers_per_ovpn': ov_ovprof.MAX_SERVERS, 'servers_total': TOTAL_MAX,
                       'ops': OPS_MAX, 'name': NAME_MAX, 'upload_bytes': UPLOAD_MAX, 'text_bytes': TEXT_MAX, 'zip_files': ZIP_FILES,
                       'zip_unpacked': ZIP_UNPACKED},
            'order': order,
            'accounts': [{'id': i['id'], 'provider': i.get('provider'), 'address': i.get('address'),
                          'servers': len([s for s in m.get('servers') or [] if s.get('identity') == i['id'] and s.get('del') is not True])}
                         for i in m.get('identities') or []],
            'profiles': [{'id': e['id'], 'dev': e.get('dev'), 'servers': len([s for s in ov_import.ov_hosts(e) if s.get('del') is not True]),
                          'login': e['id'] in login, 'x509': any(isinstance(s.get('x509'), str) for s in ov_import.ov_hosts(e)),
                          'origin': 'file' if e.get('origin') == 'file' else 'gl',  # a12-111: an account made on the page
                          'provider': ov_ovpn.provider_view(e, facts.get('ovpn_cfg'), (facts.get('ovpn_ca') or {}).get(e['id'])),  # a12-111
                          'sessions_open': sess_open(e),  # a12-111 onesession: «сессий OpenVPN: n из m»
                          'sessions_need': need_of(e['id'])}  # a12-111 onesession: «нужно N, разрешено M» (None = not known)
                         for e in ov_import.ov_entries(m)],
            'servers': rows, 'lines': lines,
            'removed': [{k: r.get(k) for k in ('key', 'proto', 'name', 'host', 'port')} for r in own.get('removed') or []],
            'last_edit': own.get('last') if isinstance(own.get('last'), dict) else None,
            'providers': providers_view(m, facts),  # a12-111 item 31: the block «Резервный провайдер» (op provider_reserve)
            'unsupported': ['devices', 'dns_rework']}  # a12-111: lane_create is an operation now
