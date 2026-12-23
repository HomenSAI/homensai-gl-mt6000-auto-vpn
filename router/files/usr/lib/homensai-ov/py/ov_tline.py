# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-112 stats (owner 02.12 14:04: «раньше можно было посмотреть статистику работы за сутки: на каком канале
работало, сколько времени, какие были разрывы связи ... график-гистограмма: на каком канале, на каком провайдере, сколько времени,
сколько перерывов - всё в кучу»): the 24-hour TIMELINE of the LAN carrier. Pure (it only observes, never decides). Lua twin:
lua/ov_tline.lua (shared cases tests/test_ov_tline.py + tests/ov_driver_tline.lua).

Every tick of the daemon (ov_main.trans_observe, the same view as the transition stopwatch ov_trans) gives ONE sample of the main
pair: key = 'provider|proto|bridge|reserve' of the tunnel that carries the LAN (the pair channel's carrier: during the bridge the
carrier IS the bridge member) and ok = the probe through that tunnel answered and the WAN is not down. The seconds since the previous
tick (the monotonic clock, whole seconds, a gap > MAX_DT is not counted: a stalled / restarted daemon) go to the 5-minute bucket of the
wall clock: ok -> the carrier key, not ok -> d (seconds without internet). A loss = a run of not-ok ticks: n counts the losses that
began in the bucket (counted when the first not-ok second is accounted), m = the longest loss (seconds, an ongoing one included) seen in
the bucket. 288 buckets = 24 h are kept (RAM file every RAM_EVERY s and at a bucket change; flash at most every FLASH_EVERY s - the
flash-wear rule of the summaries). An unsynchronised wall clock is never bucketed (the time is lost, never misplaced).

