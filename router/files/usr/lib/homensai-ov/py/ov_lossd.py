# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-112 loss: the DAEMON side of the background loss probe (ov_loss = the pure rules). Lua twin: lua/ov_lossd.lua.
ov_main calls only these functions (minimal wiring, none raises):
  facts(app, model, st, now)      before the controller: st['loss'] = the FRESH measurements of the WireGuard servers (ov_loss.rank_facts)
                                  while the probe is on (loss_every > 0), else no st['loss'] (the walk ranks as before a12-112)
  step(app, model, st, wan, now)  after the tick: a finished round is said (VPN-OWN-700) or a lost one (VPN-OWN-701); a running round is
                                  told to end before its next batch (<ram>/loss.stop) once a switch / walk is in progress; a new round
                                  starts when ov_loss.due (FIRST_S after the start, then every loss_every s; never busy / WAN down /
                                  one running) - only the daemon (a one-shot tick never leaves a process behind)
  stop(app)                       the mode ends: the running round ends before its next batch
  run(app, token)                 the round itself = the module's own process `loss-probe <token>` (ov_main.cmd_loss_probe): batches of
                                  ov_loss.BATCH endpoints, each ONE argv command through app.ctx.run (no shell quoting of ours), the
                                  result file <ram>/loss.json after every batch
  read(app)                       the result table {ip: [loss, rtt, t]} (the servers page)
