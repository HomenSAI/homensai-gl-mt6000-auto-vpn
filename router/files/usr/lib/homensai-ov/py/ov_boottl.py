# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-108 tg (owner 29.11 22:00 «Почему тут нет данных по времени включения инета? Это нужно сделать.»): the BOOT
TIMELINE of this boot and the LAST SIGN OF LIFE on flash (pure functions, no I/O). Lua twin: lua/ov_boottl.lua (shared cases
tests/test_ov_tg108.py + tests/ov_driver_tg108.lua).

<ram>/boottl.json {v, b (boot id), start (uptime s of the first daemon start of this boot), prev (the last alive stamp of the previous boot
read from flash at that start: {b, u, w, net}), tun (uptime s when the boot's pair plan committed: the «Own VPN» tunnels are up), net
(uptime s of the first verified probe through the pair's carrier: the LAN has internet through the VPN), ch {channel: {u, r (pair | lane),
t (tunnel), s (server id), p (wg | ovpn)}} (each channel's first answer in this boot)}. Written by the daemon only, a few times per boot
(new / tun / every first answer). Published in the core snapshot (core.json 'bt'): the page and Telegram read the core, never this file.

<conf>/alive.json {v, b, u, w, net} - the LAST SIGN OF LIFE on flash (the heartbeat and the journal live in RAM: a power cut erases them).
The daemon writes it while the mode is on and the clock is synchronised (w is the wall clock: without it the stamp says nothing about the
cut), at once at the first synchronised loop of a boot and then at most every ALIVE_EVERY s, and when the internet through the VPN comes
or goes (at most every ALIVE_MIN s). A cut therefore loses at most ALIVE_EVERY s of it: the message says «the cut came between w and
w + ALIVE_EVERY». Wear: <= 144 + a few small synced writes a day (about 1 MB a day on UBIFS, negligible for the SPI-NAND).
     new(boot, up, prev) clean(x, boot) alive(boot, up, wall, net) alive_clean(x) mark(bt, key, up) observe(bt, chans, now)
     alive_due(last, last_net, now, net)"""
import math

FILE = 'boottl.json'  # <ram>
ALIVE_FILE = 'alive.json'  # <conf> (flash)
VERSION = 1
ALIVE_EVERY = 600  # s between two alive stamps on flash
ALIVE_MIN = 60  # s: a change of the internet state is stamped at most this often
WINDOW = 600  # s: a daemon first started later than this after the power-on is no boot (an enable of a running router)
KEEP_CH = 16  # channels kept
INT_MAX = 2147483647  # Lua LNUM int32


def _boot(v):
    return v[:64] if isinstance(v, str) and v != '' else None


def _n(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= INT_MAX else None


def _sec(v):
    """an uptime / wall value -> whole seconds (floor) or None"""
    if not isinstance(v, (int, float)) or isinstance(v, bool) or v != v or v < 0 or v > INT_MAX:
        return None
    return int(math.floor(v))


def _id(v):
    if not isinstance(v, str) or v == '':
        return None
    out = ''.join(ch if ('a' <= ch <= 'z' or 'A' <= ch <= 'Z' or '0' <= ch <= '9' or ch in '_.:-') else '_' for ch in v)
    return out[:32]


def alive_clean(x):
    """A read alive stamp -> {b, u, w, net} or None (damaged / foreign / without a wall clock)."""
    if not isinstance(x, dict) or x.get('v') != VERSION or _boot(x.get('b')) is None or _n(x.get('u')) is None \
            or _n(x.get('w')) is None or x.get('net') not in (0, 1) or isinstance(x.get('net'), bool):
        return None
    return {'b': _boot(x['b']), 'u': x['u'], 'w': x['w'], 'net': x['net']}


def alive(boot, up, wall, net):
    """-> the stamp to write, or None (no boot id, no uptime, no synchronised wall clock)."""
    b, u, w = _boot(boot), _sec(up), _sec(wall)
    if b is None or u is None or w is None or w == 0:
        return None
    return {'v': VERSION, 'b': b, 'u': u, 'w': w, 'net': 1 if net else 0}


def alive_due(last, last_net, now, net):
    """The stamp is due: never written in this process, ALIVE_EVERY s since the last one, or the internet state changed (>= ALIVE_MIN s)."""
    if last is None or now < last:
        return True
    if now - last >= ALIVE_EVERY:
        return True
    return (1 if net else 0) != last_net and now - last >= ALIVE_MIN


def new(boot, up, prev):
    """The timeline of a boot whose first daemon starts now. prev = the read alive stamp (only one of ANOTHER boot is kept)."""
    bt = {'v': VERSION, 'b': _boot(boot) or 'unknown', 'start': _sec(up) or 0, 'ch': {}}
    p = alive_clean(prev)
    if p is not None and p['b'] != bt['b']:
        bt['prev'] = p
    return bt


def clean(x, boot):
    """A read timeline -> a valid copy for THIS boot, or None (another boot, damaged)."""
    b = _boot(boot)
    if not isinstance(x, dict) or x.get('v') != VERSION or b is None or x.get('b') != b or _n(x.get('start')) is None:
        return None
    bt = {'v': VERSION, 'b': b, 'start': x['start'], 'ch': {}}
    p = alive_clean(dict(x['prev'], v=VERSION) if isinstance(x.get('prev'), dict) else None)
    if p is not None and p['b'] != b:
        bt['prev'] = p
    for k in ('tun', 'net'):
        if _n(x.get(k)) is not None:
            bt[k] = x[k]
    ch = x.get('ch') if isinstance(x.get('ch'), dict) else {}
    for c in sorted(ch)[:KEEP_CH]:
        r, cid = ch[c], _id(c)
        if cid is None or not isinstance(r, dict) or _n(r.get('u')) is None or r.get('r') not in ('pair', 'lane'):
            continue
        y = {'u': r['u'], 'r': r['r']}
        for k in ('t', 's'):
            if _id(r.get(k)) is not None:
                y[k] = _id(r[k])
        if r.get('p') in ('wg', 'ovpn'):
            y['p'] = r['p']
        bt['ch'][cid] = y
    return bt


def mark(bt, key, up):
    """The first time of a milestone ('tun') in this boot -> True when set now (write the file)."""
    if key not in ('tun', 'net') or key in bt or _sec(up) is None:
        return False
    bt[key] = _sec(up)
    return True


def observe(bt, chans, now):
    """One tick: chans = [{id, role, carrier, server, proto, ok}] -> True when a channel answered for the first time in this boot (its
    record is kept) or the pair answered first (net)."""
    changed = False
    u = _sec(now)
    if u is None:
        return False
    for c in chans or []:
        if not isinstance(c, dict) or c.get('ok') is not True or c.get('role') not in ('pair', 'lane'):
            continue
        cid = _id(c.get('id'))
        if cid is None:
            continue
        if cid not in bt['ch'] and len(bt['ch']) < KEEP_CH:
            r = {'u': u, 'r': c['role']}
            if _id(c.get('carrier')) is not None:
                r['t'] = _id(c['carrier'])
            if _id(c.get('server')) is not None:
                r['s'] = _id(c['server'])
            if c.get('proto') in ('wg', 'ovpn'):
                r['p'] = c['proto']
            bt['ch'][cid] = r
            changed = True
        if c['role'] == 'pair' and 'net' not in bt:
            bt['net'] = u
            changed = True
    return changed
