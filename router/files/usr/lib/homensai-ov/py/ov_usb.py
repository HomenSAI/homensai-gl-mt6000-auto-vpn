# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-107 usb: LOGS ON A USB STICK (pure functions, no I/O). Lua twin: lua/ov_usb.lua (shared cases
tests/test_ov_usb107.py + tests/ov_driver_usb107.lua). Owner 29.11 11:45: «писать на флешку - хорошая идея, давай сделаем»: the logs,
journals and statistics may go to a USB stick plugged into the router, so the internal flash (UBIFS) is written less.

The setting usb_logs (settings.json, the page «Настройки», RPC set:usb_logs, 0..2):
  0 off (default)   never a stick: the behaviour as before (owner 29.11 13:58: no folder on any stick, no extra write, no warning
                    until the owner chooses the stick in the wizard «Надёжность» or in Settings)
  1 auto            a mounted, writable USB stick with >= MIN_FREE MB free is used; none = the behaviour as before (internal)
  2 stick only      like auto, but without a stick the extra history stays in RAM only and the statistics copy on the internal flash
                    keeps the 10-minute cadence (the flash saver; VPN-OWN-399 says the stick is missing)
The targets (state 'target'): 'usb' (the stick is used), 'internal' (as before: events in RAM, statistics on flash at once), 'ram' (stick
only without a stick). With 'usb' or 'ram' the statistics flash copy (transitions.json) goes back to its 10-minute cadence: the stick holds
every finished transition at once, and the transition journal on flash (trans-log.json, -103) still records begin + end of each one.

