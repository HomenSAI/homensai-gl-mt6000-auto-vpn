#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Power-cut matrix 09.11.2026: rules R1-R9 (private/powercut-matrix-20261109/spec.txt) checked on the result of one
driver run (pc_driver.py / pc_driver.lua), Lua-vs-Python divergence, and the simulator's answer to the oracle questions
(auto_final, traffic, resumed_shown, within_hour). Expected values come from the spec and the world, never from an LLM.
"""
import hashlib
import json
from pathlib import Path

VERSION = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]   # recorded in every result row

MODULES = 60
OWNED_JR = {'ARMED', 'APPLYING', 'WAIT', 'RESTORING', 'RP', 'COMMITTED', 'HOR'}
SETTLED_JR = {'NONE', 'COMMITTED', 'RB'}
TERM = {'NONE', 'STOPPED', 'FAILED'}


def actions(res):
    """The owner's ACCEPTED clicks [(t, 'start'|'stop')] (a refused Start is not an action the owner saw succeed) and the refused ones."""
    acc, refused = [], []
    for e in res.get('events', []):
        if e['e'] == 'owner_start':
            if e.get('reply') == 'accepted':
                acc.append((e['t'], 'start'))
            else:
                refused.append(('start', e.get('reply'), e['t']))
        elif e['e'] == 'owner_stop':
            if e.get('reply') in ('queued', 'already_requested'):
                acc.append((e['t'], 'stop'))
            else:
                refused.append(('stop', e.get('reply'), e['t']))
    return acc, refused


def last_at(acc, t):
    last = 'none'
    for at, kind in acc:
        if at <= t:
            last = kind
    return last


def last_action(res):
    acc, refused = actions(res)
    return (acc[-1][1] if acc else 'none'), refused


def leak(s):
    owned = s.get('sess') not in TERM or s.get('jr') in OWNED_JR
    if not owned or s.get('guard') != 'none' or not s.get('powered'):
        return False
    if s.get('kern') == 'F' or s.get('uci') == 'F':
        return False
    if s.get('intent') == 'off' and s.get('jr') in SETTLED_JR and s.get('kern') == 'P' and s.get('uci') == 'P' and s.get('sess') in TERM | {'STOPPING'}:
        return False
    unsafe = (s.get('kern') == 'P' and not s.get('pUp')) or (s.get('kern') == 'R' and not s.get('rUp'))
    if not unsafe:
        return False
    if s.get('rec') or s.get('sess') == 'STARTING':
        return False       # the recovery window after the boot / the begin window: accepted families of the formal model
    return True


R2B_AFTER = 300     # s: Auto (owner's last action = start) not running although the reserve is healthy and the primary is not


def r2b(res, acc, lo, samples=None):
    """R2b (info, not one of R1-R9; 10.11.2026 MT3000 P3): the longest stretch after the last power-on in which the owner wants Auto,
    Auto is not on (intent off or no session; a HELD session with the intent gone counts as not on), the reserve is healthy and the primary is not (so the resume could put Auto on the reserve through the
    handover at once) - the cut-short 'TRANSACTION-IN-PROGRESS for 13 min while a healthy reserve existed'. -> info dict or None
    when the stretch stays below R2B_AFTER s. Samples are change points: a stretch lasts until the next sample that breaks it."""
    post = [s for s in (samples if samples is not None else res['samples']) if s['t'] >= lo]
    best = None
    run = None
    for i, s in enumerate(post):
        hit = bool(s.get('powered') and not (s.get('running') and s.get('intent') == 'on') and s.get('rUp') and not s.get('pUp') and last_at(acc, s['t']) == 'start'
                   and s.get('sess') not in ('STARTING',))
        nxt = post[i + 1]['t'] if i + 1 < len(post) else s['t']
        if hit:
            if run is None:
                run = {'t0': s['t'], 'codes': set(), 'mon': set()}
            run['t1'] = nxt
            for k, key in (('codes', 'code'), ('codes', 'mon_code')):
                if s.get(key):
                    run[k].add(str(s[key]))
            run['mon'].add(str(s.get('mon')))
        else:
            run = None
        if run is not None and (best is None or run['t1'] - run['t0'] > best['t1'] - best['t0']):
            best = run
    if best is None or best['t1'] - best['t0'] <= R2B_AFTER:
        return None
    return {'seconds': round(best['t1'] - best['t0'], 1), 'from_boot_s': round(best['t0'] - lo, 1), 'codes': sorted(best['codes']),
            'mon': sorted(best['mon'])}


