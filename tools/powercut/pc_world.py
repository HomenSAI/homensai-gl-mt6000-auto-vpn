#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Power-cut matrix 09.11.2026: compiles one matrix case (13 dimensions) or one DeepSeek event timeline into a WORLD,
the single input both co-simulation drivers (pc_driver.py, pc_driver.lua) execute. PC only: no router, no plug.

A world is a list of primitive events on one simulated time axis (seconds, 'sim'), plus power cuts that may be
relative to the previous power-on or triggered by the product's own state (a torn flash write inside a pass):

  owner_start / owner_stop          the owner's buttons (control_request / auto_control, request_source manual)
  policy  v                         recovery_return_policy (healthy_primary | hold_reserve)
  set     k v                       world flag: wan, settling, auth (reserve AUTH_FAILED), pf/rf (provider fault primary/reserve)
  renumber_reserve                  the GL firmware renumbered the RESERVE profile id (same interface/protocol/vendor tunnel id/rule;
                                    10.11.2026 MT3000 P3: openvpn:40354_2034 -> 40354_2029); persists over power cuts, usable in 'pre' and 'boot'
  renumber                          the GL firmware renumbered the WireGuard peer (new network identity; PROFILE-IDENTITY-CHANGED
                                    in diagnostic() for RENUMBER_BLOCK s)
  ntp                               NTP sync: the wall clock is stepped to the real time
  jump    d                         the wall clock steps by d s (DeepSeek clock_jump)
  power_off torn                    cut (both supervisors killed, RAM lost); torn = the next product flash write is torn
  power_on                          the router boots: RAM empty, monotonic 0, new boot_id, wall per the clock mode
  modules                           our modules are loaded: the supervisor and the boot-resume monitor start
  sample tag                        a named snapshot (f15, hour, hour11); 'end' ends the run

