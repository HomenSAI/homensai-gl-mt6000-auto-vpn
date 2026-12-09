# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 glog: the STATE JOURNAL of the golden rule (pure functions, no I/O). Lua twin: lua/ov_glog.lua (shared cases
tests/test_ov_glog111.py + tests/ov_driver_glog111.lua). Owner 30.11 ~16:20: «В журнал должны записываться все состояния всех серверов
постоянно ... дублируется на флешку и на флеш-память внутреннюю одновременно ... время до миллисекунд ... как база данных, но без СУБД ...
защита от разрушений». Design, flash-wear numbers and the stand measurements: the internal design notes.

Every state change is an event: every line the module says (the code first, ov_journal.line) is one record 'E' at once, and a full
snapshot 'S' of every channel, tunnel, server state and of the walk memory is one record whenever it changes (and every KEYFRAME s with
the probe quality). A reader rebuilds the state of every server at any millisecond: the last 'S' at or before T + the 'E' after it.

A record is ONE text line (readable with cat / grep on the stick):
    #LLLL <mono_ms> <wall_ms> <boot8> <pid>.<n> <T> <payload> CCCCCCCC\\n
LLLL = the length of the body (from <mono_ms> to the end of <payload>) in 4 hex digits; CCCCCCCC = CRC32 (IEEE, zlib) of the body in hex;
mono_ms = the uptime clock in ms (never jumps), wall_ms = the wall clock in ms (UTC; the snapshots say whether it was synchronised),
boot8 = the first 8 characters of the kernel's boot id, pid.n = the writing process and its own record number (monotonic), T = B (a
process / writer start), E (an event line), S (a snapshot: canonical JSON, enc()), N (a writer's note: torn tail, losses, saver).
Files: append-only segments gNNNNNNNN.glog (RAM <ram>/glog/, flash <conf>/glog/, stick <host>/glog/); a closed segment never changes,
old ones go whole (trim). Every process of the module appends one record with ONE write() (O_APPEND) to the newest RAM segment; the
writers copy complete lines to their medium (glog-writer: the internal flash, the token budget below; usb-writer: the stick).
A torn tail (a cut during a write) = a line without its newline, a wrong length or CRC: the reader skips it and counts it; a writer never
appends after it (a new segment at every start).
     crc32(s) hex32(n) record(mono, wall, boot, pid, n, t, payload) parse(line) scan(text) complete(text) seg_name(i) seg_ok(name)
     seg_num(name) next_seg(names) trim(segs, cap, keep_last) enc(x) state(core, ctl, hosts, with_q) state_key(st) state_due(last_key,
     last_t, key, now) bucket(now) flash_plan(b, now, pend, mode, last) flash_spent(b, nbytes) merge(lists) at(recs, t) setting(...)"""
import json
import re
import zlib

import ov_persist

VERSION = 1
DIR = 'glog'  # <ram>/glog, <conf>/glog, <stick host folder>/glog
SEG_RE = re.compile(r'g[0-9]{8}\.glog\Z')
RAM_SEG = 256 * 1024  # bytes of one RAM segment
RAM_MAX = 1024 * 1024  # bytes of all RAM segments (~8000 event records): a writer further behind loses the oldest (VPN-OWN-533)
FLASH_SEG = 256 * 1024
USB_SEG = 1024 * 1024
MAX_BODY = 12000  # characters of a body (a longer payload is cut; length field = 4 hex digits)
TYPES = ('B', 'E', 'S', 'N')
KEYFRAME = 300  # s: a full snapshot with the probe quality at least this often (a changed state is written at once)
POLL = 0.05  # s: the flash writer looks at the RAM journal this often
USB_POLL = 0.2  # s: the stick writer's slices between its 1-second steps
RATE = 1.0  # flash commits (write + fsync) per second on average ...
BURST = 30  # ... with this many in a row at once (a transition's burst of events goes without delay)
SAVER_BYTES = 4 * 1024 * 1024  # bytes per hour on the internal flash; above it one commit per SAVER_GAP s (VPN-OWN-532 why=saver)
SAVER_GAP = 10
HARD_BYTES = 8 * 1024 * 1024  # bytes per hour; above it nothing more goes to the internal flash this hour (VPN-OWN-532 why=cap)
WRITER_STALE = 30  # s without the flash writer's heartbeat = hung (restarted, VPN-OWN-535)
FLASH_MB = (1, 64, 16)  # glog_flash_mb: min, max, default
USB_MB = (16, 8192, 1024)  # glog_usb_mb
# owner 30.11 ~18:00: the internal flash copy is there to restore / understand the state after a crash or a power cut - SHORT: whole
# segments whose LAST record is older than glog_flash_hours go (glog_flash_hours_nostick while no stick copy is active: then it is the
# only persistent copy); the stick keeps glog_usb_days; the size caps stay as the upper bound. Wear depends on the bytes written, not on
# the retention.
FLASH_HOURS = (1, 48, 2)  # glog_flash_hours: min, max, default
NOSTICK_HOURS = (2, 72, 24)  # glog_flash_hours_nostick
USB_DAYS = (1, 90, 10)  # glog_usb_days (a12-111 stick week, owner 01.12: a week on the stick + reserve = 10 days)
TRIM_EVERY = 600  # s: the age trim looks this often (and at every new segment)
TAIL = 16 * 1024  # bytes read from a segment's end to find its last record (a record is at most MAX_BODY + 15)
FLASH_MODES = (0, 1, 2)  # glog_flash: 0 = no internal flash copy, 1 = each record at once within the budget (default), 2 = one commit per second
NOTE_CODES = frozenset('VPN-OWN-%03d' % n for n in range(530, 536))
INT_MAX = 2147483647
_HEX = re.compile(r'[0-9a-f]+\Z')


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def setting(v, rng):
    """A settings value -> an int within (min, max), else the default."""
    lo, hi, de = rng
    return int(v) if _num(v) and v == int(v) and lo <= v <= hi else de


def flash_mode(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v in FLASH_MODES else 1


def on(v):
    """glog: 1 on (the default), 0 off."""
    return 0 if v == 0 or v is False else 1


def crc32(s):
    if isinstance(s, str):
        s = s.encode('utf-8')
    return zlib.crc32(s) & 0xFFFFFFFF


def hex32(n):
    return '%08x' % (int(n) & 0xFFFFFFFF)


def _ms(v):
    return int(v) if _num(v) and v >= 0 else 0


def boot8(boot):
    b = re.sub(r'[^0-9a-f]', '', str(boot or '').lower())[:8]
    return b if b else '0'


def _payload(p):
    s = str(p if p is not None else '').replace('\r', ' ').replace('\n', ' ')
    return s


def record(mono, wall, boot, pid, n, t, payload):
    """-> one record line (str with its newline). mono / wall in ms (ints), t one of TYPES."""
    if t not in TYPES:
        raise ValueError(t)
    head = '%d %d %s %d.%d %s ' % (_ms(mono), _ms(wall), boot8(boot), _ms(pid), _ms(n), t)
    body = head + _payload(payload)
    b = body.encode('utf-8')
    if len(b) > MAX_BODY:
        b = b[:MAX_BODY]
        while b and (b[-1] & 0xC0) == 0x80:  # never half a UTF-8 character (the Lua twin cuts bytes the same way)
            b = b[:-1]
        if b and b[-1] >= 0xC0:
            b = b[:-1]
        body = b.decode('utf-8')
    return '#%04x %s %s\n' % (len(b), body, hex32(crc32(b)))


_REC = re.compile(r'#([0-9a-f]{4}) (.*) ([0-9a-f]{8})\Z', re.S)
_BODY = re.compile(r'([0-9]+) ([0-9]+) ([0-9a-f]{1,8}) ([0-9]+)\.([0-9]+) ([BESN]) (.*)\Z', re.S)


def parse(line):
    """A line (with or without its newline) -> {'mono', 'wall', 'boot', 'pid', 'n', 't', 'p'} or None (damaged: form, length, CRC)."""
    if isinstance(line, bytes):
        try:
            line = line.decode('utf-8')
        except UnicodeDecodeError:
            return None
    if not isinstance(line, str):
        return None
    if line.endswith('\n'):
        line = line[:-1]
    m = _REC.match(line)
    if not m:
        return None
    body = m.group(2)
    b = body.encode('utf-8')
    if int(m.group(1), 16) != len(b) or m.group(3) != hex32(crc32(b)):
        return None
    x = _BODY.match(body)
    if not x:
        return None
    return {'mono': int(x.group(1)), 'wall': int(x.group(2)), 'boot': x.group(3), 'pid': int(x.group(4)), 'n': int(x.group(5)),
            't': x.group(6), 'p': x.group(7)}


def complete(text):
    """-> the length of the complete lines at the start of text (a writer copies only them; the rest is still being written)."""
    i = text.rfind(b'\n' if isinstance(text, bytes) else '\n')
    return i + 1 if i >= 0 else 0


def scan(text):
    """A segment's bytes (or text) -> {'recs': [parsed ...], 'bad': damaged complete lines, 'torn': bytes of an unterminated tail, 'end':
    the byte length up to the end of the last valid record}. Bytes: a torn write may leave anything (never decoded with replacement)."""
    if isinstance(text, str):
        text = text.encode('utf-8')
    recs, bad, end, pos = [], 0, 0, 0
    n = complete(text)
    for line in text[:n].split(b'\n')[:-1] if n else []:
        r = parse(line)
        pos += len(line) + 1
        if r is None:
            bad += 1
        else:
            recs.append(r)
            end = pos
    return {'recs': recs, 'bad': bad, 'torn': len(text) - n, 'end': end}


def seg_name(i):
    return 'g%08d.glog' % (int(i) % 100000000)


def seg_ok(name):
    return isinstance(name, str) and SEG_RE.match(name) is not None


def seg_num(name):
    return int(name[1:9]) if seg_ok(name) else None


def next_seg(names):
    """-> the name of a new segment after every existing one."""
    nums = [seg_num(n) for n in names or [] if seg_ok(n)]
    return seg_name((max(nums) + 1) if nums else 1)


def trim(segs, cap, keep_last=True):
    """segs = [[name, size] ...] -> the names to remove (the oldest first) so that the rest holds at most cap bytes; the newest segment
    always stays (keep_last)."""
    fs = sorted([s for s in segs or [] if isinstance(s, list) and len(s) == 2 and seg_ok(s[0]) and _num(s[1])], key=lambda s: s[0])
    total = sum(int(s[1]) for s in fs)
    out = []
    for i, (name, size) in enumerate(fs):
        if total <= cap or (keep_last and i == len(fs) - 1):
            break
        out.append(name)
        total -= int(size)
    return out


def _encs(s):
    out = []
    for ch in s:
        o = ord(ch)
        if ch == '"':
            out.append('\\"')
        elif ch == '\\':
            out.append('\\\\')
        elif o < 0x20:
            out.append('\\u%04x' % o)
        else:
            out.append(ch)
    return '"' + ''.join(out) + '"'


def _encn(x):
    if x == int(x) and abs(x) < 2 ** 53:
        return '%d' % int(x)
    s = ('%.3f' % x).rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def enc(x):
    """Canonical JSON (the twins write the same bytes): sorted keys, no spaces, numbers as integers or with at most 3 decimals, None
    values of an object left out, an empty list or object = {} (the Lua twin cannot tell them apart)."""
    if x is None:
        return 'null'
    if x is True:
        return 'true'
    if x is False:
        return 'false'
    if _num(x):
        return _encn(x)
    if isinstance(x, str):
        return _encs(x)
    if isinstance(x, dict):
        ks = sorted(str(k) for k, v in x.items() if v is not None)
        if not ks:
            return '{}'
        d = {str(k): v for k, v in x.items()}
        return '{' + ','.join(_encs(k) + ':' + enc(d[k]) for k in ks) + '}'
    if isinstance(x, (list, tuple)):
        if not x:
            return '{}'
        return '[' + ','.join(enc(v) for v in x) + ']'
    return _encs(str(x))


def state(core, ctl, hosts, with_q=False):
    """The snapshot of the golden rule: the mode, the WAN, the bridge, every channel (id, role, carrier tunnel, its server), every tunnel
    (id, server, device, whether its last probe answered: ok 1 / 0), the open transitions, the clock state and the walk memory (ov_persist:
    every server's failures, strikes, blocks, cooling, the episode, the OpenVPN hosts). with_q (a keyframe): + the probe quality
    {tunnel: [rtt ms, loss %]}."""
    core = core if isinstance(core, dict) else {}
    ctl = ctl if isinstance(ctl, dict) else {}
    out = {'v': VERSION, 'mode': core.get('mode'), 'wan': ctl.get('wan'), 'sync': 1 if core.get('synced') is True else 0}
    br = ctl.get('bridge')
    if isinstance(br, dict) and isinstance(br.get('from'), str):
        out['br'] = br['from']
    ch = []
    for c in core.get('channels') or []:
        if isinstance(c, dict) and isinstance(c.get('id'), str):
            ch.append([c['id'], c.get('role') if isinstance(c.get('role'), str) else '', c.get('carrier') if isinstance(c.get('carrier'), str)
                       else '', c.get('server') if isinstance(c.get('server'), str) else ''])
    if ch:
        out['ch'] = ch
    stats = ctl.get('stats') if isinstance(ctl.get('stats'), dict) else {}
    tu = []
    for t in core.get('tunnels') or []:
        if isinstance(t, dict) and isinstance(t.get('id'), str):
            ring = (stats.get(t['id']) or {}).get('ring') if isinstance(stats.get(t['id']), dict) else None
            ok = (1 if ring[-1] == '1' else 0) if isinstance(ring, str) and ring else -1
            tu.append([t['id'], t.get('server') if isinstance(t.get('server'), str) else '', t.get('dev') if isinstance(t.get('dev'), str)
                       else '', ok])
    if tu:
        out['tu'] = tu
    tr = [x for x in core.get('trans') or [] if isinstance(x, str)]
    if tr:
        out['tr'] = tr
    walk = ov_persist.snapshot(ctl, hosts if isinstance(hosts, dict) else {})
    if walk['ctl']:
        out['w'] = walk['ctl']
    if walk['hosts']:
        out['h'] = walk['hosts']
    if with_q:
        q = {}
        cq = core.get('q') if isinstance(core.get('q'), dict) else {}
        for tid in sorted(k for k in cq if isinstance(k, str)):
            y = cq[tid] if isinstance(cq[tid], dict) else {}
            q[tid] = [y.get('rtt') if _num(y.get('rtt')) else -1, y.get('loss') if _num(y.get('loss')) else -1]
        if q:
            out['q'] = q
    return out


# nanohigh (Nano A-hunt H04): a snapshot payload never longer than this (the record's head is at most ~60 characters): record() would cut
# it in the middle of its JSON - a record with a valid length and CRC that at() could never read (silently: the state lost exactly on the
# big configurations)
SNAP_MAX = MAX_BODY - 96


def snap_text(st):
    """nanohigh (Nano A-hunt H04): the S record's payload (enc) that fits one record WHOLE: a too long snapshot drops the probe quality
    'q', then the OpenVPN host memory 'h', then the walk memory 'w' (in this order, until it fits) and says so with 'cut': 1 - the mode,
    the WAN, the bridge, the channels and the tunnels always stay readable."""
    s = enc(st)
    if not isinstance(st, dict) or len(s.encode('utf-8')) <= SNAP_MAX:
        return s
    c = dict(st, cut=1)
    for k in ('q', 'h', 'w'):
        c.pop(k, None)
        s = enc(c)
        if len(s.encode('utf-8')) <= SNAP_MAX:
            return s
    return s


def state_key(st):
    """The text a change is judged by (the probe quality is no state change: it goes with the keyframes)."""
    return enc({k: v for k, v in (st or {}).items() if k != 'q'})


def state_due(last_key, last_t, key, now):
    """-> 'change' (write the snapshot now) | 'key' (the keyframe is due) | None."""
    if last_key is None or key != last_key:
        return 'change'
    if last_t is None or not _num(now) or now - last_t >= KEYFRAME or now < last_t:
        return 'key'
    return None


def last_wall(tail):
    """The end of a segment (bytes / text) -> the wall ms of its last valid complete record (None: none / unknown time 0)."""
    if isinstance(tail, str):
        tail = tail.encode('utf-8')
    for line in reversed((tail or b'')[:complete(tail or b'')].split(b'\n')[:-1]):
        r = parse(line)
        if r is not None:
            return r['wall'] if r['wall'] > 0 else None
    return None


def first_wall(head):
    """The start of a segment -> the wall ms of its first record (None: damaged / unknown)."""
    if isinstance(head, str):
        head = head.encode('utf-8')
    n = (head or b'').find(b'\n')
    r = parse(head[:n]) if n >= 0 else None
    return r['wall'] if r is not None and r['wall'] > 0 else None


def age_old(last, now, keep):
    """A segment whose last record (wall ms) is older than keep ms at the wall time now (ms) -> True (it goes whole)."""
    return _num(last) and last > 0 and _num(now) and now - last > keep


def age_trim(lasts, now, keep):
    """lasts = [[name, last wall ms | None] ...] -> the names to remove: from the oldest while age_old; the first younger or unknown one
    stops the walk; the newest (the active) segment never goes."""
    fs = sorted([x for x in lasts or [] if isinstance(x, list) and len(x) == 2 and seg_ok(x[0])], key=lambda x: x[0])
    out = []
    for i, (name, last) in enumerate(fs):
        if i == len(fs) - 1 or not age_old(last, now, keep):
            break
        out.append(name)
    return out


def bucket(now):
    """The flash writer's wear budget: tokens (RATE per s, at most BURST) and the bytes of this hour."""
    return {'tok': float(BURST), 't': now, 'h0': now, 'hb': 0}


def flash_plan(b, now, pend, mode=1, last=None):
    """-> None (nothing pending) | 'commit' (write + fsync the pending records now) | 'wait' (they stay pending: no token, the saver gap or
    the once-a-second mode) | 'drop' (this hour's HARD_BYTES reached: the pending records are not written to the internal flash)."""
    if not _num(b.get('h0')) or now - b['h0'] >= 3600 or now < b['h0']:
        b['h0'], b['hb'] = now, 0
    if _num(b.get('t')) and now > b['t']:
        b['tok'] = min(float(BURST), b['tok'] + (now - b['t']) * RATE)
    b['t'] = now
    if not pend or pend <= 0:
        return None
    if b['hb'] + pend > HARD_BYTES:
        return 'drop'
    gap = SAVER_GAP if b['hb'] + pend > SAVER_BYTES else (1 if mode == 2 else 0)
    if last is not None and 0 <= now - last < gap:
        return 'wait'
    if b['tok'] < 1:
        return 'wait'
    return 'commit'


def flash_spent(b, nbytes):
    b['tok'] = b['tok'] - 1
    b['hb'] = b['hb'] + int(nbytes)
    return b


def saver(b):
    """-> 'cap' | 'saver' | None: the budget state of this hour."""
    if b['hb'] > HARD_BYTES:
        return 'cap'
    if b['hb'] > SAVER_BYTES:
        return 'saver'
    return None


def _key(r):
    return '%s %d %d.%d' % (r['boot'], r['mono'], r['pid'], r['n'])


def offsets(recs):
    """-> {boot8: wall - mono (ms)} from the snapshots taken with a synchronised clock (the first one of each boot)."""
    out = {}
    for r in recs:
        if r['t'] == 'S' and r['boot'] not in out and r['wall'] > 0 and '"sync":1' in r['p']:
            out[r['boot']] = r['wall'] - r['mono']
    return out


def merge(lists):
    """Copies of the journal (RAM, flash, stick; any order) -> one list without repeats (the key boot, mono, pid.n), the boots in the order
    of their time (the synchronised offset, else the first wall), inside a boot by mono (the append order kept for equal mono)."""
    seen, allr = set(), []
    for lst in lists or []:
        for r in lst or []:
            k = _key(r)
            if k in seen:
                continue
            seen.add(k)
            allr.append(r)
    off = offsets(allr)
    first = {}
    for i, r in enumerate(allr):
        b = r['boot']
        w = r['mono'] + off[b] if b in off else r['wall']
        if b not in first:
            first[b] = [w, i]  # [the earliest time of the boot, the index of its first record]
        elif w < first[b][0]:
            first[b][0] = w
    order = sorted(range(len(allr)), key=lambda i: (first[allr[i]['boot']][0], first[allr[i]['boot']][1], allr[i]['mono'], i))
    return [allr[i] for i in order]


def wall_of(r, off):
    return r['mono'] + off[r['boot']] if r['boot'] in off else r['wall']


def at(recs, t):
    """The state at the wall time t (ms) from merged records: {'state': the last snapshot at or before t (its JSON object) or None,
    's_wall': its time, 'events': [[wall ms, event line] ...] after it up to t, 'boot': its boot}."""
    off = offsets(recs)
    snap, sw, sb, ev = None, None, None, []
    for r in recs:
        w = wall_of(r, off)
        if w > t:
            continue
        if r['t'] == 'S':
            try:
                snap = json.loads(r['p'])
            except ValueError:
                continue
            sw, sb, ev = w, r['boot'], []
        elif r['t'] == 'E' and snap is not None and r['boot'] == sb:
            ev.append([w, r['p']])
        elif r['t'] == 'B' and r['boot'] != sb:
            snap, sw, sb, ev = None, None, r['boot'], []
    return {'state': snap, 's_wall': sw, 'events': ev, 'boot': sb}


def _read_dir(d):
    import os
    out = {'recs': [], 'bad': 0, 'torn': 0, 'segs': 0}
    for n in sorted(x for x in os.listdir(d) if seg_ok(x)):
        with open(os.path.join(d, n), 'rb') as f:
            s = scan(f.read())
        out['recs'] += s['recs']
        out['bad'] += s['bad']
        out['torn'] += s['torn']
        out['segs'] += 1
    return out


def _parse_t(s):
    import calendar
    import time as _t
    if re.match(r'[0-9]+\Z', s):
        return int(s)
    m = re.match(r'(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})(?:\.(\d{1,3}))?Z?\Z', s)
    if not m:
        raise ValueError(s)
    sec = calendar.timegm(_t.strptime(m.group(1) + ' ' + m.group(2), '%Y-%m-%d %H:%M:%S'))
    return sec * 1000 + int((m.group(3) or '0').ljust(3, '0'))


def main(argv):
    """PC reader: python ov_glog.py read <folder> [<folder> ...] [--at <ms | YYYY-MM-DDTHH:MM:SS.mmmZ>] -> JSON on stdout."""
    if len(argv) < 2 or argv[0] != 'read':
        print('usage: ov_glog.py read <folder> [<folder> ...] [--at <ms|ISO UTC>]')
        return 2
    t, dirs = None, []
    i = 1
    while i < len(argv):
        if argv[i] == '--at' and i + 1 < len(argv):
            t = _parse_t(argv[i + 1])
            i += 2
        else:
            dirs.append(argv[i])
            i += 1
    parts = [_read_dir(d) for d in dirs]
    recs = merge([p['recs'] for p in parts])
    out = {'records': len(recs), 'bad': sum(p['bad'] for p in parts), 'torn': sum(p['torn'] for p in parts),
           'segments': sum(p['segs'] for p in parts)}
    if t is not None:
        out['at'] = t
        out.update(at(recs, t))
    else:
        off = offsets(recs)
        out['last'] = [[wall_of(r, off), r['t'], r['p'][:200]] for r in recs[-20:]]
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    import sys
    sys.exit(main(sys.argv[1:]))