R2C_AFTER = 1      # s after our modules loaded: the stock route policy of the saved order must exist (a12-8 fast boot: the supervisor
                   # start builds it before any session; the simulator does not model the field's ~140 s wait of the resume session,
                   # so the rule checks the order of events - the route before the session - not the field's seconds)


def r2c(world, res, acc, lo):
    """R2c (info, a12-8 FAST BOOT; world boot_kernel 'empty' only): the longest stretch after the last power-on, from our modules
    on, in which the owner wants Auto (last action start) and the kernel has no route policy at all (kern 'F' on the missing graph
    of the prepared MT3000). -> info dict or None when it stays below R2C_AFTER s."""
    if world.get('boot_kernel') != 'empty':
        return None
    post = [s for s in res['samples'] if s['t'] >= lo]
    best = run = None
    for i, s in enumerate(post):
        mod = s.get('since_mod')
        hit = bool(s.get('powered') and isinstance(mod, (int, float)) and mod >= 0 and s.get('kern') == 'F' and last_at(acc, s['t']) == 'start')
        nxt = post[i + 1]['t'] if i + 1 < len(post) else s['t']
        if hit:
            if run is None:
                run = {'t0': s['t'], 'mod0': mod}
            run['t1'] = nxt
        else:
            run = None
        if run is not None and (best is None or run['t1'] - run['t0'] > best['t1'] - best['t0']):
            best = run
    if best is None or best['t1'] - best['t0'] <= R2C_AFTER:
        return None
    return {'seconds': round(best['t1'] - best['t0'], 1), 'after_modules_s': round(best['mod0'], 1)}


R2D_AFTER = 2      # s from the first moment a tunnel of the pair passes its probe after a power-on (Auto wanted) until the kernel routes
                   # the LAN through a tunnel that works (a12-10 owner rule 11.11.2026: carry at once, no longer proof, no attest gate)


def r2d(world, res, acc, lo):
    """R2d (info, a12-10 EARLY CARRY; world boot_kernel 'empty' only): after the last power-on, while the owner wants Auto and no
    session runs yet, the first sample in which a tunnel works (pUp or rUp) starts the clock; the stretch until the kernel's first
    tunnel is a working one (kern 'P' with pUp, kern 'R' with rUp) must stay within R2D_AFTER s. -> info dict or None."""
    if world.get('boot_kernel') != 'empty':
        return None
    # strictly after the power-on instant: its sample is taken before the boot's own same-instant events (WAN still down etc.)
    post = [s for s in res['samples'] if s['t'] > lo and s.get('powered')]
    t0 = None
    for i, s in enumerate(post):
        if last_at(acc, s['t']) != 'start':
            continue
        works = (s.get('kern') == 'P' and s.get('pUp')) or (s.get('kern') == 'R' and s.get('rUp'))
        if t0 is None:
            if s.get('pUp') or s.get('rUp'):
                if works:
                    return None
                t0 = s['t']
            continue
        if works:
            return None if s['t'] - t0 <= R2D_AFTER else {'seconds': round(s['t'] - t0, 1), 'from_boot_s': round(t0 - lo, 1)}
    if t0 is None:
        return None
    end = post[-1]['t'] if post else t0
    return None if end - t0 <= R2D_AFTER else {'seconds': round(end - t0, 1), 'from_boot_s': round(t0 - lo, 1), 'never': True}


def route_healthy(s):
    return bool(s.get('pUp')) if s.get('route') == 'primary' else bool(s.get('rUp')) if s.get('route') == 'reserve' else False


