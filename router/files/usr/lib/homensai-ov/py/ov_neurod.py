# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-158 neuro: the DAEMON side (ov_neuro = the pure part). Lua twin: lua/ov_neurod.lua. It only watches the
background checks of the spare WireGuard servers and learns from them; no function raises. The net changes nothing the VPN does; the votes
of the methods (a13-161, facts -> ov_councild) give the controller the order of servers that are otherwise equal.
  probe_start(app, st, sid, now, who)   a check was started (who = the server's key and host: an id reused by an import is another server): the forecasts are taken NOW, before its answer
  heard(app, hs, now)              one poll of its handshake (None = our command failed: no evidence); now = before the read for an empty
                                   one, after it for a handshake
  save_run(app) / flush(app)       the process `neuro-save` that writes the flash / the mode ends: start it
  watch(app, model, st, act, probes, peers, wan, now)   once a tick, after its actions: the outages of the main pair and the case of
                                   the 126th second (records only)
  view(app)                        the page «Нейро» (rpc process, read only): the net and its last LOG_KEEP learned checks
  probe_end(app, now, cut)         the check ended: the answer (None when cut or not known), the net learns, a record is queued
Kept: ONE document (doc_of: the brain, the servers' counters, the checks for the page) in <ram>/neuro-brain.json after every learned check, so
a daemon restart loses nothing, and in <conf>/neuro (kept by a firmware upgrade: /etc/homensai-ov/ is in keep.d) once an hour, two copies in
turn: the newer one is never overwritten. The flash is written by a short process of its own, `neuro-save` (save_run), never by the tick. The
best intact copy is loaded, on a router without one the net of the package (START: taught before the release on the records of two routers);
an unusable file is set aside as *.bad. <ram>/neuro-lab exists while the stand injects faults: such checks are recorded but teach nothing."""
import json
import math
import os
import subprocess

import ov_councild as K
import ov_exec
import ov_neuro as N

START = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'neuro-start.json')
DIR = 'neuro'
COPIES = ('brain-a.json', 'brain-b.json')
RAM_COPY = 'neuro-brain.json'
SAVED, SAVE_PID = 'neuro/saved.json', 'neuro/save.pid'  # <ram>: the answer and the pid of the process `neuro-save`
DOC_MAX = 256 * 1024  # bytes: a larger file is not ours
STATE_OLD = 7 * 86400  # s: older counters say nothing
LAB = 'neuro-lab'
SAVE_EVERY = 3600
GIVE = 'neuro/give.json'  # <ram>: a copy the owner loaded on the page, until the daemon takes it
SAVE_WAIT = 120  # s a save waits for the one before it
SAVE_SOON = 600  # s: the first save of a daemon's life and the retry after a failed one
QUEUE_BYTES = 256 * 1024
RECENT = 100
NEAR_S = 600
LOG_KEEP = 100  # the learned checks kept for the page
EVENTS = ('promote', 'back', 'drop')
DUEL = ('n0', 'n1', 'rule', 'champ', 'prev', 'student')


def r1(v):
    return None if v is None else math.floor(v * 10 + 0.5) / 10


def _mil(v):
    return math.floor(v * 1000 + 0.5)


def check_of(b):
    """A damaged copy must not load: a sum both languages compute alike (the fractions are kept to 0.001 of a unit)."""
    s = 0
    for k in ('student', 'champ', 'prev'):
        for i, v in enumerate(b.get(k) or [], 1):
            s += i * int((v + 40000) * 1000 + 0.5)
    for i, k in enumerate(DUEL, 1):
        s += i * _mil(b['duel'][k])
    return s + int(b.get('base') or 0) * 23 + int(b.get('learned') or 0) * 7 + int(b.get('gen') or 0) * 13 + int(b['v']) * 17 + int(b['signs']) * 19


def packed(b):
    out = {k: v for k, v in b.items() if v is not None}
    out['student'] = [int(v * 1000 + (0.5 if v >= 0 else -0.5)) / 1000.0 for v in b['student']]
    out['duel'] = {k: _mil(b['duel'][k]) / 1000.0 for k in DUEL}
    return {'check': check_of(out), 'brain': out}


def unpacked(doc):
    try:
        b = dict(doc['brain'])
        if doc['check'] != check_of(b):
            return None
        b.setdefault('champ', None)
        b.setdefault('prev', None)
        return b if N.brain_ok(b) else None
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        return None


def doc_read(path):
    """A kept document as it is | None (missing, damaged, larger than ours can be)."""
    try:
        sh = ov_exec.ro_path(path)
        with open(sh if sh is not None and os.path.exists(sh) else path, 'rb') as f:
            raw = f.read(DOC_MAX + 1)
        doc = json.loads(raw.decode('utf-8')) if len(raw) <= DOC_MAX else None
        return doc if isinstance(doc, dict) else None
    except (OSError, ValueError, RecursionError):
        return None


def flash_copies(app):
    """-> [the document | None, ...] of the two flash copies (only intact ones), the index of the newest | None"""
    docs = [doc_read(app.p(os.path.join(DIR, n))) for n in COPIES]
    docs = [d if unpacked(d) is not None else None for d in docs]
    brains = [unpacked(d) for d in docs]
    top = N.brain_newest(brains)
    return docs, next((i for i, b in enumerate(brains) if b is not None and b is top), None)


def load(app):
    """-> {'brain' | None, 'doc': the document it stands in | None, 'kept': [learned, gen] of the newest flash copy | None}. RAM first: it is never
    older than the flash of the same router; a RAM copy that knows less (put aside by hand) gives way"""
    ram = doc_read(app.r(RAM_COPY))
    docs, i = flash_copies(app)
    top, mine = unpacked(docs[i]) if i is not None else None, unpacked(ram)
    best = N.brain_newest([mine, top])
    kept = [top['learned'], top['gen']] if top is not None else None
    if best is None:
        best = unpacked(doc_read(START)) if START else None
        if best is not None:
            best['base'] = best['learned']  # everything after it is learned here
        return {'brain': best, 'doc': None, 'kept': kept}
    return {'brain': best, 'doc': ram if best is mine else docs[i], 'kept': kept}


def doc_of(app, m, now):
    return dict(packed(m['brain']), **K.extra(m), v=1, m=now, w=app.ctx.wall(), boot=app.ctx.boot_id(), all=m['all'], srv=m['srv'], recent=m['recent'], log=m['log'])


def publish(app, m, now):
    """To RAM (one file, atomic: a reader never sees the brain of one check with the log of another)."""
    try:
        ov_exec.write_json(app.r(RAM_COPY), doc_of(app, m, now), sync=False)
    except (OSError, ValueError, TypeError):
        pass  # the next check writes it


def r2(v):
    return math.floor(v * 100 + 0.5) / 100


def log_row(b, p, y, wall):
    """One learned check for the page: b = the brain that made the forecast (before it learned), p = the check"""
    w = b['champ'] if b['champ'] is not None else b['student']
    ps = [p['p']['rule'], p['p']['bandit'], p['p']['net'], N.net_p(b['student'], p['x'])]
    if p['x'] is None or any(v is None for v in ps):
        return None
    return {'t': math.floor(wall), 's': p['sid'], 'y': y, 'by': p['by'], 'p': [math.floor(v * 10000 + 0.5) / 10000 for v in ps],
            'h': [r2(v) for v in N._forward(w, p['x'])[1]], 'x': [r2(v) for v in p['x']]}


def log_read(rows):
    """The kept checks, only their known fields | [] (missing or damaged: the page starts anew, the counters stay)"""
    def fit(v, n, lo):
        return isinstance(v, list) and len(v) == n and all(N.num(q, lo, 1) for q in v)
    if not isinstance(rows, list):
        return []
    out = []
    for r in rows[-LOG_KEEP:]:
        if not (isinstance(r, dict) and N.num(r.get('t'), 0) and isinstance(r.get('s'), str) and len(r['s']) <= 32 and N.num(r.get('y'))
                and r['y'] in (0, 1) and r.get('by') in ('student', 'champ') and (r.get('ev') is None or r['ev'] in EVENTS)
                and fit(r.get('p'), 4, 0) and fit(r.get('h'), N.NHID, -1) and fit(r.get('x'), N.NSIGN, -1)):
            return []
        out.append({k: r[k] for k in ('t', 's', 'y', 'by', 'p', 'h', 'x', 'ev') if r.get(k) is not None})
    return out


def _moved(c, shift):
    if not (N.num(c['a'], 0, 1e6) and N.num(c['b'], 0, 1e6) and N.num(c['mark'])):
        raise ValueError('counter')
    return {'a': c['a'], 'b': c['b'], 'mark': c['mark'] + shift}


def state_read(doc, now, wall, boot):
    """-> {'all', 'srv', 'recent'} with the times of THIS boot (the seconds switched off counted by the wall clock; a clock still behind the
    last save, before the time is synchronised, counts as 0: what was learned is not thrown away for it) | None"""
    try:
        if doc['v'] != 1 or not (N.num(doc['m']) and N.num(doc['w'])):
            return None
        gap = now - doc['m'] if doc['boot'] == boot else max(0, wall - doc['w'])
        if not 0 <= gap <= STATE_OLD:
            return None
        k = now - doc['m'] - gap
        srv = {}
        for sid, s in doc['srv'].items():
            for f in ('ok', 'bad', 'loss'):
                if s.get(f) is not None and not N.num(s[f]):
                    return None
            srv[sid] = {'who': s.get('who'), 'h6': _moved(s['h6'], k), 'h24': _moved(s['h24'], k), 'loss': s.get('loss'),
                        'ok': None if s.get('ok') is None else s['ok'] + k, 'bad': None if s.get('bad') is None else s['bad'] + k}
        recent = [[r[0] + k, r[1], r[2]] for r in (doc['recent'] or [])]
        if any(not N.num(r[0]) or not N.num(r[2]) or r[2] not in (0, 1) for r in recent):
            return None
        return {'all': _moved(doc['all'], k), 'srv': srv, 'recent': recent[-RECENT:]}
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        return None


def _m(app, now):
    m = getattr(app, '_neuro', None)
    if m is None:
        got = load(app)
        m = app._neuro = {'brain': got['brain'] or N.brain_new(1), 'all': N.cnt_new(now), 'srv': {}, 'recent': [], 'log': [], 'pend': None, 'q': [],
                          'bytes': 0, 'lost': 0, 'saved': now - SAVE_EVERY + SAVE_SOON, 'kept': got['kept'], 'fly': None,
                          'seq': 0, 'run': '%s-%d' % (app.ctx.boot_id()[:8], now)}  # run = this life of the daemon
        K.setup(m, got['doc'])
        if got['doc'] is not None:
            m['log'] = log_read(got['doc'].get('log'))
            m.update(state_read(got['doc'], now, app.ctx.wall(), app.ctx.boot_id()) or {})
    return m


def _server(m, sid, now, who):
    s = m['srv'].get(sid)
    if s is None or s['who'] != who:
        s = m['srv'][sid] = {'who': who, 'h6': N.cnt_new(now), 'h24': N.cnt_new(now), 'ok': None, 'bad': None, 'loss': None}
    N.cnt_age(s['h6'], now)
    N.cnt_age(s['h24'], now, N.DAY_HOUR)
    N.cnt_age(m['all'], now)
    return s


def probe_start(app, st, sid, now, who=None):
    try:
        m = _m(app, now)
        s = _server(m, sid, now, who)
        lr = st['loss'].get(sid) if isinstance(st.get('loss'), dict) else None
        loss = lr[0] if isinstance(lr, list) and lr and N.num(lr[0]) else None
        near = [r for r in m['recent'] if now - r[0] <= NEAR_S and r[1] != sid]
        x = N.signs({'h6': s['h6'], 'h24': s['h24'], 'ok_age': None if s['ok'] is None else now - s['ok'],
                     'bad_age': None if s['bad'] is None else now - s['bad'], 'loss': loss, 'loss0': s['loss'], 'near': len(near),
                     'near_bad': sum(1 for r in near if r[2] == 0), 'n': s['h6']['a'] + s['h6']['b']})
        rank = st['rank'].get(sid) if isinstance(st.get('rank'), dict) else None
        rule = N.rule_p(rank[2] if isinstance(rank, list) and len(rank) >= 3 else None, N.num(loss) and loss >= 20)
        b = m['brain']
        net = None if x is None else N.net_p(b['champ'] if b['champ'] is not None else b['student'], x)
        m['pend'] = {'sid': sid, 'who': who, 'lab': os.path.exists(app.r(LAB)), 'gen': b['gen'], 'n': b['learned'],
                     'by': 'student' if b['champ'] is None else 'champ', 't0': now, 'empty': None, 'first': None, 'bad': 0, 'x': x, 'loss': loss,
                     'p': {'rule': rule, 'bandit': N.bandit_p(s['h6'], m['all']), 'net': net}}
    except Exception:  # noqa: BLE001 - the net is a passenger: nothing of it may reach the tick
        _drop(app)


def heard(app, hs, now):
    try:
        p = (getattr(app, '_neuro', None) or {}).get('pend')
        if p is None:
            return
        if hs is None:
            p['bad'] += 1
        elif hs > 0:
            if p['first'] is None:
                p['first'] = now
        else:
            p['empty'] = now
    except Exception:  # noqa: BLE001
        _drop(app)


def _drop(app):
    m = getattr(app, '_neuro', None)
    if isinstance(m, dict):
        m['pend'] = None


def queue(m, rec):
    m['seq'] += 1
    rec['id'] = '%s-%d' % (m['run'], m['seq'])
    line = json.dumps(rec, sort_keys=True, separators=(',', ':'))
    m['q'].append(line)
    m['bytes'] += len(line) + 1
    while m['bytes'] > QUEUE_BYTES and m['q']:
        m['bytes'] -= len(m['q'].pop(0)) + 1
        m['lost'] += 1


def copy_get(app):
    """RPC ownvpn_state {part: 'neuro-copy'}: the brain alone (numbers, no server) for a file on the owner's computer"""
    b = load(app)['brain']
    return {'done': b is not None, 'code': None, 'why': None if b is not None else 'none', 'copy': None if b is None else packed(b)}


def copy_put(app, doc, alive_):
    """RPC ownvpn {action: 'neuro_put', doc}: such a file comes back. Only checked and put into RAM here; the daemon takes it between two checks.
    why: bad = not our file or damaged, less = the router's own net has learned as much or more, off = the mode is off (nobody would take it)"""
    b, why = unpacked(doc) if isinstance(doc, dict) else None, None
    if b is None:
        why = 'bad'
    elif not alive_:
        why = 'off'
    elif N.brain_newest([load(app)['brain'], b]) is not b:
        why = 'less'
    else:
        ov_exec.write_json(app.r(GIVE), packed(b), sync=False)
    return {'done': why is None, 'code': None, 'why': why, 'learned': None if b is None else b['learned']}


def copy_step(app, m, now):
    """The daemon, every tick: a copy the owner loaded"""
    if m['pend'] is not None or not os.path.exists(app.r(GIVE)):
        return
    b = unpacked(doc_read(app.r(GIVE)))
    os.remove(app.r(GIVE))
    if b is not None and N.brain_newest([m['brain'], b]) is b:
        adopt(app, m, b, now, 'file')


def adopt(app, m, brain, now, src='stick'):
    """A brain that knows more came back from the stick (ov_neurostick) or from the owner's file."""
    m['brain'] = brain
    publish(app, m, now)
    queue(m, {'k': 'restored', 'from': src, 'gen': brain['gen'], 'n': brain['learned'], 'm': r1(now)})


def _spawn(app):
    argv = app.self_argv() + ['neuro-save']
    if getattr(app, 'root', None):  # tests
        ov_exec.write_json(os.path.join(app.root, 'neuro-save-spawned.json'), argv, sync=False)
        return
    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, start_new_session=True)


def alive(app, name, word):
    """The process whose pid stands in <ram>/<name> still runs `word`"""
    pid = ov_exec.read_json(app.r(name))
    try:
        with open('/proc/%d/cmdline' % pid, 'rb') as f:
            return word in f.read()
    except (OSError, TypeError):
        return False


def save_step(app, m, now, event=None):
    """The daemon: is a flash save due (once an hour, at once after a change of the champion, SAVE_SOON s after a failed one)? It only starts the
    process and reads its last answer from RAM"""
    a = ov_exec.read_json(app.r(SAVED)) if m['fly'] is not None else None
    if isinstance(a, dict) and a.get('ok') is True and isinstance(a.get('n'), list) and len(a['n']) == 2:
        m['kept'], m['saved'], m['fly'] = a['n'], m['fly'], None
    b = m['brain']
    if m['kept'] == [b['learned'], b['gen']] or event is None and now - m['saved'] < SAVE_EVERY or alive(app, SAVE_PID, b'neuro-save'):
        return
    m['saved'], m['fly'] = now - SAVE_EVERY + SAVE_SOON, now
    try:
        os.remove(app.r(SAVED))
    except OSError:
        pass
    _spawn(app)


def save_run(app):
    """The process `neuro-save`: the RAM document -> the older flash copy (0700 folder, synced), read back; its answer -> <ram>/neuro/saved.json.
    A flash that knows as much or more is not written."""
    for _ in range(SAVE_WAIT):  # the end of the mode beside the hourly save: one after the other, or the older snapshot could land last
        if not alive(app, SAVE_PID, b'neuro-save'):
            break
        app.ctx.sleep(1)
    else:
        return
    ov_exec.write_json(app.r(SAVE_PID), os.getpid(), sync=False)
    doc = doc_read(app.r(RAM_COPY))
    mine = unpacked(doc)
    if mine is None:
        return
    out = {'ok': False, 'n': [mine['learned'], mine['gen']]}
    try:
        docs, i = flash_copies(app)
        if i is None or N.brain_newest([unpacked(docs[i]), mine]) is mine:
            k = 1 if i == 0 else 0
            path = app.p(os.path.join(DIR, COPIES[k]))
            if docs[k] is None and os.path.exists(path):
                os.replace(path, path + '.bad')
            ov_exec.write_json(path, doc)
            out['ok'] = ov_exec.ro_path(path) is None and unpacked(doc_read(path)) == mine
        else:
            out['ok'] = ov_exec.ro_path(app.p(os.path.join(DIR, COPIES[i]))) is None  # a read-only flash: its RAM shadow is no flash
    except (OSError, ValueError, TypeError):
        pass
    ov_exec.write_json(app.r(SAVED), out, sync=False)


def flush(app):
    """The mode ends: the last RAM document goes to flash (by the process: the return waits for nothing)."""
    try:
        if os.path.exists(app.r(RAM_COPY)):
            _spawn(app)
    except Exception:  # noqa: BLE001
        pass


def _pair_seen(app):
    """The main pair as the loss recorder saw it in THIS tick, before its actions -> (channel, {'carrier', 'server', 'proto', 'ok'}) | None"""
    obs = getattr(app, '_nl_obs', None)
    chans = obs.get('chans') if isinstance(obs, dict) else None
    for ch in sorted(chans or {}):
        if isinstance(chans[ch], dict) and chans[ch].get('role') == 'pair':
            return ch, chans[ch]
    return None


def facts(app, st, now):
    """Before the controller: the votes of the methods for the order of the servers (ov_councild.facts)."""
    try:
        K.facts(app, _m(app, now), st)
    except Exception:  # noqa: BLE001 - see probe_start
        st.pop('votes', None)


def _alarm(app, act, probes, wan, now):
    """The net «alarm»: it forecasts and learns, nothing is switched by it."""
    try:
        m = _m(app, now)
        recs = K.watch(app, m, act, probes, wan, now, os.path.exists(app.r(LAB)))
        for r in recs:
            queue(m, r)
        if any(not r['lab'] for r in recs):
            publish(app, m, now)
    except Exception:  # noqa: BLE001 - see probe_start
        m = getattr(app, '_neuro', None)
        if isinstance(m, dict):
            m['car'] = {}


def watch(app, model, st, act, probes, peers, wan, now):
    """The records «out» and «late». Everything comes from what this tick already read; nothing is asked, changed or said."""
    _alarm(app, act, probes, wan, now)
    try:
        m = _m(app, now)
        if len(m['srv']) > len(model['servers']):
            ids = {x['id'] for x in model['servers']}
            m['srv'] = {k: v for k, v in m['srv'].items() if k in ids}
            K.prune(m, ids)
        got = _pair_seen(app)
        if got is None:
            m['out'] = m['late'] = m['key'] = None
            return
        ch, c = got
        tid = c.get('carrier')
        p = probes.get(tid) if isinstance(probes.get(tid), dict) else {}
        ok = None if tid is None or not p or p.get('passive') is True else c.get('ok') is True
        dead = any(isinstance(d, dict) and d.get('tunnel') == tid for d in act.get('dead_now') or [])
        if m.get('out') is None:
            m['ep'] = m.get('ep', 0) + 1
        out, done = N.out_step(m.get('out'), {'now': now, 'ok': ok, 'dead': dead, 'wan': wan, 'ep': m['ep']})
        m['out'] = out
        lab = os.path.exists(app.r(LAB))
        if done is not None:
            queue(m, {'k': 'out', 'ep': done['ep'], 't0': r1(done['t']), 'dead': r1(done['dead']),
                      'back': r1(done['back']),
                      'dark': r1(done['dark']), 'unk': r1(done['unk']),
                      'void': done['void'], 'lab': lab, 'm': r1(now)})
        had = done if done is not None else out
        key = [tid, c.get('server')]
        moved = act.get('channel') == ch and act.get('do') in ('switch', 'server', 'tier', 'restart')
        other = moved or (m.get('key') is not None and m['key'] != key)
        m['key'] = key
        e = peers.get(tid) if c.get('proto') == 'wg' and isinstance(peers, dict) and isinstance(peers.get(tid), dict) else {}
        seen = e.get('seen')
        spare = any(probes[t].get('ok') is True for t in sorted(probes) if t != tid and isinstance(probes[t], dict)
                    and any(x.get('id') == ch and t in (x.get('members') or []) for x in model['channels']))
        late, case = N.late_step(m.get('late'), {
            'now': now, 'gen': '%s/%s' % (e.get('pub'), e.get('hs')), 'age': now - seen if N.num(seen) else None, 'tx': e.get('tx'),
            'ok': ok, 'wan': wan, 'out': had['ep'] if had is not None and had.get('dead') is not None else None, 'other': other, 'spare': spare})
        m['late'] = late
        if case is not None:
            queue(m, {'k': 'late', 'ep': case['ep'], 't0': r1(case['t']), 'age': r1(case['age']), 'spare': case['spare'],
                      'came': r1(case['came']),
                      'broke': r1(case['broke']), 'void': case['void'], 'lab': lab, 'm': r1(now)})
    except Exception:  # noqa: BLE001 - see probe_start
        m = getattr(app, '_neuro', None)
        if isinstance(m, dict):
            m['out'] = m['late'] = m['key'] = None


def probe_end(app, now, cut=False):
    try:
        m = getattr(app, '_neuro', None)
        p = m.get('pend') if m else None
        if p is None:
            return
        m['pend'] = None
        now = p['t0'] if now is None else now
        y = None if cut else N.label(p['t0'], p['empty'], p['first'])
        lab = p['lab'] or os.path.exists(app.r(LAB))  # a fault of the stand at either end
        s = _server(m, p['sid'], now, p['who'])
        event = None
        if y is not None and not lab:
            row = log_row(m['brain'], p, y, app.ctx.wall())
            m['brain'], event = N.brain_check(m['brain'], p['x'], y, p['p']['rule'])
            N.cnt_add(s['h6'], y)
            N.cnt_add(s['h24'], y)
            N.cnt_add(m['all'], y)
            s['ok' if y else 'bad'] = now
            K.checked(app, m, p['sid'], p['who'] or '', y, now)
            m['recent'].append([now, p['sid'], y])
            del m['recent'][:-RECENT]
            if row is not None:
                if event is not None:
                    row['ev'] = event
                m['log'].append(row)
                del m['log'][:-LOG_KEEP]
        s['loss'] = p['loss']
        if y is not None and not lab:
            publish(app, m, now)
        queue(m, {'k': 'probe', 't0': r1(p['t0']), 'sid': p['sid'], 'y': y, 'lab': lab, 'bad': p['bad'], 'x': p['x'],
                  'p': p['p'], 'event': event, 'gen': p['gen'], 'n': p['n'], 'by': p['by']})  # the net that made the forecast
        save_step(app, m, now, event)
    except Exception:  # noqa: BLE001
        _drop(app)


def view(app):
    """The page «Нейро» -> {'done', 'code', 'why', 'neuro'}: read from the files the daemon wrote; nothing is written, asked or learned here."""
    got = load(app)
    b = got['brain'] or N.brain_new(1)
    docs, i = flash_copies(app)
    saved = docs[i].get('w') if i is not None and ov_exec.ro_path(app.p(os.path.join(DIR, COPIES[i]))) is None else None
    champ = b['champ'] is not None
    return {'done': True, 'code': None, 'why': None, 'neuro': {
        'v': 1, 'nsign': N.NSIGN, 'nhid': N.NHID, 'nw': N.NW, 'gen': b['gen'], 'learned': b['learned'], 'champ': champ,
        'start': b.get('base') or 0,
        'w': b['champ'] if champ else N.whole(b['student']), 'duel': [b['duel']['n0'], b['duel']['n1'], N.DUEL_NEED],
        'saved': math.floor(saved) if N.num(saved, 0) else None, 'now': math.floor(app.ctx.wall()), 'lab': os.path.exists(app.r(LAB)),
        'log': log_read(got['doc'].get('log')) if got['doc'] is not None else [], 'council': K.view(got['doc'], app.settings.get('council') != 0)}}
