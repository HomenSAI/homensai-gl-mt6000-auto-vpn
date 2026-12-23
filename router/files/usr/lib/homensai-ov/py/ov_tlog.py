# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-103 flash: the TRANSITION JOURNAL ON FLASH (pure functions, no I/O). Lua twin: lua/ov_tlog.lua (shared cases
tests/test_ov_flash103.py + tests/ov_driver_flash103.lua). Owner 29.11 00:45: «контроль записи переходов на флеш для гарантии после
обрыва». Audit and design: the internal design notes.

Before, every record of a transition lived in RAM (events.log, <ram>/transitions.json) and the flash copy of the statistics was written at
most every 10 minutes: a power cut erased the transition it interrupted and the last minutes of the statistics. Now one small flash file
<conf>/trans-log.json {v, open: {key: rec}, done: [rec ...]} is written (ov_exec.write_json, synced) exactly twice per transition:
- begin()  at the START (before the first destructive step of a mode transition; at the dead verdict of a carrier for a channel transition):
  open[key] = {k, b (boot id), u (uptime s), ut (uptime tenths), w (wall s, only with a synchronised clock), ids ...};
- finish() at the END: the open record moves to done with ds (tenths of a second), r (the result code) and the ids of the end;
- interrupted() at the BOOT (and lazily by the next writer): an open record of ANOTHER boot = the power (or a crash / a reboot) cut that
  transition - it moves to done with i=1, r=VPN-OWN-380 (OWN-TRANS-POWERCUT) and a = what the boot did with it:
     return-gl  the boot finished / reverted it by returning control to GL (mode enabling / restoring at the boot)
     continue   the boot rebuilt the own VPN from the flash state (mode on: the channel is walked again from the flash walk memory)
     none       the mode was off at the boot (GL works as before)
     unknown    the mode file could not be read (the module keeps its block, VPN-OWN-147)
     later      found by a later writer of the same boot (the boot itself did not run the module: mode off, no service)
