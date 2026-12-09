# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 shadow (owner 30.11 ~15:35, rule «science observer always on»): the SCIENCE SHADOW of the failure detector
(pure functions, no I/O). Lua twin: lua/ov_shadow.lua (shared cases tests/test_ov_shadow111.py + tests/ov_driver_shadow111.lua).

READ ONLY: the shadow runs alternative detectors on the SAME probe stream the production detector judges (the probes of ov_ctl.decide,
after ov_health.adjust - a failed probe with transport rx counts as answered there and here), and the production verdicts of the same
tick (act['dead_now'] of ov_ctl.decide). It never changes a probe, a state or a decision: its only outputs are its own statistics.
Every method holds an ALARM per tunnel (says «dead»); a rising edge is a detection attempt and is compared with the production verdict:
  hit   the production verdict on the same tunnel came within MATCH s of the alarm (either order): lead = t(verdict) - t(alarm), + = the
        method was EARLIER than production, - = later (deciseconds in the records, seconds on the page)
  fa    a false alarm: the method said «dead» and production saw no failure within MATCH s after it while the alarm ended (or within
        HOLD_MAX s while it holds) - the tunnel answered production's probes, the traffic worked
  miss  production declared the tunnel dead and the method raised no alarm within MATCH s around it
Several alarms of one method within MATCH s of a waiting alarm are one detection attempt (the first counts).
Methods (integer arithmetic only, so both twins agree to the bit):
  prod        the production rule re-implemented independently: fails_needed failed probes in a row (txnorx: dead at once) - the BASELINE;
              it must agree with production (det = verdicts, lead 0): any difference is shown, never hidden
  kofn        K of the last N probes failed (3 of 5); clears when fewer than K of the last N failed
  ewma        exponentially weighted loss (weight 0.4 per probe, per mille): alarm at >= 600, clear below 300 (hysteresis)
  cusum_loss  Bernoulli CUSUM over lost probes (P0 1 % healthy, P1 50 %, H 8 - the constants of the «GL + Auto» CUSUM, cusum.py), in
              milli units: S <- max(0, S + 3912 lost / - 681 answered), alarm at S >= 8000, an answer while alarmed clears it (S = 0)
  cusum_rtt   one-sided CUSUM on the RTT of the answered probes (a slowdown signal; a lost probe changes nothing): the base = the mean of
              the first WARM answers, then followed slowly while calm (1/16 per answer); slack k = max(20 ms, base / 4); alarm at
              S >= max(400 ms, 3 x base) (S starts anew), clears at the first answer back at the calm level (<= base + k); an alarm held
              CR_HOLD slow answers is the new normal (learned again)
