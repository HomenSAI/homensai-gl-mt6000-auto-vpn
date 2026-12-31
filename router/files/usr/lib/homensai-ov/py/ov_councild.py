# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-161 council: the DAEMON side (ov_council = the pure part: the methods as neurons). Lua twin: lua/ov_councild.lua.
Called by ov_neurod, which keeps and saves everything in its ONE document (doc_of: 'council', 'alog') and catches every fault:
  setup(m, doc)                         the kept memory into the daemon's m (votes, alarm, alog)
  extra(m)                              what goes into the document
  checked(app, m, sid, who, y, now)     a background check was answered (1) or not (0), BEFORE it joins m['recent']
  facts(app, m, st)                     before the controller: st['votes'] = {server: vote}, only with the setting council = 1 (ov_ctl: the
                                        order of servers that are otherwise equal; 0 = the order as before, the memory goes on learning)
  watch(app, m, act, probes, wan, now, lab)   once a tick -> records of the alarms answered in it. The first lost probe of a tunnel that
                                        carries = a forecast; a dead verdict within WAIT s = 1, none = 0. A provider outage, a late tick, a
                                        server changed for another reason and faults of the stand (lab) teach nothing
  view(doc)                             the page
Beside it learns team B (ov_rival, m['rival'], in the document 'rival'): the same events, its own parameters; its judge says who answers."""
import math

import ov_codes
import ov_council as O
import ov_rival as R
from ov_neuro import num

SETTINGS = {'council': 1}
MIN = {}
MAX = {'council': 1}
KEYS = ('council',)
ALOG = 60
LOST_S = 600  # s
SRV_MAX = 200  # servers remembered: the document must stay under DOC_MAX of ov_neurod


def r2(v):
    return math.floor(v * 100 + 0.5) / 100


def _hour(app):
    return int(math.floor(app.ctx.wall() / 3600))


def alog_read(rows):
    out = []
    for r in rows[-ALOG:] if isinstance(rows, list) else ():
        if not (isinstance(r, dict) and num(r.get('t'), 0) and isinstance(r.get('c'), str) and isinstance(r.get('s'), str) and num(r.get('y'))
                and r['y'] in (0, 1) and num(r.get('p'), 0, 1) and num(r.get('m'), 0, 1) and isinstance(r.get('o'), list) and len(r['o']) == O.NN
                and all(num(q, 0, 1) for q in r['o']) and num(r.get('r'), 0, 1)):
            return []
        out.append({k: r[k] for k in ('t', 'c', 's', 'y', 'p', 'm', 'o', 'r')})
    return out


def setup(m, doc):
    d = doc.get('council') if isinstance(doc, dict) else None
    m['votes'], m['alarm'], m['alog'], m['car'] = O.votes_read(d), O.alarm_read(d), alog_read(doc.get('alog') if isinstance(doc, dict) else None), {}
    m['rival'] = R.read(doc.get('rival') if isinstance(doc, dict) else None)


def extra(m):
    return {'council': O.packed(m['votes'], m['alarm']), 'alog': m['alog'], 'rival': R.packed(m['rival'])}


def checked(app, m, sid, who, y, now):
    h = _hour(app)
    near = {}
    for r in m['recent']:
        if now - r[0] <= O.NEAR and r[1] != sid:
            near[r[1]] = r[2]
    v = m['votes'].get(sid)
    if v is None or v['who'] != who:
        v = O.vote_new(who, h)
    v = O.vote_age(v, h)
    R.checked(m['rival'], sid, who, y, now, h, O.slot(v, h), O.vote(v, h))  # both opinions are taken BEFORE the lesson
    m['votes'][sid] = O.vote_add(v, y, [near[k] for k in sorted(near)], h)
    while len(m['votes']) > SRV_MAX:  # the longest silent one goes
        k = min(m['votes'], key=lambda q: (m['votes'][q]['q'], q))
        del m['votes'][k]
        m['rival']['srv'].pop(k, None)
    m['vout'] = None


def prune(m, ids):
    """The servers the model no longer has."""
    m['votes'] = {k: v for k, v in m['votes'].items() if k in ids}
    m['rival']['srv'] = {k: v for k, v in m['rival']['srv'].items() if k in ids}
    m['vout'] = None


def facts(app, m, st):
    st.pop('votes', None)
    if app.settings.get('council') == 0:
        return
    h = _hour(app)
    if m.get('vout') is None or m['vout'][0] != h:  # they change with an answered check and with the hour
        out = {}
        for sid in m['votes']:
            m['votes'][sid] = O.vote_age(m['votes'][sid], h)
            v, s = O.vote(m['votes'][sid], h), m['rival']['srv'].get(sid)
            if m['rival']['jc']['on'] and s is not None:  # team B proved that it orders them better
                s = m['rival']['srv'][sid] = R.srv_age(m['rival'], s, h)
                v = R.vote(m['rival'], R.opinions(s), O.slot(m['votes'][sid], h))
            out[sid] = O.r6(v)
        m['vout'] = (h, out)
    if m['vout'][1]:
        st['votes'] = m['vout'][1]


def _car(sid):
    return {'srv': sid, 't0': None, 'ok': None, 'lost': [], 'opened': [], 'fast': None, 'slow': None, 'out': None, 'last': '', 'pend': None}


def _end(app, m, tid, c, y, lab):
    """The forecast of tunnel tid got its answer -> its record."""
    p, c['pend'] = c['pend'], None
    if y is None:
        return []
    g = p['got']
    if not lab and not p['lab']:
        R.alarm_learn(m['rival'], p['keys'], p['riv'], g[2], y, g[0])
        O.alarm_learn(m['alarm'], p['keys'], g, y)
        c['last'] = (c['last'] + str(y))[-2:]
        m['alog'].append({'t': int(math.floor(app.ctx.wall())), 'c': tid, 's': p['sid'], 'y': y, 'p': r2(g[0]), 'm': r2(g[2]), 'o': [r2(q) for q in g[1]], 'r': r2(p['riv'][0])})
        del m['alog'][:-ALOG]
    return [{'k': 'alarm', 't0': r2(p['t']), 'tid': tid, 'sid': p['sid'], 'y': y, 'p': r2(g[0]), 'plain': r2(g[2]), 'rival': r2(p['riv'][0]), 'keys': p['keys'], 'lab': lab or p['lab']}]


def _keys(app, c, tid, sid, proto, probes, now):
    bad = of = 0
    for t in sorted(probes):
        q = probes[t]
        if t != tid and isinstance(q, dict) and q.get('held') is not True:
            of += 1
            bad += 0 if q.get('ok') is True else 1
    return O.alarm_keys({'age': None if c['t0'] is None else now - c['t0'], 'sid': sid, 'tid': tid, 'hour': len(c['opened']),
                         'out': None if c['out'] is None else now - c['out'], 'lost': len(c['lost']), 'fast': c['fast'], 'slow': c['slow'],
                         'bad': bad, 'of': of, 'slot': _hour(app) % 24 // 3, 'proto': proto, 'last': c['last']})


def watch(app, m, act, probes, wan, now, lab):
    obs = getattr(app, '_nl_obs', None)
    chans = obs.get('chans') if isinstance(obs, dict) and isinstance(obs.get('chans'), dict) else {}
    void = wan is False or act.get('code') == ov_codes.code('OWN-TICK-LATE')
    dead = [d.get('tunnel') for d in act.get('dead_now') or [] if isinstance(d, dict)]
    cars, recs, seen = m['car'], [], {}
    for ch in sorted(chans):
        x = chans[ch] if isinstance(chans[ch], dict) else {}
        tid = x.get('carrier')
        if not isinstance(tid, str) or tid in seen or not isinstance(probes.get(tid), dict):
            continue
        seen[tid] = True
        sid, p = str(x.get('server') or '-'), probes[tid]
        c = cars.get(tid)
        if c is None:  # the first sight in this life of the daemon: since when it carries is not known
            c = cars[tid] = _car(sid)
        ok = p.get('ok') is True
        c['lost'] = [t for t in c['lost'] if 0 <= now - t < LOST_S]
        c['opened'] = [t for t in c['opened'] if 0 <= now - t < 3600]
        if tid in dead and not void:
            if c['pend'] is not None:
                recs += _end(app, m, tid, c, 1 if now - c['pend']['t'] <= O.WAIT else 0, lab)  # a later outage is another one
            c['out'] = now
        elif c['pend'] is not None and (void or c['srv'] != sid):
            _end(app, m, tid, c, None, lab)
        elif c['pend'] is not None and now - c['pend']['t'] >= O.WAIT:
            recs += _end(app, m, tid, c, 0, lab)
        if c['srv'] != sid:
            c.update(srv=sid, t0=now, ok=None, fast=None, slow=None)
        if void:
            c['ok'] = None
            continue
        if not ok and c['ok'] is True and c['pend'] is None and tid not in dead:
            keys = _keys(app, c, tid, sid, str(x.get('proto') or '-'), probes, now)
            c['pend'] = {'t': now, 'sid': sid, 'keys': keys, 'got': O.alarm_p(m['alarm'], keys), 'lab': lab}
            c['pend']['riv'] = R.alarm_p(m['rival'], keys, c['pend']['got'][2])
            c['opened'].append(now)
        if not ok:
            c['lost'].append(now)
        elif num(p.get('rtt'), 0, 60000):
            r = p['rtt']
            c['fast'] = r if c['fast'] is None else (c['fast'] + r) / 2
            c['slow'] = r if c['slow'] is None else (31 * c['slow'] + r) / 32
        c['ok'] = ok
    for tid in sorted(cars):
        if tid not in seen:
            del cars[tid]
    return recs


def _tuned(t):
    return [r2(x) for x in R.tuned(t)] + [t['mv']]


def _duel(j):
    return {'n': j['n'], 'd': r2(j['d']), 'v': r2(j['v']), 'on': j['on']}


def view(doc, on):
    d = doc.get('council') if isinstance(doc, dict) else None
    al = O.alarm_read(d)
    votes = O.votes_read(d)
    n = al['n']
    b = R.read(doc.get('rival') if isinstance(doc, dict) else None)
    return {'on': on, 'w': [r2(x) for x in al['w']], 'n': n, 'hit': al['hit'], 'err': O.r6(al['err'] / n) if n else None, 'plain': O.r6(al['plain'] / n) if n else None,
            'log': alog_read(doc.get('alog') if isinstance(doc, dict) else None),
            'votes': [[k, O.vote_round(O.vote(votes[k], votes[k]['h']))] for k in sorted(votes)],
            'rival': {'mem': _tuned(b['mem']), 'elo': _tuned(b['elo']), 'al': [_tuned(t) for t in b['al']['t']], 'jc': _duel(b['jc']), 'ja': _duel(b['ja'])}}