The kinds: enable | return-gl | hold (the held block of a return) | switch (a channel transition of the golden rule, ov_trans) | server
(the owner's server change). Mode kinds are always written; switch / server records obey a wear cap (HOUR_CAP writes per hour, the
rest is skipped and counted: the RAM statistics still have them). done keeps the last KEEP records. Expected flash writes: 2 per
transition (+1 per boot that found an open record); a healthy day = 0, a real failure day (~1 transition) = 2-3, a stand stress day of
100 transitions = ~200 writes of ~6 KB (UBIFS on SPI-NAND levels the wear: negligible).
     new() clean(x) begin(lg, key, kind, boot, up, wall, ids) finish(lg, key, code, up, wall, ids, boot) drop(lg, key) stale(lg, boot)
     switch(lg, before, after, recs, boot, up, wall, code, may_begin) interrupted(lg, boot, action, code) capped(writes, now, kind)
     view(lg, boot, n) merge(rows, lg, boot)"""
import math

FILE = 'trans-log.json'  # <conf> (flash)
VERSION = 1
KEEP = 50  # done records kept
SHOW = 10  # done records in the status
KINDS = ('enable', 'return-gl', 'hold', 'switch', 'server')
MODE_KINDS = ('enable', 'return-gl', 'hold')  # never capped: the boot must always know them
ACTIONS = ('return-gl', 'continue', 'none', 'unknown', 'later')
HOUR_CAP = 40  # flash writes of switch / server records per hour (begin + finish); above it they are skipped (RAM statistics keep them)
IDS = ('ch', 'f', 'fs', 'fp', 't', 'ts', 'tp', 'tk', 'why')
INT_MAX = 2147483647  # Lua LNUM int32


def _id(v):
    """An id as stored (the ov_trans rule): at most 32 safe characters - ids of the module, kinds, reasons; never an address."""
    if not isinstance(v, str) or v == '':
        return None
    out = ''.join(ch if ('a' <= ch <= 'z' or 'A' <= ch <= 'Z' or '0' <= ch <= '9' or ch in '_.:-') else '_' for ch in v)
    return out[:32]


def _n(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= INT_MAX else None


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _boot(v):
    return v[:64] if isinstance(v, str) and v != '' else None


def _code(v):
    return v if isinstance(v, str) and len(v) <= 16 and v.startswith('VPN-OWN-') else None


def new():
    return {'v': VERSION, 'open': {}, 'done': []}


def _rec(x, done):
    """A stored record -> its clean copy or None (damaged)."""
    if not isinstance(x, dict) or x.get('k') not in KINDS or _boot(x.get('b')) is None or _n(x.get('u')) is None:
        return None
    r = {'k': x['k'], 'b': _boot(x['b']), 'u': x['u']}
    for key in ('ut', 'w', 'ds'):
        if _n(x.get(key)) is not None:
            r[key] = x[key]
    for key in IDS + (('key',) if done else ()):
        v = _id(x.get(key))
        if v is not None:
            r[key] = v
    if done:
        if _code(x.get('r')) is None:
            return None
        r['r'] = x['r']
        if x.get('i') == 1:
            r['i'] = 1
        if x.get('a') in ACTIONS:
            r['a'] = x['a']
    return r


def clean(x):
    """A read file (Python or Lua wrote it: an empty list / object may be {}) -> a valid bounded journal; damaged / foreign = empty."""
    lg = new()
    if not isinstance(x, dict) or x.get('v') != VERSION:
        return lg
    op = x.get('open') if isinstance(x.get('open'), dict) else {}
    for key in sorted(op):
        k = _id(key)
        r = _rec(op[key], False)
        if k is not None and r is not None:
            lg['open'][k] = r
    dn = x.get('done') if isinstance(x.get('done'), list) else []
    lg['done'] = [r for r in (_rec(z, True) for z in dn) if r is not None][-KEEP:]
    return lg


def _put_ids(r, ids):
    for key in IDS:
        v = _id((ids or {}).get(key))
        if v is not None:
            r[key] = v


def _wall(wall):
    return int(wall) if _num(wall) and 0 < wall <= INT_MAX else None


def begin(lg, key, kind, boot, up, wall, ids=None):
    """A transition starts: open[key] (in place). -> True (write the file) | False (nothing new: the same mode transition is already open
    in this boot - a repeated start keeps the first one - or a bad value). A switch / server record of the same key replaces the old one."""
    k = _id(key)
    if k is None or kind not in KINDS or _boot(boot) is None or not _num(up) or up < 0:
        return False
    cur = lg['open'].get(k)
    if cur is not None and cur['b'] == _boot(boot) and kind in MODE_KINDS:
        return False  # a mode transition started again in the same boot (a return called twice) keeps its first start
    r = {'k': kind, 'b': _boot(boot), 'u': min(int(math.floor(up)), INT_MAX), 'ut': min(int(math.floor(up * 10)), INT_MAX)}
    w = _wall(wall)
    if w is not None:
        r['w'] = w
    _put_ids(r, ids)
    lg['open'][k] = r
    return True


def _move(lg, key, r):
    lg['done'] = (lg['done'] + [r])[-KEEP:]
    lg['open'].pop(key, None)


def finish(lg, key, code, up, wall, ids=None, boot=None):
    """The transition ended with `code`: open[key] -> done with ds (tenths of a second since its start). -> the record or None (nothing
    open under key: nothing to write). boot = this boot's id: a record of another boot is never finished here (interrupted() owns it)."""
    k = _id(key)
    cur = lg['open'].get(k) if k is not None else None
    if cur is None or _code(code) is None or (boot is not None and cur['b'] != _boot(boot)):
        return None
    r = dict(cur, key=k, r=code)
    if _num(up) and up >= 0 and 'ut' in cur:
        r['ds'] = min(max(0, int(math.floor(up * 10)) - cur['ut']), INT_MAX)
    _put_ids(r, ids)
    _move(lg, k, r)
    return r


def drop(lg, key):
    """An open transition that ended without a record (ov_trans dropped it: the WAN went, a taint) -> True when one was open."""
    k = _id(key)
    if k is None or k not in lg['open']:
        return False
    lg['open'].pop(k)
    return True


def interrupted(lg, boot, action, code):
    """Every open record of ANOTHER boot -> done as interrupted (i=1, r=code, a=action). -> the records moved (oldest key first)."""
    b = _boot(boot)
    out = []
    for k in sorted(lg['open']):
        cur = lg['open'][k]
        if b is None or cur['b'] == b:
            continue
        r = dict(cur, key=k, r=code, i=1)
        if action in ACTIONS:
            r['a'] = action
        out.append(r)
    for r in out:
        _move(lg, r['key'], r)
    return out


def stale(lg, boot, kinds=('switch',)):
    """A new daemon in the same boot (a crash, a respawn): the channel transitions its predecessor had open died with its RAM stopwatch -
    they go (never shown as cut by a power loss at the next boot). -> the keys dropped."""
    b = _boot(boot)
    out = [k for k in sorted(lg['open']) if lg['open'][k]['b'] == b and lg['open'][k]['k'] in kinds]
    for k in out:
        lg['open'].pop(k)
    return out


