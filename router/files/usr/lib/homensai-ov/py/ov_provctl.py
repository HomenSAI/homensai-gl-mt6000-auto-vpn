# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 item 31: the decision of the PROVIDER level (pure; no I/O). Lua twin: lua/ov_provctl.lua (tests/test_ov_provctl111.py
and the stateful harness ov_stateful111.py replay every call on both). Design: the internal design notes section 2
(G10-G24) and its answers to the Nano reviews (section 9).

decide_providers(model, st, probes, now, cfg, wan, facts) runs ov_ctl.decide (the golden rule of ONE provider, G1-G9 unchanged) on the tier
view of the provider that carries the LAN and adds the provider level on top:
  G10/G11  the main provider carries; the reserve only once the main one is EXHAUSTED (exhausted(): every live server of both protocols tried
           in this episode, nothing in flight, the WAN warm, the episode not opened in this very tick - lesson Fable F1)
  G12      exhausted + the kept reserve tunnel answers now -> one route replace (do 'tier', VPN-OWN-561 then 560); else the reserve is walked
           by the golden rule (G13: its kept protocol first, then the other; break-before-make 568 with one connection)
  G14/G16  while the reserve carries / both are dead the main provider's walk and test go on BEHIND (its actions never touch the LAN); both
           dead = 566 once; the first answer takes the LAN (the main one first)
  G15      the way back after provider_return_after s of steady answers (563); a failure within return_flap = back at once (564, the window
           doubles up to return_max, return_reset s of calm on the main one = the base again)
  G17      the reserve as a bridge (562, owner 30.11 ~22:05: ON by default with the bridge on): provider_bridge_after s without internet while
           the main walk goes on; a main member answering bridge_confirm s = back (563 why=bridge); the walk exhausted = a full move (560
           why=from-bridge)
  G18      «hold the country»: the reserve only with a server in the held country (573) unless the hold allowed the leave
  G21      no verdict and no tier move without the WAN; a 561 said within WAN_GRACE s before the WAN-down verdict is withdrawn
  G22      the owner switches the failover off / removes the reserve while it carries: released at once (570)