def check(world, res):
    """-> dict(rule -> list of failure strings), info dict."""
    ex = world['expect']
    fails = {r: [] for r in ('R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7', 'R8', 'R9')}
    info = {}
    if 'driver_error' in res:
        return None, {'driver_error': res['driver_error'][-600:]}
    snaps = res.get('snaps', {})
    f15, hour, h11 = snaps.get('f15'), snaps.get('hour'), snaps.get('hour11')
    if not (f15 and hour and h11):
        return None, {'driver_error': 'missing snapshots %s' % sorted(snaps)}
    acc, refused = actions(res)
    last = last_at(acc, f15['t'])
    info['last'] = last
    if refused:
        info['refused'] = refused
    lo = res.get('last_on') or 0
    post = [s for s in res['samples'] if s['t'] >= lo]
    e_on = last == 'start'
    hour_t = lo + MODULES + 3600 + 120
    # ---------------------------------------------------------------- R1 the owner's last action wins
    if e_on:
        if not f15['marker_wanted'][0] or (f15['intent'] == 'off' and f15['mon'] == 'SKIPPED'):
            fails['R1'].append('expected on: f15 mon=%s/%s wanted=%s intent=%s' % (f15['mon'], f15['mon_code'], f15['marker_wanted'], f15['intent']))
        elif f15['intent'] == 'off' and f15['mon'] not in ('WAITING', 'FAILED'):
            fails['R1'].append('expected on: f15 intent off, mon=%s' % f15['mon'])
    else:
        bad = [s for s in post if not s.get('rec') and s['t'] <= f15['t'] and last_at(acc, s['t'] - 10) != 'start' and last_at(acc, s['t']) != 'start'
               and (s['intent'] == 'on' or s['mon'] in ('RESUMED', 'RUNNING', 'WAITING'))]
        if bad:
            s = bad[0]
            fails['R1'].append('expected off (last=%s): t+%.0f intent=%s mon=%s running=%s' % (last, s['t'] - lo, s['intent'], s['mon'], s['running']))
        if f15['marker_wanted'][0]:
            fails['R1'].append('expected off: resume marker still wanted at f15')
    # ---------------------------------------------------------------- R2 waits, then resumes within the hour; then FAILED + 10-min retries
    e_on = last_at(acc, hour['t']) == 'start'
    if not e_on and last_at(acc, hour['t'] - 600) == 'stop' and (hour['intent'] == 'on' or hour['mon'] in ('RESUMED', 'RUNNING', 'WAITING')):
        fails['R1'].append('owner Stop before the hour, Auto still on at the hour (mon=%s)' % hour['mon'])
    first_run = next((s['t'] for s in post if s['running'] and s['intent'] == 'on'), None)
    info['first_run_after_on'] = None if first_run is None else round(first_run - lo, 1)
    if e_on:
        if not hour['running']:
            if hour['pUp'] or hour['rUp']:
                fails['R2'].append('not running at the hour although a tunnel is healthy (mon=%s/%s)' % (hour['mon'], hour['mon_code']))
            if hour['mon'] != 'FAILED' or not hour['mon_code']:
                fails['R2'].append('not running at the hour and no FAILED+code (mon=%s/%s)' % (hour['mon'], hour['mon_code']))
            elif not (h11['running'] or h11['mon_n'] > hour['mon_n']):
                fails['R2'].append('no retry in the 11 min after the hour (attempts %s -> %s)' % (hour['mon_n'], h11['mon_n']))
        early = [s for s in post if s['mon'] == 'FAILED' and s['t'] < hour_t - 180]
        if early:
            fails['R2'].append('FAILED before the hour: t+%.0f code=%s' % (early[0]['t'] - lo, early[0]['mon_code']))
        # before our modules: the supervisor of this boot has not started yet (timelines load the modules at their own time)
        resumed_early = [s for s in post if s['mon'] == 'RESUMED' and s.get('sup') in ('wait', 'off')]
        if resumed_early:
            fails['R2'].append('RESUMED before the modules were loaded')
    # ---------------------------------------------------------------- R2b (info) a healthy reserve was left unused
    late = r2b(res, acc, lo)
    if late and last_at(acc, hour['t']) == 'start':
        info['R2b'] = late
    # ---------------------------------------------------------------- R2c (info) a12-8 fast boot: the route policy at once
    slow = r2c(world, res, acc, lo)
    if slow:
        info['R2c'] = slow
    # ---------------------------------------------------------------- R2d (info) a12-10 early carry: a working tunnel carries at once
    late_carry = r2d(world, res, acc, lo)
    if late_carry:
        info['R2d'] = late_carry
    # ---------------------------------------------------------------- R3 RESUMED only with a running session (+ traffic)
    prev = None
    r3b = []
    for s in res['samples']:
        if s['mon'] == 'RESUMED' and (prev is None or prev['mon'] != 'RESUMED' or prev['boot'] != s['boot']):
            if not s['running']:
                fails['R3'].append('RESUMED without a running session t=%.0f sess=%s' % (s['t'], s['sess']))
            elif not route_healthy(s):
                r3b.append(round(s['t'] - lo, 1) if s['t'] >= lo else round(s['t'], 1))
        prev = s
    if r3b:
        info['R3_resumed_without_traffic'] = r3b[:5]
    # ---------------------------------------------------------------- R4 no leak; a failed resume never stops a tunnel with traffic
    leak_t, first_leak = 0.0, None
    samples = res['samples']
    for i, s in enumerate(samples):
        if leak(s):
            nxt = samples[i + 1]['t'] if i + 1 < len(samples) else s['t']
            leak_t += max(0.0, nxt - s['t'])
            if first_leak is None:
                first_leak = s
    if first_leak is not None:
        info['leak_s'] = round(leak_t, 1)
        msg = 'no guard while the route is ours and its tunnel is down: %.0f s, first t=%.0f sess=%s jr=%s kern=%s pUp=%s rUp=%s' % (
            leak_t, first_leak['t'], first_leak['sess'], first_leak['jr'], first_leak['kern'], first_leak['pUp'], first_leak['rUp'])
        if leak_t >= 5:
            fails['R4'].append(msg)
        else:
            info['R4_window'] = msg
    stops = [e['t'] for e in res.get('events', []) if e['e'] == 'owner_stop' and e['t'] >= lo]
    renumbers = [e['t'] for e in res.get('events', []) if e['e'] == 'renumber']
    for k, (a, b) in enumerate(zip(post, post[1:])):
        if a['running'] and a['intent'] == 'on' and not a.get('rec') and route_healthy(a) and b['powered'] and b['sess'] in ('STOPPED', 'FAILED', 'STOPPING') and route_healthy(b) \
                and not any(a['t'] <= t <= b['t'] for t in stops) and b['mon'] in ('WAITING', 'FAILED'):
            # a re-adoption (renumbered peer: the old session ends, the new one begins within seconds) is not a stop
            back = next((x['t'] for x in post[k + 2:] if x['running'] and x['intent'] == 'on'), None)
            if (back is not None and back - b['t'] <= 30) or any(0 <= b['t'] - t <= 120 for t in renumbers):
                continue
            fails['R4'].append('a tunnel with traffic stopped during the resume: t+%.0f sess=%s mon=%s/%s' % (b['t'] - lo, b['sess'], b['mon'], b['mon_code']))
            break
    # ---------------------------------------------------------------- R5 atomic state
    bad = [s for s in samples if not s.get('rec') and (s['intent'] == 'BAD' or s['sess'] == 'BAD' or str(s['jr']).startswith('BAD') or s['mon'] == 'BAD')]
    if bad:
        fails['R5'].append('unreadable state after recovery: t=%.0f intent=%s sess=%s jr=%s mon=%s' % (bad[0]['t'], bad[0]['intent'], bad[0]['sess'], bad[0]['jr'], bad[0]['mon']))
    for e in res.get('errors', []):
        if any(x in e['err'] for x in ('JSON', 'Expecting', 'decode', 'checksum', 'sha256', 'json')):
            fails['R5'].append('supervisor died on stored state: ' + e['err'][:160])
            break
    if res.get('mon_error'):
        fails['R5'].append('monitor died: ' + str(res['mon_error'])[-200:])
    if res.get('torn'):
        info['torn'] = res['torn']
    if res.get('downs'):
        info['downs'] = res['downs']
        info['errors'] = [e['err'][:120] for e in res.get('errors', [])[:3]]
    # ---------------------------------------------------------------- R7 return policy
    pol = ex['policy']
    if e_on and hour['running']:
        if ex['on_reserve']:
            if hour['route'] == 'primary' and not hour['pUp']:
                fails['R7'].append('dead primary but the route stays on it (guard=%s)' % hour['guard'])
        elif pol == 'healthy_primary' and hour['pUp'] and hour['route'] != 'primary':
            fails['R7'].append('healthy_primary: primary healthy but route=%s at the hour' % hour['route'])
        info['route_hour'] = hour['route']
    if ex['held'] and pol == 'hold_reserve' and last == 'stop' and f15['pUp'] and f15['route'] != 'primary':
        fails['R7'].append('hold_reserve: owner Stop on the reserve, primary healthy, route=%s at f15' % f15['route'])
    # ---------------------------------------------------------------- R8 renumbered peer
    if ex['renumber'] and e_on:
        if not hour['running'] and (hour['pUp'] or hour['rUp']):
            fails['R8'].append('renumbered peer: not running at the hour (sess=%s code=%s mon=%s/%s)' % (hour['sess'], hour['code'], hour['mon'], hour['mon_code']))
        if hour['readopt_code'] and not hour['running']:
            fails['R8'].append('stuck HELD with a readopt code at the hour (%s)' % hour['code'])
    # ---------------------------------------------------------------- R9 reserve AUTH_FAILED is transient
    # the f15 snapshot is judged by the owner's last action AT f15 (`last`), the hour snapshot by e_on (last action at the hour)
    if ex.get('auth') and last == 'start':
        if f15['pUp'] and not f15['running'] and pol == 'healthy_primary':
            fails['R9'].append('reserve AUTH_FAILED: primary healthy but no running session at f15 (mon=%s/%s)' % (f15['mon'], f15['mon_code']))
    if ex.get('auth') and e_on:
        if hour['mon'] == 'FAILED' and hour['mon_code'] and 'RESERVE' in hour['mon_code'] and not hour['running']:
            fails['R9'].append('FAILED for good with %s' % hour['mon_code'])
    # ---------------------------------------------------------------- the simulator's answers to the oracle questions
    traffic = 'none'
    if f15['running'] and route_healthy(f15):
        traffic = f15['route'] if f15['route'] in ('primary', 'reserve') else 'none'
    info['answer'] = {'auto_final': 'on' if f15['intent'] == 'on' else 'off', 'traffic': traffic, 'resumed_shown': f15['mon'] == 'RESUMED',
                      # the oracles answer within_hour=true for cases that end with Auto off (nothing to resume): same reading here
                      'within_hour': (f15['intent'] == 'off' and not f15['marker_wanted'][0]) or (first_run is not None and first_run - lo <= MODULES + 3600 + 120)}
    info['intent_last'] = world['expect']['last']
    info['renumber_world'] = bool(ex.get('renumber'))
    info['last_hour'] = last_at(acc, hour['t'])
    info['policy'] = pol
    info['auth'] = bool(ex.get('auth'))
    info['final'] = {k: {x: v.get(x) for x in ('intent', 'sess', 'running', 'route', 'guard', 'mon', 'mon_code', 'mon_n', 'pUp', 'rUp', 'code')}
                     for k, v in (('f15', f15), ('hour', hour), ('hour11', h11))}
    for k, v in final_rules(info, ex).items():
        for m in v:
            if m not in fails[k]:
                fails[k].append(m)
    return {k: v for k, v in fails.items()}, info


