# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module: decisions on the model (pure). Lua twin: lua/ov_model.lua.

select_server(model, tunnel_id, facts) -> {'code', 'tunnel', 'from', 'to', 'identity_change'}
    The next server of ONE tunnel (each tunnel has its own list and its own blocks - lessons W2/W4; lanes change servers
    too, not only the pair). facts: {'now': monotonic seconds (CLOCK_BOOTTIME, never the wall clock - lesson 1.3),
    'blocked': {server_id: until_monotonic}, 'avoid_hosts': [hosts dead on a neighbour tunnel now], 'target': server_id
    (optional, an explicit choice)}.
    Order «host -> port» (lesson 6): other hosts first in list order, then other ports of the active host. Only usable servers
    inside the tunnel's allowed countries (import already filtered the list; checked again here).
apply_server(model, tunnel_id, server_id) -> new model (the input is never changed).
switch_member(model, channel_id, tunnel_id) -> (new model, code): the channel moves to another member tunnel.
desired(model, only, opts) -> the desired kernel state: links, peers (one active peer per tunnel), routes (per channel table: the
    active member's device + a blackhole), rules, owned devices (for the kill switch, from the CONFIGURATION, not from the
    devices that are up now - lesson W3/W3b; and the same set in every state, also with `only`, lesson B-DIAG 21.11:
    owned = every tunnel of the model).
    Ф2: rule `iif br-lan lookup main suppress_prefixlength 0` (priority 5200, before every pair/lane rule - wish N4: a LAN
    packet to a local subnet (guest net, the WAN-side modem net, static routes) follows main and never enters a tunnel;
    only the default route of main is suppressed, so the internet still finds our tables). opts (user settings):
    'local': LAN-side devices the kill switch lets the LAN reach directly (default none); 'dns': the port of the module DNS
    instance LAN DNS is redirected to (None = no redirect); 'conntrack': delete the old NAT address conntrack entries after
    a pair switch (owner decision 21.11 #10, default on); Ф3 'lane_dns': set names of the lanes the lane resolver answers;
    a12-97 S-01 'wan': the WAN devices (wan_devs) - dropped from 'local' and 'direct'."""
import copy
import re

import ov_codes
import ov_health
import ov_import
import ov_lanes
import ov_ovprof

KEEPALIVE_PROOF = 25  # = ov_plan.KEEPALIVE_PROOF (stage A, T1)


def C(key):
    return ov_codes.code(key)


def _by_id(items, i):
    for x in items:
        if x.get('id') == i:
            return x
    return None


# a12-81 (owner 25.11, the page «Servers and lines»): the owner's order, pin and switches - and the ONE place that says where the traffic
# of a lane the owner switched off goes: 'pair' = the lane leaves the state (no mark, no rule: the pair carries it), 'block' = its rule
# stays with the blackhole only. The fields are described in ov_import (OWN_V).
LANE_OFF = 'pair'


def order_of(model, proto):
    o = ov_import.own_of(model).get('order')
    x = o.get(proto) if isinstance(o, dict) else None
    return x if isinstance(x, dict) else {}


def order_mode(model, proto, default):
    """'fastest' | 'list' of a protocol: the owner's choice, else the common setting (server_order)."""
    m = order_of(model, proto).get('mode')
    return m if m in ('fastest', 'list') else default


def pin_of(model, proto):
    p = order_of(model, proto).get('pin')
    return p if isinstance(p, str) else None


def member_live(model, c, tid):
    """Has the member a server the owner left on (a WireGuard tunnel: of its list, for a lane the other-country list too; an OpenVPN
    entry: a host)? A member that is neither (a record the module does not know) is left as it is."""
    if ov_import.own_of(model).get('edits') is not True:  # a copy the owner never edited: every member as it is
        return True
    t = _by_id(model.get('tunnels', []), tid)
    if t is not None:
        ids = list(t.get('servers') or []) + (list(t.get('other') or []) if c.get('role') == 'lane' else [])
        return any(ov_ovprof.on(_by_id(model['servers'], i)) for i in ids)
    e = next((x for x in ov_import.ov_entries(model) if x.get('id') == tid), None)
    return e is None or any(ov_ovprof.host_ok(e, s) for s in e.get('servers') or [])


def lane_on(c):
    return not (c.get('role') == 'lane' and c.get('enabled') is False)


def effective(model):
    """The model the controller and the kernel plan work with: without the lanes the owner switched off (LANE_OFF) and without the
    members that have no switched-on server left (the active one stays until the channel moved). A copy the owner never edited = the
    same object."""
    chans, changed = [], False
    for c in model.get('channels', []):
        if not lane_on(c):
            changed = True
            if LANE_OFF == 'pair':
                continue
            chans.append(dict(c, members=[], active=''))  # 'block': its rule and marks stay, its table keeps only the blackhole
            continue
        live = [m for m in c.get('members') or [] if m == c.get('active') or member_live(model, c, m)]
        if live != list(c.get('members') or []):
            changed = True
            c = dict(c, members=live)
        chans.append(c)
    return dict(model, channels=chans) if changed else model


def lane_fallback(c):
    f = c.get('fallback')
    return f if isinstance(f, dict) else {}


HOLD_AFTER = 30  # a12-82: minutes - the default of «after N minutes allow leaving per the list»
HOLD_AFTER_MAX = 1440
NO_COUNTRY = '--'  # a12-82: the countries of an OpenVPN member that may take no host (an empty list would mean «any»)


def hold_of(c):
    """a12-82 (owner 26.11 «Держать страну»): the hold of a channel -> {'country', 'leave', 'after' (minutes), 'to' (list | None)} or
    None (off, or no valid country: the behaviour as before)."""
    h = c.get('hold') if isinstance(c, dict) else None
    if not isinstance(h, dict) or h.get('on') is not True or not isinstance(h.get('country'), str) \
            or ov_import.COUNTRY.match(h['country']) is None:
        return None
    a = h.get('after')
    a = int(a) if isinstance(a, (int, float)) and not isinstance(a, bool) and a == int(a) and 1 <= a <= HOLD_AFTER_MAX else HOLD_AFTER
    to = [x for x in h['to'] if isinstance(x, str)] if isinstance(h.get('to'), list) else None
    return {'country': h['country'], 'leave': h.get('leave') is True, 'after': a, 'to': to}


def leave_order(model, c):
    """a12-82: the countries a held channel may leave to after its wait, in order ([] = any other country): a lane - its fallback
    countries («страны отказа по порядку», the 'fallback' of its WireGuard members, the same notion as before), the pair - hold 'to'."""
    h = hold_of(c)
    if h is None:
        return []
    src = h['to'] or []
    if c.get('role') == 'lane':
        src = []
        for tid in c.get('members') or []:
            t = _by_id(model.get('tunnels', []), tid)
            if t is not None and isinstance(t.get('fallback'), list) and t['fallback']:
                src = t['fallback']
                break
    out = []
    for x in src:
        if isinstance(x, str) and x != h['country'] and x not in out:
            out.append(x)
    return out


def _srv_ok(s):
    return s is not None and s.get('usable') is True and ov_ovprof.on(s) and ov_import.ipv4(s.get('host')) is not None


def _hold_governs(chans, specs):
    """a12-82 (Nano n82hold X1, owner choice in HOLD-COUNTRY-82): {member id: (channel id, (allow, anyc, away))} - the hold that filters
    each member. A member the PAIR uses follows the pair's hold (no entry when the pair does not hold: a lane's hold never narrows a tunnel
    the pair uses); a member only lanes use follows their holds - two holds on one member = the intersection (never a foreign country:
    nothing in common = no server)."""
    pair = set()
    for c in chans:
        if c.get('role') == 'pair':
            pair.update(c.get('members') or [])
    out = {}
    for c in chans:
        sp = specs.get(c['id'])
        if sp is None:
            continue
        for mid in c.get('members') or []:
            if mid in pair and c.get('role') != 'pair':
                continue
            if mid not in out:
                out[mid] = (c['id'], sp)
            elif c.get('role') == 'pair':
                out[mid] = (c['id'], sp)
            elif out[mid][0] not in [x['id'] for x in chans if x.get('role') == 'pair']:
                a, b = out[mid][1], sp
                if a[1]:
                    allow, anyc = list(b[0]), b[1]
                elif b[1]:
                    allow, anyc = list(a[0]), False
                else:
                    allow, anyc = [x for x in a[0] if x in b[0]], False
                out[mid] = (out[mid][0], (allow, anyc, a[2] and b[2]))
    return out


def hold_view(model, out=None, cur=None):
    """a12-82 (owner 26.11 «Держать страну»): THE ONE FILTER of the candidates of every channel that holds its country -> the model the
    controller decides on and the OpenVPN executor walks (the input is never changed; no channel holds = the same object). The kernel
    plan keeps the full model. out = {channel id: k} the channels the controller let leave (ov_ctl.hold_out: the wait lasted N minutes
    and the owner allows leaving): the first k countries of the leave order are allowed (one more each time those are exhausted too -
    the order of the list holds for the bridge and the member moves as well; True = all of them); cur = {OpenVPN member id: the country of the host its process stands on now ('' = unknown)}.
    The allowed countries A = [held] (+ the leave order after the wait; an empty order = any country). A WireGuard member walks only its
    servers in A (after the wait also its other-country ones, in the order of A), an OpenVPN member only its hosts in A (and in its own
    countries); a member without one switched-on server in A leaves the channel (the active one stays); a server without a country is
    never in A. 'hold_out' = the members that stand outside A now: never a switch target nor a bridge (ov_ctl._held_out)."""
    o = out if isinstance(out, dict) else {}
    cu = cur if isinstance(cur, dict) else {}
    chans = model.get('channels', [])
    if not any(hold_of(c) is not None for c in chans):
        return model
    tunnels = [dict(t) for t in model.get('tunnels', [])]
    ents = [dict(e) if isinstance(e, dict) else e for e in model.get('openvpn') or []]
    m = dict(model, tunnels=tunnels)
    if isinstance(model.get('openvpn'), list):
        m['openvpn'] = ents
    srv = {s['id']: s for s in model.get('servers', [])}
    specs = {}  # channel id -> (allow, anyc, away) of a channel that holds
    for c in chans:
        h = hold_of(c)
        if h is None:
            continue
        k = o.get(c['id'])
        away = k is True or (isinstance(k, int) and not isinstance(k, bool) and k >= 1)
        lo = leave_order(model, c) if away else []
        specs[c['id']] = ([h['country']] + (lo if k is True else lo[:k]), away and not lo, away)
    gov = _hold_governs(chans, specs)

    def inside_of(sp, cc):
        return isinstance(cc, str) and (sp[1] or cc in sp[0])
    for mid, (cid, sp) in gov.items():  # each shared tunnel / OpenVPN member is filtered ONCE, by the hold that governs it
        allow, anyc, away = sp
        t = _by_id(tunnels, mid)
        e = next((x for x in ents if isinstance(x, dict) and x.get('id') == mid and x.get('kind') == 'ovpn'), None)
        if t is not None:
            ids = list(t.get('servers') or []) + (list(t.get('other') or []) if away else [])
            keep = [x for x in ids if srv.get(x) is not None and inside_of(sp, srv[x].get('country'))]
            keep = sorted(keep, key=lambda x: (allow.index(srv[x].get('country')) if srv[x].get('country') in allow else len(allow),
                                               keep.index(x)))
            t['servers'] = keep
            t.pop('other', None)
            if anyc:
                t.pop('countries', None)
            else:
                t['countries'] = list(allow)
            t['hold'] = cid
            t['hold_order'] = list(allow)
        elif e is not None:
            own = e.get('countries') if isinstance(e.get('countries'), list) and e.get('countries') else None
            if not anyc:
                cs = [x for x in allow if own is None or x in own]
                e['countries'] = cs if cs else [NO_COUNTRY]
            e['hold'] = cid
    new = []
    for c in chans:
        sp = specs.get(c['id'])
        if sp is None:
            new.append(c)
            continue
        members, outs = [], []
        for mid in c.get('members') or []:
            t = _by_id(tunnels, mid)
            e = next((x for x in ents if isinstance(x, dict) and x.get('id') == mid and x.get('kind') == 'ovpn'), None)
            if t is not None:
                live = any(_srv_ok(srv.get(x)) for x in t.get('servers') or [])
                a = srv.get(t.get('active'))
                standing = a is None or not inside_of(sp, a.get('country'))
            elif e is not None:
                live = any(ov_ovprof.host_ok(e, x) for x in e.get('servers') or [] if isinstance(x, dict))
                standing = mid in cu and not inside_of(sp, cu[mid])
            else:
                members.append(mid)
                continue
            if live or mid == c.get('active'):
                members.append(mid)
                if standing:  # outside THIS channel's countries: never its switch target nor its bridge (ov_ctl._held_out)
                    outs.append(mid)
        new.append(dict(c, members=members, hold_out=outs))
    m['channels'] = new
    return m


def must_leave(model, t):
    """a12-81: the owner's edit made the active server of WireGuard tunnel `t` no server of it any more (off, removed, out of the line,
    out of its countries): the normal server change takes it off."""
    s = _by_id(model.get('servers', []), t.get('active'))
    if s is None:
        return False
    if not ov_ovprof.on(s):
        return True
    if t.get('hold') is not None:  # a12-82: the held country (hold_view): a server outside it leaves by the normal change
        return s['id'] not in (t.get('servers') or [])
    if ov_import.own_of(model).get('edits') is not True:
        return False
    if s['id'] in (t.get('servers') or []):
        return t.get('countries') is not None and s.get('country') not in t['countries']
    if s['id'] in (t.get('other') or []):
        fb = t.get('fallback') if isinstance(t.get('fallback'), list) and t['fallback'] else None  # nanohigh H39: [] = any (= Lua, select_server)
        return not any(c.get('role') == 'lane' and t['id'] in (c.get('members') or []) and lane_fallback(c).get('on') is not False
                       for c in model.get('channels', [])) or (fb is not None and s.get('country') not in fb)
    return True


def leaving(model):
    """-> [WireGuard tunnel ids whose active server must leave] of the channels of the (effective) model."""
    used = [m for c in model.get('channels', []) for m in c.get('members') or []]
    return [t['id'] for t in model.get('tunnels', []) if t['id'] in used and must_leave(model, t)]


def select_server(model, tunnel_id, facts=None):
    facts = facts if isinstance(facts, dict) else {}
    t = _by_id(model.get('tunnels', []), tunnel_id)
    if t is None:
        return {'code': C('OWN-UNKNOWN-ID'), 'tunnel': tunnel_id}
    now = facts.get('now') if isinstance(facts.get('now'), (int, float)) else 0
    blocked = facts.get('blocked') if isinstance(facts.get('blocked'), dict) else {}
    avoid = facts.get('avoid_hosts') if isinstance(facts.get('avoid_hosts'), list) else []
    active = _by_id(model['servers'], t['active'])
    out = {'tunnel': tunnel_id, 'from': t['active']}

    other = t.get('other') if isinstance(t.get('other'), list) else []
    fb = t.get('fallback')  # a12-81: which other countries and in which order (absent = any, the list order)
    if isinstance(fb, list) and fb:
        by = {s['id']: s.get('country') for s in model['servers']}
        other = [x for c in fb for x in other if by.get(x) == c]

    def allowed(s, foreign=False):
        if s is None or not s.get('usable') or not ov_ovprof.on(s):
            return False
        if ov_import.ipv4(s.get('host')) is None:  # stage A (T8): only an IPv4 literal ever reaches `wg set`
            return False
        if not foreign and t.get('countries') is not None and s.get('country') not in t['countries']:
            return False
        if s.get('host') in avoid:  # a host that is dead on a neighbour tunnel now (lesson A-DIAG 21.11)
            return False
        until = blocked.get(s['id'])
        return not (isinstance(until, (int, float)) and until > now)

    target = facts.get('target')
    if target is not None:
        if target == t['active']:
            out['code'] = C('OWN-SERVER-SAME')
            return out
        foreign = target not in t['servers']
        if foreign and (target not in other or not facts.get('other_country')):
            out['code'] = C('OWN-UNKNOWN-ID')
            return out
        s = _by_id(model['servers'], target)
        if not allowed(s, foreign):
            out['code'] = C('OWN-SERVER-EXHAUSTED')
            return out
        pick = s
        if foreign:
            out['other_country'] = True
    else:
        def rank(ids, foreign):
            other_host, same_host = [], []
            for sid in ids:
                if sid == t['active']:
                    continue
                s = _by_id(model['servers'], sid)
                if not allowed(s, foreign):
                    continue
                (same_host if active is not None and s['host'] == active['host'] else other_host).append(s)
            out_ = other_host + same_host
            pin = pin_of(model, 'wg')  # a12-81: the server the owner pinned first
            return [x for x in out_ if x['id'] == pin] + [x for x in out_ if x['id'] != pin]
        # Ф3: the own country first; another country only when the caller allows it (a lane of character normal/fast)
        ranked = rank(t['servers'], False)
        if not ranked and facts.get('other_country') and other:
            ranked = rank(other, True)
            if ranked:
                out['other_country'] = True
        if not ranked:
            out['code'] = C('OWN-SERVER-EXHAUSTED')
            return out
        pick = ranked[0]
    out['to'] = pick['id']
    out['identity_change'] = active is None or pick['identity'] != active['identity']
    out['code'] = C('OWN-SERVER-CHANGE')
    return out


def any_country(model):
    """a13-149: a WireGuard tunnel without a list of countries takes servers of ANY country. ov_prov wrote an EMPTY list for the tunnel of a
    reserve provider (alpha13-111 .. -148): «no country allowed» for every reader - the reserve never went from a dead server to its next
    one. The owner's op cannot set an empty list (ov_servers.op_countries), so an empty one is no list. Changes and returns the model."""
    for t in model.get('tunnels') or []:
        if isinstance(t, dict) and 'countries' in t and t['countries'] in (None, [], {}):
            t.pop('countries')
    return model


def ranked(model, tunnel_id, facts=None):
    """a12-72e FIX (stage V 24.11, the walk stopped early): every candidate server of ONE tunnel in the order select_server takes
    them (its own country only, other hosts first, then other ports of the active host; blocked / avoided / unusable / not an IPv4
    literal left out; never the active one) -> [server id]. facts as select_server plus 'after': a server id - the list order starts
    AFTER it and wraps (the product setting «по списку GL», server_order 'list': the walk goes on after the server that failed)."""
    facts = facts if isinstance(facts, dict) else {}
    t = _by_id(model.get('tunnels', []), tunnel_id)
    if t is None:
        return []
    now = facts.get('now') if isinstance(facts.get('now'), (int, float)) else 0
    blocked = facts.get('blocked') if isinstance(facts.get('blocked'), dict) else {}
    avoid = facts.get('avoid_hosts') if isinstance(facts.get('avoid_hosts'), list) else []
    active = _by_id(model['servers'], t['active'])
    ids = list(t['servers'])
    after = facts.get('after')
    if after in ids:
        i = ids.index(after)
        ids = ids[i + 1:] + ids[:i + 1]
    other_host, same_host = [], []
    for sid in ids:
        if sid == t['active']:
            continue
        s = _by_id(model['servers'], sid)
        if s is None or not s.get('usable') or not ov_ovprof.on(s) or ov_import.ipv4(s.get('host')) is None:
            continue
        if t.get('countries') is not None and s.get('country') not in t['countries']:
            continue
        if s.get('host') in avoid:
            continue
        until = blocked.get(sid)
        if isinstance(until, (int, float)) and until > now:
            continue
        (same_host if active is not None and s['host'] == active['host'] else other_host).append(sid)
    return other_host + same_host


def apply_server(model, tunnel_id, server_id):
    m = copy.deepcopy(model)
    t = _by_id(m['tunnels'], tunnel_id)
    s = _by_id(m['servers'], server_id)
    if t is None or s is None or (server_id not in t['servers'] and server_id not in (t.get('other') or [])):
        return m
    t['active'] = server_id
    t['identity'] = s['identity']
    return m


def switch_member(model, channel_id, tunnel_id):
    m = copy.deepcopy(model)
    c = _by_id(m.get('channels', []), channel_id)
    if c is None:
        return m, C('OWN-UNKNOWN-ID')
    if tunnel_id not in c['members']:
        return m, C('OWN-NOT-MEMBER')
    if c['active'] == tunnel_id:
        return m, C('OWN-PLAN-NOOP')
    c['active'] = tunnel_id
    return m, C('OWN-CHANNEL-SWITCH')


def switch_tier(model, channel_id, tunnel_id):
    """a12-111 item 31 (G10/G12/G15): the provider move of the pair - the LAN route to a member of the OTHER tier (the reserve's members
    c['reserve']['members'] or the pair's own members): one route replace, c['on'] = the tier now carrying. A plain switch_member never
    crosses the tiers (protection against an accidental move); this is the only way. -> (model, code)."""
    m = copy.deepcopy(model)
    c = _by_id(m.get('channels', []), channel_id)
    if c is None or c.get('role') not in ('pair', 'lane'):
        return m, C('OWN-UNKNOWN-ID')
    r = c.get('reserve') if isinstance(c.get('reserve'), dict) else {}
    if c['role'] == 'lane':  # a12-111 (b): a lane with its reserve flag goes through the PAIR's reserve tunnel (never a tunnel of its own)
        pr = next((x for x in m['channels'] if x.get('role') == 'pair'), {})
        r = pr.get('reserve') if c.get('reserve') is True and isinstance(pr.get('reserve'), dict) else {}
    if tunnel_id in (r.get('members') or []):
        tier = 'reserve'
    elif tunnel_id in c['members']:
        tier = 'primary'
    else:
        return m, C('OWN-NOT-MEMBER')
    if c['active'] == tunnel_id:
        return m, C('OWN-PLAN-NOOP')
    c['active'] = tunnel_id
    if tier == 'reserve':
        c['on'] = 'reserve'
    else:
        c.pop('on', None)
    return m, C('OWN-PROVIDER-FAILOVER') if tier == 'reserve' else C('OWN-PROVIDER-RETURN')


def reserve_up(c):
    """a12-111: the reserve members kept up (c['reserve']['up'] set by the daemon from the provider state, else its 'keep')."""
    r = c.get('reserve') if isinstance(c, dict) and isinstance(c.get('reserve'), dict) else {}
    mem = r.get('members') or []
    up = [x for x in (r.get('up') if isinstance(r.get('up'), list) else r.get('keep') or []) if x in mem]
    # critic -111 H1: with an explicit kept-up set (prov.up after 568) the carrier is NOT added back - the reserve's dead WireGuard
    # carrier stays down while its OpenVPN logs in (Proton Free: one connection); its table keeps the blackhole meanwhile
    if c.get('active') in mem and c['active'] not in up and not isinstance(r.get('up'), list):
        up.append(c['active'])
    return up


def others_async(model, tunnel_id):
    """Stage A (kernel finding, lane-budget-per-tunnel): an action plan of ONE tunnel (pair switch, server change) is
    built from the whole desired state, so it also re-creates any other tunnel whose kernel peer differs (a lane tunnel
    repaired meanwhile, a dead lane server). Such a plan never waits for those tunnels' handshakes: their waits are
    asynchronous (the controller judges them by the next probes). -> the devices of every tunnel except tunnel_id."""
    return [t['dev'] for t in model.get('tunnels', []) if t['id'] != tunnel_id]


def lane_devs(model):
    """-73 indep (stage V -72e Н4: a silent saved LANE server made the whole enable roll back, VPN-OWN-024): the devices of the
    tunnels that carry no pair (members of lanes only). The enable / boot never waits for their handshakes: a silent lane server is
    the lane's own walk (the controller judges it by the next probes and moves the lane to its next server - the golden rule); only
    the pair (and its protocol move) decides a rollback."""
    pair = {m for c in model.get('channels', []) if c.get('role') == 'pair' for m in c.get('members') or []}
    return [t['dev'] for t in model.get('tunnels', []) if t['id'] not in pair]


LOCAL_DEV = re.compile(r'[A-Za-z0-9_.-]{1,15}\Z')
# a12-97 S-01 (lab sec-leaks sl-misconfig-wan): the uci / netifd interfaces of GL on the WAN side (cable, repeater, second WAN, USB
# tethering, the modem) - their devices are never a LAN-side device (local) nor a network left «direct»
WAN_IFACE = re.compile(r'(wan|wwan|secondwan|tethering|modem)')


def _wan_ok(x):
    return isinstance(x, str) and LOCAL_DEV.match(x) is not None and x not in (ov_import.LAN, 'lo') \
        and not x.startswith((ov_import.DEV_PREFIX, 'ovo'))  # never our own WireGuard / OpenVPN devices


def wan_devs(routes, dump, sections):
    """a12-97 S-01: the WAN devices of the router -> sorted list. routes = `ip -j -4 route show default` (table main) parsed: every
    default route device that is not ours; dump = `ubus call network.interface dump` parsed: l3_device + device of every WAN-side
    interface (WAN_IFACE, up or down); sections = `uci -q show network` (ov_uci.parse_show), read only when the dump is not there (S19,
    before netifd): option device / ifname of every WAN-side interface section. Never br-lan, lo or our own devices."""
    out = set()
    for r in routes if isinstance(routes, list) else []:
        if isinstance(r, dict) and r.get('dst') == 'default' and _wan_ok(r.get('dev')):
            out.add(r['dev'])
    ifs = dump.get('interface') if isinstance(dump, dict) else None
    for i in ifs if isinstance(ifs, list) else []:
        if isinstance(i, dict) and isinstance(i.get('interface'), str) and WAN_IFACE.match(i['interface']):
            out.update(x for x in (i.get('l3_device'), i.get('device')) if _wan_ok(x))
    for s in sections if isinstance(sections, list) else []:
        if isinstance(s, dict) and s.get('.type') == 'interface' and isinstance(s.get('.name'), str) and WAN_IFACE.match(s['.name']):
            for k in ('device', 'ifname'):
                v = s.get(k)
                for w in (v if isinstance(v, list) else [v]):
                    out.update(x for x in (w.split() if isinstance(w, str) else []) if _wan_ok(x))
    return sorted(out)


def wan_skipped(local, direct, wan):
    """a12-97 S-01: the WAN devices the owner put into local_ifaces / direct_ifaces (desired drops them) -> sorted [[setting, dev]]."""
    wan = [x for x in wan if isinstance(x, str)] if isinstance(wan, list) else []
    out = set()
    for key, v in (('direct', direct), ('local', local)):
        for x in v if isinstance(v, list) else []:
            if _wan_ok(x) and x in wan:
                out.add((key, x))
    return [list(x) for x in sorted(out)]


NET_MODES = ('vpn', 'direct', 'block')  # a12-107: the owner's choice per LAN-side network (setting net_mode {device: mode})
NET_SELF_PROTO = ('wgserver', 'wireguard')  # a12-107: an interface of these protocols has the interface name as its kernel device


def _words(v):
    out = []
    for w in (v if isinstance(v, list) else [v]):
        if isinstance(w, str):
            out.extend(w.split())
    return out


def lan_nets(net_sections, fw_sections, wan=None):
    """a12-107 (stand -106, 29.11: the owner's phone on GL's guest Wi-Fi had no internet in «Own VPN» - only br-lan was routed into the
    tunnels, every other network was blocked): every LAN-side network GL has -> [{'name', 'dev', 'zone', 'off'}], br-lan first, then by
    device. A network is LAN-side when its firewall zone has an enabled forwarding to the WAN zone (the zone named wan or holding a WAN-side
    interface: WAN_IFACE) - lan, guest, iot, the clients of the router's VPN server, any other zone GL lets out. The device: option device
    (not an alias @x), the old bridge syntax (type bridge -> br-<name>), the first word of ifname, the interface name for GL's WireGuard
    server; a network without a known device is not listed (its traffic stays blocked by hv_ov_out). off = disabled in GL (still carried:
    GL may switch it on between two ticks). Never a WAN device, lo or our own devices. net_sections / fw_sections = ov_uci.parse_file of
    /etc/config/network and /etc/config/firewall (or parse_show); br-lan is always listed (the module carries it whatever GL says)."""
    wan = [x for x in wan if isinstance(x, str)] if isinstance(wan, list) else []
    secs = [s for s in net_sections if isinstance(s, dict)] if isinstance(net_sections, list) else []
    fws = [s for s in fw_sections if isinstance(s, dict)] if isinstance(fw_sections, list) else []
    zones = [(s['name'], _words(s.get('network'))) for s in fws if s.get('.type') == 'zone' and isinstance(s.get('name'), str)]
    wanz = {n for n, nets in zones if n == 'wan' or any(WAN_IFACE.match(x) for x in nets)}
    outz = {s['src'] for s in fws if s.get('.type') == 'forwarding' and s.get('enabled') != '0' and isinstance(s.get('src'), str)
            and s.get('dest') in wanz and s['src'] not in wanz}
    ifs = {}
    for s in secs:
        if s.get('.type') == 'interface' and isinstance(s.get('.name'), str) and s['.name'] not in ifs:
            ifs[s['.name']] = s
    out, seen = [], set()
    for zname, nets in zones:
        if zname not in outz:
            continue
        for n in nets:
            s = ifs.get(n)
            if s is None or WAN_IFACE.match(n):
                continue
            d, fn = _words(s.get('device')), _words(s.get('ifname'))
            dev = None
            if d and not d[0].startswith('@'):
                dev = d[0]
            elif s.get('type') == 'bridge':
                dev = 'br-' + n
            elif fn:
                dev = fn[0]
            elif s.get('proto') in NET_SELF_PROTO:
                dev = n
            if dev is None or dev in seen or dev in wan or (dev != ov_import.LAN and not _wan_ok(dev)):
                continue
            seen.add(dev)
            out.append({'name': n, 'dev': dev, 'zone': zname, 'off': s.get('disabled') == '1'})
    if ov_import.LAN not in seen:
        out.append({'name': 'lan', 'dev': ov_import.LAN, 'zone': 'lan', 'off': False})
    return sorted(out, key=lambda x: (x['dev'] != ov_import.LAN, x['dev']))


def net_plan(nets, modes=None, direct=None, wan=None):
    """a12-107: the path of every LAN-side network -> {'nets': [{name, dev, zone, off, mode, fixed}], 'carry': [devices through the pair
    channel like br-lan], 'direct': [devices left to GL], 'block': [devices blocked]}. modes = the setting net_mode {device: 'vpn' |
    'direct' | 'block'} (the page; wins), direct = the older setting direct_ifaces (a device there is «direct» unless net_mode names it);
    every other detected network goes through the VPN (the default - never direct without the owner's explicit choice). br-lan is always
    'vpn' (fixed). A device net_mode sets «direct» that is not detected is still left to GL (the owner chose it); a WAN device never."""
    modes = modes if isinstance(modes, dict) else {}
    direct = [x for x in direct if isinstance(x, str)] if isinstance(direct, list) else []
    wan = [x for x in wan if isinstance(x, str)] if isinstance(wan, list) else []
    out, carry, dl, block = [], [], [], []
    for n in nets if isinstance(nets, list) else []:
        if not isinstance(n, dict) or not isinstance(n.get('dev'), str):
            continue
        dev = n['dev']
        if dev == ov_import.LAN:
            mode, fixed = 'vpn', True
        else:
            m = modes.get(dev)
            mode, fixed = (m if m in NET_MODES else ('direct' if dev in direct else 'vpn')), False
            (carry if mode == 'vpn' else dl if mode == 'direct' else block).append(dev)
        out.append({'name': n.get('name'), 'dev': dev, 'zone': n.get('zone'), 'off': n.get('off') is True, 'mode': mode, 'fixed': fixed})
    seen = {n['dev'] for n in out}
    for dev in direct + sorted(k for k, v in modes.items() if isinstance(k, str) and v == 'direct'):
        if dev not in seen and dev not in dl and modes.get(dev, 'direct') == 'direct' and _wan_ok(dev) and dev not in wan:
            dl.append(dev)
    return {'nets': out, 'carry': sorted(carry), 'direct': sorted(dl), 'block': sorted(block)}


def desired(model, only=None, opts=None):
    """Deterministic: lists in model order. The kill switch allows every tunnel of the configuration (of the selected
    channels). only = list of channel ids (the boot path «first VPN ASAP»: the pair alone first, then everything) or None.
    A peer is a 'carrier' when its tunnel is the active member of a selected channel: only a carrier's handshake is
    required by the plan; a hot reserve that does not answer does not fail the plan."""
    links, peers, routes, rules = [], [], [], []
    o = opts if isinstance(opts, dict) else {}
    chans = [c for c in model.get('channels', []) if only is None or c['id'] in only]
    used, carriers = [], []
    for c in chans:
        carriers.append(c['active'])
        for tid in c['members']:
            if tid not in used:
                used.append(tid)
        for tid in reserve_up(c):  # a12-111: the reserve's kept tunnel is up (no LAN rule of its own: only the pair table's route)
            if tid not in used:
                used.append(tid)
    for t in model.get('tunnels', []):
        if t['id'] not in used:
            continue
        s = _by_id(model['servers'], t['active'])
        ident = _by_id(model['identities'], s['identity'])
        # stage A (R10): the tunnel MTU follows the WAN (cable / repeater / PPPoE) minus 80, never above the profile's
        links.append({'dev': t['dev'], 'identity': ident['id'], 'address': list(ident['address']),
                      'mtu': ov_health.tunnel_mtu(o.get('wan_mtu'), ident['mtu'])})
        # stage A (T1): keepalive 0 of a profile becomes 25 (a new peer starts its handshake only through keepalive)
        ka = s['keepalive'] if isinstance(s['keepalive'], int) and s['keepalive'] >= 1 else KEEPALIVE_PROOF
        peers.append({'dev': t['dev'], 'server': s['id'], 'pub': s['pub'], 'host': s['host'], 'port': s['port'],
                      'keepalive': ka, 'psk': s['psk'], 'carrier': t['id'] in carriers})
    # a12-107: the other LAN-side networks carried like br-lan (opts 'carry' = ov_model.net_plan carry): each gets the pair rule and the
    # suppress rule of br-lan (iif <device>); never br-lan, lo, ours, a WAN device or a network left «direct»
    wan0 = [x for x in o.get('wan') if isinstance(x, str)] if isinstance(o.get('wan'), list) else []
    direct0 = [x for x in o.get('direct') if isinstance(x, str)] if isinstance(o.get('direct'), list) else []
    carry = sorted({x for x in (o.get('carry') if isinstance(o.get('carry'), list) else [])
                    if isinstance(x, str) and LOCAL_DEV.match(x) and x not in (ov_import.LAN, 'lo')
                    and not x.startswith((ov_import.DEV_PREFIX, 'ovo')) and x not in wan0 and x not in direct0})

    def rules_of(c):
        r = rule_of(c)
        return [r] + ([{'prio': c['prio'], 'table': c['table'], 'iif': x} for x in carry] if c['role'] == 'pair' else [])

    def rule_of(c):
        rule = {'prio': c['prio'], 'table': c['table']}
        if c['role'] == 'pair':
            rule['iif'] = ov_import.LAN
        else:
            rule['mark'] = c['mark']
            rule['mask'] = ov_import.MARK_MASK
        return rule

    # stage G part 3: an OpenVPN member (kind 'ovpn', model['openvpn']) has no wg link/peer; its process, device and the
    # make-before-break inside the tunnel belong to the OpenVPN executor (ov_ovrun.Tunnel). The plan only moves a channel
    # route onto the device the executor reports up AND probed (opts 'ovpn_dev' {tunnel id: ovoN}); not up = the table
    # keeps its blackhole only (fail closed). The pair switch WG <-> OpenVPN is the same route replace as for WG.
    ovpn = {e['id']: e for e in model.get('openvpn', []) if e.get('kind') == 'ovpn' and ov_ovprof.devs(e)}
    ovdev = o.get('ovpn_dev') if isinstance(o.get('ovpn_dev'), dict) else {}
    holes, follow = [], []
    # a13-127 (owner 05.12 «да», MT6000 20:44: the lane c4 rides the pair's OpenVPN v1; v1 died, the pair moved to WireGuard t1 by the bridge, the
    # lane stayed blocked 603 s through the account login pause VPN-OWN-111): a lane whose active member is a PAIR member (the pair's business,
    # ov_ctl never walks it) and whose OpenVPN device is not up rides the device that carries the pair now - still a tunnel, never the WAN
    # (VPN-OWN-705); its own device up again = its own route again. opts lane_follow_pair False = the block as before.
    pair = next((x for x in chans if x.get('role') == 'pair'), None)

    def pair_dev():
        if pair is None:
            return None
        if pair['active'] in ovpn:
            d = ovdev.get(pair['active'])
            return d if d in ov_ovprof.devs(ovpn[pair['active']]) else None
        t = _by_id(model['tunnels'], pair['active'])
        return t['dev'] if t is not None else None

    for c in chans:
        rules.extend(rules_of(c))
        if c['active'] in ovpn:
            dev = ovdev.get(c['active'])
            if dev in ov_ovprof.devs(ovpn[c['active']]):
                routes.append({'table': c['table'], 'dev': dev, 'ovpn': c['active']})
            elif (o.get('lane_follow_pair') is not False and c.get('role') == 'lane' and pair is not None and c['active'] != pair['active']
                  and c['active'] in (pair.get('members') or []) and pair_dev() is not None):
                routes.append({'table': c['table'], 'dev': pair_dev()})
                follow.append({'channel': c['id'], 'tunnel': c['active'], 'via': pair['active'], 'dev': pair_dev()})
            else:
                holes.append(c['table'])
            continue
        t = _by_id(model['tunnels'], c['active'])
        if t is None:  # Nano a47f7baa X1: an unknown / unusable member never crashes the pure function: fail closed
            holes.append(c['table'])
            continue
        routes.append({'table': c['table'], 'dev': t['dev']})
    # Ф3 kernel-lab finding: a channel NOT selected yet (the boot path brings the pair first) keeps its rule and only its
    # blackhole (lane traffic is blocked, never carried by the pair), and every lane's sets + mark rules stay in the kill
    # switch text in every state - a pair-only text had dropped the lane mark rules while the lane sets survived, so the
    # kernel reader matched the full text and the next plan never put the rules back
    if only is not None:
        for c in model.get('channels', []):
            if c not in chans:
                rules.extend(rules_of(c))
                holes.append(c['table'])
    if chans:
        rules.append({'prio': ov_import.SUPPRESS_PRIO, 'iif': ov_import.LAN, 'table': 'main', 'suppress': 0})
        rules.extend({'prio': ov_import.SUPPRESS_PRIO, 'iif': x, 'table': 'main', 'suppress': 0} for x in carry)
    # a12-97 S-01: a WAN device (opts 'wan', wan_devs) is never a LAN-side device: hv_ov_local stands before hv_ov_leak, the LAN would
    # reach the WAN subnet (with DHCP-121 routes the whole internet) in clear
    wan = [x for x in o.get('wan') if isinstance(x, str)] if isinstance(o.get('wan'), list) else []
    local = [x for x in (o.get('local') if isinstance(o.get('local'), list) else [])
             if isinstance(x, str) and LOCAL_DEV.match(x) and x != ov_import.LAN and not x.startswith(ov_import.DEV_PREFIX)
             and x not in wan]
    dns = o.get('dns')
    dns = dns if isinstance(dns, int) and not isinstance(dns, bool) and 1024 <= dns <= 65535 else None
    # Ф3: a lane whose domains the lane resolver answers gets its resolver source port (the nft output chain marks the
    # resolver's upstream queries into the lane table - C-2: lane DNS only through the lane)
    ldns = o.get('lane_dns') if isinstance(o.get('lane_dns'), list) else []
    lanes = []
    for c in model.get('channels', []):
        if c['role'] == 'lane':
            l = {'set': c['targets']['set'], 'mark': c['mark']}
            if c['targets']['set'] in ldns:
                l['sport'] = ov_lanes.lane_sport(c['mark'])
            lanes.append(l)
    d = {'links': links, 'peers': peers, 'routes': routes, 'rules': sorted(rules, key=lambda r: r['prio']),
         'owned': [t['dev'] for t in model.get('tunnels', [])]
                  + [x for e in ovpn.values() for x in ov_ovprof.devs(e)],
         'lanes': lanes, 'local': local, 'dns': dns,
         'conntrack': o.get('conntrack') is not False}
    if holes:
        d['holes'] = holes
    if follow:
        d['follow'] = follow  # a13-127: the lanes that ride the pair's carrier now (VPN-OWN-705)
    # A81-02: the networks the owner left to GL («напрямую»): never br-lan, never ours, never lo; a12-97 S-01: never a WAN device (it would
    # join the allowed exits of hv_ov_out and the IPv6 exception - the guest network unprotected)
    direct = [x for x in (o.get('direct') if isinstance(o.get('direct'), list) else [])
              if isinstance(x, str) and LOCAL_DEV.match(x) and x not in (ov_import.LAN, 'lo') and not x.startswith(ov_import.DEV_PREFIX)
              and x not in wan]
    if direct:
        d['direct'] = sorted(set(direct))
    if carry:  # a12-107
        d['carry'] = carry
    if o.get('fw') == 'ipt':  # a72c B7: the nat part (masquerade, DNS redirect) goes through iptables (ov_plan.fw_nft_text)
        d['fw'] = 'ipt'
    if o.get('noct') is True:  # a12-86: this nft refuses the conntrack match of the original-port DNS deny (ov_exec.detect_ct): left out
        d['noct'] = True
    # stage Б: the ovoN IPv4 addresses (opts 'ovpn_addr' {ovoN: ['a/p']}) of our OpenVPN devices - the conntrack cleanup
    # of the old NAT address when a channel leaves an OpenVPN device (ov_plan step 4)
    oa = o.get('ovpn_addr') if isinstance(o.get('ovpn_addr'), dict) else {}
    oa = {k: [a for a in v if isinstance(a, str)] for k, v in sorted(oa.items()) if k in d['owned'] and isinstance(v, list)}
    oa = {k: v for k, v in oa.items() if v}
    if oa:
        d['ovpn_addr'] = oa
    return d