The provider state lives in st['prov'] (kept apart from ov_ctl's own keys): on, mode, since, ep, said, said566, pa (the main tier's carrier
while the reserve carries), up (the reserve members kept up), swap (568 done: the WireGuard of the reserve down for its OpenVPN), ret
{after, back, calm}, manual, rst (the reserve tier's own ov_ctl state), latches of 565 / 567 / 573.

Act (besides ov_ctl's): {'do': 'tier', 'channel', 'tunnel': the new LAN carrier, 'tier': 'reserve' | 'primary', 'code', 'why', 'down': [reserve
members to take down], 'up': [reserve members to bring up], 'forced': True (a13-150 F10: the target
does not answer - the owner's command or a lane leaving a dead reserve - no handshake is waited for)} = one route replace in the pair table (never a gap: the blackhole stays);
{'do': 'keep', 'down', 'up'} = the reserve's kept tunnel changes (no LAN effect); an ov_ctl action of a reserve member carries 'tier':
'reserve' (and 'down' when break-before-make must take the WireGuard of the reserve down first)."""
import copy

import ov_codes
import ov_ctl
import ov_model
import ov_prov

WAN_GRACE = 10  # = ov_persist.WAN_GRACE: a 561 marked this close before the WAN-down verdict is withdrawn (the walk ran while the WAN went)


def C(key):
    return ov_codes.code(key)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _pair(model):
    for c in (model or {}).get('channels') or []:
        if isinstance(c, dict) and c.get('role') == 'pair':
            return c
    return None


def _ovpn_ids(model):
    return {e['id'] for e in (model or {}).get('openvpn') or [] if isinstance(e, dict) and isinstance(e.get('id'), str)}


def _prov(st):
    p = st.get('prov') if isinstance(st, dict) and isinstance(st.get('prov'), dict) else {}
    out = copy.deepcopy(p)
    out['on'] = 'reserve' if p.get('on') == 'reserve' else 'primary'
    if not isinstance(out.get('ret'), dict):
        out['ret'] = {}
    if not isinstance(out.get('rst'), dict):
        out['rst'] = {}
    if not isinstance(out.get('up'), list):
        out.pop('up', None)
    return out


def _view_strip(model, drop):
    """A tier view without the tunnels / entries of the other tier (decide never sees the other provider's members)."""
    m = model
    m['tunnels'] = [t for t in m.get('tunnels') or [] if t.get('id') not in drop]
    m['openvpn'] = [e for e in m.get('openvpn') or [] if e.get('id') not in drop]
    return m


def primary_view(model, active=None):
    c = _pair(model)
    r = (c or {}).get('reserve') if isinstance((c or {}).get('reserve'), dict) else {}
    return _view_strip(ov_prov.tier_view(model, 'primary', active), set(r.get('members') or []))


def reserve_view(model, active=None, members=None):
    c = _pair(model)
    return _view_strip(ov_prov.tier_view(model, 'reserve', active, members), set((c or {}).get('members') or []))


def _cfg_tier(cfg, sessions):
    """The ov_ctl settings of the reserve tier: with ONE connection no bridge between its protocols (two tunnels of one account), no test
    interface (it would be a second session); the kill switch on all-dead (never GL from the reserve)."""
    out = dict(cfg if isinstance(cfg, dict) else {})
    out['test'] = 'off'
    out['all_dead'] = 'killswitch'
    if sessions < 2:
        out['bridge'] = 'off'
    return out


def _facts_tier(facts, tids, drop=(), extra=None):
    """The facts of one tier: the per-member maps without the OTHER tier's members `drop` (the executors of both providers report into
    the same maps; a lane's entries stay - review D3)."""
    out = {}
    f = facts if isinstance(facts, dict) else {}
    for k, v in f.items():
        if k == 'reserve':
            continue
        if k == 'manual':  # critic -111 H2: the owner's hold of a member of THIS tier ({channel: member}) - never the tier form
            mh = {a: b for a, b in v.items() if b in tids} if isinstance(v, dict) and 'tier' not in v else {}
            if mh:
                out[k] = mh
            continue
        if isinstance(v, dict) and k in ('ovpn_next', 'ovpn_wait', 'ovpn_fresh', 'ovpn_untried', 'ovpn_cap', 'ovpn_busy', 'ovpn_tried', 'ovpn_silent'):
            out[k] = {a: b for a, b in v.items() if a in tids or a not in drop}
        elif isinstance(v, list) and k == 'gone':
            out[k] = [x for x in v if x in tids or x not in drop]
        else:
            out[k] = v
    if isinstance(extra, dict):
        out.update(extra)
    return out


def _dead(s, tid, need):
    return int((s.get('fails') or {}).get(tid) or 0) >= need


def _fresh_active(pp, m):
    """trio R9 (Codex): a way back from the reserve provider moves the LAN only on a FRESH ACTIVE answer of the main member (a ping or a
    fresh site answer - ov_ctl._fresh_answer; never a passive one)"""
    p = pp.get(m) if isinstance(pp, dict) else None
    # a13-137 F4: ov_ctl._fresh_answer is the one criterion (the map's fresh «yes» moves a passive member too; passive alone never)
    return isinstance(p, dict) and p.get('ok') is True and not p.get('held') and ov_ctl._fresh_answer(pp, m)  # R10: held = no session


def _tier_ok(pp, s, m):
    """a13-137 F3 (review C3): THE criterion of every tier move of the LAN (to the reserve provider, inside it, back to the main one, a
    lane to the reserve and back): the member answers now (no counted miss, nothing pending) AND its probe carries a fresh active answer
    (ov_ctl._fresh_answer: the readiness map's fresh «yes» through this tunnel)"""
    p = pp.get(m) if isinstance(pp, dict) else None
    # a13-149 (Codex 149 r3 / agent B3): a held OpenVPN member has no session - never a tier target (its probe carries no `ready`)
    return _ok_now(pp, s, m) and not (isinstance(p, dict) and p.get('held')) and ov_ctl._fresh_answer(pp, m)


def _rans(pp, s, m):
    """a13-149 (Codex 149 r3 / agent A1, Codex golden #6 / #13): a reserve member that ANSWERS NOW - its current probe is a fresh
    active answer, nothing pending, no session held; an old counted miss of the reserve tier does not count (the tier is not ticked
    while the main walk acts). The one predicate of the reserve's choice, of holding the GL hand-over and of the owner's command."""
    p = pp.get(m) if isinstance(pp, dict) else None
    return _probe_ok(pp, m) and m not in (s.get('pending') or {}) and not (isinstance(p, dict) and p.get('held')) \
        and ov_ctl._fresh_answer(pp, m)


def _auto_ok(s, f, now, cfg):
    """a13-149 (Codex golden #11): the guard of every automatic provider move by time (G11, G17): the WAN up and warm, the tick not
    late, no clock-jump window - the same as exhausted()"""
    ff = f if isinstance(f, dict) else {}
    return not (ff.get('late') is True or (ff.get('no_penalty') is True and ff.get('jumped') is not False) or s.get('wan') == 'down'
                or ov_ctl.cold(s, now, cfg))


def _home_pick(c, mem, pp, s, pa):
    """trio R5 (Codex): the main member a forced way back (failover off, «hold the country» released) takes - an answering one inside
    the held country first, else one inside the country, else the primary's active as before (the LAN must go somewhere; kill switch).
    a13-137 R11 (owner decision 13.12, «Да, подтверждаю»): failover off / «hold the country» / a removed reserve are OWNER COMMANDS -
    executed at once, not an automatic exception of the fresh-answer rule; the only AUTOMATIC exception is leaving a CONFIRMED-dead
    reserve (reserve_dead). The target becomes a carrier: the readiness map checks it with sites within online_carrier s (ov_online.due)
    and nothing ever bypasses the VPN (the kill switch holds the LAN)."""
    cand = [m for m in [c.get('primary')] + list(mem) if m in mem]
    ok_in = [m for m in cand if not ov_ctl._held_out(c, m) and _tier_ok(pp, s, m)]  # a13-137 F3: a fresh answer first
    if ok_in:
        return ok_in[0]
    if pa in cand and not ov_ctl._held_out(c, pa):  # trio R6: pa only as a member of this list
        return pa
    return next((m for m in cand if not ov_ctl._held_out(c, m)), pa)


def _probe_ok(probes, tid):
    p = probes.get(tid)
    return p.get('ok') is True if isinstance(p, dict) else p is True


def _ok_now(probes, s, tid):
    p = probes.get(tid)
    ok = p.get('ok') is True if isinstance(p, dict) else p is True
    return ok and int((s.get('fails') or {}).get(tid) or 0) == 0 and tid not in (s.get('pending') or {})


def exhausted(view, s, facts, now, cfg=None):
    """G11 on a tier view (one provider's pair): -> (True | False, info {'why', 'tried_wg', 'tried_ovpn', 'seconds', 'ep'}).
    True only when ALL hold in this tick: every member dead; the walk of each member over in THIS episode (WireGuard: walk_pick has no untried
    live server - known dead by the background check and removed ones do not count; OpenVPN: the executor offers no host now and no untried
    host waits for the login pace / gap - an account pause after a refusal IS the end); nothing in flight (no pending, the executor not
    connecting); the WAN up and warm, the tick not late, no clock jump; no episode opened in this very tick (Fable F1: the executor's facts of
    the death tick belong to the old episode). A tier without members / servers = exhausted at once (why=empty)."""
    cfg = ov_ctl._cfg(cfg)
    s = ov_ctl._st(s)
    f = facts if isinstance(facts, dict) else {}
    c = _pair(view)
    info = {'why': 'walk', 'tried_wg': 0, 'tried_ovpn': 0, 'seconds': 0, 'ep': None}
    if c is None:
        return False, info
    mem = list(c.get('members') or [])
    ovids = _ovpn_ids(view)
    if not mem or all((ov_model._by_id(view.get('tunnels') or [], m) is None or not ov_model._by_id(view['tunnels'], m).get('servers'))
                      and m not in ovids for m in mem):
        info['why'] = 'empty'
        return True, info
    # walkfix L2 (review B L2): a clock without NTP (no_penalty, jumped False) is no reason - «every server tried» never depends on the wall
    # clock (the walk runs on the monotonic clock); only a clock JUMP's no-penalty window holds (facts without 'jumped' = as before)
    if f.get('late') is True or (f.get('no_penalty') is True and f.get('jumped') is not False) or s.get('wan') == 'down' \
            or ov_ctl.cold(s, now, cfg):
        return False, info
    need = cfg['fails_needed']
    eps = []
    for m in mem:
        if not _dead(s, m, need) or m in (s.get('pending') or {}):
            return False, info
        ep = ((s.get('walk_ep') or {}).get(m))
        if _num(ep):
            if ep == now:  # F1: the episode opened in this tick - its facts are not known yet (one tick later)
                return False, info
            eps.append(ep)
        if m in ovids:
            if (f.get('ovpn_next') or {}).get(m) is True or (f.get('ovpn_busy') or {}).get(m) is True:
                return False, info
            w = (f.get('ovpn_wait') or {}).get(m)
            if (f.get('ovpn_fresh') or {}).get(m) is True and isinstance(w, list) and len(w) == 2 \
                    and ov_ctl.OVPN_WAIT_RULE.get(w[0]) in ov_ctl.PACE_RULES:
                return False, info  # an untried host waits for the login pace / gap: a wait, never the end (F9, a12-95)
            n = (f.get('ovpn_tried') or {}).get(m)
            info['tried_ovpn'] += int(n) if _num(n) and n > 0 else 0
        else:
            t = ov_model._by_id(view.get('tunnels') or [], m)
            if t is None or not t.get('servers'):
                continue
            skip = ov_ctl.walk_skip(s, m, now)
            sid, _fr, _n = ov_ctl.walk_pick(view, s, m, now, cfg, skip, ov_ctl.walk_avoid(view, m), first=True, fresh_only=True)
            if sid is not None:
                return False, info  # an untried live server is left (G1)
            info['tried_wg'] += len(ov_ctl._walk_tried(s, m, now, cfg))
    if eps:
        info['ep'] = min(eps)
        info['seconds'] = int(now - info['ep'])
    return True, info


def _ev(s, key, **kw):
    e = {'code': C(key)}
    for k in sorted(kw):
        if kw[k] is not None:
            e[k] = kw[k]
    s.setdefault('ev', []).append(e)


def _hold_ok(model, s, c, tid):
    """G18: may the reserve member `tid` carry while the pair holds its country? (no hold / the hold allowed the leave / its server is there)"""
    h = ov_model.hold_of(c)
    if h is None:
        return True
    hs = (s.get('hold') or {}).get(c['id']) if isinstance(s.get('hold'), dict) else None
    if isinstance(hs, dict) and _num(hs.get('out')):
        return True
    t = ov_model._by_id(model.get('tunnels') or [], tid)
    if t is not None:
        srv = ov_model._by_id(model.get('servers') or [], t.get('active'))
        return isinstance(srv, dict) and srv.get('country') == h['country']
    e = ov_model._by_id(model.get('openvpn') or [], tid)
    return isinstance(e, dict) and e.get('country') == h['country']


def _tier_act(c, tid, tier, key, why, **kw):
    a = {'do': 'tier', 'channel': c['id'], 'tunnel': tid, 'tier': tier, 'code': C(key), 'why': why}
    for k in sorted(kw):
        if kw[k] is not None:
            a[k] = kw[k]
    return a


def _up_list(prov, r):
    up = [x for x in (prov.get('up') or []) if x in (r.get('members') or [])]
    return up if up else list(r.get('keep') or [])


def _flap_after(cur, cfg, base):
    """S6/S9 of the reviews: the next return window after a flap = max(cur, min(2 x cur, return_max)) (120 -> 240 -> 480 -> 960, then 960;
    an owner window above return_max stays as set)."""
    mx = cfg['return_max']
    cur = cur if _num(cur) and cur > 0 else base
    return max(cur, min(2 * cur, mx))


def decide_providers(model, st, probes, now, cfg=None, wan=None, facts=None):
    """-> (act, st). Without a reserve on the pair (or with the failover off and the main provider carrying) = ov_ctl.decide on the main
    provider alone (the -110 behaviour)."""
    cfgd = cfg if isinstance(cfg, dict) else {}
    ccfg = ov_ctl._cfg(cfgd)
    pc = ov_prov.cfg_of(cfgd)
    f = facts if isinstance(facts, dict) else {}
    probes = probes if isinstance(probes, dict) else {}
    st = st if isinstance(st, dict) else {}
    c = _pair(model)
    r = c.get('reserve') if c is not None and isinstance(c.get('reserve'), dict) else None
    if r is not None and not r.get('members'):
        r = None
    prov = _prov(st)
    st0 = {k: v for k, v in st.items() if k != 'prov'}
    if c is None or (r is None and prov['on'] == 'primary'):
        act, s = ov_ctl.decide(model if r is None else primary_view(model), st0, probes, now, cfgd, wan, f)
        return act, s
    rmem = list((r or {}).get('members') or [])
    pmem = list(c.get('members') or [])
    need = ccfg['fails_needed']
    on = prov['on']
    if c.get('active') in rmem and on != 'reserve':  # critic -111 C1: the LAN is on the reserve (a boot / a failed move back)
        prov.update(on='reserve', mode=prov.get('mode') or 'full', pa=c.get('primary'))
        if isinstance(prov.get('ret'), dict):  # a13-148 (Codex 147 r1 #2): a move back that did not commit arms no flap guard (G15.4)
            prov['ret'].pop('back', None)
        for k in ('dark0', 'bfail', 'try_to'):
            prov.pop(k, None)
        if not _num(prov.get('since')):
            prov['since'] = now
        on = 'reserve'
    elif on == 'reserve' and r is not None and pc['provider_failover'] == 1 and c.get('active') not in rmem:
        # a13-148 (Codex 147 r1 #2): a move that did not commit is no recovery - the outage's evidence (dark, the silent marks) stays;
        # Codex 148 r1 #2: the outage start of before the move comes back and the next bridge waits BRIDGE_RETRY s (the main walk goes on)
        since0 = prov['since'] if _num(prov.get('since')) else now
        d0 = prov.pop('dark0', None)
        if _num(d0):
            prov['dark'] = d0
        tt = prov.pop('try_to', None)
        bf = {k: v for k, v in prov['bfail'].items() if _num(v) and 0 <= now - v < BRIDGE_RETRY} \
            if isinstance(prov.get('bfail'), dict) else {}
        if isinstance(tt, str):
            bf[tt] = now  # Codex 148 r3 #1: per member - two answering reserves never alternate on consecutive ticks
        if bf:
            prov['bfail'] = bf
        else:
            prov.pop('bfail', None)
        _to_primary(prov, now, lit=False)  # critic -111 H3: the move to the reserve did not commit (or the owner moved to a main member): no 570
        if r is not None and r.get('prefer') is True:  # Nano a121 X2: a move that did not commit is tried again after twice the window; the owner's own move back waits PREF_HOLD
            # a13-150 (Codex r3 A3): try_to is there = the move never committed (it goes in the tick after a commit; before: any return within 120 s)
            prov['pref_back' if isinstance(tt, str) and 0 <= now - since0 < 120 else 'pref_hold'] = now
        on = 'primary'
    elif on == 'reserve' and c.get('active') in rmem:  # a13-148 (Codex 148 r1 #2): the move to the reserve committed
        for k in ('dark0', 'bfail', 'try_to'):
            prov.pop(k, None)
    if on == 'reserve' and c.get('active') in rmem and \
            int((((prov.get('rst') if isinstance(prov.get('rst'), dict) else {}).get('fails') or {}).get(c['active'])) or 0) < need:
        # a13-155 (Codex 155-01): while the reserve carries, a member that needs a lane's session is no way: the WireGuard servers are walked,
        # the lane keeps its connection. A dead reserve: the login takes the session (ov_main.ovpn_claim)
        probes = {k: dict(v, ok=False) if k in pmem and isinstance(v, dict) and v.get('held') is True else v for k, v in probes.items()}
    pa = prov.get('pa') if on == 'reserve' and prov.get('pa') in pmem else (c.get('active') if c.get('active') in pmem else c.get('primary'))
    P = primary_view(model, pa)
    pp = {k: v for k, v in probes.items() if k in pmem}
    fp = _facts_tier(f, pmem, rmem)
    if on == 'primary' and r is not None and pc['provider_failover'] == 1 and pc['provider_bridge'] == 1 and pc['provider_bridge_silent'] == 1 \
            and ccfg['bridge'] == 'on' and wan is not False:  # a13-154: is a confirmed member of the reserve there? (heavy loss, ov_ctl.LOSS_MUTE)
        fp['reserve_live'] = _reserve_live(model, c, r, prov, {k: v for k, v in probes.items() if k in rmem}, prov.get('rst') or {}, st0, now) is not None
    # every probe but the reserve's: decide() also counts the LANE tunnels (their fails / answer windows / pending) - decide_lanes relies on it
    act, s = ov_ctl.decide(P, st0, {k: v for k, v in probes.items() if k not in rmem}, now, cfgd, wan, fp)
    if prov.get('boot') is not None:  # G20: the state came back from flash (ov_persist.restore): said once, the LAN starts on the main one
        b = prov.pop('boot')
        _ev(s, 'OWN-PROVIDER-RESTORED', was=b.get('was') if isinstance(b, dict) else None,
            exhausted=b.get('exhausted') if isinstance(b, dict) else None)
    s['prov'] = prov
    # -- the owner's changes first (G22): no reserve / failover off while the reserve carries -> released at once ----------------------
    if on == 'reserve' and (r is None or pc['provider_failover'] == 0 or c.get('active') not in rmem):
        back = _home_pick(c, pmem, pp, s, pa)
        a = _tier_act(c, back, 'primary', 'OWN-PROVIDER-FAILOVER-OFF', 'owner', down=_up_list(prov, r or {}) if pc['provider_failover'] == 0
                      or r is None else None, forced=None if _tier_ok(pp, s, back) else True)
        _to_primary(prov, now, lit=_tier_ok(pp, s, back))  # a13-148: the owner's release is a recovery only when that member answers
        if r is None or pc['provider_failover'] == 0:
            prov.pop('up', None)
            prov.pop('swap', None)
        return a, s
    if r is None or pc['provider_failover'] == 0:
        prov.pop('rst', None)
        if not prov.get('up') and on == 'primary' and not _num(prov.get('said')) and not _num(prov.get('said566')):
            s.pop('prov', None)  # Fable L1: the latches of the outage stay (561 / 566 once per outage across a failover off / on)
        return act, s
    if wan is False:
        prov.pop('unc', None)  # a13-149 (audit A1)
    if wan is False:  # G21: no verdict, no tier move; a 561 of the last WAN_GRACE s is withdrawn (the walk ran while the WAN went)
        if on == 'primary' and _num(prov.get('said_t')) and 0 <= now - prov['said_t'] <= WAN_GRACE:
            _ev(s, 'OWN-WAN-FAIL-WITHDRAWN', provider=1, code561=C('OWN-PROVIDER-EXHAUSTED'))
            prov.pop('said', None)
            prov.pop('said_t', None)
        if isinstance(prov.get('rst'), dict):
            # a13-150 (Codex r5 R1): the reserve's own state passes through the outage as the main one does. It was left as it stood: a change of
            # its server begun just before the outage was judged by its old start on the first tick after it, and the first misses while its
            # handshake came back counted at once - a working server of the reserve was blocked for 30 minutes
            _rwalk(model, r, prov, prov['rst'], {k: v for k, v in probes.items() if k in rmem}, now,
                   _cfg_tier(cfgd, r['sessions'] if _num(r.get('sessions')) else 1), {}, None, None, wan=False)
        return act, s
    if st0.get('wan') == 'down' and s.get('wan') != 'down':
        prov.pop('said566', None)  # a13-150 F6: «both providers dead» ends with its outage however it ended - after a WAN outage it is proven anew
    if on == 'primary' and st0.get('wan') == 'down' and s.get('wan') != 'down' and 'dark' in prov:
        # the WAN is back: ov_ctl starts its verdicts anew (fails, dead_since) - the WAN outage is no darkness of the servers here either
        prov.pop('dark')
        prov['lit'] = now
    if act.get('code') == C('OWN-TICK-LATE'):
        return act, s
    sessions = int(r.get('sessions') or 1)
    rcfg = _cfg_tier(cfgd, sessions)
    rst = prov['rst']
    rp = {k: v for k, v in probes.items() if k in rmem}
    fr = _facts_tier(f.get('reserve') if isinstance(f.get('reserve'), dict) else {}, rmem, pmem)
    for k in ('late', 'no_penalty', 'jumped'):
        # a13-150 (Codex r5 R2): the state of the clock holds for both tiers - without it a reserve server that refused a handshake because the
        # router's clock was not set yet (a start after a power cut) was blocked for 30 minutes
        if k in f and k not in fr:
            fr[k] = f[k]
    ovids = _ovpn_ids(model)
    mraw = f.get('manual') if isinstance(f.get('manual'), dict) else None
    man = None
    if mraw is not None and 'tier' in mraw:
        man = mraw
    elif mraw is not None:  # critic -111 H2: the daemon's form {channel: member} (manual.json, cmd_switch)
        mm = mraw.get(c['id'])
        if mm in rmem:
            man = {'tier': 'reserve', 'tunnel': mm}
        elif mm in pmem and on == 'reserve' and not prov.get('manual'):
            man = None
    model = _held_model(model, s, c, r, f.get('ovpn_host') if isinstance(f.get('ovpn_host'), dict) else None)
    if on == 'primary':
        out, s = _on_primary(model, c, r, s, prov, act, P, pp, rp, rst, rcfg, fp, fr, now, ccfg, cfgd, pc, need, ovids, man)
    else:
        out, s = _on_reserve(model, c, r, s, prov, act, P, pa, pp, rp, rst, rcfg, fp, fr, now, ccfg, cfgd, pc, need, ovids, man)
    return _carry(out, act), s


def _carry(out, act):
    """critic -111 M2: the main tier's verdicts of this tick (dead_now: the 054 lines; resolved: ASYNC-OK/FAIL, the blocks, the proof
    outcomes) travel with the act the provider level returns instead."""
    if out is act or not isinstance(out, dict):
        return out
    out = dict(out)
    for k in ('dead_now', 'resolved'):
        if act.get(k) and k not in out:
            out[k] = act[k]
    return out


def _to_primary(prov, now, lit=True):
    prov['on'] = 'primary'
    prov.pop('mode', None)
    prov.pop('pa', None)
    prov.pop('mdown', None)  # a13-124 / Nano a124 X1: a move ends the record of the held member that was down
    prov.pop('manual', None)
    prov.pop('pref_manual', None)
    prov['since'] = now
    prov.pop('said566', None)  # a13-149 (Codex r5 #7): the outage of both providers is over - the next one is proven anew
    if lit:  # a13-148 (Codex 147 r1 #2): only a move to an ANSWERING main member (a rollback / the owner's release keep the evidence)
        prov['lit'] = now  # a13-146 (Codex r1 M1): the LAN is back on the main provider - the failures before never count for a new outage


def _reserve_live(model, c, r, prov, rp, rst, s, now=None):
    """The reserve member that answers NOW among the kept ones (then any member), honouring the held country; None.
    a13-148 (Codex 148 r3 #3): with `now` (an automatic move) a member whose move just rolled back is skipped - another answering one
    is taken instead."""
    for m in _up_list(prov, r) + [x for x in r['members'] if x not in _up_list(prov, r)]:
        if now is not None and _bwait(prov, m, now):
            continue
        # a13-149 (Codex 149 r1 A2): an automatic move takes a member whose CURRENT probe is a fresh active answer even with an old
        # counted miss (the reserve tier's state is not ticked while the main walk acts - one lost probe blocked the bridge for 15 steps)
        ok = _tier_ok(rp, rst, m) or (now is not None and _rans(rp, rst, m))  # a13-149 r3: one predicate (_rans)
        if ok and _hold_ok(model, s, c, m):  # all-variants (Codex): a fresh answer
            return m
    return None


def _rwalk(model, r, prov, rst, rp, now, rcfg, fr, members, active, wan=True):
    """One ov_ctl.decide on the reserve tier (its own state, its own walk memory) -> (act, state)."""
    R = reserve_view(model, active, members)
    a, rs = ov_ctl.decide(R, rst, rp, now, rcfg, wan, fr)
    prov['rst'] = rs
    return a, rs


def _session_guard(model, r, prov, a, ovids, s):
    """G13 / I-SESS: an OpenVPN step of the reserve with ONE connection first takes its WireGuard down (break before make, VPN-OWN-568);
    a WireGuard step of the reserve after its OpenVPN carried takes the OpenVPN down. Marks the act 'tier': 'reserve'."""
    a['tier'] = 'reserve'
    tid = a.get('tunnel')
    if a.get('do') not in ('server', 'restart', 'switch') or tid not in r['members']:
        return a
    up = _up_list(prov, r)
    if int(r.get('sessions') or 1) >= 2:
        if tid not in up:
            prov['up'] = up + [tid]
            a['up'] = [tid]
        return a
    other = [x for x in up if x != tid]
    if other:
        a['down'] = other
        if tid in ovids:
            _ev(s, 'OWN-PROVIDER-SESSION-SWAP', tunnel=tid, down=','.join(other))
            prov['swap'] = True
        else:
            prov.pop('swap', None)
    prov['up'] = [tid]
    if tid not in up:
        a['up'] = [tid]
    return a


def _keep_back(prov, c, up, wg, ovids, need=False):
    """one connection: the OpenVPN member that took the place of the WireGuard one (568) is no use now -> it goes, the WireGuard one is kept up
    again | None (nothing was swapped). need = the LAN or the owner's command needs the WireGuard one: also when the owner keeps OpenVPN up
    (reserve_keep 1, Codex 150 r3 A2)"""
    if not ((need or prov.get('swap')) and up and all(x in ovids for x in up) and wg):
        return None
    prov['up'] = [wg[0]]
    prov.pop('swap', None)
    return {'do': 'keep', 'channel': c['id'], 'tier': 'reserve', 'down': up, 'up': [wg[0]], 'code': C('OWN-PROVIDER-RESERVE-DOWN'),
            'why': 'keep-back'}


def _maintain(model, c, r, s, prov, rp, rst, rcfg, fr, now, ovids):
    """The reserve at rest (G12, 1.5): only its kept member, no LAN. Its kept OpenVPN that died gives the keep back to the WireGuard member
    (no OpenVPN logins at rest); a dead kept WireGuard is walked over the reserve's WireGuard servers (565 once, 567 when it answers)."""
    up = _up_list(prov, r)
    wg = [x for x in r['members'] if x not in ovids]
    if _dead(rst, up[0] if up else None, ov_ctl._cfg(rcfg)['fails_needed']):
        a = _keep_back(prov, c, up, wg, ovids)
        if a is not None:
            return a
    a, rs = _rwalk(model, r, prov, rst, rp, now, rcfg, fr, up, up[0] if up else None)
    for d in a.get('dead_now') or []:
        if d.get('tunnel') in up:
            _ev(s, 'OWN-PROVIDER-RESERVE-DOWN', tunnel=d['tunnel'], provider=r.get('provider'))
            prov.pop('ready', None)
    if up and _ok_now(rp, rs, up[0]) and not prov.get('ready'):
        prov['ready'] = True
        _ev(s, 'OWN-PROVIDER-RESERVE-READY', tunnel=up[0], provider=r.get('provider'))
    if a.get('do') in ('server', 'restart', 'switch'):
        a = dict(_session_guard(model, r, prov, a, ovids, s), behind=True)  # a13-150 F4: the main provider carries - the upkeep never waits in the tick
        if a.get('do') == 'switch':  # inside the kept set (keep 'both'): no LAN effect
            a = {'do': 'keep', 'channel': c['id'], 'tier': 'reserve', 'up': [a['tunnel']], 'down': a.get('down') or [],
                 'code': C('OWN-PROVIDER-RESERVE-READY'), 'why': 'keep'}
        return a
    return None


BRIDGE_RETRY = 30  # s: a13-148 (Codex 148 r1 #2) - a bridge whose move did not commit is tried again only after this (the main walk goes on)
SILENT_N = 1  # a13-149 (owner 21.12 after matrix 148: «1 сервер»; 148 = 2 -> LAN gaps 70-87 s). a13-146: servers of the main provider failed within one outage before the reserve bridges at once (provider_bridge_silent)
SILENT_BACK = 15  # s: a failure marked this long before the outage verdict counts (the carrier's own server is marked on the verdict's tick)


def _claim(act):
    """a13-155 (matrix 154, 8 of 43 runs = the 8 longest gaps): the main provider's next step is a LOGIN that first takes the account's session
    from a lane (ov_ctl._carry_held). It takes seconds, NordVPN refused 7 of 8 of them (VPN-OWN-111), and nothing carried the LAN meanwhile
    beside an answering reserve."""
    return act.get('carry') is True and act.get('do') in ('server', 'restart')


def _unclaim(s):
    """The reserve takes the LAN in this tick: the claim is not made now - its 583 leaves the journal (the walk behind the reserve asks again)."""
    s['ev'] = [e for e in s.get('ev') or [] if e.get('step') != 'claim']


def _silent(s, c, dark, lit=None, f=None, ovids=()):
    """a13-146 (owner 20.12): how many distinct servers of the pair channel `c`'s members were SILENT since the outage began.
    a13-148 (Codex 147 r1 #1 / #4): WireGuard = ov_ctl's mute marks {tunnel: {server: t}} (no handshake: a silent attempt or the carrier
    dying without a fresh handshake - never a slow server, a cookie, a quality signal or a suspect account) of servers failed_at still
    holds; OpenVPN = the distinct hosts whose login failed by the network (facts ovpn_silent {member: [episode, n]}: never a success, an
    auth / start / command failure) - only of the member's CURRENT episode (its executor's episode == walk_ep, opened within this
    outage: the attempts of the previous episode never count in the tick a new one opens). Never a failure from before the carrier
    last answered (`lit`, prov['lit']: the end of the previous outage)."""
    since = dark - SILENT_BACK
    if _num(lit) and lit > since:
        since = lit
    fa = s.get('failed_at') if isinstance(s.get('failed_at'), dict) else {}
    mu = s.get('mute') if isinstance(s.get('mute'), dict) else {}
    seen = set()
    car = c.get('active')
    # a13-149 (Codex 149 r1 A1): the outage begins with the CARRIER's death (its server marked failed on the verdict tick, at most
    # SILENT_BACK s before the dark stamp); a spare member that failed while the carrier still answered is no evidence of this outage
    cf = fa.get(car) if isinstance(fa.get(car), dict) else {}
    ct = [t for t in cf.values() if _num(t) and since <= t <= dark]
    start = max(ct) if ct else dark  # a13-149 r3 (agent B4): the carrier's LAST failure up to the dark stamp - never an older server's

    def lo(m):
        return since if m == car else max(since, start)
    for m in c.get('members') or []:
        row = mu.get(m) if isinstance(mu.get(m), dict) else {}
        still = fa.get(m) if isinstance(fa.get(m), dict) else {}
        for sid, t in row.items():
            if isinstance(sid, str) and sid and _num(t) and t >= lo(m) and still.get(sid) == t:  # Codex 148 r1 #4: that very failure
                seen.add(sid)
        pb = (s.get('psil') if isinstance(s.get('psil'), dict) else {}).get(m)
        for sid, t in (pb if isinstance(pb, dict) else {}).items():  # a13-152: a bridge probe found it silent in this outage (ov_ctl.after)
            if isinstance(sid, str) and sid and _num(t) and t >= lo(m):
                seen.add(sid)
    n = len(seen)
    ff = f if isinstance(f, dict) else {}
    sil = ff.get('ovpn_silent') if isinstance(ff.get('ovpn_silent'), dict) else {}
    eps = s.get('walk_ep') if isinstance(s.get('walk_ep'), dict) else {}
    for m in c.get('members') or []:
        v, e = sil.get(m), eps.get(m)
        if m in ovids and isinstance(v, list) and len(v) == 2 and _num(v[0]) and _num(v[1]) and v[1] >= 1 and _num(e) and v[0] == e \
                and e >= lo(m):
            n += int(v[1])
    return n


def _bwait(prov, tid, now):
    """a13-148 (Codex 148 r1 #2 / r2 #4 / r3 #1): an automatic move onto reserve member `tid` rolled back less than BRIDGE_RETRY s ago ->
    True (the bridge, the full move of G11 / G13, the flap and the preferred move wait - each member by its OWN rollback time
    prov.bfail {member: t}; the owner's own choice and the main walk never do)"""
    b = prov.get('bfail') if isinstance(prov.get('bfail'), dict) else {}
    t = b.get(tid) if isinstance(tid, str) else None
    return bool(_num(t) and 0 <= now - t < BRIDGE_RETRY)


UNCONF_WAIT = 30  # s: a13-149 (audit A1, L-25 g) - two rounds of the readiness map (a new server is checked at once, then every 15 s)


def _unconfirmed(model, prov, r, rp, now, hosts=None):
    """a13-149 (audit A1, KNOWN-LIMITATIONS L-25 g): the reserve members that answer the ping while no site has confirmed them (`ready`
    False: e.g. one site of six opens - neither «yes» nor «dead») and since when, per server: prov['unc'] {member: [server, t]}. Such a
    member is worth waiting for UNCONF_WAIT s; then it counts as not answering for the reserve's WALK (its next server, the other member).
    The LAN still moves only on a fresh «yes», which is taken at any moment. A restart of the same server (the walk's first step) does not
    start the time anew, else its answering ping would end the walk every time; nor does a lost ping in between (Codex r5 #2: one miss
    every 30 s renewed the wait for ever); the WAN down does. -> {member: waited s} of the members that answer now"""
    old = prov.get('unc') if isinstance(prov.get('unc'), dict) else {}
    unc, out = {}, {}
    for m in r['members']:
        p = rp.get(m)
        up = isinstance(p, dict) and p.get('ok') is True
        if not isinstance(p, dict) or p.get('held') or (up and ov_ctl._fresh_answer(rp, m)) or (not up and m not in old):
            continue
        sid = ov_ctl.standing(model, m, hosts)
        o = old.get(m)
        same = isinstance(o, list) and len(o) == 2 and o[0] == sid and _num(o[1]) and o[1] <= now
        if not up and not same:
            continue
        unc[m] = o if same else [sid, now]
        if up:
            out[m] = now - unc[m][1]
    if unc:
        prov['unc'] = unc
    else:
        prov.pop('unc', None)
    return out


DORM_AGAIN = 300  # s: a13-149 (Codex r5 #1) - a dormant OpenVPN member of the reserve gets its next turn (a login) at the earliest then


def _dormant(prov, r, rp, rst, fr, need, now, ra, ovids):
    """a13-149 (Codex r5 #1): with ONE connection only the kept member of the reserve is up; the other one has no executor / no probe, so
    it was neither dead nor alive for the walk: the reserve's OpenVPN was never tried after its WireGuard servers failed and the reserve
    never counted as exhausted. While the kept one is dead (no attempt of it in flight) a member without a probe counts as dead and may be
    started: a WireGuard one walks its servers, an OpenVPN one gets a login once per DORM_AGAIN s (then its executor's own facts rule: the
    account's pace, gap and pause). -> (rp, fr) for the walk"""
    miss = [m for m in r['members'] if m not in rp and m not in _up_list(prov, r)]
    if not miss or not _dead(rst, ra, need) or ra in (rst.get('pending') or {}) or (fr.get('ovpn_busy') or {}).get(ra) is True:
        return rp, fr
    rp, fr, nx = dict(rp), dict(fr), dict(fr.get('ovpn_next') or {})
    for m in miss:
        rp[m] = {'ok': False}
        if m in ovids:
            t = (prov.get('dorm') or {}).get(m)
            nx[m] = not (_num(t) and 0 <= now - t < DORM_AGAIN)
    fr['ovpn_next'] = nx
    return rp, fr


def _next_round(prov, r, rst, now):
    """a13-150 F7: both providers are dead (566 said) and the LAN is dark: the reserve tier has no background test (one connection), its servers
    were tried once and then stood in their blocks (30 min and more) while only the active one was restarted. Every DORM_AGAIN s - the pace of
    a dormant OpenVPN member - its walk may take them all again."""
    if prov.get('said566') is None:
        prov.pop('round', None)
    elif not _num(prov.get('round')) or prov['round'] > now:
        prov['round'] = now
    elif now - prov['round'] >= DORM_AGAIN and not rst.get('pending'):
        prov['round'] = now
        prov['rst'] = rst = dict(rst, blocked={}, failed_at={k: v for k, v in (rst.get('failed_at') or {}).items() if k not in r['members']})
    return rst


def _dorm_turn(prov, a, rp0, ovids, now):
    """the dormant OpenVPN member the walk starts now: its next turn waits DORM_AGAIN s"""
    m = a.get('tunnel')
    if a.get('do') in ('server', 'restart') and m in ovids and m not in rp0:
        prov['dorm'] = dict(prov.get('dorm') or {}, **{m: now})


def _held_model(model, s, c, r, hosts=None):
    """a13-149 (Codex r5 #5): while the pair holds its country the reserve's WireGuard walks only its servers of that country (if it has
    any) - it went to a foreign server that may not carry, and a foreign one that answered kept it from its own country's server. An OpenVPN
    member is judged by the country of the host it runs on (Codex r6 #1: its profile's country refused a host inside the held country)"""
    h = ov_model.hold_of(c)
    hs = (s.get('hold') or {}).get(c['id']) if isinstance(s.get('hold'), dict) else None
    if h is None or (isinstance(hs, dict) and _num(hs.get('out'))):
        return model
    # one member with a server there is enough: the others (no server there) walk nothing meanwhile (Codex r8 #1)
    home = _home_member(model, r, h['country'])
    tun = [dict(t, countries=[h['country']]) if home and t.get('id') in r['members'] else t for t in model.get('tunnels') or []]
    ents = []
    for e in model.get('openvpn') or []:
        x = next((h for h in (e.get('servers') or []) if isinstance(h, dict) and h.get('host') == (hosts or {}).get(e.get('id'))), None) \
            if isinstance(e, dict) and e.get('id') in r['members'] and (hosts or {}).get(e.get('id')) else None
        ents.append(dict(e, country=x['country']) if x is not None and isinstance(x.get('country'), str) else e)
    out = dict(model, tunnels=tun)
    if isinstance(model.get('openvpn'), list):
        out['openvpn'] = ents
    return out


def _home_member(model, r, country):
    """a member of the reserve has a server (OpenVPN: only hosts) in `country`"""
    srv = {x.get('id'): x for x in model.get('servers') or [] if isinstance(x, dict)}
    return any(ov_model._srv_ok(srv.get(x)) and srv[x].get('country') == country for t in model.get('tunnels') or []
               if t.get('id') in r['members'] for x in t.get('servers') or []) \
        or any(isinstance(e, dict) and e.get('id') in r['members'] and e.get('countries') == [country] for e in model.get('openvpn') or [])


def _abroad(model, s, c, r, rp):
    """the reserve members that answer from outside the held country while a member of the reserve has a server inside it: they never stop
    the walk to it. a13-150 F14: also when that member is the one taken down for the answering one (one connection)"""
    h = ov_model.hold_of(c)
    if h is None or not _home_member(model, r, h['country']):
        return []
    return [m for m in r['members'] if _probe_ok(rp, m) and not _hold_ok(model, s, c, m)]


def _hold_act(act, c):
    """a13-148 (Codex 148 r3 #2): an answering reserve waits for its retry - never the GL hand-over meanwhile (the main walk goes on)"""
    if act.get('do') == 'gl-restore':
        return {'do': 'none', 'code': act.get('code'), 'channel': c['id'], 'all_dead': True}
    return act


def _go_reserve(c, prov, tid, now, mode, pa, why, key, s, info=None):
    prov['on'] = 'reserve'
    prov['mode'] = mode
    prov['since'] = now
    prov.pop('mdown', None)  # a13-124 / Nano a124 X1
    prov.pop('unc', None)
    prov['pa'] = pa
    rf = (prov.get('rst') or {}).get('fails') if isinstance(prov.get('rst'), dict) else None
    if isinstance(rf, dict) and tid in rf:
        # a13-149 (Codex 149 r2 A1/A2): the move is taken on the member's FRESH answer - its old counted misses go with it (else one
        # later miss = reserve_dead at once, past bridge_confirm; or _tier_ok refuses it during BRIDGE_RETRY and GL escapes)
        rf[tid] = 0
    if _num(prov.get('dark')):  # a13-148 (Codex 148 r1 #2): the outage start is kept until the move COMMITS (a rollback restores it)
        prov['dark0'] = prov['dark']
    prov['try_to'] = tid  # a13-148 (Codex 148 r2 #4): the target of this move (a rollback paces the automatic moves onto it)
    prov.pop('dark', None)
    _unclaim(s)
    i = info or {}
    return _tier_act(c, tid, 'reserve', key, why, tried=(i.get('tried_wg') or 0) + (i.get('tried_ovpn') or 0) if info else None,
                     seconds=i.get('seconds') if info else None)


PREF_HOLD = 3600  # s: after the owner moved back to the main provider by hand the preferred reserve does not take the LAN again


def _prefer_reserve(model, c, r, s, prov, rp, rst, now, ccfg, pc, carrier, hosts=None):
    """a13-120 (owner 04.12 «Proton основной, Nord резерв - постоянно»): the reserve provider the owner PREFERS (model providers entry 'prefer',
    op provider_prefer -> c['reserve']['prefer']) takes the LAN from the main provider once it has answered steadily for provider_return_after s
    (and switch_hold s after the last move) - the mirror of the way back; the move is held like an owner's one (prov['manual']): the main
    provider takes the LAN back only when the preferred one dies (the existing reserve_dead branch), and the preferred one comes again after
    twice the window of steady answers; an owner's move back by hand is respected PREF_HOLD s. -> the tier act or None."""
    rst = prov['rst'] if isinstance(prov.get('rst'), dict) else rst  # the upkeep above may have replaced the reserve tier state
    since = prov.get('since')
    if _num(since) and now - since < ccfg['hold']:
        return None
    if _num(prov.get('pref_hold')) and 0 <= now - prov['pref_hold'] < PREF_HOLD:
        return None
    after = pc['provider_return_after']
    if _num(prov.get('pref_back')) and 0 <= now - prov['pref_back'] < 2 * after:
        return None
    live = _reserve_live(model, c, r, prov, rp, rst, s, now)
    if live is None:
        prov.pop('pref_ok', None)
        prov.pop('pref_m', None)
        return None
    who = '%s|%s' % (live, ov_ctl.standing(model, live, hosts))
    if not _num(prov.get('pref_ok')) or prov.get('pref_m', who) != who:  # a13-149 (Codex r5 #12): the steady time of THIS member and server
        prov['pref_ok'] = now
    prov['pref_m'] = who
    if now - prov['pref_ok'] < after:
        return None
    prov.pop('pref_ok', None)
    a = _go_reserve(c, prov, live, now, 'full', carrier, 'prefer', 'OWN-PROVIDER-FAILOVER', s)
    prov['manual'] = True
    prov['pref_manual'] = True  # the hold was set by the preference (Nano a121 X1: it ends with the preference)
    a['from'] = carrier
    a['from_provider'] = ov_prov.primary_name(model)
    a['to_provider'] = r.get('provider')
    return a


def _on_primary(model, c, r, s, prov, act, P, pp, rp, rst, rcfg, fp, fr, now, ccfg, cfgd, pc, need, ovids, man):
    carrier = c.get('active')
    if act.get('do') == 'gl-restore' and prov.get('said566') is None:  # all_dead=gl only after both providers are dead (G16)
        act = {'do': 'none', 'code': act.get('code'), 'channel': c['id'], 'all_dead': True}
    if man is not None and man.get('tier') == 'reserve':  # G15.7 / S12: the owner's «switch here» on an answering reserve member
        tid = man.get('tunnel') if man.get('tunnel') in r['members'] else None
        ans = tid is not None and _rans(rp, rst, tid)  # a13-137 F3; a13-149 r3 (Codex golden #13): an old miss never refuses the owner
        if ans and _hold_ok(model, s, c, tid):
            a = _go_reserve(c, prov, tid, now, 'manual', carrier, 'owner', 'OWN-PROVIDER-FAILOVER', s)
            prov['manual'] = True
            prov.pop('mdown', None)
            return a, s
        # a13-124 (stand 04.12: VPN-OWN-565 why=manual every ~2 s, ~110 lines in 4 min while the held reserve member was dead): once per episode -
        # the record says which member is down; it is said again only after the member answered (or the hold changed)
        # a13-150 F17: it answers from outside the held country (the hold sent the LAN back at once: a move every second for ever) - the LAN stays,
        # the reserve goes to its server inside the country (below) and the move follows; none there = the command waits for the hold to end
        far = '%s|hold' % tid if ans else tid
        if prov.get('mdown') != far:
            prov['mdown'] = far
            if ans:
                _ev(s, 'OWN-PROVIDER-RESERVE-HOLD', country=(ov_model.hold_of(c) or {}).get('country'), why='hold')
            else:
                _ev(s, 'OWN-PROVIDER-RESERVE-DOWN', tunnel=tid, why='manual')
    elif prov.get('mdown') is not None:
        prov.pop('mdown', None)
    dark = act.get('do') != 'switch' and _dead(s, carrier, need)
    if dark:
        if not _num(prov.get('dark')):
            prov['dark'] = now
    elif 'dark' in prov and _rans(pp, s, carrier):
        # a13-149 (self-audit 22.12 A1; matrix 148: 142-149 s to the bridge, 562 said seconds=30): only a fresh ACTIVE answer through the
        # carrier ends the outage. A server that shook hands but passes no data (its misses start at 0 again) ends nothing: the outage
        # clock and the silent marks stay and the next dead verdict counts on from the same start
        prov.pop('dark')
        prov['lit'] = now  # a13-146 (Codex r1 M1): the outage ended - its failures never count for a later one (_silent)
    if not dark and prov.get('said566') is not None and _rans(pp, s, carrier):
        # a13-149 (Codex r5 #7): a later outage never hands the LAN to GL on this one's «all dead»; a13-150 F6: also after a power cut inside
        # the outage (566 comes back from flash, `dark` does not)
        prov.pop('said566')
    # G15.4: the main one failed within return_flap of the return -> back to the reserve at once (no new walk of the main one)
    back = (prov.get('ret') or {}).get('back')
    if dark and _num(back) and 0 <= now - back <= ccfg['return_flap'] and not man:
        live = _reserve_live(model, c, r, prov, rp, rst, s, now)
        cur = (prov.get('ret') or {}).get('after')
        prov['ret'] = {'after': _flap_after(cur, ccfg, pc['provider_return_after'])}
        if live is not None and not _bwait(prov, live, now):
            a = _go_reserve(c, prov, live, now, 'full', carrier, 'flap', 'OWN-PROVIDER-RETURN-FLAP', s)
            a['after'] = prov['ret']['after']
            return a, s
        prov['ret']['flap'] = now
    if 'dark' not in prov:  # a13-149 (self-audit A1): the delayed flap lasts as long as its outage
        prov['ret'].pop('flap', None)
    if _num(back) and not dark and now - back >= ccfg['return_reset']:  # calm on the main one: the base window again
        prov['ret'] = {}
    if r.get('prefer') is True and not dark and not man and (act.get('do') == 'none' or act.get('optional') is True):  # the main tier's optional step (a spare member) never holds the move  # a13-120: the PREFERRED reserve provider
        if act.get('optional') is True:  # the main tier's optional step blocks the reserve's own upkeep below: refresh its tier state here
            tmp, ts = copy.deepcopy(prov), copy.deepcopy(s)  # Nano a121 X3: on COPIES - the act of the upkeep is dropped, so its other effects (up / swap / events) must not stay
            _maintain(model, c, r, ts, tmp, rp, rst, rcfg, fr, now, ovids)
            if isinstance(tmp.get('rst'), dict):
                prov['rst'] = tmp['rst']
        a = _prefer_reserve(model, c, r, s, prov, rp, rst, now, ccfg, pc, carrier, fp.get('ovpn_host'))
        if a is not None:
            return a, s
    waited = {}
    if _num(prov.get('dark')):
        waited = _unconfirmed(model, prov, r, rp, now, fp.get('ovpn_host'))  # a13-149 (audit A1): counted from the start of the outage
    else:
        prov.pop('unc', None)
    # G11 before the main tier's act: once every untried server is tried, its later rounds are the TEST, not the walk - the provider
    # level goes first (an act of the main tier that is not executed changes nothing: its bookkeeping is after() / start_pending())
    ex, info = exhausted(P, s, fp, now, ccfg) if dark and act.get('do') != 'switch' else (False, None)
    flap_dark = dark and _num((prov.get('ret') or {}).get('flap'))
    if ex or flap_dark:
        ep = info['ep'] if info and info.get('ep') is not None else prov.get('ep')
        if ex and prov.get('said') != ep:
            prov['said'] = ep
            prov['said_t'] = now
            prov['ep'] = ep
            _ev(s, 'OWN-PROVIDER-EXHAUSTED', tried_wg=info['tried_wg'], tried_ovpn=info['tried_ovpn'], seconds=info['seconds'],
                why=info['why'], provider=ov_prov.primary_name(model))
        live = _reserve_live(model, c, r, prov, rp, rst, s, now)
        if live is None and any(_rans(rp, rst, m) and _hold_ok(model, s, c, m) for m in r['members']) and act.get('do') == 'gl-restore':
            return _hold_act(act, c), s  # a13-149 r3 (Codex golden #6 / agent A1): a reserve that answers now never lets the LAN go to GL
        if live is None and any(_bwait(prov, m, now) and _tier_ok(rp, rst, m) and _hold_ok(model, s, c, m) for m in r['members']):
            return _hold_act(act, c), s  # a13-148 (Codex 148 r3 #2): an answering reserve waits for its retry - no GL, no 573
        # a13-149 (audit A1 / A2): only a member the held country keeps out and one still waited for (UNCONF_WAIT) stop the reserve's walk;
        # a held OpenVPN member (its host answers, no session) is no answer to wait for - the walk below gives it its login
        far = _abroad(model, s, c, r, rp)
        wait = [m for m in r['members'] if m not in far and waited.get(m, UNCONF_WAIT) < UNCONF_WAIT]
        if live is None and (wait or any(m not in waited and m not in far and _ok_now(rp, rst, m) and not (rp.get(m) or {}).get('held')
                                         and not _hold_ok(model, s, c, m) for m in r['members'])):
            if prov.get('said573') != ep:
                prov['said573'] = ep
                # a13-142 F2 (MT3000 18.12 19:12:58: VPN-OWN-573 without a country - no hold was on, the answering reserve only lacked a
                # fresh site «yes»): the line says which of the two kept the reserve unused - why=hold (the held country) | unconfirmed
                h = ov_model.hold_of(c)
                _ev(s, 'OWN-PROVIDER-RESERVE-HOLD', country=(h or {}).get('country'),
                    why='hold' if h is not None and not any(_ok_now(rp, rst, m) and _hold_ok(model, s, c, m) for m in r['members'])
                    else 'unconfirmed')
            return (_hold_act(act, c) if wait else act), s  # Codex r5 #7: never GL inside the bounded wait for a confirmation
        if live is not None and flap_dark:  # a13-149 r3 (Codex golden #4 / agent A2; r4 #2: also once exhausted): a delayed return flap is 564, never 560 walk
            a = _go_reserve(c, prov, live, now, 'full', carrier, 'flap', 'OWN-PROVIDER-RETURN-FLAP', s)
            a['after'] = (prov.get('ret') or {}).get('after')
            return a, s
        if live is not None:
            why = 'test' if prov.get('said566') is not None and prov.get('said566') == ep else 'walk'
            a = _go_reserve(c, prov, live, now, 'full', carrier, why, 'OWN-PROVIDER-FAILOVER', s, info)
            a['from'] = carrier
            a['from_provider'] = ov_prov.primary_name(model)
            a['to_provider'] = r.get('provider')
            return a, s
        # G13: the reserve is walked for the LAN (all its members), the LAN waits on the kill switch
        ra = _up_list(prov, r)[0]
        rst = _next_round(prov, r, rst, now)
        rp0 = rp
        if waited or far:
            rp = dict(rp, **{m: {'ok': False} for m in list(waited) + far})
        rp, fr = _dormant(prov, r, rp, rst, fr, ov_ctl._cfg(rcfg)['fails_needed'], now, ra, ovids)
        a, rs = _rwalk(model, r, prov, rst, rp, now, rcfg, fr, None, ra)
        _dorm_turn(prov, a, rp0, ovids, now)
        if a.get('do') == 'switch' and not _hold_ok(model, s, c, a.get('tunnel')):
            a = {'do': 'none'}  # a13-150 F12: never a carrier outside the held country
        if a.get('do') == 'switch' and _tier_ok(rp, rs, a.get('tunnel')) and not _bwait(prov, a.get('tunnel'), now):  # a13-137 F3; a13-148
            if not flap_dark:
                t = _go_reserve(c, prov, a['tunnel'], now, 'full', carrier, 'walk', 'OWN-PROVIDER-FAILOVER', s, info)
            else:  # a13-149 r3: the delayed flap (see above)
                t = _go_reserve(c, prov, a['tunnel'], now, 'full', carrier, 'flap', 'OWN-PROVIDER-RETURN-FLAP', s)
                t['after'] = (prov.get('ret') or {}).get('after')
            prov['up'] = [a['tunnel']]
            return t, s
        rex, _ri = exhausted(reserve_view(model, ra), rs, fr, now, rcfg)
        if rex and ex and prov.get('said566') != ep:
            prov['said566'] = ep
            _ev(s, 'OWN-PROVIDER-ALL-DEAD', provider=r.get('provider'))
        if a.get('do') in ('server', 'restart', 'switch'):
            if a.get('do') == 'switch':
                a = dict(a, do='keep', up=[a['tunnel']], code=C('OWN-PROVIDER-RESERVE-DOWN'), why='walk')
                prov['up'] = [a['tunnel']]
                return a, s
            return _session_guard(model, r, prov, a, ovids, s), s
        return act, s
    # G17 (owner В1): the reserve as a bridge after provider_bridge_after s without internet while the main walk goes on (bridge on).
    # a13-146 (owner 20.12 «мост сразу при молчании»): or at once when SILENT_N servers of the main provider failed within this outage
    # (provider_bridge_silent, on by default): the stand 20.12 - 8 NordVPN servers in a row gave no handshake for ~3 min while only one
    # address was blocked, the LAN waited 118 s for the 60-s timer
    if dark and pc['provider_bridge'] == 1 and ccfg['bridge'] == 'on' and _num(prov.get('dark')) and \
            all(_dead(s, m, need) or (_claim(act) and m == act.get('tunnel')) or (pp.get(m) or {}).get('held') is True for m in c.get('members') or []) and \
            _auto_ok(dict(s, wan_up=None), fp, now, ccfg):  # a13-149 r3 (Codex golden #11); a13-155: a member that needs a login carries nothing now; a13-156: nor while that login waits
        # a13-152 (audit LA-1): the 180 s after the line came back forbade the bridge onto a CONFIRMED reserve (181 s of a dark LAN instead of
        # 17); the window protects the main servers from verdicts, a bridge judges nobody
        dk = prov['dark']
        quiet = _silent(s, c, dk, prov.get('lit'), fp, ovids) if pc['provider_bridge_silent'] == 1 else 0
        login = _claim(act) and pc['provider_bridge_silent'] == 1
        if now - dk >= pc['provider_bridge_after'] or quiet >= SILENT_N or login:
            live = _reserve_live(model, c, r, prov, rp, rst, s, now)
            if live is not None and not _bwait(prov, live, now):  # a13-148: a rolled-back bridge onto it waits BRIDGE_RETRY s
                late = now - dk >= pc['provider_bridge_after']
                why = 'bridge' if late else 'silent' if quiet >= SILENT_N else 'login'
                a = _go_reserve(c, prov, live, now, 'bridge', carrier, why, 'OWN-PROVIDER-BRIDGE', s)
                a['seconds'] = int(now - dk)
                if why == 'silent':
                    a['silent'] = quiet
                return a, s
            up = _up_list(prov, r)
            quit_ = waited.get(up[0], 0) >= UNCONF_WAIT
            # a13-150 (review 2, R2-2): it answers from outside the held country while the reserve has a server inside it - it goes there now
            far = not quit_ and up[0] in _abroad(model, s, c, r, rp)
            own = quit_ or (far and _home_member(model, {'members': up[:1]}, ov_model.hold_of(c)['country']))
            if live is None and (quit_ or far):
                # a13-150 F8: the bridge is due and the kept reserve server answers the ping while no site confirms it: after UNCONF_WAIT s the
                # reserve goes to its next server here too (before: only once the main provider was exhausted, up to 15 min of a dark LAN)
                a = _keep_back(prov, c, up, [x for x in r['members'] if x not in ovids], ovids, True) if quit_ or not own else None  # Codex 150 r1 B1
                if a is not None:
                    return a, s
            if live is None and own:
                a, _rs = _rwalk(model, r, prov, rst, dict(rp, **{up[0]: {'ok': False}}), now, rcfg, fr, up, up[0])
                if a.get('do') in ('server', 'restart'):
                    return dict(_session_guard(model, r, prov, a, ovids, s), behind=True), s
                return act, s
    if act.get('do') == 'gl-restore' and dark and any(_rans(rp, rst, m) and _hold_ok(model, s, c, m) for m in r['members']):
        # a13-149 r3: any answering one; r4 (Codex r3 A): only one the held country allows - else the hold would strand the LAN forever
        # a13-148 (Codex 148 r4 #1): an answering reserve that waits for its retry holds the GL hand-over on EVERY path of the main tier
        # (G11 no longer exhausted while an OpenVPN job of the main walk runs, G17 skipping the waiting member) - never only inside G11
        return _hold_act(act, c), s
    # a13-155: ... or to nothing but a login that must take a lane's session first (r0-27 / r0-34 of matrix 154: asked every 60 s, «wait» every time)
    lossy = act.get('do') == 'none' and act.get('lossy') == carrier or \
        _claim(act) and (act.get('signal') == 'OWN-QUALITY-FAIL' or bool(act.get('leave')))
    if lossy and not dark and not man \
            and _auto_ok(dict(s, wan_up=None), fp, now, ccfg):  # the reserve is confirmed: no cold window (like the bridge, audit LA-1)
        # a13-154: the carrier answers but no page opens through it (the site signal), the main provider has nothing to change to: the live
        # reserve takes the LAN now; the way back as after an outage (the main provider steady for provider_return_after)
        live = _reserve_live(model, c, r, prov, rp, rst, s, now)
        if live is not None:
            a = _go_reserve(c, prov, live, now, 'full', carrier, 'loss', 'OWN-PROVIDER-FAILOVER', s)
            a.update({'from': carrier, 'from_provider': ov_prov.primary_name(model), 'to_provider': r.get('provider'), 'signal': 'OWN-QUALITY-FAIL'})
            return a, s
    if act.get('do') != 'none':
        return act, s
    if man is not None and not dark and man.get('tunnel') in _abroad(model, s, c, r, rp) and man['tunnel'] in _up_list(prov, r) \
            and _home_member(model, {'members': [man['tunnel']]}, ov_model.hold_of(c)['country']):  # a13-150 F17: it has a server at home itself
        up = _up_list(prov, r)
        a, _rs = _rwalk(model, r, prov, rst, dict(rp, **{man['tunnel']: {'ok': False}}), now, rcfg, fr, up, up[0])
        if a.get('do') in ('server', 'restart'):
            return dict(_session_guard(model, r, prov, a, ovids, s), behind=True), s
        return act, s
    if man is not None and not dark and man.get('tunnel') in r['members'] and man['tunnel'] not in ovids and man['tunnel'] not in _up_list(prov, r):
        a = _keep_back(prov, c, _up_list(prov, r), [man['tunnel']], ovids, True)  # a13-150 (review 2, R2-8): an outage left the reserve on its OpenVPN
        if a is not None:
            return a, s
    m = _maintain(model, c, r, s, prov, rp, rst, rcfg, fr, now, ovids)
    return (m if m is not None else act), s


def _on_reserve(model, c, r, s, prov, act, P, pa, pp, rp, rst, rcfg, fp, fr, now, ccfg, cfgd, pc, need, ovids, man):
    ra = c.get('active')
    if prov.get('pref_manual') and r.get('prefer') is not True:  # Nano a121 X1: the owner switched the preference off - the hold it set ends, the usual way back works again
        prov.pop('manual', None)
        prov.pop('pref_manual', None)
    if _tier_ok(rp, rst, ra):
        prov.pop('said566', None)  # a13-149 (Codex r5 #7): the reserve carries with a fresh «yes»
    if act.get('do') == 'gl-restore' and prov.get('said566') is None:  # Fable P3: all_dead=gl only after G16, in every mode
        act = {'do': 'none', 'code': act.get('code'), 'channel': c['id'], 'all_dead': True}
    rcf = ov_ctl._cfg(rcfg)
    # the main tier's own switch while the reserve carries changes only its notional carrier (never the LAN)
    if act.get('do') == 'switch' and act.get('tunnel') in (c.get('members') or []):
        s2 = ov_ctl.after({k: v for k, v in s.items() if k != 'prov'}, act, True, now, cfgd, P)
        s2['prov'] = prov
        s2['ev'] = s.get('ev') or s2.get('ev') or []
        s = s2
        prov['pa'] = act['tunnel']
        pa = act['tunnel']
        act = {'do': 'none', 'code': act.get('code'), 'channel': c['id'], 'behind': True}
    elif act.get('do') in ('server', 'restart'):
        # a13-150 F3: the LAN is on the reserve in EVERY mode (a bridge, the owner's choice, a full move, its carrier dead): a step of the main
        # walk never waits 10 s for a handshake in the tick - the death of the reserve's carrier was seen that much later
        act = dict(act, behind=True)
    if man is not None and man.get('tier') == 'reserve' and man.get('tunnel') == ra and not prov.get('manual'):
        prov['manual'], prov['mode'] = True, 'manual'  # a13-150 (review 2, R2-6): the owner chose the member that carries already: it holds
    if man is not None and man.get('tier') == 'primary':
        tid = man.get('tunnel')
        if tid in (c.get('members') or []) and _tier_ok(pp, s, tid):  # a13-137 F3
            a = _tier_act(c, tid, 'primary', 'OWN-PROVIDER-RETURN', 'owner', seconds_on_reserve=int(now - prov.get('since', now)))
            _to_primary(prov, now)
            prov['pref_hold'] = now  # a13-120: the owner moved back by hand - the preferred reserve waits PREF_HOLD s
            return a, s
    # S13 / G18: the owner switched «hold the country» on while the reserve carries from elsewhere -> released at once
    if not _hold_ok(model, s, c, ra):
        back = _home_pick(c, list(c.get('members') or []), pp, s, pa)
        _ev(s, 'OWN-PROVIDER-RESERVE-HOLD', country=(ov_model.hold_of(c) or {}).get('country'))
        a = _tier_act(c, back, 'primary', 'OWN-PROVIDER-RETURN', 'hold', forced=None if _tier_ok(pp, s, back) else True)
        _to_primary(prov, now, lit=_tier_ok(pp, s, back))  # a13-148 (Codex 148 r1 #7): only an answering member proves a recovery
        return a, s
    # while its carrier answered (the previous tick) the reserve with ONE connection walks nothing else: an OpenVPN login of it would take
    # the carrying WireGuard down (568) - its other protocol only once the carrier is dead (G13 by demand)
    rf = (rst.get('fails') or {}).get(ra) if isinstance(rst.get('fails'), dict) else None
    prev_dead = _num(rf) and rf >= rcf['fails_needed']
    rmems = None if prev_dead or int(r.get('sessions') or 1) >= 2 else [ra]
    rst = _next_round(prov, r, rst, now)
    rp0 = rp
    if prev_dead:  # a13-150 F14: like the walk of the reserve in _on_primary
        rp = dict(rp, **{m: {'ok': False} for m in _abroad(model, s, c, r, rp)})
    if rmems is None:
        rp, fr = _dormant(prov, r, rp, rst, fr, rcf['fails_needed'], now, ra, ovids)
    a_r, rs = _rwalk(model, r, prov, rst, rp, now, rcfg, fr, rmems, ra)
    dorm0 = prov.get('dorm')
    _dorm_turn(prov, a_r, rp0, ovids, now)
    rdead = _dead(rs, ra, rcf['fails_needed'])
    if rdead:
        # G15.6: the reserve died - any answering main member takes the LAN at once (no window: the LAN is dark)
        m = next((x for x in [c.get('primary')] + list(c.get('members') or []) if x in (c.get('members') or []) and not ov_ctl._held_out(c, x) and _ok_now(pp, s, x) and _fresh_active(pp, x)), None)
        if m is not None:
            a = _tier_act(c, m, 'primary', 'OWN-PROVIDER-RETURN', 'reserve_dead', seconds_on_reserve=int(now - prov.get('since', now)))
            _to_primary(prov, now)
            prov['pref_back'] = now  # a13-120: the preferred reserve died - it comes again after twice the window of steady answers
            return a, s
        if not prov.get('rdown'):
            prov['rdown'] = True
            _ev(s, 'OWN-PROVIDER-RESERVE-DOWN', tunnel=ra, provider=r.get('provider'))
        pex, _pi = exhausted(P, s, fp, now, ccfg)
        rex, _ri = exhausted(reserve_view(model, ra), rs, fr, now, rcfg)
        if pex and rex and prov.get('ep') is None:  # Codex 150 r1 A2: moved here by hand, no outage was said before - 566 (and F7) never came
            prov['ep'] = _pi['ep'] if _pi.get('ep') is not None else now
        ep = prov.get('ep')
        if pex and rex and prov.get('said566') != ep:
            prov['said566'] = ep
            _ev(s, 'OWN-PROVIDER-ALL-DEAD', provider=r.get('provider'))
        # a13-155 (Codex 155 r3 #1): nothing carries. The member the LAN left for the reserve may answer only the probe without a login (a lane
        # took its session): the controller sees its carrier alive and asks nothing - its login is asked here. Once per login: a pending
        # one / the account guards give nothing and the reserve's own walk goes on
        x = pp.get(pa) or {}
        if act.get('do') != 'gl-restore' and not _claim(act) and x.get('ok') is True and x.get('held') is True and not ov_ctl._held_out(c, pa):
            a = ov_ctl._carry_held(model, {'do': 'switch', 'code': C('OWN-CHANNEL-SWITCH'), 'channel': c['id'], 'tunnel': pa}, s, pp, now, ccfg, fp)
            act = a if _claim(a) else act
        if _claim(act) and a_r.get('do') != 'switch':
            if dorm0 is None:  # (Codex 155 r4 #1) the reserve's own login does not run in this tick: its turn is not spent
                prov.pop('dorm', None)
            else:
                prov['dorm'] = dorm0
            return act, s
        if a_r.get('do') == 'switch' and not _hold_ok(model, s, c, a_r.get('tunnel')):
            a_r = {'do': 'none'}  # a13-150 F12: the held country binds a move inside the reserve too
        if a_r.get('do') == 'switch':  # another reserve member answers: the LAN moves inside the reserve (one route replace)
            g = _session_guard(model, r, prov, dict(a_r), ovids, s)
            return dict(g, tier='reserve'), s
        if a_r.get('do') in ('server', 'restart'):
            return _session_guard(model, r, prov, a_r, ovids, s), s
        return act, s
    prov.pop('rdown', None)
    if act.get('do') == 'gl-restore':
        # a13-148 (Codex 148 r4 #2): the reserve carrier answers - no GL hand-over in ANY reserve mode (manual and bridge returned the
        # main tier's gl-restore of an elapsed G16 deadline; only the full mode dropped it)
        act = {'do': 'none', 'code': act.get('code'), 'channel': c['id'], 'all_dead': True}
    if _claim(act):  # a13-155 (Codex 155 r3 #3): the reserve answers again in this very tick - no login, the lane keeps its session
        act = {'do': 'none', 'code': C('OWN-PLAN-NOOP'), 'channel': c['id']}

    def carried(a):
        # a13-143 B (MT3000 19.12 -142: `055 all_dead=true rule=kill_switch` «no server of the pair answers, no internet» every ~30 min after
        # each OpenVPN retry of the main pair - 15 lines + held Telegram notices - while the reserve provider's t5 carried the LAN with 6/6
        # sites): the main provider's «all dead» behind a LIVE reserve is no outage of the LAN - the plan keeps its code (the controller's
        # own bookkeeping) and says it is carried; ov_main logs / tells it only when nothing carries. Only while the reserve carrier HAS
        # a probe of this tick (review: without one its failures never grow and the outage would stay unsaid)
        live = rp.get(ra) is not None
        return dict(a, carried=True) if live and a.get('do') == 'none' and a.get('all_dead') is True else a
    if prov.get('manual'):
        return carried(act), s
    if (rp.get(ra) or {}).get('force') == 'OWN-QUALITY-FAIL' and _auto_ok(dict(s, wan_up=None), fp, now, ccfg):
        # a13-156 (matrix 155 r0-08: 53 s on a reserve that lost 70 % beside a main server steady for 241 s): the reserve's carrier answers but
        # no page opens through it - a main member with a fresh site «yes», steady for bridge_confirm since the LAN's move, takes the LAN now
        for m in [c.get('primary')] + list(c.get('members') or []):
            x = (s.get('stats') or {}).get(m) or {}
            ok0 = max(x['ok_since'], prov.get('since', now)) if _num(x.get('ok_since')) else None
            if m in (c.get('members') or []) and not ov_ctl._held_out(c, m) and _ok_now(pp, s, m) and _fresh_active(pp, m) and ov_ctl._fresh_yes(pp[m]) and ok0 is not None and now - ok0 >= ccfg['bridge_confirm']:
                a = _tier_act(c, m, 'primary', 'OWN-PROVIDER-RETURN', 'loss', seconds_on_reserve=int(now - prov.get('since', now)), stable_s=int(now - ok0))
                a.update({'from': ra, 'signal': 'OWN-QUALITY-FAIL'})
                r0 = prov.get('ret') if isinstance(prov.get('ret'), dict) else {}
                _to_primary(prov, now)
                prov['ret'] = {'after': r0['after'] if _num(r0.get('after')) and r0['after'] > 0 else pc['provider_return_after'], 'back': now}
                return a, s
    if prov.get('mode') == 'bridge':
        # G17: a main member answering bridge_confirm s = back at once; the main walk exhausted = the bridge becomes a full move
        for m in [c.get('primary')] + list(c.get('members') or []):
            x = (s.get('stats') or {}).get(m) or {}
            if m in (c.get('members') or []) and not ov_ctl._held_out(c, m) and _ok_now(pp, s, m) and _fresh_active(pp, m) and _num(x.get('ok_since')) and now - x['ok_since'] >= ccfg['bridge_confirm']:
                a = _tier_act(c, m, 'primary', 'OWN-PROVIDER-RETURN', 'bridge', seconds_on_reserve=int(now - prov.get('since', now)))
                _to_primary(prov, now)
                # a13-146 (Codex r1 M2): the way back from a bridge arms the flap guard like the steady one (G15.4) - a main provider that
                # dies again within return_flap goes back to the reserve at once with a doubled window, never a bridge cycle
                r0 = prov.get('ret') if isinstance(prov.get('ret'), dict) else {}
                prov['ret'] = {'after': r0['after'] if _num(r0.get('after')) and r0['after'] > 0 else pc['provider_return_after'], 'back': now}
                return a, s
        if act.get('do') == 'none':
            ex, info = exhausted(P, s, fp, now, ccfg)
            if ex:
                ep = info.get('ep') if info.get('ep') is not None else prov.get('ep')
                if prov.get('said') != ep:
                    prov['said'] = ep
                    prov['said_t'] = now
                    prov['ep'] = ep
                    _ev(s, 'OWN-PROVIDER-EXHAUSTED', tried_wg=info['tried_wg'], tried_ovpn=info['tried_ovpn'], seconds=info['seconds'],
                        why=info['why'], provider=ov_prov.primary_name(model))
                prov['mode'] = 'full'
                _ev(s, 'OWN-PROVIDER-FAILOVER', why='from-bridge', to=ra, to_provider=r.get('provider'), from_provider=ov_prov.primary_name(model))
        return carried(act), s
    # G15: the way back after provider_return_after s of steady answers (and switch_hold after the last move)
    after = (prov.get('ret') or {}).get('after')
    after = after if _num(after) and after > 0 else pc['provider_return_after']
    if now - prov.get('since', now) >= ccfg['hold']:
        for m in [c.get('primary')] + list(c.get('members') or []):
            x = (s.get('stats') or {}).get(m) or {}
            # a13-155 (matrix 154 r0-29): the steady time counts from the LAN's leave - after a leave for loss the window opened 294 s earlier
            # brought the LAN back onto the lossy server 40 s later
            ok0 = max(x['ok_since'], prov.get('since', now)) if _num(x.get('ok_since')) else None
            if m in (c.get('members') or []) and not ov_ctl._held_out(c, m) and _ok_now(pp, s, m) and _fresh_active(pp, m) and ok0 is not None and now - ok0 >= after:
                a = _tier_act(c, m, 'primary', 'OWN-PROVIDER-RETURN', 'steady', seconds_on_reserve=int(now - prov.get('since', now)),
                              stable_s=int(now - ok0))
                _to_primary(prov, now)
                prov['ret'] = {'after': after, 'back': now}
                return a, s
    if act.get('do') == 'gl-restore':
        act = {'do': 'none', 'code': act.get('code'), 'channel': c['id'], 'all_dead': True}
    if act.get('do') != 'none':
        return act, s  # the main walk / test goes on behind the reserve (G14, marked above): never the LAN
    if a_r.get('do') in ('server', 'restart') and (a_r.get('tunnel') == ra or int(r.get('sessions') or 1) >= 2):
        # Fable P7: the reserve carrier answers now - a step of its OTHER member would take it down (one connection)
        g = _session_guard(model, r, dict(prov), dict(a_r), ovids, {'ev': []})
        if not any(_ok_now(rp, rs, x) for x in g.get('down') or []):
            return _session_guard(model, r, prov, a_r, ovids, s), s
    return carried(act), s


# -- the daemon's bookkeeping of an executed action on the right tier's state (both twins; st['prov'] is kept as it is) -------------
def _split(st):
    st = st if isinstance(st, dict) else {}
    return {k: v for k, v in st.items() if k != 'prov'}, (copy.deepcopy(st['prov']) if isinstance(st.get('prov'), dict) else None)


def _join(s, prov):
    if prov is not None:
        s['prov'] = prov
    return s


def _rtier(act, prov):
    return isinstance(act, dict) and act.get('tier') == 'reserve' and prov is not None


def after_tier(st, act, ok, now, cfg=None, model=None):
    """ov_ctl.after on the state of the action's tier (a reserve action: prov['rst'] with the reserve's ov_ctl settings)."""
    s, prov = _split(st)
    if _rtier(act, prov):
        prov['rst'] = ov_ctl.after(prov.get('rst') or {}, act, ok, now, _cfg_tier(cfg, 1), reserve_view(model) if model else None)
        return _join(s, prov)
    return _join(ov_ctl.after(s, act, ok, now, cfg, primary_view(model) if model else None), prov)


def start_pending_tier(st, act, now, cfg=None):
    s, prov = _split(st)
    if _rtier(act, prov):
        prov['rst'] = ov_ctl.start_pending(prov.get('rst') or {}, act, now, _cfg_tier(cfg, 1))
        return _join(s, prov)
    return _join(ov_ctl.start_pending(s, act, now, cfg), prov)


def resolve_pending_tier(st, tid, ok, now, cfg=None, tier='primary'):
    """-> [st, resolved | None] like ov_ctl.resolve_pending, on the state of `tier`."""
    s, prov = _split(st)
    if tier == 'reserve' and prov is not None:
        rs, res = ov_ctl.resolve_pending(prov.get('rst') or {}, tid, ok, now, _cfg_tier(cfg, 1))
        prov['rst'] = rs
        return _join(s, prov), res
    s2, res = ov_ctl.resolve_pending(s, tid, ok, now, cfg)
    return _join(s2, prov), res


def hold_pending_tier(st, tid, now, cfg=None, tier='primary'):
    """ov_ctl.hold_pending on the state of `tier` (the reserve's OpenVPN executor still connecting)."""
    s, prov = _split(st)
    if tier == 'reserve' and prov is not None:
        prov['rst'] = ov_ctl.hold_pending(prov.get('rst') or {}, tid, now, _cfg_tier(cfg, 1))
        return _join(s, prov)
    return _join(ov_ctl.hold_pending(s, tid, now, cfg), prov)


def tier_of(model, tid):
    """'reserve' for a member of the pair's reserve tier, else 'primary'."""
    c = _pair(model)
    r = c.get('reserve') if c is not None and isinstance(c.get('reserve'), dict) else {}
    return 'reserve' if tid in (r.get('members') or []) else 'primary'


def gen_of(st):
    """the generation of the reserve tier's asynchronous steps (its own ov_ctl state)"""
    pv = st.get('prov') if isinstance(st, dict) and isinstance(st.get('prov'), dict) else {}
    g = pv['rst'].get('gen') if isinstance(pv.get('rst'), dict) else None
    return g if _num(g) else 0


def walk_eps(st):
    """walk_ep of both tiers (the executors learn their member's failure episode - the reserve's lives in prov.rst)."""
    st = st if isinstance(st, dict) else {}
    out = dict(st.get('walk_ep') or {}) if isinstance(st.get('walk_ep'), dict) else {}
    pv = st.get('prov') if isinstance(st.get('prov'), dict) else {}
    rw = (pv.get('rst') or {}).get('walk_ep') if isinstance(pv.get('rst'), dict) else None
    for k, v in sorted((rw if isinstance(rw, dict) else {}).items()):
        out.setdefault(k, v)
    return out


def prune_tier(st, now, cfg=None):
    """ov_ctl.prune of both tiers (the provider state survives the prune of the main tier's keys)."""
    s, prov = _split(st)
    s = ov_ctl.prune(s, now, cfg)
    if prov is not None and isinstance(prov.get('rst'), dict):
        prov['rst'] = ov_ctl.prune(prov['rst'], now, _cfg_tier(cfg, 1))
    return _join(s, prov)


def ev_of(st):
    """The events of this tick of both tiers (the reserve's ov_ctl events tagged tier=reserve) - the daemon says them, then clear_ev."""
    s = st if isinstance(st, dict) else {}
    out = list(s.get('ev') or [])
    pv = s.get('prov') if isinstance(s.get('prov'), dict) else {}
    for e in (pv.get('rst') or {}).get('ev') or []:
        out.append(dict(e, tier='reserve'))
    return out


def clear_ev(st):
    s = copy.deepcopy(st) if isinstance(st, dict) else {}
    s['ev'] = []
    pv = s.get('prov') if isinstance(s.get('prov'), dict) else None
    if pv is not None and isinstance(pv.get('rst'), dict):
        pv['rst']['ev'] = []
    return s


# -- (b) the lanes (spec 2.8 / G19): a lane whose flag «use the reserve» is on (OFF by default) and whose own walk is over (G1-G9 inside
# the lane, its other protocol only when allowed) sends its sites through the pair's kept reserve tunnel (574) when that server is in a
# country the lane allows; home (575) when its own tunnel answered steadily its return_after. A lane never bridges to the reserve and never
# changes the pair's G11 (G8: the lanes are independent). The lane's own walk goes on behind (lanes_view keeps its own carrier).
def lanes_view(model, st):
    """The model decide_lanes sees: a lane on the reserve keeps its own member as its carrier (st['prov']['lanes'][id]['la'])."""
    pv = st.get('prov') if isinstance(st, dict) and isinstance(st.get('prov'), dict) else {}
    ls = pv.get('lanes') if isinstance(pv.get('lanes'), dict) else {}
    if not ls and not any(c.get('role') == 'lane' and c.get('members') and c.get('active') not in c['members']
                          for c in model.get('channels') or []):  # Fable P1b: also a lane left on a reserve member
        return model
    m = dict(model)
    chans = []
    for c in model.get('channels') or []:
        x = ls.get(c.get('id')) if c.get('role') == 'lane' else None
        if not isinstance(x, dict) and c.get('role') == 'lane' and c.get('members') and c.get('active') not in c['members']:
            x = {'la': c['members'][0]}  # Fable P1b: the lane's saved carrier is not its own (a reserve member): home is its first member
        if isinstance(x, dict) and x.get('la') in (c.get('members') or []):
            c = dict(c, active=x['la'])
            c.pop('on', None)
        chans.append(c)
    m['channels'] = chans
    return m


def _lane_countries(model, c, lcfg):
    """The countries the lane's sites may leave through (None = any): «Строгая» / no other country = the lane's own countries; a held
    country = that one."""
    h = ov_model.hold_of(c)
    if h is not None:
        return [h['country']]
    if lcfg.get('character') != 'stable' and lcfg.get('other_country') is True:
        return None
    out = []
    for tid in c.get('members') or []:
        t = ov_model._by_id(model.get('tunnels') or [], tid)
        for cc in (t or {}).get('countries') or []:
            if cc not in out:
                out.append(cc)
        srv = ov_model._by_id(model.get('servers') or [], (t or {}).get('active'))
        if isinstance(srv, dict) and srv.get('country') and srv['country'] not in out:
            out.append(srv['country'])
    return out


def _exit_country(model, tid, f):
    """a13-153: the country member `tid` leaves through now: a WireGuard tunnel's server, an OpenVPN member's current host (facts ovpn_host) | None"""
    t = ov_model._by_id(model.get('tunnels') or [], tid)
    if t is not None:
        srv = ov_model._by_id(model.get('servers') or [], t.get('active'))
        return srv.get('country') if isinstance(srv, dict) else None
    e = ov_model._by_id(model.get('openvpn') or [], tid)
    h = f['ovpn_host'].get(tid) if isinstance(f.get('ovpn_host'), dict) else None
    return next((x.get('country') for x in (e or {}).get('servers') or [] if isinstance(x, dict) and h is not None and x.get('host') == h), None)


def _lane_need(lcf, ccfg):
    """the lane's own number of misses (ov_ctl.decide_lanes: «fast» one less, «stable» one more)"""
    ch = lcf.get('character')
    return max(2 if ch == 'fast' else 1, ccfg['fails_needed'] + (1 if ch == 'stable' else (-1 if ch == 'fast' else 0)))


def decide_lane_reserve(model, st, probes, now, cfg=None, lanes_cfg=None, facts=None, wan=None):
    """-> (act | None, st). act = {'do': 'tier', 'channel': <lane>, 'tunnel': <reserve tunnel | the lane's own member>, 'tier', 'code':
    574 / 575, 'why', 'lane': True} (one per tick, the lanes in id order)."""
    st = st if isinstance(st, dict) else {}
    probes = probes if isinstance(probes, dict) else {}
    f = facts if isinstance(facts, dict) else {}
    pc = ov_prov.cfg_of(cfg if isinstance(cfg, dict) else {})
    ccfg = ov_ctl._cfg(cfg)
    pv = st.get('prov') if isinstance(st.get('prov'), dict) else None
    ls = pv.get('lanes') if pv is not None and isinstance(pv.get('lanes'), dict) else {}
    p = _pair(model)
    r = p.get('reserve') if p is not None and isinstance(p.get('reserve'), dict) else None
    rst = (pv or {}).get('rst') if isinstance((pv or {}).get('rst'), dict) else {}
    lc = lanes_cfg if isinstance(lanes_cfg, dict) else {}
    s = ov_ctl._st(st)
    for c in sorted([x for x in model.get('channels') or [] if isinstance(x, dict) and x.get('role') == 'lane'], key=lambda x: x['id']):
        cid = c['id']
        x = ls.get(cid)
        if x is None and r is not None and c.get('members') and c.get('active') in (r.get('members') or []):
            x = {'la': c['members'][0], 'since': now - ccfg['hold']}  # Fable P1b: on the reserve without its record (a boot)
            ls[cid] = x
        lcf = lc.get(((c.get('targets') or {}).get('set'))) or {}
        if isinstance(x, dict):
            # on the reserve: home after return_after s of steady answers of its own member, at once when the reserve died / the flag
            # or the failover went off / no reserve any more
            own = [m for m in c.get('members') or [] if (lcf.get('other_protocol') is True or m == x.get('la'))]
            ra = c.get('active')
            gone = r is None or pc['provider_failover'] == 0 or not ov_prov.lane_reserve(c) or ra not in (r or {}).get('members', [])
            # trio R4/R5 (Codex): its sites are checked (bounded) = not dead; else dead by the counted misses of the tier that walks it
            # (one miss is no death). a13-137 R4-4 (Codex 6.3 r4 №4, owner 13.12: the exception is only for a CONFIRMED dead reserve):
            # a reserve member nobody counts has no evidence = not dead; the readiness map's confirmed death (probe `dead`, DEAD_N active
            # failures, ov_online.stamp) is evidence too - the map checks every kept-up tunnel, also one no tier walks (Nano a137r4 X1)
            rf = [int(((x.get('fails') or {}) if isinstance(x.get('fails'), dict) else {}).get(ra) or 0) for x in (rst, s)]
            counted = any(ra in ((x.get('fails') or {}) if isinstance(x.get('fails'), dict) else {}) for x in (rst, s))
            rdead = not _ok_now(probes, rst, ra) and not _ok_now(probes, s, ra) and \
                not (isinstance(probes.get(ra), dict) and probes[ra].get('wait_sites')) and \
                ((counted and max(rf) >= ccfg['fails_needed']) or (isinstance(probes.get(ra), dict) and probes[ra].get('dead') is True))
            back = None
            ret = lcf.get('return_after') if _num(lcf.get('return_after')) else 300
            okm = x.get('ok') if isinstance(x.get('ok'), dict) else {}  # Fable P1b: the lane's own answer window (any caller order)
            for m in own:
                pm = probes.get(m)
                if isinstance(pm, dict) and pm.get('ok') is True:
                    y = (s.get('stats') or {}).get(m) or {}  # decide()'s answer window when it has one (the daemon), else from now
                    okm.setdefault(m, y['ok_since'] if _num(y.get('ok_since')) and y['ok_since'] <= now else now)
                else:
                    okm.pop(m, None)
            x['ok'] = okm
            ls[cid] = x
            for m in own:
                if _num(okm.get(m)) and now - okm[m] >= ret and ov_ctl._fresh_answer(probes, m):  # a13-137 F3: + a fresh «yes» now
                    back = m
                    break
            # a13-153: the reserve's own maintenance took a server in a country this lane may not leave through
            xc, okc = _exit_country(model, ra, f), _lane_countries(model, c, lcf)
            forced = 'reserve_dead' if rdead else ('country' if not gone and okc is not None and isinstance(xc, str) and xc not in okc else None)
            why = 'steady' if back is not None else ('off' if gone else forced)
            # Nano review X1 / X3: no judgement in a late tick or after a clock jump; the steady way home only after switch_hold on the reserve
            if why == 'steady' and (f.get('late') is True or f.get('no_penalty') is True or now - (x.get('since') if _num(x.get('since')) else now) < ccfg['hold']):
                why = 'off' if gone else forced
            if why is None or wan is False:
                continue
            if back is None:
                # a13-137 F3: a forced way home (the failover off / the reserve dead): an own member with a fresh «yes» first, else the
                # member it came from (the LAN must go somewhere; the kill switch holds it, the lane's own walk goes on there).
                # a13-137 R11: why 'off' = an OWNER command (failover off / hold released / reserve removed, executed at once by the
                # owner's decision 13.12); why 'reserve_dead' = the only AUTOMATIC exception (confirmed death, see _home_pick)
                # a13-137 R2-4 (Codex 6.3 re-review №4, confirmed by the owner 13.12): this is the ONE exception of
                # the fresh-answer rule - leaving a tunnel confirmed dead (or the failover off / the hold released) never waits for a fresh
                # «yes» of the target, staying on a dead tunnel is never better; the target becomes the lane's carrier, so the readiness
                # map checks it at once (ov_online.due: a new carrier = the full judge, then every online_carrier s) and its walk goes on
                # if the sites fail
                back = next((m for m in own if _tier_ok(probes, s, m)), None)
            ls.pop(cid, None)
            return {'do': 'tier', 'channel': cid, 'tunnel': back or x.get('la'), 'tier': 'primary', 'lane': True,
                    'code': C('OWN-LANE-RESERVE-BACK'), 'why': why, **({} if back else {'forced': True})}, _lanes_put(st, pv, ls)
        if r is None or pc['provider_failover'] == 0 or not ov_prov.lane_reserve(c) or wan is False or f.get('late') is True:
            continue
        own = list(c.get('members') or []) if lcf.get('other_protocol') is True else [c.get('active')]
        view = dict(model, channels=[dict(c, role='pair', members=own, primary=own[0] if own else None)])
        ex, _info = exhausted(view, s, f, now, dict(ccfg, fails_needed=_lane_need(lcf, ccfg)))  # a13-153: the lane's own threshold
        if not ex:
            continue
        cc = _lane_countries(model, c, lcf)
        for m in _up_list(pv or {}, r):
            if m in (rst.get('pending') or {}) or not (_ok_now(probes, rst, m) or _ok_now(probes, s, m)) or \
                    not ov_ctl._fresh_answer(probes, m):  # a13-137 F3; a13-149 (Codex 149 r2 B1): never a pending reserve member
                continue
            if cc is not None and _exit_country(model, m, f) not in cc:  # a13-153: + an OpenVPN member (it was never found, the lane stayed dark)
                continue
            ls[cid] = {'la': c.get('active'), 'since': now}
            return {'do': 'tier', 'channel': cid, 'tunnel': m, 'tier': 'reserve', 'lane': True, 'code': C('OWN-LANE-RESERVE'),
                    'why': 'walk'}, _lanes_put(st, pv, ls)
    return None, (_lanes_put(st, pv, ls) if ls else st)


def _lanes_put(st, pv, ls):
    out = dict(st)
    p2 = dict(pv) if isinstance(pv, dict) else {'on': 'primary'}
    if ls:
        p2['lanes'] = ls
    else:
        p2.pop('lanes', None)
    out['prov'] = p2
    return out
