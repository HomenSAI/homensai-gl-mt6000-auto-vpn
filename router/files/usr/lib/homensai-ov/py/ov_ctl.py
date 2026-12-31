# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Ф2: the PAIR controller decision (pure). Lua twin: lua/ov_ctl.lua (shared cases
tests/ov_cases_f2.json, tests/ov_cases_a.json). Lanes get the same per-tunnel logic in Ф3.

decide(model, st, probes, now, cfg, wan, facts) -> (action, st2)
  probes: {tunnel id: True | False | {'ok': bool, 'rtt': ms | None, 'hs_age': s | None, 'txnorx': bool, 'gen': n}} - this
          tick's traffic probe THROUGH each pair tunnel (lessons A-2/C-3: «dead» = N probe failures in a row through the
          tunnel itself). Stage A: ov_health.adjust already turned a failed probe of a tunnel whose rx grew into ok
          (passive liveness, №1) and marks tx-without-rx >= 15 s ('txnorx': the tunnel is dead at once, R1, VPN-OWN-092);
          hs_age is the MONOTONIC handshake age (T5).
  wan:    True = up, False = down (no default route / the probe OUTSIDE the VPN failed), None = not measured (= up).
          WAN down (ROADMAP 11): the tunnels are NOT judged dead, no server is blocked, rotated or restarted, no GL return;
          the failure counters do not grow; WAN back -> the counters start anew (the tunnels reconnect by themselves).
  facts:  stage A {'late': the tick came >= 6 s late (№2: counters reset, no verdict, VPN-OWN-093), 'no_penalty': the
          clock is not synchronised or jumped back (T4/R4: a failed handshake is no evidence - VPN-OWN-089/090),
          'sessions': account sessions our tunnels use now (№7),
          'ovpn_next': {OpenVPN tunnel id: True | False} the executor still has a host it may try (ov_ovprof.pick);
          'ovpn_wait': {OpenVPN tunnel id: [code, retry_at]} ovpn_next is False only because an UNTRIED host is held for a time
          (the login pace VPN-OWN-174, the account pause): a wait, not the end of the walk (Fable a1279 M4);
          'ovpn_fresh': {OpenVPN tunnel id: True} a12-95: one of the waiting hosts is untried in the member's failure episode -
          while it waits the dead other member is not walked (the golden rule);
          ov_ctl has no server list of an OpenVPN tunnel - without the fact the old restart rule stays}.
  cfg:    CFG below (user settings). st (the controller memory, RAM file ctl.json):
          fails {tid: n}            failures in a row (only while the WAN is up)
          blocked {sid: until}      server excluded until (monotonic)
          strikes {sid: [n, t]}     failed attempts in a row of a server (owner decision 21.11 #11: block 1 -> 2 -> 5 min,
                                    stage A: +-jitter %, №19)
          stats {tid: {'ring': '1101..' (last `window` probes), 'rtt': EWMA ms (integer), 'ok_since': t | None}} (C-3)
          wan 'up' | 'down'         restarts {tid: t}  opt {tid: [t ...]} optional actions in the budget window
          last_switch t | None      ret {'after': current hysteresis s | None, 'back': t of the last return | None}
          dead_since t | None       (all members dead since)
          pending {tid: [do, sid, t0, oks, gen]}  asynchronous actions judged by the next probes (Ф3 A-5; stage A: gen
                                    №18, oks = answers in a row - a server on probation needs `probation` of them, №16)
          stage A: silent {sid: [seconds, t]} silent seconds of a server not yet a verdict (T2: dead only >= dead_wait);
          cool {sid: until} a server skipped for `cool` s without a block (slow / cookie / no penalty);
          run [sid] silent servers in a row; good {tid: sid} the last server that gave a handshake on a tunnel;
          check {servers, tunnel, tried, suspect, next, n, t} the key/account/WAN check after `check_after` silent servers
          (№5); prob {sid: n} answers still needed before a server is trusted again (№16); att [t] attempts in the
          last minute (№7 storm guard); gen (№18); nopen (no penalty this tick); ev [{code, ...}] events for the log.
  action: {'do': 'none' | 'switch' | 'server' | 'restart' | 'gl-restore', 'code', 'channel', 'tunnel', 'server', 'from',
           'all_dead', 'retry_at', 'optional', 'dead_now': [{'tunnel', 'code'}]}