state = {'v': 1, 'b': [[idx, d, n, m, {key: s}], ...] (ascending idx = wall // BUCKET), 'dn': seconds of the ongoing loss | None,
         'last': whole monotonic seconds of the previous tick | None, 'f': not-ok ticks in a row before the loss is confirmed,
         'pd': their (and skipped ticks') pending seconds (these three: process only, never saved)}
a12-113 (review 112 A MED-1 / LOW-1): a loss = fails_needed not-ok ticks in a row (the controller's rule), a skipped carrier probe is
no verdict; a reboot (only the flash copy left) starts without an ongoing loss.
API: new() clean(x) key(prov, proto, bridge, reserve) tick(tl, mono, wall, smp) -> bool (changed)  saved(tl)  view(tl, wall)"""
import math
import re

BUCKET = 300
KEEP = 288
MAX_DT = 120
RAM_EVERY = 60
FLASH_EVERY = 3600
FILE = 'timeline.json'
SCHEMA = 1
_KEY = re.compile(r'^(?:[A-Za-z0-9 ._+-]{1,32}|\?)\|(wg|ovpn|\?)\|[01]\|[01]$')
_PROV = re.compile(r'[^A-Za-z0-9 ._+-]')


def new():
    return {'v': SCHEMA, 'b': [], 'dn': None, 'w': None, 'last': None, 'f': 0, 'pd': 0}


def _int(v, lo, hi):
    return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def key(prov, proto, bridge, reserve):
    p = _PROV.sub('', prov)[:32] if isinstance(prov, str) else ''
    return '%s|%s|%d|%d' % (p or '?', proto if proto in ('wg', 'ovpn') else '?', 1 if bridge else 0, 1 if reserve else 0)


def clean(x):
    """A saved timeline (RAM / flash JSON, also the Lua twin's: an empty list may come as {}) -> a valid state; damaged parts dropped."""
    tl = new()
    if not isinstance(x, dict) or x.get('v') != SCHEMA:
        return tl
    out = []
    for r in x.get('b') if isinstance(x.get('b'), list) else []:
        if not (isinstance(r, list) and len(r) == 5 and _int(r[0], 0, 2 ** 31 - 1) and _int(r[1], 0, 2 * BUCKET)
                and _int(r[2], 0, 2 * BUCKET) and _int(r[3], 0, 2 ** 31 - 1)):
            continue
        if out and r[0] <= out[-1][0]:
            continue
        c = {}
        for k, s in (sorted(r[4].items(), key=lambda kv: str(kv[0])) if isinstance(r[4], dict) else []):
            if isinstance(k, str) and _KEY.match(k) and _int(s, 1, 2 * BUCKET) and len(c) < 16:
                c[k] = s
        out.append([r[0], r[1], r[2], r[3], c])
    if out:
        out = [r for r in out if r[0] > out[-1][0] - KEEP]
    tl['b'] = out
    tl['dn'] = x['dn'] if _int(x.get('dn'), 0, 2 ** 31 - 1) else None
    tl['w'] = x['w'] if tl['dn'] is not None and _int(x.get('w'), 1, 2 ** 53) else None
    return tl


def saved(tl):
    """The part written to RAM / flash (the monotonic clock of the process is not)."""
    out = {'v': SCHEMA, 'b': tl['b'], 'dn': tl['dn']}
    if tl['dn'] is not None and tl.get('w') is not None:
        out['w'] = tl['w']  # the wall clock of the last sample of the open loss (a restart: does it go on?)
    return out


def rebase(b, idx):
    """a13-149 (audit A5): the wall clock went back by d >= 2 buckets (rows [[idx, ...], ...], `idx` = the bucket now) -> the rows it left
    in the future come back: only they when they fit behind the older rows (a clock that was wrong for a while), else every row (the whole
    history was written by the wrong clock). Nothing is merged or counted twice. -> d (0 = nothing moved; one bucket = a small step of
    the clock: the newest bucket goes on as before)"""
    d = b[-1][0] - idx if b else 0
    if d < 2:
        return 0
    n = next(i for i, r in enumerate(b) if r[0] > idx)
    if n > 0 and b[n][0] - d <= b[n - 1][0]:
        n = 0
    for r in b[n:]:
        r[0] -= d
    return d


def tick(tl, mono, wall, smp):
    """One sample: smp = {'key', 'ok', 'need'?, 'skip'?} | None (the module carries nothing: only the clock moves). -> True when the
    state changed. a12-113 (review A MED-1): a loss is counted only after `need` (= the controller's fails_needed; absent = 1) not-ok
    ticks IN A ROW - a single lost probe is no loss; the seconds of a not-yet-confirmed run (and of skipped ticks) wait in 'pd' and go
    to the carrier key when the probe answers again, or to the loss when it is confirmed. A tick with 'skip' (the OpenVPN carrier's own
    executor job decides it, the controller counts no failure either) neither advances nor breaks the run."""
    if not isinstance(mono, (int, float)) or isinstance(mono, bool):
        return False
    m = int(math.floor(mono))
    last, tl['last'] = tl.get('last'), m
    if smp is None:
        tl['f'], tl['pd'] = 0, 0
        if tl['dn'] is not None:
            tl['dn'] = None
            return True
        return False
    dt = m - last if isinstance(last, int) and 0 < m - last <= MAX_DT else 0
    changed = False
    if isinstance(last, int) and m - last > MAX_DT:
        # a13-149 (audit A6): nobody looked for longer than MAX_DT - a loss before the gap and one after it are never one run (its length and
        # its start would be invented): the loss before it ends here, a new one is confirmed anew
        tl['f'], tl['pd'] = 0, 0
        changed = tl['dn'] is not None
        tl['dn'] = None
    if not isinstance(wall, (int, float)) or isinstance(wall, bool) or wall <= 0:
        return changed
    idx = int(wall // BUCKET)
    b = tl['b']
    if last is None and tl['dn'] is not None and not 0 <= wall - (tl.get('w') or 0) <= MAX_DT + RAM_EVERY:
        tl['dn'] = None  # audit A6 / Codex r5 #14: the same for a saved loss whose last sample is older than that (the file is written
        changed = True  # every RAM_EVERY s) or not known
    tl['w'] = int(wall)
    if rebase(b, idx):
        changed = True
    if not b or b[-1][0] < idx:
        b.append([idx, 0, 0, 0, {}])
        while b and b[0][0] <= idx - KEEP:
            b.pop(0)
        changed = True
    bk = b[-1]  # a clock set back by one bucket stays in the newest one (more: rebase)
    need = smp.get('need') if _int(smp.get('need'), 1, 10) else 1
    f, pd = tl.get('f') or 0, tl.get('pd') or 0
    if smp.get('skip') is True:
        if tl['dn'] is None:
            tl['pd'] = min(2 * BUCKET, pd + dt)  # decided by the next judged tick
            return changed
        # a confirmed loss goes on (its carrier is being replaced): falls through to the loss seconds below
    elif smp.get('ok') is True:
        dt += pd
        tl['f'], tl['pd'] = 0, 0
        if dt > 0:
            k = smp.get('key') if isinstance(smp.get('key'), str) and _KEY.match(smp['key']) else '?|?|0|0'
            bk[4][k] = min(2 * BUCKET, bk[4].get(k, 0) + dt)
            changed = True
        if tl['dn'] is not None:
            tl['dn'] = None
            changed = True
        return changed
    elif tl['dn'] is None:
        f += 1
        if f < need:  # not a loss yet: one probe more must fail in a row
            tl['f'], tl['pd'] = f, min(2 * BUCKET, pd + dt)
            return changed
        tl['f'], tl['pd'] = 0, 0
        tl['dn'] = 0
        dt += pd
        changed = True
    if dt > 0:
        if tl['dn'] == 0:
            bk[2] = min(2 * BUCKET, bk[2] + 1)  # the loss is counted with its first accounted second
        tl['dn'] += dt
        bk[1] = min(2 * BUCKET, bk[1] + dt)
        bk[3] = max(bk[3], tl['dn'])
        changed = True
    return changed


def view(tl, wall):
    """The status field `timeline`: the buckets of the last 24 h of the router's wall clock (now = its bucket index)."""
    now = int(wall // BUCKET) if isinstance(wall, (int, float)) and not isinstance(wall, bool) and wall > 0 else None
    b = [r for r in tl['b'] if now is None or now - KEEP < r[0] <= now]
    return {'v': SCHEMA, 'bucket': BUCKET, 'now': now, 'b': b, 'dn': tl['dn']}


def sample(model, view_, st, prov_of):
    """The pair's sample from the stopwatch's view (ov_main.trans_view) -> {'key', 'ok'} | None (no pair channel carries).
    prov_of(model, tid) -> the provider name (ov_prov.provider_of_tunnel)."""
    pair = next((c for c in model.get('channels') or [] if isinstance(c, dict) and c.get('role') == 'pair' and c.get('active')), None)
    if pair is None:
        return None
    ch = (view_.get('channels') or {}).get(pair['id']) or {}
    tid = ch.get('carrier') or pair['active']
    proto = ((view_.get('tunnels') or {}).get(tid) or {}).get('proto')
    try:
        prov = prov_of(model, tid)
    except (KeyError, TypeError, ValueError, AttributeError):
        prov = None
    smp = {'key': key(prov, proto, view_.get('bridge') is not None, pair.get('on') == 'reserve'),
           'ok': ch.get('ok') is True and view_.get('wan') != 'down'}
    if ch.get('skip') is True and view_.get('wan') != 'down':
        smp['skip'] = True  # a12-113: the carrier's probe was left out of this tick (its executor job decides it) - no verdict
    return smp


# --- the daemon side (ov_main calls observe() from trans_observe and status() from the status command) ----------------------------
def _read(app):
    import ov_exec
    x = ov_exec.read_json(app.r(FILE))
    if isinstance(x, dict):
        return clean(x)
    tl = clean(ov_exec.read_json(app.p(FILE)))
    tl['dn'] = None  # a12-113 (review A LOW-1): the hourly flash copy (a reboot) never resurrects an ongoing loss
    return tl


def observe(app, model, view_, st, now):
    """One tick: the sample into the timeline; the RAM copy at most every RAM_EVERY s (and at a new bucket), flash every FLASH_EVERY s."""
    import ov_exec
    import ov_prov
    tl = getattr(app, '_tline', None)
    if tl is None:
        tl = app._tline = _read(app)
        app._tline_ram = app._tline_fl = now
    w = app.ctx.wall() if app.clock_synced() else None
    n0 = len(tl['b']) and tl['b'][-1][0]
    smp = sample(model, view_, st, ov_prov.provider_of_tunnel)
    if smp is not None:  # a12-113 (review A MED-1): the loss rule of the controller (fails_needed not-ok ticks in a row)
        smp['need'] = (getattr(app, 'settings', None) or {}).get('fails_needed')
    if not tick(tl, now, w, smp):
        return
    roll = (len(tl['b']) and tl['b'][-1][0]) != n0
    if roll or not (0 <= now - app._tline_ram < RAM_EVERY):
        app._tline_ram = now
        ov_exec.write_json(app.r(FILE), saved(tl), sync=False)
    if not (0 <= now - app._tline_fl < FLASH_EVERY):
        app._tline_fl = now
        ov_exec.write_json(app.p(FILE), saved(tl), sync=True)


def status(app, st):
    try:
        w = app.ctx.wall()
        # a13-137 O12: the daemon's own timeline (memory, this tick) - never the RAM copy written at most every RAM_EVERY s; another
        # process (the one-shot status) reads the copy
        tl = getattr(app, '_tline', None)
        st['timeline'] = view(tl if isinstance(tl, dict) else _read(app), w if isinstance(w, (int, float)) else None)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        st['timeline'] = None
