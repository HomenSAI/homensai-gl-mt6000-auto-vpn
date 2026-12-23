# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-117 stats (owner 03.12: «ты знаешь, сколько трафика у нас идёт ... нарисовать на странице «Статистика» среднюю скорость
в мегабитах в минуту, максимальную и среднюю, трафик за сутки, гистограммой»): the 24-hour TRAFFIC of the tunnels. Pure (it only observes).
Lua twin: lua/ov_traffic.lua (shared cases tests/test_ov_traffic117.py).

Every tick of the daemon gives the CUMULATIVE byte counters of each of our tunnel devices (ovw*, ovo*: rx = what came from the VPN = the
download of the LAN, tx = the upload). The delta of EACH device since its previous reading goes to the one-minute bucket of the wall clock
(a13-149, audit A3: the sum of all devices was compared before - one unreadable file made the whole history of that device «new» traffic at
its next reading, one recreated device dropped the traffic of the others). A device seen for the first time, a counter that went
backwards (an interface recreated), a gap longer than MAX_DT seconds (a stalled / restarted daemon) and an unsynchronised wall clock
count nothing (the traffic is lost, never misplaced or invented). The minutes really measured (no traffic included) are counted in 'm'
(audit A4): the average speed is over them, a gap is no measured time. A clock set back: ov_tline.rebase (audit A5). 1440 buckets = 24 h are kept (RAM file every RAM_EVERY s and at a
new minute; flash at most every FLASH_EVERY s - the flash-wear rule of the summaries).