What goes to the stick (ALLOW, nothing else is ever written there): the events log mirror (events.log + 4 rotated, 8 MB each: >= 10 days of the journal, a12-111 stick week), the
transition statistics history (transitions-history.jsonl, >= HIST_KEEP records, + one rotated), copies of the transition journal
(trans-log.json), of the statistics summary (transitions.json) and a diagnostic copy of the controller state (diag-ctl.json, hourly).
What NEVER goes there: mode.json, the GL copies / journal, model / settings / secrets, the walk memory - the boot needs them before any
stick is mounted (GL's mountd mounts it later) and a stick can be pulled at any moment.
Layout: <mount>/HomenSAI/<router hostname>/<name> (vfat-safe names, ASCII). One flush per batch (fsync of each touched file, never per
line): at most every MIN_GAP s, normally every FLUSH_GAP s or at FLUSH_BYTES buffered; the buffer is bounded (BUF_MAX, oldest lines
dropped and counted). Any write error (EIO, EROFS, ENOENT, ENOSPC ...) = the stick is left at once (fallback, VPN-OWN-397 / 398), never a
crash; the next detection (a changed /proc/mounts, read every MOUNTS_EVERY s; every DETECT_EVERY s) may take it again. No hotplug
script: the package installs no entry point of the module (its isolation rule), and GL's mountd changes /proc/mounts anyway.
     mounts(text, roots) df_free(text) pick(cands, frees, min_mb) host_dir(name) safe_name(name) allowed(name) decide(setting, picked,
     why, prev) fail_kind(errname) rotation(name, keep) flush_due(nbytes, last, now, force) buf_add(buf, line) view(state, setting)
     hist_line(rec, wall) setting(v)"""
import json
import re

ROOTS = ('/tmp/mountd/', '/mnt/', '/media/', '/tmp/run/mountd/')  # GL 4.x mountd: /tmp/mountd/disk1_part1; OpenWrt block-mount: /mnt/sda1
FS_OK = ('vfat', 'exfat', 'ext2', 'ext3', 'ext4', 'ntfs', 'ntfs3', 'fuseblk')  # fuseblk = ntfs-3g / exfat-fuse
DEV = re.compile(r'/dev/sd[a-z]+[0-9]*\Z')  # a USB mass-storage device; never mtdblock / ubi / mmcblk (the MT6000's eMMC is internal)
TOP = 'HomenSAI'  # owner 29.11 14:05 (an old lower-case 'homensai' folder is renamed once: usb_base)
LEGACY_TOP = 'homensai'
MIN_FREE = 20  # MB: less = not used (VPN-OWN-398)
MIN_TAKE = 40  # MB: a stick not in use is taken only from here (matrix M-094: hysteresis 40 / 20)
LABELS = ('HSDATA', 'HSLOGS', 'HSKIT')  # our partition labels, preferred in this order (M-012)
HOLD_STEPS = (300, 1200)  # s: a held stick (write errors, I/O errors, slowness): 5 -> 20 min, never longer (M-011 / M-060; owner 01.12: was 5 -> 30 -> 120 min)
INTERNAL_GAP = 3600  # s: an internal error of the stick part is said at most once per hour (M-032)
ABSENT_REMIND = 6 * 3600  # s without a working stick while it is chosen -> one reminder (M-001)
REMIND_GAP = 86400  # s: at most one reminder a day
GOOD_AFTER = 600  # s of good batches after a take before the holds in a row start again from 5 min (M-011)
EVENTS = 'events.log'
EVENTS_SIZE = 8 * 1024 * 1024  # a12-111 stick week (owner 01.12): 5 x 8 MB keep >= 10 days of the journal (~0.5-2 MB a day)
EVENTS_KEEP = 5  # events.log + events.log.1 .. .4
HIST = 'transitions-history.jsonl'
HIST_SIZE = 512 * 1024  # ~2000 records of ~250 bytes: with the rotated file always >= HIST_KEEP records
HIST_KEEP = 1000
COPIES = ('trans-log.json', 'transitions.json', 'diag-ctl.json')
# a13-137 (owner 14.12): the stick statistics say which package version wrote them - version.json = the current one, versions.jsonl = every
# change (VPN-OWN-714 OWN-VERSION-CHANGED), so a day of the statistics is always read with its version
VERSION = 'version.json'
VERSIONS = 'versions.jsonl'
VERSIONS_SIZE = 64 * 1024  # ~1000 changes of ~60 bytes, + one rotated file
ALLOW = frozenset((EVENTS, HIST, HIST + '.1', VERSION, VERSIONS, VERSIONS + '.1') + COPIES
                  + tuple('%s.%d' % (EVENTS, i) for i in range(1, EVENTS_KEEP)))
_VER = re.compile(r'[A-Za-z0-9._+~-]{1,40}\Z')
_VER_IN = re.compile(r'"version"\s*:\s*"([A-Za-z0-9._+~-]{1,40})"')


def version_step(cur, ver, t):
    """a13-137 (owner 14.12): cur = the text of <stick>/version.json (None = none), ver = the installed package version, t = wall seconds.
    -> None (no readable version, or the stick already names it) | {prev, json (the new version.json), line (one versions.jsonl record)};
    prev None = the first record on this stick. Fixed formatting: the Lua twin writes the same bytes."""
    if not isinstance(ver, str) or not _VER.match(ver):
        return None
    m = _VER_IN.search(cur) if isinstance(cur, str) else None
    prev = m.group(1) if m else None
    if prev == ver:
        return None
    t = int(t)
    return {'prev': prev, 'json': '{"version": "%s", "since": %d}\n' % (ver, t),
            'line': '{"t": %d, "version": "%s", "prev": %s}\n' % (t, ver, 'null' if prev is None else '"%s"' % prev)}
PROBE = 'probe.tmp'  # the write test (removed at once)
FLUSH_GAP = 30  # s
FLUSH_BYTES = 32 * 1024
MIN_GAP = 5  # s: never two flushes closer (a forced one waits too)
BUF_MAX = 256 * 1024
DETECT_EVERY = 300  # s: the periodic look (rare: reading /proc/mounts + statvfs, no write unless the stick changed)
MOUNTS_EVERY = 15  # s: /proc/mounts (RAM, no write) is read this often; a changed set of sticks = a look at once (plugged / pulled)
COPY_EVERY = 60  # s: the copies of trans-log.json / transitions.json when they changed
DIAG_EVERY = 3600  # s: the diagnostic copy of the controller state
GONE = ('ENOENT', 'ENODEV', 'ENXIO', 'EIO', 'EROFS', 'ENOTDIR', 'EACCES', 'EPERM', 'ESTALE', 'EBADF')
FULL = ('ENOSPC', 'EDQUOT', 'EFBIG')
VALUES = (0, 1, 2)
KEPT = ('target', 'why', 'sub', 'free_mb', 'fs', 'code', 'lost', 'take', 'errs', 'disks', 'kit', 'kitgen', 'rec', 'unk')  # a12-110: + unk  # <ram>/usb.json (never the mount path; + 'hb', the writer's heartbeat)
KEEP_WHY = ('slow', 'held', 'write', 'hung')  # a13-157: the stick is left for a while only (5..20 min): the lines wait in the RAM buffer (BUF_MAX)
SPOOL_MAX = 1024 * 1024  # bytes of batches waiting in <ram>/usb-spool (over it a batch is dropped and counted)
REST_TRIES = 3  # a13-157: writes of one batch before it is given up
WRITER_STALE = 30  # s without a heartbeat of the writer = a hung stick (the daemon falls back, VPN-OWN-405 where=hung)
NOTE_CODES = frozenset(['VPN-OWN-%03d' % n for n in range(396, 410)] + ['VPN-OWN-436', 'VPN-OWN-437', 'VPN-OWN-461', 'VPN-OWN-462',
                                                                        'VPN-OWN-426', 'VPN-OWN-427', 'VPN-OWN-442', 'VPN-OWN-429',
                                                                        'VPN-OWN-492', 'VPN-OWN-493', 'VPN-OWN-494',
                                                                        'VPN-OWN-431', 'VPN-OWN-413', 'VPN-OWN-414']
                       + ['VPN-OWN-620', 'VPN-OWN-621', 'VPN-OWN-622', 'VPN-OWN-630', 'VPN-OWN-631']
                       + ['VPN-OWN-714'])  # a13-137 (owner 14.12): the version record on the stick  # a12-111 stick trust (ov_stick.NOTE_CODES); the codes the writer may hand to the daemon (a12-109: + the watchdog; 30.11 a12-110: + the stick check 431)
DEFAULT = 0  # owner 29.11 13:58: off until the owner chooses the stick (wizard «Надёжность» or Settings)


def setting(v):
    """A settings.json value -> 0 | 1 | 2 (anything else = the default 0)."""
    return v if isinstance(v, int) and not isinstance(v, bool) and v in VALUES else DEFAULT


def _unescape(s):
    """/proc/mounts escapes a space / tab / newline / backslash as \\040 \\011 \\012 \\134."""
    return re.sub(r'\\([0-7]{3})', lambda m: chr(int(m.group(1), 8)), s)


def mounts(text, roots=ROOTS):
    """/proc/mounts text -> [{'dev', 'dir', 'fs', 'ro'}] the USB stick candidates (one per device, the first mount point), sorted by dir.
    A candidate is a /dev/sdXN device, a known file system, a mount point under one of `roots`."""
    out, seen = [], set()
    for line in (text or '').split('\n'):
        p = line.split()
        if len(p) < 4:
            continue
        dev, d, fs, opts = p[0], _unescape(p[1]), p[2], p[3].split(',')
        if not DEV.match(dev) or fs not in FS_OK or dev in seen:
            continue
        if not any(d.startswith(r) and len(d) > len(r) for r in roots or ()):
            continue
        if '..' in d.split('/'):
            continue
        seen.add(dev)
        out.append({'dev': dev, 'dir': d, 'fs': fs, 'ro': 'ro' in opts})
    return sorted(out, key=lambda c: c['dir'])


def signature(cands):
    """mounts() -> one text of the stick candidates (a change = a stick plugged in / pulled out / remounted)."""
    return '|'.join('%s %s %s' % (c['dev'], c['dir'], 'ro' if c.get('ro') else 'rw') for c in cands or [])


def df_free(text):
    """`df -k <dir>` output -> the free MB (int) or None (the Lua twin without nixio; the last line: fs blocks used avail use% mount)."""
    lines = [x for x in (text or '').split('\n') if x.strip()]
    if len(lines) < 2:
        return None
    p = lines[-1].split()
    for i in range(len(p) - 1, -1, -1):  # the column before «NN%»
        if p[i].endswith('%') and i >= 1 and p[i - 1].isdigit():
            return int(p[i - 1]) // 1024
    return None


def pick(cands, frees, min_mb=None, cur=None, marked=(), labels=None):
    """cands = mounts(), frees = {dir: free MB or None} -> (the chosen candidate with 'free', None) | (None, why): why = 'none' (no stick),
    'ro' (only read-only ones), 'small' (too little free), 'unknown' (the free space could not be read), 'many' (several sticks, none ours).
    Matrix M-094 (hysteresis): a new stick needs >= min_mb (MIN_TAKE) free, the stick in use (cur = its dir) stays down to MIN_FREE.
    M-012 (sticky, never «the most free space»): the stick in use stays while it fits; else a stick that is ours (marked = dirs that
    already hold our folder, labels = {dev: label} with HSDATA / HSLOGS / HSKIT) is preferred; else a single candidate; several
    unmarked sticks = none (the owner's media stick never gets our folder by chance)."""
    take = MIN_TAKE if min_mb is None else min_mb
    if not cands:
        return None, 'none'
    rw = [c for c in cands if not c.get('ro')]
    if not rw:
        return None, 'ro'
    known = [c for c in rw if isinstance((frees or {}).get(c['dir']), int) and not isinstance(frees[c['dir']], bool)]
    if not known:
        return None, 'unknown'
    ok = [c for c in known if frees[c['dir']] >= (MIN_FREE if c['dir'] == cur else take)]
    if not ok:
        return None, 'small'
    labels = labels if isinstance(labels, dict) else {}
    keep = [c for c in ok if c['dir'] == cur]
    if keep:
        best = keep[0]
    else:
        ours = [c for c in ok if c['dir'] in (marked or ()) or labels.get(c['dev']) in LABELS]
        if ours:
            best = sorted(ours, key=lambda c: (LABELS.index(labels[c['dev']]) if labels.get(c['dev']) in LABELS else len(LABELS), c['dir']))[0]
        elif len(ok) == 1:
            best = ok[0]
        else:
            return None, 'many'
    return dict(best, free=frees[best['dir']]), None


def host_dir(name):
    """The router's hostname -> a vfat-safe directory name (A-Z a-z 0-9 _ -, at most 32; empty = 'router')."""
    s = ''.join(ch if ('a' <= ch <= 'z' or 'A' <= ch <= 'Z' or '0' <= ch <= '9' or ch in '_-') else '_'
                for ch in (name.strip() if isinstance(name, str) else ''))[:32]
    return s if s.strip('_') else 'router'


def safe_name(name):
    """A file name is safe on vfat / exfat / ntfs: ASCII letters, digits, '.', '_', '-'; not empty, no leading / trailing dot."""
    return isinstance(name, str) and 0 < len(name) <= 64 and re.match(r'[A-Za-z0-9_][A-Za-z0-9_.-]*\Z', name) is not None \
        and not name.endswith('.')


def allowed(name):
    """Only these names are ever written to the stick (never mode / GL / model / settings / secrets / the walk memory); a12-108: + the
    hourly 1-second state files state-YYYYMMDD-HH.jsonl of -108 a (the recorder of -108 e writes days/<day>/state-1s/<HH>.jsonl:
    rec_ok / day_ok)."""
    return (name in ALLOW or name in KIT_ALLOW or (isinstance(name, str) and STATE_RE.match(name) is not None)) and safe_name(name)


# why -> the code said once per change of why: small (VPN-OWN-398), write (397: the write test refused), ro (401: mounted read-only),
# fs / unmounted (400: not usable / not mounted), slow (405); held (left for I/O errors / resets / slowness: already said) = none
WHY_CODE = {'small': 'OWN-USB-FULL', 'write': 'OWN-USB-LOST', 'ro': 'OWN-USB-READONLY', 'fs': 'OWN-USB-UNSUPPORTED',
            'unmounted': 'OWN-USB-UNSUPPORTED', 'slow': 'OWN-USB-SLOW', 'unsafe': 'OWN-USB-UNSUPPORTED', 'many': 'OWN-USB-UNSUPPORTED',
            'tool': 'OWN-USB-UNSUPPORTED'}


def decide(sett, picked, why, prev):
    """-> {'target', 'say' (a code key or None), 'why'}. prev = the last state ({'target', 'dir', 'why'} or None).
    usb when a stick was picked (VPN-OWN-396 when it is new); else internal (setting 0 / 1) or ram (setting 2): the stick that was used is
    gone or a stick refusing the write test (why 'write') = VPN-OWN-397, too little space = VPN-OWN-398 (once per why), setting 2 without a stick = VPN-OWN-399 (once)."""
    prev = prev if isinstance(prev, dict) else {}
    s = setting(sett)
    if s == 0:
        return {'target': 'internal', 'say': None, 'why': 'off'}
    if picked is not None:
        new = prev.get('target') != 'usb' or prev.get('dir') != picked.get('dir')
        return {'target': 'usb', 'say': 'OWN-USB-USED' if new else None, 'why': None}
    target = 'ram' if s == 2 else 'internal'
    if prev.get('target') == 'usb':
        say = WHY_CODE.get(why, 'OWN-USB-LOST') if why != 'held' else None
    elif why in WHY_CODE and why != prev.get('why'):
        say = WHY_CODE[why]
    elif s == 2 and prev.get('target') != 'ram' and why in ('none', 'unknown', None):
        say = 'OWN-USB-MISSING'
    else:
        say = None
    return {'target': target, 'say': say, 'why': why}


ERRNO = {1: 'EPERM', 2: 'ENOENT', 5: 'EIO', 6: 'ENXIO', 9: 'EBADF', 13: 'EACCES', 19: 'ENODEV', 20: 'ENOTDIR', 27: 'EFBIG',
         28: 'ENOSPC', 30: 'EROFS', 116: 'ESTALE', 122: 'EDQUOT'}  # Linux numbers (the Lua twin gets only the number / the message)


def err_name(num, msg=None):
    """An errno number (or, without one, the message) -> its name; unknown = 'EIO' (the stick is left either way)."""
    if isinstance(num, int) and num in ERRNO:
        return ERRNO[num]
    m = msg if isinstance(msg, str) else ''
    for words, name in (('No space', 'ENOSPC'), ('Read-only', 'EROFS'), ('No such file', 'ENOENT'), ('Permission', 'EACCES'),
                        ('No such device', 'ENODEV'), ('Quota', 'EDQUOT'), ('too large', 'EFBIG')):
        if words in m:
            return name
    return 'EIO'


def fail_kind(errname):
    """An OSError's errno name -> 'full' (ENOSPC / EDQUOT / EFBIG) | 'gone' (everything else: the stick is left at once)."""
    return 'full' if errname in FULL else 'gone'


def rotation(name, keep):
    """-> {'remove': the oldest name, 'renames': [[from, to] ...]} for a log kept as name, name.1 .. name.(keep-1)."""
    if not isinstance(keep, int) or keep < 2:
        return {'remove': name, 'renames': []}
    ren = []
    for i in range(keep - 1, 1, -1):
        ren.append(['%s.%d' % (name, i - 1), '%s.%d' % (name, i)])
    ren.append([name, name + '.1'])
    return {'remove': '%s.%d' % (name, keep - 1), 'renames': ren}


def flush_due(nbytes, last, now, force=False):
    """A flush of the buffered bytes is due now (last = the time of the last flush in this process, None = none yet)."""
    if not nbytes or nbytes <= 0:
        return False
    if last is not None and 0 <= now - last < MIN_GAP:
        return False
    return force or nbytes >= FLUSH_BYTES or last is None or now - last >= FLUSH_GAP or now < last


def buf_add(buf, line):
    """buf = {'lines': [...], 'n': bytes, 'lost': dropped lines}; line = a text ending with a newline. The oldest lines go beyond BUF_MAX."""
    if not isinstance(line, str) or line == '':
        return buf
    buf['lines'].append(line)
    buf['n'] += len(line.encode('utf-8'))
    while buf['n'] > BUF_MAX and len(buf['lines']) > 1:
        x = buf['lines'].pop(0)
        buf['n'] -= len(x.encode('utf-8'))
        buf['lost'] += 1
    return buf


def new_buf():
    return {'lines': [], 'n': 0, 'lost': 0}


def hist_line(rec, wall):
    """A finished transition (ov_trans record) -> one JSON line of the stick's history (the wall time when synchronised, else 0)."""
    def ids(v):  # the ov_tlog id rule (64 characters): never a character that needs a JSON escape
        return ''.join(ch if ('a' <= ch <= 'z' or 'A' <= ch <= 'Z' or '0' <= ch <= '9' or ch in '_.:-') else '_' for ch in v)[:64]
    r = {}
    for k, v in (rec if isinstance(rec, dict) else {}).items():
        if isinstance(k, str) and k != 'w' and (isinstance(v, str) or (isinstance(v, int) and not isinstance(v, bool))):
            r[ids(k)] = ids(v) if isinstance(v, str) else v
    r['w'] = int(wall // 1) if isinstance(wall, (int, float)) and not isinstance(wall, bool) and wall > 0 else 0
    return json.dumps(r, sort_keys=True, separators=(',', ':')) + '\n'


def view(state, sett):
    """The status 'logs': {'setting', 'target', 'free_mb', 'dir' (relative on the stick), 'fs', 'why', 'code', 'lost'}."""
    st = state if isinstance(state, dict) else {}
    out = {'setting': setting(sett), 'target': st.get('target') if st.get('target') in ('usb', 'internal', 'ram') else 'internal'}
    for k in ('free_mb', 'sub', 'fs', 'why', 'code', 'lost', 'errs'):
        v = st.get(k)
        if isinstance(v, (str, int)) and not isinstance(v, bool):
            out['dir' if k == 'sub' else k] = v
    if isinstance(st.get('disks'), list):  # a12-108: the USB disks for «Подготовить флешку»
        out['disks'] = [d for d in st['disks'] if isinstance(d, dict)]
    if isinstance(st.get('kit'), str):  # a12-108: the HSKIT partition (the kit; -108 c)
        out['kit'] = st['kit']
    if isinstance(st.get('kitgen'), int) and not isinstance(st.get('kitgen'), bool):  # a12-108: the kit generation on the stick
        out['kitgen'] = st['kitgen']
    unk = st.get('unk')  # 30.11 (a12-110): the unknown stick waiting for the owner's choice (never a whole serial)
    if isinstance(unk, dict) and isinstance(unk.get('token'), str) and isinstance(unk.get('new'), dict):
        out['unk'] = unk_view(unk)
    rec = st.get('rec')  # a12-108 (e): the 1-second recording {mb, since} (the page: «Запись состояния: идёт (N МБ, с HH:MM)»)
    if isinstance(rec, dict) and all(isinstance(rec.get(k), int) and not isinstance(rec.get(k), bool) for k in ('mb', 'since')):
        out['rec'] = {'mb': rec['mb'], 'since': rec['since']}
    if out['target'] == 'usb':  # a12-109: the watchdog (seen / pwr / fixed)
        out.update(watch_view(st))
    if out['target'] != 'usb':
        out.pop('rec', None)
        out.pop('free_mb', None)
        out.pop('dir', None)
        out.pop('fs', None)
    return out


# a12-107 usb, the real failure modes (owner 29.11 13:05; sources: the internal design notes) -------------------------
# a13-158 (owner 27.12 «он должен обязательно писать всю стату постоянно»; the stand: a stick with stalls of 4..15 s was left for 20 min after every
# take, 95 % of the 1-second states were lost): slowness costs the VPN nothing (a separate process writes), so a stick is left only near WRITER_STALE
PROBE_SLOW = 10.0  # s: a write test slower than this twice = not used now (VPN-OWN-405)
FLUSH_SLOW = 25.0  # s: 2 of the last 3 batches slower than this = the stick is left
STATE_PART = 256 * 1024  # bytes of 1-second states in one batch
STATE_KEEP = 1500  # 1-second states waiting in RAM: longer than the longest hold (BAD_HOLD)
BAD_HOLD = 1200  # s: a stick left for I/O errors, USB resets or slowness is not taken again (unless it is plugged in again) - the longest hold (HOLD_STEPS[-1], owner 01.12)
KMSG_GAP = 3600  # s: one kernel-log finding of a kind is said at most once per this
SDDEV = re.compile(r'\bsd[a-z]+[0-9]*\b')  # a USB disk in a kernel line (these routers have no SATA: the internal storage is mtd / ubi / mmc)
# kernel-log kinds: (kind, needles (lower case), needs a USB disk name in the line)
KMSG = (('power', ('over-current', 'device descriptor read', 'unable to enumerate usb device', 'device not accepting address',
                   'cannot enable. maybe the usb cable is bad'), False),
        ('ioerr', ('buffer i/o error on dev', 'i/o error, dev', 'critical medium error', 'medium error', 'unrecovered read error'), True),
        ('fserr', ('remounting filesystem read-only', 'filesystem has been set read-only', 'ext4-fs error', 'fat-fs (sd',
                   'exfat-fs (sd'), True),
        ('dirty', ('volume was not properly unmounted', 'mounting fs with errors', 'mounting unchecked fs', 'dirty bit is set',
                   'was not properly unmounted'), True))
KMSG_CODE = {'power': 'OWN-USB-POWER', 'ioerr': 'OWN-USB-IO', 'fserr': 'OWN-USB-FSERR', 'dirty': 'OWN-USB-FSERR'}
LEAVE = ('ioerr',)  # leaves the stick at once (BAD_HOLD); fserr / power make the next look check it (critic L-3: a modem reset never leaves it)


def kmsg_kind(line):
    """One kernel line -> its kind (power | ioerr | fserr | dirty) or None. The first matching kind wins (in KMSG order)."""
    if not isinstance(line, str) or line == '':
        return None
    low = line.lower()
    for kind, needles, disk in KMSG:
        if any(n in low for n in needles) and (not disk or SDDEV.search(line) is not None):
            if kind == 'fserr' and ('fat-fs (sd' in low or 'exfat-fs (sd' in low) and 'error' not in low and 'read-only' not in low:
                continue  # an ordinary FAT / exFAT note (not an error)
            return kind
    return None


def parts(text):
    """/proc/partitions -> the USB disk names (sda, sda1 ...) in the file's order."""
    out = []
    for line in (text or '').split('\n'):
        p = line.split()
        if len(p) == 4 and p[0].isdigit() and re.match(r'sd[a-z]+[0-9]*\Z', p[3]):
            out.append(p[3])
    return out


def _mounted(text):
    out = set()
    for line in (text or '').split('\n'):
        p = line.split()
        if len(p) >= 3 and re.match(r'/dev/sd[a-z]+[0-9]*\Z', p[0]):
            out.add(p[0][5:])
    return out


def unmounted(names, text):
    """USB disks the router did not mount: every partition not in /proc/mounts; a whole disk only when it has no partition (a stick
    formatted without a partition table). -> sorted names."""
    names = [n for n in names or [] if isinstance(n, str)]
    m = _mounted(text)
    out = []
    for n in names:
        whole = re.match(r'sd[a-z]+\Z', n) is not None
        if whole and any(x != n and x.startswith(n) for x in names):
            continue
        if n not in m:
            out.append(n)
    return sorted(out)


def foreign(text):
    """Mounts of a USB disk with a file system the module does not write to (hfsplus, btrfs, iso9660, squashfs ...) -> [{dev, fs}]."""
    out = []
    for line in (text or '').split('\n'):
        p = line.split()
        if len(p) >= 3 and re.match(r'/dev/sd[a-z]+[0-9]*\Z', p[0]) and p[2] not in FS_OK:
            out.append({'dev': p[0], 'fs': p[2]})
    return sorted(out, key=lambda x: x['dev'])


def ident(c, total):
    """The identity of a used stick (another stick in the same port = another identity): dev, file system, size MB."""
    return '%s %s %s' % (c.get('dev'), c.get('fs'), total if isinstance(total, int) and not isinstance(total, bool) else '?')


def df_total(text):
    """`df -k <dir>` -> the size MB (int) or None."""
    lines = [x for x in (text or '').split('\n') if x.strip()]
    if len(lines) < 2:
        return None
    p = lines[-1].split()
    for i in range(len(p) - 1, -1, -1):
        if p[i].endswith('%') and i >= 3 and p[i - 3].isdigit():
            return int(p[i - 3]) // 1024
    return None


# a12-107 usb, critic CRITIC-107-OPUS C-1 (a link on the stick) and H-1 (the writer process) -----------------------------------------------
class Unsafe(Exception):
    """A node on the stick that is not what the writer expects (a link, a device, another file system, a second hard link)."""


def path_ok(p):
    """A mount path / sub path the writer uses: absolute, plain characters only (no quote, space, newline), no '..' / '//'."""
    return isinstance(p, str) and 1 < len(p) <= 200 and re.match(r'/[A-Za-z0-9_./-]+\Z', p) is not None \
        and '..' not in p.split('/') and '//' not in p and not p.endswith('/')


def check_node(st, dev, want):
    """st = lstat {type, dev, nlink} or None -> 'absent' | 'link' | 'type' | 'dev' | 'nlink' | 'ok' (want 'dir' | 'reg')."""
    if st is None:
        return 'absent'
    if st.get('type') == 'lnk':
        return 'link'
    if st.get('type') != want:
        return 'type'
    if dev is None or st.get('dev') != dev:
        return 'dev'
    if want == 'reg' and st.get('nlink') != 1:
        return 'nlink'
    return 'ok'


def stat_line(text):
    """`stat -c '%F|%d|%h|%s' <path>` (the Lua twin without nixio) -> {type, dev, nlink, size} or None."""
    p = (text or '').strip().split('|')
    if len(p) != 4 or not all(x.strip().isdigit() for x in p[1:]):
        return None
    f = p[0].strip()
    t = 'dir' if f == 'directory' else 'reg' if f.startswith('regular') else 'lnk' if f == 'symbolic link' else 'other'
    return {'type': t, 'dev': int(p[1]), 'nlink': int(p[2]), 'size': int(p[3])}


def batch_name(now, seq):
    """A spool / note file name that sorts in time order."""
    ms = int(now * 1000) if isinstance(now, (int, float)) and not isinstance(now, bool) and now >= 0 else 0
    return '%013d-%06d.json' % (ms % 10 ** 13, seq % 10 ** 6)


def batch_ok(name):
    return isinstance(name, str) and re.match(r'[0-9]{13}-[0-9]{6}\.json\Z', name) is not None


# a12-107 usb, the failure matrix (USB-FAILURE-MATRIX-107) ----------------------------------------------------------------------------------
def labels(text):
    """`block info` (fstools) -> {'/dev/sda1': 'HSLOGS', ...} (only plain labels)."""
    out = {}
    for line in (text or '').split('\n'):
        m = re.match(r'(/dev/sd[a-z]+[0-9]*):.*\bLABEL="([A-Za-z0-9_.-]{1,32})"', line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def hold_for(n):
    """The n-th hold of a stick in a row (n >= 1) -> its seconds (HOLD_STEPS, the last one repeats)."""
    n = n if isinstance(n, int) and not isinstance(n, bool) and n >= 1 else 1
    return HOLD_STEPS[min(n, len(HOLD_STEPS)) - 1]


def slow_rule(flags):
    """M-060: the stick is left for slowness only when at least 2 of the last 3 batches were slow."""
    return sum(1 for f in (flags or [])[-3:] if f) >= 2


def tmp_name(name):
    """M-022: the temporary name of a copy (written, synced, then renamed over the copy)."""
    return name + '.tmp'


def replugged(prev_keys, now_keys):
    """M-033: the sticks seen now that were not there at the previous read (plugged in again) - only their holds end."""
    return sorted(k for k in now_keys or () if k not in set(prev_keys or ()))


# a12-108 (owner 29.11 13:48 «все данные должны браться из одного ядра данных»): the ONE published state of the daemon -----------------
CORE = 'core.json'  # <ram>: {v, seq, t, synced, boot, up, mode, wan, bridge, channels, tunnels, guard, trans, last, logs, load, mem}
CORE_VERSION = 1
CORE_STALE = 10  # s: an older snapshot is no current state (the daemon is not running)
STATE_RE = re.compile(r'state-[0-9]{8}-[0-9]{2}\.jsonl\Z')
STATE_MAX = 1536 * 1024 * 1024  # bytes of 1-second state files on the stick; the oldest hours go first (a12-111 stick week: ~12 days)
STATE_FREE = 512  # MB: a12-111 stick week - the 1-second state never fills the stick below this (the journals keep their room)


def core_line(core):
    """The snapshot as ONE JSON line (the stick's state file; the page and Telegram read the same object)."""
    return json.dumps(core, sort_keys=True, separators=(',', ':')) + '\n'


def rec_cap(total, free_mb):
    """a12-111 stick week (owner 01.12: a week of data on the stick; a small stick must never fill up - below MIN_FREE the stick is left
    and every log stops): the cap of the 1-second state files = STATE_MAX, and never more than leaves STATE_FREE MB free on the stick.
    total = the bytes of the state files now, free_mb = the free MB of the stick (None = unknown: STATE_MAX)."""
    if isinstance(free_mb, int) and not isinstance(free_mb, bool) and free_mb >= 0 and isinstance(total, int) and not isinstance(total, bool):
        return min(STATE_MAX, max(0, total + (free_mb - STATE_FREE) * 1048576))
    return STATE_MAX


def state_name(t):
    """The hour file of a snapshot (UTC of its wall clock t): state-YYYYMMDD-HH.jsonl."""
    import time as _t
    t = int(t) if isinstance(t, (int, float)) and not isinstance(t, bool) and t > 0 else 0
    return _t.strftime('state-%Y%m%d-%H.jsonl', _t.gmtime(t))


def state_trim(files, cap=STATE_MAX):
    """files = [[name, size] ...] of the state files -> the names to remove (oldest first) so that the rest is within cap."""
    fs = sorted([f for f in files or [] if isinstance(f, list) and len(f) == 2 and STATE_RE.match(str(f[0]))], key=lambda f: f[0])
    total = sum(int(f[1]) for f in fs)
    out = []
    for name, size in fs:
        if total <= cap:
            break
        out.append(name)
        total -= int(size)
    return out


# a12-108 (owner 29.11 14:24): the TWO-PARTITION stick - a small exFAT «HSKIT» (the portable recovery kit, written rarely) and a large
# ext4 «HSDATA» (journalled: the logs, the 1-second state, the rotation); detection by the labels; «Подготовить флешку» makes it --------
KIT_LABEL, DATA_LABEL = 'HSKIT', 'HSDATA'
WORDS = ('ERASE', 'СТЕРЕТЬ')  # the typed confirmation of «Подготовить флешку» (a PIN gate comes in -109)
PREP_MIN = 3 * 1024  # MB: a smaller stick is not prepared
PREP_STALE = 900  # s: the writer may be silent this long while it formats (the daemon does not call it hung)
PREP_FRESH = 90  # s: critic 108 H-2 - the writer runs a «Подготовить флешку» request only this fresh (|now - t|, the monotonic clock of the boot)
TOOLS_DIRS = ('/usr/sbin', '/sbin', '/usr/bin', '/bin')


def roles(cands, labels):
    """-> {'data': the HSDATA candidate, 'kit': the HSKIT candidate} (each None when missing)."""
    labels = labels if isinstance(labels, dict) else {}
    out = {'data': None, 'kit': None}
    for c in cands or []:
        lb = labels.get(c.get('dev'))
        if lb == DATA_LABEL and out['data'] is None:
            out['data'] = c
        elif lb == KIT_LABEL and out['kit'] is None:
            out['kit'] = c
    return out


def disks(ptext, labels=None):
    """/proc/partitions -> [{'name': 'sda', 'size_mb', 'parts': ['sda1', ...], 'labels': ['HSKIT', ...]}] (USB disks only)."""
    labels = labels if isinstance(labels, dict) else {}
    sizes, order = {}, []
    for line in (ptext or '').split('\n'):
        p = line.split()
        if len(p) == 4 and p[0].isdigit() and p[2].isdigit() and re.match(r'sd[a-z]+[0-9]*\Z', p[3]):
            sizes[p[3]] = int(p[2]) // 1024
            order.append(p[3])
    out = []
    for n in order:
        if re.match(r'sd[a-z]+\Z', n):
            ps = [x for x in order if x != n and re.match(re.escape(n) + r'[0-9]+\Z', x)]
            out.append({'name': n, 'size_mb': sizes[n], 'parts': ps,
                        'labels': [labels[('/dev/' + x)] for x in ps if labels.get('/dev/' + x)]})
    return out


def prepare_check(name, word, ptext, mtext):
    """«Подготовить флешку»: -> None (go) | why: 'word' (not the typed word), 'dev' (no such USB disk), 'system' (a partition holds the
    system: /, /overlay, /rom, swap), 'small' (< PREP_MIN MB)."""
    if word not in WORDS:
        return 'word'
    if not isinstance(name, str) or re.match(r'sd[a-z]+\Z', name) is None:
        return 'dev'
    d = [x for x in disks(ptext) if x['name'] == name]
    if not d:
        return 'dev'
    for line in (mtext or '').split('\n'):
        p = line.split()
        if len(p) >= 3 and p[0].startswith('/dev/' + name) and (p[1] in ('/', '/overlay', '/rom') or p[2] == 'swap'):
            return 'system'
    if d[0]['size_mb'] < PREP_MIN:
        return 'small'
    return None


def prepare_fresh(t, now):
    """Critic 108 H-2: a «Подготовить флешку» request is run only while fresh: t and now on the same monotonic clock of the boot,
    |now - t| <= PREP_FRESH (a request left in RAM while the writer was not running never erases a stick hours later)."""
    def num(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    return num(t) and num(now) and abs(now - t) <= PREP_FRESH


def disk_id(vendor, model, serial):
    """Critic 108 H-2: the identity of a USB disk the owner saw on the page (sysfs: device/vendor, device/model, the USB device's serial)
    -> one plain text (A-Z a-z 0-9 . _ - and single spaces, at most 80 characters; '' = nothing known)."""
    out = []
    for v in (vendor, model, serial):
        t = ''.join(ch if ('a' <= ch <= 'z' or 'A' <= ch <= 'Z' or '0' <= ch <= '9' or ch in '._-') else ' '
                    for ch in (v if isinstance(v, str) else ''))
        t = ' '.join(t.split())
        if t:
            out.append(t)
    return ' '.join(out)[:80]


def prepare_guard(name, real, swaps):
    """Critic 108 M-4: the invariants before the writer touches the disk: real = the resolved path of /sys/block/<name> (it must lie on
    the USB bus: '/usb' in it), swaps = /proc/swaps (no partition of the disk is active swap). -> None | 'bus' | 'swap'."""
    if not isinstance(real, str) or '/usb' not in real:
        return 'bus'
    for line in (swaps or '').split('\n')[1:]:
        p = line.split()
        if p and isinstance(name, str) and re.match('/dev/' + re.escape(name) + r'[0-9]*\Z', p[0]):
            return 'swap'
    return None


def still_mounted(name, mtext):
    """Critic 108 M-4: the partitions of /dev/<name> still in /proc/mounts after the unmount steps (any = never the MBR)."""
    out = set()
    for line in (mtext or '').split('\n'):
        p = line.split()
        if len(p) >= 2 and isinstance(name, str) and re.match('/dev/' + re.escape(name) + r'[0-9]*\Z', p[0]):
            out.add(p[0])
    return sorted(out)


MBR_MAX = 2 ** 32 - 1  # sectors: an MBR describes at most 2 TB
DISK_SIG = 0x48534149  # «HSAI»: the disk signature of a stick we prepared


def mbr(size_sectors, kit_mb):
    """The 512-byte MBR of a prepared stick (GL 4.x has no sfdisk / fdisk / parted: the writer writes it itself): two primary partitions,
    LBA only (CHS fe ff ff), 2048-sector aligned - 1: type 0x07 (exFAT) from sector 2048, kit_mb MB (HSKIT); 2: type 0x83 (Linux, ext4)
    right after it to the last whole MB (HSDATA); signature 0x55AA; disk signature «HSAI». -> bytes, or None (too small / over 2 TB)."""
    if not isinstance(size_sectors, int) or isinstance(size_sectors, bool) or size_sectors > MBR_MAX:
        return None
    s1, n1 = 2048, kit_mb * 2048
    s2 = s1 + n1
    n2 = ((size_sectors - s2) // 2048) * 2048
    if n2 < 2048:
        return None

    def entry(ptype, start, count):
        return bytes([0x00, 0xfe, 0xff, 0xff, ptype, 0xfe, 0xff, 0xff]) + start.to_bytes(4, 'little') + count.to_bytes(4, 'little')
    return bytes(440) + DISK_SIG.to_bytes(4, 'little') + bytes(2) + entry(0x07, s1, n1) + entry(0x83, s2, n2) + bytes(32) + b'\x55\xaa'


def prepare_plan(name, size_mb, have, mtext):
    """-> ([[argv] ...], None) | (None, why='tool'): unmount the disk's partitions; '@mbr' (the writer zeroes the first MiB and writes
    mbr() itself), '@reread' (the kernel reads the new table: sysfs device delete + SCSI host rescan, then /dev/<name>1 and 2 must
    appear within 20 s), mkfs.exfat HSKIT (2 GB, 4 GB from a 32 GB stick), mkfs.ext4 HSDATA (the rest), `block mount`. have = the tools
    present (mkfs.exfat and mkfs.ext4 are needed; GL 4.x ships both)."""
    have = set(have or ())
    if 'mkfs.exfat' not in have or 'mkfs.ext4' not in have:
        return None, 'tool'
    kit = 4096 if size_mb >= 32 * 1024 else 2048
    dev = '/dev/' + name
    steps = []
    for line in (mtext or '').split('\n'):
        p = line.split()
        if len(p) >= 2 and re.match(re.escape(dev) + r'[0-9]*\Z', p[0]):
            steps.append([['umount', p[1]]])
    steps.append([['@mbr', name, str(kit)]])
    steps.append([['@reread', name]])
    steps.append([['mkfs.exfat', '-n', KIT_LABEL, dev + '1']])
    steps.append([['mkfs.ext4', '-F', '-q', '-L', DATA_LABEL, dev + '2']])
    steps.append([['block', 'mount']])
    steps.append([['@mountd', name] + list(mountd_place(name, mtext))])  # fix usbfsck: GL (anon_mount=0): `block mount` mounts nothing
    return steps, None


# a12-108 (design §11, §12a.1): the RECOVERY KIT on HSKIT - recovery/A and recovery/B, each with MANIFEST.txt (+ .json, .sha256) ----------
KIT_EVERY = 3600  # s between the kit looks
KIT_SECOND = 600  # s: the second copy is written not earlier than this after the first, and only after the first verified again
KIT_OLD = 7 * 86400  # s: a kit older than this (or of another package version) needs the owner's confirmation in hs-recover.sh
KIT_ALLOW = frozenset(('hs-recover.sh', 'hs-crypt.sh', 'README-RECOVERY.txt', 'KIT.json', 'hs-recover.sha256', 'hs-recover.sha256.sig',
                       'MANIFEST.txt', 'MANIFEST.json', 'MANIFEST.sha256', 'key.pem', 'pub.pem', 'package.ipk', 'firmware.tar',
                       'cfg.tgz.hse', 'cfg-prev.tgz.hse', 'module.tgz.hse', 'MANIFEST.mac'))
# a12-108 X4 (owner 29.11 «фраза владельца»): the kit never trusts itself - MANIFEST.txt carries `auth <salt>` and MANIFEST.mac =
# HMAC-SHA256(k_auth, MANIFEST.txt), k_auth = PBKDF2-HMAC-SHA256(phrase, salt, 200000, 32) made at the keygen (hs-crypt.sh kauth) and kept
# ONLY on the router flash (<conf>/kit-auth.key, 0600: `salt <16 hex>` / `key <64 hex>`; never on the stick, never mirrored). hs-recover.sh
# runs a change mode only with the phrase and a valid MAC. No kit-auth.key = the kit is written without a MAC (change modes refused).
AUTH_FILE = 'kit-auth.key'
MAC_FILE = 'MANIFEST.mac'
# what a complete kit holds besides the programs; critic 108 C-1 (owner 29.11 21:37): firmware.tar is never taken into the kit from the stick
KIT_PARTS = ('package.ipk', 'cfg.tgz.hse', 'module.tgz.hse', 'key.pem')
PASS_MIN = 16  # characters of the owner's recovery phrase (design §10: >= 4 words / 16 characters)
PKG_NAME = 'homensai-auto-vpn'


def auth_parse(text):
    """kit-auth.key text -> {'salt': 16 hex, 'key': 64 hex} or None (missing / damaged = the kit is written without a MAC)."""
    if not isinstance(text, str):
        return None
    m = {}
    for line in text.split('\n'):
        p = line.strip().split(' ')
        if len(p) == 2 and p[0] in ('salt', 'key'):
            m[p[0]] = p[1]
    if re.match(r'[0-9a-f]{16}\Z', m.get('salt') or '') and re.match(r'[0-9a-f]{64}\Z', m.get('key') or ''):
        return m
    return None


def auth_text(salt, key):
    return 'salt %s\nkey %s\n' % (salt, key)


def kauth_out(out):
    """`hs-crypt.sh kauth` stdout -> (salt, key) or None."""
    p = (out or '').strip().split(' ')
    if len(p) == 2 and auth_parse(auth_text(p[0], p[1])):
        return p[0], p[1]
    return None


def kit_missing(names):
    """-> the parts a kit with these files still lacks (VPN-OWN-426 missing=...)."""
    return [n for n in KIT_PARTS if n not in set(names or ())]


def tgz_digest_input(data):
    """M-008: the plain archive with the gzip header time (bytes 4..7) zeroed - the same settings give the same digest."""
    if isinstance(data, (bytes, bytearray)) and len(data) >= 10 and data[:2] == b'\x1f\x8b':
        return bytes(data[:4]) + b'\0\0\0\0' + bytes(data[8:])
    return bytes(data or b'')


def steady(core):
    """M-008: a settings copy is taken only in a steady state: the core snapshot says the mode is on / off and no transition is open."""
    return isinstance(core, dict) and core.get('mode') in ('on', 'off') and not core.get('trans')


def ipk_name(version):
    """The installer's upload name of the installed package version (/tmp/<name>)."""
    return '%s_%s_all.ipk' % (PKG_NAME, version) if isinstance(version, str) and re.match(r'[0-9A-Za-z.+~-]{1,64}\Z', version) else None


def control_version(text):
    """/usr/lib/opkg/info/<pkg>.control -> its Version or None."""
    m = re.search(r'^Version:\s*(\S+)', text or '', re.M)
    return m.group(1) if m else None


def manifest_text(gen, meta, files):
    """files = {name: [sha256, size]} -> MANIFEST.txt (sh-readable): gen / model / gl / pkg / t lines, then `file sha size name` sorted."""
    out = ['gen %d' % gen] + ['%s %s' % (k, meta.get(k) if meta.get(k) is not None else '-') for k in ('model', 'gl', 'pkg', 't')]
    # the plain digests of the encrypted copies, the ipk version; a12-108 X4: the salt of k_auth (the manifest is MACed with it)
    out += ['%s %s' % (k, meta[k]) for k in ('cfg', 'mod', 'pkgv', 'auth', 'pubh') if meta.get(k)]  # critic 108 H-1: + pubh
    for n in sorted(files):
        out.append('file %s %d %s' % (files[n][0], files[n][1], n))
    return '\n'.join(out) + '\n'


def manifest_parse(text):
    """MANIFEST.txt -> {gen, model, gl, pkg, t, files: {name: [sha, size]}} or None."""
    if not isinstance(text, str):
        return None
    m = {'files': {}}
    for line in text.split('\n'):
        p = line.split(' ')
        if p[0] == 'gen' and len(p) == 2 and p[1].isdigit():
            m['gen'] = int(p[1])
        elif p[0] in ('model', 'gl', 'pkg', 't', 'cfg', 'mod', 'pkgv', 'auth', 'pubh') and len(p) >= 2:
            m[p[0]] = ' '.join(p[1:])
        elif p[0] == 'file' and len(p) == 4 and re.match(r'[0-9a-f]{64}\Z', p[1]) and p[2].isdigit() and p[3] in KIT_ALLOW:
            m['files'][p[3]] = [p[1], int(p[2])]
    return m if 'gen' in m else None


def kit_plan(sa, sb, want, meta, now, t1):
    """sa / sb = the copies as read: None (missing) or {'ok': bool, 'm': manifest}; want = {name: sha256}; meta = {model, gl, pkg};
    t1 = when this writer wrote the first copy of the newest generation (None = not in this run). -> {'write': 'A'|'B'|None, 'gen',
    'bad': [the copies found damaged]}. A copy is current when it is whole, holds exactly want and the same model / gl / pkg."""
    def cur(s):
        if not s or not s.get('ok'):
            return False
        m = s['m']
        return {n: v[0] for n, v in m['files'].items()} == want and \
            all(str(m.get(k)) == str(meta.get(k) if meta.get(k) is not None else '-') for k in ('model', 'gl', 'pkg')) and \
            (m.get('auth') or None) == (meta.get('auth') or None)  # a12-108 X4: a new phrase (salt) = every copy MACed again
    gens = [s['m']['gen'] for s in (sa, sb) if s and s.get('ok')]
    bad = [x for x, s in (('A', sa), ('B', sb)) if s is not None and not s.get('ok')]
    ca, cb = cur(sa), cur(sb)
    if ca and cb:
        return {'write': None, 'gen': max(gens), 'bad': bad}
    if not ca and not cb:
        g = (max(gens) if gens else 0) + 1
        return {'write': 'A' if g % 2 == 0 else 'B', 'gen': g, 'bad': bad}
    g = (sa if ca else sb)['m']['gen']
    other = 'B' if ca else 'A'
    if t1 is not None and 0 <= now - t1 < KIT_SECOND:
        return {'write': None, 'gen': g, 'bad': bad}  # the second copy waits (a cut meanwhile leaves the older generation whole)
    return {'write': other, 'gen': g, 'bad': bad}


# a12-108 (d) (coordinator 29.11: «sanitised mirror + settings history»): copies of the module's own settings files in
# HomenSAI/<host>/mirror/ with every secret replaced by «***» (keys by name, values by shape), the last MIRROR_KEEP versions of each in
# mirror/history/; a copy that still looks secret after the cleaning is NOT written (VPN-OWN-429). Only the allow list is ever mirrored;
# secrets.json, ovpn-logins.json, ovpn-acct.json, gl-backup*, gl-before*, gl-journal.json, the key files never are. -----------------
MIRROR_DIR = 'mirror'
MIRROR_HIST = 'history'
MIRROR_FILES = ('settings.json', 'mode.json', 'manual.json', 'model.json', 'rank.json')
MIRROR_DENY = ('secrets.json', 'neuro-salt', 'ovpn-logins.json', 'ovpn-acct.json', 'gl-backup.json', 'gl-before.json', 'gl-journal.json', 'usb-key.pem',
               'kit-pub.pem', 'kit-auth.key', 'usb-pin.json', 'usb-stick-key.json')  # a12-111: + the PIN hash, the mark key; never mirrored (documentation + the test; the allow list above is what counts)
MIRROR_EVERY = 60  # s: the settings files are looked at this often (copied only when the cleaned text changed)
MIRROR_KEEP = 20  # versions of each file in mirror/history
# owner 01.12 ~21:00 «список не должен расти, а только перезаписываться ... только с дублем»: the server list (model.json) is NOT
# versioned in mirror/history - exactly two files: mirror/model.json (the current) + mirror/model-prev.json (the one before), both
# overwritten (temporary file -> fsync -> rename); the old model-*.json history versions of earlier builds leave at the next write.
MIRROR_DUP = {'model.json': 'model-prev.json'}
MIRROR_NOHIST = tuple(n[:-5] for n in MIRROR_DUP)  # the stems kept 0 versions in mirror/history
MASK = '***'
# owner 01.12 ~21:20 «открытые ключи WireGuard НЕ секрет»: the public key of a server under these names (and 'wg:<key>' of own.removed) stays
# as it is - the stick copy of the server list is whole for a restore; private keys, passwords, tokens and PSKs are masked as before
PUB_KEYS = ('pub', 'public_key', 'publickey', 'peer_pub', 'pubkey')
_WGPUB_FULL = re.compile(r'(?:wg:)?[A-Za-z0-9+/]{43}=\Z')
_WGPUB_TEXT = re.compile(r'"(?:pub|public_key|publickey|peer_pub|pubkey)"\s*:\s*"[A-Za-z0-9+/]{43}="|"wg:[A-Za-z0-9+/]{43}="')
_SECREF = re.compile(r'ovpn:[A-Za-z0-9_-]{1,32}\Z')
# own.removed[].key = the NAME of a server / lane the owner removed (ov_import.wg_key / ov_key / lane_key): no secret - kept, else a stick copy
# of a list with a removed server is never whole (review 01.12 HIGH: the restore never worked with a non-empty own.removed)
_REMKEY = re.compile(r'(?:wg:[A-Za-z0-9+/]{43}=|ovpn:[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+:[0-9]+:(?:udp|tcp)|lane:[A-Za-z0-9_.-]+)\Z')
_REMKEY_TEXT = re.compile(r'"key"\s*:\s*"(?:wg:[A-Za-z0-9+/]{43}=|ovpn:[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+:[0-9]+:(?:udp|tcp)|lane:[A-Za-z0-9_.-]+)"')
USB_MIRROR = 'usb-mirror.json'  # <ram>: {base} of the stick in use (the writer; RAM only) - the server-list restore reads the stick copy
SECRET_EXACT = ('key', 'psk', 'pin', 'user', 'username', 'login', 'password', 'passwd', 'pass', 'secret', 'secrets', 'token',
                'auth_token', 'chat_id', 'chatid', 'private_key', 'privatekey', 'preshared_key', 'presharedkey', 'tls_auth', 'tls_key',
                'tls_crypt', 'auth_user_pass', 'credentials', 'logins', 'cookie', 'otp')
SECRET_PARTS = ('private', 'secret', 'passw', 'preshared', 'token', 'chat_id', 'credential')
SECRET_FIELDS = ('password', 'passwd', 'private_key', 'privatekey', 'psk', 'preshared_key', 'presharedkey', 'token', 'chat_id', 'secret',
                 'username', 'login', 'user', 'pass', 'key')  # a quoted field with a clear value in the cleaned text = still secret
_WGKEY = re.compile(r'[A-Za-z0-9+/]{43}=')
_TGTOKEN = re.compile(r'[0-9]{8}[0-9]?[0-9]?:[A-Za-z0-9_-]{35}')
_PEM = re.compile(r'-----BEGIN [A-Za-z0-9 ]*PRIVATE KEY')
# critic 108 L-5: every OpenVPN key block (Static key, tls-crypt-v2 client / server key), a PuTTY private key, and the OpenVPN inline
# blocks that carry a secret (<auth-user-pass> = the login and password, <tls-auth> / <tls-crypt> / <tls-crypt-v2> / <secret> / <key> /
# <pkcs12>)
OVKEY_MARKS = ('BEGIN OpenVPN ', 'PuTTY-User-Key-File-')
INLINE_TAGS = ('<auth-user-pass>', '<tls-auth>', '<tls-crypt>', '<tls-crypt-v2>', '<secret>', '<key>', '<pkcs12>')


def _has_pem(s):
    return _PEM.search(s) is not None or any(m in s for m in OVKEY_MARKS)


def _has_inline(s):
    return any(t in s for t in INLINE_TAGS)


def secret_key(k):
    """A JSON key whose value is a secret (by its name)."""
    if not isinstance(k, str):
        return False
    k = k.lower()
    return k in SECRET_EXACT or any(p in k for p in SECRET_PARTS)


def secret_value(s):
    """A string that looks like a secret by its shape: a private key block / an OpenVPN static key, a WireGuard key, a Telegram token."""
    return isinstance(s, str) and (_has_pem(s) or _has_inline(s) or _WGKEY.search(s) is not None or _TGTOKEN.search(s) is not None)


def sanitize(v, key=None):
    """A copy of the JSON value with every secret replaced by MASK (a secret key's whole value, numbers and objects too; booleans and
    null stay - they say only whether something is set)."""
    if key == 'secrets' and isinstance(v, str) and _SECREF.match(v):
        return v  # the NAME of an OpenVPN entry's secrets in secrets.json ('ovpn:v1'): a reference, not a secret (the restore needs it)
    if key == 'key' and isinstance(v, str) and _REMKEY.match(v):
        return v  # the name of a removed server / lane (own.removed): not a secret
    if key is not None and secret_key(key) and v is not None and not isinstance(v, bool):
        return MASK
    if isinstance(v, dict):
        return {k: sanitize(x, k) for k, x in v.items()}
    if isinstance(v, list):
        return [sanitize(x, '#list') for x in v]
    if isinstance(v, str) and _WGPUB_FULL.match(v) and ((isinstance(key, str) and key.lower() in PUB_KEYS and not v.startswith('wg:'))
                                                       or (key == '#list' and v.startswith('wg:'))):
        return v  # a WireGuard PUBLIC key (owner 01.12): not a secret
    if secret_value(v):
        return MASK
    return v


def secret_hits(text):
    """The kinds of secret-looking things still in a text (the last guard before the stick): pem (a private key, an OpenVPN key block),
    inline (an OpenVPN inline secret block), wgkey, tgtoken, field."""
    out = []
    if not isinstance(text, str):
        return ['parse']
    if _has_pem(text):
        out.append('pem')
    if _has_inline(text):
        out.append('inline')
    t2 = _REMKEY_TEXT.sub('', _WGPUB_TEXT.sub('', text))  # a public key under its name / a removed server's name is no secret
    if _WGKEY.search(t2):
        out.append('wgkey')
    if _TGTOKEN.search(text):
        out.append('tgtoken')
    for f in SECRET_FIELDS:
        if re.search('"' + f + r'"\s*:\s*("[^"*]|-?[0-9])', t2):
            out.append('field')
            break
    return out


def mirror_text(raw):
    """The settings file text -> (the cleaned JSON text, []) or (None, the kinds why it is not written)."""
    try:
        x = json.loads(raw)
    except (ValueError, TypeError):
        return None, ['parse']
    out = json.dumps(sanitize(x), sort_keys=True, indent=1, ensure_ascii=False) + '\n'
    hits = secret_hits(out)
    return (None, hits) if hits else (out, [])


def mirror_ok(name):
    """A name the writer may write in mirror/ (the allow list) or mirror/history/ (<stem>-YYYYMMDD-HHMMSS.json)."""
    return safe_name(name) and (name in MIRROR_FILES or name in MIRROR_DUP.values() or mirror_hist_stem(name) is not None)


def mirror_hist_stem(name):
    m = re.match(r'([a-z]+)-[0-9]{8}-[0-9]{6}\.json\Z', name) if isinstance(name, str) else None
    return m.group(1) if m and m.group(1) + '.json' in MIRROR_FILES else None


def mirror_hist_name(name, t):
    """The history name of a version written at the wall clock t (UTC): settings-20261129-140501.json."""
    import time as _t
    t = int(t) if isinstance(t, (int, float)) and not isinstance(t, bool) and t > 0 else 0
    return name[:-5] + _t.strftime('-%Y%m%d-%H%M%S.json', _t.gmtime(t))


def mirror_hist_trim(names, keep=MIRROR_KEEP):
    """The history names -> the ones to remove (per file the oldest beyond keep)."""
    by = {}
    for n in names or []:
        s = mirror_hist_stem(n)
        if s is not None:
            by.setdefault(s, []).append(n)
    out = []
    for s in sorted(by):
        ns = sorted(by[s])
        out += ns[:max(0, len(ns) - (0 if s in MIRROR_NOHIST else keep))]
    return out


# a12-108 (e) (coordinator 29.11): the 1-second state recorder - the core line of every daemon loop into <host>/days/<YYYY-MM-DD>/state-1s/
# <HH>.jsonl (UTC; on the HSDATA partition of a prepared stick), one file per hour, all of them within STATE_MAX (the oldest hours go
# first); its own setting usb_state (1 = on, the default while the stick is chosen; 0 = off); never on the internal memory. --------------
STATE_DAYS = 'days'
STATE_SUB = 'state-1s'
REC_DEFAULT = 1
_REC_FILE = re.compile(r'[0-2][0-9]\.jsonl\Z')
_REC_DAY = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}\Z')


def rec_setting(v):
    """usb_state: 1 on (the default), 0 off."""
    return 0 if v == 0 or v is False else 1


def rec_where(t):
    """The day folder and the hour file of a snapshot (UTC of its wall clock t): ('2027-01-15', '08.jsonl')."""
    import time as _t
    t = int(t) if isinstance(t, (int, float)) and not isinstance(t, bool) and t > 0 else 0
    g = _t.gmtime(t)
    return _t.strftime('%Y-%m-%d', g), _t.strftime('%H.jsonl', g)


def rec_ok(name):
    return isinstance(name, str) and _REC_FILE.match(name) is not None


def day_ok(name):
    return isinstance(name, str) and _REC_DAY.match(name) is not None


def rec_trim(files, cap=None):
    """files = [['YYYY-MM-DD/HH.jsonl', size] ...] -> the ones to remove (the oldest first) so that the rest is within cap (default
    STATE_MAX); the newest hour (the one being written) always stays."""
    cap = STATE_MAX if cap is None else cap
    fs = []
    for f in files or []:
        if isinstance(f, list) and len(f) == 2 and isinstance(f[0], str) and f[0].count('/') == 1:
            day, name = f[0].split('/')
            if day_ok(day) and rec_ok(name):
                fs.append(f)
    fs.sort(key=lambda f: f[0])
    total = sum(int(f[1]) for f in fs)
    out = []
    for name, size in fs[:-1]:
        if total <= cap:
            break
        out.append(name)
        total -= int(size)
    return out


# a12-109 (stand -108 30.11 01:51: one failed look at the boot left the stick unused for good; owner 29.11 21:40 «флешка не должна
# пропадать молча»; design the internal design notes §4 «сторож флешки»): the re-check of a stick that is not used
# and the stick WATCHDOG of the writer process ------------------------------------------------------------------------------------------
RETRY_STEPS = (15, 60, 300)  # s: a look that found no usable stick is repeated after 15, then 60, then every 300 s (a changed mount = 15 again)
RETRY_WHY = ('write', 'none', 'unknown', 'ro', 'unmounted', 'small', 'fs', 'many')  # the looks repeated so (a held stick keeps its hold steps)
WATCH_EVERY = 60  # s: without any write to the stick in use, the watchdog's write test (write + fsync + read back + remove) this often
WATCH_CHECK = 15  # s: the cheap checks (the disk still in sysfs and not offline, the USB power control) this often (no stick I/O)
SLEEP_GAP = 3600  # s: VPN-OWN-493 (the USB power put the stick to sleep) at most once per this
FIX_SHOW = 600  # s: the page shows the stick yellow this long after the watchdog switched its autosuspend off
PWR_FILE = 'usb-pwr.json'  # <ram>: {path, prev} - the USB power control value the writer changed (given back when the stick is left)
KINDS_EXTRA = ('gone',)  # kernel kinds that only make the writer look at once (a USB disconnect: no code of its own)


def retry_after(n):
    """The n-th look in a row without a usable stick (n >= 1) -> the seconds to the next look (RETRY_STEPS, the last one repeats)."""
    n = n if isinstance(n, int) and not isinstance(n, bool) and n >= 1 else 1
    return RETRY_STEPS[min(n, len(RETRY_STEPS)) - 1]


def disk_of(dev):
    """/dev/sda1 -> 'sda' (the USB disk of a partition; a whole-disk stick /dev/sdb -> 'sdb'); anything else -> None."""
    m = re.match(r'/dev/(sd[a-z]+)[0-9]*\Z', dev) if isinstance(dev, str) else None
    return m.group(1) if m else None


def dev_gone(present, state):
    """The disk's sysfs node: present (bool) and the text of /sys/block/<disk>/device/state -> None (here) | 'gone' (removed) |
    'offline' (the kernel took it offline)."""
    if not present:
        return 'gone'
    return 'offline' if isinstance(state, str) and state.strip() == 'offline' else None


def pwr_fix(control):
    """The text of /sys/bus/usb/devices/<dev>/power/control -> True when the kernel may suspend the device (autosuspend: 'auto')."""
    return isinstance(control, str) and control.strip() == 'auto'


def kmsg_gone(line):
    """A kernel line of a USB device that left (usb 1-1: USB disconnect, device number 2): the writer looks at once."""
    return isinstance(line, str) and 'usb disconnect' in line.lower()


def watch_view(st):
    """The watchdog part of the status 'logs' from the writer's state with its heartbeat: seen (s since the last verified write to the
    stick), pwr ('on' - the stick never sleeps, 'set' - the watchdog switched its autosuspend off, 'fail' - it could not), fixed (s since
    the watchdog last switched autosuspend off; shown FIX_SHOW s)."""
    st = st if isinstance(st, dict) else {}
    out = {}

    def num(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    hb = st.get('hb')
    if num(hb) and num(st.get('ok')):
        out['seen'] = max(0, int((hb - st['ok']) // 1))
    if st.get('pwr') in ('on', 'set', 'fail'):
        out['pwr'] = st['pwr']
    if num(hb) and num(st.get('fix')) and 0 <= hb - st['fix'] < FIX_SHOW:
        out['fixed'] = int((hb - st['fix']) // 1)
    return out


# 30.11 (a12-110; owner 30.11 ~12:30): a DIRTY exFAT stick of ours is repaired BEFORE the module takes it. After a power cut GL's mountd
# mounts the stick read-write and the kernel says «exFAT-fs (sda1): Volume was not properly unmounted. Some data may be corrupt. Please run
# fsck.». That line of the boot mount is printed before the daemon's /dev/kmsg reader opens (it reads from the end; the one reader, no
# `dmesg` process - a12-107), so the writer decides «dirty» from the file system itself in the same step that would take the stick
# (critic -110 B): the exFAT VolumeFlags «VolumeDirty» bit of the boot sector (a read-only read of the partition); a dirty kernel line the
# daemon's reader saw later (a stick plugged in) names its partition too. Only a stick with our label (LABELS), only an exFAT one and
# only while the module does not use it: the writer unmounts it (a plain umount, never -l; still mounted or busy = no check), runs
# `fsck.exfat -p` in its own process (NEVER killed: a long check is said once after FSCK_LONG s, the logs stay on the router meanwhile),
# mounts it again the way it was (fix usbfsck below; on -110 `block mount`) and looks again. At most FSCK_MAX checks of one partition per boot.
# VPN-OWN-431 says every result (why: done | long | busy | tool; tool also when the program cannot run: rc 126 / 127).
FSCK_TOOL = 'fsck.exfat'
FSCK_LONG = 300  # s: «the check takes long» (said once; the check goes on)
FSCK_LOST = 60  # s: no pid file of the check this long after the start = it never started (the result rc=-1)
FSCK_MAX = 2  # checks of one partition per boot
FSCK_NORUN = (126, 127)  # the shell's «cannot execute» / «not found»: the program cannot run = why=tool
FSCK_FILE = 'usb-fsck.json'  # <ram>: {'devs': {sda1: {'n': checks}}, 'run': {dev, t0, long} | None}
# Critic -110 M-2: the VolumeDirty bit is read from a MOUNTED partition; an exFAT driver may set it while mounted (on the first write,
# cleared only at sync / unmount - the Linux exfat driver does so; the GL kernels of the MT3000 / MT6000 are not checked yet: a stand check,
# see the -110 critic report) - then a clean stick of ours would be checked after every restart of the writer. So the bit alone is no
# proof: the kernel's own «not properly unmounted» line of that partition must be seen - by the daemon's reader (a stick plugged in later)
# or in this boot's kernel log read ONCE from its start (the boot mount is printed before the daemon's reader opens). Each partition's boot
# line is used once (<ram>/usb-kscan.json keeps the ones not looked at yet); the bit then only vetoes (a clean bit = nothing to check).
KSCAN_FILE = 'usb-kscan.json'  # <ram>: {'v': 1, 'devs': [partitions whose boot «dirty» line is not used yet]}
FSCK_RC = 'usb-fsck.rc'  # <ram>: the exit code of the check (written by its shell when it ends)
FSCK_PID = 'usb-fsck.pid'  # <ram>: the pid of the check's shell
# the check's shell: $1 = the partition, $2 = the rc file, $3 = the pid file, $4 = the fsck program (no terminal; never killed)
FSCK_SH = 'echo $$ > "$3"; "$4" -p "$1" </dev/null >/dev/null 2>&1; echo $? > "$2.tmp"; mv "$2.tmp" "$2"'
# 01.12 (fix a12-110 usbfsck; stand -110 04:30): after the check `block mount` did NOT mount the stick again on GL (fstab anon_mount=0,
# no mount sections: GL's own mountd mounts sticks at /tmp/mountd/diskN_partM) -> the stick stayed unmounted (400 why=unmounted). Now the
# writer keeps HOW the partition was mounted before its unmount (run.mnt: the mount point, the file system, the plain options of
# /proc/mounts) and mounts it back exactly so (`mount -t <fs> -o <options> <dev> <dir>`, then without the options); `block mount` only for
# a stick that was not mounted by GL's mountd (block / fstab: /mnt/sda1) or when the way is unknown. Mounted again = /proc/mounts shows
# it (after the check: at any mount point - mountd may have mounted it first; after a busy unmount: at its own point); not mounted =
# 431 why=nomount once, the stick is left to the owner (never another try, never a loop).
# The VolumeDirty bit after the check (the stick still unmounted): fsck.exfat -p ends with rc 1 «errors corrected» and should clear it
# (exfatprogs 1.1.3 - the OpenWrt 21.02 package exfat-fsck - clears it after every complete writable check; -y takes the same path, so
# -y would change nothing; exfat-utils 1.3.0 answers rc 1 also when it could not open the volume). On the stand -110 the bit stayed
# (the next mount: «not properly unmounted» again -> 402 -> a second check -> 400 ...). So the bit is read after the check: still set
# (or not readable) = devs[sdX].left = 1: no further check of that partition in this boot whatever kernel line follows (our own mount
# prints «not properly unmounted» again; the daemon's finding 402 stays); the stick is taken as before and 431 says dirty=1.
# 01.12 (coordinator, read-only stand facts): GL's /usr/bin/fsck.exfat (package gl-sdk4-nas-exfat 1.6-1) is relan exfatfsck 1.2.7 -
# «Usage: fsck.exfat [-V] <device>», no -p / -y, a CHECK ONLY (no repair), so it can never clear VolumeDirty: our `-p` was a usage
# error (rc 1) and the check never ran. The flavour is read once (`fsck.exfat -V`: exfatprogs prints «exfatprogs version»): exfatprogs =
# the repair path (unmount, -p, mount back the way it was); anything else = NO repair: the stick is never unmounted for it (no read-only
# check either: relan opens the device itself, a mounted volume is not checked), it is taken as it is (the kernel exfat driver mounts a
# dirty volume) and 431 why=norepair says so once per partition per boot (devs[sdX].left = 1).
FSCK_REPAIR = 'repair'
FSCK_NOREPAIR = 'norepair'
MOUNTD_ROOT = '/tmp/mountd'  # GL 4.x mountd: /tmp/mountd/disk<N>_part<M>
MOUNTD_PART = '/mountd/'  # a mount point of GL's mountd (/tmp/mountd/disk1_part1, /tmp/run/mountd/sda1): never `block mount`
MNT_OPTS = re.compile(r'[A-Za-z0-9_=.,:+-]{1,300}\Z')  # the options of /proc/mounts given back to `mount -o` (plain ones only)


def kmsg_dev(line):
    """The USB partition a kernel line names (exFAT-fs (sda1): ... -> 'sda1'), or None."""
    m = SDDEV.search(line) if isinstance(line, str) else None
    return m.group(0) if m else None


def kring_dirty(text):
    """Critic -110 M-2: the kernel log of this boot (the /dev/kmsg records `pri,seq,usec,flag;message` one per line; a continuation line
    starts with a space) -> the sorted USB partitions a «dirty» line names (['sda1'])."""
    out = set()
    for ln in (text if isinstance(text, str) else '').split('\n'):
        if ln[:1] in (' ', '\t'):
            continue
        msg = ln.split(';', 1)[1] if re.match(r'[0-9]+,', ln) and ';' in ln else ln
        msg = msg.strip()[:200]
        if kmsg_kind(msg) == 'dirty' and kmsg_dev(msg) is not None:
            out.add(kmsg_dev(msg))
    return sorted(out)


def exfat_dirty(data):
    """Critic -110 B(1): the first 512 bytes of a partition -> True (exFAT with VolumeFlags bit 1 «VolumeDirty» set: offset 106), False
    (exFAT, clean), None (not exFAT / not read)."""
    if not isinstance(data, (bytes, bytearray)) or len(data) < 512 or bytes(data[3:11]) != b'EXFAT   ':
        return None
    return bool(data[106] & 2)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def fsck_clean(x):
    """The read <ram>/usb-fsck.json (Python or Lua wrote it) -> {'devs': {...}, 'run': dict | None}; anything damaged = empty."""
    out = {'devs': {}, 'run': None}
    if not isinstance(x, dict):
        return out
    devs = x.get('devs') if isinstance(x.get('devs'), dict) else {}
    for k, v in devs.items():
        if isinstance(k, str) and re.match(r'sd[a-z]+[0-9]*\Z', k) and isinstance(v, dict) and isinstance(v.get('n'), int) \
                and not isinstance(v.get('n'), bool):
            out['devs'][k] = {'n': v['n']}
            if v.get('left') == 1:
                out['devs'][k]['left'] = 1  # fix usbfsck: the check left the VolumeDirty bit: no further check in this boot
    r = x.get('run')
    if isinstance(r, dict) and isinstance(r.get('dev'), str) and DEV.match(r['dev']) and _num(r.get('t0')):
        out['run'] = {'dev': r['dev'], 't0': r['t0'], 'long': 1 if r.get('long') == 1 else 0}
        m = mnt_clean(r.get('mnt'))
        if m is not None:
            out['run']['mnt'] = m
    return out


def mnt_clean(x):
    """fix usbfsck: a kept mount way {'dir', 'fs', 'opts'} (Python or Lua wrote it) -> the same or None (anything not plain)."""
    if not isinstance(x, dict) or not path_ok(x.get('dir')) or x.get('fs') not in FS_OK:
        return None
    o = x.get('opts')
    return {'dir': x['dir'], 'fs': x['fs'], 'opts': o if isinstance(o, str) and MNT_OPTS.match(o) else ''}


def mnt_rec(text, dev, d):
    """fix usbfsck: /proc/mounts text -> how the partition dev is mounted at d ({'dir', 'fs', 'opts'}; opts '' when not plain) or None."""
    for line in (text if isinstance(text, str) else '').split('\n'):
        p = line.split()
        if len(p) >= 4 and p[0] == dev and _unescape(p[1]) == d:
            return mnt_clean({'dir': d, 'fs': p[2], 'opts': p[3]})
    return None


def fsck_kind(text):
    """`fsck.exfat -V` output (stdout + stderr) -> 'repair' (exfatprogs: «exfatprogs version : 1.x.y»; -p repairs and clears
    VolumeDirty) | 'norepair' (anything else: GL's relan exfatfsck 1.2.x checks only, no -p)."""
    return FSCK_REPAIR if isinstance(text, str) and re.search(r'exfatprogs version', text) else FSCK_NOREPAIR


def mountd_place(name, mtext):
    """«Подготовить флешку» (fix usbfsck): GL mountd's place of the disk -> (root, 'disk<N>'): from a current mount of its partitions
    under a mountd folder (/tmp/mountd/disk1_part1 -> ('/tmp/mountd', 'disk1')), else ('/tmp/mountd', 'disk<letter: a=1>')."""
    dev = '/dev/' + name if isinstance(name, str) else ''
    for line in (mtext if isinstance(mtext, str) else '').split('\n'):
        p = line.split()
        if dev and len(p) >= 2 and re.match(re.escape(dev) + r'[0-9]+\Z', p[0]):
            m = re.match(r'(/.*/mountd)/(disk[0-9]{1,3})_part[0-9]{1,3}\Z', _unescape(p[1]))
            if m and path_ok(m.group(1)):
                return m.group(1), m.group(2)
    return MOUNTD_ROOT, 'disk%d' % (ord(name[2]) - 96 if isinstance(name, str) and re.match(r'sd[a-z]\Z', name) else 1)


def mountd_parts(name, root, disk):
    """The two new partitions mounted like GL's mountd: [[dev, fs, mount point]] (HSKIT exFAT part1, HSDATA ext4 part2)."""
    return [['/dev/%s1' % name, 'exfat', '%s/%s_part1' % (root, disk)], ['/dev/%s2' % name, 'ext4', '%s/%s_part2' % (root, disk)]]


def mounted_at(text, dev, d=None):
    """fix usbfsck: /proc/mounts text -> the partition dev is mounted (at the mount point d; d None = at any)."""
    for line in (text if isinstance(text, str) else '').split('\n'):
        p = line.split()
        if len(p) >= 2 and p[0] == dev and (d is None or _unescape(p[1]) == d):
            return True
    return False


def remount_plan(dev, mnt):
    """fix usbfsck: the tries that mount the partition back the way it was (mnt = mnt_rec before the unmount) -> [argv, ...]: mkdir -p
    of the mount point, `mount -t fs -o opts dev dir` (when the options are plain), `mount -t fs dev dir`, and `block mount` only when the
    stick was not mounted by GL's mountd (block / fstab) or the way is unknown (mnt None: an older run record)."""
    if mnt is None:
        return [['block', 'mount']]
    out = [['mkdir', '-p', mnt['dir']]]
    if mnt['opts']:
        out.append(['mount', '-t', mnt['fs'], '-o', mnt['opts'], dev, mnt['dir']])
    out.append(['mount', '-t', mnt['fs'], dev, mnt['dir']])
    if MOUNTD_PART not in mnt['dir'] + '/':
        out.append(['block', 'mount'])
    return out


def fsck_rc(text):
    """The rc file's text -> the exit code (int; -1 = never started) or None (not written yet / damaged)."""
    s = text.strip() if isinstance(text, str) else ''
    return int(s) if re.match(r'-1\Z|[0-9]{1,3}\Z', s) else None


# 30.11 (a12-110; owner 30.11 ~13:00 «Флешку, которая изначально используется, записать (серийный номер) во флеш роутера; если флешка
# поменялась - предупреждение: флешка неизвестна, была такая-то, поставлена эта; использовать ли эту флешку или нет»): the IDENTITY of the
# stick the module uses - the USB serial (sysfs `serial` of the USB device above the disk), vendor / model, the disk size, the file
# system UUID and label - kept on the router flash (<conf>/usb-stick.json, written only when it changes). The first stick is adopted
# silently (a stick already in use after the upgrade too). Another stick (another serial; the same serial with another UUID = formatted
# again elsewhere; a stick without a serial: UUID + size + model, a «weak» identity) is NOT used - no write, no check (fsck) - until the
# owner chooses on the page: «Использовать эту флешку» (its identity is saved, it is taken as usual) or «Не использовать» (refused until it
# is removed). VPN-OWN-413 once per inserted stick (the page and Telegram show the last 4 characters of a serial only). «Забыть флешку»
# clears the identity: the next stick is adopted and said once (VPN-OWN-414 do=adopt). The setting usb_warn_new (default 1) off = any
# stick is adopted silently (as before).
STICK_FILE = 'usb-stick.json'  # <conf>: {v, serial, vendor, model, size_mb, uuid, label, weak, seen (YYYY-MM-DD)} | {v, forgot: 1}
UNKNOWN_FILE = 'usb-unknown.json'  # <ram>: the unknown stick waiting for the owner {token, dev, key, new, was, ident}
REFUSED_FILE = 'usb-refused.json'  # <ram>: {dev: identity key} - refused until that stick is removed
STICK_POKE = 'usb-stick-poke.json'  # <ram>: the owner's choice was saved - the writer looks again at once
STICK_V = 1
WARN_DEFAULT = 1
STICK_DO = ('accept', 'refuse', 'forget')


def _idtext(v, n):
    """A plain identity text: A-Z a-z 0-9 . _ - and single spaces, at most n characters ('' = unknown)."""
    t = ''.join(ch if ('a' <= ch <= 'z' or 'A' <= ch <= 'Z' or '0' <= ch <= '9' or ch in '._-') else ' '
                for ch in (v if isinstance(v, str) else ''))
    return ' '.join(t.split())[:n]


def parts_clean(x):
    """Critic -110 M-1: {partition number '1'..'99': file system UUID} of the stick's disk (plain values only)."""
    out = {}
    for k, v in (x.items() if isinstance(x, dict) else ()):
        if isinstance(k, str) and re.match(r'[1-9][0-9]?\Z', k) and isinstance(v, str) and _idtext(v, 40) == v and v:
            out[k] = v
    return out


def ident_make(serial, vendor, model, size_mb, uuid, label, parts=None):
    """The identity of a stick from what the writer read (sysfs, /proc/partitions, `block info`). Critic -110 M-1: the identity of a
    stick is its DISK (serial / size / model); parts = the UUIDs of ALL its partitions (only present when known) - a UUID only tells a
    partition formatted again from the same one."""
    s = _idtext(serial, 64)
    out = {'serial': s, 'vendor': _idtext(vendor, 32), 'model': _idtext(model, 32),
           'size_mb': size_mb if isinstance(size_mb, int) and not isinstance(size_mb, bool) and size_mb >= 0 else 0,
           'uuid': _idtext(uuid, 40), 'label': _idtext(label, 32), 'weak': 0 if s else 1}
    p = parts_clean(parts)
    if p:
        out['parts'] = p
    return out


def disk_parts(uuid_map, disk):
    """Critic -110 M-1: uuids() of `block info` -> {partition number: UUID} of one disk ('sda')."""
    out = {}
    for dev, u in (uuid_map or {}).items():
        m = re.match(r'/dev/(sd[a-z]+)([1-9][0-9]?)\Z', dev)
        if m and m.group(1) == disk:
            out[m.group(2)] = u
    return parts_clean(out)


def ident_clean(x):
    """A read identity (Python or Lua wrote it) -> a valid one or None."""
    if not isinstance(x, dict):
        return None
    out = ident_make(x.get('serial'), x.get('vendor'), x.get('model'), x.get('size_mb'), x.get('uuid'), x.get('label'), x.get('parts'))
    if isinstance(x.get('seen'), str) and re.match(r'[0-9]{4}-[0-9]{2}-[0-9]{2}\Z', x['seen']):
        out['seen'] = x['seen']
    return out


def stick_clean(x):
    """<conf>/usb-stick.json -> None (none / damaged: the next stick is adopted silently) | {'forgot': 1} | the identity."""
    if not isinstance(x, dict) or x.get('v') != STICK_V:
        return None
    if x.get('forgot') == 1:
        return {'forgot': 1}
    return ident_clean(x)


def ident_key(idn):
    """The full identity as one text (RAM only: it holds the whole serial)."""
    return '|'.join([idn['serial'], idn['uuid'], str(idn['size_mb']), idn['model'], idn['vendor']])


def ident_same(a, b):
    """The same stick (critic -110 M-1: the identity is the DISK). Both serials known -> the same serial; else (weak) the same size and
    model. Then the UUIDs: a partition number known in both = the same UUID (another = that partition formatted again elsewhere); no
    common number (an older record or one partition known) = one UUID of the stick in common (with a serial: or none known at all on a
    side; weak: or none known on both sides). Another partition of the SAME stick (HSKIT / HSDATA) is the same stick."""
    if a['serial'] and b['serial']:
        if a['serial'] != b['serial']:
            return False
    elif a['size_mb'] != b['size_mb'] or a['model'] != b['model']:
        return False
    pa, pb = a.get('parts') or {}, b.get('parts') or {}
    common = [n for n in pa if n in pb]
    if common:
        return all(pa[n] == pb[n] for n in common)
    ua = set(pa.values()) | ({a['uuid']} if a['uuid'] else set())
    ub = set(pb.values()) | ({b['uuid']} if b['uuid'] else set())
    if a['serial'] and b['serial']:
        return not ua or not ub or bool(ua & ub)
    return bool(ua & ub) or (not ua and not ub)


def ident_short(idn):
    """What the page / Telegram may show: vendor, model, size, label, the LAST 4 characters of the serial, weak, seen."""
    if not isinstance(idn, dict) or 'serial' not in idn:
        return None
    out = {'vendor': idn['vendor'], 'model': idn['model'], 'size_mb': idn['size_mb'], 'label': idn['label'],
           'sn': idn['serial'][-4:], 'weak': idn['weak']}
    if idn.get('seen'):
        out['seen'] = idn['seen']
    return out


def ident_text(idn):
    """One journal field value (no space): vendor/model/<size>MB/label/..<last 4 of the serial> ('-' for an unknown part)."""
    if not isinstance(idn, dict) or 'serial' not in idn:
        return None
    parts = [idn['vendor'], idn['model'], '%dMB' % idn['size_mb'] if idn['size_mb'] else '', idn['label'],
             '..' + idn['serial'][-4:] if idn['serial'] else 'weak']
    return '/'.join((p or '-').replace(' ', '_') for p in parts)


def stick_decide(known, idn, warn, prepared=None):
    """-> 'adopt' (no identity yet / the setting is off / the stick this writer prepared: saved silently) | 'adopt-said' (after «Забыть
    флешку»: saved and said once) | 'same' | 'unknown' (not used until the owner chooses). prepared: True (prepared_same matched) or the
    serial of the prepared stick."""
    if known is None:
        return 'adopt'
    if known.get('forgot') == 1:
        return 'adopt-said'
    if ident_same(known, idn):
        return 'same'
    if not warn or prepared is True or (isinstance(prepared, str) and prepared and idn['serial'] == prepared):
        return 'adopt'
    return 'unknown'


def prepared_same(prep, idn, disk):
    """Critic -110 M-1 (a): the stick this writer prepared («Подготовить флешку»: ident_make at that moment + 'disk'): its serial; a stick
    without a serial (weak) = the same disk name, size and model (its UUIDs are all new)."""
    if not isinstance(prep, dict) or not isinstance(idn, dict):
        return False
    if prep.get('serial'):
        return idn.get('serial') == prep['serial']
    return not idn.get('serial') and disk == prep.get('disk') and bool(disk) and idn.get('size_mb') == prep.get('size_mb') \
        and idn.get('model') == prep.get('model')


def uuids(text):
    """`block info` -> {'/dev/sda1': UUID} (plain UUIDs only)."""
    out = {}
    for line in (text or '').split('\n'):
        m = re.match(r'(/dev/sd[a-z]+[0-9]*):.*\bUUID="([A-Za-z0-9-]{1,40})"', line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def ident_view(x):
    """Coordinator (Nano, critic -110): what the page may get of a stored identity, whatever form the writer kept (the full identity with
    the whole serial, or ident_short's form with 'sn'): always ident_short (the LAST 4 characters of a serial only, no UUID) or None."""
    if not isinstance(x, dict):
        return None
    full = ident_clean(dict(x, serial=x.get('serial') if 'serial' in x else x.get('sn')))
    return ident_short(full) if full is not None else None


def unk_view(unk):
    """The unknown stick for the page: token and dev (plain forms only), new / was through ident_view, refused only as 1; never the
    identity key (serial|uuid|...) or a whole serial."""
    out = {}
    if isinstance(unk.get('token'), str) and re.match(r'[A-Za-z0-9]{1,24}\Z', unk['token']):
        out['token'] = unk['token']
    if isinstance(unk.get('dev'), str) and DEV.match(unk['dev']):
        out['dev'] = unk['dev']
    for k in ('new', 'was'):
        v = ident_view(unk.get(k))
        if v is not None:
            out[k] = v
    if unk.get('refused') in (1, True):
        out['refused'] = 1
    return out


def warn_setting(v):
    """usb_warn_new: 1 warn about a new stick (the default), 0 adopt any stick silently."""
    return 0 if v == 0 or v is False else 1
