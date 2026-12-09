#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Trace conformance of the lane apply (lanes step 3b part 2) against the lanes model of model.py (--lanes N).

The drivers (router/tests/trace_driver_lanes.py, router/tests/lua/trace_driver_lanes.lua; the same scenarios) run the
REAL supervisor code - pair_auto.lane_start / lane_resume_boot and the Lua twins - on the fake router of the lanes tests
and record after every event what the product files and the fake router say:

  jr          the lane journal phase (flash), NONE when absent
  lc          the pair session holds lane_change
  rt          per lane: protocol first in the route_policy order (1 | 2), server moved (parity of the two tunnels'
              servers), the enable flag of the protocol 2 rule
  bound       the pair session matches the live router (network identity, protected fingerprints, state_order_matches,
              the remembered selected policy): the pair would see no outside edit
  req         the dispatcher's hand-off the driver wrote ('-' none), up / pup / wan  the driver's tunnels, pair lane, WAN
  auto, owner the owner's Auto is on; an owner control request waits (auto_control.owner_waiting): 'pass_stop' presses
              Stop at the first probe of the verification, 'stop_honoured' lets it through after the pass

For every step the checker keeps the set of model states consistent with the trace (hidden: the program counter, orig,
plan, verified) and searches the model successors allowed for the event: an environment event its ENV step, 'dispatch'
the monitor's DISPATCH (or nothing), 'pass' the supervisor's steps from IDLE back to IDLE, 'crash@k'/'power@k' the
supervisor's steps then CRASH / POWER, 'boot' the start from B0 to IDLE. No matching state = a NON-CONFORMING step (a
product bug or a model gap). Every matched state is checked against the lanes invariants. Used by trace_check.py.
"""
import collections
import json
import random
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import model as M  # noqa: E402

ENV = {'p1_down': 'ENV lane 1 protocol 1 tunnel down', 'p1_up': 'ENV lane 1 protocol 1 tunnel up',
       'p2_down': 'ENV lane 1 protocol 2 tunnel down', 'p2_up': 'ENV lane 1 protocol 2 tunnel up',
       'pair_down': 'ENV the pair lane down', 'pair_up': 'ENV the pair lane up', 'wan_down': 'ENV WAN down', 'wan_up': 'ENV WAN up'}
FREE = ('new_good', 'new_bad')   # the outcome of a server move's verification: a free choice of the model
CFG = None


def cfg():
    import argparse
    return argparse.Namespace(lanes_faults=False, lanes_foreign=True, lanes_mutant=None)


def project(s):
    """The observed fields of a model state; bound only at rest (IDLE): inside an interrupted server move the network is
    between its two uci commits, which the model's rule state does not carry (None = not compared)."""
    return {'jr': s.jr, 'lc': s.lc, 'rt': [list(x) for x in s.rt], 'bound': (s.ss == s.rt and not s.fe) if s.pc == ('IDLE',) else None,
            'req': s.req, 'up': [list(x) for x in s.up], 'pup': s.pup, 'wan': s.wan, 'auto': s.auto, 'owner': s.stopreq}


def matches(proj, obs):
    return all(v is None or obs.get(k) == v for k, v in proj.items())


def initial(obs):
    rt = tuple(tuple(x) for x in obs['rt'])
    return M.LS(rt=rt, ss=rt, up=tuple(tuple(x) for x in obs['up']), pup=obs['pup'], wan=obs['wan'], auto=obs['auto'], stopreq=obs['owner'])


def _sup(label, tags, foreign, stop=False):
    if label.startswith('P0') or label.startswith('P1'):
        return False   # a pair transaction is not part of a lane pass in the drivers
    if 'foreign' in tags:
        return foreign
    if 'owner' in tags:
        return stop and label == 'OWNER Stop pressed'
    return bool(tags & {'sup', 'lane-write', 'lane-start'}) and not (tags & {'crash', 'power', 'env', 'dispatch'})


def _closure(c, start, foreign, limit=200, stop=False):
    seen = {start}
    frontier = [start]
    out = []
    for _ in range(limit):
        nxt = []
        for s in frontier:
            for label, n, tags in M.lane_steps(s, c):
                if not _sup(label, tags, foreign, stop):
                    continue
                out.append((s, label, n, tags))
                if n not in seen:
                    seen.add(n)
                    nxt.append(n)
        if not nxt:
            break
        frontier = nxt
    return seen, out


def step(c, cands, event, obs):
    out = set()
    for s in cands:
        if event in ENV:
            out.add(s)   # the driver sets a value: already so, nothing changed
            for label, n, tags in M.lane_steps(s, c):
                if label == ENV[event]:
                    out.add(n)
        elif event in FREE:
            out.add(s)
        elif event == 'dispatch':
            want, wl = M.lane_want(s)   # the drivers manage lane 1 only (managed = 1)
            out.add(s._replace(req=want, rl=wl) if (want, wl) != (s.req, s.rl) else s)
        elif event == 'stop_honoured':
            for label, n, tags in M.lane_steps(s, c):
                if label == 'OWNER Stop honoured':
                    out.add(n)
        elif event == 'pass_stop':
            seen, _ = _closure(c, s, False, stop=True)
            for n in seen:
                if n.pc == ('IDLE',) and n != s:
                    out.add(n)
        elif event in ('pass', 'pass_foreign'):
            seen, _ = _closure(c, s, event == 'pass_foreign')
            for n in seen:
                if n.pc == ('IDLE',) and (n != s or s.req == '-'):
                    out.add(n)
        elif event.split('@')[0] in ('crash', 'power'):
            seen, _ = _closure(c, s, False)
            kind = 'CRASH' if event.startswith('crash') else 'POWER'
            for n in seen:
                for label, m, tags in M.lane_steps(n, c):
                    if label.startswith(kind):
                        out.add(m)
        elif event == 'boot':
            seen, _ = _closure(c, s, False)
            for n in seen:
                if n.pc == ('IDLE',) and n != s:
                    out.add(n)
    return {n for n in out if matches(project(n), obs)}


