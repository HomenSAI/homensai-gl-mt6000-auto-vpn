# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-161 (owner 28.12.2026: «a net that works beside ours and competes with it; each method tunes its own parameter»). The
PURE part of team B; team A = ov_council, whose parameters are constant. Lua twin: lua/ov_rival.lua - only + - * / and floor, the same order.
Every method is a small net of its own, a TUNER: copies of the method with neighbouring parameters judge the same event, the weight of a copy
falls with its mistakes (multiplicative weights), and when a neighbour clearly wins it becomes the centre and new neighbours appear around
it (evolution strategy, step 2). Nothing is tried on the traffic: one answer teaches all the copies.
  tuner      {'c': centre values, 'w': weights of the copies, 'k': lessons since the last move, 'mv': moves}
             copies of a method with a memory: 0 centre, 1 memory / 2, 2 memory * 2; the alarm also 3 caution / 2, 4 caution * 2
  CHOICE     memory of a server (hours) and the step of its Elo rating; the shares of the methods are those of team A
  ALARM      for each of the 12 neurons of ov_council: memory (lessons) and caution (how many cases before it believes itself)
  JUDGE      {'n','d','v','on'}: the running sum of (mistake of A - mistake of B) and of its squares over the same events. B answers only
             after d > 3 sqrt(v); it loses the word when A is better by 2 sqrt(v). Until then team B is only a shadow."""

import ov_council as O
from ov_neuro import P, clamp, num

RATE, SHARE = 0.5, 0.01
GAIN = 4  # the alarm: how much the small differences between the copies count
WIN, MOVE_NEED = 0.5, 30  # a neighbour with half of all the weight after 30 lessons = the new centre
HOURS = (24, 1, 512)  # start, least, most
ELO = (0.075, 0.01, 0.6)
KEEP = (32, 4, 512)
CARE = (4, 0.5, 64)
NEED, FORGET = 100, 0.999
BACK = 40  # checks kept with the opinions said before their answers


def tuner(values, copies):
    return {'c': list(values), 'w': _start(copies), 'k': 0, 'mv': 0}


def _start(n):
    return [0.5] + [0.5 / (n - 1)] * (n - 1)


def tune(t, loss):
    """loss = the mistake 0..1 of every copy in one event. -> the copy that became the centre | None"""
    n = len(t['w'])
    w, s = [], 0.0
    for i in range(n):
        q = t['w'][i] * (1 - RATE * loss[i])
        w.append(q)
        s = s + q
    b = _start(n)
    t['w'] = [(1 - SHARE) * w[i] / s + SHARE * b[i] for i in range(n)]
    t['k'] += 1
    if t['k'] < MOVE_NEED:
        return None
    for i in range(1, n):
        if t['w'][i] >= WIN:
            return i
    return None


def _moved(t, at, v, lim):
    """The centre value number `at` becomes v; False = the edge: nothing moves."""
    if v < lim[1] or v > lim[2]:
        return False
    t['c'][at] = v
    t['w'], t['k'], t['mv'] = _start(len(t['w'])), 0, t['mv'] + 1
    return True


def _shift(three, i):
    """The states of (centre, half, double) after copy i became the centre: the new outer one starts from it."""
    a, h, d = three
    return [h, h if isinstance(h, float) else list(h), a] if i == 1 else [d, a, d if isinstance(d, float) else list(d)]


def new():
    return {'mem': tuner([HOURS[0]], 3), 'elo': tuner([ELO[0]], 3), 'srv': {}, 'back': [], 'jc': judge(),
            'al': {'t': [tuner([KEEP[0], CARE[0]], 5) for _ in range(O.NN)], 'tab': {}, 'w': [1.0 / 3] * O.NN, 'b': 0.0}, 'ja': judge()}


# ------------------------------------------------ the judge
def judge():
    return {'n': 0, 'd': 0.0, 'v': 0.0, 'on': False}


def judged(j, a, b):
    """The mistakes of A and B in one event."""
    e = a - b
    j['n'] += 1
    j['d'] = j['d'] * FORGET + e
    j['v'] = j['v'] * FORGET + e * e
    if j['n'] >= NEED:
        if not j['on'] and j['d'] > 0 and j['d'] * j['d'] > 9 * j['v']:
            j['on'] = True
        elif j['on'] and j['d'] < 0 and j['d'] * j['d'] > 4 * j['v']:
            j['on'] = False


# ------------------------------------------------ the choice

def srv_new(who, hour):
    return {'who': who, 'h': hour, 'q': hour, 'm': [[0.0, 0.0] for _ in range(3)], 'e': [0.0, 0.0, 0.0]}


def srv_age(r, s, hour):
    n = hour - s['h']
    if n <= 0:
        return s
    if hour - s['q'] > O.OLD:
        return srv_new(s['who'], hour)
    c = r['mem']['c'][0]
    for x, q in zip(s['m'], (c, c / 2, c * 2)):
        k = q / (q + 1)
        for _ in range(int(n)):
            x[0], x[1] = x[0] * k, x[1] * k
    s['h'] = hour
    return s


def opinions(s):
    """What the copies say about a server: [memory * 3, elo * 3]"""
    return [O._part(x[0], x[1]) for x in s['m']] + list(s['e'])


def vote(r, op, slot):
    """slot = the opinion of the hour of the day, shared with team A."""
    a = b = 0.0
    for i in range(3):
        a = a + r['mem']['w'][i] * op[i]
        b = b + r['elo']['w'][i] * op[3 + i]
    return 0.7 * a + O.ELO * b + O.SLOT * slot


def _wrong(d):
    """The mistake of a margin d = (the one that answered) - (the one that was silent): 0 right, 1 wrong, half = did not know"""
    return 0.0 if d > 1e-9 else 1.0 if d < -1e-9 else 0.5


def checked(r, sid, who, y, now, hour, slot, va):
    """One background check, BEFORE team A learned it: slot / va = the opinion of the hour and the whole vote of team A."""
    s = r['srv'].get(sid)
    if s is None or s['who'] != who:
        s = srv_new(who, hour)
    s = r['srv'][sid] = srv_age(r, s, hour)
    op = opinions(s)
    vb = vote(r, op, slot)
    near = {}
    for x in r['back']:  # {t, sid, y, op, vb, va}: said before ITS answer
        if now - x['t'] <= O.NEAR and x['sid'] != sid:
            near[x['sid']] = x
    ids = sorted(near)
    loss, la, lb, n, won = [0.0] * 6, 0.0, 0.0, 0, 0
    for k in ids:
        x = near[k]
        won += x['y']
        if x['y'] == y:
            continue
        n += 1
        g = 1 if y == 1 else -1
        for i in range(6):
            loss[i] = loss[i] + _wrong(g * (op[i] - x['op'][i]))
        la = la + _wrong(g * (va - x['va']))
        lb = lb + _wrong(g * (vb - x['vb']))
    s['q'] = hour
    r['back'].append({'t': now, 'sid': sid, 'y': y, 'op': op, 'vb': vb, 'va': va})
    del r['back'][:-BACK]
    for x in s['m']:
        x[0 if y == 1 else 1] += 1
    if ids:
        w = y - min(0.98, (won + 1) / (len(ids) + 1.3))
        c = r['elo']['c'][0]
        for i, q in enumerate((c, c / 2, c * 2)):
            s['e'][i] = clamp(s['e'][i] + q * w, -1.0, 1.0)
    if n > 0:
        judged(r['jc'], la / n, lb / n)
        for key, at, lim, part in (('mem', 0, HOURS, 'm'), ('elo', 3, ELO, 'e')):
            t = r[key]
            i = tune(t, [loss[at] / n, loss[at + 1] / n, loss[at + 2] / n])
            if i is not None and _moved(t, 0, t['c'][0] / 2 if i == 1 else t['c'][0] * 2, lim):
                for q in r['srv'].values():
                    q[part] = _shift(q[part], i)
                r['back'] = []  # the kept opinions belong to the old copies


# ------------------------------------------------ the alarm
def alarm_p(r, keys, mid):
    """-> (p, the opinions of the copies per neuron, the opinion of every small net)"""
    a = r['al']
    z, ops, ms = a['b'] + 4 * (2 * mid - 1), [], []
    for i in range(O.NN):
        t = a['t'][i]
        c = a['tab'].get(keys[i]) or [[0.0, 0.0]] * 3
        q = t['c'][1]
        op = [(x[0] + v * mid) / (x[0] + x[1] + v) for x, v in ((c[0], q), (c[1], q), (c[2], q), (c[0], q / 2), (c[0], q * 2))]
        m = 0.0
        for k in range(5):
            m = m + t['w'][k] * op[k]
        ops.append(op)
        ms.append(m)
        z = z + 8 * a['w'][i] * (m - mid)
    return P(z), ops, ms


def alarm_learn(r, keys, got, mid, y, pa):
    """got = what alarm_p said BEFORE the answer, pa = the forecast of team A for the same event."""
    p, ops, ms = got
    a = r['al']
    judged(r['ja'], (pa - y) * (pa - y), (p - y) * (p - y))
    g = (p - y) * O.LEARN
    a['b'] = clamp(a['b'] - g * 2, -4.0, 4.0)
    for i in range(O.NN):
        a['w'][i] = clamp(a['w'][i] - g * 8 * (ms[i] - mid), -4.0, 4.0)
        t = a['t'][i]
        c = a['tab'].setdefault(keys[i], [[0.0, 0.0] for _ in range(3)])
        n = t['c'][0]
        for x, q in zip(c, (n, n / 2, n * 2)):
            k = 1 - 1 / q
            x[0], x[1] = x[0] * k, x[1] * k
            x[0 if y == 1 else 1] += 1
        l = [(v - y) * (v - y) for v in ops[i]]
        low = min(l)
        j = tune(t, [min(1.0, GAIN * (v - low)) for v in l])  # only the difference between the copies teaches, and it is small
        if j in (1, 2):
            if _moved(t, 0, n / 2 if j == 1 else n * 2, KEEP):
                head = '%d:' % i
                for k in a['tab']:
                    if k.startswith(head):
                        a['tab'][k] = _shift(a['tab'][k], j)
        elif j is not None:
            _moved(t, 1, t['c'][1] / 2 if j == 3 else t['c'][1] * 2, CARE)
    while len(a['tab']) > O.TAB_MAX:
        best = low = None
        for k in sorted(a['tab']):
            s = a['tab'][k][2][0] + a['tab'][k][2][1]
            if low is None or s < low:
                best, low = k, s
        del a['tab'][best]


# ------------------------------------------------ the file
def _six(v):
    return [_six(x) for x in v] if isinstance(v, list) else O.r6(v)


def _t6(t):
    return {'c': _six(t['c']), 'w': _six(t['w']), 'k': t['k'], 'mv': t['mv']}


def _j6(j):
    return {'n': j['n'], 'd': O.r6(j['d']), 'v': O.r6(j['v']), 'on': j['on']}


def packed(r):
    a = r['al']
    return {'v': 1, 'mem': _t6(r['mem']), 'elo': _t6(r['elo']), 'jc': _j6(r['jc']), 'ja': _j6(r['ja']),
            'srv': {k: {'who': s['who'], 'h': s['h'], 'q': s['q'], 'm': _six(s['m']), 'e': _six(s['e'])} for k, s in r['srv'].items()},
            'al': {'t': [_t6(t) for t in a['t']], 'tab': {k: _six(c) for k, c in a['tab'].items()}, 'w': _six(a['w']), 'b': O.r6(a['b'])}}


def _nums(l, n, lo, hi):
    return isinstance(l, list) and len(l) == n and all(num(x, lo, hi) for x in l)


def _t_read(t, lims, copies):
    if not (isinstance(t, dict) and isinstance(t.get('c'), list) and len(t['c']) == len(lims) and all(num(x, q[1], q[2]) for x, q in zip(t['c'], lims))
            and _nums(t.get('w'), copies, 0, 1) and num(t.get('k'), 0) and num(t.get('mv'), 0)):
        raise ValueError('tuner')
    s = 0.0
    for x in t['w']:
        s = s + x
    if s < 0.9 or s > 1.1:
        raise ValueError('weights')
    return {'c': list(t['c']), 'w': list(t['w']), 'k': int(t['k']), 'mv': int(t['mv'])}


def _j_read(j):
    if not (isinstance(j, dict) and num(j.get('n'), 0) and num(j.get('d'), -1e6, 1e6) and num(j.get('v'), 0, 1e6) and isinstance(j.get('on'), bool)):
        raise ValueError('judge')
    return {'n': int(j['n']), 'd': j['d'], 'v': j['v'], 'on': j['on']}


def _three_read(m):
    if not (isinstance(m, list) and len(m) == 3 and all(_nums(x, 2, 0, 1e6) for x in m)):
        raise ValueError('memory')
    return [[x[0], x[1]] for x in m]


def _map(m):
    if m == []:  # an empty table of cjson
        return {}
    if not isinstance(m, dict):
        raise ValueError('map')
    return m


def read(doc):
    """The kept team B | a new one: a damaged file is never half used."""
    try:
        if not isinstance(doc, dict) or doc.get('v') != 1:
            return new()
        a, r = doc['al'], new()
        r['mem'], r['elo'] = _t_read(doc['mem'], (HOURS,), 3), _t_read(doc['elo'], (ELO,), 3)
        r['jc'], r['ja'] = _j_read(doc['jc']), _j_read(doc['ja'])
        for k, s in _map(doc['srv']).items():
            if not (isinstance(s['who'], str) and len(s['who']) <= O.WHO_MAX and num(s['h'], 0) and num(s['q'], 0) and _nums(s['e'], 3, -1, 1)):
                return new()
            r['srv'][k] = {'who': s['who'], 'h': int(s['h']), 'q': int(s['q']), 'm': _three_read(s['m']), 'e': [float(x) for x in s['e']]}
        if len(a['t']) != O.NN or not _nums(a['w'], O.NN, -4, 4) or not num(a['b'], -4, 4):
            return new()
        r['al'] = {'t': [_t_read(t, (KEEP, CARE), 5) for t in a['t']], 'w': list(a['w']), 'b': a['b'],
                   'tab': {k: _three_read(c) for k, c in _map(a['tab']).items()}}
        return r
    except (KeyError, TypeError, ValueError, AttributeError):
        return new()


def tuned(t):
    """The parameters the small net really works with now: the copies' values by their weights (one number per parameter)."""
    w, c = t['w'], t['c']
    out = [c[0] * (w[0] + w[1] / 2 + w[2] * 2)]
    if len(c) == 2:
        out = [c[0] * (w[0] + w[1] / 2 + w[2] * 2 + w[3] + w[4]), c[1] * (w[0] + w[1] + w[2] + w[3] / 2 + w[4] * 2)]
    return out
