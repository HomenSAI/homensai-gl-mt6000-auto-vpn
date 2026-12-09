# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-117 stats (owner 03.12: «ты знаешь, сколько трафика у нас идёт ... нарисовать на странице «Статистика» среднюю скорость
в мегабитах в минуту, максимальную и среднюю, трафик за сутки, гистограммой»): the 24-hour TRAFFIC of the tunnels. Pure (it only observes).
Lua twin: lua/ov_traffic.lua (shared cases tests/test_ov_traffic117.py).

Every tick of the daemon gives the CUMULATIVE byte counters of all our tunnel devices (ovw*, ovo*: rx = what came from the VPN = the
download of the LAN, tx = the upload). The delta since the previous tick goes to the one-minute bucket of the wall clock. A counter that went
backwards (an interface recreated), a gap longer than MAX_DT seconds (a stalled / restarted daemon) and an unsynchronised wall clock
count nothing (the traffic is lost, never misplaced or invented). 1440 buckets = 24 h are kept (RAM file every RAM_EVERY s and at a
new minute; flash at most every FLASH_EVERY s - the flash-wear rule of the summaries).

state = {'v': 1, 'b': [[idx, dl_bytes, ul_bytes], ...] (ascending idx = wall // 60), 'c': [rx, tx] counters of the previous tick | None,
         'last': whole monotonic seconds of the previous tick | None (process only, never saved)}
API: new() clean(x) saved(tr) tick(tr, mono, wall, rx, tx) -> bool (changed)  view(tr, wall)  read_counters()  observe(app, now)  status(app, st)"""
import math
import os

BUCKET = 60
KEEP = 1440
MAX_DT = 120
RAM_EVERY = 60
FLASH_EVERY = 3600
FILE = 'traffic.json'
SCHEMA = 1
BINS = 144  # the histogram: 10-minute bars over 24 h
MAX_BYTES = 2 ** 40  # one bucket can never hold more than a terabyte: a damaged number is dropped


def new():
    return {'v': SCHEMA, 'b': [], 'c': None, 'last': None}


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
    return tr


def saved(tr):
    return {'v': SCHEMA, 'b': tr['b']}


def tick(tr, mono, wall, rx, tx):
    """One sample: the cumulative counters rx / tx (whole numbers) of all tunnel devices. -> True when the state changed."""
    if not isinstance(mono, (int, float)) or isinstance(mono, bool) or not _int(rx, 0, 2 ** 63) or not _int(tx, 0, 2 ** 63):
        return False
    m = int(math.floor(mono))
    last, tr['last'] = tr.get('last'), m
    prev, tr['c'] = tr.get('c'), [rx, tx]
    if not isinstance(wall, (int, float)) or isinstance(wall, bool) or wall <= 0:
        return False
    if prev is None or not isinstance(last, int) or not 0 < m - last <= MAX_DT:
        return False  # the first sample / a gap: only the baseline moves
    if rx < prev[0] or tx < prev[1]:
        return False  # a counter went backwards (an interface was recreated): a new baseline, no traffic invented
    dl, ul = rx - prev[0], tx - prev[1]
    if dl == 0 and ul == 0:
        return False
    idx = int(wall // BUCKET)
    b = tr['b']
    if not b or b[-1][0] < idx:
        b.append([idx, 0, 0])
        while b and b[0][0] <= idx - KEEP:
            b.pop(0)
    bk = b[-1]  # a clock set back stays in the newest bucket (never rewrites the past)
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
    first = rows[0][0] if rows else now
    minutes = max(1, min(KEEP, now - first + 1)) if rows else 0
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


def read_counters(root='/sys/class/net'):
    """(rx, tx) summed over the tunnel devices of the module (ovw1..8, ovo1..8, ovo51..58) - None when no device is there. Fixed names
    (no directory listing, no process per tick); the Lua twin reads the same ones."""
    rx = tx = 0
    found = False
    for d in DEVS:
        try:
            with open(os.path.join(root, d, 'statistics', 'rx_bytes')) as f:
                a = int(f.read().strip())
            with open(os.path.join(root, d, 'statistics', 'tx_bytes')) as f:
                b = int(f.read().strip())
        except (OSError, ValueError):
            continue
        rx += a
        tx += b
        found = True
    return (rx, tx) if found else None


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
    c = read_counters(getattr(app, 'root', None) and os.path.join(app.root, 'sys-class-net') or '/sys/class/net')
    if c is None:
        return
    n0 = len(tr['b']) and tr['b'][-1][0]
    if not tick(tr, now, w, c[0], c[1]):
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