The App's own state (RAM): app._loss = {'start', 'last', 'run', 't0', 'told'}. Under --root (tests) the command line of a new round goes
to <root>/loss-spawned.json."""
import os
import subprocess

import ov_codes
import ov_exec
import ov_loss as L


def C(key):
    return ov_codes.code(key)


def _m(app, now):
    m = getattr(app, '_loss', None)
    if m is None:
        m = app._loss = {'start': now, 'last': None, 'run': None, 't0': None, 'told': False}
    return m


def _every(app):
    v = (getattr(app, 'settings', None) or {}).get('loss_every', L.SETTINGS['loss_every'])
    return L.every(v if isinstance(v, (int, float)) and not isinstance(v, bool) else L.SETTINGS['loss_every'])  # a12-113: 0 | >= EVERY_MIN


def _bad(app):
    v = (getattr(app, 'settings', None) or {}).get('loss_bad', L.SETTINGS['loss_bad'])
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else L.SETTINGS['loss_bad']


def _doc(app):
    d = ov_exec.read_json(app.r(L.FILE))
    return d if isinstance(d, dict) else {}


def read(app):
    try:
        return L.table(_doc(app))
    except (OSError, ValueError, TypeError):
        return {}


def facts(app, model, st, now):
    """See the header. Never raises."""
    try:
        st.pop('loss', None)
        if _every(app) <= 0:
            return st
        lo = L.rank_facts(model, read(app), now, L.stale_s(_every(app)), _bad(app))  # a12-113: 3 rounds fresh, 2 bad rounds = bottom
        if lo:
            st['loss'] = lo
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        app._event('loss-facts %s' % type(e).__name__)
    return st


def _connecting(app):
    return any(getattr(t, 'job', None) is not None for t in (getattr(app, '_ov', None) or {}).values())


def _stop_file(app, on):
    p = app.r(L.STOP)
    if on:  # a plain RAM mark (no durability needed: it only ends a round early)
        with open(p, 'w') as f:
            f.write('1\n')
    else:
        try:
            os.remove(p)
        except OSError:
            pass


def _spawn(app, token):
    argv = app.self_argv() + ['loss-probe', token]
    if getattr(app, 'root', None):
        ov_exec.write_json(os.path.join(app.root, 'loss-spawned.json'), argv, sync=False)
        return True
    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                     start_new_session=True)
    return True


def step(app, model, st, wan, now):
    """See the header. Never raises."""
    try:
        _step(app, model, st, wan, now)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        app._event('loss-step %s' % type(e).__name__)


def _step(app, model, st, wan, now):
    m = _m(app, now)
    busy = L.busy(st, _connecting(app))
    if m['run'] is not None:
        doc = _doc(app)
        how = L.ended(doc, m['run'], m['t0'], now)
        if how is None:
            if busy and not m['told']:
                _stop_file(app, True)  # a walk began: the round ends before its next batch (at most one batch, ~14 s)
                m['told'] = True
            return
        if how == 'lost':
            app.say(C('OWN-LOSS-HELPER'), [['why', 'lost'], ['token', m['run']], ['s', int(max(0, now - m['t0']))]])
        else:
            sm = L.summary(doc, m['run'], _bad(app))
            app.say(C('OWN-LOSS-ROUND'), [['n', sm['n']], ['bad', sm['bad']], ['worst', sm['worst']], ['best_ms', sm['best_ms']],
                                          ['why', how], ['bar', _bad(app)], ['s', int(max(0, now - m['t0']))]])
        m['run'], m['told'] = None, False
    if os.path.exists(app.r('loss.now')):  # a12-117 (owner 03.12 «Проверить сейчас»): the page asked for a round now
        try:
            os.remove(app.r('loss.now'))
        except OSError:
            pass
        if m['run'] is None and _every(app) > 0:
            m['last'] = now - _every(app) - 1
    if not getattr(app, '_daemon', False) or not L.due(m, now, _every(app), busy, wan):
        return
    if not L.targets(model):
        m['last'] = now  # nothing to measure: look again after loss_every
        return
    token = '%d' % int(max(0, now))
    _stop_file(app, False)
    m['last'], m['t0'] = now, now
    try:
        ok = _spawn(app, token)
    except OSError:
        ok = False
    if ok:
        m['run'] = token
    else:
        app.say(C('OWN-LOSS-HELPER'), [['why', 'start'], ['token', token], ['s', 0]])


def stop(app):
    """The mode ends: a running round ends before its next batch. Never raises."""
    try:
        m = getattr(app, '_loss', None)
        if m and m.get('run') is not None:
            _stop_file(app, True)
            m['run'], m['told'] = None, False
    except OSError:
        pass


def run(app, token):
    """`loss-probe <token>`: one round (see the header). -> the number of endpoints measured."""
    if not L.token_ok(token):
        return 0
    mdl = app.model() or {}
    old = _doc(app)
    cur0 = old.get('cur') if isinstance(old, dict) and isinstance(old.get('cur'), int) and not isinstance(old.get('cur'), bool) and old['cur'] >= 0 else 0
    hosts = L.targets(mdl, cur0)
    allh = set(L.all_targets(mdl))
    keep = {h: v for h, v in L.table(old).items() if h in allh}  # the page keeps the last value of a host this round may not reach
    doc = {'run': token, 't0': app.ctx.clock(), 'hosts': keep, 'cur': cur0, 'total': len(allh), 'win': len(hosts), 'done': 0}  # review A06 / round 2: cur moves with the batches really run
    ov_exec.write_json(app.r(L.FILE), doc, sync=False)
    n, stopped, attempted = 0, False, 0
    for b in L.batches(hosts):
        if os.path.exists(app.r(L.STOP)):
            stopped = True
            break
        # a12-116 (review B LOW-2): a newer round (a restarted daemon) owns loss.json now - this one ends, never two rounds at once
        cur = _doc(app)
        if isinstance(cur, dict) and cur.get('run') != token:
            return n
        a = L.argv(b)
        if a is None:
            continue
        _rc, out, _err = app.ctx.run(a, timeout=L.TIMEOUT_S)
        cur = _doc(app)  # Nano a116 X1: a newer round took loss.json while this batch ran - end without writing
        if isinstance(cur, dict) and cur.get('run') != token:
            return n
        got = L.parse(out, b)
        n += len(got)
        attempted += len(b)
        doc = L.merge(doc, got, app.ctx.clock(), L.pair_s(_every(app), len(allh)))
        doc['cur'], doc['done'] = L.advance(mdl, cur0, attempted), attempted
        ov_exec.write_json(app.r(L.FILE), doc, sync=False)
    doc['end'] = app.ctx.clock()
    if stopped:
        doc['stopped'] = True
    ov_exec.write_json(app.r(L.FILE), doc, sync=False)
    return n
