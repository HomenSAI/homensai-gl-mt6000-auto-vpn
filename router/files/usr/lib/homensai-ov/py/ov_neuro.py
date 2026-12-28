# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-158 neuro: the PURE part (no files, clocks or commands). Lua twin: lua/ov_neuro.lua - same numbers to the last bit,
so only + - * / and floor, explicit loops (no sum(): it rounds differently), the same order of additions.
  out_step / late_step / label     what is recorded: an outage and its seconds, the case of the 126th second, the answer of a check
  rule_p / cnt_* / bandit_p        two plain forecasts of «will this server answer within 10 s»
  signs / net_p                    the net: 8 signs, 6 neurons, 61 whole numbers / 4096
  brain_* / learn                  the net learns ON the router: a student (fractions) steps after every answered check, a champion
                                   (whole numbers) takes its place only when the student was closer on checks it had not seen
The net forecasts only: nothing here chooses a server."""
import math

LATE, DEAD_AT, SEEN = 127, 180, 120      # s: a case opens at 127 <= age < 180 and is watched for 120 s
CAP = 300.0                              # s: one outage never weighs more
HOUR = 0.8908987181403393                # 0.5 ** (1 / 6): the bandit forgets half in 6 hours
DAY_HOUR = 0.9715319411536059            # 0.5 ** (1 / 24): the same for the 24-hour counter
NW, NSIGN, NHID = 61, 8, 6
SIGNS_REV = 1                            # another meaning of the signs = another number = a new net
RATE, SHRINK = 0.02, 0.0001              # one step of learning
MARGIN = 0.95                            # the student must be this much closer than everybody else
DUEL_NEED = 20                           # so many «no» and «yes» before the champion is judged


def num(v, lo=-1e15, hi=1e15):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and lo <= v <= hi


def clamp(v, lo, hi):
    return lo if not num(v) or v < lo else hi if v > hi else v


# ------------------------------------------------ outages and the seconds without connection
def out_step(o, f):
    """Once a tick, main pair. f = {now, ok, dead, wan, ep}: ok = the carrier answered OUR request in this tick (True / False;
    None = not measured), dead = the project's verdict, ep = a new episode id. -> (o, finished outage or None).
    A failure that ends before the verdict is no outage."""
    now, ok = f['now'], f.get('ok')
    if o is None:
        if ok is False and f.get('wan') is not False:
            return {'ep': f.get('ep'), 't': now, 'last': now, 'was': False, 'dead': now if f.get('dead') else None, 'unk': 0.0,
                    'shut': False}, None
        return None, None
    step = now - o['last']
    if step < 0:
        return None, (None if o['shut'] or o.get('dead') is None else dict(o, back=None, dark=None, void='clock'))
    if o['shut']:
        return (None if ok is True else dict(o, last=now)), None
    o = dict(o, last=now)
    if ok is None or o.get('was') is None:
        o['unk'] += step
    o['was'] = ok
    if f.get('wan') is False:
        return None, (None if o.get('dead') is None else dict(o, back=None, dark=None, void='wan'))
    if f.get('dead') and o.get('dead') is None:
        o['dead'] = now
    if ok is True:
        return None, (None if o.get('dead') is None else dict(o, back=now, dark=min(now - o['t'], CAP), void=None))
    if o.get('dead') is not None and now - o['t'] >= CAP:
        done = dict(o, back=None, dark=CAP, void=None)
        return dict(o, shut=True), done
    return o, None


# ------------------------------------------------ the case of the 126th second
def late_step(s, f):
    """Once a tick, AFTER all actions of the tick. s = {done, base, w} or None; f = {now, gen, age, tx, ok, wan, out, other, spare}:
    gen = server key + handshake value, age = now - seen (not rounded), tx = sent bytes, out = id of an outage WITH a verdict or None,
    other = a change that is neither ours nor an answer to an outage. One handshake = one case. -> (s, finished case or None)"""
    s = dict(s) if s else {'done': None, 'base': None, 'w': None}
    now, w = f['now'], s.get('w')
    age, tx = f.get('age'), f.get('tx')
    if w is None:
        if not num(age) or age < SEEN or age >= DEAD_AT or not num(tx):
            return s, None
        base = s.get('base')
        if base is None or base[0] != f.get('gen') or tx < base[1]:
            base = s['base'] = [f.get('gen'), tx]
        if age >= LATE and f.get('gen') != s.get('done') and f.get('ok') is True and f.get('wan') is not False and tx > base[1]:
            s['done'] = f.get('gen')
            s['w'] = {'gen': f.get('gen'), 't': now, 'last': now, 'age': age, 'spare': f.get('spare'), 'came': None, 'broke': None, 'ep': None}
        return s, None
    step, void = now - w['last'], None
    w = dict(w, last=now)
    if step < 0 or step > 60:
        void = 'clock'
    elif f.get('wan') is False and w.get('broke') is None:
        void = 'wan'
    elif now - w['t'] <= SEEN and w.get('broke') is None:
        if f.get('out') is not None:
            w['broke'], w['ep'] = now, f['out']
        elif f.get('other'):
            void = 'other'
        elif w.get('came') is None and f.get('gen') != w['gen']:
            w['came'] = now
    if void or now - w['t'] >= SEEN:
        s['w'] = None
        return s, dict(w, void=void)
    s['w'] = w
    return s, None


# ------------------------------------------------ the answer of a background check
def label(t0, empty, first):
    """t0 = start, empty = last poll that READ «no handshake yet», first = first poll that read one. A failed command is neither.
    -> 1 | 0 | None (not known): did the server answer within 10 s?"""
    if not num(t0):
        return None
    if num(first) and first - t0 <= 10:
        return 1
    return 0 if num(empty) and empty - t0 >= 10 else None


# ------------------------------------------------ plain forecasts
def rule_p(score, low, cal=None):
    """score = seconds of the speed table (a failure 30, never tried 8), low = in the bottom group by loss."""
    if not num(score, 0):
        score = 8.0
    if not (isinstance(cal, (list, tuple)) and len(cal) == 2 and num(cal[0], -10, 10) and num(cal[1], -10, 10)):
        cal = (0.0, 1.0)
    p = clamp(1 - (score - 0.5) / 29.5, 0.02, 0.98)
    if low and p > 0.2:
        p = 0.2
    return clamp(cal[0] + cal[1] * p, 0.02, 0.98)


def cnt_new(now):
    return {'a': 0.0, 'b': 0.0, 'mark': now}


def cnt_age(c, now, keep=HOUR):
    """Monotonic seconds of one boot; at most 60 hours of forgetting, after that nothing is left."""
    n = math.floor((now - c['mark']) / 3600) if num(now) and num(c.get('mark')) else -1
    if n < 0 or n > 60:
        c['a'], c['b'], c['mark'] = 0.0, 0.0, now
    else:
        for _ in range(int(n)):
            c['a'], c['b'] = c['a'] * keep, c['b'] * keep
        c['mark'] += n * 3600
    return c


def cnt_add(c, y):
    if y == 1:
        c['a'] += 1
    elif y == 0:
        c['b'] += 1
    return c


def bandit_p(c, all_):
    mid = (all_['a'] + 1) / (all_['a'] + all_['b'] + 2)
    return clamp((c['a'] + 2 * mid) / (c['a'] + c['b'] + 2), 0.02, 0.98)


# ------------------------------------------------ the net
def T(z):
    if z <= -3:
        return -1.0
    if z >= 3:
        return 1.0
    return z * (27 + z * z) / (27 + 9 * z * z)


def P(z):
    return clamp(0.5 + 0.5 * T(z / 2), 0.02, 0.98)


def slope(z):
    if z <= -3 or z >= 3:
        return 0.0
    u, v = z * (27 + z * z), 27 + 9 * z * z
    return ((27 + 3 * z * z) * v - u * 18 * z) / (v * v)


def _forward(w, x):
    """-> (z of the neurons, their outputs, the sum before the last squash)."""
    zs, hs, k = [], [], 0
    for _ in range(NHID):
        s = 0.0
        for i in range(NSIGN):
            s = s + w[k + i] / 4096 * x[i]
        zs.append(s + w[k + NSIGN] / 4096)
        hs.append(T(zs[-1]))
        k += NSIGN + 1
    s = 0.0
    for j in range(NHID):
        s = s + w[k + j] / 4096 * hs[j]
    return zs, hs, s + w[k + NHID] / 4096


def nums_ok(w):
    return isinstance(w, list) and len(w) == NW and all(num(v, -32767, 32767) for v in w)


def weights_ok(w):
    return nums_ok(w) and all(v == math.floor(v) for v in w)


def signs_ok(x):
    return isinstance(x, list) and len(x) == NSIGN and all(num(v, -1, 1) for v in x)


def net_p(w, x):
    """-> probability | None: the net says nothing. w = whole numbers (champion) or fractions (student)."""
    if not nums_ok(w) or not signs_ok(x):
        return None
    return P(_forward(w, x)[2])


def signs(f):
    """Facts of one server -> 8 numbers from -1 to 1, or None when the counters are malformed. A single fact None = not known.
    No name, address or country goes in."""
    if not isinstance(f, dict):
        return None
    for k in ('h6', 'h24'):
        c = f.get(k)
        if not isinstance(c, dict) or not num(c.get('a'), 0) or not num(c.get('b'), 0):
            return None
    near, bad, n = f.get('near'), f.get('near_bad'), f.get('n')
    if not num(near, 0) or not num(bad, 0, near) or not num(n, 0):
        return None

    def share(c):
        return 2 * (c['a'] + 1) / (c['a'] + c['b'] + 2) - 1

    def far(t):
        return 1.0 if not num(t, 0) else (t - 1800) / (t + 1800)

    def loss(v):
        return 0.0 if not num(v, 0, 100) else v / 50 - 1
    x = [share(f['h6']), share(f['h24']), far(f.get('ok_age')), far(f.get('bad_age')), loss(f.get('loss')), loss(f.get('loss0')),
         2 * (bad + 0.2) / (near + 1) - 1, 1.0 if n < 3 else -1.0]
    return [math.floor(clamp(v, -1.0, 1.0) * 10000 + 0.5) / 10000 for v in x]


def seed_weights(seed=1):
    """The same small start weights in both languages: no random module."""
    a = int(seed) % 65537 if num(seed, 0) else 1
    out = []
    for _ in range(NW):
        a = (a * 75 + 74) % 65537
        out.append(float(a % 4097 - 2048))
    return out


def learn(w, x, y, rate=RATE):
    """One step on ONE answered check (y = 1 / 0). -> new fractions, or None when anything is malformed (nothing changes then)."""
    if not nums_ok(w) or not signs_ok(x) or y not in (0, 1) or not num(rate, 0, 1):
        return None
    zs, hs, z = _forward(w, x)
    out = 0.5 + 0.5 * T(z / 2)
    g = (out - y) * rate
    v = [t / 4096 for t in w]
    o = NHID * (NSIGN + 1)
    for j in range(NHID):
        k = j * (NSIGN + 1)
        back = g * v[o + j] * slope(zs[j])
        v[o + j] = v[o + j] - (g * hs[j] + rate * SHRINK * v[o + j])
        for i in range(NSIGN):
            v[k + i] = v[k + i] - (back * x[i] + rate * SHRINK * v[k + i])
        v[k + NSIGN] = v[k + NSIGN] - back
    v[o + NHID] = v[o + NHID] - g
    return [clamp(t * 4096, -32767.0, 32767.0) for t in v]


def whole(w):
    return [math.floor(clamp(v, -32767, 32767) + 0.5) for v in w]


# ------------------------------------------------ the brain: what is learned and kept (the file layer saves exactly this)
def _duel():
    return {'n0': 0, 'n1': 0, 'rule': 0.0, 'champ': 0.0, 'prev': 0.0, 'student': 0.0}


def brain_new(seed=1):
    return {'v': 1, 'signs': SIGNS_REV, 'gen': 0, 'learned': 0, 'student': seed_weights(seed), 'champ': None, 'prev': None, 'duel': _duel()}


def brain_ok(b):
    """A copy read from the router, the stick, the PC or the cloud: usable or not at all."""
    if not isinstance(b, dict) or b.get('v') != 1 or b.get('signs') != SIGNS_REV:
        return False
    if not num(b.get('gen'), 0) or not num(b.get('learned'), 0) or not nums_ok(b.get('student')):
        return False
    for k in ('champ', 'prev'):
        if b.get(k) is not None and not weights_ok(b[k]):
            return False
    if b.get('base') is not None and not num(b['base'], 0, b['learned']):
        return False
    d = b.get('duel')
    return isinstance(d, dict) and all(num(d.get(k), 0) for k in _duel())


def brain_newest(copies):
    """-> the usable copy with the most learning of its OWN (`base` = the checks it came with: the taught net of a package never beats an own
    one, whatever its count), then the highest generation, or None."""
    def rank(b):
        return b['learned'] - (b.get('base') or 0), b['gen']
    best = None
    for b in copies:
        if brain_ok(b) and (best is None or rank(b) > rank(best)):
            best = b
    return best


def brain_check(b, x, y, rule, lab=False):
    """One answered check: all forecasts are taken BEFORE the step, then the student learns. -> (brain, event) where event = None |
    'promote' (the student became the champion) | 'back' (the former champion returns) | 'drop' (every champion is worse than the plain rule). lab = a check made while the stand injects
    faults: nothing is counted or learned."""
    if lab or y not in (0, 1) or not num(rule, 0, 1) or not signs_ok(x) or not brain_ok(b):
        return b, None
    b = dict(b, champ=b.get('champ'), prev=b.get('prev'))
    student = net_p(b['student'], x)
    champ = net_p(b['champ'], x) if b['champ'] is not None else rule
    prev = net_p(b['prev'], x) if b['prev'] is not None else rule
    d = dict(b['duel'])
    d['n1' if y == 1 else 'n0'] += 1
    for k, p in (('rule', rule), ('champ', champ), ('prev', prev), ('student', student)):
        d[k] += (p - y) * (p - y)
    b = dict(b, duel=d, student=learn(b['student'], x, y), learned=b['learned'] + 1)
    if d['n0'] < DUEL_NEED or d['n1'] < DUEL_NEED:
        return b, None
    event = None
    if all(d['student'] < MARGIN * d[k] for k in ('rule', 'champ', 'prev')):  # an absent net counts as the rule; 5 % better, not by chance
        b.update(champ=whole(b['student']), prev=b['champ'], gen=b['gen'] + 1)
        event = 'promote'
    elif b['champ'] is not None and b['prev'] is not None and d['prev'] < d['champ'] and d['prev'] < d['rule']:
        b.update(champ=b['prev'], prev=None, gen=b['gen'] + 1)
        event = 'back'
    elif b['champ'] is not None and d['rule'] < d['champ']:  # worse than the plain rule: no champion until a student earns it
        b.update(champ=None, prev=None, gen=b['gen'] + 1)
        event = 'drop'
    b['duel'] = _duel()
    return b, event
