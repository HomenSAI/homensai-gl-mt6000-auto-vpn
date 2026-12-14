# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 ovprobe: the DAEMON side of the OpenVPN liveness probe without a login (ov_ovprobe = the pure scheduler + the
helper process). Lua twin: lua/ov_ovprobed.lua. ov_main calls only these functions (minimal wiring, never raises):
  facts(app, model, facts, now)       before the controller: reaps a finished helper (absorb, VPN-OWN-664 / 666 / 667) and puts the facts
                                      ovprobe / ovprobe_on / ovprobe_cal / ovprobe_fresh and a FRESH list facts['ovprobe_req'] (contract:
                                      ov_ovprobe header) - the controller appends the IPv4s it wants probed, in place
  step(app, model, facts, wan, now)   after the tick: takes the requests, plans the next batch (ov_ovprobe.plan) and starts the helper;
                                      only the daemon (a one-shot tick never leaves a helper behind), never without the WAN, one helper at a
                                      time, no background batch while an OpenVPN member is connecting (never disturbs make-before-break)
  login(app, code, fields)            every OpenVPN host attempt line (VPN-OWN-290): ok=true = a real login succeeded -> the calibration
                                      probe of that host is asked (ov_ovprobe.cal_ask)
  stop(app)                           the mode ends: a running helper is killed, its files removed
  status(app, st)                     st['ovprobe'] = ov_ovprobe.view (the lamp «отвечает / молчит» per host), st['settings'] ovpn_probe /
                                      ovpn_probe_fresh (the page's rows)
Files (RAM only): <ram>/ovprobe.json (the scheduler state - addresses, states, times; no secret), <ram>/ovprobe/ (0700): spec.<id>.json
(0600, the static key of the profiles of the batch - the helper reads and REMOVES it at once; the daemon removes it too), out.<id>.jsonl
(the helper's lines; <id> = the run's start in ms) and helper.pid (the running helper: a restarted daemon kills it, O20). The App's own state: app._ovprobe = {'ps', 'run', 'req', 'keysaid'}. App.OVPROBE_CMD (tests: a fake helper) replaces
[python3, ov_ovprobe.py]."""
import json
import math
import os
import signal
import subprocess
import sys

import ov_codes
import ov_exec
import ov_ovprobe as OP

SETTINGS = dict(OP.SETTINGS)
MIN = {k: b[0] for k, b in OP.BOUNDS.items()}
MAX = {k: b[1] for k, b in OP.BOUNDS.items()}
KEYS = OP.KEYS
FILE = 'ovprobe.json'
DIR = 'ovprobe'
HELPER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ov_ovprobe.py')
PY = '/usr/bin/python3'
REQ_MAX = 64  # the requests waiting for their host's gap (HOST_GAP) at most


def C(key):
    return ov_codes.code(key)


def _m(app):
    m = getattr(app, '_ovprobe', None)
    if m is None:
        ps = ov_exec.read_json(app.r(FILE))
        m = app._ovprobe = {'ps': ps if isinstance(ps, dict) else {}, 'run': None, 'req': [], 'keysaid': []}
    return m


def _save(app, m):
    ov_exec.write_json(app.r(FILE), m['ps'], sync=False)


def _files(app, rid=None):
    """O20 (136 review): each run has its own spec/out (the run id = the start time in ms); helper.pid {pid, spec, out} names the running
    helper so that after a daemon restart (run=None) the old daemon's helper (alive up to RUN_MAX) is killed and its files removed
    (_orphan) before a new one starts - never two helpers writing one out.jsonl, never a double probe stream."""
    d = app.r(DIR)
    x = '.%s' % rid if rid else ''
    return d, os.path.join(d, 'spec%s.json' % x), os.path.join(d, 'out%s.jsonl' % x), os.path.join(d, 'helper.pid')


def _run_id(now):
    return '%.0f' % math.floor(max(0, now or 0) * 1000)


def _rm(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _cmd(app):
    c = getattr(app, 'OVPROBE_CMD', None)
    if c:
        return list(c)
    return [PY if os.path.exists(PY) else (sys.executable or 'python3'), HELPER]


def _orphan(app, m):
    """Once per daemon start: the helper named by helper.pid (a previous daemon's) is killed - only when /proc/<pid>/cmdline still holds
    its --spec path (never a recycled pid) - and its spec/out removed."""
    if m.get('orphan'):
        return
    m['orphan'] = True
    d, _sp, _out, pf = _files(app)
    o = ov_exec.read_json(pf)
    if isinstance(o, dict):
        pid, spec = o.get('pid'), o.get('spec')
        if isinstance(pid, int) and not isinstance(pid, bool) and pid > 1 and isinstance(spec, str) and spec:
            try:
                with open('/proc/%d/cmdline' % pid, 'rb') as f:
                    c = f.read()
            except OSError:
                c = b''
            if spec.encode('utf-8') in c:
                try:
                    os.kill(pid, getattr(signal, 'SIGKILL', signal.SIGTERM))
                    app._event('ovprobe-orphan killed %d' % pid)
                except OSError:
                    pass
        for p in (o.get('spec'), o.get('out')):
            if isinstance(p, str) and p.startswith(d + os.sep):
                _rm(p)
    _rm(pf)


def _spawn(app, spec, rid=None):
    """The spec 0600 in the 0700 RAM dir, then the helper in the background -> the handle (Popen) or (None, why)."""
    d, sp, out, pf = _files(app, rid)
    try:
        os.makedirs(d, mode=0o700, exist_ok=True)
        os.chmod(d, 0o700)
        _rm(sp)
        fd = os.open(sp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, json.dumps(spec).encode('utf-8'))
        finally:
            os.close(fd)
    except OSError:
        _rm(sp)
        return None, 'write'
    try:
        with open(out, 'wb') as fo:
            p = subprocess.Popen(_cmd(app) + ['--spec', sp], stdin=subprocess.DEVNULL, stdout=fo, stderr=subprocess.DEVNULL,
                                 close_fds=True)
    except OSError:
        _rm(sp)
        return None, 'start'
    try:
        ov_exec.write_json(pf, {'pid': p.pid, 'spec': sp, 'out': out}, sync=False)
    except OSError:
        pass
    return p, None


def _poll(run):
    """-> None while the helper runs, else its exit code."""
    return run['h'].poll()


def _kill(run):
    try:
        run['h'].kill()
        run['h'].wait(timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _lines(app, rid=None):
    _d, _sp, out, _pf = _files(app, rid)
    res, done = [], False
    try:
        with open(out, 'rb') as f:
            data = f.read(262144)
    except OSError:
        return res, done
    for ln in data.decode('utf-8', 'replace').splitlines():
        try:
            x = json.loads(ln)
        except ValueError:
            continue
        if isinstance(x, dict) and 'done' in x:
            done = True
        elif isinstance(x, dict) and isinstance(x.get('ip'), str):
            res.append(x)
    return res, done


def _end(app, m, now, why=None, rc=None):
    """The helper ended (or was killed): its lines absorbed, the codes said, the files removed."""
    run = m['run']
    m['run'] = None
    res, done = _lines(app, run.get('id'))
    _d, sp, out, pf = _files(app, run.get('id'))
    _rm(sp)
    _rm(out)
    _rm(pf)
    ps, sm = OP.absorb(m['ps'], res, run['t0'], now)
    if done and why is None:
        ps['fail'] = {}
    else:
        ps, first = OP.failed(ps, now)
        if first:
            app.say(C('OWN-OVPN-PROBE-HELPER'), [['why', why or 'exit'], ['rc', rc]])
    m['ps'] = ps
    if sm['n']:
        app.say(C('OWN-OVPN-PROBE'), [['n', sm['n']], ['alive', sm['alive']], ['dead', sm['dead']], ['refused', sm['refused']],
                                      ['other', sm['other']], ['why', ','.join(run['why'])], ['ms', int(max(0, now - run['t0']) * 1000)]]
                 + ([['cal_ok', ','.join(sm['cal_ok'])]] if sm['cal_ok'] else []))
    for tid in sm['cal_bad']:
        st = next((r.get('state') for r in res if r.get('why') == 'cal' and r.get('tunnel') == tid), None)
        app.say(C('OWN-OVPN-PROBE-CAL-BAD'), [['tunnel', tid], ['state', st]])
    _save(app, m)


def _reap(app, m, now):
    run = m['run']
    if run is None:
        return
    rc = _poll(run)
    if rc is None:
        if now - run['t0'] >= OP.RUN_MAX:
            _kill(run)
            _end(app, m, now, 'timeout')
        return
    _end(app, m, now, None if rc == 0 else 'exit', rc)


def facts(app, model, facts, now):
    """See the header. Never raises: a failure leaves the facts «off» (the walk as today)."""
    facts['ovprobe'], facts['ovprobe_on'], facts['ovprobe_cal'] = {}, False, {}
    facts['ovprobe_fresh'] = OP.cfg_of(app.settings)['ovpn_probe_fresh']
    facts['ovprobe_req'] = []
    try:
        m = _m(app)
        if app._daemon:
            _orphan(app, m)
            _reap(app, m, now)
        f, on, cal = OP.facts_of(m['ps'], OP.targets(model), app.settings)
        facts['ovprobe'], facts['ovprobe_on'], facts['ovprobe_cal'] = f, on, cal
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        app._event('ovprobe-facts %s' % type(e).__name__)


def _busy(app):
    """The hosts of the running OpenVPN processes (never probed in the background) and whether a member is connecting now."""
    busy, connecting = [], False
    for t in (getattr(app, '_ov', None) or {}).values():
        if getattr(t, 'job', None) is not None:
            connecting = True
        srv = (getattr(t, 'entry', None) or {}).get('servers') or []
        i = getattr(t, 'idx', None)
        if getattr(t, 'dev', None) is not None and isinstance(i, int) and 0 <= i < len(srv) and isinstance(srv[i], dict):
            busy.append(srv[i].get('host'))
    return busy, connecting


def step(app, model, facts, wan, now):
    """See the header. Never raises."""
    try:
        _step(app, model, facts, wan, now)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        app._event('ovprobe-step %s' % type(e).__name__)


def _step(app, model, facts, wan, now):
    m = _m(app)
    tg = OP.targets(model)
    known = {t['ip'] for t in tg}
    for ip in facts.get('ovprobe_req') if isinstance(facts.get('ovprobe_req'), list) else []:
        if isinstance(ip, str) and ip in known and ip not in m['req']:
            m['req'].append(ip)
    m['req'] = [ip for ip in m['req'] if ip in known][-REQ_MAX:]
    if not app._daemon or m['run'] is not None or wan is False:
        return
    _orphan(app, m)
    busy, connecting = _busy(app)
    jobs, ps = OP.plan(m['ps'], tg, m['req'], busy, now, app.settings, not connecting)
    if not jobs:
        return
    m['ps'] = ps
    planned = {j['ip'] for j in jobs}
    m['req'] = [ip for ip in m['req'] if ip not in planned]
    spec, missing = OP.spec_of(jobs, model, app.ctx.secrets, app.settings)
    for tid in missing:
        if tid not in m['keysaid']:
            m['keysaid'].append(tid)
            app.say(C('OWN-OVPN-PROBE-HELPER'), [['why', 'key'], ['tunnel', tid]])
    if not spec['jobs']:
        _save(app, m)
        return
    why = sorted({j['why'] for j in spec['jobs']})
    rid = _run_id(now)
    h, bad = _spawn(app, spec, rid)
    spec.clear()  # the static keys leave this process's memory with the dict (the helper has its own copy)
    if h is None:
        m['ps'], first = OP.failed(m['ps'], now)
        if first:
            app.say(C('OWN-OVPN-PROBE-HELPER'), [['why', bad], ['rc', None]])
        _save(app, m)
        return
    m['run'] = {'h': h, 't0': now, 'why': why, 'id': rid}
    _save(app, m)


def login(app, code, fields):
    """VPN-OWN-290 ok=true (a real login of tunnel `tunnel` on addr ip:port/proto) -> the calibration of that host. Never raises."""
    try:
        if code != C('OWN-OVPN-HOST-TRY') or not isinstance(fields, dict) or fields.get('ok') is not True:
            return
        m = _m(app)
        m['ps'] = OP.cal_ask(m['ps'], fields.get('tunnel'), fields.get('addr'))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        app._event('ovprobe-login %s' % type(e).__name__)


def stop(app):
    """The mode ends: the helper never outlives it."""
    m = getattr(app, '_ovprobe', None)
    if not m or m.get('run') is None:
        return
    _kill(m['run'])
    rid = m['run'].get('id')
    m['run'] = None
    _d, sp, out, pf = _files(app, rid)
    _rm(sp)
    _rm(out)
    _rm(pf)


def status(app, st, model=None):
    """The status page: st['ovprobe'] (read from the RAM state the daemon writes) and the two settings rows."""
    try:
        ps = ov_exec.read_json(app.r(FILE))
        mdl = model if isinstance(model, dict) else (app.model() or {})
        st['ovprobe'] = OP.view(ps if isinstance(ps, dict) else {}, OP.targets(mdl), app.ctx.clock(), app.settings)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        st['ovprobe'] = None
    s = st.get('settings')
    if isinstance(s, dict):
        for k in KEYS:
            s[k] = app.settings.get(k, SETTINGS[k])