def invariant(s):
    bad = []
    if s.pc == ('IDLE',) and s.ss != s.rt and not s.fe and s.jr != 'FAILED':
        bad.append('LANE-EXTERNAL')
    if M.lane_leak(s):
        bad.append('LANE-LEAK')
    if not M.lane_atomic(s):
        bad.append('LANE-ATOMIC')
    return bad


def check(traces):
    """-> {'traces', 'steps', 'findings': [{scenario, index, event, obs}], 'invariants': Counter, 'errors': [..]}"""
    c = cfg()
    result = {'traces': 0, 'steps': 0, 'findings': [], 'invariants': collections.Counter(), 'errors': []}
    for trace in traces:
        result['traces'] += 1
        if trace.get('error'):
            result['errors'].append({'scenario': trace['name'], 'error': trace['error']})
            continue
        rows = trace['steps']
        cands = {initial(rows[0]['obs'])}
        for index, row in enumerate(rows[1:], 1):
            result['steps'] += 1
            nxt = step(c, cands, row['event'], row['obs'])
            if not nxt:
                result['findings'].append({'scenario': trace['name'], 'index': index, 'event': row['event'], 'obs': row['obs'],
                                           'history': [r['event'] for r in rows[max(1, index - 6):index + 1]]})
                break
            for s in nxt:
                for name in invariant(s):
                    result['invariants'][name] += 1
            cands = nxt
    return result


def signature(f):
    return 'LANES:%s' % f['event'].split('@')[0]


def parity(py, lu):
    by = {t['name']: t for t in lu}
    diffs = []
    for t in py:
        other = by.get(t['name'])
        if other is None or [r['event'] for r in t.get('steps', [])] != [r['event'] for r in other.get('steps', [])]:
            diffs.append({'scenario': t['name'], 'what': 'events differ or missing'})
            continue
        for i, (a, b) in enumerate(zip(t['steps'], other['steps'])):
            if a['obs'] != b['obs']:
                diffs.append({'scenario': t['name'], 'index': i, 'event': a['event'],
                              'fields': {k: [a['obs'].get(k), b['obs'].get(k)] for k in a['obs'] if a['obs'].get(k) != b['obs'].get(k)}})
                break
    return diffs


def selftest(traces):
    """Mutated observations must be rejected: the checker has teeth (a session not re-bound, a router not rolled back)."""
    c = cfg()
    caught, missed = 0, []
    for trace in traces:
        rows = trace.get('steps') or []
        for index, row in enumerate(rows[1:], 1):
            if row['event'] not in ('pass', 'boot'):
                continue
            cands = {initial(rows[0]['obs'])}
            ok = True
            for r in rows[1:index]:
                cands = step(c, cands, r['event'], r['obs'])
                if not cands:
                    ok = False
                    break
            if not ok:
                continue
            for name, mutate in (('unbound', lambda o: dict(o, bound=not o['bound'])),
                                 ('rules', lambda o: dict(o, rt=[[3 - o['rt'][0][0]] + o['rt'][0][1:]] + o['rt'][1:]))):
                if step(c, cands, row['event'], mutate(row['obs'])):
                    missed.append('selftest: %s step %d mutation %s accepted' % (trace['name'], index, name))
                else:
                    caught += 1
            break
    return caught, missed


def generate(count=24, seed=20261109, length=14):
    """Scenarios for both drivers: environment changes, the dispatcher's hand-off, a pass, a crash or a power cut inside it
    (crash@k: the k-th router command of the pass) followed by the supervisor start, a foreign edit last."""
    rnd = random.Random(seed)
    out = []
    for n in range(count):
        lanes = 1 + n % 3
        events = []
        start = 'jumped' if n % 5 == 4 else 'before'
        while len(events) < length:
            for _ in range(rnd.randint(1, 3)):
                events.append(rnd.choice(list(ENV) + list(FREE)))
            events.append('dispatch')
            roll = rnd.random()
            if roll < 0.45:
                events.append('pass')
            elif roll < 0.75:
                events += ['crash@%d' % rnd.randint(1, 24), 'boot']
            else:
                events += ['power@%d' % rnd.randint(1, 24), 'boot']
        if n % 6 == 5:
            events += ['p1_down', 'p2_up', 'pair_up', 'wan_up', 'dispatch', 'pass_foreign']
        elif n % 6 == 2:   # coordinator 09.11.2026: the owner presses Stop while a lane change is being verified
            events += ['p1_down', 'p2_up', 'pair_up', 'wan_up', 'new_good', 'dispatch', 'pass_stop', 'stop_honoured']
        out.append({'name': 'lanes-%02d' % n, 'lanes': lanes, 'start': start, 'events': events})
    return out


if __name__ == '__main__':
    data = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    r = check(data)
    print(json.dumps({k: (dict(v) if isinstance(v, collections.Counter) else v) for k, v in r.items()}, indent=1, default=str)[:4000])