def switch(lg, before, after, recs, boot, up, wall, code, may_begin=True):
    """The daemon's stopwatch (ov_trans) moved: before / after = {channel: {'t0', 'from', 'fs', 'fp'}} of its open transitions, recs = the
    records it finished. Every finished one -> finish('sw:<ch>') with the end ids (t, ts, tp, tk = the ov_trans kind); every new open one
    (or reopened: another t0) -> begin('sw:<ch>') at its own start t0 (wall moved back by up - t0) when may_begin; an open one gone without
    a record (the WAN went, a taint) -> drop. -> True when the journal changed (one write for all of them)."""
    changed = False
    ended = set()
    for rec in recs or []:
        ch = rec.get('channel') if isinstance(rec, dict) else None
        if not isinstance(ch, str):
            continue
        ended.add(ch)
        r = finish(lg, 'sw:' + ch, code, up, wall, {'t': rec.get('to'), 'ts': rec.get('to_server'), 'tp': rec.get('to_proto'),
                                                    'tk': rec.get('kind')}, boot)
        changed = changed or r is not None
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    for ch in sorted(after):
        o, b = after[ch], before.get(ch)
        if not isinstance(o, dict) or not _num(o.get('t0')):
            continue
        if b is None or b.get('t0') != o['t0'] or ch in ended:
            w = _wall(wall)
            if w is not None and _num(up) and up >= o['t0']:
                w = _wall(w - int(math.floor(up - o['t0'])))
            if may_begin and begin(lg, 'sw:' + ch, 'switch', boot, o['t0'], w, {'ch': ch, 'f': o.get('from'), 'fs': o.get('fs'),
                                                                                  'fp': o.get('fp')}):
                changed = True
    for ch in sorted(before):
        if ch not in after and ch not in ended and drop(lg, 'sw:' + ch):
            changed = True
    return changed


def capped(writes, now, kind):
    """A switch / server record would exceed HOUR_CAP flash writes within the last hour (writes = the times of this process's writes of
    such records) -> True (skip it). Mode kinds are never capped."""
    if kind in MODE_KINDS:
        return False
    return len([t for t in (writes or []) if _num(t) and 0 <= now - t < 3600]) >= HOUR_CAP


def view(lg, boot=None, n=SHOW):
    """-> the status: {'open': [records still open (an open record of another boot = interrupted, not yet taken by a boot: 'cut': 1)],
    'done': the last n records newest first, 'interrupted': the number of interrupted records kept}."""
    b = _boot(boot)
    op = []
    for k in sorted(lg['open']):
        r = dict(lg['open'][k], key=k)
        if b is not None and r['b'] != b:
            r['cut'] = 1
        op.append(r)
    dn = list(reversed(lg['done'][-n:])) if n > 0 else []
    return {'open': op, 'done': dn, 'interrupted': len([r for r in lg['done'] if r.get('i') == 1])}


def merge(rows, lg, boot=None, since=None):
    """The transition statistics of the page (ov_trans.rows) + the flash journal: rows['flash'] = view() (only when the journal holds a
    record); every interrupted channel
    transition (switch, i=1) becomes a 'power-cut' line of rows['recent'] (newest first by wall time, at most ov_trans.SHOW) and of
    rows['kinds'] (n, its ds unknown = 0). -> rows (in place). The 24-hour tiles (rows['day']) are not changed: the cut time is unknown."""
    if not isinstance(rows, dict):
        return rows
    if lg['open'] or lg['done']:  # nothing journaled yet: the status stays as before (no empty field)
        rows['flash'] = view(lg, boot)
    cut = [r for r in lg['done'] if r.get('i') == 1 and r['k'] == 'switch']
    if isinstance(since, int) and not isinstance(since, bool):  # a13-125: after the owner's «Сбросить» only the newer interrupted transitions
        cut = [r for r in cut if isinstance(r.get('w'), int) and r['w'] >= since]
    if not cut:
        return rows
    rec = rows.get('recent') if isinstance(rows.get('recent'), list) else []
    add = []
    for r in cut:
        x = {'k': 'power-cut', 'ds': 0}
        for a, b in (('ch', 'ch'), ('f', 'f'), ('fs', 'fs'), ('fp', 'fp')):
            if b in r:
                x[a] = r[b]
        if 'w' in r:
            x['w'] = r['w']
        if 'a' in r:
            x['a'] = r['a']
        add.append(x)
    show = len(rec) if len(rec) > 10 else 10
    both = rec + add
    order = sorted(range(len(both)), key=lambda i: (-(both[i].get('w') or 0), i))
    rows['recent'] = [both[i] for i in order][:show]
    kinds = rows.get('kinds') if isinstance(rows.get('kinds'), list) else []
    last = max([r.get('w') or 0 for r in cut])
    line = {'kind': 'power-cut', 'n': len(cut)}  # a13-149 (Codex r6 #20): how long it took is not known - no «0 s»
    if last > 0:
        line['last_wall'] = last
    rows['kinds'] = kinds + [line]
    rows['total'] = (rows.get('total') or 0) + len(cut)
    return rows