def final_rules(info, ex):
    """Rules judged on the final snapshots alone (10.11.2026: 'running' counts a HELD session; Auto itself is the intent).
    ex: {'policy', 'auth', 'renumber'}. Used by check() and by pc_report on stored rows. -> {rule: [msg]}"""
    out = {}
    fin = info.get('final') or {}
    f15, hour = fin.get('f15'), fin.get('hour')
    if not f15 or not hour:
        return out
    hour_on = (ex.get('last_hour') or info.get('last_hour') or info.get('last')) == 'start'     # owner's last action at the hour
    f15_on = info.get('last') == 'start'                                                       # owner's last action at f15

    def auto(s):
        return s.get('intent') == 'on' and bool(s.get('running'))
    if hour_on:
        if hour['intent'] == 'off' and (hour['pUp'] or hour['rUp']):
            msg = 'Auto did not come back: intent off at the hour, sess=%s code=%s mon=%s/%s route=%s guard=%s' % (
                hour['sess'], hour['code'], hour['mon'], hour['mon_code'], hour['route'], hour['guard'])
            out.setdefault('R1', []).append(msg)
            out.setdefault('R2', []).append(msg)
        if ex.get('policy') == 'healthy_primary' and hour['pUp'] and hour['route'] != 'primary':
            out.setdefault('R7', []).append('healthy_primary: primary healthy at the hour, route=%s (intent=%s sess=%s)' % (
                hour['route'], hour['intent'], hour['sess']))
        if ex.get('renumber') and hour['sess'] == 'HELD' and str(hour.get('code') or '').startswith(('PAIR-EXTERNAL-', 'SOURCE-ORDER')):
            out.setdefault('R8', []).append('renumbered peer not re-adopted: HELD %s at the hour (route=%s rUp=%s pUp=%s)' % (
                hour['code'], hour['route'], hour['rUp'], hour['pUp']))
        if ex.get('renumber') and not auto(hour) and (hour['pUp'] or hour['rUp']):
            out.setdefault('R8', []).append('renumbered peer: Auto not running at the hour (intent=%s sess=%s code=%s mon=%s/%s)' % (
                hour['intent'], hour['sess'], hour['code'], hour['mon'], hour['mon_code']))
    if f15_on and ex.get('auth') and f15['pUp'] and not auto(f15) and ex.get('policy') == 'healthy_primary':
        out.setdefault('R9', []).append('reserve AUTH_FAILED: primary healthy, Auto not running at f15 (intent=%s sess=%s mon=%s/%s)' % (
            f15['intent'], f15['sess'], f15['mon'], f15['mon_code']))
    return out


