# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 shadow: the DAEMON side of the detector science shadow (ov_shadow = the pure methods and statistics). Lua
twin: lua/ov_shadowd.lua (shared cases tests/test_ov_shadow111.py). ov_main calls only these functions (minimal wiring):
  tick(app, probes, act, now, cfg, wan, late)  right after ov_ctl.decide in the daemon's tick: the SAME probes (read only, never
          changed) and production's verdicts act['dead_now']; the setting shadow (1 on - the default, owner rule «science observer always
          on»; 0 off), the page's request file (run / stop), the hourly buckets, the comparison run end (VPN-OWN-641), the CPU guard (the
          mean step above ov_shadow.BUDGET_US = paused for an hour, VPN-OWN-642). Files: <ram>/shadow.json (the store, written only when
          it changed: an event, a new hour, a run), <ram>/shadow-brief.json (the status brief), <conf>/shadow.json (the flash copy, at
          most once per FLASH_EVERY s and at a run end: <= 24 small writes a day). Never raises (the caller wraps it too).
  get(app)                 RPC ownvpn_view {action: 'shadow_get'} (read only) -> {done, code, why, shadow: ov_shadow.view}
  request(app, secs, stop) RPC ownvpn {action: 'shadow_run', version: secs} / {action: 'shadow_stop'}: the request file for the daemon
                           (it takes it within a tick); refused with why 'mode' (the module is not running) or 'off' (the shadow off)
  status(app, st)          the status: st['shadow'] = {on, days, k (the event counter), run (end) | None, paused, cost} and
                           st['settings'] shadow / shadow_days (the page's rows)
The App's own state: app._shadow = {'sh', 'store', 'cost', 'paused', 'flash_t', 'dirty', 'brief_t', 'off_said'} (created on the first
tick). App.SHADOW_TIMER (tests) replaces the CPU timer (time.process_time)."""
import os
import time

import ov_codes
import ov_exec
import ov_shadow as SH

SETTINGS = {'shadow': 1, 'shadow_days': SH.DAYS[2]}
MIN = {'shadow_days': SH.DAYS[0]}
MAX = {'shadow': 1, 'shadow_days': SH.DAYS[1]}
KEYS = ('shadow', 'shadow_days')
REQ = 'shadow-req.json'
BRIEF = 'shadow-brief.json'
REQ_AGE = 120  # s: an older request (the module was stopped meanwhile) is dropped
BRIEF_EVERY = 300


def C(key):
    return ov_codes.code(key)


def on(app):
    return app.settings.get('shadow') != 0


def nd(app):
    return SH.days(app.settings.get('shadow_days'))


def _wall(app):
    w = app.ctx.wall()
    return w if isinstance(w, (int, float)) and not isinstance(w, bool) and w > 0 else 0


def _timer(app):
    f = getattr(app, 'SHADOW_TIMER', None)
    return f() if callable(f) else time.process_time()


def load(app):
    """The store: the RAM copy (a daemon restart), else the flash copy (a boot), else empty; an unreadable file = VPN-OWN-643 once."""
    bad = False
    for path in (app.r(SH.FILE), app.p(SH.FILE)):
        if not os.path.exists(path):
            continue
        raw = ov_exec.read_json(path)
        store, good = SH.clean(raw)
        if good and raw is not None:
            return store, bad
        app.say(C('OWN-SHADOW-STORE-BAD'), [['file', path]])
        bad = True
    return SH.clean(None)[0], bad


def _mem(app):
    m = getattr(app, '_shadow', None)
    if not isinstance(m, dict):
        store, bad = load(app)
        m = {'sh': SH.new(), 'store': store, 'force': bad, 'cost': None, 'paused': None, 'flash_t': None, 'dirty': False, 'brief_t': None,
             'off_said': False}
        app._shadow = m
    return m


def _brief(app, m):
    run = m['store'].get('run')
    return {'k': m['store']['k'], 'run': run['end'] if isinstance(run, dict) else None, 'paused': m['paused'], 'cost': m['cost']}


def _write(app, m, now, flash=False):
    ov_exec.write_json(app.r(SH.FILE), m['store'], sync=False)
    ov_exec.write_json(app.r(BRIEF), _brief(app, m), sync=False)
    m['brief_t'] = now
    m['dirty'] = True
    if flash or m['flash_t'] is None or now - m['flash_t'] >= SH.FLASH_EVERY:
        try:
            ov_exec.write_json(app.p(SH.FILE), m['store'], sync=True)
            m['flash_t'] = now
            m['dirty'] = False
        except OSError:
            pass


def _take_req(app, m, wall):
    path = app.r(REQ)
    if not os.path.exists(path):
        return False
    req = ov_exec.read_json(path)
    try:
        os.remove(path)
    except OSError:
        pass
    if not isinstance(req, dict) or not isinstance(req.get('t'), (int, float)) or not 0 <= wall - req['t'] <= REQ_AGE:
        return False
    if req.get('stop') == 1:
        run = SH.run_stop(m['store'], wall, 'owner')
        if run is not None:
            app.say(C('OWN-SHADOW-RUN-DONE'), SH.run_fields(run))
        return run is not None
    run = SH.run_start(m['store'], wall, req.get('run'), req.get('by'))
    last = m['store'].get('last')
    if isinstance(last, dict) and last.get('stop') == 'restart' and last.get('at') == run['t0']:
        app.say(C('OWN-SHADOW-RUN-DONE'), SH.run_fields(last))
    app.say(C('OWN-SHADOW-RUN-START'), [['seconds', run['secs']], ['by', run['by']]])
    return True


def tick(app, probes, act, now, cfg, wan, late):
    try:
        _tick(app, probes, act, now, cfg, wan, late)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError) as e:
        app._shadow_err = '%s: %s' % (type(e).__name__, e)  # the last failure (the tests read it)


def _tick(app, probes, act, now, cfg, wan, late):
    m = _mem(app)
    wall = _wall(app)
    if not on(app):
        if not m['off_said'] and isinstance(m['store'].get('run'), dict):
            app.say(C('OWN-SHADOW-RUN-DONE'), SH.run_fields(SH.run_stop(m['store'], wall, 'off')))
            _write(app, m, now, True)
        m['off_said'] = True
        m['sh'] = SH.new()
        return
    m['off_said'] = False
    if m['paused'] is not None:
        if now < m['paused']:
            return
        m['paused'] = None
        m['cost'] = None
        m['sh'] = SH.new()  # the counters of an hour ago are no evidence
    t0 = _timer(app)
    changed = _take_req(app, m, wall) or m.pop('force', False)  # a damaged copy was replaced: written again at once
    need = cfg.get('fails_needed') if isinstance(cfg, dict) else None
    dead = [d.get('tunnel') for d in (act or {}).get('dead_now') or [] if isinstance(d, dict)]
    m['sh'], evs, nv = SH.step(m['sh'], now, probes, dead, need, wan is False or late is True)
    n = nd(app)
    changed = SH.observe(m['store'], wall, n) or changed
    changed = SH.add(m['store'], wall, evs, nv, n) or changed
    fin = SH.run_due(m['store'], wall)
    if fin is not None:
        app.say(C('OWN-SHADOW-RUN-DONE'), SH.run_fields(fin))
    us = int((_timer(app) - t0) * 1000000)
    m['cost'], over = SH.cost_add(m['cost'], us)
    if over:
        m['paused'] = now + SH.PAUSE
        app.say(C('OWN-SHADOW-PAUSED'), [['avg_us', m['cost']['avg']], ['max_us', m['cost']['max']], ['seconds', SH.PAUSE]])
        changed = True
    if changed or fin is not None:
        _write(app, m, now, fin is not None)
    elif m['brief_t'] is None or now - m['brief_t'] >= BRIEF_EVERY:
        ov_exec.write_json(app.r(BRIEF), _brief(app, m), sync=False)
        m['brief_t'] = now
        if m['dirty'] and (m['flash_t'] is None or now - m['flash_t'] >= SH.FLASH_EVERY):
            _write(app, m, now, True)


def _read_store(app):
    for path in (app.r(SH.FILE), app.p(SH.FILE)):
        raw = ov_exec.read_json(path)
        if raw is not None and raw is not False:  # a damaged copy: the next one
            return SH.clean(raw)[0]
    return SH.clean(None)[0]


def _read_brief(app):
    b = ov_exec.read_json(app.r(BRIEF))
    return b if isinstance(b, dict) else {}


def get(app):
    b = _read_brief(app)
    return {'done': True, 'code': None, 'why': None,
            'shadow': SH.view(_read_store(app), _wall(app), on(app), nd(app), b.get('cost'), b.get('paused'))}


def request(app, secs, stop=False):
    if app.mode() != 'on':
        return {'done': False, 'code': None, 'why': 'mode'}
    if not on(app):
        return {'done': False, 'code': None, 'why': 'off'}
    w = _wall(app)
    ov_exec.write_json(app.r(REQ), {'stop': 1, 't': w} if stop else {'run': SH.run_secs(secs), 'by': 'owner', 't': w}, sync=False)
    return {'done': True, 'code': None, 'why': None, 'secs': None if stop else SH.run_secs(secs)}


def status(app, st):
    b = _read_brief(app)
    st['shadow'] = {'on': on(app), 'days': nd(app), 'k': b.get('k') if isinstance(b.get('k'), int) else 0, 'run': b.get('run'),
                    'paused': b.get('paused'), 'cost': b.get('cost') if isinstance(b.get('cost'), dict) else None}
    if isinstance(st.get('settings'), dict):
        st['settings']['shadow'] = 1 if on(app) else 0
        st['settings']['shadow_days'] = nd(app)
