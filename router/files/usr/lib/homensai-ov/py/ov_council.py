# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-161 council (owner 28.12.2026): the scientific methods of the project as NEURONS. The PURE part (no files, clocks or
commands). Lua twin: lua/ov_council.lua - only + - * / and floor, the same order of additions.
Two nets, each neuron = one method with its own memory and its own opinion:
  ALARM   «a probe of the tunnel that carries was just lost: does a real outage begin (a dead verdict within WAIT s)?» NEURONS below: each
          turns its fact into a bucket and remembers how such buckets ended (alarm_keys / alarm_p); the output neuron adds the opinions with
          weights that learn after every answer (alarm_learn). It forecasts only: nothing is switched by it.
  CHOICE  «which of the spare servers answers now?» Five memories of a server (1 h, 6 h, 24 h, 4 days, the hour of the day) and an Elo rating
          against the servers checked beside it (vote_add), added with FIXED weights (vote): on the records of the MT6000 (18-28.12, 9478
          pairs of servers checked within 5 minutes with different answers) the fixed sum put the right one first in 0.58 [0.54; 0.62], the
          speed table in 0.50; weights that learn were worse. ov_ctl uses it only for the ORDER of servers that are otherwise equal.
Times: `hour` = whole hours of the wall clock."""
import math

from ov_neuro import P, clamp, num

# ------------------------------------------------ the choice of a server
KEEP = (0.5, 0.8908987181403393, 0.9715319411536059, 0.9928057204912689)  # an hour of forgetting: half in 1 h, 6 h, 24 h, 96 h
SHARE = (0.1, 0.2, 0.2, 0.2)
ELO, SLOT = 0.3, 0.1
ELO_STEP, SLOT_KEEP = 0.075, 0.97
OLD = 720  # h without a check: the memory says nothing
WHO_MAX = 300  # characters of a server's key and host
NEAR = 300  # s: servers checked this close to each other are compared
STEP = 20  # votes are rounded to 1/20: closer ones are equal, the learned speed decides between them


def vote_new(who, hour):
    """h = the hour the counters were aged to, q = the hour of the last check"""
    return {'who': who, 'h': hour, 'q': hour, 'c': [[0.0, 0.0] for _ in KEEP], 'e': 0.0, 's': [[0.0, 0.0] for _ in range(6)]}


def vote_age(v, hour):
    """A clock that went back (not synchronised yet) ages nothing."""
    n = hour - v['h']
    if n <= 0:
        return v
    if hour - v['q'] > OLD:
        return vote_new(v['who'], hour)
    for c, k in zip(v['c'], KEEP):
        for _ in range(int(n)):
            c[0], c[1] = c[0] * k, c[1] * k
    v['h'] = hour
    return v


def _part(a, b):
    """-0.6 .. 0.4; 0 = nothing known (most servers answer: one silence weighs more than one answer)"""
    return 2 * (a + 1.6) / (a + b + 2) - 1.6


def vote(v, hour):
    s = 0.0
    for c, k in zip(v['c'], SHARE):
        s = s + k * _part(c[0], c[1])
    s = s + ELO * v['e']
    c = v['s'][int(math.floor(hour / 4) % 6)]
    return s + SLOT * _part(c[0], c[1])


def slot(v, hour):
    """The opinion of the hour of the day."""
    c = v['s'][int(math.floor(hour / 4) % 6)]
    return _part(c[0], c[1])


def vote_round(x):
    return math.floor(x * STEP + 0.5) / STEP


def vote_add(v, y, near, hour):
    """One answered check: y = 1 / 0, near = the answers of the OTHER servers checked within NEAR s before it."""
    v['q'] = hour
    for c in v['c']:
        c[0 if y == 1 else 1] += 1
    if near:
        s = 0
        for q in near:
            s += q
        v['e'] = clamp(v['e'] + ELO_STEP * (y - min(0.98, (s + 1) / (len(near) + 1.3))), -1.0, 1.0)
    c = v['s'][int(math.floor(hour / 4) % 6)]
    c[0], c[1] = c[0] * SLOT_KEEP, c[1] * SLOT_KEEP
    c[0 if y == 1 else 1] += 1
    return v


# ------------------------------------------------ the alarm at the first lost probe
NEURONS = ('age', 'server', 'tunnel', 'misses', 'shock', 'loss', 'rtt', 'others', 'hour', 'proto', 'chain', 'level')
NN = len(NEURONS)
WAIT = 10  # s
TAB_KEEP, ALL_KEEP, PRIOR = 0.97, 0.99, 4
LEARN = 0.05
TAB_MAX = 200


def _cut(v, marks):
    n = 0
    for m in marks:
        if v >= m:
            n += 1
    return n


def _age(age):
    """0 = young (under 10 minutes), 2 = near a whole multiple of two hours (the drops of the MT6000 gather there), 1 / 3 = younger / older"""
    if age < 600:
        return 0
    turn = age - math.floor(age / 7200) * 7200
    if age > 3600 and (turn < 180 or turn > 7020):
        return 2
    return 1 if age < 6600 else 3


def alarm_keys(f):
    """The facts at the first lost probe -> one bucket per neuron ('neuron:bucket').
    f = {age: s this server carries | None (the daemon came later), sid, tid, hour: misses that opened an alarm in the last hour, out: s since the last outage | None,
    lost: lost probes in 10 minutes, fast / slow: the round trip now / usual (ms) | None, bad / of: other tunnels silent now / asked,
    slot: 0..7 (3 h of the day), proto, last: the ends of the last two alarms ('' '0' '01' ...)}"""
    slow = f.get('slow')
    out = f.get('out')
    b = [9 if f.get('age') is None else _age(f['age']), f['sid'], f['tid'], _cut(f['hour'], (1, 3, 8)), 3 if out is None else _cut(out, (300, 3600, 21600)), _cut(f['lost'], (2, 6, 30)),
         9 if slow is None else _cut(f['fast'] / max(slow, 5), (0.9, 1.1, 1.3)), 0 if f['bad'] == 0 else 1 if f['bad'] * 2 < f['of'] else 2,
         f['slot'], f['proto'], f['last'], 9 if slow is None else _cut(slow, (40, 60, 100))]
    return ['%d:%s' % (i, x) for i, x in enumerate(b)]


def alarm_new():
    return {'w': [1.0 / 3] * NN, 'b': 0.0, 'all': [0.0, 0.0], 'tab': {}, 'n': 0, 'hit': 0, 'err': 0.0, 'plain': 0.0}


def alarm_p(al, keys):
    """-> (p of an outage, the opinion of every neuron, the plain share of outages)"""
    mid = (al['all'][0] + 1) / (al['all'][0] + al['all'][1] + 2)
    ps, z = [], al['b'] + 4 * (2 * mid - 1)
    for i in range(NN):
        c = al['tab'].get(keys[i]) or (0.0, 0.0)
        p = (c[0] + PRIOR * mid) / (c[0] + c[1] + PRIOR)
        ps.append(p)
        z = z + 8 * al['w'][i] * (p - mid)
    return P(z), ps, mid


def alarm_learn(al, keys, got, y):
    """got = what alarm_p said BEFORE the answer; y = 1 (an outage) / 0. Changed in place."""
    p, ps, mid = got
    al['n'] += 1
    al['hit'] += y
    al['err'] += (p - y) * (p - y)
    al['plain'] += (mid - y) * (mid - y)
    g = (p - y) * LEARN
    for i in range(NN):
        al['w'][i] = clamp(al['w'][i] - g * 8 * (ps[i] - mid), -4.0, 4.0)
        c = al['tab'].setdefault(keys[i], [0.0, 0.0])
        c[0], c[1] = c[0] * TAB_KEEP, c[1] * TAB_KEEP
        c[0 if y == 1 else 1] += 1
    al['b'] = clamp(al['b'] - g * 2, -4.0, 4.0)
    a = al['all']
    a[0], a[1] = a[0] * ALL_KEEP, a[1] * ALL_KEEP
    a[0 if y == 1 else 1] += 1
    while len(al['tab']) > TAB_MAX:
        best = None
        for k in sorted(al['tab']):
            c = al['tab'][k]
            if best is None or c[0] + c[1] < best[0]:
                best = (c[0] + c[1], k)
        del al['tab'][best[1]]
    return al


# ------------------------------------------------ kept with the brain of ov_neurod
def r6(v):
    return math.floor(v * 1000000 + 0.5) / 1000000


def packed(votes, al):
    return {'v': 1,
            'votes': {k: {'who': v['who'], 'h': v['h'], 'q': v['q'], 'e': r6(v['e']), 'c': [[r6(x) for x in c] for c in v['c']],
                          's': [[r6(x) for x in c] for c in v['s']]} for k, v in votes.items()},
            'alarm': {'w': [r6(x) for x in al['w']], 'b': r6(al['b']), 'all': [r6(x) for x in al['all']], 'n': al['n'], 'hit': al['hit'],
                      'err': r6(al['err']), 'plain': r6(al['plain']), 'tab': {k: [r6(x) for x in c] for k, c in al['tab'].items()}}}


def _pairs(x, n):
    if not isinstance(x, list) or len(x) != n:
        return None
    out = []
    for c in x:
        if not (isinstance(c, list) and len(c) == 2 and num(c[0], 0, 1e6) and num(c[1], 0, 1e6)):
            return None
        out.append([c[0], c[1]])
    return out


def votes_read(doc):
    """The kept votes; a damaged server is dropped, the others stay."""
    out = {}
    d = doc.get('votes') if isinstance(doc, dict) and doc.get('v') == 1 else None
    for k, v in (d.items() if isinstance(d, dict) else ()):
        if not isinstance(v, dict) or not isinstance(v.get('who'), str) or len(v['who']) > WHO_MAX or not num(v.get('h'), 0) or not num(v.get('q'), 0) or not num(v.get('e'), -1, 1):
            continue
        c, s = _pairs(v.get('c'), len(KEEP)), _pairs(v.get('s'), 6)
        if c is not None and s is not None:
            out[k] = {'who': v['who'], 'h': math.floor(v['h']), 'q': math.floor(v['q']), 'c': c, 'e': v['e'], 's': s}
    return out


def alarm_read(doc):
    """The kept alarm net, whole or a new one."""
    a = doc.get('alarm') if isinstance(doc, dict) and doc.get('v') == 1 else None
    if not isinstance(a, dict) or not isinstance(a.get('w'), list) or len(a['w']) != NN or not all(num(x, -4, 4) for x in a['w']):
        return alarm_new()
    al = _pairs([a.get('all')], 1)
    if al is None or not num(a.get('b'), -4, 4) or not all(num(a.get(k), 0) for k in ('n', 'hit', 'err', 'plain')):
        return alarm_new()
    tab = {}
    for k, c in (a['tab'].items() if isinstance(a.get('tab'), dict) else ()):
        p = _pairs([c], 1)
        if p is None:
            return alarm_new()
        tab[k] = p[0]
    return {'w': list(a['w']), 'b': a['b'], 'all': al[0], 'tab': tab, 'n': math.floor(a['n']), 'hit': math.floor(a['hit']), 'err': a['err'],
            'plain': a['plain']}