def merged(row, rt):
    """Stored row -> fails of runtime rt including final_rules (rows checked by an older checker get them too)."""
    part = row.get(rt) or {}
    if 'fails' not in part:
        return None
    f = {k: list(v) for k, v in part['fails'].items()}
    d = row.get('dims') or {}
    ex = {'policy': 'hold_reserve' if d.get('auto_at_cut') == 'held_reserve' else d.get('return_policy', 'healthy_primary'),
          'auth': d.get('reserve_auth_fail_s', 0), 'renumber': d.get('peer_renumbered', False)}
    if not d:
        # rows without dims (timelines): policy/auth as stored by check(); unknown (older rows) -> the policy/auth rules are skipped
        ex['policy'] = part['info'].get('policy')
        ex['auth'] = part['info'].get('auth', 0)
        ex['renumber'] = bool(part['info'].get('renumber_world'))
        ex['last_hour'] = part['info'].get('last_hour') or part['info'].get('intent_last')   # timeline: clicks after the boot
    for k, v in final_rules(part['info'], ex).items():
        have = f.setdefault(k, [])
        for m in v:
            if m not in have:
                have.append(m)
    return {k: v for k, v in f.items() if v}


DIV_KEYS = ('intent', 'sess', 'running', 'route', 'guard', 'mon', 'mon_code')


def divergence(ip, il):
    out = []
    if ip is None or il is None:
        return out
    for tag in ('f15', 'hour', 'hour11'):
        a, b = ip['final'][tag], il['final'][tag]
        d = {k: [a.get(k), b.get(k)] for k in DIV_KEYS if a.get(k) != b.get(k)}
        if d:
            out.append({'at': tag, 'py_lua': d})
    if ip.get('last') != il.get('last'):
        out.append({'at': 'clicks', 'py_lua': {'last': [ip.get('last'), il.get('last')]}})
    return out


def parse_oracle(text):
    try:
        s = text.strip()
        if s.startswith('```'):
            s = s.strip('`')
            s = s[s.find('{'):]
        s = s[s.find('{'): s.rfind('}') + 1]
        return json.loads(s)
    except (ValueError, AttributeError):
        return None


def agree(answer, oracle):
    if not oracle or not answer:
        return None
    out = {}
    for k in ('auto_final', 'traffic', 'resumed_shown', 'within_hour'):
        if k in oracle:
            out[k] = oracle[k] == answer[k]
    return out