BACKGROUND CHECK of the spare servers (owner 23.11, cfg warm 'on'): warm_pick() names ONE spare WireGuard server of a
carrying channel (the pair's carrier, each lane's active tunnel; the best `warm_best` of the list) whose last check is older
than `warm_every` s; ov_main probes it with a throw-away interface (handshake only) and reports warm_note(). A server that
answered within `warm_fresh` s is FRESH LIVE: the golden-rule search takes it first and applies it WITHOUT a probe (action
'fresh': the change is asynchronous); one that stayed silent within `warm_fresh` s is FRESH DEAD: skipped like a blocked one
(no strike, no block - only its record); the rest are unchecked: tried (the attempt is the probe). OpenVPN is NEVER probed in
the background (NordVPN allows ~1 session per host in 60 s): its liveness is passive (the executor's holds/pauses, ovpn_next).
No probe while: the WAN is down, any tunnel fails, an action is pending, the account check runs, an attempt was made in the
last minute, the clock is untrusted, the tick was late, fewer than 2 account sessions are free, or < WARM_GAP s after the
last probe start (storm guard).
GOLDEN RULE (owner 23.11, cfg server_first 'on', the default): when the carrier is dead, every server of ITS channel is
tried first (decide returns the server change / for an OpenVPN carrier the executor's next host), and the member that
answers now takes the traffic only when nothing is left to try (all blocked / cooling / refused by an account guard) or the
optional total cap first_total expired (decide never judges while the WAN is down). Each attempt has its own limit (the
handshake wait / pending_wait / the executor's connect wait); an attempt in flight is waited for, never overtaken by the
switch. cfg server_first 'off' = the order below.
Order when the carrier is dead (an EMERGENCY - never limited by the budget, lesson A-5): (1) a member that answers now ->
ONE route replace; (2) restart of the carrier's peer on the same interface (wish N8, at most once per `restart_every`);
(3) another server for the carrier (host -> port, never the host of the other member - A-6); (4) the same for a dead
reserve; (5) nothing allowed -> VPN-OWN-055: the kill switch stays and the rotation goes on when the first block ends;
GL only with all_dead='gl' (default never - owner decision 21.11 #3). Stage A: every restart / server change (emergency
too) passes the account guards - the check pause (VPN-OWN-095), the attempt storm guard (VPN-OWN-098) and, for a server
change (make-before-break = one more session for a moment), the session budget (VPN-OWN-097).
Carrier alive (OPTIONAL actions: budget `budget_optional` per `budget_window`, VPN-OWN-064 when used up):
- a dead reserve -> restart / another server (maintenance);
- the carrier is not the primary -> return to the primary when it answered without a failure for `ret.after` seconds
  (hysteresis; `return_primary`: 'always' | 'cost' (only when the carrier costs more - wish W4) | 'never'), at least `hold`
  seconds after the last switch. A return that fails within `return_flap` s doubles the hysteresis up to `return_max`;
  `return_reset` s on the primary bring it back to `return_after`.
after(st, action, ok, now, cfg, model) -> st2 (a12-88: model scopes the key/account check to its own account):
  ok True/False = the action's result; ok None = no judgement (the WAN went down
  during the action: nobody is penalised). A failed server change strikes the server (block_steps[n-1]); a success
  forgets its strikes. Stage A: action 'silent' = seconds the server stayed silent in this attempt (a verdict only when
  its silent seconds add up to dead_wait, VPN-OWN-084 before), 'diag' = the counter diagnosis of the wait (a cookie =
  alive under load: never a strike); no_penalty / a suspect account = never a strike (only `cool`)."""
import math
import ov_codes
import ov_council
import ov_health
import ov_import
import ov_judge
import ov_loss
import ov_model
import ov_stops as S

# a12-73 (owner 24.11 15:00): every stop / limit value comes from ov_stops (the ONE table, its defaults; the user settings override them
# here as before). The keys without a stop meaning (the stats window, probation answers, the jitter %, the orders) stay here
S_ = S.val
# a12-82 L7: fails_needed - the PRODUCT value is the ov_stops rule (2, owner 02.12; 3 from 26.11) that ov_main.SETTINGS passes in (CTL_KEYS); the
# pure controller's own default is ov_stops.lib (2: the shared cases were built on it, like 'bridge' below) - the daemon never uses it
CFG = {'fails_needed': S.lib('fails_needed'), 'all_dead': 'killswitch', 'all_dead_gl_after': S_('all_dead_gl_after'),
       'block_steps': S_('block_steps'), 'strike_forget': S_('strike_forget'), 'window': 20,
       'return_primary': 'never', 'return_after': S_('return_after'), 'return_max': S_('return_max'),
       'return_flap': S_('return_flap'), 'return_reset': S_('return_reset'),
       'hold': S_('switch_hold'), 'budget_window': S_('budget_window'), 'budget_optional': S_('budget_optional'),
       'budget_return': S_('budget_return'), 'restart': 'on',
       'restart_every': S_('restart_every'), 'budget_lane': S_('budget_lane'), 'pending_wait': S_('pending_wait'),
       'dead_wait': S_('dead_wait'), 'silent_forget': S_('silent_forget'), 'cool': S_('cool'), 'jitter': 10,
       'check_after': S_('account_check'), 'account_backoff': S_('account_pause'), 'account_sessions': S_('session_budget'),
       'sessions_others': S.knob('sessions_others'), 'attempts_per_min': S_('storm'), 'probation': 2,
       # owner's GOLDEN RULE (23.11): see the header; first_total = the optional cap on the whole in-channel search (0 = none)
       'server_first': 'on', 'first_total': S_('first_total'),
       # owner 25.11 (the bridge): while the carrier's channel is walked, the traffic goes through the live member of the other protocol.
       # The controller's own default is 'off' (the plain golden order, the shared cases); the PRODUCT default is 'on' (ov_main.SETTINGS)
       'bridge': 'off',
       'server_order': 'fastest',
       # a12-112 loss (owner 02.12 15:10): a server whose fresh WAN loss measurement (ov_loss, st['loss']) is >= loss_bad % goes below every
       # server with less loss in the 'fastest' walk (rank_order); the product value comes from ov_main.SETTINGS (the same default)
       'loss_bad': 20,
       'warm': 'on', 'warm_every': S_('warm_every'), 'warm_fresh': S_('warm_fresh'), 'warm_best': 2,
       'hold_max': S_('hold_max'),
       # a12-82 (Fable -81 R6): the bridge's way back needs bridge_confirm s of unbroken answers (was the constant BRIDGE_CONFIRM)
       'bridge_confirm': S_('bridge_confirm'),
       # a12-82 (Fable -81 L2): the limiter of the bridge - a flapping server is left, the bridge budget per window, the stable way back
       'bridge_flap': S_('bridge_flap'), 'bridge_flap_window': S_('bridge_flap_window'), 'bridge_budget': S_('bridge_budget'),
       'bridge_window': S_('bridge_window'), 'bridge_stable': S_('bridge_stable'),
       # a12-72e FIX: a server that FAILED on a tunnel is remembered failed_memory s (the walk takes every other one first)
       'failed_memory': S_('failed_memory'),
       # a12-82 W1: a failure episode ends once its tunnel answered walk_fresh s without a break (the next failure = a new full walk)
       'walk_fresh': S_('walk_fresh'),
       # a12-73 (coordinator 16:25, stand -72e: after 159 with OpenVPN unable to run a 2nd WG round came every ~23 s - the pace of the
       # attempt itself): the pace of the later rounds when nothing untried is left anywhere is the named rule round_pause
       'round_pause': S_('round_pause'),
       # a12-102 (stand -101 c3): the cold WAN window after the WAN came up (0 = off: the controller's own default, the shared cases; the
       # PRODUCT default comes from ov_main.SETTINGS) and the answer wait of an asynchronous WireGuard attempt started inside it
       'wan_cold': S.lib('wan_cold'), 'wan_cold_wait': S_('wan_cold_wait'),
       # a12-107 (stand -106 again82 --bridge on): isolated lost probes keep the answer window ok_since (steady_keeps); 0 = any miss restarts
       # it - the controller's own default (the shared cases); the PRODUCT value comes from ov_main.SETTINGS
       'steady_miss': S.lib('steady_miss'),
       # a12-110 (owner 30.11 ~16:30): the continuous TEST of every WireGuard server while every member of the pair is dead (test_cands;
       # ov_main.test_step: a throw-away interface, test_batch peers at once for test_window s, handshakes only). The controller's own
       # default is 'off' (the shared cases); the PRODUCT default is 'on' (ov_main.SETTINGS)
       'test': 'off', 'test_window': 6, 'test_batch': 4,
       # a12-112 outage (owner 30.11 ~18:55): the outage guard - bridge on, the LAN dark >= outage_max s while a server of the pair answered
       # recently (decide, guard_live). 0 = off: the controller's own default (the shared cases); the PRODUCT value 180 comes from
       # ov_main.SETTINGS (ov_stops rule outage_max)
       'outage_max': S.lib('outage_max'),
       # a12-111 probeguard (owner 01.12, design ovprobe DESIGN §2.3 / §2.4 / §6): the OpenVPN pre-auth probe
       # (facts ovprobe_on / ovprobe / ovprobe_cal / ovpn_try, ov_main) - the outage guard trusts a host's probe answer at most ovprobe_guard
       # s old; while every member is dead the probe rounds ask each OpenVPN host again once its last answer is ovprobe_round s old (the
       # daemon never probes a host more often than once per 60 s) and log in only on a host that answered within 2 rounds
       'ovprobe_guard': 900, 'ovprobe_round': 60,
       # a12-111 walkfix R2 (review A): the passive liveness (rx of transport packets / OpenVPN bytecount while the probe fails) keeps a
       # tunnel alive at most passive_max s of CONTINUOUS failed active probes - then the active probe judges («tunnel up, internet
       # down»: provider DNS answers, ICMP errors, keepalives inside the tunnel). 0 = off: the controller's own default (the shared cases);
       # the PRODUCT value 20 comes from ov_main.SETTINGS. With it on, the dark clock of the outage guard counts by the active probe too
       'passive_max': 0,
       # a13-137 stage 5 (owner 13.12, «интернет всегда»): 0 = with the bridge off a carrier's death moves the LAN AT ONCE onto a member
       # whose probe carries a fresh site «yes» of the readiness map (online_now: the bridge rules for that move - the carrier's own
       # protocol walked behind it, the way back by the bridge rules); 1 = the strict golden-rule wait of 27.11. Only a STAMPED probe
       # (`ready`, ov_online.stamp) counts: the shared cases (no stamp) keep the strict order whatever this value is
       'online_strict': 0,
       # a12-73: the stop module settings {'master': 'on'|'off', 'rules': {rule id: bool}} (ov_stops.conf)
       'stops': {}}
WARM_GAP = S_('warm_gap')  # s between two background probe starts (storm guard)


def warm_wait(cfg=None):
    """a12-72e FIX Н7: how long a background probe waits for a handshake before its «dead» verdict - two dead thresholds (22 s: a cold
    server, a first initiation lost; stage V: 11 s called the working s5/s6 dead), never less than pending_wait."""
    c = _cfg(cfg)
    return max(c['pending_wait'], 2 * c['dead_wait'])


# a12-110 (analogs research 107, ideas 1 and 2): the failure signals the daemon may put on a probe ('force': key): a confirmed slow tunnel
# (the throughput probe, VPN-OWN-523) and a bad quality kept q_hold s with the setting q_switch on (VPN-OWN-522).
# a12-110 golden3 (critic CRITIC-110-INTEG H-2: the signal counted as a dead verdict for ONE tick - with the bridge on the LAN went to the other
# protocol and came back to the SAME slow server after bridge_confirm, up to 4 LAN moves an hour; without a live member a false «all dead»
# VPN-OWN-055 while the internet worked): the signalled tunnel WORKS (its probe stays ok) - the signal is a NORMAL golden-rule server change
# of that tunnel (signal_target: the next live server of the same protocol, never the slow one's host; the plan's handshake wait, the old
# server carries until the new one answered), the slow server is marked failed (the walk memory: no return to it within failed_memory).
# Never a dead verdict, never a bridge, never all_dead / VPN-OWN-055; the daemon raises no signal when there is nothing to change to
FORCE_KEYS = ('OWN-TUNNEL-SLOW', 'OWN-QUALITY-FAIL')
LOSS_MUTE = 60  # s: a13-154: a server that stayed silent this recently counts for the move onto the reserve provider under heavy loss
HS_FRESH = S_('hs_fresh')  # a WireGuard session lives 180 s: a younger handshake with a failing probe = «tunnel up, no traffic»
LISTS = ('block_steps', 'account_backoff')
RET_KEY = 'return:'  # -73 indep: the key prefix of the return budget in s['opt'] (a tunnel id never has a ':')
MIN1 = ('fails_needed', 'window', 'walk_fresh', 'bridge_confirm', 'bridge_flap', 'bridge_budget', 'bridge_stable', 'budget_optional', 'budget_return', 'budget_lane', 'check_after', 'attempts_per_min', 'probation',
        'account_sessions', 'warm_best', 'test_window', 'test_batch')


def C(key):
    return ov_codes.code(key)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _judge_wait(s, tid, now, gen=None):
    """a13-130 judge: True while the verdict of `tid` may still wait for its 4-site check (at most ov_judge.WAIT_MAX s from the first
    wait of this episode; the episode ends with a real answer, see decide). trio 07.12 (glm53 F2 / Codex F02): a new generation (a server
    change, a restart) starts a new episode - the new server gets its own wait; trio R4 (Codex): `gen` = the tunnel's OWN identity (its
    active server), never the controller's global generation (an action on another tunnel must not renew this wait)"""
    ws = s.setdefault('wsite', {})
    wg = s.setdefault('wsgen', {})
    g = gen if (_num(gen) or isinstance(gen, str)) else -1
    if not _num(ws.get(tid)) or ws[tid] > now or wg.get(tid) != g:
        ws[tid] = now
        wg[tid] = g
    return now - ws[tid] < ov_judge.WAIT_MAX


def _judge_ident(model, tid):
    """trio R4: the identity a wait for the sites belongs to - the tunnel's active server (None: not a WireGuard tunnel of the model)"""
    t = _by_id((model or {}).get('tunnels') or [], tid)
    return t.get('active') if isinstance(t, dict) and isinstance(t.get('active'), str) else None


def _fresh_answer(probes, m):
    """trio R7 (Codex): the LAN is moved onto a member only by a FRESH answer - a site answer older than half of ov_judge.WEB_FRESH is
    no proof for a move (it still keeps the member alive)"""
    p = probes.get(m) if isinstance(probes, dict) else None
    if isinstance(p, dict) and _num(p.get('ready')):
        # a13-137 F4 (review C4): the readiness map's FRESH «yes» (the sites opened through THIS tunnel, its identity matched by the stamp)
        # is the active proof by itself - a reserve kept alive by its traffic because its ping is blocked (passive) moves the LAN on it
        return True
    if isinstance(p, dict) and p.get('passive'):
        return False  # all-variants (dsflash F1): data arriving keeps a member, it never moves the LAN onto it (an active answer does)
    # a13-137 stage 5 «интернет всегда» (owner 13.12, DESIGN-ALWAYS-ONLINE-137): the daemon stamps every probe with `ready` = the age of a
    # FRESH «yes» of the readiness map (ov_online: the sites answered through THIS tunnel) or False - a move needs a number; a ping is a hint
    if isinstance(p, dict) and 'ready' in p and not _num(p['ready']):
        return False
    if not isinstance(p, dict) or p.get('judged') != 'sites':
        return True
    a = p.get('web_age')
    return _num(a) and 0 <= a <= ov_judge.WEB_FRESH / 2.0


def standing(model, tid, hosts=None):
    """a13-149: the server member `tid` stands on - the active one of a WireGuard tunnel, the host of a running OpenVPN member (facts
    ovpn_host); '' = not known"""
    t = _by_id(model.get('tunnels') or [], tid)
    x = t.get('active') if t is not None else (hosts.get(tid) if isinstance(hosts, dict) else None)
    return x if isinstance(x, str) else ''


SPARE_WAIT = 30  # s: a13-149 (Codex r5 #3 / #8), like ov_provctl.UNCONF_WAIT - two rounds of the readiness map


def _spare_unconfirmed(model, s, probes, c, tid, now, need, hosts=None):
    """a13-149 (Codex r5 #3 / #8): the pair's carrier is dead and its other member `tid` answers the ping while no site confirms it: the LAN
    never moves onto it, yet its «answer» kept it out of the walk, the main provider «not exhausted» (no reserve provider, no bridge) and
    the held country's leave clock from starting. It is waited for SPARE_WAIT s per server (s['unc'] {tid: [server, t]}), then it counts as
    not answering; a fresh «yes» counts at once. The clock ends with the outage (a fresh answer of the carrier) or a WAN outage."""
    u = s.setdefault('unc', {})
    car = (c or {}).get('active')
    if tid not in ((c or {}).get('members') or []) or tid == car:
        return False
    p = probes[tid]
    pc = probes.get(car)
    alive = (pc.get('ok') is True if isinstance(pc, dict) else pc is True) and _fresh_answer(probes, car)
    if not isinstance(p, dict) or p.get('held') or alive or (tid not in u and int(s['fails'].get(car) or 0) < need):
        u.pop(tid, None)
        return False
    if p.get('ok') is True and _fresh_answer(probes, tid):
        u.pop(tid, None)
        return False
    sid = standing(model, tid, hosts)
    if tid not in u or u[tid][0] != sid or u[tid][1] > now:
        u[tid] = [sid, now]
    return now - u[tid][1] >= SPARE_WAIT


def _judge_hold(need):
    """trio 07.12 (Codex F02): the lowest death threshold any decider uses (a «fast» lane: need - 1, at least 2) - the wait for the sites
    holds the misses below it, so no lane dies while its sites are checked"""
    return min(need, max(2, need - 1))


def _st(st):
    st = st if isinstance(st, dict) else {}

    def d(k):
        return dict(st.get(k)) if isinstance(st.get(k), dict) else {}
    stats = {}
    for tid, x in d('stats').items():
        if isinstance(x, dict):
            stats[tid] = {'ring': x.get('ring') if isinstance(x.get('ring'), str) else '',
                          'rtt': x.get('rtt') if _num(x.get('rtt')) else None,
                          'ok_since': x.get('ok_since') if _num(x.get('ok_since')) else None}
    ret = st.get('ret') if isinstance(st.get('ret'), dict) else {}
    pending = {}
    for k, v in d('pending').items():
        if isinstance(v, list) and 3 <= len(v) <= 6 and v[0] in ('server', 'restart', 'rotate') and isinstance(v[1], str) \
                and _num(v[2]):
            oks = v[3] if len(v) > 3 and _num(v[3]) else 0
            gen = v[4] if len(v) > 4 and _num(v[4]) else 0
            pending[k] = [v[0], v[1], v[2], oks, gen, len(v) > 5 and v[5] is True]  # [5] = the №5 check (Nano X2)
    ck = st.get('check') if isinstance(st.get('check'), dict) else None
    if ck is not None:
        ck = {'servers': [x for x in ck.get('servers') or [] if isinstance(x, str)] if isinstance(ck.get('servers'), list)
              else [], 'tunnel': ck.get('tunnel') if isinstance(ck.get('tunnel'), str) else None,
              'tried': ck.get('tried') is True, 'suspect': ck.get('suspect') is True,
              'next': ck.get('next') if _num(ck.get('next')) else None, 'n': ck.get('n') if _num(ck.get('n')) else 0,
              't': ck.get('t') if _num(ck.get('t')) else 0}
    wm = st.get('warm') if isinstance(st.get('warm'), dict) else {}
    warm = {}
    for k in ('ok', 'fail', 'try'):
        if isinstance(wm.get(k), dict):
            x = {a: b for a, b in wm[k].items() if isinstance(a, str) and _num(b)}
            if x:
                warm[k] = x
    if _num(wm.get('last')):
        warm['last'] = wm['last']
    out = {'fails': d('fails'), 'blocked': d('blocked'), 'dead_since': st.get('dead_since') if _num(st.get('dead_since'))
            else None,
            'strikes': {k: [v[0], v[1]] for k, v in d('strikes').items()
                        if isinstance(v, list) and len(v) == 2 and _num(v[0]) and _num(v[1])},
            'stats': stats, 'wan': 'down' if st.get('wan') == 'down' else 'up',
            'restarts': {k: v for k, v in d('restarts').items() if _num(v)},
            # Ф3: the budget is counted PER TUNNEL (an old list form of Ф2 is dropped)
            'opt': {k: [x for x in v if _num(x)] for k, v in d('opt').items() if isinstance(v, list)},
            'pending': pending,
            'last_switch': st.get('last_switch') if _num(st.get('last_switch')) else None,
            'switch_fail': {k: v for k, v in d('switch_fail').items() if _num(v)},
            'ret': {'after': ret.get('after') if _num(ret.get('after')) else None,
                    'back': ret.get('back') if _num(ret.get('back')) else None},
            # stage A
            'silent': {k: [v[0], v[1]] for k, v in d('silent').items()
                       if isinstance(v, list) and len(v) == 2 and _num(v[0]) and _num(v[1])},
            'cool': {k: v for k, v in d('cool').items() if _num(v)},
            'run': [x for x in st.get('run') if isinstance(x, str)] if isinstance(st.get('run'), list) else [],
            'good': {k: v for k, v in d('good').items() if isinstance(v, str)},
            'check': ck,
            'cdead': {k: v for k, v in d('cdead').items() if _num(v)},
            'prob': {k: v for k, v in d('prob').items() if _num(v)},
            'att': [x for x in st.get('att') if _num(x)] if isinstance(st.get('att'), list) else [],
            'gen': st.get('gen') if _num(st.get('gen')) else 0,
            'nopen': st.get('nopen') is True,
            'ev': [x for x in st.get('ev') if isinstance(x, dict) and isinstance(x.get('code'), str)]
            if isinstance(st.get('ev'), list) else []}
    hd = {k: v for k, v in d('held').items() if _num(v) and k in pending}  # the start of an attempt held by the executor
    if hd:
        out['held'] = hd
    if warm:  # only when there is something (an old state file and every shared case without the check stay as they were)
        out['warm'] = warm
    fa = {}  # a12-72e FIX: failed_at {tid: {sid: t}} - only when there is something (like warm)
    for k, v in d('failed_at').items():
        if isinstance(k, str) and isinstance(v, dict):
            x = {a: b for a, b in v.items() if isinstance(a, str) and _num(b)}
            if x:
                fa[k] = x
    if fa:
        out['failed_at'] = fa
    rk = {}  # a12-73 (owner 24.11 21:20): the learned speed table {sid: [answers, failures, seconds]} - only when there is something
    for k, v in d('rank').items():
        if isinstance(k, str) and isinstance(v, list) and len(v) == 3 and _num(v[0]) and _num(v[1]) and _num(v[2]):
            rk[k] = [int(v[0]), int(v[1]), float(v[2])]
    if rk:
        out['rank'] = rk
    lo = {}  # a12-112 loss: the FRESH WAN loss of the WireGuard servers {sid: [loss %, rtt ms | -1]} (ov_loss.rank_facts, set every tick)
    for k, v in d('loss').items():
        if isinstance(k, str) and isinstance(v, list) and len(v) == 2 and _num(v[0]) and _num(v[1]):
            lo[k] = [v[0], v[1]]
    if lo:
        out['loss'] = lo
    vo = {k: v for k, v in d('votes').items() if isinstance(k, str) and _num(v)}  # a13-161: the votes of the methods (ov_councild.facts, set every tick)
    if vo:
        out['votes'] = vo
    # a12-72e merge (Ф6 + FIX): the ONE walk memory is failed_at; walk_done is only the latch of the walk-end event VPN-OWN-159
    # (the carrier tunnel whose channel has no untried server left; dropped when the carrier answers or an untried one is taken)
    if _num(st.get('bridge_end')):  # a12-95: when a bridge ended because its walk was over (ov_ctl.decide new_failure)
        out['bridge_end'] = st['bridge_end']
    if isinstance(st.get('walk_done'), str):
        out['walk_done'] = st['walk_done']
    we = {k: v for k, v in d('walk_ep').items() if isinstance(k, str) and _num(v)}  # a12-82 W1: {tid: start of its failure episode}
    if we:
        out['walk_ep'] = we
    od = {k: v for k, v in d('ovdone').items() if isinstance(k, str) and _num(v)}  # a12-110: {tid: the episode whose walk end was said}
    if od:
        out['ovdone'] = od
    bp = {k: v for k, v in d('bprobe').items() if isinstance(k, str) and _num(v)}  # a12-111 F5: {tid: the OpenVPN gap of its bridge probe}
    if bp:
        out['bprobe'] = bp
    ek = {k: v for k, v in d('ep_keep').items() if isinstance(k, str) and _num(v)}  # a12-96: {tid: an open episode is kept until}
    if ek:
        out['ep_keep'] = ek
    en = {k: v for k, v in d('ep_need').items() if isinstance(k, str) and _num(v)}  # a12-110 golden3 X2: {lane tid: its death threshold}
    if en:
        out['ep_need'] = en
    tk = {k: v for k, v in d('ttake').items() if isinstance(k, str) and _num(v)}  # a12-112 F3: {sid: taken on a check's answer at}
    tv = {k: [v[0], v[1]] for k, v in d('tvoid').items() if isinstance(k, str) and isinstance(v, list) and len(v) == 2 and _num(v[0])
          and _num(v[1])}  # a12-112 H1: {sid: [n, until]} a check's answer voided by a failed real attempt
    if tv:
        out['tvoid'] = tv
    if tk:
        out['ttake'] = tk
    rc = {k: v for k, v in d('rcv').items() if isinstance(k, str) and _num(v)}  # a13-148: {tid: its last recovery attempt (recover_live)}
    if rc:
        out['rcv'] = rc
    mu = {}  # a13-148 (Codex 147 r1 #4): mute {tid: {sid: t}} - the server gave NO handshake (the silent bridge counts only these)
    for k, v in d('mute').items():
        if isinstance(k, str) and isinstance(v, dict):
            x = {a: b for a, b in v.items() if isinstance(a, str) and _num(b)}
            if x:
                mu[k] = x
    if mu:
        out['mute'] = mu
    ps = {}  # a13-152: psil {tid: {sid: t}} - a bridge probe of this server found NO answer (it counts for the silent bridge only)
    for k, v in d('psil').items():
        if isinstance(k, str) and isinstance(v, dict):
            x = {a: b for a, b in v.items() if isinstance(a, str) and _num(b)}
            if x:
                ps[k] = x
    if ps:
        out['psil'] = ps
    pz = {k: v for k, v in d('pas').items() if isinstance(k, str) and _num(v)}  # walkfix R2: {tid: first failed active probe in a row}
    if pz:
        out['pas'] = pz
    ws = {k: v for k, v in d('wsite').items() if isinstance(k, str) and _num(v)}  # a13-130 judge: {tid: since the verdict waits}
    if ws:
        out['wsite'] = ws
        wg = {k: v for k, v in d('wsgen').items() if k in ws and (_num(v) or isinstance(v, str))}  # trio: {tid: the server of that wait}
        if wg:
            out['wsgen'] = wg
    sp = {k: [int(v[0]), v[1]] for k, v in d('sprep').items() if isinstance(k, str) and isinstance(v, list) and len(v) == 2
          and _num(v[0]) and _num(v[1])}  # a12-111 lanespare: {spare OpenVPN tid: [repairs, since]} (_lane_spare_fix)
    if sp:
        out['sprep'] = sp
    lm = {k: v for k, v in d('lmove').items() if isinstance(k, str) and isinstance(v, str)}  # a13-137 stage 5: {lane channel: its dead
    if lm:                                                                                   # member walked behind the move} (decide_lanes)
        out['lmove'] = lm
    for k in ('dark', 'dark_wd'):  # a12-112 outage: since when the LAN has no working path / when the WAN went down meanwhile
        if _num(st.get(k)):
            out[k] = st[k]
    if _num(st.get('wan_since')):  # a12-96 O1-01: when the WAN-down verdict was made (ov_main; moved with the walk freeze)
        out['wan_since'] = st['wan_since']
    for k in ('wan_up', 'wan_dn'):  # a12-102: when the WAN came up / the first WAN-down verdict of this outage (never moved by a freeze)
        if _num(st.get(k)):
            out[k] = st[k]
    ca = {}  # a12-102: {tid: {sid: t}} the cold WAN attempts that did not answer - only the order of the walk, never «tried»
    for k, v in d('cold_at').items():
        if isinstance(k, str) and isinstance(v, dict):
            x = {a: b for a, b in v.items() if isinstance(a, str) and _num(b)}
            if x:
                ca[k] = x
    if ca:
        out['cold_at'] = ca
    ea = {k: v for k, v in d('ep_ans').items() if isinstance(k, str) and _num(v)}  # a12-96 OG2-06: {tid: its last answer in its episode}
    if ea:
        out['ep_ans'] = ea
    br = st.get('bridge')  # owner 25.11: {'from': the walked channel's member, 'since': t} while the bridge carries the traffic
    if isinstance(br, dict) and isinstance(br.get('from'), str) and _num(br.get('since')):
        out['bridge'] = {'from': br['from'], 'since': br['since']}
        if isinstance(br.get('flap'), str):  # a12-82 L2: the flapping server the walked member leaves behind the bridge
            out['bridge']['flap'] = br['flap']
        if br.get('stable') is True:  # a12-82 L2: the bridge budget was spent at its start - the way back waits bridge_stable
            out['bridge']['stable'] = True
        if _num(br.get('up')):  # a12-84 F83-05: since when the walked member has not been dead (the calm window of bridge_stable)
            out['bridge']['up'] = br['up']
        if br.get('online') is True:  # a13-137 stage 5: the bridge started by online_now (the bridge setting off)
            out['bridge']['online'] = True
        if br.get('held') is True:  # a13-152: the walked member is the owner's choice (ov_main.manual_holds keeps its record meanwhile)
            out['bridge']['held'] = True
    bh = [[x[0], x[1], x[2]] for x in (st.get('brh') if isinstance(st.get('brh'), list) else [])  # a12-82 L2: [t, from, server|'']
          if isinstance(x, list) and len(x) == 3 and _num(x[0]) and isinstance(x[1], str) and isinstance(x[2], str)]
    if bh:
        out['brh'] = bh
    ag = {k: v for k, v in d('again').items() if isinstance(v, str)}  # F79-1: {tid: sid} a FAILED server of the tunnel answered again
    if ag:
        out['again'] = ag
    hd = {}  # a12-82: {channel: {'cc', 'since', 'pz', 'wd', 'out', 'away'}} the held country's wait (hold_track) - only when there is something
    for k, v in d('hold').items():
        if isinstance(k, str) and isinstance(v, dict) and isinstance(v.get('cc'), str):
            r = {'cc': v['cc']}
            for f in HOLD_TIMES:
                if _num(v.get(f)):
                    r[f] = v[f]
            hd[k] = r
    if hd:
        out['hold'] = hd
    un = {k: [v[0], v[1]] for k, v in d('unc').items() if isinstance(k, str) and isinstance(v, list) and len(v) == 2
          and isinstance(v[0], str) and _num(v[1])}  # a13-149: {spare tid: [server, unconfirmed since]}
    if un:
        out['unc'] = un
    if isinstance(st.get('prov'), dict):  # a12-111 item 31: the provider level's own state (ov_provctl), carried untouched
        out['prov'] = st['prov']
    return out


# a12-82: a hold record (monotonic s; pz = WAN-down s inside the wait; k = countries let); a12-83 R82-01: hw = the «home not confirmed»
# note of this away period (VPN-OWN-260 once)
HOLD_TIMES = ('since', 'pz', 'wd', 'out', 'away', 'k', 'hw')


def _held_out(c, m):
    """a12-82: member `m` of channel `c` stands outside the country the channel holds (ov_model.hold_view): never a switch target nor a
    bridge - the ONE check of every member move (emergency, bridge, return, a lane's other protocol, the leave after an edit)."""
    return m in (c.get('hold_out') or [])


def _gone(model, facts, m):
    """a12-89 (stand -88 lanes_ops83 o6: the owner switched off s18 under lane c2 - the lane left to its OpenVPN member at once, but its
    return to the first member brought it back onto the switched-off s18 every ~120 s, 3 times in 300 s): member `m` stands on a server
    the owner switched off / removed / took out of its line. Such a member is never the target of an OPTIONAL move (the pair's return to
    its primary, the way back from a bridge, a lane's return to its first member, the leave after an edit): the normal change
    (decide_leave) moves it to another server first. facts['gone'] = ov_main own_gone (WireGuard by the copy, OpenVPN by the executor's
    current host); a WireGuard member is checked in the model too. An emergency (the carrier is dead) is never held by it."""
    g = facts.get('gone') if isinstance(facts, dict) else None
    if isinstance(g, list) and m in g:
        return True
    t = _by_id(model.get('tunnels', []) if isinstance(model, dict) else [], m)
    return t is not None and ov_model.must_leave(model, t)


def lane_ready(model, probes, gone=None):
    """a12-89 laneoff / a12-92 (Nano n90c9 X1): the devices of the WireGuard lane members that do not carry and answered THIS tick through
    their own tunnel - ready reserves (T11: a move onto one needs no new handshake). Never a pair member, an OpenVPN member, or a member
    on a server the owner switched off / removed / took out of its line (_gone: gone = ov_main own_gone + the model's must_leave): before,
    such a member was «ready» and a move onto it committed without its new handshake. -> [dev]"""
    out = []
    probes = probes if isinstance(probes, dict) else {}
    chans = model.get('channels') or [] if isinstance(model, dict) else []
    pair = [m for c in chans if c.get('role') == 'pair' for m in c.get('members') or []]
    for c in chans:
        if c.get('role') != 'lane':
            continue
        for tid in c.get('members') or []:
            t = _by_id(model.get('tunnels') or [], tid)
            if t is None or tid in pair or tid == c.get('active') or not _probe(probes.get(tid))[0] or                     _gone(model, {'gone': gone if isinstance(gone, list) else []}, tid):
                continue
            if t.get('dev') and t['dev'] not in out:
                out.append(t['dev'])
    return out


def reserve_ready(model, probes, ovalive, gone=None):
    """a12-111 rc4 reserve (stand MT3000 02.12 12:24: a move onto the reserve provider's tunnel - 562 why=bridge / 560 - ROLLED BACK by
    VPN-OWN-040 live=false required=true seconds=10.1 while the reserve worked): the devices of the reserve's kept-up members
    (ov_model.reserve_up of every pair channel) that are ready by the pair members' criterion - an OpenVPN one whose last check was alive
    (ovalive {tid: dev}), a WireGuard one that answered THIS tick through its own tunnel (probes[tid].ok). T11: a move onto one needs no
    new handshake (an idle peer makes the next one only at the rekey, ~120 s, never inside the 10 s wait). Never a member on a server the
    owner took away (_gone: gone + must_leave) - a move onto it waits for its own new handshake. -> [dev]"""
    out = []
    probes = probes if isinstance(probes, dict) else {}
    ovalive = ovalive if isinstance(ovalive, dict) else {}
    chans = model.get('channels') or [] if isinstance(model, dict) else []
    for c in chans:
        for tid in (ov_model.reserve_up(c) if c.get('role') == 'pair' else []):
            if _gone(model, {'gone': gone if isinstance(gone, list) else []}, tid):
                continue
            if tid in ovalive:
                dev = ovalive[tid]
            else:
                t = _by_id(model.get('tunnels') or [], tid)
                dev = t.get('dev') if t is not None and _probe(probes.get(tid))[0] else None
            if isinstance(dev, str) and dev and dev not in out:
                out.append(dev)
    return out


def account_of(model, tid):
    """a12-88 (stand -86 walk_ovpn_golden83): the account whose key / login a tunnel uses - 'wg:<identity>' for a WireGuard tunnel (its
    key), 'ovpn:<id>' for an OpenVPN member (its own credentials and account guards in the executor), None = unknown.
    a12-89 (Fable F88-04): the key of a WireGuard tunnel is the one of its ACTIVE server (servers of one tunnel may use different
    accounts - a .conf of another account); the tunnel's own 'identity' (set at the import) only when the active server is not found."""
    if not isinstance(model, dict):
        return None
    t = _by_id(model.get('tunnels') or [], tid)
    if t is not None:
        sv = _by_id([x for x in (model.get('servers') or []) if isinstance(x, dict)], t.get('active'))
        ident = sv.get('identity') if sv is not None and sv.get('identity') else t.get('identity')
        return 'wg:' + str(ident or '')
    if _by_id([e for e in (model.get('openvpn') or []) if isinstance(e, dict)], tid) is not None:
        return 'ovpn:' + tid
    return None


def _check_scope(model, ck, tid):
    """a12-88: does the key/account check `ck` (VPN-OWN-094/095, opened by silent servers of ck['tunnel']) concern tunnel `tid`? Only a
    tunnel of the SAME account: its pause never holds another account's member and a failure there never grows it. Unknown (no model,
    an unknown tunnel) = the old behaviour (it concerns every tunnel)."""
    if ck is None:
        return False
    a, b = account_of(model, ck['tunnel']), account_of(model, tid)
    return a is None or b is None or a == b


def _mark_failed(s, tid, sid, now):
    """a12-72e FIX: server `sid` failed on tunnel `tid` now (its attempt failed / the carrier died on it)."""
    if isinstance(tid, str) and isinstance(sid, str) and sid:
        s.setdefault('failed_at', {}).setdefault(tid, {})[sid] = now


MUTE_KEEP = 3600  # s: a13-148 - a mute mark older than this is dropped when the next one is written (bounded RAM / ctl.json)
RECOVER_EVERY = 60  # s: a13-148 - one recovery attempt of a dead WireGuard member on a fresh answer at most this often (recover_live)


def _mark_mute(s, tid, sid, now, key='mute'):
    """a13-148 (Codex 147 r1 #4): server `sid` gave NO handshake on tunnel `tid` now - a silent attempt (diag silent / other / none) or the
    carrier died on it without a fresh handshake. failed_at also holds slow servers, cookies, quality signals and suspect-account
    failures: the silent bridge (ov_provctl._silent) counts only these marks (and only while failed_at still holds the server)."""
    if isinstance(tid, str) and isinstance(sid, str) and sid:
        mu = s.setdefault(key, {})  # a13-152: key 'psil' = a failed bridge probe (see after)
        mu.setdefault(tid, {})[sid] = now
        for k in list(mu):  # Codex 148 r1 #4: every row is pruned (a tunnel removed since included)
            row = mu[k] if isinstance(mu[k], dict) else {}
            for x in [x for x, t in row.items() if not _num(t) or now - t > MUTE_KEEP]:
                row.pop(x)
            if row:
                mu[k] = row
            else:
                mu.pop(k)


RANK_FAIL_S = 30.0  # a12-73: a failed attempt counts as 30 s (slower than any answer within the 10 s window)
RANK_UNKNOWN_S = 8.0  # a never measured server sits between the proven fast and the proven slow ones


def _rank_note(s, sid, ok, secs):
    """a12-73 (owner 24.11 21:20 «быстрые вверх, медленные вниз, после каждого сбоя пересобирать»): after every real attempt the
    server's speed table moves: an answer counts its seconds to the first handshake, a failure RANK_FAIL_S; the score is a moving
    average (half the old, half the new), so a server that turned fast climbs back within a few answers."""
    if not isinstance(sid, str) or not sid:
        return
    r = s.setdefault('rank', {}).get(sid) or [0, 0, RANK_UNKNOWN_S]
    seen = r[0] + r[1]
    if ok and _num(secs) and secs >= 0:
        x = float(secs)
    elif ok:  # Nano a73-rank X2: an answer without measured seconds (the async path) keeps the score; a first one = 4 s
        x = r[2] if seen else RANK_UNKNOWN_S / 2.0
    else:
        x = RANK_FAIL_S
    v = x if seen == 0 else (r[2] + x) / 2.0
    s['rank'][sid] = [r[0] + (1 if ok else 0), r[1] + (0 if ok else 1), math.floor(v * 100 + 0.5) / 100.0]  # X1: = Lua


LOSS_VOTE = 0.02  # a13-161: one lost % weighs this much of a vote (15 % = 0.3: more than two usual servers differ by)


def vote_of(s, x):
    """a13-161 council: the vote of server x (ov_council.vote: how likely it answers beside the others), less its fresh loss, in steps of 1/20;
    0 = nothing known."""
    m = (s.get('loss') or {}).get(x)
    return ov_council.vote_round((s.get('votes') or {}).get(x, 0) - (LOSS_VOTE * m[0] if m else 0))


def rank_order(s, cands, bad=None):
    """a12-73: the candidates sorted by the learned speed (fast first, never measured in the middle, slow last); equal scores keep
    the list order. Used by the walk when server_order is 'fastest' (the product default).
    a12-112 loss (owner 02.12 15:10 «тестировать на потери и выбирать лучший»): with a fresh WAN loss measurement (s['loss'], ov_loss):
    a server losing >= `bad` % (setting loss_bad) goes below every one that loses less; below that bar every lost % adds
    ov_loss.LOSS_S_PER_PCT s to its learned score; equal scores go by the measured rtt (no measurement last), then the list order.
    Without s['loss'] the order is exactly the a12-73 one.
    a13-161 council: with s['votes'] the servers under the bar go by the vote first (vote_of), equal votes by the learned speed as before:
    the speed table alone put the server that answers first in 0.50 of the cases, the votes in 0.58 (MT6000, 18-28.12)"""
    rk = s.get('rank') or {}
    lo = s.get('loss') or {}
    votes = bool(s.get('votes'))
    bad = bad if _num(bad) else CFG['loss_bad']

    def key(x):
        r = rk.get(x)
        sc = r[2] if r else RANK_UNKNOWN_S
        m = lo.get(x)
        vt = -vote_of(s, x) if votes else 0
        if not m:
            return (0, vt, sc, ov_loss.RTT_NONE, cands.index(x))
        b = 1 if m[0] >= bad else 0
        return (b, vt, sc if b else sc + ov_loss.LOSS_S_PER_PCT * m[0], m[1] if m[1] >= 0 else ov_loss.RTT_NONE, cands.index(x))
    return sorted(cands, key=key)


# F79-2 (stand -79, matrix «всё выкл» 25.11: 175 -> 034 back after 2 s -> 175 -> 034): the walked member's probe answered once on
# its OLD handshake right after the bridge started and the traffic went back to a dead tunnel. Back from the bridge only on proof made
# after the bridge started: its probes answered without a break for bridge_confirm s (Nano a1279pm X2: an answered attempt alone is no
# proof). a12-82 (Fable -81 R6, owner 26.11 «спокойный набор»): the way back uses the ov_stops rule / setting bridge_confirm (60 s);
# BRIDGE_CONFIRM stays only the F79-1 proof that a total outage's walk memory is void (_memory_refuted - not the way back)
BRIDGE_CONFIRM = 10


def bridge_entry(s, cfg, now, carrier, primary, member, held, untried):
    """a12-82 (Fable -81 L3): the ONE decision of the bridge. The carrier is dead and `member` - a live member of the other protocol, the
    caller's candidate (a filter of the candidates, e.g. «hold the country», goes BEFORE this call) - answers. -> None (no bridge: the
    caller keeps its old order - the walk of the carrier's channel first, then the move) | 'plain' (the reserve carried and died, the
    member is the primary: a plain move, no mark, no way back) | 'start' (the bridge: the LAN through `member` now, the carrier's
    channel walked behind it, the way back when it answers). The bridge with its way back starts only from the PRIMARY (or a member the
    owner chose, `held`): a reserve that carries legitimately (after VPN-OWN-159 with «hold the working channel», after a boot) is never
    called back by a bridge. `untried` = a function: is an untried server of the carrier's channel left (evaluated only when needed)."""
    if cfg['bridge'] != 'on' or cfg['server_first'] == 'off':
        return None
    if carrier != primary and not held:
        return 'plain' if member == primary else None
    return 'start' if untried() else None


def leave_by(c, s, cfg, now, carrier, primary, others, held, signal, fine):
    """a13-152 (logic run 23.12): the carrier ANSWERS but loses most of the traffic (the site signal OWN-QUALITY-FAIL). Its server change ran in
    front of the LAN: each server that does not answer was 10 s of darkness. With the bridge on and a live other member the LAN moves there
    first and the servers are walked behind it. -> that member | None (no bridge, no live member, the bridge budget or the switch hold
    says no: the change runs as before). fine(member) = it answers now and may carry."""
    if signal != 'OWN-QUALITY-FAIL' or s.get('bridge') is not None:
        return None
    if s['last_switch'] is not None and now - s['last_switch'] < cfg['hold'] and S.active('switch_hold', cfg):
        return None
    if bridge_limits(s, cfg, now, carrier, '')[2]:
        return None
    for m in others:
        if m not in s['pending'] and fine(m) and bridge_entry(s, cfg, now, carrier, primary, m, held, lambda: True) == 'start':
            return m
    return None


def bridge_limits(s, cfg, now, frm, server):
    """a12-82 (Fable -81 L2: 80 LAN switches in 10 minutes from one flapping server, never left) -> (flap, count, stable, used) of a
    bridge starting now from member `frm` on `server` ('' = an OpenVPN member: its host is the executor's, never «left» here):
    flap = the server to leave (bridge_flap bridges from it within bridge_flap_window, this one included) | None; stable = the bridge
    budget (bridge_budget per bridge_window) is spent: the way back waits bridge_stable s. Both rules switchable (off = as in -81)."""
    h = s.get('brh') or []
    same = sum(1 for t, f, sv in h if f == frm and sv == server and 0 <= now - t < cfg['bridge_flap_window']) + 1
    used = sum(1 for t, _f, _sv in h if 0 <= now - t < cfg['bridge_window'])
    flap = server if server and same >= cfg['bridge_flap'] and S.active('bridge_flap', cfg) else None
    stable = used >= cfg['bridge_budget'] and S.active('bridge_budget', cfg)
    return flap, same, stable, used


def switch_held(st, tid, now, cfg):
    """the switch onto `tid` failed recently (switch_fail until now + hold) and the switch_hold rule is on -> True: no new attempt yet.
    a13-137 (Nano a137fix X1): the owner walk's wait form uses it too - one rule for every switch path"""
    sf = st.get('switch_fail') if isinstance(st, dict) and isinstance(st.get('switch_fail'), dict) else {}
    u = sf.get(tid)
    return bool(_num(u) and u > now and S.active('switch_hold', cfg))


def _bridge_started(s, action, now, cfg):
    """after(): the bridge carries now - its mark, its record in the history, the limiter's verdicts (VPN-OWN-254 / 255, once per
    episode: here, at its start) and the usual «known bad» treatment of a flapping server (a strike and its block)."""
    frm, sv = action['from'], action.get('from_server') if isinstance(action.get('from_server'), str) else ''
    flap, same, stable, used = bridge_limits(s, cfg, now, frm, sv)
    s['bridge'] = {'from': frm, 'since': now}
    if action.get('online') is True:  # a13-137 stage 5: started by online_now - kept by the bridge rules until it ends
        s['bridge']['online'] = True
    if action.get('owner_from') is True:
        s['bridge']['held'] = True
    lv = action.get('leave') if flap is None else None
    if isinstance(lv, str) and lv:  # a13-152: the lossy server of the primary is left BEHIND the bridge (see decide): marked, never returned to
        s['bridge']['flap'] = lv
        _mark_failed(s, frm, lv, now)
    s.setdefault('brh', []).append([now, frm, sv])
    if flap is not None:
        s['bridge']['flap'] = flap
        _mark_failed(s, frm, flap, now)
        prev = s['strikes'].get(flap)
        n = prev[0] + 1 if prev and now - prev[1] < cfg['strike_forget'] else 1
        s['strikes'][flap] = [n, now]
        s['prob'].pop(flap, None)
        base = _block_base(n, cfg)
        if base > 0:
            s['blocked'][flap] = now + (base * (100 + ov_health.jitter(flap, n, now, cfg['jitter']))) // 100
        s['ev'].append({'code': C('OWN-BRIDGE-FLAP'), 'tunnel': frm, 'server': flap, 'count': same,
                        'window': cfg['bridge_flap_window'], 'rule': 'bridge_flap'})
    if stable:
        s['bridge']['stable'] = True
        s['ev'].append({'code': C('OWN-BRIDGE-BUDGET'), 'tunnel': frm, 'used': used, 'window': cfg['bridge_window'],
                        'stable': cfg['bridge_stable'], 'rule': 'bridge_budget'})


# Fable a1279 M4: the ov_stops rule behind a wait of the OpenVPN executor (facts ovpn_wait)
OVPN_WAIT_RULE = {C('OWN-OVPN-LOGIN-PACE'): 'ovpn_login_pace', C('OWN-OVPN-AUTH-PAUSE'): 'ovpn_auth_pause',
                  C('OWN-OVPN-AUTH-ACCOUNT'): 'ovpn_auth_pause',
                  # a12-82: the account's login gap / unclean pause (ov_ovpn.may_login) - a wait, never the end of the walk
                  C('OWN-OVPN-LOGIN-GAP'): 'ovpn_login_gap', C('OWN-OVPN-UNCLEAN'): 'ovpn_unclean_pause',
                  # a12-97 C1: the host GL's OpenVPN client just left waits under the same rule (ov_ovpn.may_try, VPN-OWN-360)
                  C('OWN-OVPN-GL-SESSION'): 'ovpn_unclean_pause',
                  # a12-111 sessgap (owner 01.12): the pause after the exit of the account's last session (ov_ovpn.may_login, VPN-OWN-586)
                  C('OWN-OVPN-SESSION-GAP'): 'ovpn_session_gap'}
# a12-82 (kernel lab m73 / indep walk): while the OpenVPN carrier only waits for the account's login gap / unclean pause, that wait is the
# reason of the held round - a later guard of another member (the dead WG reserve's storm guard, VPN-OWN-098) never overwrites it
EXEC_WAIT = ('ovpn_login_gap', 'ovpn_unclean_pause', 'ovpn_session_gap')  # a12-111 sessgap
# a12-95 F95G-01: the PACING waits of the OpenVPN executor - an untried host waiting for one of them keeps the walk open (the golden rule);
# the account pause (ovpn_auth_pause) does not (the no-stall rule: a refused account would keep the LAN dark for hours)
PACE_RULES = ('ovpn_login_gap', 'ovpn_unclean_pause', 'ovpn_login_pace', 'ovpn_session_gap')  # a12-111 sessgap: a wait like the gap
# a12-111 probewalk (owner 01.12, DESIGN ovprobe §2.1): the most IPv4 hosts the controller asks the pre-auth probe for in one tick (pair + lanes;
# the daemon probes them next tick, at most once per host per 60 s)
PROBE_REQ_MAX = 8


def ov_probe_req(facts, tid):
    """a12-111 probewalk: OpenVPN member `tid` walks (it missed an answer / is dead) - the next untried hosts of its walk without a fresh probe
    answer (facts ovpn_ahead[tid], ov_ovprof.probe_ahead) are appended to facts ovprobe_req (the daemon's fresh list of this tick), so its
    next login goes to a host that answered. Nothing waits for the answers: a host with no fresh answer is tried as before."""
    if not isinstance(facts, dict) or facts.get('ovprobe_on') is not True:
        return
    rq, ah = facts.get('ovprobe_req'), facts.get('ovpn_ahead')
    if not isinstance(rq, list) or not isinstance(ah, dict) or not isinstance(ah.get(tid), list):
        return
    for h in ah[tid]:
        if len(rq) >= PROBE_REQ_MAX:
            return
        if isinstance(h, str) and h not in rq:
            rq.append(h)


def ov_end_why(facts, tid):
    """a12-111 probewalk: the reason of the OpenVPN walk end of member `tid` when nothing untried is left - 'probe_dead' (every host of its
    episode not tried yet is skipped now by a fresh probe «dead», facts ovpn_pdead: no login was spent on them; the rest were tried) or
    'tried' (every distinct IP tried) - VPN-OWN-159 why=."""
    pd = facts.get('ovpn_pdead') if isinstance(facts, dict) and isinstance(facts.get('ovpn_pdead'), dict) else {}
    ou = facts.get('ovpn_untried') if isinstance(facts, dict) and isinstance(facts.get('ovpn_untried'), dict) else {}
    return 'probe_dead' if _num(pd.get(tid)) and pd[tid] > 0 and ou.get(tid) is False else 'tried'


def _failed_recent(s, tid, now, cfg):
    """a12-72e FIX: {sid: t} of the servers of tunnel `tid` that failed within `failed_memory` s."""
    x = (s.get('failed_at') or {}).get(tid) or {}
    return {k: v for k, v in x.items() if _num(v) and 0 <= now - v < cfg['failed_memory']}


def _episode(s, tid):
    """a12-82 W1 (stand 26.11, walkstat80 rounds 2-3): the start of the CURRENT failure episode of tunnel `tid` (walk_ep: set when it
    dies as the carrier, kept through the bridge and through the next deaths, closed when it answered walk_fresh s without a break)
    - or None (no failure episode now)."""
    t0 = (s.get('walk_ep') or {}).get(tid)
    return t0 if _num(t0) else None


def _walk_tried(s, tid, now, cfg):
    """a12-82 W1: {sid: t} of the servers of `tid` already tried in THIS failure episode (the owner's core rule: every server of the
    protocol ONCE per walk). A failure of an earlier episode only orders the candidates (walk_pick), it never makes a server «tried».
    Outside an episode = every failure within failed_memory (as before)."""
    f = _failed_recent(s, tid, now, cfg)
    e = _episode(s, tid)
    return f if e is None else {k: v for k, v in f.items() if v >= e}


def _memory_refuted(model, s, tid, now, cfg):
    """F79-1 (stand 25.11 uptime 24523 / 25586, also with every rule at its default): in a TOTAL outage every server of the channel
    failed; the path came back, a server of that very list carried the traffic for minutes and died - the walk memory (failed_memory,
    30 min) still called all of them tried: VPN-OWN-159 tried=10 without ONE attempt, no bridge, the return policy brought the traffic
    back only after 142 s. The memory is refuted when a server it calls failed answers BRIDGE_CONFIRM s without a break AND it leaves no
    untried server in the channel: the failures were of the path, not of the servers -> the next failure walks all of them again.
    One-by-one failures (the carrier of the moment never failed before) keep the memory as it is; blocks / strikes are untouched."""
    t = _by_id(model.get('tunnels', []), tid)
    failed = _failed_recent(s, tid, now, cfg)
    x = s['stats'].get(tid) or {}
    ag = s.get('again') or {}
    if t is None or not failed:
        ag.pop(tid, None)
    elif _num(x.get('ok_since')) and now - x['ok_since'] >= BRIDGE_CONFIRM and (t['active'] in failed or ag.get(tid) == t['active']):
        ag.pop(tid, None)
        cands = ov_model.ranked(model, tid, {'now': now, 'blocked': {}, 'avoid_hosts': []})
        if cands and all(c in failed for c in cands):
            s['failed_at'].pop(tid)
            if not s['failed_at']:
                s.pop('failed_at')
    if 'again' in s and not ag:
        s.pop('again')


def answer_void(s, tid, sid, now):
    """a12-112 F3 (Fable stage 4, -110: «handshake yes, traffic no» - the continuous test answers by a HANDSHAKE only; such a server was
    taken again after every answer, every ~12-17 s for ever, past the storm guard and its block, failed_at rewritten each time): server
    `sid` was TAKEN on a check's answer (ttake: tested_live / the outage guard), that real attempt on tunnel `tid` FAILED (failed_at at or
    after the take) and the block of that failure still runs -> a handshake of the check is no evidence any more (no real traffic): it is
    not taken on an answer again until the block ends. A failure BEFORE the answer (a server that came back) never voids an answer."""
    tv = (s.get('tvoid') or {}).get(sid)
    if tv is not None and tv[1] > now:  # a12-112 H1 (critic): voided by a failed real attempt - whether or not that failure left a block
        return True
    tk = (s.get('ttake') or {}).get(sid)
    fa = ((s.get('failed_at') or {}).get(tid) or {}).get(sid)
    b = s['blocked'].get(sid)
    return _num(tk) and _num(fa) and fa >= tk and _num(b) and b > now


TAKE_PROVEN = 30  # s: a13-145 - a take on a check's answer is proven by this long unbroken carrying with a fresh active answer (decide)
TVOID_WINDOW = 60  # s: a12-112 H1 - a failed real attempt this soon after its take on a check's answer voids the answer (pending / cold waits)


def _tvoid_note(s, sid, ok, now, cfg):
    """a12-112 H1 (critic CRITIC-110-OUTAGE H1: F3 held only when the failure left a block - a suspect account check, an unsynchronised
    clock after a power cut, block_steps off never block, and the test / the guard took the handshake-only server every ~12 s): the real
    attempt on server `sid` that was taken on a check's answer (ttake, within TVOID_WINDOW) failed -> the answers of the checks are void for
    the rule test_void's step (300 -> 600 -> 1800 s, growing while it repeats); a success clears it."""
    tk = (s.get('ttake') or {}).get(sid)
    tv = s.get('tvoid') or {}
    if ok:
        tv.pop(sid, None)
    elif _num(tk) and 0 <= now - tk <= TVOID_WINDOW:
        prev = tv.get(sid)
        n = prev[0] + 1 if prev is not None else 1
        tv[sid] = [n, now + S.next_wait('test_void', n, cfg)]
    if tv:
        s['tvoid'] = tv
    else:
        s.pop('tvoid', None)


def by_country(model, cands, order):
    """a12-82: the candidates in the order of the countries (a country not in the order last), the order inside a country kept."""
    by = {x['id']: x.get('country') for x in model.get('servers', [])}

    def rk(sid):
        cc = by.get(sid)
        return order.index(cc) if cc in order else len(order)
    return sorted(cands, key=lambda x: (rk(x), cands.index(x)))


def test_cands(model, st, now, cfg=None, facts=None):
    """a12-110 (owner 30.11 ~16:30: «когда определили, что интернета нет, все хосты сдохли - мы всё равно должны постоянно тестировать по
    двум каналам, по двум протоколам; интернет может в любой момент появиться - моментально восстанавливаемся»): TESTING is separate
    from CARRYING. While EVERY member of a pair is dead (the kill switch holds the LAN) and the WAN is up, ov_main tests the WireGuard
    servers of its dead WireGuard members in the background - a throw-away interface, handshakes only, no login, no traffic (test_step);
    the OpenVPN members keep their executor's attempts at the login pace. -> [[tunnel, server], ...] in the walk order of each member
    (its own country, never a host an interface of ours uses now: one key on two endpoints of one server breaks both; never a tunnel
    whose attempt is in flight), or None = no test now (the setting off, server_first off, a late tick, the WAN down, a member answers).
    An answer (warm_note True after the outage began) is taken by decide at once (tested_live)."""
    cfg = _cfg(cfg)
    s = _st(st)
    f = facts if isinstance(facts, dict) else {}
    if cfg['test'] != 'on' or cfg['server_first'] == 'off' or f.get('late') is True or s['wan'] != 'up':
        return None
    need = cfg['fails_needed']
    out, seen = [], []
    for c in model.get('channels', []):
        mem = c.get('members') or []
        if c.get('role') != 'pair' or not mem or any(int(s['fails'].get(m) or 0) < need for m in mem):
            continue
        for tid in mem:
            t = _by_id(model.get('tunnels', []), tid)
            if t is None or t.get('kind', 'wg') != 'wg' or tid in s['pending']:
                continue
            avoid = walk_avoid(model, tid)
            sv = _by_id(model.get('servers', []), t.get('active'))
            if sv is not None and sv.get('host'):
                avoid.append(sv['host'])
            for sid in ov_model.ranked(model, tid, {'now': now, 'blocked': {}, 'avoid_hosts': avoid}):
                if sid not in seen:
                    seen.append(sid)
                    out.append([tid, sid])
    return out or None


def walk_avoid(model, tid):
    """The hosts the walk of tunnel `tid` never takes: the active server's host of every OTHER tunnel (pair member or lane - one key on
    two endpoints of one server breaks both; dead there = dead here, A-6). Shared by decide's walk and the held country's exhaustion."""
    out = []
    for t in model.get('tunnels', []):
        if t.get('id') != tid:
            sv = _by_id(model.get('servers', []), t.get('active'))
            if sv is not None and sv.get('host'):
                out.append(sv['host'])
    return out


def walk_skip(s, tid, now, first=True):
    """The servers the walk of `tid` skips now -> {sid: until}: blocks and cooling (a background «dead» is ordered by walk_pick, not
    skipped). a12-82 W1: the golden walk of a failure episode (`first`) skips no server blocked BEFORE it (an earlier failure's block only
    orders it, last); a block struck in THIS episode and the short `cool` skip stay."""
    e = _episode(s, tid) if first else None
    if e is None:
        return _skip(s, now)
    skip = {k: v for k, v in s['blocked'].items() if k in s['strikes'] and s['strikes'][k][1] >= e}
    for k, v in s['cool'].items():
        if _num(v) and v > now and not (_num(skip.get(k)) and skip[k] >= v):
            skip[k] = v
    return skip


def _warm_dead_fresh(s, sid, now, cfg):
    """a12-110 golden3 (decision 7): the background check found `sid` dead (warm_state) and that verdict is younger than walk_fresh - the walk
    skips it (the rule warm_dead_skip; off = never)."""
    if warm_state(s, sid, now, cfg) != 'dead' or not S.active('warm_dead_skip', cfg):
        return False
    t = ((s.get('warm') or {}).get('fail') or {}).get(sid)
    return _num(t) and 0 <= now - t < cfg['walk_fresh']


def walk_pick(model, s, tid, now, cfg, skip, avoid, first=False, fresh_only=False, warm_first=False, late_hosts=None):
    """a12-72e FIX (the owner's golden rule, ~25 times: on a failure EVERY live server of the channel, no limit) -> (server id |
    None, fresh, untried): the next server of tunnel `tid`. The order is the product setting server_order: 'fastest' (default) = a
    server the background check found alive goes first (only on the golden-rule search, `first`), then the list order; 'list' =
    the list order after the active server, wrapping. A server that failed within `failed_memory` s is NOT taken while any other
    candidate is left (stage V: the module went back to the just failed s5/s6/s9 three times and never tried s10..s15); when every
    candidate has failed, the next round takes the longest failed first - only when `fresh_only` is false (decide: no other member
    answers; when one answers, a channel whose every server failed lets the pair move: the golden rule's «every server ONCE, then the
    other protocol»). untried = the candidates never failed left AFTER this one (the key/account check waits for 0).
    a12-98 (stand -96 o6: a lane's leave tried s18, s22, s20 - each rolled back after its 10-s handshake wait - before s21): warm_first =
    the background check's live servers go first also outside the golden-rule search (the owner's leave: decide_leave), like `first`
    does, without opening a failure episode."""
    t = _by_id(model.get('tunnels', []), tid)
    listed = ov_model.order_mode(model, 'wg', cfg['server_order']) == 'list'  # a12-81: the mode of the protocol, else the common setting
    after = t['active'] if t is not None and listed else None
    cands = ov_model.ranked(model, tid, {'now': now, 'blocked': skip, 'avoid_hosts': avoid, 'after': after})
    if not listed:  # a12-73: «самые быстрые» = the learned speed table, rebuilt after every attempt
        cands = rank_order(s, cands, cfg.get('loss_bad'))  # a12-112 loss: + the fresh WAN loss / rtt
    if t is not None and isinstance(t.get('hold_order'), list):  # a12-82: a held channel walks its countries in their order (home first)
        cands = by_country(model, cands, t['hold_order'])
    failed = _failed_recent(s, tid, now, cfg)
    # a12-82 W1 (stand 26.11: round 2 skipped s1-s5, round 3 left WireGuard 8 s after the carrier died with nine servers alive): in the
    # golden walk of a failure episode «tried» = failed in THIS episode; an earlier failure or block only puts the server last
    ep = first and _episode(s, tid) is not None
    tried = _walk_tried(s, tid, now, cfg) if ep else failed
    # a12-72e FIX Н7 (stage V: the background check called s5/s6 dead within 11 s, they worked): a server only the light background
    # probe found silent is NOT excluded from the walk (it never failed a real attempt) - it only goes after the other untried ones
    # a12-110 golden3 (coordinator decision 7, owner 23.11 «known-dead -> skip, unknown -> probe»): a background «dead» verdict younger than
    # walk_fresh is KNOWN dead - skipped by the walk (never «untried», never a later round while it is that fresh); an older one is unknown:
    # tried, after the other untried ones (H7). The rule warm_dead_skip switched off = never skipped
    known = [x for x in cands if _warm_dead_fresh(s, x, now, cfg)]
    cands = [x for x in cands if x not in known]
    old = [x for x in cands if x not in tried and (x in failed or (_num(s['blocked'].get(x)) and s['blocked'][x] > now))] if ep else []
    wdead = [x for x in cands if x not in tried and x not in old and warm_state(s, x, now, cfg) == 'dead']
    fresh = [x for x in cands if x not in tried and x not in wdead and x not in old] + wdead

    def old_t(x):
        return failed[x] if x in failed else (s['strikes'][x][1] if x in s['strikes'] else 0)
    fresh += sorted(old, key=lambda x: (old_t(x), cands.index(x)))  # never failed first, the recently failed last - never skipped
    ca = (s.get('cold_at') or {}).get(tid)
    if ca:  # a12-102: a server whose cold WAN attempt did not answer goes after the others (the oldest such attempt first) - no verdict
        fresh = sorted(fresh, key=lambda x: (ca.get(x, 0), fresh.index(x)))
    far = fresh
    if late_hosts:
        # a12-110 golden3 (decision 10, A-6): a server on the host the pair's OpenVPN member stands on now (dead there = dead here) goes after
        # every other candidate of the walk - taken only when nothing else is left
        hosts = {x['id']: x.get('host') for x in model.get('servers', [])}
        far = [x for x in fresh if hosts.get(x) not in late_hosts]
        fresh = far + [x for x in fresh if x not in far]
    pin = ov_model.pin_of(model, 'wg')  # a12-81: the server the owner pinned goes first while it is untried and not known silent
    if pin in fresh and pin not in wdead:
        return pin, first and cfg['warm'] == 'on' and warm_state(s, pin, now, cfg) == 'live', len(fresh) - 1
    if (first or warm_first) and cfg['warm'] == 'on' and not listed:
        for sid in _fresh_live(s, now, cfg):
            if sid in far and sid not in old:  # a12-82 W1: a background answer older than a real failure puts it first no more
                return sid, True, len(fresh) - 1
    if fresh:
        return fresh[0], False, len(fresh) - 1
    if cands and not fresh_only:
        return sorted(cands, key=lambda x: (tried[x], cands.index(x)))[0], False, 0
    return None, False, 0


def _by_id(items, i):
    for x in items:
        if x.get('id') == i:
            return x
    return None


def _cfg(cfg):
    """User settings over the defaults; a value of the wrong type or range falls back to the default (Nano F2-X2:
    budget_optional=0 or a non-number must never stop the controller; stage A: dead_wait never below 11 s - T2)."""
    out = dict(CFG)
    if isinstance(cfg, dict):
        for k, v in cfg.items():
            if k not in CFG or v is None:
                continue
            if k in LISTS:
                if isinstance(v, list) and v and all(_num(x) and x > 0 for x in v):
                    out[k] = v
            elif _num(CFG[k]):
                low = 1 if k in MIN1 else (CFG['dead_wait'] if k == 'dead_wait' else 0)
                if _num(v) and v >= low and (k != 'jitter' or v <= 50):
                    out[k] = v
            elif k == 'stops':
                if isinstance(v, dict):
                    out[k] = S.conf(v)
            elif isinstance(v, str):
                out[k] = v
    return out


def _probe(v):
    """-> (ok, rtt int ms | None, hs_age | None, txnorx bool, gen | None)"""
    if isinstance(v, dict):
        rtt = v.get('rtt')
        hs = v.get('hs_age')
        return (v.get('ok') is True, int(rtt + 0.5) if _num(rtt) and rtt >= 0 else None,
                hs if _num(hs) and hs >= 0 else None, v.get('txnorx') is True,
                v.get('gen') if _num(v.get('gen')) else None)
    return v is True, None, None, False, None


def probe_timeout(st, tid):
    """C-3: the probe timeout follows the measured RTT (3 x EWMA + 200 ms), whole seconds 1..3 (busybox ping -W)."""
    x = _st(st)['stats'].get(tid)
    if not x or x['rtt'] is None:
        return 1
    return min(S.val('probe_timeout_max'), max(1, (3 * int(x['rtt']) + 200 + 999) // 1000))


def loss(st, tid):
    """Background failure rate (C-3): percent of failed probes in the window, None without probes."""
    x = _st(st)['stats'].get(tid)
    if not x or not x['ring']:
        return None
    return x['ring'].count('0') * 100 // len(x['ring'])


def steady_keeps(ring, txnorx, cfg):
    """a12-107 (stand -106 29.11, again82 --bridge on: ABORT «not back on WG within 780 s» - the walked t1 answered for 13 min with a
    single lost probe about every minute, and every miss restarted ok_since, so bridge_confirm (60 s unbroken) / return_after never
    completed; the module's own ping lost single answers while the LAN pinged through the same tunnel without a loss): does the lost
    probe just written into `ring` keep the tunnel's answer window ok_since? Yes only for an ISOLATED miss: the rule steady_miss is on,
    the previous probe answered (two in a row = the window starts anew), the window of the last probes holds at most steady_miss misses
    (a really lossy server never gets its way back) and the miss is no «tx without rx» (dead at once). The death itself is the
    unchanged fails_needed rule; the misses stay in the ring (loss())"""
    n = cfg['steady_miss']
    if not _num(n) or n < 1 or not S.active('steady_miss', cfg) or txnorx:
        return False
    return not ring.endswith('00') and ring.count('0') <= int(n)


def _wcfg(cfg):
    """-> (fresh window s 120..900, check period s 60..fresh-60) of the background check (owner 23.11)."""
    fresh = min(900, max(120, cfg['warm_fresh']))
    return fresh, min(max(60, cfg['warm_every']), fresh - 60)


def warm_state(s, sid, now, cfg):
    """Background check verdict of a server: 'live' (answered within the window, no silence after) | 'dead' (silent within
    the window, no answer after) | None (never checked / stale: unchecked, tried with its own attempt)."""
    w = s.get('warm') or {}
    fresh = _wcfg(cfg)[0]
    ok, bad = (w.get('ok') or {}).get(sid), (w.get('fail') or {}).get(sid)
    ok_f = _num(ok) and 0 <= now - ok < fresh
    bad_f = _num(bad) and 0 <= now - bad < fresh
    if ok_f and (not bad_f or ok >= bad):
        return 'live'
    if bad_f:
        return 'dead'
    return None


def _fresh_live(s, now, cfg):
    """Servers the background check found alive within the window, the freshest first; a13-161: by the votes of the methods first (the freshest
    alone was right in 0.47 of the cases)."""
    w = s.get('warm') or {}
    ids = [k for k in (w.get('ok') or {}) if warm_state(s, k, now, cfg) == 'live']
    votes = bool(s.get('votes'))
    return sorted(ids, key=lambda k: (-vote_of(s, k) if votes else 0, -w['ok'][k], k))


def _skip(s, now, cfg=None):
    """Blocked or cooling servers -> {sid: until} for ov_model.select_server. Owner 23.11: a server the background check
    found dead within the window is known dead - skipped too (without a strike or a block)."""
    out = dict(s['blocked'])
    for k, v in s['cool'].items():
        if _num(v) and v > now and not (_num(out.get(k)) and out[k] >= v):
            out[k] = v
    if cfg is not None:
        fresh = _wcfg(cfg)[0]
        for k, v in ((s.get('warm') or {}).get('fail') or {}).items():
            if warm_state(s, k, now, cfg) == 'dead' and not (_num(out.get(k)) and out[k] >= v + fresh):
                out[k] = v + fresh
    return out


def _retry(s, now, cfg=None):
    until = [u for u in _skip(s, now, cfg).values() if _num(u) and u > now]
    return min(until) if until else None


def _cool(s, sid, now, cfg):
    """a12-73: the short skip of a server is the rule `cool` of ov_stops (switched off = no skip; the failure memory still orders)."""
    if S.active('cool', cfg):
        s['cool'][sid] = now + cfg['cool']


def _block_base(n, cfg):
    """a12-73: the n-th block of a failed server - the rule block_steps of ov_stops (switched off = 0: no block)."""
    return S.next_wait('block_steps', n, cfg, cfg['block_steps'])


def _backoff(cfg, n, now):
    # a12-73: the suspect-account pause is the rule account_pause of ov_stops (switched off = 0: no pause)
    base = S.next_wait('account_pause', int(n) + 1, cfg, cfg['account_backoff'])
    return now + (base * (100 + ov_health.jitter('account', n, now, cfg['jitter']))) // 100


def gate(s, a, now, cfg, facts, walk=False, later=False, model=None, tid=None):
    """Stage A account guards for a restart / server change (pair emergency too): -> (a | None, held | None).
    held = {'code', 'retry_at'}: the suspect-account pause (№5), the attempt storm guard and the session budget (№7).
    a12-72e Ф6 (owner's GOLDEN RULE, «no limits on a failure walk»): walk=True = an attempt of the FIRST walk through the
    failed pair carrier's channel - the suspect-account pause and the storm guard never hold it (they stopped the -72d walk
    after 3 silent servers with the LAN held by the kill switch); walk='lane' = a dead lane's walk - the suspect pause of the
    pair's check never holds it (the storm guard stays). The session budget always stays; a later round of a walk through a
    channel where nothing answers is paced by the guards as before (no storm when the account itself is broken).
    a12-73: the guards are ov_stops rules; walk (True | 'lane') = the attempt is on an UNTRIED server - every guard that could hold the
    walk is overridden then (the session budget too: the owner's rule «nothing stops the walk while an untried server is left»).
    held = {'code', 'retry_at', 'rule'}.
    a12-88: model = the suspect pause holds only a tunnel of the account the check is about (_check_scope; stand -86: the WireGuard
    key check paced the OpenVPN member too); without the model the old behaviour."""
    if a is None:
        return None, None
    # a12-73: the three account guards are rules of ov_stops (account_pause / storm / session_budget); ONE decision (ov_stops.may_try)
    # applies the golden rule: an attempt on an UNTRIED server (walk True, or 'lane' for a dead lane's untried one) is never held by
    # them (the override is logged once, VPN-OWN-165 rule=...), a switched-off rule never holds (VPN-OWN-166)
    ck = s['check']
    if ck is not None and model is not None and not _check_scope(model, ck, tid if tid is not None else a.get('tunnel')):
        ck = None  # a12-88: another account's check - not this attempt's pause
    att = [t for t in s['att'] if now - t < 60]
    f = facts if isinstance(facts, dict) else {}
    ctx = {'untried': bool(walk), 'now': now, 'ev': s['ev'],
           'suspect_until': ck['next'] if ck is not None and ck['suspect'] and _num(ck['next']) else None,
           'storm_until': min(att) + 60 if len(att) >= cfg['attempts_per_min'] else None,
           'session_over': a.get('do') == 'server' and _num(f.get('sessions'))
           and f['sessions'] + 1 > cfg['account_sessions'] - cfg['sessions_others'],
           'extra': {'tunnel': a.get('tunnel'), 'server': a.get('server')}}
    ok, rid, wait = S.may_try(ctx, cfg)
    if not ok:
        return None, {'code': C(S.rule(rid)['code']), 'retry_at': wait, 'rule': rid}
    if later and not walk:
        # a12-73: a later round (no member answers, no untried server in the attempt): at most one attempt per round_pause s; the kill
        # switch holds the LAN meanwhile (VPN-OWN-055 rule=round_pause). Never an untried server (walk) - the golden rule
        prev = [t for t in s['att'] if _num(t) and t <= now]
        until = max(prev) + cfg['round_pause'] if prev else None
        if until is not None and now < until and not S.decide('round_pause', {'wait': until, 'ev': s['ev']}, cfg)[0]:
            return None, {'code': C('OWN-ALL-DEAD'), 'retry_at': until, 'rule': 'round_pause'}
    return a, None


def _pair_lane_mates(model, pair):
    """a12-96 (Nano n95og2b): the members of every LANE channel that includes a pair tunnel, other than the pair's own members (in
    the model's order). Before variant B their executor read the episode of every channel mate (ov_ovpn.episode_of); now the ONE
    source is walk_ep and decide() hands them the pair's new episode itself. Review O1-04: never the ACTIVE member of its lane - that one
    carries and walks its OWN lane (decide_lanes, its own failure episode): a pair failure is not a new failure of that lane."""
    out = []
    for c in model.get('channels', []):
        mem = c.get('members') or []
        if c.get('role') == 'lane' and any(m in pair for m in mem):
            out += [m for m in mem if m not in pair and m not in out and m != c.get('active')]
    return out


COLD_KEEP = 120  # a12-102: s the WAN-up time is kept after its cold window (an attempt started inside it is still judged as cold)


def cold(st, now, cfg=None):
    """a12-102 (stand -101 c3, power cut: the stand WAN came up only at ~123 s; the walk right after it waited 10 s per server and called
    s6, s5, s7, s8, s9, s12, s14 silent - VPN-OWN-085 / 056 / 159 tried=8 - while the same s12 carried at ~484 s and t2 got its first
    handshake ~15 s after its asynchronous step): True while the WAN came up less than wan_cold s ago (decide: the WAN-down -> up turn,
    or the boot before the first WAN-up, ov_main.boot_cold). Inside the window ov_main runs every WireGuard server step / restart
    asynchronously (run_action) and a silence is never a verdict (after: action['cold'])."""
    c = _cfg(cfg)
    t = st.get('wan_up') if isinstance(st, dict) else None
    return c['wan_cold'] > 0 and _num(t) and 0 <= now - t < c['wan_cold']


def _cold_at(s, t0, cfg):
    """a12-102: an attempt started at t0 began before the WAN came up or within wan_cold s after it."""
    t = s.get('wan_up')
    return cfg['wan_cold'] > 0 and _num(t) and _num(t0) and t0 < t + cfg['wan_cold']


def _cold_pending(s, cfg):
    """a12-103 (Nano cold102): an asynchronous attempt that began inside the cold window (_cold_at) is still pending (its verdict, up to
    wan_cold_wait s, is still to come) - the WAN-up time must stay until it is judged."""
    pend = s.get('pending') if isinstance(s.get('pending'), dict) else {}
    return any(isinstance(p, list) and len(p) > 2 and _cold_at(s, p[2], cfg) for p in pend.values())


def _wg(model, tid):
    """a12-102: tunnel `tid` is a WireGuard tunnel of the model (never an OpenVPN member: its executor has its own waits)."""
    m = model if isinstance(model, dict) else {}
    return _by_id(m.get('tunnels') or [], tid) is not None and _by_id(
        [e for e in (m.get('openvpn') or []) if isinstance(e, dict)], tid) is None


def _forget_down(s, since):
    """a12-102: the WAN is back - the marks collected while it was down (since = the first WAN-down verdict) are no evidence against a
    server: strikes / blocks / silent seconds / the walk's failures made since then go, the short skips and the silent run too.
    -> the servers cleared (sorted)."""
    if not _num(since):
        return []
    out = set()
    for sid in list(s['strikes']):
        if s['strikes'][sid][1] >= since:
            s['strikes'].pop(sid)
            s['blocked'].pop(sid, None)
            s['prob'].pop(sid, None)
            out.add(sid)
    for sid in list(s['silent']):
        if s['silent'][sid][1] >= since:
            s['silent'].pop(sid)
            out.add(sid)
    for tid in list(s.get('failed_at') or {}):
        fa = s['failed_at'][tid]
        for sid in list(fa):
            if fa[sid] >= since:
                fa.pop(sid)
                out.add(sid)
        if not fa:
            s['failed_at'].pop(tid)
    if 'failed_at' in s and not s['failed_at']:
        s.pop('failed_at')
    s['cool'] = {}
    s['run'] = []
    return sorted(out)


# a12-111 probeguard (owner 01.12; design ovprobe DESIGN §2.3, §2.4, §3): the OpenVPN pre-auth probe in decide.
# facts['ovprobe'] {ipv4: {'alive', 'at', 'rtt_ms', 'proto', 'port'}} (missing = unknown), facts['ovprobe_on'], facts['ovprobe_cal'] {tid: 'ok' |
# 'bad'} (absent = not calibrated), facts['ovprobe_req'] (a fresh list each tick: decide APPENDS the hosts to probe next), facts['ovpn_try']
# {OpenVPN member: {host: {'ok': the executor may log in there now (its holds, the login gap / pace / pause - ov_ovpn.may_try), 'failed':
# the host's last failure (0 = never)}}} (ov_main.ovpn_try). A probe answer is NO attempt (the golden rule): only a real login is one.
OVP_BIG = 2147483647


def ovp_on(facts):
    return isinstance(facts, dict) and facts.get('ovprobe_on') is True and isinstance(facts.get('ovprobe'), dict)


def ovp_cal(facts, tid):
    """-> 'ok' | 'bad' | None (not calibrated: no host of the profile answered yet - a silence of the probe proves nothing)."""
    c = facts.get('ovprobe_cal') if isinstance(facts, dict) and isinstance(facts.get('ovprobe_cal'), dict) else {}
    return c.get(tid) if c.get(tid) in ('ok', 'bad') else None


def ovp_hosts(facts, tid):
    """The hosts of OpenVPN member `tid` the executor may walk -> {host: {'ok', 'failed'}} (facts ovpn_try)."""
    tr = facts.get('ovpn_try') if isinstance(facts, dict) and isinstance(facts.get('ovpn_try'), dict) else {}
    return tr[tid] if isinstance(tr.get(tid), dict) else {}


def ovp_live(facts, tid, now, since, window, avoid):
    """The host of OpenVPN member `tid` whose pre-auth probe answered alive within `window` s (and not before `since` when given), that the
    executor may log in to NOW (facts ovpn_try ok: its own hold, the account's login gap / pace / pause), that did not fail after that
    answer and that no other tunnel of ours stands on (`avoid`): the lowest rtt, then the address -> (host, probe record) | (None, None)."""
    if not ovp_on(facts) or ovp_cal(facts, tid) == 'bad':
        return None, None
    pr = facts['ovprobe']
    tr = ovp_hosts(facts, tid)
    best = None
    for h in sorted(tr):
        x, r = tr[h], pr.get(h)
        if not isinstance(x, dict) or x.get('ok') is not True or h in avoid or not isinstance(r, dict) or r.get('alive') is not True:
            continue
        at = r.get('at')
        if not _num(at) or at > now or now - at >= window or (_num(since) and at < since):
            continue
        fa = x.get('failed')
        if _num(fa) and fa != 0 and fa >= at:
            continue  # a real login failed there after the answer (a12-112 F3 for OpenVPN): the answer is void
        rtt = r['rtt_ms'] if _num(r.get('rtt_ms')) else OVP_BIG
        if best is None or rtt < best[0]:
            best = (rtt, h, r)
    return (best[1], best[2]) if best is not None else (None, None)


def ovp_req(facts, tid, now, every, avoid):
    """The all-dead probe round of OpenVPN member `tid`: every host of the executor whose last probe answer is missing or `every` s old is
    appended to facts['ovprobe_req'] (in place; the daemon probes them next tick, never a host more often than once per 60 s; a profile
    whose calibration failed is never probed). -> the hosts appended."""
    q = facts.get('ovprobe_req') if isinstance(facts, dict) else None
    if not ovp_on(facts) or not isinstance(q, list) or ovp_cal(facts, tid) == 'bad':
        return []
    out = []
    for h in sorted(ovp_hosts(facts, tid)):
        r = facts['ovprobe'].get(h)
        at = r.get('at') if isinstance(r, dict) else None
        if h in avoid or h in q or (_num(at) and 0 <= now - at < every):
            continue
        q.append(h)
        out.append(h)
    return out


def ovp_action(model, tid, host, rec, why):
    """A real login of OpenVPN member `tid` on the probed `host` (the executor: Tunnel.switch(want=...)); probe.server = the host's module id
    (h<N>), never the address in the journal; why = 'guard' (the outage guard) | 'test' (the all-dead probe round)."""
    sid = None
    for e in model.get('openvpn') or []:
        if isinstance(e, dict) and e.get('id') == tid:
            for x in e.get('servers') or []:
                if isinstance(x, dict) and x.get('host') == host and isinstance(x.get('id'), str):
                    sid = x['id']
                    break
    p = {'host': host, 'port': rec.get('port'), 'proto': rec.get('proto'), 'server': sid, 'rtt_ms': rec.get('rtt_ms'), 'at': rec.get('at')}
    return {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'tunnel': tid, 'server': None,
            'probe': {k: v for k, v in p.items() if v is not None}, why: True}


def online_now(model, st, probes, cfg):
    """a13-137 stage 5 (owner 13.12, «интернет всегда»): the bridge setting is off, online_strict is 0 (the default) and the golden rule
    is on - a member of the pair other than its carrier carries a FRESH site «yes» of the readiness map (its probe's stamp `ready` is a
    number, ov_online.stamp), or a bridge this rule started still runs -> True: this decision follows the BRIDGE rules (the carrier's
    death moves the LAN at once through that member, the carrier's own protocol is walked behind it, the way back by bridge_confirm /
    bridge_stable). A probe without the stamp (the pure shared cases) never counts: they keep the strict order. Lua twin: M.online_now."""
    c = _cfg(cfg)
    if c['bridge'] == 'on' or c['online_strict'] == 1 or c['server_first'] == 'off':
        return False
    br = st.get('bridge') if isinstance(st, dict) else None
    if isinstance(br, dict) and br.get('online') is True:
        return True
    pr = probes if isinstance(probes, dict) else {}
    for ch in (model.get('channels') or []) if isinstance(model, dict) else []:
        if not isinstance(ch, dict) or ch.get('role') != 'pair':
            continue
        for m in ch.get('members') or []:
            p = pr.get(m)
            if m != ch.get('active') and isinstance(p, dict) and _num(p.get('ready')):
                return True
    return False


def decide(model, st, probes, now, cfg=None, wan=None, facts=None):
    """The pair's decision (_decide) + walkfix R1 (_carry_held): a switch onto an OpenVPN member that holds no session of its account
    becomes the login that claims the session. a13-137 stage 5: online_now -> the bridge rules for this decision (the action carries
    'online': True when it starts such a bridge). -> (action, st2)"""
    on = online_now(model, st, probes, cfg)
    if on:
        cfg = dict(cfg if isinstance(cfg, dict) else {}, bridge='on')
    act, s = _decide(model, st, probes, now, cfg, wan, facts)
    if on and act.get('bridge') == 'start':
        act['online'] = True
        if act.get('code') == C('OWN-BRIDGE'):
            act['code'] = C('OWN-ONLINE-MOVE')  # a13-137 F11: the move onto a fresh «yes» with the bridge off has its own code (not 175)
    return _carry_held(model, act, s, probes, now, _cfg(cfg), facts), s


def _login_waits(model, c, m, s, probes, now, cfg, facts):
    """a13-156 (matrix 155 r0-01: 40 s without a page beside ten free servers and a live reserve): member `m` answers only the probe
    without a login ('held') and no login of it may start NOW (the account's gap / pause, its hosts' backoff, a guard) -> True: it is no
    target of the LAN yet. _carry_held turned the move there into «nothing this tick», every tick, and neither the carrier's own servers nor
    the reserve provider were asked meanwhile. A login in flight is no such wait (its job answers in seconds)."""
    p = probes.get(m) if isinstance(probes, dict) else None
    if not isinstance(p, dict) or p.get('held') is not True or m in s['pending']:
        return False
    a = _carry_held(model, {'do': 'switch', 'code': C('OWN-CHANNEL-SWITCH'), 'channel': c.get('id'), 'tunnel': m}, dict(s, ev=[]), probes, now,
                    cfg, facts)
    return a.get('do') == 'none'


def _carry_held(model, act, s, probes, now, cfg, facts):
    """a12-111 walkfix R1 (review A, BLOCKER with the bridge off): an OpenVPN member of the pair WITHOUT a session of its account (one
    session per account, a lane's carrier on another member of the same account holds it - ov_ovpn.session_plan) is alive by the probe
    without a login (ov_main.ovpn_probe marks it 'held'). The carrier died and decide moves the LAN there: a switch would be refused
    (no device, VPN-OWN-131) every 10 s and nobody asked for the session - the LAN stayed dark until the outage guard (bridge on) or for
    ever (bridge off). The owner's priority (the pair = the household's internet): the switch becomes a REAL login of that member at once,
    no penalty - on the host whose pre-auth probe answered (ovp_live: the executor's holds and the account's gap / pace / pause apply,
    facts ovpn_try), else the executor's next allowed host. ov_main.ovpn_action claims the pair's rank (RANK_PAIR < RANK_LANE): the lane
    gives its session back first (VPN-OWN-583 step=release) and waits; the next tick moves the LAN onto the live device. A login in flight
    is waited for; the account guards (gate) may hold it - then nothing this tick (never a refused switch). Lua twin: carry_held."""
    if not isinstance(act, dict) or act.get('do') != 'switch' or act.get('tier') == 'reserve':
        return act
    tid = act.get('tunnel')
    p = probes.get(tid) if isinstance(probes, dict) else None
    if not isinstance(p, dict) or p.get('held') is not True:
        return act
    f = facts if isinstance(facts, dict) else {}
    out = {k: v for k, v in act.items() if k not in ('from', 'from_primary', 'bridge', 'from_server')}
    out.update({'do': 'none', 'code': C('OWN-PLAN-NOOP'), 'tunnel': tid, 'why': 'ovpn_session'})
    if tid in s['pending']:
        return out  # its login is in flight: the job answers
    oh = f.get('ovpn_host') if isinstance(f.get('ovpn_host'), dict) else {}
    avoid = [oh[m] for m in sorted(oh) if m != tid and isinstance(oh.get(m), str)]
    # (cross B on A) the executor's word for a member without a session is 'carry' (ovpn_try: everything but the session limit - the
    # claim frees the session first); (cross A on B) only a FRESH answer picks the host: within two probe rounds
    tr = ovp_hosts(f, tid)
    t0 = dict(f['ovpn_try']) if isinstance(f.get('ovpn_try'), dict) else {}
    t0[tid] = {h: dict(x, ok=x.get('carry', x.get('ok')) is True) if isinstance(x, dict) else x for h, x in tr.items()}
    fc = dict(f, ovpn_try=t0)
    h, r = ovp_live(fc, tid, now, None, 2 * cfg['ovprobe_round'], avoid)
    if h is None and t0[tid] and not any(isinstance(x, dict) and x.get('ok') is True for x in t0[tid].values()):
        return out  # (Nano R1 F2) no host may take a login now (its own backoff / the account's gap): wait, the lane keeps its session
    a = ovp_action(model, tid, h, r, 'carry') if h is not None else \
        {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'tunnel': tid, 'server': None, 'carry': True}
    a, _held = gate(s, a, now, cfg, f, False, False, model)
    if a is None:
        return out
    out.pop('why')
    out.update(a)
    e = {'code': C('OWN-OVPN-ACCT-SESSIONS'), 'tunnel': tid, 'step': 'claim', 'channel': act.get('channel')}
    if h is not None:
        e['server'] = a['probe'].get('server') or ''
    s['ev'].append(e)
    return out


def _decide(model, st, probes, now, cfg=None, wan=None, facts=None):
    cfg = _cfg(cfg)
    s = _st(st)
    facts = facts if isinstance(facts, dict) else {}
    s['nopen'] = facts.get('no_penalty') is True
    probes = probes if isinstance(probes, dict) else {}
    chans = [c for c in model.get('channels', []) if c.get('role') == 'pair']
    act = {'do': 'none', 'code': C('OWN-PLAN-NOOP'), 'all_dead': False}
    if chans:
        act['channel'] = chans[0]['id']
    if facts.get('late') is True and not S.decide('late_tick', {'ev': s['ev']}, cfg)[0]:
        # stage A (№2, Mullvad SUSPEND_TIMEOUT): the tick came late - the counters are stale: reset, no verdict; the
        # asynchronous actions get their full time again
        s['fails'] = {}
        # a12-97 (Nano X5 on CRITIC-96-A): the «all dead» clock starts anew too (no VPN-OWN-059: no answer was seen) - since O1-05 a reset
        # without an answer kept dead_since, and the next all-dead handed the LAN to GL at once (all_dead=gl) without all_dead_gl_after
        s['dead_since'] = None
        for tid in s['pending']:
            s['pending'][tid][2] = now
            s['pending'][tid][3] = 0
        s.pop('held', None)
        s.pop('pas', None)  # walkfix R2: the passive clocks start anew too
        act['code'] = C('OWN-TICK-LATE')
        return act, s
    parsed = {}
    forced = {}  # a12-110: {tid: code key} of a failure signal of the daemon (a slow tunnel / a bad quality with its setting on)
    pasv = {}  # walkfix R2: {tid: s of failed active probes in a row} of the tunnels alive by the passive liveness only this tick
    capped = {}  # walkfix R2: {tid: s} of the tunnels whose passive liveness ran out (judged by the active probe: a failure)
    for tid in sorted(probes):
        ok, rtt, hs, txnorx, gen = _probe(probes[tid])
        if cfg['passive_max'] > 0 and wan is not False:
            # walkfix R2 (review A): the passive liveness is capped at passive_max s of continuous failed ACTIVE probes
            pv = isinstance(probes[tid], dict) and probes[tid].get('passive') is True
            pz = s.setdefault('pas', {})
            if ok and not pv:
                pz.pop(tid, None)
            elif ok or _num(pz.get(tid)):
                if not (_num(pz.get(tid)) and pz[tid] <= now):
                    pz[tid] = now  # (Nano R2 F2) from the first passive tick: a dead member's own failures never pre-charge it
                if ok:
                    pq = probes[tid] if isinstance(probes[tid], dict) else {}
                    if pq.get('nocap') or (_num(pq.get('ready')) and not isinstance(pq.get('ready'), bool)):
                        # a13-130 judge: data arrives (alive/traffic) - no cap (owner: traffic = alive); a13-137 R2-3 (Codex 6.3 re-review
                        # №3): a fresh ACTIVE site «yes» of the readiness map (ready = its age) is never capped either - ICMP closed, the
                        # sites open through it = alive
                        pz.pop(tid, None)
                    elif now - pz[tid] >= cfg['passive_max'] and not (pq.get('wait_sites') and
                                                                      _judge_wait(s, tid, now, _judge_ident(model, tid))):
                        ok = False
                        capped[tid] = int(now - pz[tid])
                    else:
                        pasv[tid] = int(now - pz[tid])
        if wan is not False and _spare_unconfirmed(model, s, probes, chans[0] if chans else None, tid, now, cfg['fails_needed'],
                                                    facts.get('ovpn_host')):
            ok = False
        fk = probes[tid].get('force') if isinstance(probes[tid], dict) else None
        if fk in FORCE_KEYS and ok:  # a12-110 golden3 H-2: a signal on a WORKING tunnel (never a failed probe: that is a miss as always)
            forced[tid] = fk
        parsed[tid] = (ok, rtt, hs, txnorx, gen)
        x = s['stats'].get(tid) or {'ring': '', 'rtt': None, 'ok_since': None}
        x['ring'] = (x['ring'] + ('1' if ok else '0'))[-int(cfg['window']):]
        if ok and rtt is not None:
            x['rtt'] = rtt if x['rtt'] is None else (7 * int(x['rtt']) + 3 * rtt + 5) // 10
        if ok and isinstance(probes[tid], dict) and probes[tid].get('held'):
            x['ok_since'] = None  # trio R11 (Codex): a member without a session of its account builds no answer window (a way back waits
            # for its real login, never the time it only answered the probe without a login)
        elif ok:
            x['ok_since'] = x['ok_since'] if x['ok_since'] is not None else now
        elif not steady_keeps(x['ring'], txnorx, cfg):  # a12-107: an isolated miss keeps the answer window (steady_miss)
            x['ok_since'] = None
        s['stats'][tid] = x
        wt = _by_id(model.get('tunnels', []), tid)
        if wt is not None and wt.get('kind', 'wg') == 'wg' and isinstance(wt.get('active'), str):
            # a13-153 (MT6000 night 24.12): the OWNER changed the server (his command runs in its own process) - «good» stayed the old one, and
            # when the sites failed later the page said «not checked» for two minutes. A server whose sites are confirmed now is the good one
            if ok and wan is not False and tid not in s['pending'] and s['good'].get(tid) not in (None, wt['active']) and _fresh_yes(probes[tid]):
                s['good'][tid] = wt['active']
    if 'pas' in s and not s['pas']:
        s.pop('pas')
    if wan is False or not s.get('unc'):
        s.pop('unc', None)
    resolved = []
    if wan is False:
        for tid in sorted(parsed):
            if parsed[tid][0]:
                s['fails'][tid] = 0
        for tid in sorted(s['pending']):  # Ф3: an asynchronous action during a WAN outage is judged by nobody
            resolved.append({'tunnel': tid, 'do': s['pending'][tid][0], 'server': s['pending'][tid][1], 'ok': None})
        s['pending'] = {}
        s.pop('held', None)
        s.pop('pas', None)  # walkfix R2: no WAN - nothing is judged, the passive clocks start anew
        s.pop('wsite', None)  # all-variants (Codex): the wait for the sites starts anew after the WAN, like the daemon's
        s.pop('wsgen', None)
        if resolved:
            act['resolved'] = resolved
        if _num(s.get('dark')) and not _num(s.get('dark_wd')):
            s['dark_wd'] = now  # a12-112 outage: the WAN-down time never counts as darkness of the LAN (the guard's clock stops)
        if cfg['wan_cold'] > 0 and s['wan'] != 'down':
            s['wan_dn'] = now  # a12-102: the first WAN-down verdict of this outage (the marks made since are forgotten when it is back)
        s['wan'] = 'down'
        act['code'] = C('OWN-WAN-DOWN')
        act['rule'] = 'wan_down_no_verdict'  # a12-73: the stop rule (ov_stops): no verdict, no walk without the WAN
        act['wan'] = False
        return act, s
    wan_back = s['wan'] == 'down'
    if wan_back:
        s['wan'] = 'up'
        s['fails'] = {}
        s['dead_since'] = None  # a12-97 (Nano X5): the WAN outage is no darkness of the servers - the GL hand-over clock starts anew
        if cfg['wan_cold'] > 0:  # a12-102: the cold WAN window starts; the marks made while the WAN was down go
            s['wan_up'] = now
            cleared = _forget_down(s, s.get('wan_dn'))
            s['ev'].append({'code': C('OWN-WAN-COLD'), 'seconds': cfg['wan_cold'], 'cleared': cleared})
    elif _num(s.get('wan_up')) and not 0 <= now - s['wan_up'] < cfg['wan_cold'] + COLD_KEEP and not (now >= s['wan_up'] and _cold_pending(s, cfg)):
        # a12-103 (Nano cold102 medium): never while an attempt started inside the window still waits for its verdict (wan_cold_wait > COLD_KEEP:
        # the verdict came after wan_up was dropped and the silence of a cold attempt struck the server)
        s.pop('wan_up')
        s.pop('cold_at', None)
    s.pop('wan_dn', None)
    if _num(s.get('dark_wd')):  # a12-112 outage: the WAN is up again - the dark clock goes on where it stopped
        if _num(s.get('dark')):
            s['dark'] = s['dark'] + max(0, now - s['dark_wd'])
        s.pop('dark_wd')
    cold_now = cold(s, now, cfg)
    # Ф3 (lesson A-5): an asynchronous action (pair reserve maintenance, a lane repair) is judged by the probes of the
    # following ticks: an answer = done, no answer within `pending_wait` = failed (a server change strikes the server).
    # Stage A: a probe of an older generation is ignored (№18); a server on probation needs `probation` answers in a
    # row (№16)
    done_now = []
    for tid in sorted(s['pending']):
        do, sid, t0, oks, g, chk = s['pending'][tid]
        pr = parsed.get(tid)
        if pr is not None and pr[4] is not None and pr[4] < g:
            pr = None
        need_ok = cfg['probation'] if do == 'server' and sid in s['strikes'] else 1
        if pr is not None:
            oks = oks + 1 if pr[0] else 0
        cold_try = do in ('server', 'restart') and _cold_at(s, t0, cfg) and _wg(model, tid)  # a12-102: started in the cold window
        if oks >= need_ok:
            ok = True
        elif oks == 0 and now - t0 >= (max(cfg['pending_wait'], cfg['wan_cold_wait']) if cold_try else cfg['pending_wait']) and not (
                isinstance(probes.get(tid), dict) and probes[tid].get('wait_sites') and _judge_wait(s, tid, now, _judge_ident(model, tid))
            and now - t0 < cfg['pending_wait'] + ov_judge.WAIT_MAX):  # trio R7: one bounded deferral per attempt, never renewed
            ok = False  # trio R6 (Codex): never while the new server's sites are still being checked (at most WAIT_MAX)
        else:
            s['pending'][tid][3] = oks
            continue
        del s['pending'][tid]
        s.get('held', {}).pop(tid, None)
        done_now.append(tid)
        # (no 'silent': the pending timeout itself is the dead threshold - ov_main sets pending_wait = dead_wait)
        a = _async_action(do, tid, sid, oks, chk)
        if cold_try:
            a['cold'] = True
        if not ok and pr is not None and _num(pr[2]) and pr[2] < HS_FRESH:
            a['hs_fresh'] = True  # a13-148 (Codex 148 r1 #3): the new server handshook - no traffic is no silence (no mute mark)
        s = after(s, a, ok, now, cfg, model)
        resolved.append({'tunnel': tid, 'do': do, 'server': sid, 'ok': ok})
    if resolved:
        act['resolved'] = resolved
    need = cfg['fails_needed']
    lo = _judge_hold(need)
    dead_now = []
    for k in [k for k in s.get('wsite') or {} if k not in probes]:  # trio 07.12 (dsflash F6): a tunnel without a probe has no wait
        s['wsite'].pop(k, None)
        (s.get('wsgen') or {}).pop(k, None)
    for tid in sorted(parsed):
        before = int(s['fails'].get(tid) or 0)
        s['fails'][tid] = 0 if parsed[tid][0] else before + 1
        if parsed[tid][3] and not parsed[tid][0]:  # stage A (R1): tx without rx >= 15 s = dead without more probes
            s['fails'][tid] = max(s['fails'][tid], need)
        pq = probes[tid] if isinstance(probes.get(tid), dict) else {}
        if parsed[tid][0] and not (pq.get('passive') and not pq.get('nocap')):
            # a real answer (a ping, a site, data arriving) ends the wait; trio 07.12 (Codex F02): a passive «ok» HELD by the wait does not
            (s.get('wsite') or {}).pop(tid, None)
            (s.get('wsgen') or {}).pop(tid, None)
        elif not parsed[tid][0] and before < lo <= s['fails'][tid] and pq.get('wait_sites') and \
                _judge_wait(s, tid, now, _judge_ident(model, tid)):
            s['fails'][tid] = min(s['fails'][tid], lo - 1)  # a13-130 judge: the 4 sites are being checked - the verdict waits
            before = min(before, lo - 1)
        if before < need <= s['fails'][tid]:
            dt = _by_id(model.get('tunnels', []), tid)
            # a12-72e FIX: the server the tunnel just died on is a failed one for the walk (stage V: s9 retried); a12-102: never inside the
            # cold WAN window (the silence began before / just after the WAN came up - the server is not tried by it)
            if dt is not None and not (cold_now and _wg(model, tid)):
                _mark_failed(s, tid, dt.get('active'), now)
                if parsed[tid][2] is None or parsed[tid][2] >= HS_FRESH:
                    # a13-148 (Codex 147 r1 #4 / 148 r2 #3): died without a fresh handshake = silent (tx-no-rx alone keeps its fast death
                    # verdict but is no silence while the handshake is fresh)
                    _mark_mute(s, tid, dt.get('active'), now)
            hs = parsed[tid][2]
            dead_now.append({'tunnel': tid, 'code': C('OWN-TX-NO-RX') if parsed[tid][3] else
                             (C('OWN-HANDSHAKE-NO-TRAFFIC') if hs is not None and hs < HS_FRESH else C('OWN-PROBE-FAIL'))})
            if tid in capped:
                dead_now[-1]['passive_s'] = capped[tid]  # walkfix R2: alive only by its passive liveness that long
    if dead_now:
        act['dead_now'] = dead_now
    for tid in sorted(parsed):
        if parsed[tid][0] and tid not in s['pending']:
            _memory_refuted(model, s, tid, now, cfg)
    # a12-91 (stand -90 lanes83 c9): a SUSPECT key/account check (VPN-OWN-095) whose own tunnel answers again BRIDGE_CONFIRM s without a
    # break is over (VPN-OWN-096): the key works. Before, only a successful server change / restart of that tunnel ended it - a tunnel
    # that came back by itself and took the channel by a member switch (VPN-OWN-034) left the check suspect for strike_forget (1 h): every
    # failure of the account's other tunnels went unpunished (cool 10 s) and paced by account_pause (a lane's walk: 2 servers per 5 min)
    ck = s['check']
    if ck is not None and ck['suspect'] and ck['tunnel'] not in s['pending'] and parsed.get(ck['tunnel'], (False,))[0]:
        x = s['stats'].get(ck['tunnel']) or {}
        if _num(x.get('ok_since')) and now - x['ok_since'] >= BRIDGE_CONFIRM:
            s['ev'].append({'code': C('OWN-ACCOUNT-OK'), 'tunnel': ck['tunnel']})
            s['check'] = None
    for tid in sorted(s.get('walk_ep') or {}):  # a12-82 W1: a tunnel up walk_fresh s without a break - its failure episode is over
        x = s['stats'].get(tid) or {}
        if _num(x.get('ok_since')) and now - x['ok_since'] >= cfg['walk_fresh'] and int(s['fails'].get(tid) or 0) == 0:
            s['walk_ep'].pop(tid)
    if 'walk_ep' in s and not s['walk_ep']:
        s.pop('walk_ep')
    if s.get('ttake'):
        # a13-145 (MT3000 20.12 matrix r1-01 reserve_dies_main_ok: s52 was taken on the test's answer at 454898, CARRIED the LAN ~110 s with
        # its sites, then died with the whole provider; its take still stood, so answer_void read that ordinary later failure as «the
        # attempt on an answer failed» and voided every new answer of s52 for its ~1800 s block - the test said 542 s52 every ~15 s for
        # 167 s, the reserve died meanwhile and the LAN stayed dark): a take is PROVEN once its server carried real traffic - the tunnel with
        # that server active answered TAKE_PROVEN s unbroken (no miss, nothing pending) with a fresh ACTIVE answer now (a handshake-only
        # server never gets one) - the take is dropped; a later failure of that server is an ordinary failure, its answers count again
        for tp_t in model.get('tunnels', []):
            tp_id, tp_sid = tp_t.get('id'), tp_t.get('active')
            tp_x = s['stats'].get(tp_id) or {}
            tp_k = s['ttake'].get(tp_sid) if isinstance(tp_sid, str) else None
            if _num(tp_k) and tp_id not in s['pending'] and int(s['fails'].get(tp_id) or 0) == 0 and parsed.get(tp_id, (False,))[0] \
                    and _num(tp_x.get('ok_since')) and tp_x['ok_since'] >= tp_k and now - tp_x['ok_since'] >= TAKE_PROVEN \
                    and _fresh_answer(probes, tp_id) and isinstance(probes.get(tp_id), dict) and _num(probes[tp_id].get('ready')):  # Codex 145 M1: a STAMPED site «yes»
                s['ttake'].pop(tp_sid)
        if not s['ttake']:
            s.pop('ttake')
    if s.get('ovdone'):
        # a12-110 seed590 (Fable stage 5, the stateful seed 590 on the -111 tree: G-OV): the walk-end latch of an OpenVPN member WITHOUT a
        # failure episode (a dead reserve: its latch key is 0) ends when the member answers - its next death is a new walk whose end must be
        # said again (with the -111 F7 latch «k == 0 and a latch -> never again» its later rounds read as repeats of one walk for ever)
        for tid in sorted(parsed):
            if parsed[tid][0] and tid not in s['pending'] and tid in s['ovdone'] and tid not in (s.get('walk_ep') or {}):
                s['ovdone'].pop(tid)
        if not s['ovdone']:
            s.pop('ovdone')
    # a12-96 (Fable OG2-06): the cap of an OpenVPN walk (ovpn_capped) counts from the carrier's LAST ANSWER inside its open episode, not
    # from the episode start: a member that kept working with rare losses (never walk_fresh s in a row) and dies later than the cap from
    # the old start still gets its strict walk. Only members with a cap fact; RAM only (positive evidence is never persisted, ov_persist)
    cp = facts.get('ovpn_cap') if isinstance(facts.get('ovpn_cap'), dict) else {}
    for tid in sorted(s.get('walk_ep') or {}):
        if tid in cp and parsed.get(tid, (False,))[0]:
            s.setdefault('ep_ans', {})[tid] = now
    if s.get('ep_ans'):
        s['ep_ans'] = {k: v for k, v in s['ep_ans'].items() if k in (s.get('walk_ep') or {})}
        if not s['ep_ans']:
            s.pop('ep_ans')
    # stage A (№16): the active server of a tunnel on probation is trusted again after `probation` answers in a row
    for tid in sorted(parsed):
        t = _by_id(model.get('tunnels', []), tid)
        sid = t['active'] if t else None
        if tid in done_now or tid in s['pending'] or sid not in s['prob']:
            continue
        if parsed[tid][0]:
            s['prob'][sid] -= 1
            if s['prob'][sid] <= 0:
                s['prob'].pop(sid)
                s['strikes'].pop(sid, None)
                s['ev'].append({'code': C('OWN-SERVER-TRUSTED'), 'server': sid})
        else:
            s['prob'][sid] = cfg['probation']
    if wan_back:
        act['code'] = C('OWN-WAN-BACK')
    if not chans:
        return act, s
    c = chans[0]
    # a12-112 outage (owner 30.11 ~18:55): the dark clock of the pair's LAN - since when its carrier (a bridge member too) gives no answer;
    # kept only while the guard is on (the bridge on, server_first on, outage_max > 0, the rule in force)
    guard_on = cfg['bridge'] == 'on' and cfg['server_first'] != 'off' and cfg['outage_max'] > 0 and S.active('outage_max', cfg)
    if not guard_on:
        s.pop('dark', None)
        s.pop('dark_wd', None)
    elif parsed.get(c['active']) is not None:
        if parsed[c['active']][0] and c['active'] not in pasv:  # walkfix R2: the passive liveness never stops the dark clock
            s.pop('dark', None)
        elif not _num(s.get('dark')):
            s['dark'] = now - pasv.get(c['active'], 0)  # walkfix R2: dark since the first failed active probe
    held = {}
    later = [False]  # a12-73: True once no member answers (a repair now is a walk of an untried server or a later round)
    hold_n = [0]  # a12-72e Ф6: how many times a guard held a repair in this decide (a held walk is a wait, not its end)
    picked = [None]  # a12-72e merge: (server | None, untried) of repair's last pick on the walk (a check / a failed one = not untried)

    def dead(tid):
        return int(s['fails'].get(tid) or 0) >= need

    def pick(tid, first=False, fresh_only=False):
        # never a host another member uses now (dead there - A-6; alive there - one key on two tunnels of one server
        # makes the server see one peer roaming between two endpoints: both break)
        # Nano F3 p2-X1: every OTHER tunnel's host (pair member or lane - one key on two endpoints of one server breaks both)
        avoid = walk_avoid(model, tid)
        ck = s['check']
        if ck is not None and not ck['suspect'] and not ck['tried'] and ck['tunnel'] == tid and s['good'].get(tid):
            # stage A (№5): the key/account/WAN check = the last server that gave a handshake on this tunnel
            sel = ov_model.select_server(model, tid, {'now': now, 'blocked': {}, 'avoid_hosts': avoid,
                                                      'target': s['good'][tid]})
            if sel.get('code') == C('OWN-SERVER-CHANGE'):
                return sel['to'], True, False, None
        skip = walk_skip(s, tid, now, first)  # a12-72e FIX Н7 + a12-82 W1 (see walk_skip)
        # owner 23.11: a server the background check found alive within the window goes first and is applied WITHOUT a probe (its
        # change is asynchronous); the unchecked ones follow in the walk order. a12-72e FIX: the just failed ones last (walk_pick).
        # a12-72e merge: walk_pick's failed_at is the ONE walk memory (Ф6's walk.tried is gone - its «every server once» is the same)
        to, fresh, untried = walk_pick(model, s, tid, now, cfg, skip, avoid, first, fresh_only, False, ovpn_hosts(tid))
        return to, False, fresh, untried

    ovnext = facts.get('ovpn_next') if isinstance(facts.get('ovpn_next'), dict) else None
    ovwait = facts.get('ovpn_wait') if isinstance(facts.get('ovpn_wait'), dict) else {}
    ovhost = facts.get('ovpn_host') if isinstance(facts.get('ovpn_host'), dict) else {}

    def ovpn_hosts(tid):
        """a12-110 golden3 (decision 10, A-6): the hosts the pair's OpenVPN members stand on now (facts ovpn_host, the executors' current
        hosts) - the WireGuard walk of `tid` takes a server there only when no other one is left."""
        return [ovhost[m] for m in c['members'] if m != tid and isinstance(ovhost.get(m), str)]

    def ovpn_wait(tid):
        """Fable a1279 M4: -> held {'code', 'retry_at', 'rule'} while the executor's untried hosts only wait for their time, else None."""
        w = ovwait.get(tid)
        if ovnext[tid] is True or not isinstance(w, list) or len(w) != 2 or not isinstance(w[0], str) or not _num(w[1]) or w[1] <= now:
            return None
        return {'code': w[0], 'retry_at': w[1], 'rule': OVPN_WAIT_RULE.get(w[0])}

    def ovpn_known(tid):
        return ovnext is not None and tid in ovnext and any(
            e.get('id') == tid and e.get('kind') == 'ovpn' for e in (model.get('openvpn') or []) if isinstance(e, dict))

    ovfresh = facts.get('ovpn_fresh') if isinstance(facts.get('ovpn_fresh'), dict) else {}
    # a12-110: {tid: False} = the executor has no host left that is untried in the member's episode (ov_main.ovpn_untried; unknown = True)
    ovun = facts.get('ovpn_untried') if isinstance(facts.get('ovpn_untried'), dict) else {}
    testing = False  # a12-110: the continuous test of the all-dead state (set below; read by ov_walk_over)

    def ovp_quiet(tid):
        """a12-111 probeguard (design §2.4, «непрерывное тестирование без расхода аккаунта»): every member of the pair is dead, the walk
        of OpenVPN member `tid`'s episode is over (every host tried: ovpn_untried False) and its probe is calibrated (a host of the profile
        answered: a silence then means a dead host, not a wrong key) - its later rounds are NOT blind logins: the probe rounds ask every host
        (ovp_req) and a real login goes only to the first host that answers (decide, after the WireGuard test). Uncalibrated / probe off /
        calibration failed = the old paced later rounds. Nano -111 R1 (golden rule): server_first 'off' = the old paced later rounds too -
        the probe rounds that replace them run only with server_first on (decide), and the OpenVPN member is never left without a try."""
        return (later[0] and cfg['server_first'] != 'off' and ovp_on(facts) and ovp_cal(facts, tid) == 'ok' and ovun.get(tid) is False
                and all(dead(m) for m in c['members']))

    def ovp_avoid(tid):
        """a12-111 probeguard: the hosts a real login of OpenVPN member `tid` never takes - the active server's host of every other tunnel
        (walk_avoid) and the host every other OpenVPN member stands on now (one account on two endpoints of one server breaks both)."""
        return walk_avoid(model, tid) + [ovhost[m] for m in sorted(ovhost) if m != tid and isinstance(ovhost.get(m), str)]

    def ov_epkey(tid):
        ep = (s.get('walk_ep') or {}).get(tid)
        return ep if _num(ep) else 0

    def ov_said(tid):
        """a12-110: the walk end of OpenVPN member `tid` in the continuous test - every host of its episode tried, the executor goes on in
        later rounds at the account's pace: VPN-OWN-159 why=tried, once per episode (the latch ovdone; the carrier's latch walk_done too)."""
        od = s.setdefault('ovdone', {})
        k = ov_epkey(tid)
        if od.get(tid) == k or (k == 0 and _num(od.get(tid))) or (tid == carrier and s.get('walk_done') == carrier):
            return
        # a12-111 F7 (golden A12, I-ONCE: a single host in both protocols): said in the tick whose decide opens the member's episode
        # only later (walk_ep not set yet) - the latch was 0 and the end was said again in the next tick; now it is `now`, the start
        # that episode gets in this tick
        od[tid] = k or now
        if tid == carrier:
            s['walk_done'] = carrier
        s['ev'].append({'code': C('OWN-WALK-DONE'), 'tunnel': tid, 'why': ov_end_why(facts, tid)})  # a12-111 probewalk: + probe_dead

    def ovpn_walking(tid):
        """a12-95 (stand -93 golden83): the OpenVPN executor's walk of this failure episode is not over - nothing starts now only
        because an UNTRIED host waits for its time (the login gap / pace / unclean pause, facts ovpn_wait + ovpn_fresh).
        F95G-01: never for the account pause (ovpn_auth_pause, VPN-OWN-111/113) - a refusal ends the walk of those hosts at once."""
        w = ovpn_wait(tid) if ovpn_known(tid) and ovfresh.get(tid) is True else None
        return w is not None and w['rule'] in PACE_RULES and not ovpn_capped(tid)

    def ovpn_capped(tid):
        """a12-95 (Fable A95-01): the safety cap of the walk's pacing wait - never longer than facts ovpn_cap[tid] s (the daemon: distinct
        IPs x (login gap + connect wait) x 2) after the start of the member's failure episode; then the walk is over (VPN-OWN-159
        why=cap) and the other protocol gets its turn - the darkness of «bridge off» is always bounded, whatever loop is not found yet."""
        cap = (facts.get('ovpn_cap') or {}).get(tid) if isinstance(facts.get('ovpn_cap'), dict) else None
        t0 = (s.get('walk_ep') or {}).get(tid)
        ans = (s.get('ep_ans') or {}).get(tid)  # a12-96 (Fable OG2-06): from the carrier's last answer inside the episode
        if _num(t0) and _num(ans) and ans > t0:
            t0 = ans
        return _num(cap) and cap > 0 and _num(t0) and now - t0 >= cap

    def ovn(tid):
        """a12-96 (review O1-02): the executor has a host to try now AND the walk is within its cap (counted from the carrier's last
        answer) - the cap bounds EVERY kind of OpenVPN walk (a host the executor offers again and again too), then VPN-OWN-159 why=cap."""
        return ovnext is not None and ovnext.get(tid) is True and not ovpn_capped(tid)

    def ovn_late(tid):
        """a12-97 (critic CRITIC-96-A A-01): the cap ended THIS round of the OpenVPN walk (VPN-OWN-159 why=cap, said once), yet the executor
        has a host to try now - a LATER round. Before, the cap stopped every later host change while the episode stayed open (a member
        whose process ran without traffic never changed its host again: the LAN stayed dark with every other server dead). Now a later
        round goes through the gate like any round after the walk (walk=False: round_pause, the storm guard, the account guards; the
        executor's own login gap / pace / account pause keep ovpn_next false meanwhile) - after the other protocol's untried servers."""
        return ovnext is not None and ovnext.get(tid) is True and ovpn_capped(tid)

    def ov_walk_over():
        """a12-95 (owner 27.11, the no-stall rule): the OpenVPN carrier's walk of this episode is over - no host may start now and none
        untried only waits for its pacing (every distinct IP tried, or the rest held by the account pause / their own holds): said once,
        VPN-OWN-159 why=<the code that holds the rest | tried>; the other protocol gets its turn. Only with the daemon's fact ovpn_fresh."""
        if not ovpn_known(carrier) or 'ovpn_fresh' not in facts or carrier in s['pending']:
            return
        if ovpn_walking(carrier) or (ovn(carrier) and not (testing and ovun.get(carrier) is False)):
            if s.get('walk_done') == carrier:
                s.pop('walk_done')  # a walk is (again) in progress
            return
        if (s.get('ovdone') or {}).get(carrier) == ov_epkey(carrier):  # a12-110: said already in this episode (ov_said)
            s['walk_done'] = carrier
            return
        if s.get('walk_done') != carrier:
            # a12-112: with every host of the episode tried (ovpn_untried False) a waiting host is a LATER round's - why=tried, not its wait
            w = ovpn_wait(carrier) if ovun.get(carrier) is not False else None
            s['walk_done'] = carrier
            # a12-111 F7 (I-ONCE, stateful seeds 8 / 101 / 222 / 283 / 1148 / 1271 / 1508): the member's latch too - when the pair then
            # moves to WireGuard, ov_said of the (now dead other) member v1 said VPN-OWN-159 a second time in the same episode
            s.setdefault('ovdone', {})[carrier] = ov_epkey(carrier)
            s['ev'].append({'code': C('OWN-WALK-DONE'), 'tunnel': carrier,
                            'why': 'cap' if ovpn_capped(carrier) and (w is not None or ovnext.get(carrier) is True)
                            else w['code'] if w else ov_end_why(facts, carrier)})  # a12-111 probewalk: + probe_dead

    def bridge_ended(bf):
        """The bridge from the walked member `bf` ends: nothing untried is left in its channel - the live member stays the carrier.
        a12-95 (lab ovgolden-e): bridge_end = the member carries as itself from here on (new_failure).
        a12-110 K110-1 (stateful test SF-1 seed 22, nightly seed 67): VPN-OWN-159 bridge=end is said for EVERY walked member - before, an
        OpenVPN member ended its bridge with no journal line («if not ovpn_known(bf)»: its executor walks its own hosts, the WireGuard
        count tried= means nothing there), while the code text of 175 promises «VPN-OWN-159 bridge=end»; the 203 transition stayed open
        and closed minutes later as a bogus bridge-back (seconds=806 tried=6, no 034 bridge=back). An OpenVPN member names why its walk
        ended instead of tried= (like ov_walk_over: cap | the code that holds the rest | tried)."""
        s.pop('bridge')
        s['bridge_end'] = now
        e = {'code': C('OWN-WALK-DONE'), 'tunnel': bf, 'bridge': 'end'}
        if ovpn_known(bf):
            w = ovpn_wait(bf) if ovun.get(bf) is not False else None  # a12-112: a later round's wait is no reason (see ov_walk_over)
            e['why'] = 'cap' if ovpn_capped(bf) and (w is not None or ovnext.get(bf) is True) else w['code'] if w else ov_end_why(facts, bf)
            s.setdefault('ovdone', {})[bf] = ov_epkey(bf)  # a12-112: the walk end of this episode is said (no plain 159 after it)
        else:
            e['tried'] = len(_walk_tried(s, bf, now, cfg))
        s['ev'].append(e)

    def new_failure(tid):
        """a12-95 (Fable OG2-01): the death of carrier `tid` is a NEW failure of the pair - it is not the bridge of a walk (bridge.from is
        another member) and it carried the LAN walk_fresh s since the last switch (the same «recovered» rule that closes an episode)."""
        br0 = s.get('bridge')
        if isinstance(br0, dict) and br0.get('from') in others:
            return False
        # lab ovgolden-e: a bridge whose walk just ended carried as the BRIDGE - its own carrying counts from the end of the bridge
        since = max(x for x in (s['last_switch'], s.get('bridge_end'), -1e18) if _num(x))
        return now - since >= cfg['walk_fresh']

    def ov_hold(tid, bridge=None):
        """a12-95: the walk of OpenVPN member `tid` only waits for its pacing - the decide's answer names the wait (the kill switch holds)."""
        w = ovpn_wait(tid)
        act.update({'code': w['code'], 'tunnel': tid, 'retry_at': w['retry_at'], 'rule': w.get('rule')})
        if bridge:
            act['bridge'] = bridge
        return act, s

    def repair(tid, first=False, fresh_only=False, walk=False):
        """first = the golden-rule search inside the carrier's channel: servers only (a restart of the server that just
        failed is not a search; the old restart-first order stays for the other paths). a12-72e FIX: fresh_only = only a server
        not failed within failed_memory (another member answers: no second round, the pair may move). a12-72e Ф6 + merge: walk =
        the carrier's own walk (first_step) - an attempt on a server NOT failed within failed_memory (the first pass of the walk)
        is never held by the suspect pause / the storm guard; the second round (a failed server again) and the key/account check
        are paced by the guards as before (no storm when the account itself is broken)."""
        if tid in s['pending']:  # Ф3: its asynchronous action is still being judged
            return None
        last = s['restarts'].get(tid)
        ck = s['check']
        t = _by_id(model.get('tunnels', []), tid)
        if ovpn_known(tid):
            # the executor rotates host -> port -> protocol by its own holds (ov_ovprof.pick); a restart and a server
            # change are the same job there: a candidate = go on, none = nothing to try (never the restart_every pause)
            x = {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'tunnel': tid, 'server': None}
            if ovp_quiet(tid):
                a, h = None, None  # a12-111 probeguard: no blind later round - the probe rounds name the host (ovp_quiet)
            elif ovn(tid):
                a, h = gate(s, x, now, cfg, facts, walk, later[0], model)  # the executor's own walk
            elif not first and ovn_late(tid):
                # a12-97 A-01: a later round after the cap - paced by the guards (never the priority search of first_step / the bridge)
                a, h = gate(s, x, now, cfg, facts, False, later[0], model)
            else:
                a, h = None, ovpn_wait(tid)  # the executor's wait
        elif ck is not None and not ck['suspect'] and not ck['tried'] and ck['tunnel'] == tid and t is not None and \
                s['good'].get(tid) == t['active'] and not _gone(model, facts, tid):
            # stage A (№5): the last good server is this tunnel's own server - the check is a restart of its peer
            picked[0] = (None, False)
            a, h = gate(s, {'do': 'restart', 'code': C('OWN-TUNNEL-RESTART'), 'tunnel': tid, 'check': True}, now, cfg,
                        facts, False, later[0], model)  # a12-72e merge: the check opens only after the whole walk - the guards pace it
        elif not first and cfg['restart'] == 'on' and (last is None or now - last >= cfg['restart_every']) and not _gone(model, facts, tid):
            # a12-110 golden3 N2 (stage-2 harness C05/C07: the owner removed the server the dead tunnel stood on - the restart handshook with
            # it again, VPN-OWN-065): a tunnel on a server the owner removed / switched off is never restarted there; its walk takes another
            a, h = gate(s, {'do': 'restart', 'code': C('OWN-TUNNEL-RESTART'), 'tunnel': tid}, now, cfg, facts, False, later[0], model)
        else:
            to, is_check, fresh, untried = pick(tid, first, fresh_only)
            a = {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'tunnel': tid, 'server': to} if to else None
            if a is not None and is_check:
                a['check'] = True
            if a is not None and untried is not None:
                a['untried'] = untried  # a12-72e FIX: no key/account check while a never failed server is left (after())
            if a is not None and fresh:
                a['fresh'] = True  # applied without a probe (asynchronous): the background check answered within the window
            untried_pick = a is not None and not is_check and to not in _walk_tried(s, tid, now, cfg)  # a12-82 W1
            picked[0] = (to, untried_pick)
            a, h = gate(s, a, now, cfg, facts, walk and untried_pick, later[0], model)
        if h:
            if held.get('rule') not in EXEC_WAIT:  # a12-82: the carrier's executor waiting for the account's timing stays the reason
                held.update(h)
            hold_n[0] += 1
        return a

    def launch(a):
        """Nano a85135b3 X3 / f1ad1e80 X2: the check is «tried» only when its action really leaves decide (after every
        guard, the budget of an optional action included)."""
        if a.get('check') and s['check'] is not None:
            s['check']['tried'] = True
        act.update(a)

    def recover_live(tid):  # a13-155: shared with the lanes
        return _recover_live(model, s, tid, now, cfg)

    def budget(tid):
        """None when an optional action on tunnel `tid` may run now, otherwise the monotonic time it may (Ф3: per tunnel).
        a12-73: the rule budget_optional of ov_stops (switched off = never holds)."""
        wait = budget_of(s, tid, now, cfg, cfg['budget_optional'])
        if wait is not None and S.decide('budget_optional', {'wait': wait, 'ev': s['ev'], 'extra': {'tunnel': tid}}, cfg)[0]:
            return None
        return wait

    def budget_ret(tid):
        """-73 indep (STOPS-73 §6.3): the return to the primary `tid` has its OWN budget (the rule budget_return, its own key
        'return:<tid>' in s['opt']): the repairs of a dead spare never starve it; at most budget_return returns per budget_window."""
        wait = budget_of(s, RET_KEY + tid, now, cfg, cfg['budget_return'])
        if wait is not None and S.decide('budget_return', {'wait': wait, 'ev': s['ev'], 'extra': {'tunnel': tid}}, cfg)[0]:
            return None
        return wait

    def cost(tid):
        t = _by_id(model['tunnels'], tid)
        v = t.get('cost') if t else None
        return v if _num(v) else 0

    def switch_ok(m):  # Nano F2-X3: a switch that just failed is not repeated before `hold` (repair goes on instead)
        u = s['switch_fail'].get(m)
        if _num(u) and u > now and S.active('switch_hold', cfg):  # a12-73: the rule switch_hold
            return False
        return not _login_waits(model, c, m, s, probes, now, cfg, facts)

    carrier = c['active']

    def walk_end():
        """a12-72e Ф6 VPN-OWN-159 (once per walk): no server of the carrier's channel is untried any more (tried = the servers of
        the channel failed within failed_memory, the one the carrier died on included). Not for an OpenVPN carrier (its executor
        walks its own hosts)."""
        if s.get('walk_done') == carrier or ovpn_known(carrier):
            return
        tried = _walk_tried(s, carrier, now, cfg)  # a12-82 W1: the servers tried in THIS walk
        if tried:
            s['walk_done'] = carrier
            s['ev'].append({'code': C('OWN-WALK-DONE'), 'tunnel': carrier, 'tried': len(tried)})

    def first_step(fresh_only=False, rounds=True):
        """The golden rule: True = decide's answer is already in `act` (a server change of the carrier's channel, or the
        wait for the attempt in flight); False = nothing left to try / the optional cap expired: the pair may move.
        a12-72e FIX: fresh_only (another member answers now) = every server of the channel ONCE - when all of them failed within
        failed_memory the pair moves instead of a second round.
        a12-110 (mutation test -110, the golden rule): rounds=False = a dead other member still has an UNTRIED server / host - the
        WireGuard carrier's walk ends here (VPN-OWN-159) and no LATER round (a failed server again, the key check) starts now."""
        if cfg['server_first'] == 'off':
            return False
        t0 = s['cdead'].get(carrier)
        t0 = now if t0 is None or t0 > now else t0
        s['cdead'] = {carrier: t0}
        if s.get('walk_done') not in (None, carrier):
            s.pop('walk_done')
        if cfg['first_total'] > 0 and now - t0 >= cfg['first_total']:
            # a12-73: the cap is the rule first_total - never while an untried server of the channel is left (the golden rule)
            tp = pick(carrier, True, True)
            if not S.decide('first_total', {'untried': tp[0] is not None and not tp[1], 'ev': s['ev'],
                                            'extra': {'tunnel': carrier}}, cfg)[0]:
                return False
        if carrier in s['pending']:
            return True  # an attempt is running; its own limit ends it (pending_wait / the executor's connect wait)
        if (not rounds or fresh_only) and ovpn_known(carrier) and ovun.get(carrier) is False:  # a12-112 C1: + fresh_only (a member answers)
            # a12-112 F4 (Fable stage 4, the mirror of GR-110; frequent with the 180-s hold of ovpn_fail_hold): every host of the OpenVPN
            # carrier's episode was tried - what its executor offers now is a LATER round: never before the dead other member's untried
            # servers / the test (the walk end is said by ov_walk_over)
            return False
        if not rounds and not ovpn_known(carrier):
            to, is_check, _fresh, _untried = pick(carrier, True, fresh_only)
            if to is None or is_check or to in _walk_tried(s, carrier, now, cfg):
                walk_end()  # every server of the carrier's channel tried: the other protocol's untried ones / the test go first
                return False
        held_before = hold_n[0]
        picked[0] = None
        a = repair(carrier, True, fresh_only, True)
        pk = picked[0]
        if (a is None and hold_n[0] == held_before) or (pk is not None and not pk[1]):
            # a12-72e Ф6: every server of the channel was tried (nothing untried is left: the next is a failed one again / the key
            # check / none at all) - now, and only now, the other protocol. A guard holding an UNTRIED server (the session budget)
            # is a wait, not the end of the walk
            walk_end()
        elif pk is not None:
            s.pop('walk_done', None)  # an untried server: a walk is (again) in progress
        if a is None:
            return False
        launch(a)
        return True

    primary = c.get('primary') if c.get('primary') in c['members'] else c['members'][0]
    others = [m for m in c['members'] if m != carrier]
    # owner 23.11 (HELDRES-71 for the own VPN): the owner's choice of the member (facts['manual'] {channel: member}, from
    # ov_main's manual.json) holds the CHANNEL: no return to the primary on its own. A server of the held channel is
    # still searched like in any channel; the pair leaves it only when none is left (the emergency path below)
    owner_held = isinstance(facts.get('manual'), dict) and facts['manual'].get(c['id']) == carrier
    ret = s['ret']
    for m in c['members']:
        # a12-111 probewalk: an OpenVPN member that missed an answer (dead or about to be) asks the probe for the next untried hosts of its walk
        if ovpn_known(m) and int(s['fails'].get(m) or 0) >= 1:
            ov_probe_req(facts, m)
    # a12-112 outage (owner 30.11: the hold of a failed OpenVPN host is 180 s - a dead OpenVPN member that is not the carrier gets its LATER
    # rounds every few minutes now, as the reserve's maintenance or the walk of the dead pair): once every host of its episode was tried
    # (the fact ovpn_untried False) its walk end VPN-OWN-159 why=tried is said once per episode, so the later rounds never read as a
    # repeat inside the walk (the golden rule G5: every IP once per walk). Never in the tick its episode began (the fact was read against
    # the OLD episode), never for the walked member of a live bridge (bridge_ended says its 159 bridge=end)
    for m in others:
        if ovpn_known(m) and dead(m) and ovun.get(m) is False and ov_epkey(m) < now and m != (s.get('bridge') or {}).get('from'):
            if s.get('walk_done') == m:  # its walk end was said while it carried (ov_walk_over, the tick of the move): latched, not again
                s.setdefault('ovdone', {})[m] = ov_epkey(m)
            else:
                ov_said(m)
    if not dead(carrier):
        # a12-96 (review O1-05): «recovered» only on a REAL answer of the carrier - a boot, the WAN back or a late tick reset the failure
        # counters (fails < fails_needed without any answer = not known yet): no false VPN-OWN-059, dead_since / cdead / walk_done kept
        if parsed.get(carrier, (False,))[0] and carrier not in s['pending']:
            s['cdead'] = {}
            s.pop('walk_done', None)  # the carrier answers: the walk of its failure is over
            if s['dead_since'] is not None:
                act['code'] = C('OWN-RECOVERED')
                s['dead_since'] = None
        if carrier == primary and ret['back'] is not None and now - ret['back'] >= cfg['return_reset']:
            ret['after'], ret['back'] = None, None
        if carrier in forced and carrier not in s['pending']:
            # a12-110 golden3 H-2: a slow / bad-quality signal on the working carrier = its normal server change by the golden rule (see
            # FORCE_KEYS); nothing to change to / held by a guard = the carrier stays (no verdict, no bridge, no all-dead)
            # a13-153 (Astra 24.12): ... unless another protocol answers NOW: with no other WireGuard server left, or on an OpenVPN carrier (its
            # hosts take logins and pauses), the LAN stayed on the lossy tunnel beside a live one for as long as the loss went on
            ovc = ovpn_known(carrier)
            spent = (probes.get(carrier) or {}).get('spent') is True  # a13-158: the hourly limit of server changes is used up: only a live member / the reserve
            to = None if ovc or spent else signal_target(model, s, carrier, now, cfg)
            a = None
            if to is not None:
                a, _h = gate(s, {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'tunnel': carrier, 'server': to, 'signal': forced[carrier]},
                             now, cfg, facts, False, False, model)
            if to is None or a is not None:
                def fine(x):
                    return (parsed.get(x, (False,))[0] and not dead(x) and switch_ok(x) and not _held_out(c, x) and not _gone(model, facts, x)
                            and _fresh_answer(probes, x))
                m = None if ovc or spent else leave_by(c, s, cfg, now, carrier, primary, others, owner_held, forced[carrier], fine)
                if m is not None:
                    lv = _by_id(model.get('tunnels', []), carrier).get('active') or ''
                    act.update({'do': 'switch', 'code': C('OWN-BRIDGE'), 'tunnel': m, 'from': carrier, 'from_primary': carrier == primary,
                                'bridge': 'start', 'from_server': lv, 'leave': lv})
                    if owner_held:
                        act['owner_from'] = True
                    return act, s
                if a is not None and facts.get('reserve_live') is True and forced[carrier] == 'OWN-QUALITY-FAIL' and s.get('bridge') is None and any(
                        _num(t) and 0 <= now - t <= LOSS_MUTE for t in ((s.get('mute') or {}).get(carrier) or {}).values()):
                    # a13-154: the owner's rule of 20.12 / 22.12 (the reserve provider after ONE silent server) under loss too: each further silent
                    # server was 10-15 s of darkness in front of the LAN beside a live reserve
                    act['lossy'] = carrier
                    return act, s
                if a is not None:
                    _mark_failed(s, carrier, _by_id(model.get('tunnels', []), carrier).get('active'), now)
                    launch(a)
                    return act, s
                if forced[carrier] == 'OWN-QUALITY-FAIL' and s.get('bridge') is None and (
                        s['last_switch'] is None or now - s['last_switch'] >= cfg['hold'] or not S.active('switch_hold', cfg)):
                    m = next((x for x in others if x not in s['pending'] and fine(x)), None)
                    if m is not None:
                        if carrier in s['stats']:
                            s['stats'][carrier]['ok_since'] = None  # a13-158 (Codex): the answers before the loss are no reason to go back
                        act.update({'do': 'switch', 'code': C('OWN-CHANNEL-SWITCH'), 'tunnel': m, 'from': carrier,
                                    'from_primary': carrier == primary, 'signal': forced[carrier]})
                        return act, s
                    if to is None:
                        act['lossy'] = carrier  # a13-154: nothing in the main provider - the provider level decides in this very tick
                        return act, s
            elif forced[carrier] == 'OWN-QUALITY-FAIL' and s.get('bridge') is None and facts.get('reserve_live') is True:
                act['lossy'] = carrier  # a13-156: a guard (sessions / storm / pause) holds the change - the live reserve needs no login
                return act, s
        # owner 25.11 (the bridge): the carrier is the live member of the other protocol while the walked channel (bridge['from'])
        # is searched; a live server there = back to it at once (the golden rule's carrier); nothing untried left there = the bridge
        # ends and this member stays the carrier (VPN-OWN-159 of the walked channel), the return policy applies from then on
        br = s.get('bridge')
        if br is not None and (br['from'] not in others or owner_held):  # a13-150 (Codex r4 A1): the owner chose the carrier - no way back by the bridge
            s.pop('bridge')
            br = None
        if br is not None:
            bf = br['from']
            bx = s['stats'].get(bf) or {}
            # a12-82 L2: a flapping server is left behind the bridge (a normal server change of the walked channel), never returned to
            bt = _by_id(model.get('tunnels', []), bf)
            leaving = br.get('flap') is not None and bt is not None and bt.get('active') == br['flap']
            # Nano a1279pm X2: an answered attempt alone is no proof either (an async change is judged by ONE probe answer, which can
            # be the old handshake) - always bridge_confirm s of unbroken answers after the bridge started
            proof = _num(bx.get('ok_since')) and bx['ok_since'] >= br['since'] and now - bx['ok_since'] >= cfg['bridge_confirm']
            # a12-84 F83-05 (Fable -83: one lost probe per 200 s kept the LAN on the bridge for hours - never 300 s without a break, never
            # dead either): the spent budget's calm window bridge_stable counts «not dead» by the carrier's own loss rule (fails_needed
            # misses in a row = dead; a single miss does not start it again); the last bridge_confirm s are unbroken answers as always
            if dead(bf):
                br.pop('up', None)
            elif not _num(br.get('up')) or br['up'] < br['since']:
                br['up'] = now
            if br.get('stable'):
                proof = bool(proof) and _num(br.get('up')) and now - br['up'] >= cfg['bridge_stable']
            # a12-82 (Fable -81 R6): the way back inside the bridge episode is the continuation of THAT failure's handling - the return
            # policy (return_primary / return_after / budget_return) is not asked, but switch_hold is: never sooner than `hold` s after
            # the last move (and never a repeat of a failed one, switch_ok); a12-82: never back to a member outside the held country
            calm = s['last_switch'] is None or now - s['last_switch'] >= cfg['hold'] or not S.active('switch_hold', cfg)
            # a12-89: never back onto a server the owner took away (decide_leave changes it behind the bridge first)
            if not leaving and parsed.get(bf, (False,))[0] and not dead(bf) and switch_ok(bf) and proof and calm and not _held_out(c, bf) \
                    and not _gone(model, facts, bf) and _fresh_answer(probes, bf):  # trio R8: a fresh answer for every LAN move
                # M7: the mark leaves in after() when this switch succeeded (a failed one: the bridge goes on, tried again after `hold`)
                act.update({'do': 'switch', 'code': C('OWN-CHANNEL-SWITCH'), 'tunnel': bf, 'from': carrier, 'bridge': 'back'})
                return act, s
            if bf in s['pending']:
                return act, s  # Nano a79 X1: an attempt of the walked channel is being judged - the bridge stays (like first_step)
            if (dead(bf) or leaving) and ovpn_known(bf) and ovun.get(bf) is False:
                # a12-112 C1 (critic CRITIC-110-OUTAGE C1: with the 180-s hold and the 120-s login gap a host of the walked OpenVPN member is
                # free again before its walk is over - its login-gap wait read as «the walk is still open» and a LATER round ran behind the
                # bridge for ever, no 159): every host of its episode tried -> the bridge ends (VPN-OWN-159 bridge=end why=tried); its later
                # rounds are the reserve's maintenance from here on
                bridge_ended(bf)
            elif dead(bf) or leaving:
                held_before = hold_n[0]
                picked[0] = None
                a = repair(bf, True, False, True)
                pk = picked[0]
                if (a is None and hold_n[0] == held_before) or (pk is not None and not pk[1]):
                    bridge_ended(bf)  # the member carries as itself from here on; VPN-OWN-159 bridge=end (a12-110 K110-1: also OpenVPN)
                elif a is not None:
                    launch(a)
                    act['bridge'] = 'walk'
                    return act, s
                elif held:
                    act.update({'code': held['code'], 'tunnel': bf, 'retry_at': held['retry_at'], 'rule': held.get('rule'),
                                'bridge': 'walk'})
                    return act, s
            else:
                return act, s  # the walked member is neither dead nor answering yet: wait for its verdict (no return policy meanwhile)
        for m in others:
            if dead(m):
                rx = None if ovpn_known(m) else recover_live(m)  # a13-148 (Codex 147 r1 #5): a blocked server answered again
                if rx is not None:
                    a, _h = gate(s, {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'tunnel': m, 'server': rx, 'recover': True},
                                 now, cfg, facts, False, later[0], model)
                    if a is not None:
                        wait = budget(m)
                        if wait is not None:
                            act.update({'code': C('OWN-BUDGET'), 'tunnel': m, 'retry_at': wait, 'rule': 'budget_optional'})
                            return act, s
                        launch(a)
                        s.setdefault('rcv', {})[m] = now
                        s.setdefault('ttake', {})[rx] = now  # its failure voids the answers (answer_void / test_void)
                        act['optional'] = True
                        return act, s
                a = repair(m)
                if a:
                    wait = budget(m)
                    if wait is not None:
                        act.update({'code': C('OWN-BUDGET'), 'tunnel': m, 'retry_at': wait, 'rule': 'budget_optional'})
                        return act, s
                    launch(a)
                    act['optional'] = True
                    return act, s
                if held:
                    act.update({'code': held['code'], 'tunnel': m, 'retry_at': held['retry_at'], 'rule': held.get('rule')})
                    return act, s
                break
        if carrier != primary and not owner_held and cfg['return_primary'] in ('always', 'cost') and (
                cfg['return_primary'] == 'always' or cost(carrier) > cost(primary)):
            px = s['stats'].get(primary)
            hyst = ret['after'] if ret['after'] is not None else cfg['return_after']
            # a13-137 C4 (Codex 12.12): the return needs THIS tick's answer - a miss steady_miss tolerates keeps the window, never moves the LAN
            if px and px['ok_since'] is not None and not dead(primary) and now - px['ok_since'] >= hyst and parsed.get(primary, (False,))[0] \
                    and _fresh_answer(probes, primary) and \
                    switch_ok(primary) and not _held_out(c, primary) and not _gone(model, facts, primary) and \
                    (s['last_switch'] is None or now - s['last_switch'] >= cfg['hold'] or not S.active('switch_hold', cfg)):
                wait = budget_ret(primary)
                if wait is not None:
                    act.update({'code': C('OWN-BUDGET'), 'tunnel': primary, 'retry_at': wait, 'rule': 'budget_return'})
                    return act, s
                act.update({'do': 'switch', 'code': C('OWN-RETURN-PRIMARY'), 'tunnel': primary, 'from': carrier,
                            'optional': True, 'budget': 'return'})
        # a12-116 (owner 02.12 21:40 «держит этот канал», MT6000 03.12 09:22: the owner's OpenVPN died, the bridge carried on WireGuard and
        # the channel stayed there after OpenVPN answered again): the member the OWNER chose (manual.json) gets the channel back the same
        # way the primary does - answering without a failure for return_after s, the switch hold, its own return budget
        mh = facts['manual'].get(c['id']) if isinstance(facts.get('manual'), dict) else None
        if act.get('do') == 'none' and isinstance(mh, str) and mh != carrier and mh != primary and mh in c['members']:
            mx = s['stats'].get(mh)
            hyst = ret['after'] if ret['after'] is not None else cfg['return_after']
            if mx and mx['ok_since'] is not None and not dead(mh) and now - mx['ok_since'] >= hyst and parsed.get(mh, (False,))[0] \
                    and _fresh_answer(probes, mh) and \
                    switch_ok(mh) and not _held_out(c, mh) and not _gone(model, facts, mh) and \
                    (s['last_switch'] is None or now - s['last_switch'] >= cfg['hold'] or not S.active('switch_hold', cfg)):
                wait = budget_ret(mh)
                if wait is not None:
                    act.update({'code': C('OWN-BUDGET'), 'tunnel': mh, 'retry_at': wait, 'rule': 'budget_return'})
                    return act, s
                act.update({'do': 'switch', 'code': C('OWN-RETURN-PRIMARY'), 'tunnel': mh, 'from': carrier,
                            'optional': True, 'budget': 'return', 'owner': True})
        return act, s
    def untried_left(tid):
        """owner 25.11: is an untried server of `tid`'s channel left (an OpenVPN member: its executor still has a host)?"""
        if ovpn_known(tid):
            # a12-112 C1: a host offered / waiting after every host of the episode was tried is a LATER round, not an untried one
            return ovun.get(tid) is not False and (ovn(tid) or ovpn_wait(tid) is not None)
        to, is_check, _fresh, _untried = pick(tid, True, True)
        return to is not None and not is_check and to not in _walk_tried(s, tid, now, cfg)  # a12-82 W1

    def other_untried(m):
        """a12-110: dead member `m` still has a server / host of THIS walk to try before the carrier's later round: a WireGuard member its
        untried server; an OpenVPN member the executor's host now (within the cap) or an untried host waiting for its pace (bounded by the
        cap; never the account pause: a refusal ends that walk, F95G-01) - the bridge setting does not matter: no bridge can start while
        every member is dead, and a later round is no walk (owner 27.11 decision 2 lets only UNTRIED servers go meanwhile).
        a12-110 (owner 30.11 ~16:30): with the continuous test on, a pacing wait of OpenVPN never stops the WireGuard testing - the test
        replaces the WireGuard later rounds anyway (testing), so only a host the executor offers NOW goes first."""
        if ovpn_known(m):
            return ovn(m) or (cfg['test'] != 'on' and ovpn_walking(m))
        return untried_left(m)

    def wg_untried(tid):
        """a12-110: the next pick of WireGuard tunnel `tid`'s walk is a server not tried in THIS walk (the golden walk is not over)."""
        to, is_check, _fresh, _untried = pick(tid, True, False)
        return to is not None and not is_check and to not in _walk_tried(s, tid, now, cfg)

    def tested_live(tid):
        """a12-110: the first server of WireGuard tunnel `tid`'s walk order whose background TEST answered after the outage began
        (dead_since; an older answer is no evidence about now) and is still fresh - or None."""
        t = _by_id(model.get('tunnels', []), tid)
        ok = (s.get('warm') or {}).get('ok') or {}
        if t is None or t.get('kind', 'wg') != 'wg' or not _num(s['dead_since']) or not ok:
            return None
        for x in ov_model.ranked(model, tid, {'now': now, 'blocked': {}, 'avoid_hosts': walk_avoid(model, tid)}):
            if _num(ok.get(x)) and ok[x] >= s['dead_since'] and warm_state(s, x, now, cfg) == 'live' and not answer_void(s, tid, x, now):
                return x  # a12-112 F3: never a server whose real attempt on an answer failed while its block runs
        return None

    def guard_live(tid):
        """a12-112 outage (owner 30.11 ~18:55): the first server of WireGuard tunnel `tid`'s list (its own countries, never a host another
        tunnel of ours uses now, never its own active server) that answered a check RECENTLY - the background check or the continuous
        test within walk_fresh s, still fresh live, and not failed on `tid` after that answer - or None. Unlike tested_live it needs no
        all-dead state and no answer after dead_since: the guard acts on any recent answer once the LAN was dark outage_max s."""
        t = _by_id(model.get('tunnels', []), tid)
        ok = (s.get('warm') or {}).get('ok') or {}
        if t is None or t.get('kind', 'wg') != 'wg' or not ok:
            return None
        fa = (s.get('failed_at') or {}).get(tid) or {}
        for x in ov_model.ranked(model, tid, {'now': now, 'blocked': {}, 'avoid_hosts': walk_avoid(model, tid)}):
            o = ok.get(x)
            if x != t.get('active') and _num(o) and 0 <= now - o < cfg['walk_fresh'] and warm_state(s, x, now, cfg) == 'live' \
                    and not (_num(fa.get(x)) and fa[x] > o) and not (_num(s['blocked'].get(x)) and s['blocked'][x] > now) \
                    and not answer_void(s, tid, x, now):  # a12-112 H1
                return x  # a12-112 F3: never a server whose REAL attempt failed in this outage (blocked): a handshake is no traffic
        return None

    # a12-82 W1: the carrier's failure episode starts at its death (kept while it does not stay up walk_fresh s)
    we = s.setdefault('walk_ep', {})
    opened = carrier not in we  # a12-112 F1: the carrier's failure episode opens in THIS call
    if carrier not in we:
        we[carrier] = now
        if new_failure(carrier):
            # a12-95 (Fable OG2-01 / OG2-02, variant B - the ONE source of the episodes): a NEW failure of the pair (the carrier carried the
            # LAN walk_fresh s since the last switch and is not the bridge of a walk) is a new episode for EVERY member: a dead member's
            # IPs / servers tried in an earlier outage are tried once again. A bridge that died, a switch that died within seconds = the
            # same outage: the members keep their episode start (no tried IP becomes fresh inside one outage)
            # a12-96 (Nano n95og2b): ... and every member of a LANE that includes a pair tunnel (its walk_ep was never created: a lane's
            # OpenVPN member kept the old episode and its hosts stayed «tried» until failed_memory after a new failure of the pair)
            for m in others + _pair_lane_mates(model, [carrier] + others):
                if m in we or dead(m):
                    we[m] = now
    if opened and ovpn_known(carrier) and 'ovpn_untried' in facts:
        # a12-112 F1 / F2 (Fable stage 4: an OpenVPN carrier failing again within the hold of its earlier episode left for the other
        # protocol with NO host tried, a false VPN-OWN-159 why=tried, 203 tried=0; with the bridge on a plain 034 with no way back):
        # the daemon built the executor's facts (ovpn_next / ovpn_wait / ovpn_fresh / ovpn_untried) BEFORE this call opened the new
        # episode - they answer for the OLD one. They are unknown for this tick: no move, no walk end; the next tick (one second, the
        # executor learns the new episode: ov_main.ovpn_ep) decides on the facts of the new episode
        act.update({'code': C('OWN-PLAN-NOOP'), 'tunnel': carrier, 'why': 'ovpn_episode'})
        return act, s
    br = s.get('bridge')
    if br is not None and br['from'] not in others:  # Fable a1279 M3: a stale mark (its walked channel carries itself / is gone)
        s.pop('bridge')
        br = None
    if br is not None:
        br.pop('up', None)  # a12-84 F83-05: the bridge member died - the calm window of the way back starts again
    for m in others:
        if parsed.get(m, (False,))[0] and switch_ok(m) and not _held_out(c, m) and _fresh_answer(probes, m):  # a12-82: never outside the held country
            if br is not None and m == br['from']:
                # Fable a1279 M1: the bridge's member died and the walked channel answers again - that is the way back, never a
                # new bridge the other way round (two needless LAN switches; with return_primary=never the LAN stayed on the reserve)
                if _gone(model, facts, m):
                    # a12-110 golden3 X9: never back onto a server the owner took away (like the live bridge's way back, a12-89): the walked
                    # member first changes its server (its own list, the removed one is no candidate; a change in flight is waited for);
                    # nothing to change to now = the emergency move below (an emergency is never held by _gone)
                    if m in s['pending']:
                        act['bridge'] = 'walk'
                        return act, s
                    a = repair(m, True, True, True)
                    if a is not None:
                        launch(a)
                        act['bridge'] = 'walk'
                        return act, s
                act.update({'do': 'switch', 'code': C('OWN-CHANNEL-SWITCH'), 'tunnel': m, 'from': carrier,
                            'from_primary': carrier == primary, 'bridge': 'back'})
                return act, s
            be = bridge_entry(s, cfg, now, carrier, primary, m, owner_held, lambda: untried_left(carrier))
            if be == 'plain' and (ovpn_walking(carrier) or (ovpn_known(carrier) and ovn(carrier)
                                                             and '1' in ((s['stats'].get(carrier) or {}).get('ring') or ''))):
                # a12-95 (owner 27.11 decision 2, supersedes L3 for this case): the bridge is on and the reserve OpenVPN carrier's walk is
                # open - an untried host waits for its pacing, or the reserve WORKED (answered within the probe window) and has a host to
                # try now: the live member carries the LAN as a BRIDGE (VPN-OWN-175) and the OpenVPN walk goes on behind it to its end
                # (every IP once). A reserve that never answered (a boot with the reserve saved) or has nothing left: the plain move of L3
                be = 'start'
            if be == 'start':
                # owner 25.11 (the bridge): the LAN goes through the live member at once; the carrier's channel is walked behind it.
                # Fable a1279 M3: the mark is set by after() only when this switch succeeded (a failed one never shows «bridge»);
                # a12-82 L2: from_server = the carrier's WG server (the limiter counts bridges per server; '' = OpenVPN)
                ct = _by_id(model.get('tunnels', []), carrier)
                act.update({'do': 'switch', 'code': C('OWN-BRIDGE'), 'tunnel': m, 'from': carrier,
                            'from_primary': carrier == primary, 'bridge': 'start',
                            'from_server': (ct.get('active') or '') if ct is not None else ''})
                if owner_held:
                    act['owner_from'] = True  # a13-152: the owner chose the member the bridge walks (bridge.held)
                return act, s
            if be == 'plain':
                # a12-82 L3: the reserve carried legitimately and died, the primary answers: a plain move, no mark - nothing calls the
                # LAN back to the reserve (before: a bridge «the other way round», 10 s later the LAN went back from the primary)
                act.update({'do': 'switch', 'code': C('OWN-CHANNEL-SWITCH'), 'tunnel': m, 'from': carrier, 'from_primary': False})
                return act, s
            if cfg['bridge'] == 'on' and cfg['server_first'] == 'off' and (carrier == primary or owner_held):
                # a12-82 (Fable -81 R6/L14): the bridge is on but not in effect - without «servers of the own channel first» nothing is
                # walked behind it; said once per failure (the move below follows at once)
                s['ev'].append({'code': C('OWN-BRIDGE-INACTIVE'), 'tunnel': carrier, 'why': 'server_first_off'})
            if first_step(True):
                return act, s
            if cfg['bridge'] != 'on' and cfg['server_first'] != 'off' and ovpn_walking(carrier):
                # a12-95 (owner 27.11 decision 1, F95G-05): the bridge off - STRICT golden rule also towards a LIVE other protocol: the LAN
                # waits (kill switch) until every untried OpenVPN host (each distinct IP once, paced 120 s) failed, only then this member
                return ov_hold(carrier)
            ov_walk_over()
            act.update({'do': 'switch', 'code': C('OWN-CHANNEL-SWITCH'), 'tunnel': m, 'from': carrier,
                        'from_primary': carrier == primary})
            return act, s
    all_dead = all(dead(m) for m in others)
    later[0] = True
    act['all_dead'] = all_dead
    if all_dead and s['dead_since'] is None:
        s['dead_since'] = now
    # a12-110 (owner 30.11 ~16:30, «интернет может в любой момент появиться - моментально восстанавливаемся»): TESTING is separate from
    # CARRYING - while every member is dead, ov_main tests every WireGuard server of the dead members in the background (test_cands) and
    # the OpenVPN executor keeps its paced attempts. A server whose test answered after the outage began is taken AT ONCE (fresh: no
    # probe wait, make-before-break: the LAN is dark anyway) - the carrier's own channel first, then the members in their order (the golden
    # rule's priority); never held by a guard (an answering server is the best candidate there is). The WireGuard LATER rounds (a failed
    # server again, a restart, the key check) are replaced by the test; the golden walk itself (every untried server once) goes on
    testing = all_dead and cfg['test'] == 'on' and cfg['server_first'] != 'off'
    if testing and ovpn_known(carrier) and dead(carrier) and ovun.get(carrier) is False and ov_epkey(carrier) < now:
        # every host of its episode tried: its later rounds (the test) follow at the account's pace (the other members: ov_member_done)
        # a12-112 outage: never in the tick its episode began (this tick's fact ovpn_untried was read against the OLD episode)
        ov_said(carrier)
    if testing:
        for tid in [carrier] + others:
            sid = None if tid in s['pending'] or ovpn_known(tid) else tested_live(tid)
            if sid is not None:
                a, _h = gate(s, {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'tunnel': tid, 'server': sid, 'fresh': True,
                                 'test': True}, now, cfg, facts, True, False, model)
                if a is not None:
                    picked[0] = (sid, True)
                    launch(a)
                    s.setdefault('ttake', {})[sid] = now  # a12-112 F3: taken on the test's answer (answer_void)
                    return act, s
    if all_dead and ovp_on(facts) and cfg['server_first'] != 'off':
        # a12-111 probeguard (owner 01.12, design §2.4): every member is dead - the OpenVPN members are tested by PROBE ROUNDS (no login,
        # no account session): every host is asked again once its last answer is ovprobe_round s old (facts ovprobe_req, the daemon's
        # rate limit), and a REAL login goes only to a host that answered after the outage began (within 2 rounds, still allowed by the
        # executor's holds / the account's gap / pace, not failed since) - the carrier first, then the members (after the WireGuard test
        # above: a live WireGuard server is preferred). The login passes the account guards (session budget, storm, pause: walk=False)
        for tid in [carrier] + others:
            if not ovpn_known(tid) or tid in s['pending']:
                continue
            avoid = ovp_avoid(tid)
            asked = ovp_req(facts, tid, now, cfg['ovprobe_round'], avoid)
            if asked:
                act.setdefault('ovprobe_req', []).extend(asked)  # the same hosts as facts ovprobe_req (seen by the tests and the journal)
            h, r = ovp_live(facts, tid, now, s['dead_since'], 2 * cfg['ovprobe_round'], avoid)
            if h is None:
                continue
            a, _h = gate(s, ovp_action(model, tid, h, r, 'test'), now, cfg, facts, False, False, model)
            if a is not None:
                launch(a)
                s['ev'].append({'code': C('OWN-TEST-ANSWER'), 'tunnel': tid, 'server': a['probe'].get('server') or '',
                                'seconds': int(now - s['dead_since']), 'probe': 'alive'})
                return act, s
    # a12-112 outage (owner 30.11 ~18:55: «у нас не должно быть ситуации, когда больше 3 минут нет интернета при том, что реально серверы
    # живые»; only with the bridge on - with the bridge off the strict wait for every OpenVPN host stays, owner 27.11): the LAN has had no
    # working path for outage_max s (WAN-down time never counts) and a server of a member of the pair answered a check recently - the
    # LAN goes to it AT ONCE (a fresh change: no probe wait; never held by a guard - an answering server is the best candidate there is).
    # The carrier's own list first, then the members in their order; a server of the other member carries the LAN like a bridge as soon
    # as it answers (bridge_entry: VPN-OWN-175, the walk of the failed member goes on behind it, the way back by the bridge rule). Never
    # the WAN: nothing found = the walk goes on under the kill switch. VPN-OWN-543 names the server and the dark seconds
    if guard_on and _num(s.get('dark')) and now - s['dark'] >= cfg['outage_max']:
        for tid in [carrier] + others:
            sid = None if tid in s['pending'] or ovpn_known(tid) else guard_live(tid)
            if sid is not None:
                a, _h = gate(s, {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'tunnel': tid, 'server': sid, 'fresh': True,
                                 'guard': True}, now, cfg, facts, True, False, model)
                if a is not None:
                    picked[0] = (sid, True)
                    launch(a)
                    s.setdefault('ttake', {})[sid] = now  # a12-112 F3
                    s['ev'].append({'code': C('OWN-OUTAGE-GUARD'), 'tunnel': tid, 'server': sid, 'seconds': int(now - s['dark']),
                                    'rule': 'outage_max'})
                    return act, s
        # a12-111 probeguard (owner 01.12, design §2.3): no WireGuard server answered recently - an OpenVPN host whose pre-auth probe
        # answered within ovprobe_guard s (never its member's own current host, not failed since, allowed now by the executor's holds and
        # the account's login gap / pace) gets a REAL login (= a try: the account guards apply, walk=False - the session budget too)
        for tid in [carrier] + others:
            if not ovpn_known(tid) or tid in s['pending']:
                continue
            avoid = ovp_avoid(tid) + ([ovhost[tid]] if isinstance(ovhost.get(tid), str) else [])
            h, r = ovp_live(facts, tid, now, None, cfg['ovprobe_guard'], avoid)
            if h is None:
                continue
            a, _h = gate(s, ovp_action(model, tid, h, r, 'guard'), now, cfg, facts, False, False, model)
            if a is not None:
                launch(a)
                e = {'code': C('OWN-OUTAGE-GUARD'), 'tunnel': tid, 'server': a['probe'].get('server') or '', 'seconds': int(now - s['dark']),
                     'rule': 'outage_max', 'probe': 'alive'}
                if _num(r.get('rtt_ms')):
                    e['rtt_ms'] = r['rtt_ms']
                s['ev'].append(e)
                return act, s
    # Nano ov1 23.11 (2): the golden rule on EVERY path - also when no member can take the pair now (its switch just
    # failed / is held, every other member is dead too): the servers of the carrier's channel are searched first
    if br is not None and cfg['server_first'] != 'off':
        # Fable a1279 M2: the bridge's member died too while servers of the walked channel are untried - THEY go first (the golden rule),
        # before the bridge member's own walk; an OpenVPN attempt in flight (up to 30 s) is not waited for: the other walk goes on behind it
        bf = br['from']
        if bf in s['pending']:
            if not ovpn_known(bf):
                act.update({'code': C('OWN-ALL-DEAD') if all_dead else act['code'], 'bridge': 'walk'})
                return act, s
        elif dead(bf) and ovpn_known(bf) and ovun.get(bf) is False:
            bridge_ended(bf)  # a12-112 C1: every host of the walked OpenVPN member's episode tried - the bridge ends (no later round here)
        elif dead(bf):
            held_before = hold_n[0]
            picked[0] = None
            a = repair(bf, True, True, True)
            pk = picked[0]
            if a is not None and (pk is None or pk[1]):
                launch(a)
                act['bridge'] = 'walk'
                return act, s
            if a is None and cfg['bridge'] != 'on' and ovpn_walking(bf):
                # a12-95 F95G-04 (owner 27.11 decision 1): the bridge is off now - strict: the walked OpenVPN channel's untried hosts first,
                # the dead bridge member's servers are not walked while they wait (with the bridge on they are: decision 2)
                return ov_hold(bf, 'walk')
            if a is None and hold_n[0] == held_before:
                bridge_ended(bf)  # nothing untried is left there: the bridge ends, the walk of the carrier's channel goes on
        elif bf in parsed and not parsed[bf][0]:
            act['bridge'] = 'walk'  # neither dead nor answering yet: wait for its verdict (fails_needed ticks), like behind a live bridge
            return act, s
    # a12-72e FIX Н5 (stage V: every pair server change was logged as VPN-OWN-055): an action keeps its own code (VPN-OWN-012 server
    # change / VPN-OWN-065 restart, like a lane), all_dead=true says the rest; VPN-OWN-055 = nothing runs now (the kill switch holds)
    # a12-110 (mutation test -110, private/wt-110-muttests test_ov_mut110; the owner's golden rule «every live server of the protocol once,
    # THEN the other protocol; a new round only when every server of BOTH protocols was tried» - the code text of round_pause says the
    # same): with every member dead and the WireGuard carrier's walk over, its SECOND round (a failed server again / the key check / a
    # restart) started at once while the dead OpenVPN member still had an untried host (ovpn_next) - in a time-driven run the two
    # protocols' rounds interleaved. Now the dead members' untried servers / hosts go first (an OpenVPN host waiting for its pacing too:
    # the kill switch holds with the executor's wait code, bounded by the walk's cap); the carrier's later round only after them
    pend = [m for m in others if dead(m) and other_untried(m)] if cfg['server_first'] == 'on' else []
    if first_step(rounds=not pend and not testing):
        if all_dead and act['do'] == 'none':
            act['code'] = C('OWN-ALL-DEAD')
        return act, s
    # a12-95 (stand -93 golden83, the owner's golden rule): while the OpenVPN carrier's untried hosts only wait for their time (120 s login
    # gap between hosts) its walk is NOT over - the dead other member's servers are not walked meanwhile (before: VPN-OWN-012 of the WG
    # member at 14702, five OpenVPN hosts still untried); the kill switch holds, the executor's wait is the reason (held)
    walking = cfg['server_first'] != 'off' and cfg['bridge'] != 'on' and ovpn_walking(carrier)
    # (owner 27.11 decision 2 / F95G-03: with the bridge ON the dead other member IS walked meanwhile - a server that answers carries the
    # LAN as a bridge (VPN-OWN-175) and the OpenVPN walk goes on behind it)
    ov_walk_over()
    if ovpn_known(carrier) and ovn_late(carrier) and cfg['server_first'] == 'on':
        # a12-97 A-01: the cap ended the OpenVPN carrier's round - the queue passes to the other protocol: its UNTRIED servers first (the
        # golden rule), only then the carrier's later round (paced by the gate)
        for m in [m for m in others if dead(m)]:
            if untried_left(m):
                a = repair(m, True, False, True)
                if a:
                    launch(a)
                    return act, s
    lead = [carrier]
    if pend and not walking:
        # a12-110: the dead members' untried servers / hosts before the carrier's later round (see pend); one held by its own wait / a
        # guard holds the LAN (the kill switch, the hold's code) - the carrier's later round is not started meanwhile
        held_before = hold_n[0]
        for m in pend:
            a = repair(m, True, False, True)
            if a:
                launch(a)
                return act, s
        if hold_n[0] != held_before:
            lead = []
    for tid in lead + ([] if walking else [m for m in others if dead(m)]):
        if testing and not ovpn_known(tid) and (tid == carrier or not wg_untried(tid)):
            continue  # a12-110: the background test replaces the WireGuard later rounds (the carrier's walk is over: first_step)
        if (tid != carrier and not ovpn_known(tid) and cfg['server_first'] == 'on' and cfg['bridge'] == 'on' and ovpn_walking(carrier)
                and not wg_untried(tid)):
            # a12-111 F5 (owner 01.12 ~07:00, option A «проба моста»; Fable stage 4, the mirror of GR-110): the bridge is on, the test
            # off, the OpenVPN carrier's untried host waits for its pacing and every server of the dead WireGuard member was tried - its
            # LATER round would interleave with the OpenVPN walk (G3). Instead ONE bridge probe per OpenVPN gap (the gap = the wait's
            # retry_at): a tried server again, outside the walk memory (after(): no strike / block / failed_at) and outside 203 tried
            # (the journal field probe=true); an answer carries the LAN as the bridge (VPN-OWN-175) with its way back
            w = ovpn_wait(carrier)
            if w is None or (s.get('bprobe') or {}).get(tid) == w['retry_at']:
                continue
            a = repair(tid, True, False, True)
            if a is not None and a.get('do') == 'server':
                a['probe'] = True
                s.setdefault('bprobe', {})[tid] = w['retry_at']
                launch(a)
                return act, s
            continue
        # a12-72e merge (Nano merge72e p1 X2): the carrier's walk is over and nothing answers - a dead other member's untried servers
        # are the walk of the other protocol: never held by the guards either (a failed one again is paced)
        a = (repair(tid, True, False, True) if tid != carrier and cfg['server_first'] == 'on' else None) or repair(tid)
        if a:
            launch(a)
            return act, s
    act['retry_at'] = _retry(s, now, cfg)
    act['code'] = C('OWN-ALL-DEAD') if all_dead else C('OWN-SERVER-EXHAUSTED')
    if all_dead:
        act['rule'] = 'kill_switch'  # a12-73: the safety rule of ov_stops - nothing answers, the kill switch holds the LAN
    if held:  # stage A: an account guard holds the repair (the kill switch stays, VPN-OWN-095/097/098)
        act['code'] = held['code']
        act['retry_at'] = held['retry_at']
        act['rule'] = held.get('rule')
    # a12-82: never back to GL while the pair holds its country and was not let leave (GL may carry another country)
    holding = ov_model.hold_of(c) is not None and not _num(((s.get('hold') or {}).get(c['id']) or {}).get('out'))
    if (all_dead and cfg['all_dead'] == 'gl' and s['dead_since'] is not None and not holding
            and now - s['dead_since'] >= cfg['all_dead_gl_after']):
        act['do'] = 'gl-restore'
    return act, s


def _reblock(s, ck, good, now, cfg):
    """The last good server answered the check: the servers silent before it were really dead - their usual first block
    now (strike 1, jittered). -> the blocked server ids."""
    out = []
    for x in ck['servers']:
        if x != good:
            s['strikes'][x] = [1, now]
            base = _block_base(1, cfg)
            if base > 0:
                s['blocked'][x] = now + (base * (100 + ov_health.jitter(x, 1, now, cfg['jitter']))) // 100
            out.append(x)
    return out


def after(st, action, ok, now, cfg=None, model=None):
    """a12-88: model = the suspect key/account check concerns only a tunnel of its own account (_check_scope): a failure of another
    account's member never grows its pause nor turns into a mere skip; without the model the old behaviour."""
    cfg = _cfg(cfg)
    s = _st(st)
    do = action.get('do')
    if action.get('optional') and action.get('tunnel') is not None:  # -73 indep: a return spends its own budget (budget_ret)
        s['opt'].setdefault((RET_KEY if action.get('budget') == 'return' else '') + action['tunnel'], []).append(now)
    if do in ('server', 'restart'):
        s['att'].append(now)  # stage A (№7): every attempt counts in the storm guard, emergencies too
    if do in ('server', 'restart', 'switch'):
        s['gen'] += 1  # stage A (№18)
    if ok is None:
        # a72d O6: a server that just FAILED but is not judged (the WAN looked down, no verdict) is no candidate for the next pick until a
        # verdict (stage V: the module took the just failed server again): a short skip, never a strike or a block
        if do == 'server' and action.get('failed_now') is True and isinstance(action.get('server'), str):
            _cool(s, action['server'], now, cfg)
        return s
    if not ok and action.get('probe') is True and do == 'server':
        # a12-111 F5: a bridge probe that did not answer counts nowhere (the server was tried in this walk already): no strike, no
        # block, no failed_at, no silent seconds, no speed-table failure - only the short skip
        if isinstance(action.get('server'), str):
            _cool(s, action['server'], now, cfg)
            if action.get('diag') != C('OWN-HS-COOKIE'):
                # a13-152: ... but it WAS silent: the silent bridge to the reserve provider counts it (ov_provctl._silent), nobody else does
                _mark_mute(s, action.get('tunnel'), action['server'], now, 'psil')
        return s
    if not ok and action.get('cold') is True and do in ('server', 'restart'):
        # a12-102: a WireGuard attempt of the cold WAN window that did not answer is no verdict: no strike, no block, no silent seconds,
        # no speed-table failure, not «tried» by the walk, never the account check - only the short skip (the walk takes another one)
        tid = action.get('tunnel')
        if do == 'server' and isinstance(action.get('server'), str):
            _cool(s, action['server'], now, cfg)
            if isinstance(tid, str):
                s.setdefault('cold_at', {}).setdefault(tid, {})[action['server']] = now  # the walk takes the others first
                if action.get('hs_fresh') is not True and action.get('diag') != C('OWN-HS-COOKIE'):
                    _mark_mute(s, tid, action['server'], now, 'psil')  # a13-152 (audit LA-1): no verdict, but silence for the bridge onto the reserve
        elif do == 'restart' and not action.get('rotate') and tid is not None:
            s['restarts'][tid] = now
        ev = {'code': C('OWN-WAN-COLD'), 'tunnel': tid, 'do': do, 'judged': False}
        if isinstance(action.get('server'), str):
            ev['server'] = action['server']
        s['ev'].append(ev)
        return s
    tid = action.get('tunnel')
    ck = s['check']
    sk = ck if ck is not None and (model is None or _check_scope(model, ck, tid)) else None  # a12-88: the check as it concerns tid
    if do == 'server':
        sid = action['server']
        nopen_now = (s['nopen'] and S.decide('clock_no_penalty', {}, cfg)[3] == 'stop') or (sk is not None and sk['suspect']) \
            or (ck is not None and tid == ck['tunnel'] and action.get('check')) or action.get('diag') == C('OWN-HS-COOKIE')
        if isinstance(sid, str):
            _tvoid_note(s, sid, ok, now, cfg)  # a12-112 H1
        if ok or not nopen_now:  # Nano a73-rank X5: a failure the design never penalises never moves the speed table either
            _rank_note(s, sid, ok, action.get('hs_s'))
        if ok:
            prev_good = s['good'].get(tid)
            s['fails'][tid] = 0
            br = s.get('bridge')
            if br is not None and br['from'] == tid:
                # a12-82 L2: the walked member stands on a NEW server behind the bridge - the proof of the way back starts again
                # (unbroken answers of THIS server; the old one's answers before the change are no proof)
                br['since'] = now
                br.pop('up', None)  # a12-84 F83-05: the calm window too
                if tid in s['stats']:
                    s['stats'][tid]['ok_since'] = None
            s['silent'].pop(sid, None)
            s['cool'].pop(sid, None)
            if not action.get('lane'):  # a12-110 golden3 X4: a lane's success is no evidence about the pair's silent run (per-channel state)
                s['run'] = []
            s['good'][tid] = sid
            fa = (s.get('failed_at') or {}).get(tid)
            ps = s.get('psil') or {}
            if sid in (ps.get(tid) or {}):  # a13-152: it answered - its silent probe never counts again
                ps[tid].pop(sid)
                if not ps[tid]:
                    ps.pop(tid)
                if not ps:
                    s.pop('psil', None)
            mu = (s.get('mute') or {}).get(tid)
            if mu and sid in mu:  # a13-148 (Codex 148 r1 #4): it answered - its old silence never counts again
                mu.pop(sid)
                if not mu:
                    s['mute'].pop(tid)
                if not s['mute']:
                    s.pop('mute')
            if fa and sid in fa:  # a12-72e FIX: it answered - no longer a failed one for the walk
                s.setdefault('again', {})[tid] = sid  # F79-1: a failed one answers again (see _memory_refuted)
                fa.pop(sid)
                if not fa:
                    s['failed_at'].pop(tid)
                if not s['failed_at']:
                    s.pop('failed_at')
            if sid in s['strikes']:  # stage A (№16): trusted again only after `probation` answers in a row
                left = cfg['probation'] - int(action.get('oks') or 0)
                if left <= 0:
                    s['strikes'].pop(sid, None)
                    s['prob'].pop(sid, None)
                    s['ev'].append({'code': C('OWN-SERVER-TRUSTED'), 'server': sid})
                else:
                    s['prob'][sid] = left
            if ck is not None and tid == ck['tunnel']:  # Nano a85135b3 X1: only the check tunnel's success ends it
                ev = {'code': C('OWN-ACCOUNT-OK'), 'server': sid}
                if not ck['suspect'] and action.get('check') and sid == prev_good:
                    ev['blocked'] = _reblock(s, ck, sid, now, cfg)
                s['ev'].append(ev)
                s['check'] = None
            return s
        if (s.get('warm') or {}).get('ok'):  # a real failure outweighs an older background answer
            s['warm']['ok'].pop(sid, None)
        _mark_failed(s, tid, sid, now)  # a12-72e FIX: slow, cookie, suspect, struck alike - the walk takes the others first
        silent, diag = action.get('silent'), action.get('diag')
        # a12-73: the rule clock_no_penalty of ov_stops (switched off = an unsynchronised clock punishes like a synchronised one)
        if (s['nopen'] and S.decide('clock_no_penalty', {}, cfg)[3] == 'stop') or (sk is not None and sk['suspect']):
            # T4/R4 (clock not synchronised / jumped back) or a suspect account (№5): never a strike, only a skip
            _cool(s, sid, now, cfg)
            if sk is not None and sk['suspect']:
                sk['n'] += 1
                sk['next'] = _backoff(cfg, sk['n'], now)
            return s
        if ck is not None and tid == ck['tunnel'] and action.get('check'):
            # the check itself failed: key / account / WAN suspected - no server is penalised from now on
            ck['suspect'] = True
            ck['n'] = 0
            ck['next'] = _backoff(cfg, 0, now)
            _cool(s, sid, now, cfg)
            s['ev'].append({'code': C('OWN-ACCOUNT-SUSPECT'), 'server': sid, 'retry_at': ck['next']})
            return s
        if diag == C('OWN-HS-COOKIE'):  # T3: a cookie = alive under load - never «dead»
            _cool(s, sid, now, cfg)
            if not action.get('lane'):  # a12-110 golden3 X4: the pair's run only by the pair's own attempts
                s['run'] = []
            return s
        if diag in (C('OWN-HS-SILENT'), C('OWN-HS-OTHER')) and not action.get('hs_fresh'):
            # a13-148 (Codex 148 r2 #1 / r3): the counters show no handshake response and no cookie (SILENT: nothing; OTHER: other packets
            # only, e.g. the server's own initiations - it never got ours, ov_health.hsdiag_code) - silence evidence
            # for the bridge even when the attempt was shorter than dead_wait (handshake_wait 10 < dead_wait 11: the slow verdict below
            # never strikes it the first time); a run without counters (diag None) is marked only after the verdict
            _mark_mute(s, tid, sid, now)
        if _num(silent):  # T2: the verdict only after dead_wait silent seconds of this server in total
            prev = s['silent'].get(sid)
            total = (prev[0] if prev and now - prev[1] < cfg['silent_forget'] else 0) + silent
            if total < cfg['dead_wait']:
                s['silent'][sid] = [round(total, 2), now]
                _cool(s, sid, now, cfg)
                s['ev'].append({'code': C('OWN-SERVER-SLOW'), 'server': sid, 'silent': round(total, 1)})
                return s
            s['silent'].pop(sid, None)
        if diag is None and not action.get('hs_fresh'):
            # a13-148 (Codex 147 r1 #4 / 148 r1 #3): no counters - a CONFIRMED silence only after the slow verdict (a cookie / suspect / check
            # / clock returned above; a pending timeout with a fresh handshake is no silence) - the silent bridge counts it
            _mark_mute(s, tid, sid, now)
        prev = s['strikes'].get(sid)
        n = prev[0] + 1 if prev and now - prev[1] < cfg['strike_forget'] else 1
        s['strikes'][sid] = [n, now]
        s['prob'].pop(sid, None)
        base = _block_base(n, cfg)
        if base > 0:
            s['blocked'][sid] = now + (base * (100 + ov_health.jitter(sid, n, now, cfg['jitter']))) // 100
        # kernel-lab finding: «other» (088) = the server sends its OWN initiations - it never got ours (the path / our
        # key towards it is the problem): it counts like silence. Only a response («not us», 087) proves our packets
        # reach the server
        if action.get('lane') or action.get('async'):
            pass  # Nano fix72e p1 X1: a lane / asynchronous repair never feeds the pair's run (it never opens the check either)
        elif diag in (None, C('OWN-HS-SILENT'), C('OWN-HS-OTHER')):
            if sid not in s['run']:
                s['run'].append(sid)
        else:
            s['run'] = []
        # Nano a85135b3 X5: a lane / an asynchronous repair never opens the check (nobody would run it there, and a
        # suspect check would hold the pair's emergency repairs)
        # a12-72e FIX (stage V 24.11: VPN-OWN-094 -> 095 after s5/s6/s9 while s10..s15 were never tried, the kill switch held the LAN
        # 257 + 156 s): N silent servers in a row are no evidence against the key / account while a server never failed is left in
        # the channel (untried > 0 from decide); only when every server of the list was tried and failed may the check open
        untried = action.get('untried')
        # a12-73: ONE decision - ov_stops.may_pause (the rule account_check: never while an untried server is left, never when off)
        if ck is None and not action.get('lane') and not action.get('async') and S.may_pause(
                {'untried_left': untried if _num(untried) else 0, 'run': len(s['run']), 'check_after': cfg['check_after']}, cfg)[0]:
            # stage A (№5, Mullvad WG_DEVICE_CHECK_THRESHOLD): N silent servers in a row - check the key/account/WAN,
            # the silent servers are not penalised (their blocks lifted)
            run = list(s['run'])
            for x in run:
                s['blocked'].pop(x, None)
                s['strikes'].pop(x, None)
                s['silent'].pop(x, None)
            good = s['good'].get(tid)
            suspect = good is None or good in run
            s['check'] = {'servers': run, 'tunnel': tid, 'tried': False, 'suspect': suspect, 'n': 0, 't': now,
                          'next': _backoff(cfg, 0, now) if suspect else None}
            s['run'] = []
            s['ev'].append({'code': C('OWN-ACCOUNT-CHECK'), 'servers': run, 'good': good})
            if suspect:
                s['ev'].append({'code': C('OWN-ACCOUNT-SUSPECT'), 'retry_at': s['check']['next']})
    elif do == 'restart':
        if not action.get('rotate'):  # a host rotation of an OpenVPN tunnel is no restart (its own clock stays)
            s['restarts'][tid] = now
        if ok:
            s['fails'][tid] = 0
            if ck is not None and tid == ck['tunnel']:  # Nano a85135b3 X1
                ev = {'code': C('OWN-ACCOUNT-OK'), 'tunnel': tid}
                if action.get('check') and not ck['suspect']:  # the check (restart of the last good server) answered
                    ev['blocked'] = _reblock(s, ck, s['good'].get(tid), now, cfg)
                s['ev'].append(ev)
                s['check'] = None
        elif sk is not None and sk['suspect']:  # a12-88: only a failure of the check's own account grows its pause
            sk['n'] += 1
            sk['next'] = _backoff(cfg, sk['n'], now)
        elif ck is not None and action.get('check') and tid == ck['tunnel']:  # the check itself failed: suspect
            ck['suspect'] = True
            ck['n'] = 0
            ck['next'] = _backoff(cfg, 0, now)
            s['ev'].append({'code': C('OWN-ACCOUNT-SUSPECT'), 'tunnel': tid, 'retry_at': ck['next']})
    elif do == 'switch' and not ok:
        s['switch_fail'][tid] = now + cfg['hold']
    elif do == 'switch' and ok and action.get('lane'):  # a lane moved to its other-protocol member: the pair's clocks stay
        s['switch_fail'].pop(tid, None)
        s['fails'][tid] = 0
    elif do == 'switch' and ok:
        s['switch_fail'].pop(tid, None)
        s['fails'][tid] = 0
        s['last_switch'] = now
        if action.get('bridge') == 'start' and isinstance(action.get('from'), str):  # Fable a1279 M3: the bridge carries now
            _bridge_started(s, action, now, cfg)  # a12-82 L2: + the limiter
        elif action.get('bridge') == 'back':
            s.pop('bridge', None)
        ret = s['ret']
        if action.get('code') == C('OWN-RETURN-PRIMARY'):
            ret['back'] = now
        elif action.get('from_primary'):
            # the primary failed again soon after a return: it flaps -> wait twice as long next time (W13 hold-down)
            if ret['back'] is not None and now - ret['back'] < cfg['return_flap']:
                cur = ret['after'] if ret['after'] is not None else cfg['return_after']
                ret['after'] = min(cur * 2, cfg['return_max'])
            ret['back'] = None
    return s


def budget_of(st, tid, now, cfg, limit):
    """Ф3 (budgets per tunnel): None when tunnel `tid` may spend one more optional action now, otherwise the monotonic
    time it may (the oldest action of its window + the window)."""
    used = [t for t in (st['opt'].get(tid) or []) if now - t < cfg['budget_window']]
    if len(used) < limit:
        return None
    return min(used) + cfg['budget_window']


def switch_fields(act, phase):
    """a12-82 (Fable -81 L12): the log fields of a pair switch (VPN-OWN-175 / 034 / 063): channel, to, from, phase and - when the switch
    is a step of the bridge - bridge=start|back (the 175 text promises «034 bridge=back»; the kernel suite and the acceptance scripts
    recognise the way back by it, and still by «034 from the bridge member»)."""
    out = [['channel', act.get('channel')], ['to', act.get('tunnel')], ['from', act.get('from')], ['phase', phase]]
    if act.get('bridge') in ('start', 'back'):
        out.append(['bridge', act['bridge']])
    return out


def asynchronous(act):
    """Ф3 (A-5) + a12-82 (Fable -81 L8): does ov_main run this WireGuard restart / server change WITHOUT waiting for its handshake (the
    next ticks' probes judge it, pending_wait)? The maintenance of a member that does not carry (optional), a server the background
    check found alive (fresh), and - a12-82 - a step of the walk BEHIND A LIVE BRIDGE (bridge 'walk' while not all_dead): the LAN never
    waits for that server, so the tick stays 1 s and the bridge member itself is probed every tick (before: up to 10 s per attempt
    inside the tick, the bridge member's death was noticed 10-20 s late). Worst case now: the bridge member dies while such an attempt
    is pending - the LAN sits on it at most fails_needed ticks + pending_wait s, then the walked channel goes on / takes the LAN back."""
    # a12-111 (critic M3): + a step of the main provider's walk / test BEHIND the reserve (act 'behind': the LAN is on the reserve)
    return bool(act.get('optional') or act.get('fresh') or (act.get('bridge') == 'walk' and act.get('all_dead') is False)
                or act.get('behind') is True)


def _async_action(do, tid, sid, oks, chk):
    """The action record of a pending action judged later; 'rotate' = the host rotation of an OpenVPN tunnel (a restart
    whose restart_every clock stays)."""
    a = {'do': 'restart' if do == 'rotate' else do, 'tunnel': tid, 'server': sid, 'oks': oks, 'check': chk, 'async': True}
    if do == 'rotate':
        a['rotate'] = True
    return a


def start_pending(st, action, now, cfg=None):
    """Ф3 (A-5): an action that ran WITHOUT waiting for its handshake: the budget is spent now, the result is judged by
    the probes of the next ticks (decide: answer = done, nothing within pending_wait = failed). Stage A: the pending
    record carries the generation of this action (№18)."""
    s = after(st, action, None, now, cfg)
    do = 'rotate' if action['do'] == 'restart' and action.get('rotate') is True else action['do']
    s.get('held', {}).pop(action['tunnel'], None)
    s['pending'][action['tunnel']] = [do, action.get('server') or '', now, 0, s['gen'],
                                      action.get('check') is True]  # '' = a restart; Nano a85135b3 X2: the check flag
    return s


def hold_pending(st, tid, now, cfg=None):
    """Stage B part 2: the OpenVPN executor of `tid` is still connecting (its own deadline, ov_ovrun.CONNECT_WAIT 30 s,
    is longer than pending_wait): the pending clock restarts, so the executor's answer (resolve_pending), a WAN outage or
    the cap ends this pending action. Nano ov1 23.11 (2): the clock is renewed only until `hold_max` seconds after the
    attempt started (the first hold remembers the start in s['held']): a job that never answers is then judged failed by
    pending_wait like any silent attempt. No pending record -> unchanged."""
    cfg = _cfg(cfg)
    s = _st(st)
    if tid in s['pending']:
        start = s.setdefault('held', {}).setdefault(tid, s['pending'][tid][2])
        if now - start < cfg['hold_max']:
            s['pending'][tid][2] = now
    return s


def resolve_pending(st, tid, ok, now, cfg=None, model=None):
    """Stage B part 2: the OpenVPN executor finished the asynchronous action of `tid` (ok True/False, None = nobody
    judged: the WAN is down) - judged like a pending action resolved by the probes in decide(). -> (st, resolved|None);
    no pending record (a WAN outage already ended it, an older generation) -> (st, None)."""
    s = _st(st)
    if tid not in s['pending']:
        return s, None
    do, sid, _t0, oks, _g, chk = s['pending'].pop(tid)
    s.get('held', {}).pop(tid, None)
    s = after(s, _async_action(do, tid, sid, oks, chk), ok, now, cfg, model)  # a12-88: the model scopes the account check
    return s, {'tunnel': tid, 'do': do, 'server': sid, 'ok': ok}


def _ovpn_lane(model, facts, tid):
    """An OpenVPN lane tunnel the executor reports (ov_main ovpn_next): the controller has no list of its hosts."""
    f = facts if isinstance(facts, dict) else {}
    on = f.get('ovpn_next')
    return isinstance(on, dict) and tid in on and any(
        e.get('id') == tid and e.get('kind') == 'ovpn' for e in (model.get('openvpn') or []) if isinstance(e, dict))


def signal_target(model, st, tid, now, cfg=None):
    """a12-110 golden3 H-2: the server a slow / bad-quality signal on WireGuard tunnel `tid` changes to -> server id | None (nothing to
    change to: the daemon then raises no signal, only says 520 / 523). The next live server of the same protocol by the walk's order
    (walk_pick, the background-live first): never the active one's host (a slow host stays slow on another port), never a host another
    tunnel uses, never a blocked / cooling / known-dead / recently failed one, never a removed one (the tunnel's own list)."""
    cfg = _cfg(cfg)
    s = _st(st)
    t = _by_id(model.get('tunnels', []), tid)
    if t is None or t.get('kind', 'wg') != 'wg' or tid in s['pending']:
        return None
    sv = _by_id(model.get('servers', []), t.get('active'))
    avoid = walk_avoid(model, tid) + ([sv['host']] if sv is not None and sv.get('host') else [])
    to = walk_pick(model, s, tid, now, cfg, _skip(s, now, cfg), avoid, False, True, True)[0]
    return to if to is not None and to != t.get('active') else None


def signal_other(model, st, tid, probes, reserve=False):
    """a13-153: the pair's carrier `tid` loses most of the traffic and has no server to change to: does another member of the pair answer now
    with a site confirmed through it? (decide moves the LAN there) a13-154: reserve = the members of the reserve provider count too
    (ov_provctl._on_primary moves the LAN there: MT3000 24.12, two runs of three stayed 40-90 s on the lossy server beside a live reserve)"""
    s = _st(st)
    for c in model.get('channels', []):
        if c.get('role') == 'pair' and c.get('active') == tid:
            return any(m != tid and m not in s['pending'] and isinstance(probes.get(m), dict) and probes[m].get('ok') is True and _fresh_yes(probes[m])
                       for m in list(c.get('members') or []) + (list((c.get('reserve') or {}).get('members') or []) if reserve else []))
    return False


def _fresh_yes(p):
    """the probe carries a fresh «yes» of the readiness map (`ready` = its age in s; False = none)"""
    return isinstance(p, dict) and _num(p.get('ready')) and not isinstance(p.get('ready'), bool)


def _lane_pace_wait(s, facts, tid, now):
    """a12-110 golden3 F9: the OpenVPN lane `tid`'s walk is not over - its executor has no host to start now only because an UNTRIED host
    waits for its pacing (facts ovpn_fresh + ovpn_wait with a PACE_RULES rule; never the account pause: a refusal ends that walk, F95G-01),
    within the optional walk cap (facts ovpn_cap, the setting ovpn_walk_cap; counted from the lane's episode start) -> (code, retry_at,
    rule) | None. The pair's twin is decide's ovpn_walking."""
    f = facts if isinstance(facts, dict) else {}
    if not (isinstance(f.get('ovpn_fresh'), dict) and f['ovpn_fresh'].get(tid) is True):
        return None
    w = f['ovpn_wait'].get(tid) if isinstance(f.get('ovpn_wait'), dict) else None
    if not isinstance(w, list) or len(w) != 2 or not isinstance(w[0], str) or not _num(w[1]) or w[1] <= now:
        return None
    rule = OVPN_WAIT_RULE.get(w[0])
    if rule not in PACE_RULES:
        return None
    cap = f['ovpn_cap'].get(tid) if isinstance(f.get('ovpn_cap'), dict) else None
    t0 = (s.get('walk_ep') or {}).get(tid)
    if _num(cap) and cap > 0 and _num(t0) and now - t0 >= cap:
        return None
    return w[0], w[1], rule


def decide_lanes(model, st, probes, now, cfg=None, lanes_cfg=None, wan=None, facts=None):
    """Ф3: one decision for the LANES after decide() (which already counted every probe, the lane tunnels' too, and
    resolved the asynchronous actions). Each lane channel has its own tunnel, server list, probes and budget; a lane
    tunnel that is also a pair member is the pair's business. lanes_cfg: {set: ov_lanes.lane_cfg(...)}.
    A dead lane (failures >= fails_needed; 'stable' needs one more, 'fast' one less but at least 2 - a12-113, owner 02.12 16:16): GOLDEN RULE (owner 23.11) - every
    server of ITS channel first: another server of the SAME country (host -> port, never a host another tunnel uses now;
    the ones the background check found alive come first, the dead ones are skipped) -> only for character normal/fast with
    other_country: a server of another country (VPN-OWN-074) -> second stage: only when the lane has a member of ANOTHER
    protocol (channel members) and its setting other_protocol is on (default off = as before): the lane moves to that member
    when it answers (VPN-OWN-034); a12-87: a member that does not answer is walked itself (its next host / server,
    _lane_member_repair) -> restart of its peer on the same interface (restart_every; with other_protocol off it directly
    follows the channel's servers, as before) -> nothing: VPN-OWN-073
    (its sites stay blocked by the kill switch, never through the pair or the WAN). An OpenVPN lane (the executor's
    ovpn_next fact) rotates its hosts by the same stages: the next host (the executor's own holds and pauses = passive
    liveness, never a background session) -> a restart of the current host -> the same second stage. Every repair is
    asynchronous (judged by the next probes) and counted in the lane tunnel's budget `budget_lane` (VPN-OWN-064 when used
    up; the pair's emergency switch is never limited). A live lane on a foreign server for `return_after` s tries a home
    server (VPN-OWN-075; make-before-break with a required handshake: a dead home server costs nothing); a lane that
    moved to another protocol returns to its first member after the same `return_after` s of answers (VPN-OWN-075).
    Stage A: the account guards (gate) apply to every lane repair too; cooling servers are skipped like blocked ones.
    -> (action {'do': 'none'|'server'|'restart'|'switch', 'code', 'channel', 'tunnel', 'server', 'lane': True, 'async',
    'optional', 'other_country', 'notes': [{'code', 'channel', 'tunnel', 'retry_at'}]}, st2)"""
    cfg = _cfg(cfg)
    s = _st(st)
    lc = lanes_cfg if isinstance(lanes_cfg, dict) else {}
    act = {'do': 'none', 'code': C('OWN-PLAN-NOOP'), 'lane': True, 'notes': []}
    if s.get('lmove'):
        # Nano D7: the walk record of a lane the owner removed (or that is no lane any more) goes - never a later walk of a stranger
        lanes = {c.get('id') for c in model.get('channels') or [] if isinstance(c, dict) and c.get('role') == 'lane'}
        for k in [k for k in s['lmove'] if k not in lanes]:
            del s['lmove'][k]
        if not s['lmove']:
            s.pop('lmove')
    if wan is False or (isinstance(facts, dict) and facts.get('late') is True):
        return act, s
    pair_tids = []
    for c in model.get('channels', []):
        if c.get('role') == 'pair':
            pair_tids += list(c.get('members') or [])
    skip_nowarm = _skip(s, now)  # a12-73: blocks and cooling only (the background «dead» = the rule warm_dead_skip)
    skip = _skip(s, now, cfg) if S.active('warm_dead_skip', cfg) else skip_nowarm
    wdead = {k: v for k, v in skip.items() if k not in skip_nowarm or skip_nowarm[k] != v}  # the background «dead» part of skip
    ovnext = facts.get('ovpn_next') if isinstance(facts, dict) else None
    probes = probes if isinstance(probes, dict) else {}

    def switch_blocked(m):
        return switch_held(s, m, now, cfg)

    for c in model.get('channels', []):
        if c.get('role') != 'lane' or c.get('active') in pair_tids:
            continue
        tid = c['active']
        t = _by_id(model['tunnels'], tid)
        ov = t is None and _ovpn_lane(model, facts, tid)
        if (t is None and not ov) or tid in s['pending']:
            continue
        x = lc.get((c.get('targets') or {}).get('set')) or {}
        ch = x.get('character') if x.get('character') in ('normal', 'stable', 'fast') else 'normal'
        # a12-113 (review 112 A MED-3, owner 02.12 16:16): a «fast» lane needs at least 2 failed checks (one lost probe is no failure)
        need = max(2 if ch == 'fast' else 1, cfg['fails_needed'] + (1 if ch == 'stable' else (-1 if ch == 'fast' else 0)))
        foreign_ok = x.get('other_country') is True and ch != 'stable'
        members = [m for m in (c.get('members') or []) if m != tid]
        home = (c.get('members') or [tid])[0]
        avoid = [h for h in (_host(model, o['id']) for o in model['tunnels'] if o['id'] != tid) if h]
        sv = _by_id(model['servers'], t['active']) if t else None
        on_foreign = t is not None and t.get('countries') is not None and sv is not None \
            and sv.get('country') not in t['countries']
        a = None
        if ov and int(s['fails'].get(tid) or 0) >= 1:
            ov_probe_req(facts, tid)  # a12-111 probewalk: the lane's next untried hosts to the probe (see decide)
        if int(s['fails'].get(tid) or 0) >= need:
            # a12-83 R82-06 (the owner's golden rule, W1): a dead lane is a failure episode too - its walk tries every live server once,
            # a server blocked by an EARLIER failure is not skipped (it goes last); the OpenVPN executor reads the same episode
            s.setdefault('walk_ep', {}).setdefault(tid, now)
            if need != cfg['fails_needed']:
                # a12-110 golden3 X2: the lane's own death threshold (character fast / stable) - prune keeps its episode while it is dead
                s.setdefault('ep_need', {})[tid] = need
            if cfg['online_strict'] != 1 and cfg['server_first'] != 'off' and x.get('other_protocol') is True:
                # a13-137 stage 5 (owner 13.12, «интернет всегда»): a member whose probe carries a FRESH site «yes» of the readiness map
                # (the stamp `ready`, ov_online.stamp) takes the lane AT ONCE; the dead member's own protocol is walked behind it
                # (s['lmove'], the branch of the live lane below), the way home by the lane's return_after (VPN-OWN-075).
                # online_strict 1 = the strict wait of the golden rule 27.11 (every server of the own channel first, as below)
                for m in members:
                    p = probes.get(m)
                    if isinstance(p, dict) and _num(p.get('ready')) and _probe(p)[0] and _fresh_answer(probes, m) and \
                            not switch_blocked(m) and not _held_out(c, m) and m not in pair_tids and not _gone(model, facts, m):
                        # a13-137 F10 (Nano X3): never onto a member the owner takes away (a12-89); the lane's walk end (VPN-OWN-159) before
                        # its 034 like every lane move (a12-110 K110-3) - online: its own protocol is walked on behind the move
                        e = _lane_walk_end(s, c['id'], tid, ov, facts, now, cfg)
                        e['online'] = True
                        s['ev'].append(e)
                        s.setdefault('lmove', {})[c['id']] = tid
                        act.update({'do': 'switch', 'code': C('OWN-CHANNEL-SWITCH'), 'channel': c['id'], 'tunnel': m,
                                    'from': tid, 'lane': True, 'online': True})
                        return act, s
            old = _lane_old(s, tid, now, cfg)
            lskip_nowarm = walk_skip(s, tid, now, True)
            # a12-92 (stand -90 lanes83 c9): a server tried in THIS episode is never taken again while another is left (walk_pick's rule) -
            # also when its failure struck no block (a suspect account check / an unsynchronised clock: only the 10 s `cool`); before, the
            # lane walked s15, s16, s15, s16 ... for 30 min (each held 300 s by account_pause), never s17-s23 nor the other protocol
            for k in _walk_tried(s, tid, now, cfg):
                if not (_num(lskip_nowarm.get(k)) and lskip_nowarm[k] > now):
                    lskip_nowarm[k] = now + 1
            lskip = dict(lskip_nowarm, **wdead) if skip is not skip_nowarm else lskip_nowarm
            last = s['restarts'].get(tid)
            # a12-110 golden3 N2: never a restart on a server the owner removed / switched off (its walk takes another one)
            restart = {'do': 'restart', 'code': C('OWN-TUNNEL-RESTART'), 'async': True} \
                if cfg['restart'] == 'on' and (last is None or now - last >= cfg['restart_every']) and not _gone(model, facts, tid) else None
            server = None
            if ov:  # the executor rotates host -> port -> protocol by its own holds; a candidate = go on
                if ovnext[tid] is True:
                    server = {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'server': None, 'async': True,
                              'other_country': False}
                elif cfg['server_first'] != 'off':
                    pw = _lane_pace_wait(s, facts, tid, now)
                    if pw is not None:
                        # a12-110 golden3 F9 (stage-2 ctl2 dsflash F9): an OpenVPN lane whose UNTRIED host only waits for the account's
                        # pacing (the login gap / pace / unclean pause) holds like the pair (owner 27.11 decision 1, GR-110): every host of
                        # its protocol first - no move to its other protocol, no restart meanwhile; the lane's kill switch holds its sites
                        act['notes'].append({'code': pw[0], 'channel': c['id'], 'tunnel': tid, 'retry_at': pw[1], 'rule': pw[2]})
                        continue
            else:
                sel = _lane_select(model, s, tid, now, cfg, lskip, avoid, foreign_ok, old)
                if sel.get('code') != C('OWN-SERVER-CHANGE') and lskip != lskip_nowarm:
                    # a12-73: the rule warm_dead_skip - a server only the background check found silent never failed a real attempt:
                    # it is an UNTRIED one, tried after the others (the golden rule overrides the skip; off = never skipped)
                    # a12-110 golden3 (decision 7): a verdict younger than walk_fresh stays skipped (known dead), only older ones come back
                    kdead = {k: v for k, v in wdead.items() if _warm_dead_fresh(s, k, now, cfg)}
                    sel2 = _lane_select(model, s, tid, now, cfg, dict(lskip_nowarm, **kdead) if kdead else lskip_nowarm, avoid, foreign_ok, old)
                    if sel2.get('code') == C('OWN-SERVER-CHANGE') and S.decide(
                            'warm_dead_skip', {'untried': sel2['to'] not in _failed_recent(s, tid, now, cfg), 'ev': s['ev'],
                                               'extra': {'tunnel': tid, 'server': sel2['to']}}, cfg)[0]:
                        sel = sel2
                if sel.get('code') == C('OWN-SERVER-CHANGE'):
                    server = {'do': 'server', 'code': C('OWN-LANE-OTHER-COUNTRY') if sel.get('other_country') else
                              C('OWN-SERVER-CHANGE'), 'server': sel['to'], 'async': True,
                              'other_country': bool(sel.get('other_country'))}
                else:  # a13-155: every server failed in this episode, one of them answered the background check since
                    rx = _recover_live(model, s, tid, now, cfg)
                    # a recovery a guard holds never keeps the lane from its other protocol below (Codex 155-02)
                    wt = budget_of(s, tid, now, cfg, cfg['budget_lane'])
                    # the same «untried» as the guards below: blocked by another tunnel's failure it was never tried here (Codex 155 r3 #4)
                    lw = rx is not None and int(s['fails'].get(tid) or 0) >= need and rx not in _walk_tried(s, tid, now, cfg)
                    if rx is not None and (wt is None or S.decide('budget_lane', {'untried': lw, 'wait': wt, 'ev': []}, cfg)[0]) and gate(
                            dict(s, ev=[]), {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'tunnel': tid, 'server': rx}, now, cfg, facts,
                            'lane' if lw else False, False, model, tid)[0] is not None:
                        server = {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'server': rx, 'async': True, 'other_country': False,
                                  'recover': True}
            # the golden rule (23.11): every server of the lane's channel (its own country first, another one only when
            # the lane allows it) before a restart of the server that just failed; server_first 'off' = restart first
            a = (restart or server) if cfg['server_first'] == 'off' else server
            waiting = False
            if a is None and x.get('other_protocol') is True:
                # the second stage: nothing is left inside the channel - another protocol, only when the lane allows it.
                # a12-87 (stand -86 lanes83 c9: 40 min on dead WireGuard while every OpenVPN host of the lane answered): BEFORE a restart of
                # the server that just failed (like the pair's walk: a restart is no search), and a DEAD member of the other protocol is
                # walked too (its executor's next host / its next server) - nobody else repairs a lane's spare member
                for m in members:
                    # a12-87 (Nano n87lane X1): never onto a member the pair uses - the lane would ride the pair's tunnel (and be
                    # skipped as «the pair's business» from then on); like _lane_member_repair
                    # a13-137 C5 (Codex 12.12): the pair's rule - only a FRESH active answer moves the lane (never a passive «ok», never a
                    # site answer older than WEB_FRESH/2)
                    if _probe(probes.get(m))[0] and _fresh_answer(probes, m) and not switch_blocked(m) and not _held_out(c, m) and \
                            m not in pair_tids and not _gone(model, facts, m):  # a13-137 F10: never a member the owner takes away (a12-89)
                        s['ev'].append(_lane_walk_end(s, c['id'], tid, ov, facts, now, cfg))  # a12-110 K110-3
                        act.update({'do': 'switch', 'code': C('OWN-CHANNEL-SWITCH'), 'channel': c['id'], 'tunnel': m,
                                    'from': tid, 'lane': True})
                        return act, s  # an emergency like the pair's: no budget, only the hold after a failed move
                a, atid, waiting = _lane_member_repair(model, s, c, members, probes, now, cfg, skip, foreign_ok, facts, pair_tids)
                if a is not None:
                    tid = atid
            if a is None and not waiting and cfg['server_first'] != 'off':
                a = restart
            if a is None:
                if not waiting:
                    act['notes'].append({'code': C('OWN-LANE-DOWN'), 'channel': c['id'], 'tunnel': tid,
                                         'retry_at': _retry(s, now, cfg)})
                continue
        elif t is not None and isinstance(probes.get(tid), dict) and probes[tid].get('force') in FORCE_KEYS and _probe(probes[tid])[0]:
            # a12-110 golden3 H-2: a slow / bad-quality signal on the working lane = its normal server change (see FORCE_KEYS); the lane
            # budget and the guards below apply; nothing to change to = the lane stays (never a verdict)
            to = signal_target(model, s, tid, now, cfg)
            if to is not None:
                a = {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'server': to, 'async': False, 'other_country': False,
                     'signal': probes[tid]['force']}
        elif tid != home and x.get('other_protocol') is True and _num(x.get('return_after')) and x['return_after'] > 0:
            ph = s['stats'].get(home)
            if ph and ph['ok_since'] is not None and now - ph['ok_since'] >= x['return_after'] and _probe(probes.get(home))[0] and \
                    int(s['fails'].get(home) or 0) < need and not switch_blocked(home) and not _held_out(c, home) and \
                    home not in pair_tids and not _gone(model, facts, home) and _fresh_answer(probes, home):  # a12-89; all-variants: fresh
                act.update({'do': 'switch', 'code': C('OWN-LANE-HOME'), 'channel': c['id'], 'tunnel': home, 'from': tid,
                            'lane': True})
                return act, s
        elif on_foreign and _num(x.get('return_after')) and x['return_after'] > 0:
            px = s['stats'].get(tid)
            if px and px['ok_since'] is not None and now - px['ok_since'] >= x['return_after']:
                sel = ov_model.select_server(model, tid, {'now': now, 'blocked': skip, 'avoid_hosts': avoid})
                if sel.get('code') == C('OWN-SERVER-CHANGE') and not sel.get('other_country'):
                    a = {'do': 'server', 'code': C('OWN-LANE-HOME'), 'server': sel['to'], 'async': False, 'home': True}
        lm = (s.get('lmove') or {}).get(c['id'])
        if lm is not None and (lm == tid or lm not in (c.get('members') or []) or lm in pair_tids or
                               (_probe(probes.get(lm))[0] and int(s['fails'].get(lm) or 0) == 0)):
            s['lmove'].pop(c['id'])  # a13-137 stage 5: the walked member answers again / carries / is gone - its walk is over
            if not s['lmove']:
                s.pop('lmove')
            lm = None
        if a is None and lm is not None and int(s['fails'].get(tid) or 0) < need and lm not in s['pending'] and \
                _by_id(model['tunnels'], lm) is not None and int(s['fails'].get(lm) or 0) >= need:
            # a13-137 stage 5 (owner 13.12): the lane moved onto a fresh «yes» - its dead WireGuard member's own servers are walked behind
            # the live one (every untried server once, the golden rule's memory; an OpenVPN member: _lane_spare_fix below)
            lsk = dict(skip)
            for k in _walk_tried(s, lm, now, cfg):
                if not (_num(lsk.get(k)) and lsk[k] > now):
                    lsk[k] = now + 1
            sel = _lane_select(model, s, lm, now, cfg, lsk, walk_avoid(model, lm), foreign_ok, _lane_old(s, lm, now, cfg))
            if sel.get('code') == C('OWN-SERVER-CHANGE'):
                a = {'do': 'server', 'code': C('OWN-LANE-OTHER-COUNTRY') if sel.get('other_country') else C('OWN-SERVER-CHANGE'),
                     'server': sel['to'], 'async': True, 'other_country': bool(sel.get('other_country')), 'spare': True}
                tid = lm
        if a is None and int(s['fails'].get(tid) or 0) < need:
            # a12-111 lanespare (stand -110 01.12 07:41: the lane c2's spare OpenVPN v2 died, VPN-OWN-120, while its WireGuard t2 carried -
            # nobody revived it for 1 h 43 min, until a power cut restarted the module): the lane's active member is healthy and a spare
            # OpenVPN member is dead - its repair, paced by the rule ovpn_self_retry and every account guard below (no walk)
            a, sp, note = _lane_spare_fix(model, s, members, probes, now, cfg, facts, pair_tids, need)
            if note is not None:
                act['notes'].append(dict(note, channel=c['id']))
            if a is not None:
                tid = sp
        if a is None:
            continue
        # a12-72e Ф6 + merge (Nano merge72e p1 X1): a dead lane's walk is not held by the pair's suspect pause - only for an UNTRIED
        # server (the OpenVPN executor's next host / a server not failed within failed_memory); a restart or a failed one again waits.
        # a12-73: the same for every guard of ov_stops (the lane budget, the storm guard, the session budget): the golden rule
        # a12-87 (W1, like the pair's walk): «untried» = not failed in THIS failure episode (an earlier episode's failure only orders the
        # walk - stand -86: its failures held the new episode's walk by budget_lane 90-200 s per server)
        lane_walk = (int(s['fails'].get(tid) or 0) >= need or a.get('spare') is True) and a.get('do') == 'server' and (
            a.get('server') is None or a['server'] not in _walk_tried(s, tid, now, cfg)) and not a.get('spare_fix')  # a12-111: no walk
        wait = budget_of(s, tid, now, cfg, cfg['budget_lane'])
        if wait is not None and not S.decide('budget_lane', {'untried': lane_walk, 'wait': wait, 'ev': s['ev'],
                                                             'extra': {'tunnel': tid, 'server': a.get('server')}}, cfg)[0]:
            act['notes'].append({'code': C('OWN-BUDGET'), 'channel': c['id'], 'tunnel': tid, 'retry_at': wait,
                                 'rule': 'budget_lane'})
            continue
        a, held = gate(s, a, now, cfg, facts, 'lane' if lane_walk else False, False, model, tid)
        if held:
            act['notes'].append({'code': held['code'], 'channel': c['id'], 'tunnel': tid, 'retry_at': held['retry_at'],
                                 'rule': held.get('rule')})
            continue
        act.update(a)
        act.update({'channel': c['id'], 'tunnel': tid, 'optional': True})
        if a.get('recover') is True:  # a13-155: paced and voided like the pair's
            s.setdefault('rcv', {})[tid] = now
            s.setdefault('ttake', {})[a['server']] = now
        if a.get('spare_fix'):  # a12-111 lanespare: the repair leaves now - the next one waits the next step of ovpn_self_retry
            r = (s.get('sprep') or {}).get(tid)
            s.setdefault('sprep', {})[tid] = [(r[0] if r else 0) + 1, now]
        if a.get('signal') and t is not None:
            _mark_failed(s, tid, t.get('active'), now)  # a12-110 golden3 H-2: the slow server is a failed one for the walk memory
        return act, s
    return act, s


def _lane_walk_end(s, ch, tid, ov, facts, now, cfg):
    """a12-110 K110-3 (stand -109 lanes83 c9: lane c2 tried all 9 servers of t2, then «034 to=v2 lane=true» with no 159 / 073 - the walk end
    was never logged, the journal looked like the other protocol taken before the walk was over): the lane's walk end, said in the tick of
    its move to the other protocol, BEFORE the 034 (ov_main flushes the events right after decide_lanes). The lane twin of the pair's
    VPN-OWN-159: lane=<channel>; a WireGuard lane counts tried= (the servers of THIS walk), an OpenVPN lane names why= (the executor's
    wait code holding the rest, or tried) - its hosts are the executor's."""
    e = {'code': C('OWN-WALK-DONE'), 'tunnel': tid, 'lane': ch}
    if ov:
        w = (facts.get('ovpn_wait') or {}).get(tid) if isinstance(facts, dict) and isinstance(facts.get('ovpn_wait'), dict) else None
        e['why'] = w[0] if isinstance(w, list) and len(w) == 2 and isinstance(w[0], str) and _num(w[1]) and w[1] > now \
            else ov_end_why(facts, tid)  # a12-111 probewalk: + probe_dead
    else:
        e['tried'] = len(_walk_tried(s, tid, now, cfg))
    return e


def _host(model, tid):
    t = _by_id(model['tunnels'], tid)
    sv = _by_id(model['servers'], t['active']) if t else None
    return sv['host'] if sv else None


def _lane_member_repair(model, s, c, members, probes, now, cfg, skip, foreign_ok, facts, pair_tids=()):
    """a12-87 (stand -86 lanes83 c9): the second stage of a dead lane (its other_protocol on) whose own channel has nothing left and no
    member of the other protocol answers - the walk goes on INSIDE that member (the golden rule: every server of the protocol, then the
    other protocol): an OpenVPN member = its executor's next host (ovpn_next); a WireGuard member = its next server (the own country
    first, another one when the lane allows it). Before, nobody repaired a lane's spare member: once dead (a total outage) it stayed dead
    and the lane never left its dead protocol. One member at a time, asynchronous (the next ticks judge it; when it answers, the second
    stage moves the lane there). A member whose repair is in flight = wait (no restart of the dead carrier meanwhile, no VPN-OWN-073).
    A member that is also a pair member is the pair's business (its reserve maintenance), never repaired here.
    -> (action | None, member | None, waiting)"""
    ovnext = facts.get('ovpn_next') if isinstance(facts, dict) else None
    for m in members:
        if _held_out(c, m) or _probe(probes.get(m))[0] or m in pair_tids:
            continue
        if m in s['pending']:
            return None, None, True
        if _ovpn_lane(model, facts, m):
            ov_probe_req(facts, m)  # a12-111 probewalk: the dead spare's next untried hosts to the probe
            if ovnext[m] is True:
                return {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'server': None, 'async': True, 'other_country': False,
                        'spare': True}, m, False
            continue
        if _by_id(model['tunnels'], m) is None:
            continue
        sel = _lane_select(model, s, m, now, cfg, skip, walk_avoid(model, m), foreign_ok)
        if sel.get('code') == C('OWN-SERVER-CHANGE'):
            return {'do': 'server', 'code': C('OWN-LANE-OTHER-COUNTRY') if sel.get('other_country') else C('OWN-SERVER-CHANGE'),
                    'server': sel['to'], 'async': True, 'other_country': bool(sel.get('other_country')), 'spare': True}, m, False
    return None, None, False


def _spare_wait(n, cfg, facts, tid):
    """a12-111 lanespare: the n-th (1-based) wait of the rule ovpn_self_retry for OpenVPN member `tid` - the daemon's fact ovpn_retry {tid:
    [s...]} (the member's settings ovpn.self_retry, each step capped by its ovpn_fail_hold, like ov_ovpn.may_try), else the rule's own
    steps capped by the rule ovpn_soft_backoff; the rule switched off = 0 (as soon as the account's gap and pace allow)."""
    f = facts if isinstance(facts, dict) else {}
    steps = f['ovpn_retry'].get(tid) if isinstance(f.get('ovpn_retry'), dict) else None
    if not (isinstance(steps, list) and steps and all(_num(x) and x >= 0 for x in steps)):
        cap = S.val('ovpn_soft_backoff')
        cap = max(cap) if isinstance(cap, list) else cap
        steps = [min(x, cap) for x in S.val('ovpn_self_retry')]
    return S.next_wait('ovpn_self_retry', n, cfg, steps)


def _lane_spare_fix(model, s, members, probes, now, cfg, facts, pair_tids, need):
    """a12-111 lanespare (stand -110 01.12 07:41: the spare OpenVPN v2 of the lane c2 died, VPN-OWN-120, while the lane's WireGuard t2
    carried; _lane_member_repair runs only when the lane's ACTIVE member is dead, so nobody revived the spare for 1 h 43 min): the lane's
    active member is healthy and its spare OpenVPN member is dead (failures >= the lane's threshold) - the executor's next host for it
    (the same job as every OpenVPN repair). Paced like the calm retry of a lone host: the first repair ovpn_self_retry step 1 after it was
    first seen dead here, the next one step 2 after the last repair, ... (s['sprep'] {tid: [repairs, since]}; an answer clears it); the
    executor's own rules hold every login (ovpn_next: the login gap, the pace, the auth pause, the provider's session limit) and the lane's
    guards follow in decide_lanes (budget_lane, the account guards of gate - never the golden rule's override: this is no walk). A member
    of the pair is the pair's business (decide's reserve maintenance). -> (action | None, member | None, note | None)"""
    f = facts if isinstance(facts, dict) else {}
    ovnext = f.get('ovpn_next') if isinstance(f.get('ovpn_next'), dict) else {}
    rec = s.get('sprep') or {}
    out = (None, None, None)
    for m in members:
        if m in pair_tids or not _ovpn_lane(model, f, m):
            continue
        if _probe(probes.get(m))[0] or int(s['fails'].get(m) or 0) < need:
            rec.pop(m, None)  # it answers (or is not judged dead): a later death starts the count anew
            continue
        if out != (None, None, None):
            continue  # one spare at a time; the loop only clears the records of the others
        if m in s['pending']:
            out = (None, None, False)  # its repair is in flight (the job's answer resolves it)
            continue
        r = rec.get(m)
        if r is None:
            r = rec[m] = [0, now]  # first seen dead: the calm retry's clock starts
        at = r[1] + _spare_wait(r[0] + 1, cfg, f, m)
        if now < at:
            out = (None, None, {'code': C('OWN-OVPN-HOST-PAUSE'), 'tunnel': m, 'retry_at': at, 'rule': 'ovpn_self_retry'})
        elif ovnext.get(m) is True:
            out = ({'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'server': None, 'async': True, 'other_country': False,
                    'spare_fix': True}, m, None)
        else:
            w = f['ovpn_wait'].get(m) if isinstance(f.get('ovpn_wait'), dict) else None
            if isinstance(w, list) and len(w) == 2 and isinstance(w[0], str) and _num(w[1]) and w[1] > now:
                n = {'code': w[0], 'tunnel': m, 'retry_at': w[1]}
                if OVPN_WAIT_RULE.get(w[0]) is not None:
                    n['rule'] = OVPN_WAIT_RULE[w[0]]
                out = (None, None, n)
    if rec:
        s['sprep'] = rec
    else:
        s.pop('sprep', None)
    return out[0], out[1], out[2] if out[2] is not False else None


def _lane_select(model, s, tid, now, cfg, skip, avoid, foreign_ok, old=None):
    """The lane's next server: the ones the background check found alive first (its own country only), then the list order.
    a12-83 R82-06 (W1 for the lanes): old = the servers an EARLIER failure episode failed or blocked - never skipped by the walk of this
    one, they only go after every other server of the same country (the own country first: its old ones before another country)."""
    late = dict(skip, **{k: now + 1 for k in old or []})
    listed = ov_model.order_mode(model, 'wg', cfg['server_order']) == 'list'

    def sel_list(blocked, oc):
        """a12-111 F6 (Fable stage 4; owner 23.11 15:42 + Help «по списку GL - следующий по списку после отказавшего, в конце по кругу;
        это действует и в паре, и в полосах»): in the list order the lane goes on AFTER its active (failed) server with the wrap, like
        the pair's walk_pick (ov_model.ranked 'after') - before, select_server took the top of the list. Same filters as select_server."""
        sel = ov_model.select_server(model, tid, {'now': now, 'blocked': blocked, 'avoid_hosts': avoid, 'other_country': oc})
        t = _by_id(model.get('tunnels', []), tid)
        if listed and t is not None and sel.get('code') == C('OWN-SERVER-CHANGE') and not sel.get('other_country'):
            cands = ov_model.ranked(model, tid, {'now': now, 'blocked': blocked, 'avoid_hosts': avoid, 'after': t.get('active')})
            if cands and cands[0] != sel.get('to'):
                sel2 = ov_model.select_server(model, tid, {'now': now, 'blocked': blocked, 'avoid_hosts': avoid, 'target': cands[0]})
                if sel2.get('code') == C('OWN-SERVER-CHANGE'):
                    return sel2
        return sel
    pin = ov_model.pin_of(model, 'wg')  # a12-81
    if pin is not None:
        sel = ov_model.select_server(model, tid, {'now': now, 'blocked': late, 'avoid_hosts': avoid, 'target': pin})
        if sel.get('code') == C('OWN-SERVER-CHANGE'):
            return sel
    if cfg['warm'] == 'on' and ov_model.order_mode(model, 'wg', cfg['server_order']) != 'list':
        for sid in _fresh_live(s, now, cfg):
            sel = ov_model.select_server(model, tid, {'now': now, 'blocked': late, 'avoid_hosts': avoid, 'target': sid})
            if sel.get('code') == C('OWN-SERVER-CHANGE'):
                return sel
    if not old:
        return sel_list(skip, foreign_ok)
    # a12-87 (stand -86 lanes83 c9: a new episode began while every server was an old one - it took s15 again, failed 131 s before, ahead
    # of eight servers failed 25 min before): the old ones in walk_pick's order - the one failed the longest ago first, the last failed last
    failed = _failed_recent(s, tid, now, cfg)

    def old_t(k):
        return failed[k] if k in failed else (s['strikes'][k][1] if k in s['strikes'] else 0)
    by_age = sorted(old, key=lambda k: (old_t(k), k))
    sel = None
    for oc in ([False, True] if foreign_ok else [False]):
        sel = sel_list(late, oc)
        if sel.get('code') == C('OWN-SERVER-CHANGE'):
            return sel
        for k in by_age:
            sel2 = ov_model.select_server(model, tid, {'now': now, 'blocked': skip, 'avoid_hosts': avoid, 'target': k, 'other_country': oc})
            if sel2.get('code') == C('OWN-SERVER-CHANGE'):
                return sel2
        sel = sel_list(skip, oc)
        if sel.get('code') == C('OWN-SERVER-CHANGE'):
            return sel
    return sel


def _lane_old(s, tid, now, cfg):
    """a12-83 R82-06: the servers of lane tunnel `tid` failed or blocked BEFORE its current failure episode (none outside an episode)."""
    e = _episode(s, tid)
    if e is None:
        return []
    failed = _failed_recent(s, tid, now, cfg)
    out = [k for k, v in failed.items() if v < e]
    for k, v in s['blocked'].items():
        if _num(v) and v > now and not (k in s['strikes'] and s['strikes'][k][1] >= e) and not (k in failed and failed[k] >= e):
            out.append(k)
    return sorted(set(out))


def warm_note(st, sid, ok, now, cfg=None, secs=None):
    """The background check's result of server `sid`: True = a handshake (fresh live), False = silent (fresh dead: skipped
    for the window, NO strike, NO block), None = the probe was only STARTED (the storm guard's clock). -> st2"""
    s = _st(st)
    w = s.setdefault('warm', {})
    if ok is True:
        w.setdefault('ok', {})[sid] = now
        # the speed table moved only on real attempts: a spare that once failed stayed «30 s» while it answered every background check.
        # An answer faster than the score pulls it half way down; never up, never a new entry, the counts of real attempts stay
        r = (s.get('rank') or {}).get(sid)
        if _num(secs) and secs >= 0 and r and secs < r[2]:
            s['rank'][sid] = [r[0], r[1], math.floor((r[2] + float(secs)) / 2.0 * 100 + 0.5) / 100.0]
        # a12-82 W1: a handshake of the background check after a failure clears the «known bad» mark (the walk memory, the block, the
        # strikes): the server answers now.
        # a12-110 golden3 (decision 9, stage-2 ctl2 F1/X7): ... except the memory of an OPEN walk (a failure of this server inside the open
        # failure episode of its tunnel): a background answer never makes a server of the current round untried again (a repeat in the
        # round); that memory ends only with the round / the episode (failed_memory, a real success of the tunnel)
        ep = s.get('walk_ep') or {}
        keep = False
        for tid in list((s.get('failed_at') or {}).keys()):
            t0 = s['failed_at'][tid].get(sid)
            if _num(t0) and _num(ep.get(tid)) and t0 >= ep[tid]:
                keep = True
                continue
            s['failed_at'][tid].pop(sid, None)
            if not s['failed_at'][tid]:
                s['failed_at'].pop(tid)
        if 'failed_at' in s and not s['failed_at']:
            s.pop('failed_at')
        if not keep:
            for k in ('blocked', 'strikes', 'prob'):
                s[k].pop(sid, None)
    elif ok is False:
        w.setdefault('fail', {})[sid] = now
    else:
        w.setdefault('try', {})[sid] = now  # started (or abandoned): not tried again before warm_every
    w['last'] = now
    return s


RECOVER_PROBE_EVERY = 60  # s: a13-148 - one background check of a blocked server of a dead WireGuard member at most this often


def _recover_live(model, s, tid, now, cfg):
    """a13-148 (matrix 146/147 all_wireguard_blocked: after the block ended the OpenVPN member carried and the dead WireGuard member
    t1 made no attempt for ~3.5 min - every server of it was struck and BLOCKED by the outage, the test runs only while every member
    is dead, the walk skips blocked servers; Codex 147 r1 #5): the first server of dead WireGuard member `tid`'s list (its own
    countries, never a host another tunnel of ours uses, never its own active server) that is blocked now, answered the background
    check AFTER its last failure / strike, within walk_fresh s and still live, and is not voided by a failed take (test_void) - or None.
    Paced: one such attempt per member every RECOVER_EVERY s (rcv); the attempt is a take on an answer (ttake), so its failure voids
    the answers for test_void's growing step. a13-155: also the active tunnel of a dead lane (decide_lanes). Strikes, blocks and account guards stay; failed_at / blocked are never cleared here."""
    t = _by_id(model.get('tunnels', []), tid)
    ok = (s.get('warm') or {}).get('ok') or {}
    if t is None or t.get('kind', 'wg') != 'wg' or tid in s['pending'] or not ok:
        return None
    r = (s.get('rcv') or {}).get(tid)
    if _num(r) and 0 <= now - r < RECOVER_EVERY:
        return None
    fa = (s.get('failed_at') or {}).get(tid) or {}
    tv = s.get('tvoid') or {}
    for x in ov_model.ranked(model, tid, {'now': now, 'blocked': {}, 'avoid_hosts': walk_avoid(model, tid)}):
        o, b = ok.get(x), s['blocked'].get(x)
        if x == t.get('active') or not _num(o) or not (0 <= now - o < cfg['walk_fresh']) or not (_num(b) and b > now):
            continue
        st_ = s['strikes'].get(x)
        last = max(fa.get(x) if _num(fa.get(x)) else 0, st_[1] if isinstance(st_, list) and len(st_) == 2 and _num(st_[1]) else 0)
        if o > last and warm_state(s, x, now, cfg) == 'live' and not (x in tv and tv[x][1] > now):
            return x
    return None


def _recover_pick(model, s, now, cfg, w):
    """a13-148 (Codex 148 r1 #1; matrix all_wireguard_blocked): while another member CARRIES a pair, its dead WireGuard member gets no
    background check (warm_pick waits for every tunnel without failures; the continuous test runs only while every member is dead), so
    recover_live never saw an answer after the outage. -> {'tunnel', 'server', 'recover': True} of the first ranked BLOCKED server of such
    a member (never its own active server, never a host another tunnel of ours uses) not checked within RECOVER_PROBE_EVERY s - or None.
    The probe is a handshake on the throw-away interface (no traffic, no login); the global storm gap WARM_GAP paces all probes.
    a13-155 (MT6000 25.12: the Ukrainian line stood 776, 458 and 426 s): a dead lane's own active WireGuard tunnel too - after one silent
    round every server of it is blocked for ~30 min, and only the restart of the LAST one was tried, once per restart_every (300 s)."""
    need = cfg['fails_needed']
    pair = {m for c in model.get('channels', []) if c.get('role') == 'pair' for m in c.get('members') or []}  # their search is the pair's own
    best = None  # Codex 148 r2 #2: the LEAST recently checked eligible server (never checked first; rank, then member order break ties)
    for c in model.get('channels', []):
        a, lane = c.get('active'), c.get('role') == 'lane'
        if (lane and a in pair) or (not lane and c.get('role') != 'pair'):
            continue
        if not isinstance(a, str) or (int(s['fails'].get(a) or 0) >= need) != lane:
            continue
        for mi, m in enumerate([a] if lane else c.get('members') or []):
            t = _by_id(model.get('tunnels', []), m)
            if (m == a and not lane) or t is None or t.get('kind', 'wg') != 'wg' or int(s['fails'].get(m) or 0) < need:
                continue
            for ri, x in enumerate(ov_model.ranked(model, m, {'now': now, 'blocked': {}, 'avoid_hosts': walk_avoid(model, m)})):
                b = s['blocked'].get(x)
                tv = (s.get('tvoid') or {}).get(x)
                if x == t.get('active') or not (_num(b) and b > now) or (tv and tv[1] > now):  # a13-155 (Codex 155-04): its answer is void now
                    continue
                seen = [v for v in ((w.get('ok') or {}).get(x), (w.get('fail') or {}).get(x), (w.get('try') or {}).get(x)) if _num(v)]
                last = max(seen) if seen else None
                if last is None or now - last >= RECOVER_PROBE_EVERY or now < last:
                    k = (0 if last is None or now < last else 1, last if last is not None and now >= last else 0, ri, mi)
                    if best is None or k < best[0]:
                        best = (k, {'tunnel': m, 'server': x, 'recover': True})
    return best[1] if best else None


def _warm_busy(model, s, need, prov=None):
    """a13-160: is a repair of what carries under way? Only the pair's carrier, and a WireGuard lane not yet declared dead (a dead
    one is _recover_pick's). A tunnel that carries nothing never stops the checks: a13-159 stand 28.12, an OpenVPN lane refused
    at login counted 16855 failures and no spare WireGuard server was checked for 7 hours.
    A reserve provider's tier keeps its own counters (st['prov']): its pending restart waits too (a check of another port of the
    same peer would take the server's replies away). A lane is declared dead up to one failure later (a «stable» one)."""
    tiers = [x for x in (prov.values() if isinstance(prov, dict) else ()) if isinstance(x, dict) and isinstance(x.get('fails'), dict)]
    if any(x.get('pending') for x in tiers):
        return True
    for c in model.get('channels', []):
        tid = c.get('active')
        n = max([int(s['fails'].get(tid) or 0)] + [int(x['fails'].get(tid) or 0) for x in tiers])
        if n and c.get('role') == 'pair':
            return True
        t = _by_id(model.get('tunnels', []), tid)
        if t is not None and t.get('kind', 'wg') == 'wg' and 0 < n <= need:
            return True
    return False


def warm_pick(model, st, now, cfg=None, facts=None):
    """The next spare server to probe in the background -> {'tunnel', 'server'} | None (see the header). One at a time: the
    caller probes it (a throw-away interface, a handshake) and answers warm_note. Only WireGuard carriers (model tunnels): an
    OpenVPN tunnel is never probed."""
    cfg = _cfg(cfg)
    s = _st(st)
    f = facts if isinstance(facts, dict) else {}
    if cfg['warm'] != 'on' or cfg['server_first'] != 'on' or f.get('late') is True or f.get('no_penalty') is True:
        return None
    w = s.get('warm') or {}
    if _num(w.get('last')) and 0 <= now - w['last'] < WARM_GAP:
        return None
    if s['wan'] != 'up' or s['pending'] or s['check'] is not None or s['nopen']:
        return None
    sessions = f.get('sessions')
    if not _num(sessions) or cfg['account_sessions'] - cfg['sessions_others'] - sessions < 2:
        return None  # the account budget: two free sessions or nothing (one stays for a real change)
    rec = _recover_pick(model, s, now, cfg, w)  # a13-148 (Codex 148 r1 #1): the dead WireGuard member's blocked servers, behind a carrier
    if rec is not None:
        return rec
    if _warm_busy(model, s, cfg['fails_needed'], (st or {}).get('prov')) or any(now - t < 60 for t in s['att']):
        return None
    every = _wcfg(cfg)[1]
    skip = _skip(s, now, cfg)
    seen = []
    for c in model.get('channels', []):
        tid = c.get('active')
        t = _by_id(model.get('tunnels', []), tid)
        if t is None or tid in seen or t.get('kind', 'wg') != 'wg':
            continue
        seen.append(tid)
        avoid = [h for h in (_host(model, o['id']) for o in model['tunnels'] if o['id'] != tid) if h]
        chosen = []
        for _ in range(int(cfg['warm_best'])):
            blocked = dict(skip)
            for x in chosen:
                blocked[x] = now + 1
            sel = ov_model.select_server(model, tid, {'now': now, 'blocked': blocked, 'avoid_hosts': avoid})
            if sel.get('code') != C('OWN-SERVER-CHANGE'):
                break
            chosen.append(sel['to'])
        for sid in chosen:
            seen_at = [v for v in ((w.get('ok') or {}).get(sid), (w.get('fail') or {}).get(sid), (w.get('try') or {}).get(sid))
                       if _num(v)]
            last = max(seen_at) if seen_at else None
            if last is None or now - last >= every or now < last:
                return {'tunnel': tid, 'server': sid}
    return None


def _leave_member(model, mine, tid, probes, s, now, cfg, lanes_cfg, gone=None):
    """The member a leaving tunnel's channel moves to (make-before-break): it answers, no switch hold, inside a held country, not leaving
    itself (a12-89: `gone` / _gone); a lane only when it may use the other protocol or its member has no server left.
    -> (channel, member) | (None, None)"""
    for c in mine:
        x = (lanes_cfg or {}).get((c.get('targets') or {}).get('set')) or {}
        if c.get('role') == 'lane' and x.get('other_protocol') is not True and ov_model.member_live(model, c, tid):
            continue
        for m in c.get('members') or []:
            u = s['switch_fail'].get(m)
            # a13-137 C5: a fresh active answer for every LAN move (never a passive «ok» / a stale site answer)
            if m == tid or not _probe(probes.get(m))[0] or not _fresh_answer(probes, m) or (_num(u) and u > now and S.active('switch_hold', cfg)) or _held_out(c, m) \
                    or _gone(model, {'gone': gone}, m):
                continue
            return c, m
    return None, None


def decide_leave(model, st, probes, now, cfg=None, lanes_cfg=None, wan=None, facts=None, gone=None):
    """a12-81: the owner switched off / removed / took out of the line the server a tunnel stands on (gone = the tunnel ids: ov_model.leaving
    for WireGuard, the executor's current host for OpenVPN). Called only when decide() has nothing to do: the traffic goes on, so it is the
    NORMAL change, never an emergency. A carrier: the next server of the owner's walk, make-before-break with a required handshake (each
    one once; a failed one leaves the traffic where it is); none left -> its channel moves to a member that answers (VPN-OWN-034; a lane
    only when it may use the other protocol or its member has no server left at all). A reserve: the next server at once (asynchronous).
    The account guards hold an attempt (nothing is down). -> (action like decide_lanes, st2)
    An OpenVPN carrier of the pair changes its host break-before-make (one session per login): with the bridge on the LAN goes through the
    other member first (VPN-OWN-175), the host changes behind it, decide() brings the LAN back after BRIDGE_CONFIRM s of answers."""
    cfg = _cfg(cfg)
    s = _st(st)
    f = facts if isinstance(facts, dict) else {}
    probes = probes if isinstance(probes, dict) else {}
    act = {'do': 'none', 'code': C('OWN-PLAN-NOOP'), 'leave': True, 'notes': []}
    gone_all = list(gone or [])  # a12-89: every leaving tunnel (the bridge narrows `gone` below), never a target of the leave
    br = s.get('bridge')
    if br is not None:  # only the walked member itself may change its host behind the bridge
        gone = [x for x in gone or [] if x == br['from']]
    if wan is False or f.get('late') is True or not gone:
        return act, s
    chans = model.get('channels', [])
    first = [c['active'] for c in chans if c.get('role') == 'pair']
    for tid in [x for x in first if x in gone] + [x for x in gone if x not in first]:
        if tid in s['pending']:
            continue
        mine = [c for c in chans if c.get('active') == tid]
        if not mine and not any(tid in (c.get('members') or []) for c in chans):
            continue
        ov = any(e.get('id') == tid for e in ov_import.ov_entries(model))
        if ov:
            a = {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'tunnel': tid, 'server': None} \
                if (f.get('ovpn_next') or {}).get(tid) is True else None
        else:
            avoid = [h for h in (_host(model, o['id']) for o in model['tunnels'] if o['id'] != tid) if h]
            to, _fresh, _left = walk_pick(model, s, tid, now, cfg, _skip(s, now), avoid, False, bool(mine), True)  # a12-98: live first
            a = {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'tunnel': tid, 'server': to} if to else None
            lane = next((c for c in mine if c.get('role') == 'lane'), None)
            x = (lanes_cfg or {}).get((lane.get('targets') or {}).get('set')) if lane is not None else None
            if a is None and isinstance(x, dict) and x.get('other_country') is True and x.get('character') != 'stable':
                # nothing left at home and the lane may use another country: the same make-before-break change there
                blocked = dict(_skip(s, now), **{k: now + 1 for k in _failed_recent(s, tid, now, cfg)})
                sel = ov_model.select_server(model, tid, {'now': now, 'blocked': blocked, 'avoid_hosts': avoid, 'other_country': True})
                if sel.get('code') == C('OWN-SERVER-CHANGE'):
                    a = {'do': 'server', 'code': C('OWN-LANE-OTHER-COUNTRY') if sel.get('other_country') else C('OWN-SERVER-CHANGE'),
                         'tunnel': tid, 'server': sel['to'], 'other_country': bool(sel.get('other_country'))}
        if a is not None and ov and br is None and cfg['bridge'] == 'on' and mine and mine[0].get('role') == 'pair':
            for m in mine[0].get('members') or []:
                u = s['switch_fail'].get(m)
                if m != tid and _probe(probes.get(m))[0] and _fresh_answer(probes, m) and \
                        not (_num(u) and u > now and S.active('switch_hold', cfg)) and not _held_out(mine[0], m) and not _gone(model, {'gone': gone_all}, m):  # a12-91 (Nano n89laneoff X1)
                    act.update({'do': 'switch', 'code': C('OWN-BRIDGE'), 'channel': mine[0]['id'], 'tunnel': m, 'from': tid, 'lane': False,
                                'from_primary': mine[0].get('primary') == tid, 'bridge': 'start'})
                    return act, s
        if a is not None and ov and mine and _held_out(mine[0], tid) and \
                _leave_member(model, mine, tid, probes, s, now, cfg, lanes_cfg, gone_all)[1] is not None:
            # a12-83 R82-01: the OpenVPN carrier stands outside its held country and no bridge started: a member that answers at home takes
            # the channel make-before-break - never the break-first host change of the working carrier while home is reachable that way
            a = None
        if a is not None:
            a, held = gate(s, a, now, cfg, f, False, False, model)
            if held:
                act['notes'].append({'code': held['code'], 'tunnel': tid, 'retry_at': held['retry_at'], 'rule': held.get('rule')})
                continue
            if br is not None and tid in s['stats']:
                s['stats'][tid]['ok_since'] = None  # the proof of the way back is made by the NEW host only
            if br is not None:
                br.pop('up', None)  # a12-84 F83-05: the calm window too
            a.update({'channel': mine[0]['id'] if mine else None, 'async': True, 'wait': bool(mine), 'all_dead': False})
            act.update(a)
            return act, s
        c, m = _leave_member(model, mine, tid, probes, s, now, cfg, lanes_cfg, gone_all)
        if m is not None:
            act.update({'do': 'switch', 'code': C('OWN-CHANNEL-SWITCH'), 'channel': c['id'], 'tunnel': m, 'from': tid,
                        'lane': c.get('role') == 'lane', 'from_primary': c.get('primary') == tid})
            return act, s
        # a12-89 (Fable -88 F88-01, stand -88 o6: the reserve t2 stood on the switched-off s18 for minutes without one word): no server to
        # change to now (every other one blocked / failed, no member to move to) - said, never silent (VPN-OWN-013 leave=true, once);
        # the traffic stays where it is, the next tick tries again (a block that ends frees a server)
        act['notes'].append({'code': C('OWN-SERVER-EXHAUSTED'), 'tunnel': tid, 'retry_at': _retry(s, now)})
    return act, s


def hold_out(st):
    """a12-82: {channel id: k} - the channels the controller let leave their held country and how many countries of their leave order
    they may use now (the `out` of ov_model.hold_view)."""
    h = st.get('hold') if isinstance(st, dict) and isinstance(st.get('hold'), dict) else {}
    return {c: int(v['k']) if _num(v.get('k')) and v['k'] >= 1 else 1 for c, v in h.items() if isinstance(v, dict) and _num(v.get('out'))}


def _hold_exhausted(model, s, c, mem, now, cfg, f):
    """a12-82: no server of the held country is left to try for channel `c` (members `mem`, the hold_view model): no attempt in flight,
    no member answering inside the country, no untried server (WireGuard: not failed within failed_memory and not blocked; OpenVPN: an
    untried host may log in or waits for the login pace). a13-150 F13: like the end of the walk everywhere else (ov_provctl.exhausted) - the
    later rounds of an OpenVPN member (ovpn_untried False: one of its hosts always waits for the login gap) and a refused account are no
    wait: with three hosts or more the leave after N minutes never came."""
    nx = f.get('ovpn_next') if isinstance(f.get('ovpn_next'), dict) else {}
    wt = f.get('ovpn_wait') if isinstance(f.get('ovpn_wait'), dict) else {}
    un = f.get('ovpn_untried') if isinstance(f.get('ovpn_untried'), dict) else {}
    for m in mem:
        if m in s['pending']:
            return False
        x = s['stats'].get(m) or {}
        if m != c.get('active') and not _held_out(c, m) and int(s['fails'].get(m) or 0) == 0 and x.get('ok_since') is not None:
            return False
        if _by_id(model.get('tunnels', []), m) is not None:
            # Nano n82hold X3: the SAME candidates as the walk (walk_skip / walk_avoid / walk_pick): a server on a host another tunnel
            # occupies, or a cooling one, is no candidate - before, it kept the country «not exhausted» forever (no leave after N min)
            if walk_pick(model, s, m, now, cfg, walk_skip(s, m, now), walk_avoid(model, m), True, True)[0] is not None:
                return False
        elif un.get(m) is not False and (nx.get(m) is True or (isinstance(wt.get(m), list) and len(wt[m]) == 2
                                                               and OVPN_WAIT_RULE.get(wt[m][0]) in PACE_RULES)):
            return False
    return True


def _hold_home(model, s, c, mem, carrier, cc, now, cfg, cur):
    """a12-83 R82-01 (owner: back home only when home is CONFIRMED alive, never a break-first change into a dead country): True when the
    held country `cc` of channel `c` answers without touching the working carrier: a member of `mem` other than the carrier answers
    standing inside the country (the bridge / the make-before-break switch goes there), the background check found a server of the
    country alive (a WireGuard member), or the WireGuard carrier itself still has an untried server there (its change is
    make-before-break with a required handshake: a failed attempt leaves the traffic where it works). An OpenVPN carrier changes its host
    break-before-make: for it only a member at home or the background check confirm."""
    srv = {x['id']: x for x in model.get('servers', []) if isinstance(x, dict)}
    for m in mem:
        x = s['stats'].get(m) or {}
        up = m != carrier and int(s['fails'].get(m) or 0) == 0 and x.get('ok_since') is not None
        t = _by_id(model.get('tunnels', []), m)
        if t is None:
            if up and cur.get(m) == cc:
                return True
            continue
        if up and (srv.get(t.get('active')) or {}).get('country') == cc:
            return True
        tried = _failed_recent(s, m, now, cfg)
        skip = _skip(s, now)
        # a12-110 golden3 (decision 9): a background answer confirms home even for a server whose walk memory / block the open round keeps
        # (warm_note no longer clears them inside an open episode); an untried carrier server only when it is not blocked / cooling
        for sid in ov_model.ranked(model, m, {'now': now, 'blocked': {}, 'avoid_hosts': walk_avoid(model, m)}):
            if (srv.get(sid) or {}).get('country') != cc:
                continue
            w = warm_state(s, sid, now, cfg)
            if w == 'live' or (m == carrier and sid not in tried and w != 'dead' and not (_num(skip.get(sid)) and skip[sid] > now)):
                return True
    return False


def _hold_mem(c, carrier, lane, x):
    """The members a held channel may move to: the pair - every member; a lane - only with its other-protocol setting."""
    return [carrier] + [m for m in c.get('members') or [] if m != carrier and (not lane or x.get('other_protocol') is True)]


def _hold_done(model, s, rs, c, mem, now, cfg, f, cc, out):
    """the held country has no server left to try (_hold_exhausted). a13-150 F2: with the LAN on the reserve provider (`rs` = its state) its
    members too, before the leave only its servers inside the country"""
    if rs is None:
        return _hold_exhausted(model, s, c, mem, now, cfg, f)
    if not _hold_exhausted(model, s, c, c.get('members') or [], now, cfg, f):
        return False
    rmem = c['reserve']['members']
    if out:
        return _hold_exhausted(model, rs, c, rmem, now, cfg, f)
    cur = f.get('ovpn_country') if isinstance(f.get('ovpn_country'), dict) else {}
    srv = {x['id']: x for x in model.get('servers', []) if isinstance(x, dict)}
    at = {t['id']: (srv.get(t.get('active')) or {}).get('country') for t in model.get('tunnels', []) if t.get('id') in rmem}
    home = [e.get('id') for e in model.get('openvpn') or [] if isinstance(e, dict) and e.get('countries') == [cc]]
    m2 = dict(model, tunnels=[dict(t, countries=[cc]) if t.get('id') in at else t for t in model.get('tunnels', [])])
    c2 = dict(c, hold_out=[m for m in rmem if at.get(m, cur.get(m)) != cc])
    return _hold_exhausted(m2, rs, c2, [m for m in rmem if m in at or m in home], now, cfg, f)


def hold_track(model, st, now, wan=None, cfg=None, lanes_cfg=None, facts=None):
    """a12-82 (owner 26.11 «Держать страну»): the wait of every channel that holds its country, once per tick after decide() (model = the
    hold_view model). -> st2 with the events in st2['ev'] (VPN-OWN-194/195/196). The record ctl.json hold {channel: {'cc' the held
    country, 'since' the wait began (the carrier is dead AND the country exhausted), 'pz' WAN-down seconds inside the wait, 'wd' the WAN is
    down since, 'out' the channel was let leave at, 'away' the carrier answers outside the country since}}:
    - waiting `after` minutes (WAN-down time never counts: VPN-OWN-060 = no verdict) with the owner's «leave» on -> out, k = 1
      (VPN-OWN-195 to=<the first country of the leave order>): hold_view lets that country in; exhausted there too -> k + 1 (VPN-OWN-195
      to=<the next one>) - the order of the list holds for every move, the bridge included (an empty order = any country at once);
    - the carrier answers inside the country again -> VPN-OWN-196, the record goes;
    - the carrier answers outside it after the leave: `return_after` s later (the pair: the setting return_after; a lane: its own
      return_after, 0 = never) out ends ONLY when home is confirmed alive (a12-83 R82-01, _hold_home: a member answering inside the
      country, a live background check, or an untried home server of a WireGuard carrier; else VPN-OWN-260 once and the leave stays) -
      hold_view narrows again and the carrier leaves by the NORMAL change (ov_ctl.decide_leave, make-before-break: a working carrier is
      never cut; an OpenVPN carrier goes through the bridge or a member at home, never a break-first host change into a dead country);
    - a13-150 F11: «answers» = a probe answered since the last change of its server (never the counters a server change starts anew, never
      the passive liveness of a fresh handshake). A carrier not proven alive inside its open failure episode is still dead (a server that
      shakes hands but passes no data is changed in the very tick of its verdict, its counter is 0 again when this function looks);
      otherwise a carrier neither dead nor proven alive changes nothing in a running record;
    - a13-150 F1 / F2: with the LAN on the reserve provider the carrier is judged by that tier's own state (prov.rst); a leave does not end
      there by the clock - the way home is the provider level's (a main member answering inside the country takes the LAN);
    - the owner switches the hold off -> the record goes; another country -> a new wait; another N / leave -> compared at once.
    facts: 'ovpn_next', 'ovpn_wait' (as decide), 'ovpn_country' {OpenVPN member: the country of its current host}, 'late'."""
    cfg = _cfg(cfg)
    s = _st(st)
    f = facts if isinstance(facts, dict) else {}
    cur = f.get('ovpn_country') if isinstance(f.get('ovpn_country'), dict) else {}
    lc = lanes_cfg if isinstance(lanes_cfg, dict) else {}
    rec = s.get('hold') or {}
    keep = {}
    for c in model.get('channels', []):
        h = ov_model.hold_of(c)
        if h is None:
            continue
        r = rec.get(c['id'])
        r = dict(r) if isinstance(r, dict) and r.get('cc') == h['country'] else {'cc': h['country']}
        if wan is False:
            if _num(r.get('since')) and not _num(r.get('wd')):
                r['wd'] = now
        elif f.get('late') is not True:
            if _num(r.get('wd')):
                r['pz'] = (r.get('pz') or 0) + max(0, now - r['wd'])
                r.pop('wd')
            lane = c.get('role') == 'lane'
            x = lc.get((c.get('targets') or {}).get('set')) if lane else None
            x = x if isinstance(x, dict) else {}
            ch = x.get('character') if x.get('character') in ('normal', 'stable', 'fast') else 'normal'
            need = max(2 if lane and ch == 'fast' else 1,  # a12-113 A MED-3 (owner 02.12 16:16): «fast» >= 2
                       cfg['fails_needed'] + ((1 if ch == 'stable' else (-1 if ch == 'fast' else 0)) if lane else 0))
            carrier = c.get('active')
            ev = {'channel': c['id'], 'country': h['country']}
            pv = s.get('prov') if isinstance(s.get('prov'), dict) else {}
            onres = not lane and isinstance(c.get('reserve'), dict) and carrier in (c['reserve'].get('members') or [])
            rs = _st(pv.get('rst')) if onres else None
            t0 = rs if onres else s
            proven = _num((t0['stats'].get(carrier) or {}).get('ok_since')) and carrier not in (t0.get('pas') or {}) and carrier not in t0['pending']
            if lane and ch == 'stable':  # the character «Стабильная» never leaves its country (as before): no leave, whatever the setting
                h = dict(h, leave=False)
            dead = int(t0['fails'].get(carrier) or 0) >= need
            if dead or (not proven and _num((t0.get('walk_ep') or {}).get(carrier))):
                if dead:
                    r.pop('away', None)
                    r.pop('hw', None)
                if not _num(r.get('since')):
                    if _hold_done(model, s, rs, c, _hold_mem(c, carrier, lane, x), now, cfg, f, h['country'], _num(r.get('out'))):
                        r['since'], r['pz'] = now, 0
                        s['ev'].append(dict(ev, code=C('OWN-HOLD-WAIT'), **({'minutes': h['after']} if h['leave'] else {})))
                lo = ov_model.leave_order(model, c)
                if not h['leave']:
                    r.pop('out', None)
                    r.pop('k', None)
                elif _num(r.get('since')) and not _num(r.get('out')) and now - r['since'] - (r.get('pz') or 0) >= h['after'] * 60:
                    r['out'], r['k'] = now, 1
                    s['ev'].append(dict(ev, code=C('OWN-HOLD-LEFT'), minutes=h['after'], to=lo[0] if lo else 'any'))
                elif _num(r.get('out')) and r['out'] < now and (r.get('k') or 1) < len(lo) and \
                        _hold_done(model, s, rs, c, _hold_mem(c, carrier, lane, x), now, cfg, f, h['country'], True):
                    r['k'] = int(r.get('k') or 1) + 1  # the countries let so far are exhausted too: the next one of the list
                    s['ev'].append(dict(ev, code=C('OWN-HOLD-LEFT'), minutes=h['after'], to=lo[r['k'] - 1]))
            elif proven or not any(_num(r.get(k)) for k in HOLD_TIMES):
                t = _by_id(model.get('tunnels', []), carrier)
                sv = _by_id(model.get('servers', []), t.get('active')) if t is not None else None
                cc = (sv or {}).get('country') if t is not None else cur.get(carrier)
                if cc == h['country']:
                    if any(_num(r.get(k)) for k in ('since', 'out', 'away')):
                        s['ev'].append(dict(ev, code=C('OWN-HOLD-BACK')))
                    r = {'cc': h['country']}
                else:
                    r.pop('since', None)
                    r.pop('pz', None)
                    if not _num(r.get('away')):
                        r['away'] = now
                    ra = x.get('return_after') if lane else cfg['return_after']
                    due = _num(r.get('out')) and _num(ra) and ra > 0 and now - r['away'] >= ra and not onres
                    if due and h['leave'] and not _hold_home(model, s, c, _hold_mem(c, carrier, lane, x), carrier, h['country'], now,
                                                             cfg, cur):
                        # a12-83 R82-01: the return delay is over but nobody at home is confirmed alive - the leave stays (the working
                        # foreign server is never dropped for a home attempt that cannot succeed; before: ~2 min on / N+2 min off)
                        if not _num(r.get('hw')):
                            r['hw'] = now
                            s['ev'].append(dict(ev, code=C('OWN-HOLD-HOME-DEAD'), seconds=int(now - r['away'])))
                    elif _num(r.get('out')) and (not h['leave'] or due):
                        r.pop('out')
                        r.pop('k', None)
                        r.pop('hw', None)
        if len(r) > 1:
            keep[c['id']] = r
    if keep:
        s['hold'] = keep
    else:
        s.pop('hold', None)
    return s


def blocked_for(st, sid, now):
    u = _st(st)['blocked'].get(sid)
    return u - now if _num(u) and u > now else 0


def prune(st, now, cfg=None):
    """Drop what ended (the state file stays small): blocks, forgotten strikes, budget entries out of the window;
    stage A: skips that ended, silent seconds forgotten, attempts older than a minute, probation of forgotten strikes."""
    cfg = _cfg(cfg)
    s = _st(st)
    s['blocked'] = {k: v for k, v in s['blocked'].items() if _num(v) and v > now}
    s['strikes'] = {k: v for k, v in s['strikes'].items() if now - v[1] < cfg['strike_forget']}
    s['opt'] = {k: [t for t in v if now - t < cfg['budget_window']] for k, v in s['opt'].items()}
    s['opt'] = {k: v for k, v in s['opt'].items() if v}
    s['switch_fail'] = {k: v for k, v in s['switch_fail'].items() if v > now}
    s['cool'] = {k: v for k, v in s['cool'].items() if v > now}
    s['silent'] = {k: v for k, v in s['silent'].items() if now - v[1] < cfg['silent_forget']}
    s['att'] = [t for t in s['att'] if now - t < 60]
    s['cdead'] = {k: v for k, v in s['cdead'].items() if v <= now}
    s['prob'] = {k: v for k, v in s['prob'].items() if k in s['strikes']}
    if s.get('failed_at'):  # a12-72e FIX: failures older than failed_memory are forgotten (untried again)
        fa = {}
        for tid, x in s['failed_at'].items():
            y = {k: v for k, v in x.items() if 0 <= now - v < cfg['failed_memory']}
            if y:
                fa[tid] = y
        if fa:
            s['failed_at'] = fa
        else:
            s.pop('failed_at')
    if s.get('warm'):  # the background check's memory: answers older than twice the window are forgotten
        keep = 2 * _wcfg(cfg)[0]
        for k in ('ok', 'fail', 'try'):
            x = {a: b for a, b in (s['warm'].get(k) or {}).items() if 0 <= now - b < keep}
            if x:
                s['warm'][k] = x
            else:
                s['warm'].pop(k, None)
        if _num(s['warm'].get('last')) and not 0 <= now - s['warm']['last'] < keep:
            s['warm'].pop('last')
        if not s['warm']:
            s.pop('warm')
    if _num(s.get('bridge_end')) and not 0 <= now - s['bridge_end'] < cfg['walk_fresh']:  # a12-95: needed only within walk_fresh
        s.pop('bridge_end')
    if s.get('walk_ep'):  # a12-82 W1: an episode older than the walk memory means nothing any more
        # a12-95 F95G-02: ... unless its member is still dead - the episode lasts while it is dead (a new one would make every host fresh)
        # a12-96 (ov_persist): ... or while its keep runs (ep_keep: after a restore from flash, the WAN back, a late tick - the failure
        # counters start anew then, the member's death is counted again within EP_KEEP s)
        # a12-110 golden3 X2: «dead» by the tunnel's own threshold - a lane of character fast is dead one failure sooner (ep_need)
        ek = s.get('ep_keep') or {}
        en = s.get('ep_need') or {}
        s['walk_ep'] = {k: v for k, v in s['walk_ep'].items() if 0 <= now - v < cfg['failed_memory']
                        or (0 <= now - v and int(s['fails'].get(k) or 0) >= en.get(k, cfg['fails_needed']))
                        or (0 <= now - v and _num(ek.get(k)) and ek[k] > now)}
        if not s['walk_ep']:
            s.pop('walk_ep')
    if s.get('ep_need'):  # a12-110 golden3 X2: a threshold means something only with its episode
        s['ep_need'] = {k: v for k, v in s['ep_need'].items() if k in (s.get('walk_ep') or {})}
        if not s['ep_need']:
            s.pop('ep_need')
    if s.get('ep_keep'):  # a12-96: a keep ends with its time or with its episode
        s['ep_keep'] = {k: v for k, v in s['ep_keep'].items() if v > now and k in (s.get('walk_ep') or {})}
        if not s['ep_keep']:
            s.pop('ep_keep')
    if s.get('ep_ans'):  # a12-96 OG2-06: the last answer means something only inside its episode
        s['ep_ans'] = {k: v for k, v in s['ep_ans'].items() if k in (s.get('walk_ep') or {})}
        if not s['ep_ans']:
            s.pop('ep_ans')
    if s.get('tvoid'):  # a12-112 H1: the void's growth is remembered failed_memory s after it ended
        s['tvoid'] = {k: v for k, v in s['tvoid'].items() if now - v[1] < cfg['failed_memory']}
        if not s['tvoid']:
            s.pop('tvoid')
    if s.get('ttake'):  # a12-112 F3: a take on an answer means something as long as the walk memory
        s['ttake'] = {k: v for k, v in s['ttake'].items() if 0 <= now - v < cfg['failed_memory']}
        if not s['ttake']:
            s.pop('ttake')
    if s.get('sprep'):  # a12-111 lanespare: the calm retry of a dead spare ends with its death (an answer resets its failures)
        s['sprep'] = {k: v for k, v in s['sprep'].items() if int(s['fails'].get(k) or 0) > 0}
        if not s['sprep']:
            s.pop('sprep')
    if s.get('brh'):  # a12-82 L2: the bridge history only as long as a window of the limiter needs it
        keep = max(cfg['bridge_window'], cfg['bridge_flap_window'])
        s['brh'] = [x for x in s['brh'] if 0 <= now - x[0] < keep]
        if not s['brh']:
            s.pop('brh')
    if s['check'] is not None and not s['check']['suspect'] and now - s['check']['t'] >= cfg['silent_forget']:
        s['check'] = None  # a check that never ran (its target could not be started) expires
    elif s['check'] is not None and s['check']['suspect'] and now - s['check']['t'] >= cfg['strike_forget']:
        s['check'] = None  # Nano a85135b3 X5: a suspect verdict is forgotten like a strike (an hour), never forever
    return s