A WAN outage or a late tick (production gives no verdict there) resets the counters of every method (the waiting matches keep their
clock). At most TUNNELS tunnels are watched.
The statistics (store, RAM + an hourly flash copy, ov_main): hourly buckets {h, o (observed), v (production verdicts), m: {method: [det,
lead_ds, fa, miss, alarms]}} kept `days` days (setting shadow_days), the last EVENTS events [wall, tunnel, method, kind, lead_ds], an
owner's comparison RUN (`Запустить сравнение на 1 час`: its own counters for [t0, end)) and the last finished run.
     new() mstep(m, ms, ok, rtt, txnorx, need) step(sh, now, probes, dead, need, reset) add(store, wall, evs, nv, days)
     observe(store, wall, days) summary(store, wall, hours) run_start(store, wall, secs, by) run_stop(store, wall, why) run_due(store, wall)
     run_fields(run) clean(store) view(store, wall, on, days, cost, paused) cost_add(cost, us) days(v) run_secs(v)"""
import math

METHODS = ('prod', 'kofn', 'ewma', 'cusum_loss', 'cusum_rtt')
MATCH = 60  # s: an alarm and a production verdict within this window are the same failure
HOLD_MAX = 600  # s: an alarm that holds longer without a verdict is a false alarm
TUNNELS = 16
EVENTS = 200
SHOW = 50  # events in the view (newest last)
K, N = 3, 5
EW_A, EW_ON, EW_OFF = 4, 600, 300  # tenths; per mille
CL_LOST, CL_KEPT, CL_H = 3912, -681, 8000  # ln(0.5/0.01), ln(0.5/0.99), H 8 (x 1000)
CR_WARM, CR_HOLD = 10, 300
DAYS = (1, 30, 7)  # shadow_days: min, max, default
RUN = (600, 86400, 3600)  # a comparison run, s: min, max, default (the page: 1 hour)
BUDGET_US = 30000  # the mean cost of one shadow step above which the shadow pauses (ov_main: VPN-OWN-642)
PAUSE = 3600
FILE = 'shadow.json'  # <ram> (at once) and <conf> (at most once per FLASH_EVERY s, and at a run end)
FLASH_EVERY = 3600
KINDS = ('hit', 'fa', 'miss', 'alarm')


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def ds(x):
    """seconds -> deciseconds (round half up, the same in both twins)."""
    return int(math.floor(x * 10 + 0.5))


def days(v):
    lo, hi, de = DAYS
    return int(v) if _num(v) and v == int(v) and lo <= v <= hi else de


def run_secs(v):
    lo, hi, de = RUN
    return int(v) if _num(v) and v == int(v) and lo <= v <= hi else de


def new():
    return {'t': {}}


def _ms(m):
    if m == 'prod':
        return {'a': 0, 'f': 0}
    if m == 'kofn':
        return {'a': 0, 'q': ''}
    if m == 'ewma':
        return {'a': 0, 'e': 0}
    if m == 'cusum_loss':
        return {'a': 0, 's': 0}
    return {'a': 0, 's': 0, 'b': 0, 'n': 0, 'd': 0}


def _reset(ms, m):
    x = _ms(m)
    for k in ('r', 'p'):  # the waiting matches keep their clock
        if ms.get(k) is not None:
            x[k] = ms[k]
    return x


def mstep(m, ms, ok, rtt, txnorx, need):
    """One probe through method m (state ms, changed in place and returned). ok: the probe answered; rtt int ms or None; txnorx: the
    production «tx without rx» sign; need: fails_needed."""
    if m == 'prod':
        ms['f'] = 0 if ok else ms['f'] + 1
        if txnorx and not ok:
            ms['f'] = max(ms['f'], need)
        ms['a'] = 1 if ms['f'] >= need else 0
    elif m == 'kofn':
        ms['q'] = (ms['q'] + ('0' if ok else '1'))[-N:]
        ms['a'] = 1 if ms['q'].count('1') >= K else 0
    elif m == 'ewma':
        ms['e'] = (ms['e'] * (10 - EW_A) + (0 if ok else 1000) * EW_A + 5) // 10
        if ms['e'] >= EW_ON:
            ms['a'] = 1
        elif ms['e'] < EW_OFF:
            ms['a'] = 0
    elif m == 'cusum_loss':
        if ok and ms['a'] == 1:
            ms['a'], ms['s'] = 0, 0
        else:
            ms['s'] = max(0, ms['s'] + (CL_KEPT if ok else CL_LOST))
            if ms['s'] >= CL_H:
                ms['a'] = 1
    elif ok and rtt is not None:  # cusum_rtt: only the answered probes with an RTT
        if ms['n'] < CR_WARM:
            ms['b'] = rtt if ms['n'] == 0 else (ms['b'] * ms['n'] + rtt + ms['n'] // 2) // (ms['n'] + 1)
            ms['n'] += 1
            return ms
        b = ms['b']
        k = max(20, b // 4)
        h = max(400, 3 * b)
        if ms['a'] == 0:
            ms['s'] = min(4 * h, max(0, ms['s'] + rtt - b - k))
            if ms['s'] >= h:  # the alarm; the sum starts anew
                ms['a'], ms['s'], ms['d'] = 1, 0, 0
        elif rtt <= b + k:  # an answer at the calm level again: the alarm ends
            ms['a'] = 0
        else:
            ms['d'] += 1
            if ms['d'] >= CR_HOLD:  # the slow level is the new normal: learn again
                ms.update({'a': 0, 's': 0, 'n': 0, 'b': 0, 'd': 0})
        if ms['a'] == 0 and ms['n'] >= CR_WARM and rtt <= b + k:
            ms['b'] = (15 * b + rtt + 8) // 16
    return ms


def _probe(p):
    """-> (ok, rtt int ms | None, txnorx) like ov_ctl._probe."""
    if isinstance(p, dict):
        r = p.get('rtt')
        return p.get('ok') is True, int(math.floor(r + 0.5)) if _num(r) and r >= 0 else None, p.get('txnorx') is True
    return p is True, None, False


def _clean_sh(sh):
    t = sh.get('t') if isinstance(sh, dict) and isinstance(sh.get('t'), dict) else {}
    return {'t': {k: v for k, v in t.items() if isinstance(k, str) and isinstance(v, dict)}}


def step(sh, now, probes, dead, need, reset=False):
    """One tick -> (sh, evs, nv). probes {tid: probe} (production's own dict, never changed), dead [tid ...] = production's verdicts of
    this tick, need = fails_needed, reset = a WAN outage / a late tick (no verdict). evs = [[tid, method, kind, lead_ds] ...] sorted by
    tunnel then method (kind hit / fa / miss / alarm); nv = production verdicts counted."""
    sh = _clean_sh(sh)
    probes = probes if isinstance(probes, dict) else {}
    dset = {}
    for d in dead or []:
        if isinstance(d, str):
            dset[d] = True
    need = int(need) if _int(need) and need >= 1 else 3
    evs = []
    nv = 0
    for tid in sorted(probes):
        if tid not in sh['t'] and len(sh['t']) >= TUNNELS:
            continue
        sh['t'].setdefault(tid, {})
    for tid in sorted(sh['t']):
        tm = sh['t'][tid]
        here = tid in probes
        ok, rtt, txnorx = _probe(probes.get(tid)) if here else (False, None, False)
        verdict = here and dset.get(tid) is True and not reset
        if verdict:
            nv += 1
        for m in METHODS:
            ms = tm.get(m) if isinstance(tm.get(m), dict) else _ms(m)
            if reset:
                ms = _reset(ms, m)
            elif here:
                was = ms['a']
                ms = mstep(m, ms, ok, rtt, txnorx, need)
                if ms['a'] == 1 and was == 0:
                    evs.append([tid, m, 'alarm', 0])
                    if ms.get('p') is not None:  # production said it first: the method is late
                        evs.append([tid, m, 'hit', ds(ms['p'] - now)])
                        ms.pop('p')
                    elif ms.get('r') is None:
                        ms['r'] = now
                if verdict:
                    if ms.get('r') is not None:
                        evs.append([tid, m, 'hit', ds(now - ms['r'])])
                        ms.pop('r')
                    elif ms['a'] == 1 and _num(ms.get('r0')):  # the alarm holds since before (its attempt already judged): lead <= MATCH
                        evs.append([tid, m, 'hit', ds(min(now - ms['r0'], MATCH))])
                    else:
                        if ms.get('p') is not None:  # an older verdict still waits: it is a miss now (one waiting verdict per method)
                            evs.append([tid, m, 'miss', 0])
                        ms['p'] = now
                if ms['a'] == 1 and was == 0:
                    ms['r0'] = now
                elif ms['a'] == 0:
                    ms.pop('r0', None)
            r, p = ms.get('r'), ms.get('p')
            if r is not None and ((ms['a'] == 0 and now - r > MATCH) or now - r > HOLD_MAX):
                evs.append([tid, m, 'fa', 0])
                ms.pop('r')
            if p is not None and now - p > MATCH:
                evs.append([tid, m, 'miss', 0])
                ms.pop('p')
            tm[m] = ms
        if not here and all(tm[m].get('r') is None and tm[m].get('p') is None for m in METHODS):
            del sh['t'][tid]  # a tunnel no longer probed: forgotten once nothing waits on it
    return sh, evs, nv


def _bucket(store, h):
    b = store['b'][-1] if store['b'] else None
    if b is None or b['h'] != h:
        b = {'h': h, 'o': 1, 'v': 0, 'm': {}}
        store['b'].append(b)
    return b


def _acc(mm, m, kind, lead):
    row = mm.get(m)
    if not isinstance(row, list) or len(row) != 5:
        row = [0, 0, 0, 0, 0]
        mm[m] = row
    if kind == 'hit':
        row[0] += 1
        row[1] += lead
    elif kind == 'fa':
        row[2] += 1
    elif kind == 'miss':
        row[3] += 1
    elif kind == 'alarm':
        row[4] += 1


def _prune(store, h, nd):
    lo = h - nd * 24
    store['b'] = [b for b in store['b'] if b['h'] > lo]
    store['e'] = [e for e in store['e'] if e[0] >= (lo + 1) * 3600]  # the events follow the retention too


def observe(store, wall, nd):
    """The hour of this tick is observed (one bucket per hour, made on the first tick of the hour) -> True when the store changed."""
    h = int(math.floor(wall / 3600))
    if store['b'] and store['b'][-1]['h'] == h:
        return False
    _bucket(store, h)
    _prune(store, h, days(nd))
    return True


def add(store, wall, evs, nv, nd):
    """The events and verdicts of one tick into the hourly bucket, the event ring and the running comparison -> True when changed."""
    if not evs and not nv:
        return False
    h = int(math.floor(wall / 3600))
    b = _bucket(store, h)
    b['v'] += nv
    run = store.get('run')
    live = isinstance(run, dict) and run['t0'] <= wall < run['end']
    if live:
        run['v'] += nv
    w = int(math.floor(wall))
    for tid, m, kind, lead in evs:
        _acc(b['m'], m, kind, lead)
        if live:
            _acc(run['m'], m, kind, lead)
        if kind != 'alarm':
            store['e'].append([w, tid, m, kind, lead])
    store['e'] = store['e'][-EVENTS:]
    store['k'] += 1
    _prune(store, h, days(nd))
    return True


def _sum(buckets, hfrom):
    out = {m: [0, 0, 0, 0, 0] for m in METHODS}
    v, obs = 0, 0
    for b in buckets:
        if b['h'] < hfrom:
            continue
        obs += 1 if b.get('o') == 1 else 0
        v += b['v']
        for m in METHODS:
            row = b['m'].get(m)
            if isinstance(row, list) and len(row) == 5:
                for i in range(5):
                    out[m][i] += row[i]
    return out, v, obs


def _mview(rows):
    out = {}
    for m in METHODS:
        r = rows.get(m) if isinstance(rows.get(m), list) and len(rows.get(m)) == 5 else [0, 0, 0, 0, 0]
        x = {'det': r[0], 'fa': r[2], 'miss': r[3], 'alarms': r[4]}
        if r[0] > 0:
            x['lead'] = math.floor(r[1] / r[0] + 0.5) / 10  # seconds, 0.1 s
        out[m] = x
    return out


def summary(store, wall, hours):
    """-> {'hours', 'obs' (hours observed), 'v' (production verdicts), 'm': {method: {det, lead (s, mean; absent without det), fa, miss,
    alarms}}} over the last `hours` hours."""
    h = int(math.floor(wall / 3600))
    rows, v, obs = _sum(store['b'], h - hours + 1)
    return {'hours': hours, 'obs': obs, 'v': v, 'm': _mview(rows)}


def run_start(store, wall, secs, by):
    """A comparison run of `secs` s from now (a running one is replaced: its counters so far become the last run, stop 'restart')."""
    if isinstance(store.get('run'), dict):
        run_stop(store, wall, 'restart')
    s = run_secs(secs)
    w = int(math.floor(wall))
    store['run'] = {'t0': w, 'end': w + s, 'secs': s, 'by': by if by in ('owner', 'page', 'test') else 'owner', 'v': 0, 'm': {}}
    return store['run']


def run_stop(store, wall, why):
    """The running comparison ends (why: done | owner | restart) -> the finished run (now store['last']) or None."""
    run = store.get('run')
    if not isinstance(run, dict):
        return None
    store.pop('run')
    run['stop'] = why
    run['at'] = int(math.floor(wall))
    store['last'] = run
    return run


def run_due(store, wall):
    """The running comparison reached its end -> the finished run (stop 'done') or None."""
    run = store.get('run')
    if isinstance(run, dict) and wall >= run['end']:
        return run_stop(store, wall, 'done')
    return None


def run_fields(run):
    """The fields of VPN-OWN-641: seconds, verdicts, and per method det/fa/miss and the mean lead."""
    mv = _mview(run.get('m') or {})
    parts = []
    for m in METHODS:
        x = mv[m]
        parts.append('%s %d/%d/%d%s' % (m, x['det'], x['fa'], x['miss'], (' %+.1fs' % x['lead']) if 'lead' in x else ''))
    secs = run['at'] - run['t0'] if _int(run.get('at')) else run.get('secs')
    return [['seconds', secs], ['verdicts', run.get('v')], ['stop', run.get('stop')], ['methods', '; '.join(parts)]]


def _clean_rows(m):
    out = {}
    if isinstance(m, dict):
        for k in METHODS:
            r = m.get(k)
            if isinstance(r, list) and len(r) == 5 and all(_int(x) for x in r):
                out[k] = list(r)
    return out


def _clean_run(r):
    if not isinstance(r, dict) or not all(_int(r.get(k)) for k in ('t0', 'end', 'secs', 'v')):
        return None
    out = {'t0': r['t0'], 'end': r['end'], 'secs': r['secs'], 'v': r['v'], 'by': r.get('by') if isinstance(r.get('by'), str) else 'owner',
           'm': _clean_rows(r.get('m'))}
    if _int(r.get('at')):
        out['at'] = r['at']
    if r.get('stop') in ('done', 'owner', 'restart', 'off'):
        out['stop'] = r['stop']
    return out


def clean(store):
    """A store read from a file -> a valid store (anything wrong dropped; None / garbage = empty) and whether it was usable."""
    good = isinstance(store, dict) and (isinstance(store.get('b'), list) or store.get('b') == {})  # the Lua twin writes [] as {}
    s = store if isinstance(store, dict) else {}
    b = []
    for x in s.get('b') if isinstance(s.get('b'), list) else []:
        if isinstance(x, dict) and _int(x.get('h')) and _int(x.get('v')):
            b.append({'h': x['h'], 'o': 1 if x.get('o') == 1 else 0, 'v': x['v'], 'm': _clean_rows(x.get('m'))})
    b.sort(key=lambda x: x['h'])
    e = []
    for x in s.get('e') if isinstance(s.get('e'), list) else []:
        if isinstance(x, list) and len(x) == 5 and _int(x[0]) and isinstance(x[1], str) and x[2] in METHODS and x[3] in KINDS[:3] \
                and _int(x[4]):
            e.append(list(x))
    out = {'b': b, 'e': e[-EVENTS:], 'k': s['k'] if _int(s.get('k')) and s['k'] >= 0 else 0}
    run, last = _clean_run(s.get('run')), _clean_run(s.get('last'))
    if run is not None:
        out['run'] = run
    if last is not None:
        out['last'] = last
    return out, good or store is None


def _rview(run, wall):
    if run is None:
        return None
    out = {'t0': run['t0'], 'end': run['end'], 'secs': run['secs'], 'by': run['by'], 'v': run['v'], 'm': _mview(run['m'])}
    for k in ('at', 'stop'):
        if run.get(k) is not None:
            out[k] = run[k]
    if run.get('at') is None:
        out['left'] = max(0, run['end'] - int(math.floor(wall)))
    return out


def view(store, wall, on, nd, cost, paused):
    """RPC shadow_get: {on, days, methods, match, d1 (24 h), dn (the retention), run, last, e (the newest SHOW events), cost, paused}."""
    nd = days(nd)
    out = {'on': on is True, 'days': nd, 'methods': list(METHODS), 'match': MATCH, 'd1': summary(store, wall, 24),
           'dn': summary(store, wall, nd * 24), 'e': store['e'][-SHOW:], 'k': store['k']}
    run, last = _rview(store.get('run'), wall), _rview(store.get('last'), wall)
    if run is not None:
        out['run'] = run
    if last is not None:
        out['last'] = last
    if isinstance(cost, dict):
        out['cost'] = cost
    if _num(paused):
        out['paused'] = int(paused)
    return out


def cost_add(cost, us):
    """The cost of one shadow step (microseconds) -> (cost {n, avg, max}, over): over = the mean (weight 0.3) of at least 10 steps is
    above BUDGET_US (ov_main pauses the shadow for PAUSE s, VPN-OWN-642)."""
    c = cost if isinstance(cost, dict) and all(_int(c_) for c_ in (cost.get('n'), cost.get('avg'), cost.get('max'))) else \
        {'n': 0, 'avg': 0, 'max': 0}
    u = int(us) if _num(us) and us >= 0 else 0
    c = {'n': c['n'] + 1, 'avg': u if c['n'] == 0 else (7 * c['avg'] + 3 * u + 5) // 10, 'max': max(c['max'], u)}
    return c, c['n'] >= 10 and c['avg'] > BUDGET_US
