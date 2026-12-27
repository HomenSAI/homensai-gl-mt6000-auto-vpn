# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module a13-137 stage 5 «ИНТЕРНЕТ ВСЕГДА» (owner 13.12.2026, the approved design DESIGN-ALWAYS-ONLINE-137): the READINESS MAP.
Pure functions only (no file, no clock, no process): the daemon (ov_main App.online_tick) starts the checks, feeds their results here and
stamps every probe before the controller decides. Lua twin: lua/ov_online.lua (line by line; shared cases tests/test_ov_online137.py).

The owner's rule: the module ALWAYS knows for every tunnel (and server) «the sites open through it - yes / no / not checked» and WHEN that
was checked; a check = the judge (ov_judge: the sites through THAT tunnel). The LAN moves ONLY onto a tunnel whose map entry is a FRESH «yes»
(ov_ctl._fresh_answer reads the stamp `ready` of the probe); a ping, a handshake, a probe without a login are hints and never move the LAN.

  cadence (owner settings, whole seconds; KEYS / SETTINGS / BOUNDS):
    online_carrier  5    the tunnel that carries (any channel's active member): ONE light site every N s, the sites in a circle;
                         any miss -> the FULL judge (all sites) at once
    online_reserve  15   every other kept-up member (the pair's hot reserve, a lane's spare): the same, every N s
    online_sweep    30   the servers that carry nothing: one server every N s (sweep_pick). NOT ACTIVE YET in -137 (owner 13.12): the
                         daemon does not run the sweep - the design is a separate netns checked on the MT3000 stand first (SWEEP_ACTIVE)
    online_fresh    120  a «yes» counts for a move at most N s from the START of its check
    online_strict   0    owner 13.12: 0 (default) = the carrier died and another member has a FRESH «yes» -> the LAN moves there AT
                         ONCE (through the VPN), the walk of the carrier's own protocol goes on behind it (ov_ctl.online_now);
                         1 = the strict wait of the golden rule 27.11 (the own protocol walked first, the bridge off / the lanes)
  an entry: {tunnel, server, idn, state: unchecked|yes|unsure|no, why, kind: light|full, at (start of the check), ok, asked, net, fails,
            full (the next check is the full one), urgent (a light miss: the full one at once), tried (the start of the last check)}
    yes     a light site answered with its own page, or the full judge alive by the sites (quorum)
    unsure  a light miss, a partial / inconclusive full check, alive by traffic only (keeps the carrier, never a move target)
    no      the full judge dead: every site failed on the network and the RX window is known below the traffic threshold;
            DEAD_N «no» in a row = the tunnel is dead whatever its ping says (stamp: ok False, judged 'dead-active')
  idn = the measurement identity (ov_main judge_idn: key + server + endpoint + restart generation): a new idn starts the entry anew.
  The WAN down clears every entry (a result measured across a WAN outage proves nothing afterwards)."""

import math

import ov_judge

SETTINGS = {'online_carrier': 5, 'online_reserve': 15, 'online_sweep': 30, 'online_fresh': 120, 'online_strict': 0}
FRESH_MAX = 120  # a13-137 F7 (review C7): a «yes» older than 2 min never moves the LAN (the approved design) - the setting's upper bound
BOUNDS = {'online_carrier': (2, 300), 'online_reserve': (5, 900), 'online_sweep': (10, 3600), 'online_fresh': (30, FRESH_MAX),
          'online_strict': (0, 1)}
KEYS = ('online_carrier', 'online_reserve', 'online_sweep', 'online_fresh', 'online_strict')
UCI = {'online_carrier': 'online_carrier_s', 'online_reserve': 'online_reserve_s', 'online_sweep': 'online_sweep_s',
       'online_fresh': 'online_fresh_s', 'online_strict': 'online_strict'}  # the product UCI option of each key
SWEEP_ACTIVE = False  # owner 13.12: the sweep of the other servers is not wired in -137 (online_sweep is kept, «not active yet»)
DEAD_N = 2  # two active failures in a row = dead (design item 1)
JOBS = 4  # at most this many checks of the map at once (the router's load)
JOB_MAX = ov_judge.WEB_TMO + 12  # s: a check older than this is dropped (its late output ignored)
READ_MAX = 60  # s: a13-151 - a finished check that OPENED its sites is still read this long after its start (see usable)
STATES = ('unchecked', 'yes', 'unsure', 'no')


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


def cfg(settings):
    """the owner settings -> {key: whole seconds}; a missing / bad / out of bounds value = the default"""
    s = settings if isinstance(settings, dict) else {}
    out = {}
    for k in KEYS:
        v = s.get(k)
        lo, hi = BOUNDS[k]
        out[k] = int(v) if _num(v) and int(v) == v and lo <= v <= hi else SETTINGS[k]
    return out


def new():
    return {'items': {}, 'sweep': {'cursor': 0, 'at': None}, 'light': {}}


def _m(m):
    if not isinstance(m, dict):
        m = new()
    if not isinstance(m.get('items'), dict):
        m['items'] = {}
    if not isinstance(m.get('sweep'), dict):
        m['sweep'] = {'cursor': 0, 'at': None}
    if not isinstance(m.get('light'), dict):
        m['light'] = {}
    return m


def entry(m, key, tid, sid, idn):
    """the entry of `key` for this measurement identity (a new identity = a new, unchecked entry)"""
    items = _m(m)['items']
    e = items.get(key)
    if not isinstance(e, dict) or e.get('idn') != idn:
        e = items[key] = {'tunnel': tid, 'server': sid, 'idn': idn, 'state': 'unchecked', 'why': 'no-check', 'kind': None, 'at': None,
                          'ok': None, 'asked': None, 'net': None, 'fails': 0, 'full': True, 'urgent': False, 'tried': None}
    return e


def _get(m, key, idn):
    e = _m(m)['items'].get(key)
    return e if isinstance(e, dict) and e.get('idn') == idn else None


def due(m, key, idn, role, now, c):
    """-> 'full' | 'light' | None: the check of `key` due now. role 'carrier' paces by online_carrier, anything else by online_reserve.
    Never checked (or a new identity) = the full judge at once; a light miss = the full judge at once (urgent); after a «yes» the next
    check is a light one, after anything else a full one."""
    e = _get(m, key, idn)
    if e is None or e.get('tried') is None:
        return 'full'
    if role != 'carrier' and e.get('role') == 'carrier':
        # a13-137 R5 (Codex 6.3 r5 №4): it is no carrier any more - a carrier again later = a new carrier (the full judge at once);
        # R6 (r6 №5): noted before the urgent return too (an urgent check that ends without a start keeps the role change)
        e['role'] = role
    if e.get('urgent'):
        return 'full'
    if role == 'carrier' and e.get('role') != 'carrier':
        # a13-137 R4-4 (Codex 6.3 r4 №4, owner 13.12): a member that has just become a carrier (the LAN came onto it, e.g. home from a
        # dead reserve without a fresh «yes») = the full judge at once, not at the reserve pace of its last check
        return 'full'
    every = c['online_carrier'] if role == 'carrier' else c['online_reserve']
    t = e['tried']
    if now - t >= every or now < t:
        return 'full' if e.get('full') else 'light'
    return None


def started(m, key, tid, sid, idn, now, role=None):
    e = entry(m, key, tid, sid, idn)
    e['tried'] = now
    e['urgent'] = False
    e['role'] = role  # a13-137 R4-4: the role it was checked for (due: a new carrier = at once)
    return e


def light_site(m, key):
    """the next site of the circle of `key`'s light checks (0-based index into ov_judge.SITES); advances the circle"""
    lt = _m(m)['light']
    i = lt.get(key) if _num(lt.get(key)) else 0
    i = int(i) % len(ov_judge.SITES)
    lt[key] = (i + 1) % len(ov_judge.SITES)
    return i


def note(m, key, tid, sid, idn, kind, sites, rx10, at, proven=False):
    """the result of one check (`at` = when it STARTED) -> the entry's state. sites = ov_judge.web_parse (None = the check did not run:
    nothing learned). An older result than the entry's last one is ignored. proven (a13-150 F16): ov_judge.addr_proven of a check in the one
    case where no name can be asked = a «yes»"""
    e = entry(m, key, tid, sid, idn)
    if not isinstance(sites, dict) or not _num(sites.get('asked')) or not _num(sites.get('ok')) or not _num(at):
        return e['state']
    if _num(e.get('at')) and at < e['at']:
        return e['state']
    e.update({'at': at, 'kind': kind, 'ok': int(sites['ok']), 'asked': int(sites['asked']),
              'net': int(sites['net']) if _num(sites.get('net')) else None})
    e['anet'] = _num(sites.get('addr')) and sites['addr'] >= ov_judge.ADDR_MIN and sites.get('addr_net') == sites['addr']
    if kind == 'light':
        if sites['ok'] >= 1:
            e.update({'state': 'yes', 'why': 'site', 'fails': 0, 'full': False, 'urgent': False})
        else:
            # a13-137 R2-8 (Codex 6.3 re-review №8): a light miss is inconclusive too - it breaks the row of full failures
            e.update({'state': 'unsure', 'why': 'light-miss', 'full': True, 'urgent': True, 'fails': 0, 'rxlive': False})
        return _nos(e, at, sites.get('dns'))
    j = ov_judge.judge({'ping': False, 'rx10': rx10, 'sites': sites})
    if j['verdict'] == 'alive' and j['kind'] == 'active':
        e.update({'state': 'yes', 'why': 'sites', 'fails': 0, 'full': False, 'urgent': False, 'rxlive': False})
    elif proven:
        e.update({'state': 'yes', 'why': 'address', 'fails': 0, 'full': True, 'urgent': False, 'rxlive': False})
    elif none_opened(sites) and _num(sites.get('addr_ok')) and sites['addr_ok'] >= ov_judge.ADDR_MIN:
        # a13-152 (audit LA-3; matrices 144-150 and the MT6000: 10 runs of 10): all six sites are plain HTTP. A server that closes port 80 opened
        # none of them, the map overruled a living ping and killed one live server after another. Both known addresses replied over HTTPS with a
        # valid certificate through this very tunnel: the internet is there. Two such checks running make a «yes»; the first one decides nothing
        # (at 50 % loss both get through now and then - the row of the loss rule, _nos, must go on)
        n = int(e.get('addrs') or 0) + 1
        if n >= 2:
            e.update({'state': 'yes', 'why': 'address', 'fails': 0, 'full': True, 'urgent': False, 'rxlive': False})
        elif e.get('state') != 'no':
            e.update({'state': 'unsure', 'why': 'address', 'full': True, 'urgent': True})
        e['addrs'] = n
        return _nos(e, at, sites.get('dns'), sites.get('addr'), sites['addr_ok'])
    elif none_opened(sites):
        # a13-137 F2 (review C2 / P1): a COMPLETE check where no site tried through the tunnel opened (network failures, a stub page, a
        # broken reply - anything but «no address») is an active failure whatever the RX window says: an OpenVPN tunnel has no WireGuard
        # RX window, a ping-only MTU hole keeps retransmissions arriving. Data arriving (>= TRAFFIC_MIN) only asks one failure more.
        live = _num(rx10) and rx10 >= ov_judge.TRAFFIC_MIN
        e.update({'state': 'no', 'why': 'sites' if j['verdict'] == 'dead' else ('sites-traffic' if live else 'sites-none'),
                  'fails': int(e.get('fails') or 0) + 1, 'full': True, 'urgent': False, 'rxlive': bool(live), 'no_at': at})
    else:
        # a13-137 F8 (review C8 / P6): an inconclusive check between two failures breaks the row («DEAD_N in a row» is in a row)
        e.update({'state': 'unsure', 'why': j['why'], 'full': True, 'urgent': False, 'fails': 0, 'rxlive': False})
    e.pop('addrs', None)
    return _nos(e, at, sites.get('dns'), sites.get('addr'), sites.get('addr_ok'))


ROW_SHARE = 8  # a13-150: a row of checks goes on while at most one site in ROW_SHARE tried through the tunnel opened
PAGE_SHARE = 4  # a13-153: see _nos
ROW_KEEP = 40  # a13-153: the checks a row remembers (200 s at the carrier's pace)
NOYES_FRESH = 20  # s: a13-145 (Codex 145 M2) - noyes goes on the probe only while the last check started at most this long ago


def _nos(e, at, dns=None, addr=0, addr_ok=0):
    """a13-145: e['nos'] = the start of the current row of checks through which the sites did not open (None while «yes»); a check where
    sites opened (Codex 145 M2: two of six = «unsure», yet the sites open) starts the row anew at its own start.
    a13-150 (matrices 144-149 and the MT6000 night 23.12: at 70 % loss one site of six opens now and then, the row began anew each time and
    the rule fired in 7 runs of 19, the LAN stood 70-169 s): only when more than one in ROW_SHARE of the sites tried in this row opened, or a
    site opened in more than about every third check (Codex r6 S1: five sites of six blocked on the way, the sixth opens with a miss now and
    then - a working server). Without an address = not tried"""
    if e.get('state') == 'yes':
        e.update({'nos': None, 'row': None})
        return e['state']
    ok = int(e['ok']) if _num(e.get('ok')) else 0
    tried = max(ok, (int(e['asked']) if _num(e.get('asked')) else 0) - (int(dns) if _num(dns) else 0))
    # a13-153 (MT6000 night 24.12: 70 % loss, the LAN dark 144 s): one opened site threw the whole row away and the 30 s began anew. The
    # checks are kept and the row is the LONGEST run of the last ones that satisfies the same two shares; a check that opened a site never
    # erases the misses before it. e['row'] = [[at, opened, tried, addresses asked, addresses that replied, pages asked], ...] (the last ROW_KEEP, since the
    # last «yes»). The journal of that night showed the rest: at 70 % loss one of the six tiny HTTP pages opened in every second check, so the
    # share of the CHECKS never held, while no real page (TLS) opened at home for 144 s. The two known addresses are asked over HTTPS in the same
    # check: while they stay silent too, one opened page in PAGE_SHARE asked is no internet (a13-154: asked, not tried - when the names go
    # through the same lossy tunnel most of the six have no address, and one page of the two left looked like half of the internet)
    old = e['row'] if _num(e.get('nos')) and isinstance(e.get('row'), list) else []
    row = [x for x in old if isinstance(x, list) and len(x) == 6][-(ROW_KEEP - 1):] \
        + [[at, ok, tried, int(addr or 0), int(addr_ok or 0), max(tried, int(e['asked']) if _num(e.get('asked')) else 0)]]
    e['nos'], o, t, w, a, r, q = at, 0, 0, 0, 0, 0, 0
    for n, x in enumerate(reversed(row)):
        o, t, w, a, r, q = o + x[1], t + x[2], w + (1 if x[1] >= 1 else 0), a + x[3], r + x[4], q + x[5]
        if o == 0 or (o * ROW_SHARE <= t and w * 3 <= n + 2) or (a > 0 and r * ROW_SHARE <= a and o * PAGE_SHARE <= q):
            e['nos'] = x[0]
    e['row'] = row
    return e['state']


def noyes(m, key, idn, now):
    """a13-145 (owner 20.12): -> s since the map last saw no site «yes» start for this identity (the checks since then all missed,
    rounded to 0.1 s), else None (a «yes» now, never checked, a new identity)"""
    e = _get(m, key, idn)
    if e is None or e.get('state') == 'yes' or not _num(e.get('nos')) or now < e['nos']:
        return None
    return math.floor((now - e['nos']) * 10 + 0.5) / 10.0


def usable(age, sites, only=None, proven=False, dark=True):
    """a13-151 (matrix 150: the daemon restarted while the main provider was dead - a tick that waits 10 s for a handshake lasts 15-16 s, so
    every check of the reserve was older than JOB_MAX when it was read, all were dropped and the LAN stood 217 s beside a live reserve): may
    the result of a check started `age` s ago be taken? Up to JOB_MAX any; up to READ_MAX one that opened its sites (the quorum, the one site
    of a light check, or proven) - it is dated by its start, so it only ages; an old failure proves nothing, as before.
    dark = the pair's carrier does not answer now: only then (Codex 151 r1 #2) - a working carrier is left by a timely check alone"""
    if not 0 <= age <= READ_MAX or not isinstance(sites, dict):
        return False
    return age <= JOB_MAX or dark is True and (proven is True or _num(sites.get('ok')) and sites['ok'] >= (ov_judge.SITE_QUORUM if only is None else 1))


def none_opened(sites):
    """a13-137 F2: a complete six-site check (asked = every site) where none opened its own page and at least SITE_QUORUM sites were
    really tried through the tunnel (had an address)"""
    if not isinstance(sites, dict) or sites.get('asked') != len(ov_judge.SITES) or sites.get('ok') != 0:
        return False
    dns = sites.get('dns') if _num(sites.get('dns')) else 0
    return sites['asked'] - dns >= ov_judge.SITE_QUORUM


def fresh(m, key, idn, now, c):
    """-> the age (s) of a FRESH «yes» of `key` for this identity, else None (the only proof a LAN move takes)"""
    e = _get(m, key, idn)
    if e is None or e.get('state') != 'yes' or not _num(e.get('at')):
        return None
    age = now - e['at']
    return age if 0 <= age <= c['online_fresh'] else None


def dead(m, key, idn):
    """DEAD_N full checks in a row opened no site (a13-137 F2: any failure but «no address»; DEAD_N + 1 when the last one saw data
    arriving): dead whatever the ping or the traffic says"""
    e = _get(m, key, idn)
    need = DEAD_N + (1 if e is not None and e.get('rxlive') else 0)
    return e is not None and e.get('state') == 'no' and int(e.get('fails') or 0) >= need


def _recent(m, key, idn, now, c):
    """a13-149 (Codex r5 #13): a confirmed «no» counts only while the checks go on - with no result for online_fresh s (two rounds of a
    longer reserve pace) nothing is known any more: a checker that stopped answering never keeps a live tunnel dead"""
    e = _get(m, key, idn)
    # a13-153 (Astra 24.12): dated by the last check that FAILED - a first reply of the addresses kept the old verdict and made it young again
    at = e.get('no_at') if e is not None and _num(e.get('no_at')) else (e or {}).get('at')
    return _num(at) and now - at <= max(c['online_fresh'], 2 * c['online_reserve'])


def stamp(probes, m, idns, now, c):
    """every probe of a tunnel with a known identity gets `ready` = the age of its fresh «yes» (rounded to 0.1 s) or False; a tunnel
    with DEAD_N active failures loses its ping / traffic «ok» (judged 'dead-active'). ov_ctl._fresh_answer moves the LAN only on
    `ready` a number. A probe without an identity (none measured yet) is stamped False (never a move target); a held OpenVPN member
    (no session, no device) is left unstamped (see below)."""
    out = {}
    for tid, p in (probes or {}).items():
        if not isinstance(p, dict):
            out[tid] = p
            continue
        q = dict(p)
        if q.get('held') is True:
            # an OpenVPN member WITHOUT a session (no device to check): the controller never moves the LAN onto it - its «switch» is a
            # login (ov_ctl._carry_held); the next tick its new device is checked like any other (a new identity = unchecked)
            out[tid] = q
            continue
        idn = (idns or {}).get(tid)
        age = fresh(m, tid, idn, now, c) if idn is not None else None
        q['ready'] = (math.floor(age * 10 + 0.5) / 10.0) if age is not None else False
        ny = noyes(m, tid, idn, now) if idn is not None else None
        le = _get(m, tid, idn) if ny is not None else None
        # a13-154: a check where no name was found says nothing about the network - unless both known addresses stayed silent in it and names
        # were found now and then in this very row (heavy loss). Checks that are blocked altogether never leave a tunnel the LAN works through
        lost = ny is not None and (_num(le.get('net')) and le['net'] >= 1 or le.get('anet') is True and any(x[2] > 0 for x in le.get('row') or []))
        if lost and _num(le.get('at')) and 0 <= now - le['at'] <= NOYES_FRESH:
            # the last check failed on the NETWORK (not DNS / the check) and is recent (Codex 145 M2: a stalled check proves nothing new)
            q['noyes'] = ny  # a13-145: s without a site «yes» (ov_health.site_due: a carrier leaves after Q_SITE s)
        else:
            q.pop('noyes', None)
        dd = idn is not None and dead(m, tid, idn) and _recent(m, tid, idn, now, c)
        if dd:
            q['dead'] = True  # a13-137 (Nano a137r4 X1): the map's confirmed death (DEAD_N active failures) - evidence for the provider level
        if dd and q.get('ok') is True:
            q['ok'] = False
            q['judged'] = 'dead-active'
            for k in ('passive', 'nocap', 'web_age'):
                q.pop(k, None)
        out[tid] = q
    return out


def wan_down(m):
    """the WAN went down: every entry starts anew (the sweep circle keeps its place)"""
    _m(m)['items'] = {}
    return m


def prune(m, keys):
    """only the entries of `keys` stay (a removed tunnel / server leaves the map)"""
    items = _m(m)['items']
    keep = set(keys or ())
    for k in list(items):
        if k not in keep:
            del items[k]
    for k in list(m['light']):
        if k not in keep:
            del m['light'][k]
    return m


def sweep_key(sid):
    return 's:' + str(sid)


def sweep_pick(m, cands, now, c):
    """the next server of the circle that carries nothing -> one of `cands` (an ordered list of dicts with 'server') | None; at most one
    every online_sweep s; the circle advances past the server taken"""
    sw = _m(m)['sweep']
    if not cands:
        return None
    if _num(sw.get('at')) and 0 <= now - sw['at'] < c['online_sweep']:
        return None
    i = int(sw['cursor']) % len(cands) if _num(sw.get('cursor')) else 0
    sw['cursor'] = (i + 1) % len(cands)
    sw['at'] = now
    return cands[i]


def view(m, now, c):
    """the map as the core state shows it: {carrier_s, reserve_s, sweep_s, fresh_s, strict, sweep_active (False: the sweep is not
    wired yet), items: [{key, tunnel, server, state, why, kind, at,
    age, ok, asked, fresh}]} sorted by key (`at` = the daemon's clock; ov_state turns it into the wall time)"""
    rows = []
    items = _m(m)['items']
    for k in sorted(items):
        e = items[k]
        age = now - e['at'] if _num(e.get('at')) else None
        rows.append({'key': k, 'tunnel': e.get('tunnel'), 'server': e.get('server'), 'idn': e.get('idn'),  # R2-2: the measurement identity
                     'state': e.get('state'), 'why': e.get('why'),
                     'kind': e.get('kind'), 'at': e.get('at'), 'age': (math.floor(age * 10 + 0.5) / 10.0) if age is not None else None,
                     'ok': e.get('ok'), 'asked': e.get('asked'),
                     'fresh': e.get('state') == 'yes' and age is not None and 0 <= age <= c['online_fresh']})
    return {'carrier_s': c['online_carrier'], 'reserve_s': c['online_reserve'], 'sweep_s': c['online_sweep'],
            'fresh_s': c['online_fresh'], 'strict': c['online_strict'], 'sweep_active': SWEEP_ACTIVE, 'items': rows}
