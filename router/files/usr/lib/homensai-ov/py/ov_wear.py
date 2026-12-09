# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 wear (owner 30.11 ~18:00): the FLASH WEAR INDICATOR of the router (pure functions, no I/O). Lua twin:
lua/ov_wear.lua (shared cases tests/test_ov_wear111.py + tests/ov_driver_wear111.lua).

The router's flash is SPI-NAND under UBI; UBI counts the erases of every physical eraseblock (PEB) and levels the wear over all of them.
The stand (MT3000, 30.11): /sys/kernel/debug/ubi/ubi0/detailed_erase_block_info = one line per PEB (number, erase count, ...; 1938 PEBs,
mean 77.3, min 1, max 297), /sys/class/ubi/ubi0/{max_ec, total_eraseblocks, bad_peb_count, reserved_for_bad} (mean_ec is empty on this
kernel). The module reads them at most once per EVERY s (read only, cheap); the debugfs table gives the mean and the minimum, without it
only the sysfs maximum is known. The percent is an ESTIMATE against flash_rated_cycles (default 30 000 - conservative for SLC SPI-NAND;
the page says «оценка»): pct_max = the most worn block, pct_mean = the average one. Thresholds: WARN (70 %) VPN-OWN-536, CRIT (90 %)
VPN-OWN-537 - each said (and sent to Telegram) once, the said level kept in <conf>/flash-wear-said.json; a growing count of bad PEBs =
VPN-OWN-538 once per growth. Once a day the first reading {d, max_ec, mean_ec} goes into the next keyframe of the state journal (ov_glog,
no extra flash file) and the RAM cache keeps the last DAYS of them for «+N стираний за сутки».
     parse_detail(text) num(text) rated(v) view(detail, sysv, rated, ts) level(pct) notes(said, v) day_add(days, date, mx, mean)
     day_delta(days)"""
import math
import re

DEBUG = '/sys/kernel/debug/ubi/ubi0/detailed_erase_block_info'
SYS = '/sys/class/ubi/ubi0'
SYS_KEYS = ('max_ec', 'total_eraseblocks', 'bad_peb_count', 'reserved_for_bad')
RATED = (1000, 1000000, 30000)  # flash_rated_cycles: min, max, default
EVERY = 3600  # s: at most one reading per hour
WARN = 70
CRIT = 90
HOME = 50  # % of the most worn block from which the home page shows the chip
FILE = 'flash-wear.json'  # <ram>: the last reading + the daily records
SAID = 'flash-wear-said.json'  # <conf>: {lv, bad} - the level said and the bad PEBs known (written only when they change)
DAYS = 8
VIEW = ('max_ec', 'mean_ec', 'min_ec', 'n', 'bad', 'reserved', 'rated', 'pct_max', 'pct_mean', 'src', 'ts')
_INT = re.compile(r'-?[0-9]+\Z')


def round1(x):
    return math.floor(x * 10 + 0.5) / 10


def num(text):
    """A sysfs value -> int or None (empty: mean_ec on this kernel)."""
    s = (text or '').strip() if isinstance(text, str) else ''
    return int(s) if _INT.match(s) else None


def rated(v):
    lo, hi, de = RATED
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == int(v) and lo <= v <= hi else de


def parse_detail(text):
    """debugfs detailed_erase_block_info -> {'n', 'mean', 'min', 'max'} over the PEBs with a known erase count (a header, a bad block's
    negative or missing count are skipped) or None."""
    n, tot, mn, mx = 0, 0, None, None
    for line in (text or '').split('\n'):
        p = line.split()
        if len(p) < 2 or not p[0].isdigit() or not _INT.match(p[1]):
            continue
        ec = int(p[1])
        if ec < 0:
            continue
        n += 1
        tot += ec
        mn = ec if mn is None or ec < mn else mn
        mx = ec if mx is None or ec > mx else mx
    if n == 0:
        return None
    return {'n': n, 'mean': round1(tot / n), 'min': mn, 'max': mx}


def view(detail, sysv, rated_cycles, ts):
    """-> the status flash_wear: {max_ec, mean_ec, min_ec, n, bad, reserved, rated, pct_max, pct_mean, src: debugfs | sysfs | None, ts}."""
    sysv = sysv if isinstance(sysv, dict) else {}
    r = rated(rated_cycles)
    out = {'src': None, 'ts': ts, 'rated': r}
    mx = detail['max'] if isinstance(detail, dict) else sysv.get('max_ec')
    if not isinstance(mx, int) or isinstance(mx, bool) or mx < 0:
        return out
    mean = detail['mean'] if isinstance(detail, dict) else None
    out.update({'max_ec': mx, 'src': 'debugfs' if isinstance(detail, dict) else 'sysfs', 'pct_max': round1(mx * 100.0 / r)})
    if mean is not None:
        out['mean_ec'] = mean
        out['pct_mean'] = round1(mean * 100.0 / r)
    if isinstance(detail, dict):
        out['min_ec'] = detail['min']
        out['n'] = detail['n']
    elif isinstance(sysv.get('total_eraseblocks'), int):
        out['n'] = sysv['total_eraseblocks']
    for k, src in (('bad', 'bad_peb_count'), ('reserved', 'reserved_for_bad')):
        if isinstance(sysv.get(src), int):
            out[k] = sysv[src]
    return out


def level(pct):
    if not isinstance(pct, (int, float)) or isinstance(pct, bool):
        return 0
    return CRIT if pct >= CRIT else WARN if pct >= WARN else 0


def clean_said(said):
    s = said if isinstance(said, dict) else {}
    lv = s.get('lv') if s.get('lv') in (0, WARN, CRIT) else 0
    bad = s.get('bad') if isinstance(s.get('bad'), int) and not isinstance(s.get('bad'), bool) and s['bad'] >= 0 else None
    return {'lv': lv, 'bad': bad}


def notes(said, v):
    """-> ([[code key, fields] ...], the new said): a level above the one said (only the highest: WARN or CRIT), bad PEBs above the count
    known (the first reading only records it)."""
    s = clean_said(said)
    out = []
    if not isinstance(v, dict) or v.get('src') is None:
        return out, s
    lv = level(v.get('pct_max'))
    if lv > s['lv']:
        out.append(['OWN-FLASH-WEAR-CRITICAL' if lv == CRIT else 'OWN-FLASH-WEAR',
                    [['pct', v['pct_max']], ['pct_mean', v.get('pct_mean')], ['max_ec', v['max_ec']], ['rated', v['rated']],
                     ['reason', str(lv)]]])
    s['lv'] = lv
    b = v.get('bad')
    if isinstance(b, int) and not isinstance(b, bool):
        if s['bad'] is not None and b > s['bad']:
            out.append(['OWN-FLASH-BAD-BLOCKS', [['bad', b], ['was', s['bad']], ['reserved', v.get('reserved')], ['reason', 'grew']]])
        s['bad'] = b
    return out, s


def day_add(days, date, mx, mean):
    """The daily record: the first reading of a new UTC date -> (days, {'d', 'max_ec', 'mean_ec'}) else (days, None)."""
    ds = [(list(d) + [None])[:3] for d in days or [] if isinstance(d, list) and len(d) >= 2 and isinstance(d[0], str)]  # Lua: no null
    if not isinstance(date, str) or not isinstance(mx, int) or (ds and ds[-1][0] >= date):
        return ds, None
    ds = (ds + [[date, mx, mean]])[-DAYS:]
    rec = {'d': date, 'max_ec': mx}
    if mean is not None:
        rec['mean_ec'] = mean
    return ds, rec


def day_delta(days):
    """-> {'day_max': erases of the most worn block during the last whole day, 'day_mean', 'day'} from the last two daily records (or {})."""
    ds = [(list(d) + [None])[:3] for d in days or [] if isinstance(d, list) and len(d) >= 2]
    if len(ds) < 2:
        return {}
    a, b = ds[-2], ds[-1]
    out = {'day': a[0]}
    if isinstance(a[1], int) and isinstance(b[1], int):
        out['day_max'] = b[1] - a[1]
    if isinstance(a[2], (int, float)) and isinstance(b[2], (int, float)):
        out['day_mean'] = round1(b[2] - a[2])
    return out