state = {'v': 1, 'b': [[idx, dl_bytes, ul_bytes], ...] (ascending idx = wall // 60), 'm': [[wall // 600, bits of its measured minutes], ...],
         'c': {device: [rx, tx, whole monotonic seconds]} | None,
         'last': whole monotonic seconds of the previous tick | None ('c', 'last': process only, never saved)}
API: new() clean(x) saved(tr) tick(tr, mono, wall, devs) -> bool (changed)  view(tr, wall)  read_devs()  observe(app, now)  status(app, st)"""
import math
import os

import ov_tline

BUCKET = 60
KEEP = 1440
MAX_DT = 120
RAM_EVERY = 60
FLASH_EVERY = 3600
FILE = 'traffic.json'
SCHEMA = 1
BINS = 144  # the histogram: 10-minute bars over 24 h
SPAN = KEEP // BINS  # minutes of one bar, also of one 'm' entry
MAX_BYTES = 2 ** 40  # one bucket can never hold more than a terabyte: a damaged number is dropped


def new():
    return {'v': SCHEMA, 'b': [], 'm': [], 'c': None, 'last': None}


def _int(v, lo, hi):
    return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def clean(x):
    """A saved state (RAM / flash JSON, also the Lua twin's) -> a valid state; damaged parts dropped. The counters are never trusted
    from a file (a reboot resets them): 'c' starts empty."""
    tr = new()
    if not isinstance(x, dict) or x.get('v') != SCHEMA:
        return tr
    out = []
    for r in x.get('b') if isinstance(x.get('b'), list) else []:
        if not (isinstance(r, list) and len(r) == 3 and _int(r[0], 0, 2 ** 31 - 1) and _int(r[1], 0, MAX_BYTES) and _int(r[2], 0, MAX_BYTES)):
            continue
        if out and r[0] <= out[-1][0]:
            continue
        out.append([r[0], r[1], r[2]])
    if out:
        out = [r for r in out if r[0] > out[-1][0] - KEEP]
    tr['b'] = out
    cov = []
    for r in x.get('m') if isinstance(x.get('m'), list) else []:
        if isinstance(r, list) and len(r) == 2 and _int(r[0], 0, 2 ** 31 - 1) and _int(r[1], 1, 2 ** SPAN - 1) and not (cov and r[0] <= cov[-1][0]):
            cov.append([r[0], r[1]])
    tr['m'] = [r for r in cov if r[0] >= cov[-1][0] - BINS]
    return tr


def saved(tr):
    return {'v': SCHEMA, 'b': tr['b'], 'm': tr['m']}


def _deltas(tr, m, devs):
    """The bytes since the previous reading of every device -> (dl, ul, any device comparable); the baselines move. A device not read now keeps its baseline for
    MAX_DT s: it comes back with its real delta, never with its whole history."""
    old, new_ = tr.get('c') or {}, {}
    dl = ul = 0
    seen = False
    for d in sorted(devs):
        rx, tx = devs[d]
        p = old.get(d)
        new_[d] = [rx, tx, m]
        if p is not None and 0 < m - p[2] <= MAX_DT and rx >= p[0] and tx >= p[1]:
            dl += rx - p[0]
            ul += tx - p[1]
            seen = True
    for d in old:
        if d not in new_ and 0 <= m - old[d][2] <= MAX_DT:
            new_[d] = old[d]
    tr['c'] = new_
    return dl, ul, seen


def _measured(tr, idx):
    """The minute `idx` was measured (counted once) -> True when it is a new one."""
    cov, k, bit = tr['m'], idx // SPAN, 1 << (idx % SPAN)
    if not cov or cov[-1][0] < k:
        cov.append([k, 0])
        while cov[0][0] < k - BINS:  # one group more than a day: the oldest one is partly inside the window (Codex r5 #10)
            cov.pop(0)
    if cov[-1][0] != k or cov[-1][1] & bit:
        return False
    cov[-1][1] |= bit
    return True


def _covered(cov, lo, hi):
    """how many minutes lo..hi were measured"""
    return sum(1 for k, bits in cov for i in range(SPAN) if bits >> i & 1 and lo <= k * SPAN + i <= hi)


def tick(tr, mono, wall, devs):
    """One sample: the cumulative counters {device: [rx, tx]} (whole numbers) of the tunnel devices. -> True when the state changed."""
    if not isinstance(mono, (int, float)) or isinstance(mono, bool) or not isinstance(devs, dict) \
            or not all(_int(v[0], 0, 2 ** 63) and _int(v[1], 0, 2 ** 63) for v in devs.values()):
        return False
    m = int(math.floor(mono))
    last, tr['last'] = tr.get('last'), m
    dl, ul, seen = _deltas(tr, m, devs)
    if not isinstance(wall, (int, float)) or isinstance(wall, bool) or wall <= 0:
        return False
    if not isinstance(last, int) or not 0 < m - last <= MAX_DT:
        return False  # the first sample / a gap: only the baselines move
    idx = int(wall // BUCKET)
    b = tr['b']
    changed = ov_tline.rebase(b, idx) > 0
    if ov_tline.rebase(tr['m'], idx // SPAN):
        changed = True
    if seen and _measured(tr, idx):  # Codex r5 #11: no device to compare = nothing was measured
        changed = True
    if dl == 0 and ul == 0:
        return changed
    if not b or b[-1][0] < idx:
        b.append([idx, 0, 0])
        while b and b[0][0] <= idx - KEEP:
            b.pop(0)
    bk = b[-1]  # a clock set back by one minute stays in the newest bucket (more: rebase)
    bk[1] = min(MAX_BYTES, bk[1] + dl)
    bk[2] = min(MAX_BYTES, bk[2] + ul)
    return True


def view(tr, wall):
    """The status field `traffic`: the totals of the last 24 h, the average / maximum minute speed (Mbit/s) and the histogram bins
    [download Mbit/s, upload Mbit/s] of 10 minutes each (average over the bin's minutes) - the 144 bins end at the current minute."""
    now = int(wall // BUCKET) if isinstance(wall, (int, float)) and not isinstance(wall, bool) and wall > 0 else None
    if now is None:
        return {'v': SCHEMA, 'now': None, 'dl': 0, 'ul': 0, 'minutes': 0, 'avg_dl': 0.0, 'avg_ul': 0.0, 'max_dl': 0.0, 'max_ul': 0.0, 'bins': []}
    rows = [r for r in tr['b'] if now - KEEP < r[0] <= now]
    dl = sum(r[1] for r in rows)
    ul = sum(r[2] for r in rows)
    cov = [r for r in tr['m'] if r[0] >= now // SPAN - BINS]
    if rows and (not cov or rows[0][0] // SPAN < cov[0][0]):
        minutes = max(1, min(KEEP, now - rows[0][0] + 1))  # minutes written before a13-149: their coverage is not known - the span as before
    else:
        minutes = _covered(cov, now - KEEP + 1, now)  # audit A4 / Codex r6 #16: the measured minutes of exactly these 24 h
    mb = lambda nbytes, secs: round(nbytes * 8.0 / 1e6 / secs, 2)  # noqa: E731
    bins = []
    per = KEEP // BINS
    by = {r[0]: r for r in rows}
    for i in range(BINS):
        lo = now - KEEP + 1 + i * per
        sd = su = 0
        for k in range(lo, lo + per):
            r = by.get(k)
            if r:
                sd += r[1]
                su += r[2]
        bins.append([mb(sd, per * BUCKET), mb(su, per * BUCKET)])
    return {'v': SCHEMA, 'now': now, 'dl': dl, 'ul': ul, 'minutes': minutes,
            'avg_dl': mb(dl, minutes * BUCKET) if minutes else 0.0, 'avg_ul': mb(ul, minutes * BUCKET) if minutes else 0.0,
            'max_dl': max([mb(r[1], BUCKET) for r in rows] or [0.0]), 'max_ul': max([mb(r[2], BUCKET) for r in rows] or [0.0]), 'bins': bins}


# --- the daemon side -----------------------------------------------------------------------------------------------------------
DEVS = ['ovw%d' % i for i in range(1, 9)] + ['ovo%d' % i for i in range(1, 9)] + ['ovo%d' % i for i in range(51, 59)]


def read_devs(root='/sys/class/net'):
    """{device: [rx, tx]} of the tunnel devices of the module (ovw1..8, ovo1..8, ovo51..58) - None when no device is there. Fixed names
    (no directory listing, no process per tick); the Lua twin reads the same ones."""
    out = {}
    for d in DEVS:
        try:
            with open(os.path.join(root, d, 'statistics', 'rx_bytes')) as f:
                a = int(f.read().strip())
            with open(os.path.join(root, d, 'statistics', 'tx_bytes')) as f:
                b = int(f.read().strip())
        except (OSError, ValueError):
            continue
        out[d] = [a, b]
    return out or None


def _read(app):
    import ov_exec
    x = ov_exec.read_json(app.r(FILE))
    if isinstance(x, dict):
        return clean(x)
    return clean(ov_exec.read_json(app.p(FILE)))


def observe(app, now):
    """One tick: the counters into the minute buckets; the RAM copy at most every RAM_EVERY s (and at a new minute), flash every FLASH_EVERY s."""
    import ov_exec
    tr = getattr(app, '_traffic', None)
    if tr is None:
        tr = app._traffic = _read(app)
        app._traffic_ram = app._traffic_fl = now
    w = app.ctx.wall() if app.clock_synced() else None
    c = read_devs(getattr(app, 'root', None) and os.path.join(app.root, 'sys-class-net') or '/sys/class/net')
    if c is None:
        return
    n0 = len(tr['b']) and tr['b'][-1][0]
    if not tick(tr, now, w, c):
        return
    roll = (len(tr['b']) and tr['b'][-1][0]) != n0
    if roll or not (0 <= now - app._traffic_ram < RAM_EVERY):
        app._traffic_ram = now
        ov_exec.write_json(app.r(FILE), saved(tr), sync=False)
    if not (0 <= now - app._traffic_fl < FLASH_EVERY):
        app._traffic_fl = now
        ov_exec.write_json(app.p(FILE), saved(tr), sync=True)


def status(app, st):
    try:
        w = app.ctx.wall()
        tr = getattr(app, '_traffic', None) or _read(app)
        st['traffic'] = view(tr, w if isinstance(w, (int, float)) else None)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        st['traffic'] = None
