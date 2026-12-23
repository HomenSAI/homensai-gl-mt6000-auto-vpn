# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 item 31 (owner 30.11 ~20:45, decisions ~22:05): PROVIDERS - the main provider (NordVPN) and ONE reserve provider
(Proton) as a third level of the golden rule. Pure functions, no I/O. Lua twin: lua/ov_prov.lua (tests/test_ov_prov111.py replays the same
cases on both). Design: the internal design notes (sections 1, 3).

Words: a PROVIDER = a VPN supplier with one account (the limits - sessions, login pace, pauses - are the account's); its ACCOUNTS = the keys
of ov_ctl.account_of ('wg:<identity>', 'ovpn:<entry id>'). The PRIMARY provider = the provider of the pair's primary tunnel (everything
imported from GL); the RESERVE = one other provider the owner chose (model['providers'] role 'reserve'); every other one = role 'none'.

The reserve is NOT a member of the pair (decide's «others = members - carrier», the bridge, all_dead would mix the providers): it is a
separate list of the pair channel, c['reserve'] = {'provider', 'members', 'primary', 'keep'} (attach_reserve), and the controller of the
provider level (ov_provctl) runs the golden rule of ONE provider on a tier view (tier_view) of the channel.

PROFILES: the per-provider limit numbers in ONE table, every number with its source ('official' | 'measured' | 'not measured' | 'current').
Owner 30.11 22:15: the OpenVPN timing numbers of the spec (NordVPN 5 logins / 10 min, gap 90 s; Proton 3 / 120 s) are PROPOSALS - until the
owner decides, every provider runs with the CURRENT values of ov_stops (ovpn_login_gap 120 s, ovpn_login_pace 6, ovpn_auth_pause 300 s);
the proposals stay in the table ('proposed') for the page. The session limits are the providers' official numbers (Proton Free = 1).

API (Python = Lua):
  name_of(label) -> provider name          provider_of(name, host, cn, comment) -> 'nordvpn' | 'proton' | 'mullvad' | 'other'
  profile(name) -> the PROFILES row          profile_cfg(name, ovpn, plan) -> the ov_ovpn cfg of the provider (+ max_sessions)
  providers(model) -> [{id, name, role, accounts, profile, plan}]      primary_name(model) / reserve_name(model)
  provider_of_tunnel(model, tid) -> provider name | None              set_reserve(model, name, plan) -> (model, code key)
  attach_reserve(model, keep_mode) -> model with c['reserve']         tier_members(model, tier) / tier_view(model, tier, active, members)
  logins_split(saved, primary) -> {name: v1 doc}    logins_join(docs, boot, now) -> v2 doc    outage_estimate(n_wg, n_ovpn, gap, pace)
  settings_ok(key, v) -> bool (the page / set:<key> bounds)"""
import copy
import re

import ov_ovprof
import ov_stops as S

# -- the settings of item 31 (ov_main.SETTINGS / the page «Настройки › Свой VPN › Режим и мост», whole numbers, set:<key>) ----------
# provider_failover 1 = the reserve takes the network when the main provider is exhausted (on by default once a reserve is chosen);
# provider_return_after = s of steady answers of a main member before the way back (flapping doubles it up to return_max);
# provider_bridge 1 = the reserve as a bridge after provider_bridge_after s without internet while the bridge is on (owner 30.11 ~22:05: ON);
# reserve_plan = the reserve account's simultaneous connections (Proton Free 1, Plus 10); reserve_keep 0 WireGuard | 1 OpenVPN | 2 both
# (2 only with >= 2 connections); provider_bridge_silent 1 = the bridge at once when a server of the main provider failed silently within the
# outage (a13-146, owner 20.12: ON; a13-149, owner 21.12: one server, was 2); the lane key 'reserve' (ov_lanes.lane_cfg) is off by default (owner В2)
SETTINGS = {'provider_failover': 1, 'provider_return_after': 120, 'provider_bridge': 1, 'provider_bridge_after': 180, 'provider_bridge_silent': 1, 'reserve_plan': 1,
            'reserve_keep': 0}
BOUNDS = {'provider_failover': (0, 1), 'provider_return_after': (30, 1800), 'provider_bridge': (0, 1), 'provider_bridge_after': (60, 1800), 'provider_bridge_silent': (0, 1),
          'reserve_plan': (1, 10), 'reserve_keep': (0, 2)}
KEYS = ('provider_failover', 'provider_return_after', 'provider_bridge', 'provider_bridge_after', 'provider_bridge_silent', 'reserve_plan', 'reserve_keep')
KEEP = ('wg', 'ovpn', 'both')
NAMES = ('nordvpn', 'proton', 'mullvad', 'other')
TITLE = {'nordvpn': 'NordVPN', 'proton': 'Proton', 'mullvad': 'Mullvad', 'other': 'VPN'}

_CUR_GAP = S.val('ovpn_login_gap')
_CUR_PACE = S.val('ovpn_login_pace')
_CUR_PAUSE = S.val('ovpn_auth_pause')[0]
# name -> key -> [value, source]; 'proposed' = the spec's numbers waiting for the owner (never in force); protocols = what the provider offers
PROFILES = {
    'nordvpn': {'protocols': ['wg', 'ovpn'], 'max_sessions': [10, 'official'], 'login_gap': [_CUR_GAP, 'current'],
                'login_pace': [_CUR_PACE, 'current'], 'auth_pause': [_CUR_PAUSE, 'current'], 'wg_counts_session': [True, 'official'],
                'proposed': {'login_gap': [90, 'measured 30.11.2026 -109 MT3000 (60 s minimum)'],
                             'login_pace': [5, 'measured 30.11.2026 -109 MT3000'], 'auth_pause': [600, 'official']}},
    'proton': {'protocols': ['wg', 'ovpn'], 'max_sessions': [1, 'official'], 'login_gap': [_CUR_GAP, 'current'],
               'login_pace': [_CUR_PACE, 'current'], 'auth_pause': [_CUR_PAUSE, 'current'], 'wg_counts_session': [True, 'not measured'],
               'plans': {'free': 1, 'plus': 10},
               'proposed': {'login_gap': [120, 'not measured'], 'login_pace': [3, 'not measured'], 'auth_pause': [600, 'not measured']}},
    'mullvad': {'protocols': ['wg'], 'max_sessions': [5, 'official'], 'login_gap': [_CUR_GAP, 'current'],
                'login_pace': [_CUR_PACE, 'current'], 'auth_pause': [_CUR_PAUSE, 'current'], 'wg_counts_session': [True, 'official'],
                'proposed': {}},
    'other': {'protocols': ['wg', 'ovpn'], 'max_sessions': [1, 'not measured'], 'login_gap': [_CUR_GAP, 'current'],
              'login_pace': [_CUR_PACE, 'current'], 'auth_pause': [_CUR_PAUSE, 'current'], 'wg_counts_session': [True, 'not measured'],
              'proposed': {'login_gap': [120, 'not measured'], 'login_pace': [3, 'not measured'], 'auth_pause': [600, 'not measured']}}}

NORD_POOL = re.compile(r'[a-z]{2}[0-9]*\.wg\.nordhold\.net\Z')
PROTON_FREE = re.compile(r'[a-z]{2}-free#[0-9]{1,5}\Z')  # Proton Free server names (US-FREE#125, CH-FREE#1)
PROTON_NAME = re.compile(r'(?:proton|protonvpn)[-_ ]')
MULLVAD_NAME = re.compile(r'[a-z]{2}-[a-z]{3}-wg-[0-9]{3}\Z')
SESSION_LIMIT = 'Maximum connection limit reached'  # Proton AUTH_FAILED text of the account's connection limit (VPN-OWN-569)


def _int(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == int(v)


def name_of(label):
    """An ov_import provider label ('nordvpn' | 'proton' | 'mullvad' | 'wg' | None) -> a provider name of NAMES ('wg' = any .conf = 'other')."""
    return label if label in NAMES else 'other'


def provider_of(name, host, cn=None, comment=None):
    """A server / profile -> its provider by its host name, its name, the CN of its profile or the comment of its .conf (the spec 1.1)."""
    for v in (host, cn, name):
        if isinstance(v, str):
            v = v.lower()
            if v.endswith('.nordvpn.com') or NORD_POOL.match(v):
                return 'nordvpn'
            if v.endswith('.protonvpn.net') or v.endswith('.protonvpn.com') or PROTON_FREE.match(v) or PROTON_NAME.match(v):
                return 'proton'
            if v.endswith('.mullvad.net') or MULLVAD_NAME.match(v):
                return 'mullvad'
    if isinstance(comment, str) and comment.lower().lstrip('# ').startswith('proton'):
        return 'proton'
    return 'other'


def profile(name):
    return PROFILES.get(name) or PROFILES['other']


def plan_sessions(name, plan):
    """The connections of the provider's account: the owner's reserve_plan (a whole number >= 1) or the profile's official number."""
    if _int(plan) and plan >= 1:
        return int(plan)
    return profile(name)['max_sessions'][0]


def profile_cfg(name, ovpn=None, plan=None):
    """The OpenVPN executor config of the provider (ov_ovpn CFG keys): the profile's values under the owner's settings.ovpn values (the
    owner's change wins, as for ovpn_login_gap today), + 'max_sessions'. ov_ovpn._cfg keeps its own floors (a login pause never < 60 s)."""
    p = profile(name)
    out = {'login_gap': p['login_gap'][0], 'login_pace': p['login_pace'][0]}
    ow = ovpn if isinstance(ovpn, dict) else {}
    for k in ('login_gap', 'login_pace', 'auth_backoff', 'unclean_pause'):
        if k in ow and ow[k] is not None:
            out[k] = copy.deepcopy(ow[k])
    if 'auth_backoff' not in out:
        out['auth_backoff'] = [p['auth_pause'][0]] + [x for x in S.val('ovpn_auth_pause') if x > p['auth_pause'][0]]
    out['max_sessions'] = plan_sessions(name, plan)
    return out


def _pair(model):
    for c in (model or {}).get('channels') or []:
        if isinstance(c, dict) and c.get('role') == 'pair':
            return c
    return None


def _by_id(items, i):
    for x in items or []:
        if isinstance(x, dict) and x.get('id') == i:
            return x
    return None


def _ident_provider(model, ident):
    """The provider of an identity: its own field, else the first named provider of its servers (in model order), else 'other'."""
    if isinstance(ident.get('provider'), str) and ident['provider'] in NAMES and ident['provider'] != 'other':
        return ident['provider']
    for s in model.get('servers') or []:
        if isinstance(s, dict) and s.get('identity') == ident.get('id'):
            n = name_of(s.get('provider'))
            if n == 'other':
                n = provider_of(s.get('name'), s.get('resolved_from') or s.get('host'))
            if n != 'other':
                return n
    return 'other'


def _entry_provider(model, e):
    """The provider of an OpenVPN entry: its own field, else its hosts' names, else the primary provider when it is a member of the pair
    (GL's OpenVPN profile of the main account), else 'other'."""
    if isinstance(e.get('provider'), str) and e['provider'] in NAMES and e['provider'] != 'other':
        return e['provider']
    for k in ('provider', 'provider_auto'):  # ovpnimport: the owner's choice / the detection of the uploaded .ovpn ({'id', 'plan'})
        p = e.get(k)
        if isinstance(p, dict) and p.get('id') in NAMES and p['id'] != 'other':
            return p['id']
    for h in e.get('servers') or []:
        if isinstance(h, dict):
            n = provider_of(h.get('name'), h.get('host'), h.get('cn'))
            if n != 'other':
                return n
    c = _pair(model)
    if c is not None and e.get('id') in (c.get('members') or []):
        return '__primary__'
    return 'other'


def primary_name(model):
    """The provider of the pair's primary member (its WireGuard identity / its OpenVPN entry); 'other' when unknown."""
    c = _pair(model)
    if c is None:
        return 'other'
    for tid in [c.get('primary')] + list(c.get('members') or []):
        t = _by_id(model.get('tunnels'), tid)
        if t is not None:
            s = _by_id(model.get('servers'), t.get('active'))
            ident = _by_id(model.get('identities'), (s or {}).get('identity') or t.get('identity'))
            if ident is not None:
                return _ident_provider(model, ident)
        e = _by_id(model.get('openvpn'), tid)
        if e is not None:
            n = _entry_provider(model, e)
            if n not in ('__primary__', 'other'):
                return n
    return 'other'


def _roles(model):
    out = {}
    for p in (model or {}).get('providers') or []:
        if isinstance(p, dict) and isinstance(p.get('name'), str) and p.get('role') in ('reserve', 'none'):
            out[p['name']] = p
    return out


def reserve_name(model):
    """The reserve provider the owner chose (model['providers'] role 'reserve'), or None. Never the primary provider.
    a13-122: with the owner's ORDER of the variants (the pair channel carries c['tier2'] = the channels of the 3rd / 4th variant) the reserve is
    the provider of the 3rd variant, also when it is the main provider (the order is the owner's, not the provider's)."""
    c0 = _pair(model)
    # Nano X1: a tier2 id whose channel was removed does not switch the reserve off - the live ones decide, none = the providers entry below
    t2 = [x for x in (c0.get('tier2') if c0 is not None and isinstance(c0.get('tier2'), list) else [])
          if _by_id(model.get('tunnels'), x) is not None or _by_id(model.get('openvpn'), x) is not None]
    if t2:
        n = provider_of_tunnel(model, t2[0])
        if isinstance(n, str) and n:
            return n
    prim = primary_name(model)
    for name, p in sorted(_roles(model).items()):
        if p.get('role') == 'reserve' and name != prim:
            return name
    return None


def providers(model):
    """-> [{'id': 'p1'.., 'name', 'role': 'primary' | 'reserve' | 'none', 'accounts': ['wg:<identity>' | 'ovpn:<entry>'], 'profile', 'plan'}]:
    the primary first, then the others by name. The accounts are the keys of ov_ctl.account_of."""
    prim = primary_name(model)
    roles = _roles(model)
    res = reserve_name(model)
    acc = {}
    for i in model.get('identities') or []:
        if isinstance(i, dict) and isinstance(i.get('id'), str):
            acc.setdefault(_ident_provider(model, i), []).append('wg:' + i['id'])
    for e in model.get('openvpn') or []:
        if isinstance(e, dict) and isinstance(e.get('id'), str):
            n = _entry_provider(model, e)
            acc.setdefault(prim if n == '__primary__' else n, []).append('ovpn:' + e['id'])
    names = [prim] + sorted(x for x in acc if x != prim)
    out = []
    for k, name in enumerate(names):
        role = 'primary' if name == prim else ('reserve' if name == res else 'none')
        r = {'id': 'p%d' % (k + 1), 'name': name, 'role': role, 'accounts': acc.get(name) or [], 'profile': name if name in PROFILES else 'other'}
        plan = (roles.get(name) or {}).get('plan')
        if _int(plan) and plan >= 1:
            r['plan'] = int(plan)
        out.append(r)
    return out


def provider_of_tunnel(model, tid):
    """The provider name of a tunnel: a WireGuard tunnel by the identity of its ACTIVE server, an OpenVPN entry by its own provider."""
    t = _by_id(model.get('tunnels'), tid)
    if t is not None:
        s = _by_id(model.get('servers'), t.get('active'))
        ident = _by_id(model.get('identities'), (s or {}).get('identity') or t.get('identity'))
        return _ident_provider(model, ident) if ident is not None else None
    e = _by_id(model.get('openvpn'), tid)
    if e is not None:
        n = _entry_provider(model, e)
        return primary_name(model) if n == '__primary__' else n
    return None


def _usable(model, name):
    """(WireGuard servers, OpenVPN entries) of a provider that can run: usable servers of its identities, entries with hosts."""
    ids = {i['id'] for i in model.get('identities') or [] if isinstance(i, dict) and isinstance(i.get('id'), str)
           and _ident_provider(model, i) == name}
    wg = [s['id'] for s in model.get('servers') or [] if isinstance(s, dict) and s.get('identity') in ids and s.get('usable') is not False
          and s.get('enabled') is not False and not s.get('del') and isinstance(s.get('id'), str)]
    prim = primary_name(model)
    ov = []
    for e in model.get('openvpn') or []:
        if isinstance(e, dict) and isinstance(e.get('id'), str) and (e.get('servers') or []):
            n = _entry_provider(model, e)
            if (prim if n == '__primary__' else n) == name:
                ov.append(e['id'])
    return wg, ov


def pair_pref(model):
    """The channels of the pair in the order the module prefers them: its members, the reserve tier (tier2), the reserve's members."""
    c0 = _pair(model)
    if c0 is None:
        return []
    return list(c0.get('members') or []) + list(c0.get('tier2') or []) + list((c0.get('reserve') or {}).get('members') or [])


def _provider_server_ids(model, name):
    """review A05: the ids of EVERY WireGuard server (usable or not) of the provider's identities."""
    ids = {i['id'] for i in model.get('identities') or [] if isinstance(i, dict) and isinstance(i.get('id'), str)
           and _ident_provider(model, i) == name}
    return [s['id'] for s in model.get('servers') or [] if isinstance(s, dict) and s.get('identity') in ids and isinstance(s.get('id'), str)]


def _hosts_of(model, name):
    """{host} of every WireGuard server and OpenVPN host of a provider (S10: the overlap with the main provider = the same account)."""
    out = set()
    prim = primary_name(model)
    ids = {i['id'] for i in model.get('identities') or [] if isinstance(i, dict) and isinstance(i.get('id'), str)
           and _ident_provider(model, i) == name}
    for s in model.get('servers') or []:
        if isinstance(s, dict) and s.get('identity') in ids:
            for h in (s.get('host'), s.get('resolved_from')):
                if isinstance(h, str) and h:
                    out.add(h.lower())
    for e in model.get('openvpn') or []:
        if isinstance(e, dict):
            n = _entry_provider(model, e)
            if (prim if n == '__primary__' else n) == name:
                for h in e.get('servers') or []:
                    if isinstance(h, dict) and isinstance(h.get('host'), str) and h['host']:
                        out.add(h['host'].lower())
    return out


def set_reserve(model, name, plan=None):
    """The owner chooses the reserve provider (None / '' = no reserve). -> (new model, code key): 'OWN-PROVIDER-SAME-ACCOUNT' (VPN-OWN-576)
    when it is the primary provider (shared limits, shared failure), 'OWN-PROVIDER-NO-RESERVE' (571) when it has nothing that can run,
    'OWN-PROVIDER-PROFILE' (572) when set. Only one reserve in -111: the former reserve becomes 'none'."""
    m = copy.deepcopy(model)
    keep = [p for p in (m.get('providers') or []) if isinstance(p, dict) and isinstance(p.get('name'), str) and p.get('role') != 'reserve']
    if name in (None, ''):
        m['providers'] = keep
        return m, 'OWN-PROVIDER-FAILOVER-OFF'
    if name == primary_name(m):
        return copy.deepcopy(model), 'OWN-PROVIDER-SAME-ACCOUNT'
    wg, ov = _usable(m, name)
    if not wg and not ov:
        return copy.deepcopy(model), 'OWN-PROVIDER-NO-RESERVE'
    if _hosts_of(m, name) & _hosts_of(m, primary_name(m)):
        # Nano 098e1467 S10: a server host of the main provider under another label (a second .conf of the same NordVPN account without a
        # marker = 'other') - the same account: refused like the same provider
        return copy.deepcopy(model), 'OWN-PROVIDER-SAME-ACCOUNT'
    keep = [p for p in keep if p['name'] != name]
    r = {'name': name, 'role': 'reserve'}
    old = _roles(model).get(name) or {}
    if old.get('proto') in ('wg', 'ovpn'):  # a13-119: the same reserve provider keeps the protocol it starts with
        r['proto'] = old['proto']
    if old.get('prefer') is True:  # a13-120: ... and that it is the PREFERRED one (op provider_prefer)
        r['prefer'] = True
    if _int(plan) and plan >= 1:
        r['plan'] = int(plan)
    m['providers'] = keep + [r]
    return m, 'OWN-PROVIDER-PROFILE'


def _numof(v, prefix):
    mm = re.match(prefix + r'([0-9]{1,6})\Z', v) if isinstance(v, str) else None
    return int(mm.group(1)) if mm else 0


RANK_BAD = 20   # a13-119: a measured loss (%) at which the kept server of the reserve is no good start for a move
RANK_GOOD = 5   # ... and the loss under which another server of the reserve is taken instead


def best_start(wg, active, rank):
    """a13-119 (owner 03.12; MT6000 test: the first Proton server had 40 % loss, the move was rolled back): the server a reserve WireGuard
    tunnel waits on = the best MEASURED one. rank = {server id: [loss %, rtt ms | -1]} (the background loss probe, ov_loss.rank_facts).
    The kept `active` stays while it is not measured or its loss is under RANK_BAD (no flapping); otherwise the measured server with the
    least loss (< RANK_GOOD), then the least rtt, then the id; none good enough = the kept one."""
    if not isinstance(rank, dict) or active not in wg:
        return active
    r = rank.get(active)
    if not (isinstance(r, list) and len(r) >= 2 and isinstance(r[0], (int, float)) and r[0] >= RANK_BAD):
        return active
    cand = [(x[0], x[1] if x[1] >= 0 else 9999, sid) for sid, x in rank.items()
            if sid in wg and isinstance(x, list) and len(x) >= 2 and isinstance(x[0], (int, float)) and isinstance(x[1], (int, float)) and x[0] < RANK_GOOD]
    return min(cand)[2] if cand else active


def attach_reserve(model, keep_mode=0, plan=None, rank=None):
    """-> a model copy whose pair channel carries c['reserve'] = {'provider', 'members', 'primary', 'keep': [ids]} (no reserve = no key).
    The reserve's WireGuard member = the tunnel that already holds its servers, else a new tunnel 't<N>' / 'ovw<N>' over every usable
    server of every identity of the reserve (Proton: one key per .conf - the tunnel's identity follows its active server, apply_server);
    its OpenVPN member = its first entry no lane uses. keep_mode 0 = the WireGuard member is kept up (1.5), 1 = the OpenVPN member, 2 = both
    (only with >= 2 connections; else the WireGuard one). A member that does not exist is never kept."""
    m = copy.deepcopy(model)
    c = _pair(m)
    if c is None:
        return m
    c.pop('reserve', None)
    name = reserve_name(m)
    if name is None:
        return m
    t2 = [x for x in (c.get('tier2') if isinstance(c.get('tier2'), list) else []) if _by_id(m.get('tunnels'), x) is not None or _by_id(m.get('openvpn'), x) is not None]
    if t2:  # a13-122: the owner's order - the 3rd and 4th variant are the reserve tier as they are (no provider logic)
        sess = min(plan_sessions(provider_of_tunnel(m, x) or name, plan) for x in t2)
        km = keep_mode if keep_mode in (0, 1, 2) else 0
        if km == 2 and (sess < 2 or len(t2) < 2):
            km = 0
        wgm = [x for x in t2 if _by_id(m.get('tunnels'), x) is not None]
        ovm = [x for x in t2 if x not in wgm]
        # Nano X4: the kept member follows the PROTOCOL of the setting (0 = WireGuard, 1 = OpenVPN), not the place in the order
        if km == 1 and len(t2) > 1 and ovm:
            keep = [ovm[0]]
        elif km == 2:
            keep = list(t2)
        else:
            keep = [wgm[0]] if wgm else [t2[0]]
        # Nano X5: the protocol the reserve starts with (op variant_first / the 3rd variant) picks the primary member
        first = (_roles(m).get(name) or {}).get('proto')
        prim = ovm[0] if first == 'ovpn' and ovm else (wgm[0] if first == 'wg' and wgm else t2[0])
        # Nano X6: a WireGuard member whose kept server measures badly starts on the best measured one (a13-119), also for the order's tunnels
        for x in wgm:
            t = _by_id(m.get('tunnels'), x)
            wgu, _ov = _usable(m, provider_of_tunnel(m, x) or name)
            cand = [sid for sid in t.get('servers') or [] if sid in wgu]
            best = best_start(cand, t.get('active'), rank)
            if best != t.get('active') and best in cand:
                t['active'] = best
                s2 = _by_id(m.get('servers'), best)
                if isinstance(s2, dict) and s2.get('identity'):
                    t['identity'] = s2['identity']
        c['reserve'] = {'provider': name, 'members': t2, 'primary': prim, 'keep': keep, 'sessions': sess}
        if (_roles(m).get(name) or {}).get('prefer') is True:
            c['reserve']['prefer'] = True
        return m
    wg, ov = _usable(m, name)
    lane_members = set()
    for ch in m.get('channels') or []:
        if isinstance(ch, dict) and ch.get('role') == 'lane':
            lane_members.update(ch.get('members') or [])
    members = []
    if wg:
        t = None
        for x in m.get('tunnels') or []:
            if isinstance(x, dict) and x.get('id') not in lane_members and x.get('id') not in (c.get('members') or []) \
                    and any(sid in wg for sid in x.get('servers') or []):
                t = x
                break
        if t is None:
            n = 1 + max([_numof(x.get('id'), 't') for x in m.get('tunnels') or [] if isinstance(x, dict)] + [0])
            d = 1 + max([_numof(x.get('dev'), 'ovw') for x in m.get('tunnels') or [] if isinstance(x, dict)] + [0])
            first = best_start(wg, wg[0], rank)  # a13-119: the best measured server, not the first by id
            act = _by_id(m.get('servers'), first)
            t = {'id': 't%d' % n, 'dev': 'ovw%d' % d, 'kind': 'wg', 'identity': act.get('identity'), 'servers': list(wg), 'active': first,
                 'cost': 0, 'provider': name}  # a13-149: no 'countries' = any country (an empty list = none: never walked)
            m.setdefault('tunnels', []).append(t)
        else:
            best = best_start(wg, t.get('active'), rank)  # a13-119: a kept server of 20 % loss and more is replaced by a measured good one
            if best != t.get('active') and best in (t.get('servers') or []):
                t['active'] = best
                s2 = _by_id(m.get('servers'), best)
                if isinstance(s2, dict) and s2.get('identity'):
                    t['identity'] = s2['identity']  # Proton: one key per .conf - the tunnel's identity follows its active server
        members.append(t['id'])
    for eid in ov:
        if eid not in lane_members and eid not in (c.get('members') or []):
            members.append(eid)
            break
    if not members:
        return m
    sess = plan_sessions(name, plan)
    km = keep_mode if keep_mode in (0, 1, 2) else 0
    if km == 2 and (sess < 2 or len(members) < 2):
        km = 0
    if km == 1 and len(members) > 1:
        keep = [members[1]]
    elif km == 2:
        keep = list(members)
    else:
        keep = [members[0]]
    # a13-119 (owner 03.12 «произвольный порядок вариантов»): the protocol the reserve provider starts with (model['providers'] entry 'proto':
    # 'wg' | 'ovpn', op variant_first); the member of that kind is the reserve's primary, else the first member as before
    first = (_roles(m).get(name) or {}).get('proto')
    prim = members[0]
    if first == 'ovpn' and len(members) > 1 and members[-1] != members[0] and _by_id(m.get('openvpn'), members[-1]) is not None:
        prim = members[-1]
    c['reserve'] = {'provider': name, 'members': members, 'primary': prim, 'keep': keep, 'sessions': sess}
    if (_roles(m).get(name) or {}).get('prefer') is True:  # a13-120: the owner prefers the reserve provider (ov_provctl._prefer_reserve)
        c['reserve']['prefer'] = True
    return m


# -- a13-122 (owner 04.12): the ORDER of the variants «provider + protocol» ------------------------------------------------------------
# The owner writes the order: 1 = the pair's main channel, 2 = its second channel (the bridge), 3 and 4 = the reserve tier (c['tier2']); the walk of
# the servers inside a channel, the bridge and the way back stay as they were. model['variants'] = [{provider, proto: 'wg' | 'ovpn'}] (2..4).
VARIANTS_MAX = 4


def variant_member(model, provider, proto, create=False):
    """The channel that runs the variant: a WireGuard tunnel that holds the provider's servers and is no lane's, or an OpenVPN entry of the
    provider (one a lane shares is fine). create: a missing WireGuard tunnel is made over every usable server of the provider (the model is
    changed). -> the id, or None when the provider has nothing of that protocol."""
    if proto not in ('wg', 'ovpn'):
        return None
    wg, ov = _usable(model, provider)
    if proto == 'ovpn':
        # review A05 / round 2: an entry is a channel only with a host the WALK may take (ov_ovprof.host_ok: not switched off, not away, in the line's
        # countries); round 2 A03: the pair's channels (members, tier2, reserve) come first, like for WireGuard
        pref = pair_pref(model)
        for eid in [x for x in pref if x in ov] + [x for x in ov if x not in pref]:
            e = _by_id(model.get('openvpn'), eid)
            if e is not None and any(isinstance(h, dict) and ov_ovprof.host_ok(e, h) for h in e.get('servers') or []):
                return eid
        return None
    if not wg:
        return None
    lane_members = set()
    for ch in model.get('channels') or []:
        if isinstance(ch, dict) and ch.get('role') == 'lane':
            lane_members.update(ch.get('members') or [])
    # review A05: a WireGuard tunnel is THIS provider's only when every server it holds belongs to the provider (a mixed tunnel is never taken);
    # review A03: the channels of the pair (members, tier2, reserve) come first - never «the first tunnel of the provider» that may be another channel's
    own = set(_provider_server_ids(model, provider))
    pref = pair_pref(model)
    tunnels = [x for x in model.get('tunnels') or [] if isinstance(x, dict)]
    ordered = [x for tid in pref for x in tunnels if x.get('id') == tid] + [x for x in tunnels if x.get('id') not in pref]
    for x in ordered:
        sv = [sid for sid in x.get('servers') or [] if isinstance(sid, str)]
        if x.get('id') not in lane_members and any(sid in wg for sid in sv) and all(sid in own for sid in sv):
            return x['id']
    if not create:
        return None
    n = 1 + max([_numof(x.get('id'), 't') for x in model.get('tunnels') or [] if isinstance(x, dict)] + [0])
    d = 1 + max([_numof(x.get('dev'), 'ovw') for x in model.get('tunnels') or [] if isinstance(x, dict)] + [0])
    act = _by_id(model.get('servers'), wg[0])
    t = {'id': 't%d' % n, 'dev': 'ovw%d' % d, 'kind': 'wg', 'identity': act.get('identity'), 'servers': list(wg), 'active': wg[0],
         'cost': 0, 'provider': provider}  # a13-149: no 'countries' = any country
    model.setdefault('tunnels', []).append(t)
    return t['id']


def apply_variants(model, order):
    """-> (new model, None) or (the model unchanged, why): why 'form' (not 2..4 {provider, proto}), 'unknown' (a provider the copy does not know),
    'duplicate' (a variant twice, or two variants that are the same channel), 'no_member' (the provider has nothing of that protocol; the index
    is in the second value of the refusal: (model, why, i)). The pair's members = the 1st and 2nd variant (the 1st = primary), c['tier2'] = the
    3rd and 4th; the active channel stays when it is still a member, else the 1st. The reserve provider of model['providers'] = the provider of the
    3rd variant (its plan / flags stay when it is the same one)."""
    if not isinstance(order, list) or not 2 <= len(order) <= VARIANTS_MAX:
        return model, 'form'
    known = [p['name'] for p in providers(model)]
    seen = set()
    for i, v in enumerate(order):
        if not isinstance(v, dict) or v.get('proto') not in ('wg', 'ovpn') or not isinstance(v.get('provider'), str):
            return model, 'form'
        if v['provider'] not in known:
            return model, 'unknown'
        if (v['provider'], v['proto']) in seen:
            return model, 'duplicate'
        seen.add((v['provider'], v['proto']))
    m = copy.deepcopy(model)
    c = _pair(m)
    if c is None:
        return model, 'unknown'
    ids = []
    for i, v in enumerate(order):
        mid = variant_member(m, v['provider'], v['proto'], True)
        if mid is None:
            return model, 'no_member'
        if mid in ids:
            return model, 'duplicate'
        ids.append(mid)
    c['members'] = ids[:2]
    c['primary'] = ids[0]
    if c.get('active') not in c['members']:
        c['active'] = ids[0]
    c.pop('reserve', None)
    if len(ids) > 2:
        c['tier2'] = ids[2:]
    else:
        c.pop('tier2', None)
    m['variants'] = [{'provider': v['provider'], 'proto': v['proto']} for v in order]
    old = _roles(model)
    keep = [p for p in (m.get('providers') or []) if isinstance(p, dict) and isinstance(p.get('name'), str) and p.get('role') != 'reserve']
    if len(ids) > 2:
        rname = provider_of_tunnel(m, ids[2])
        r = {'name': rname, 'role': 'reserve', 'proto': order[2]['proto']}  # Nano X5: the 3rd variant's protocol is the reserve's start
        if rname in old and old[rname].get('role') == 'reserve':
            r.update({k: v for k, v in old[rname].items() if k in ('plan', 'prefer')})
        keep = [p for p in keep if p['name'] != rname] + [r]
    m['providers'] = keep
    if not m['providers']:
        m.pop('providers')
    return m, None


def tier_members(model, tier):
    c = _pair(model)
    if c is None:
        return []
    if tier == 'reserve':
        r = c.get('reserve') if isinstance(c.get('reserve'), dict) else {}
        return list(r.get('members') or [])
    return list(c.get('members') or [])


def tier_view(model, tier, active=None, members=None):
    """A copy of the model whose pair channel is ONE provider's tier: members / primary of that tier (members = a narrower list: the
    reserve at rest walks only its kept protocol), active = the tier's carrier (given, else the channel's active when it is of the tier,
    else the tier's primary). The 'reserve' / 'on' keys are dropped: ov_ctl.decide sees a plain pair of one provider (G1-G9 unchanged)."""
    # a shallow view (every caller is pure: ov_ctl.decide never changes the model): only the pair channel is a new object
    m = dict(model)
    m['channels'] = [dict(x) if isinstance(x, dict) and x.get('role') == 'pair' else x for x in model.get('channels') or []]
    c = _pair(m)
    if c is None:
        return m
    r = c.get('reserve') if isinstance(c.get('reserve'), dict) else {}
    if tier == 'reserve':
        mem = [x for x in (members if members is not None else r.get('members') or []) if x in (r.get('members') or [])]
        prim = r.get('primary') if r.get('primary') in mem else (mem[0] if mem else None)
    else:
        mem = [x for x in (members if members is not None else c.get('members') or []) if x in (c.get('members') or [])]
        prim = c.get('primary') if c.get('primary') in mem else (mem[0] if mem else None)
    c['members'] = mem
    c['primary'] = prim
    c['active'] = active if active in mem else (c.get('active') if c.get('active') in mem else prim)
    c.pop('reserve', None)
    c.pop('on', None)
    return m


# -- the account's login list per provider (ovpn-logins.json v2, spec 1.3) --------------------------------------------------------
LOGIN_KEYS = ('logins', 'last', 'unclean')


def logins_split(saved, primary):
    """ovpn-logins.json (v1 = one account: {boot, t, logins, last?, unclean?}; v2 = {v: 2, boot, t, accounts: {name: {logins, last?,
    unclean?}}}) -> {provider name: a v1-shaped doc (boot / t of the file)}: an old file is the PRIMARY provider's list (no pace is lost by
    the package upgrade)."""
    if not isinstance(saved, dict):
        return {}
    head = {k: saved[k] for k in ('boot', 't') if k in saved}
    out = {}
    if saved.get('v') == 2 and isinstance(saved.get('accounts'), dict):
        for name in sorted(saved['accounts']):
            a = saved['accounts'][name]
            if isinstance(name, str) and isinstance(a, dict):
                d = dict(head)
                d.update({k: copy.deepcopy(a[k]) for k in LOGIN_KEYS if k in a})
                out[name] = d
        return out
    d = dict(head)
    d.update({k: copy.deepcopy(saved[k]) for k in LOGIN_KEYS if k in saved})
    out[primary if isinstance(primary, str) else 'other'] = d
    return out


def logins_join(docs, boot, now):
    """{provider name: a v1-shaped doc} -> the v2 file."""
    acc = {}
    for name in sorted(docs if isinstance(docs, dict) else {}):
        a = docs[name]
        if isinstance(name, str) and isinstance(a, dict):
            x = {k: copy.deepcopy(a[k]) for k in LOGIN_KEYS if k in a}
            if x:
                acc[name] = x
    return {'v': 2, 'boot': boot, 't': now, 'accounts': acc}


def session_limit(text):
    """Proton's AUTH_FAILED of the account's connection limit (VPN-OWN-569: no host or server is punished, the reserve's logins pause)."""
    return isinstance(text, str) and SESSION_LIMIT.lower() in text.lower()


def outage_estimate(n_wg, n_ovpn, gap, pace, wg_try=11):
    """item 27: the seconds without internet of a full outage of the main provider walked without the reserve as a bridge =
    n_wg x wg_try + n_ovpn x max(gap, 600 / pace) (rounded down to whole seconds)."""
    n_wg = n_wg if _int(n_wg) and n_wg > 0 else 0
    n_ovpn = n_ovpn if _int(n_ovpn) and n_ovpn > 0 else 0
    g = gap if isinstance(gap, (int, float)) and not isinstance(gap, bool) and gap > 0 else 0
    p = 600.0 / pace if isinstance(pace, (int, float)) and not isinstance(pace, bool) and pace > 0 else 0
    return int(n_wg * wg_try + n_ovpn * max(g, p))


def settings_ok(key, v):
    """A page value of an item-31 setting is a whole number inside its bounds."""
    b = BOUNDS.get(key)
    return b is not None and _int(v) and b[0] <= v <= b[1]


def cfg_of(settings):
    """The item-31 settings (module settings over SETTINGS; a bad value = the default)."""
    s = settings if isinstance(settings, dict) else {}
    return {k: (int(s[k]) if settings_ok(k, s.get(k)) else SETTINGS[k]) for k in KEYS}


# -- (b) a lane's «use the reserve provider» (spec 2.8 / G19, owner В2 30.11 ~22:05: per lane, OFF by default) -----------------------
def lane_reserve(c):
    """Does lane channel `c` use the reserve when its own walk is over? Only an explicit True (the owner's page / lane_create)."""
    return isinstance(c, dict) and c.get('role') == 'lane' and c.get('reserve') is True


def set_lane_reserve(model, cid, on):
    """The owner's per-lane flag (the hook of ov_servers lane_create / the lane row). -> (model, code key): OWN-UNKNOWN-ID for no such lane."""
    m = copy.deepcopy(model)
    for c in m.get('channels') or []:
        if isinstance(c, dict) and c.get('id') == cid and c.get('role') == 'lane':
            if on is True:
                c['reserve'] = True
            else:
                c.pop('reserve', None)
            return m, 'OWN-SETTING-SAVED'
    return copy.deepcopy(model), 'OWN-UNKNOWN-ID'


def boot_model(model):
    """critic -111 C1 / M1 (G20, spec S14): the model the boot starts with - the pair on its primary member and every lane on its own
    member when a power cut left them on the reserve (c['on'] / an active member that is not theirs). -> (model, changed). The provider
    state (prov, restored with its latches and its kept-up set) then decides again after the main provider's verdicts."""
    m = copy.deepcopy(model) if isinstance(model, dict) else model
    changed = False
    for c in (m or {}).get('channels') or []:
        if not isinstance(c, dict) or c.get('role') not in ('pair', 'lane'):
            continue
        mem = c.get('members') or []
        if c.get('on') is not None or (mem and c.get('active') not in mem):
            home = c.get('primary') if c.get('role') == 'pair' and c.get('primary') in mem else (mem[0] if mem else c.get('active'))
            c['active'] = home
            c.pop('on', None)
            changed = True
    return m, changed