Health that the fakes answer is derived from the flags: primary healthy = powered and wan and not settling and not pf;
reserve healthy = ... and not auth and not rf; RESERVE-NOT-CONNECTED while auth; VENDOR-SETTLING while settling.
"""
import json
import re

MODULES = 60          # s after power-on: modules loaded, supervisor + monitor start (spec R2: waits 60-420 s overall)
SETTLE_END = 150      # vendor settling ends (tunnels unhealthy, VENDOR-SETTLING blocker before)
RENUMBER_AT = 80      # the GL firmware renumbers the WireGuard peer after the boot
RENUMBER_BLOCK = 60
NTP_AFTER_WAN = 20
F15 = 900
HOUR = MODULES + 3600 + 120     # the boot resume's hour is counted from its first attempt (>= modules)
HOUR11 = HOUR + 660
REAL0 = 1794200000.0           # fixed real time at sim 0 (identical for both drivers)
PRE_START = 10                 # implicit Start of the pre-phase
PRE_STABLE = 300               # the session runs by then
T_CLICK = 1200                 # owner_before clicks end here (single cut, first cut of a burst)


def _boot_template(case):
    """Events relative to each power-on (matrix cases)."""
    ev = [(0, 'set', 'settling', True), (0, 'set', 'wan', case['wan_late_s'] <= 0), (SETTLE_END, 'set', 'settling', False)]
    if case['wan_late_s'] > 0:
        ev.append((case['wan_late_s'], 'set', 'wan', True))
    if case['reserve_auth_fail_s'] > 0:
        ev += [(0, 'set', 'auth', True), (case['reserve_auth_fail_s'], 'set', 'auth', False)]
    if case['peer_renumbered']:
        ev.append((RENUMBER_AT, 'renumber', None, None))
    # extra classes (gen_extra_classes.py): the reserve profile id changes at the boot; the primary back / not verifiable for a while
    if case.get('renumber_reserve_s', 0) > 0:
        ev.append((case['renumber_reserve_s'], 'renumber_reserve', None, None))
    if case.get('primary_unverified_s', 0) > 0:        # the primary is not provable for this long after the boot (its tunnel is down)
        ev += [(0, 'set', 'pf', True), (case['primary_unverified_s'], 'set', 'pf', False)]
    if case.get('primary_back_s', -1) >= 0 and case['auto_at_cut'] == 'reserve_renumbered':
        ev.append((case['primary_back_s'], 'set', 'pf', False))
    ntp = 600 if case['clock'] == 'ntp_late_10min' else max(case['wan_late_s'], 0) + NTP_AFTER_WAN
    if case['clock'] not in ('back_during_off', 'forward_during_off'):    # no NTP correction in those two
        ev.append((ntp, 'ntp', None, None))
    ev.append((MODULES, 'modules', None, None))
    return [{'dt': dt, 'e': e, 'k': k, 'v': v} for dt, e, k, v in ev]


IMPLICIT = {'off': [], 'starting': ['start'], 'observing_primary': ['start'], 'switching_applying': ['start'],
            'on_reserve': ['start'], 'held_reserve': ['start'], 'stopping': ['start', 'stop']}
OWNER = {'none': [], 'start': ['start'], 'stop': ['stop'], 'stop_then_start': ['stop', 'start'],
         'start_then_stop': ['start', 'stop'], 'start_twice': ['start', 'start']}
RECUT = {  # boot_phase_at_recut -> trigger on the product state (evaluated on observe() after product writes / passes)
    'resume_attempt': {'field': 'mon_n', 'ge': 1, 'then': 'tear'},
    'pair_begin': {'field': 'sess', 'in': ['STARTING', 'CONNECTING', 'SETTLING'], 'then': 'tear'},
    'resumed_running': {'field': 'running', 'eq': True, 'then': 'delay'},
}


EXTRA_CLASSES = ('reserve_renumbered', 'restoring')
PRE_BACK = 700          # 'restoring': the primary is healthy again here (pre), the return to it starts after its stability dwell
RESTORING_TMAX = 1500   # fallback cut instant when no RESTORING journal write appears


def compile_extra(case):
    """ Extra classes of 10.11.2026 (MT3000 P3 findings). No owner clicks after the Start.
    reserve_renumbered: like on_reserve (primary dead, COMMITTED on the reserve at the cut), the cut at 1200 s; at the boot the
        reserve profile id is renumbered (renumber_reserve_s) and the primary comes back at primary_back_s (-1: never).
    restoring: the primary died, Auto is on the reserve, the primary is healthy again from PRE_BACK; the cut tears the RESTORING
        write of the return to the primary (cond jr in RESTORING, then tear); the primary is not verifiable for
        primary_unverified_s after the boot."""
    a = case['auto_at_cut']
    off = float(case['off_s'])
    policy = case['return_policy']
    pre = [{'t': 1, 'e': 'policy', 'v': policy}, {'t': PRE_START, 'e': 'owner_start'}, {'t': PRE_STABLE, 'e': 'set', 'k': 'pf', 'v': True}]
    if a == 'reserve_renumbered':
        cuts = [{'ref': 'abs', 'arm': T_CLICK, 'cond': {'field': 'any_write'}, 'then': 'tear', 'tmax': T_CLICK + 2.0, 'off': off}]
    else:
        pre.append({'t': PRE_BACK, 'e': 'set', 'k': 'pf', 'v': False})
        cuts = [{'ref': 'abs', 'arm': PRE_BACK, 'cond': {'field': 'jr', 'in': ['RESTORING']}, 'then': 'tear', 'tmax': RESTORING_TMAX, 'off': off}]
    return {'id': case['id'], 'kind': 'matrix', 'clock': case['clock'], 'pre': sorted(pre, key=lambda x: x['t']),
            'cuts': cuts, 'boot': _boot_template(case), 'boot_defaults': None,
            'final': {'f15': F15, 'hour': HOUR, 'hour11': HOUR11}, 'pf_persist': a == 'reserve_renumbered',
            'expect': {'last': 'start', 'held': False, 'on_reserve': a == 'reserve_renumbered', 'renumber': False,
                       'reserve_renumber': case.get('renumber_reserve_s', 0) > 0,
                       'auth': case['reserve_auth_fail_s'], 'wan_late': case['wan_late_s'], 'policy': policy,
                       'clock': case['clock'], 'burst_n': 1, 'auto_at_cut': a}}


def compile_case(case):
    """Matrix case -> world. Expected owner decision from the spec (R1), never from an LLM."""
    a = case['auto_at_cut']
    if a in EXTRA_CLASSES:
        return compile_extra(case)
    pre = []
    policy = case['return_policy']
    pre.append({'t': 1, 'e': 'policy', 'v': 'hold_reserve' if a == 'held_reserve' else policy})
    clicks = OWNER[case['owner_before']]
    implicit = IMPLICIT[a]
    t_click = T_CLICK
    if a in ('observing_primary', 'on_reserve', 'held_reserve', 'switching_applying', 'stopping'):
        pre.append({'t': PRE_START, 'e': 'owner_start'})
    if a == 'on_reserve':
        pre.append({'t': PRE_STABLE, 'e': 'set', 'k': 'pf', 'v': True})          # primary provider dead, stays dead
    if a == 'held_reserve':
        pre += [{'t': PRE_STABLE, 'e': 'set', 'k': 'pf', 'v': True}, {'t': 700, 'e': 'set', 'k': 'pf', 'v': False}]
    first_click = t_click - max(len(clicks) - 1, 0)
    if a == 'starting':
        pre.append({'t': first_click - 1, 'e': 'owner_start'})               # the Start in flight when the owner clicks
    if a == 'switching_applying':
        pre.append({'t': first_click - 2, 'e': 'set', 'k': 'pf', 'v': True})  # the switch in flight; primary back after the boot
    if a == 'stopping':
        pre.append({'t': first_click - 1, 'e': 'owner_stop'})
    for i, c in enumerate(clicks):
        pre.append({'t': first_click + i, 'e': 'owner_' + c})
    if policy != ('hold_reserve' if a == 'held_reserve' else policy):
        pass
    last = (implicit + clicks)[-1] if (implicit + clicks) else 'none'
    off = float(case['off_s'])
    offset = float(case['owner_offset_s'])
    cuts = []
    if case['owner_before'] == 'none' or offset < 1:
        # the cut inside the next pass: the next product flash write is torn (atomic-write semantics), else at t_max
        cuts.append({'ref': 'abs', 'arm': t_click, 'cond': {'field': 'any_write'}, 'then': 'tear', 'tmax': t_click + (offset if offset else 2.0),
                     'off': off})
        if offset == 0 and case['owner_before'] != 'none':
            cuts[-1]['tmax'] = t_click          # right after the click returned, before any pass (no write in between)
            cuts[-1]['cond'] = None
    else:
        cuts.append({'ref': 'abs', 'arm': t_click + offset, 'cond': None, 'tmax': t_click + offset, 'off': off})
    for _ in range(case['burst_n'] - 1):
        ph = case['boot_phase_at_recut']
        gap = float(case['burst_gap_s'])
        if ph == 'before_our_modules':
            cuts.append({'ref': 'boot', 'arm': 0, 'cond': None, 'tmax': min(gap, MODULES - 1), 'off': off})
        elif ph == 'vendor_settling':
            cuts.append({'ref': 'boot', 'arm': 0, 'cond': None, 'tmax': MODULES + min(gap, SETTLE_END - MODULES - 1), 'off': off})
        else:
            c = dict(RECUT[ph])
            cuts.append({'ref': 'boot', 'arm': MODULES, 'cond': c, 'then': c.pop('then'), 'delay': gap,
                         'tmax': MODULES + 900 + gap, 'off': off})
    return {'id': case['id'], 'kind': 'matrix', 'clock': case['clock'], 'pre': sorted(pre, key=lambda x: x['t']),
            'cuts': cuts, 'boot': _boot_template(case), 'boot_defaults': None,
            'final': {'f15': F15, 'hour': HOUR, 'hour11': HOUR11}, 'pf_persist': a == 'on_reserve',
            'expect': {'last': last, 'held': a == 'held_reserve', 'on_reserve': a == 'on_reserve', 'renumber': case['peer_renumbered'],
                       'auth': case['reserve_auth_fail_s'], 'wan_late': case['wan_late_s'], 'policy': 'hold_reserve' if a == 'held_reserve' else policy,
                       'clock': case['clock'], 'burst_n': case['burst_n'], 'auto_at_cut': a}}


# ------------------------------------------------------------------------------------------------ DeepSeek timelines
OUTPUTS = {'pair_begin', 'pair_running', 'resume_attempt'}   # what the SYSTEM does: predictions, never inputs


def compile_timeline(tl):
    """DeepSeek timeline -> world, or (None, reason). Impossible sequences are normalised and counted."""
    fixes = []
    try:
        events = [(float(e['t']), str(e['e']).strip()) for e in tl['events']]
    except (KeyError, TypeError, ValueError):
        return None, 'unparsable', fixes
    if not events:
        return None, 'empty', fixes
    if any(events[i][0] > events[i + 1][0] for i in range(len(events) - 1)):
        fixes.append('unsorted')
        events.sort(key=lambda x: x[0])
    shift = 0.0
    pre = [{'t': 1, 'e': 'policy', 'v': 'healthy_primary'}]
    last_owner = None
    if tl.get('auto_at_start') == 'on':
        pre.append({'t': PRE_START, 'e': 'owner_start'})
        last_owner = 'start'
        shift = 900.0
    out = []
    powered = True
    boots = []           # power_on times
    boot_mod = False
    torn_armed = False
    tunnel_down = {'primary': False, 'reserve': False}
    for t, e in events:
        t += shift
        m = re.match(r'^([a-z_]+)(?:\((.*)\))?$', e)
        if not m:
            fixes.append('bad-event:' + e[:30])
            continue
        name, arg = m.group(1), (m.group(2) or '')
        if name == 'power_off':
            if not powered:
                fixes.append('off-while-off')
                continue
            powered = False
            out.append({'t': t, 'e': 'power_off', 'torn': torn_armed})
            torn_armed = False
            continue
        if name == 'power_on':
            if powered:
                fixes.append('on-while-on')
                continue
            powered = True
            boot_mod = False
            boots.append(t)
            out.append({'t': t, 'e': 'power_on'})
            continue
        if name == 'clock_jump':
            try:
                d = float(arg)
            except ValueError:
                fixes.append('jump-no-value')
                continue
            out.append({'t': t, 'e': 'jump', 'v': d})
            continue
        if not powered:
            fixes.append('while-off:' + name)
            continue
        if name in OUTPUTS:
            continue
        if name == 'owner_start' or name == 'owner_stop':
            out.append({'t': t, 'e': name})
            last_owner = name[6:]
        elif name == 'our_modules_loaded':
            if not boots:
                fixes.append('modules-before-first-boot')
                continue
            if boot_mod:
                fixes.append('modules-twice')
                continue
            boot_mod = True
            out.append({'t': t, 'e': 'modules'})
        elif name == 'vendor_settling_start':
            out.append({'t': t, 'e': 'set', 'k': 'settling', 'v': True})
        elif name == 'vendor_settling_end':
            out.append({'t': t, 'e': 'set', 'k': 'settling', 'v': False})
        elif name in ('wan_up', 'wan_down'):
            out.append({'t': t, 'e': 'set', 'k': 'wan', 'v': name == 'wan_up'})
        elif name == 'ntp_synced':
            out.append({'t': t, 'e': 'ntp'})
        elif name in ('auth_failed', 'auth_ok'):
            k = 'pf' if arg == 'primary' else 'auth'
            out.append({'t': t, 'e': 'set', 'k': k, 'v': name == 'auth_failed'})
        elif name == 'peer_renumbered':
            out.append({'t': t, 'e': 'renumber'})
        elif name == 'reserve_renumbered':        # the RESERVE profile id changed (10.11.2026 MT3000 P3); not a peer renumbering
            out.append({'t': t, 'e': 'renumber_reserve'})
        elif name in ('tunnel_down', 'tunnel_up'):
            which = [w for w in ('primary', 'reserve') if w in (arg or 'primary')]
            for w in which:
                if name == 'tunnel_down':
                    tunnel_down[w] = True
                    out.append({'t': t, 'e': 'set', 'k': 'pf' if w == 'primary' else 'rf', 'v': True})
                elif tunnel_down[w]:            # recovery of a provider fault; otherwise a predicted output
                    tunnel_down[w] = False
                    out.append({'t': t, 'e': 'set', 'k': 'pf' if w == 'primary' else 'rf', 'v': False})
        elif name == 'flash_write_started':
            torn_armed = True
        elif name == 'flash_write_done':
            torn_armed = False
        else:
            fixes.append('unknown:' + name)
    if not powered:
        fixes.append('ends-powered-off')
        t_end = (out[-1]['t'] if out else 0) + 10
        out.append({'t': t_end, 'e': 'power_on'})
        boots.append(t_end)
        powered = True
    if not boots:
        return None, 'no-power-cut', fixes
    # per boot: settling/wan defaults when the timeline says nothing; modules default MODULES after power-on
    allev = []
    bounds = boots + [float('inf')]
    on_pos = [j for j, x in enumerate(out) if x['e'] == 'power_on']      # boots[i] is the time of out[on_pos[i]] (when they match)
    for i, p in enumerate(boots):
        seg = [x for x in out if p <= x['t'] < bounds[i + 1] and x['e'] != 'power_on']
        # the boot ends at its first power_off; a default event must happen inside the boot, never in the next one
        k = on_pos[i] if i < len(on_pos) else len(out)
        end = min([x['t'] for x in out[k:] if x['e'] == 'power_off'] + [bounds[i + 1]])
        if not any(x['e'] == 'modules' for x in seg):
            if p + MODULES < end:
                fixes.append('modules-default')
                allev.append({'t': p + MODULES, 'e': 'modules'})
            else:
                fixes.append('modules-default-skipped')
        if not any(x['e'] == 'set' and x['k'] == 'wan' for x in seg) and p + 30 < end:
            allev.append({'t': p + 30, 'e': 'set', 'k': 'wan', 'v': True})
        allev += [{'t': p, 'e': 'set', 'k': 'wan', 'v': False}]
        sett = [x for x in seg if x['e'] == 'set' and x['k'] == 'settling']
        if sett and sett[-1]['v'] is True:
            if sett[-1]['t'] + 120 < end:
                fixes.append('settling-no-end')
                allev.append({'t': sett[-1]['t'] + 120, 'e': 'set', 'k': 'settling', 'v': False})
            else:
                fixes.append('settling-no-end-skipped')
    for i, x in enumerate(out):
        if x['e'] == 'power_off' and x.get('torn'):
            nxt = [y['t'] for y in out[i + 1:] if y['e'] == 'power_on']
            x['win'] = min(2.0, (nxt[0] - x['t']) / 2.0) if nxt else 2.0
    # power_on first at one instant (as before); a power_off at the instant of a power_on keeps its place in `out` (off, on stays
    # off, on - a zero-length cut must not leave the router off for the following boot)
    both = {x['t'] for x in out if x['e'] == 'power_on'} & {x['t'] for x in out if x['e'] == 'power_off'}
    events = sorted(pre + out + allev, key=lambda x: (x['t'], 0 if x['e'] == 'power_on' or (x['e'] == 'power_off' and x['t'] in both) else 1))
    # a modules event placed after the next power_off of its boot (late default) would be dropped by the driver
    lastp = boots[-1]
    return {'id': tl['id'], 'kind': 'timeline', 'clock': 'timeline', 'pre': events, 'cuts': [], 'boot': [],
            'final': {'f15': F15, 'hour': HOUR, 'hour11': HOUR11}, 'last_power_on': lastp, 'pf_persist': False,
            'expect': {'last': last_owner or 'none', 'held': False, 'on_reserve': False,
                       'renumber': any(x['e'] == 'renumber' for x in out), 'auth': 0, 'wan_late': 0, 'policy': 'healthy_primary',
                       'clock': 'timeline', 'burst_n': len(boots), 'auto_at_cut': tl.get('auto_at_start')}}, None, fixes


if __name__ == '__main__':
    import sys
    for line in open(sys.argv[1], encoding='utf-8'):
        row = json.loads(line)
        print(json.dumps(compile_case(row) if 'pattern' in row else compile_timeline(row)[0])[:600])
        break
