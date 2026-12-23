# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Ф1: the plan EXECUTOR (the only part that changes the kernel). Lua twin: lua/ov_exec.lua.

- Every command is an argv list run without a shell; a secret (private key, preshared key) goes ONLY through stdin, it is
  resolved here from the import secrets at the moment of the call and never written to the journal, a log or an argv.
- The journal record {'journal', 'plan', 'target', 'prev', 'fail_closed', 'model'} is rewritten after EVERY step with the durable
  primitive (temporary file in the same directory -> write -> fsync -> rename -> fsync of the directory). Kernel plans keep
  their journal in RAM (our kernel objects die with the power, so a RAM journal and the kernel always agree, and the flash
  is not worn by a write per step); the GL hand-off (it changes flash) keeps its journal on flash with fsync.
- Waits: 'handshake' polls `wg show <dev> latest-handshakes` every 0.1 s; a peer is live ONLY when its handshake value
  GREW since the start of the wait (stage A, T5: no comparison with the wall clock - an NTP step can neither fake nor
  hide a handshake), or - for a route move onto a hot reserve - when the controller says the reserve is ready
  (wait_opts 'ready': its monotonic handshake age <= 180 s or its probe answered this tick). A required wait that times
  out fails the step -> rollback (lesson A-2: the traffic never moves to a server that did not answer). Stage A (T3):
  a failed wait reads the nft counters of the candidate endpoint (inbound UDP by length, before/after) and records the
  diagnosis code (silent / cookie / answer not for us / other) with the wait. 'gl-route' polls the GL client status.
- Stage A (T8): every command runs with WG_ENDPOINT_RESOLUTION_RETRIES=0 (insurance: wg never resolves a name for 72 s).
- A failed step: the journal goes ROLLING-BACK and the undo list of ov_journal.rollback runs in reverse order; an undo that
  is not idempotent (`ip rule add` after a failed `ip rule del`) runs only when the kernel shows the rule gone.
- resume(): the process died mid-plan in this boot (VPN-OWN-037): read the LIVE kernel, build the plan again towards the
  journal's target (APPLYING) or back to the previous committed state (ROLLING-BACK) and finish - never «give up» (B-3).
Lab hooks (only when <conf>/lab-hooks-allowed exists - never on a router): OV_LAB_FAULT='<n>:before|after' makes step n
fail without/after running it; OV_LAB_KILL_AFTER='<n>' kills the process with SIGKILL right after step n ran, before the
journal records it (the worst moment)."""
import errno
import json
import os
import stat
import re
import signal
import subprocess
import sys
import time

import ov_codes
import ov_health
import ov_import
import ov_journal
import ov_kernel
import ov_plan
import ov_stops as S

SESSION = 180
ENV = {'WG_ENDPOINT_RESOLUTION_RETRIES': '0'}
POLL = 0.1
CMD_TIMEOUT = S.val('cmd_timeout')  # a12-73: from ov_stops
# a72d O4: GL's own service commands are slow (stage V 24.11: `/etc/init.d/vpn-client start` took 49 s, the 10 s deadline killed it:
# VPN-OWN-038 -> 139, the return to GL never passed). The GL restore/hand-off steps (vpn-client start/stop/enable/disable, ifup/ifdown,
# `ubus call network.interface.* up|down`) get GL_CMD_TIMEOUT; everything else keeps CMD_TIMEOUT. One place for the plan steps, their
# undo steps (rollback) and the watchdog (it runs the same restore).
GL_CMD_TIMEOUT = S.val('gl_cmd_timeout')


def cmd_timeout(argv):
    """The deadline of a command in seconds (argv list)."""
    a = [x for x in argv if isinstance(x, str)]
    if not a:
        return CMD_TIMEOUT
    if a[0] in ('/etc/init.d/vpn-client', '/etc/init.d/network', '/sbin/ifup', '/sbin/ifdown', 'ifup', 'ifdown'):
        return GL_CMD_TIMEOUT
    if a[0] == 'ubus' and len(a) >= 4 and a[1] == 'call' and a[2].startswith('network.interface.') and a[3] in ('up', 'down'):
        return GL_CMD_TIMEOUT
    if a[0] == 'sh' and len(a) >= 3 and a[1] == '-c' and ov_plan.GL_RTP in a[2]:  # a12-72e: GL's route policy (rtp2.sh waits up to 30 s for its lock)
        return GL_CMD_TIMEOUT
    return CMD_TIMEOUT
# a72c B6: GL 4.11.0 / OpenWrt 21.02 has NO /dev/stdin (stage V on the MT3000: `nft -f /dev/stdin` / `wg set ... /dev/stdin` fail).
# A plan argv keeps the token STDIN_REF where a command reads a file that must hold the step's stdin text; the executor puts
# that text into a file of the 0700 run directory (created 0600, never an argv value) and removes it right after the command.
STDIN_REF = '/dev/stdin'

# a12-104 (stand -102, bridge on: the Lua daemon died at every kick of a WireGuard handshake with «ov_exec: unsafe command argument» and no
# hint at the command -> procd crash loop -> the watchdog returned to GL). The Lua twin builds a shell line and single-quotes every argument,
# so it refuses an argument that is not a string or holds a NUL, a newline or a single quote. The reference refuses the same arguments (an
# argv that works only here must fail the twin tests, not the router): the command is not run, VPN-OWN-383 names the argument (index,
# kind, why, the first bad character, a sanitised preview) and the caller, and run() returns 126 - the step / action fails like any refused
# command (its plan rolls back), the daemon lives on.
ARGV_REFUSED = 'ov_exec: unsafe command argument'
PREVIEW = 40


class ArgvRefused(ValueError):
    """An argument refusal raised (the Lua twin's shq of its own helper paths; the daemon tick says it and lives on). Its text starts with
    ARGV_REFUSED."""
_KEYLIKE = re.compile(r'[A-Za-z0-9+/]+=?')
_UNPRINT = re.compile(r"[^\x20-\x26\x28-\x7e]")


def _kind(a):
    """The Lua type name of a value (twin-identical): string | number | boolean | nil | table | other."""
    if isinstance(a, str):
        return 'string'
    if isinstance(a, bool):
        return 'boolean'
    if isinstance(a, (int, float)):
        return 'number'
    if a is None:
        return 'nil'
    if isinstance(a, (list, tuple, dict)):
        return 'table'
    return 'other'


def preview(a, secrets=None):
    """A sanitised preview of a refused argument: a secret value of the module -> @secret, a WireGuard-like key (43+ base64 characters)
    -> @key, every character outside printable ASCII and the quote -> ?, at most PREVIEW characters."""
    if isinstance(a, bool) or not isinstance(a, (str, int, float)):
        return _kind(a)
    if not isinstance(a, str):
        v = '%d' % a if isinstance(a, int) or float(a).is_integer() else repr(float(a))
        return re.sub(r'[^A-Za-z0-9.\-+]', '?', v)[:PREVIEW]
    for v in (secrets or {}).values():
        if isinstance(v, str) and len(v) >= 6 and v in a:
            return '@secret'
    x = _KEYLIKE.sub(lambda m: '@key' if len(m.group(0)) >= 43 else m.group(0), a)
    return _UNPRINT.sub('?', x)[:PREVIEW]


def argv_problem(argv, secrets=None):
    """argv -> None | {i, kind, why, at, preview} (i and at 1-based like the Lua twin): why = list (not a list) | type (not a string) |
    nul | newline | quote."""
    if not isinstance(argv, (list, tuple)):
        return {'i': 0, 'kind': _kind(argv), 'why': 'list', 'at': None, 'preview': preview(argv, secrets)}
    for i, a in enumerate(argv, 1):
        if not isinstance(a, str):
            return {'i': i, 'kind': _kind(a), 'why': 'type', 'at': None, 'preview': preview(a, secrets)}
        m = re.search("[\x00\n']", a)
        if m:
            c = m.group(0)
            return {'i': i, 'kind': 'string', 'why': 'nul' if c == '\x00' else ('newline' if c == '\n' else 'quote'),
                    'at': m.start() + 1, 'preview': preview(a, secrets)}
    return None


def caller_of(depth=2):
    """«file.py:line» of the first frame outside ov_exec, counted from the caller of this function."""
    try:
        f = sys._getframe(depth)
    except ValueError:
        return '?'
    for _ in range(8):
        if f is None:
            break
        name = os.path.basename(f.f_code.co_filename)
        if name != 'ov_exec.py':
            return '%s:%d' % (name, f.f_lineno)
        f = f.f_back
    return '?'


def argv_message(pr, argv, caller):
    """One line (the log): the refusal, the argument, the command's first word and the caller."""
    first = preview(argv[0]) if isinstance(argv, (list, tuple)) and argv and isinstance(argv[0], str) else '-'
    return '%s #%d (%s, %s%s) [%s] cmd=%s caller=%s' % (ARGV_REFUSED, pr['i'], pr['kind'], pr['why'],
                                                       (' at %d' % pr['at']) if pr['at'] else '', pr['preview'] or '', first, caller or '?')


def C(key):
    return ov_codes.code(key)


# ---------------------------------------------------------------------------------------------------------------------
# durable files
# ---------------------------------------------------------------------------------------------------------------------

def sync_dir(d):
    """a12-103 flash: the directory entry (a rename / a removal) on flash. POSIX only (a directory cannot be opened on Windows: PC tests)."""
    if os.name != 'posix':
        return
    dfd = os.open(d or '.', os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


# a12-107 (stand -105 E4, 29.11: a power cut left the UBIFS overlay with a dead directory entry, the kernel switched the whole overlay
# read-only at every boot; every flash write of the module failed - the journal (VPN-OWN-382), the walk memory (336) - the daemon
# crash-looped and the watchdog's returns to GL failed too): THE READ-ONLY FLASH. Once a flash write meets EROFS (errno 30) or the mount
# table shows /overlay read-only, this process keeps working from RAM: every flash write of write_bytes / replace_durable /
# remove_durable goes to a RAM shadow <ram>/flash-ro/<the absolute path> (a removal leaves a «gone» mark there), and read_json /
# read_file read the shadow first - the module's own state stays consistent in this boot, nothing is written to flash, nothing raises.
# A reboot (RAM gone) reads the flash as it was. The init and the watchdog read the shadow of mode.json / the hold mark first while
# <ram>/flash-ro.json exists (critic 107 M-3: every process of the boot sees one state). FLASH_RO['ram'] = the module's RAM dir (set by ov_main.App; None = no shadow: the error
# is raised as before), FLASH_RO['hook'] = called once with the reason when this process enters the state (ov_main says VPN-OWN-388).
FLASH_RO = {'on': False, 'why': None, 'ram': None, 'hook': None}
RO_DIR = 'flash-ro'
RO_GONE = '.ro-gone'
MOUNTS = '/proc/mounts'  # tests point it at a fixture


def erofs(e):
    """True for a «read-only file system» error: an OSError with errno 30, or its text (the Lua twin sees only the text)."""
    if isinstance(e, OSError) and e.errno == errno.EROFS:
        return True
    return 'Read-only file system' in str(e)


def mounts_ro(text):
    """/proc/mounts text -> True (the overlay's upper filesystem /overlay is mounted read-only), False (read-write), None (no /overlay
    line: not an OpenWrt overlay root). The last line of /overlay wins (a remount stacks)."""
    got = None
    for line in (text if isinstance(text, str) else '').splitlines():
        f = line.split()
        if len(f) >= 4 and f[1] == '/overlay':
            got = 'ro' in f[3].split(',')
    return got


def ro_enter(why):
    """Enter the read-only flash state for this process -> True on the first call (the hook runs once), False when already in it."""
    if FLASH_RO['on']:
        return False
    FLASH_RO['on'], FLASH_RO['why'] = True, why
    h = FLASH_RO.get('hook')
    if h is not None:
        try:
            h(why)
        except Exception:  # noqa: BLE001 - the hook never breaks the write that found the state
            pass
    return True


def ro_path(path):
    """The RAM shadow of a flash path while the flash is read-only; None = the state is off, no RAM dir is set, or the path is in the
    module's RAM dir (its own RAM files are written as before)."""
    ram = FLASH_RO.get('ram')
    if not FLASH_RO['on'] or not ram:
        return None
    a, r = os.path.abspath(path), os.path.abspath(ram)
    if a == r or a.startswith(r.rstrip(os.sep) + os.sep):
        return None
    return os.path.join(r, RO_DIR, os.path.splitdrive(a)[1].lstrip('/\\'))


def _ro_gone(sh):
    return os.path.exists(sh + RO_GONE)


RO_UNDO = []  # a13-149 (Codex 149 #4): [(shadow, its bytes | None, its «gone» mark)] before each shadow write since ro_undo_arm()


def ro_undo_arm():
    """a13-149: an owner's save begins (ov_main.owner_write_refused) - what it puts into the RAM shadow can be taken back (ro_undo). Armed only
    while the flash still looks writable: the module's own runtime writes are never collected."""
    RO_UNDO[:] = [None]


def _ro_note(sh):
    if not RO_UNDO or any(x is not None and x[0] == sh for x in RO_UNDO):
        return
    try:
        with open(sh, 'rb') as f:
            old = f.read()
    except OSError:
        old = None
    RO_UNDO.append((sh, old, _ro_gone(sh)))


def ro_undo():
    """The shadow as it was at ro_undo_arm(): the files read as on flash again."""
    todo, RO_UNDO[:] = [x for x in RO_UNDO if x is not None], []
    for sh, old, gone in reversed(todo):
        for p, data in ((sh, old), (sh + RO_GONE, b'' if gone else None)):
            try:
                if data is None:
                    os.remove(p)
                else:
                    _write_bytes(p, data, False)
            except OSError:
                pass


def _ro_write(sh, data, mode):
    _ro_note(sh)
    _write_bytes(sh, data, False, mode)
    try:
        os.remove(sh + RO_GONE)
    except OSError:
        pass


def _ro_mark_gone(sh):
    _ro_note(sh)
    try:
        os.remove(sh)
    except OSError:
        pass
    _write_bytes(sh + RO_GONE, b'', False)


def write_bytes(path, data, sync=True, mode=0o600, tmp=None):
    """a12-107: a flash write (sync) while the flash is read-only goes to the RAM shadow (ro_path); EROFS met here enters that state and
    the same write goes to the shadow (only when a RAM dir is set). Else THE durable write (_write_bytes)."""
    if sync:
        sh = ro_path(path)
        if sh is not None:
            return _ro_write(sh, data, mode)
    try:
        return _write_bytes(path, data, sync, mode, tmp)
    except OSError as e:
        if not (sync and FLASH_RO.get('ram') and ro_cause(e, path)):
            raise
        ro_enter('write')
        sh = ro_path(path)
        if sh is None:
            raise
        return _ro_write(sh, data, mode)


def ro_cause(e, path):
    """a12-107 (critic 107 MEDIUM-2): is a failed flash write the read-only flash? EROFS itself, or - the directory of the file does not exist
    and could not be created - the mount table showing /overlay read-only (the Lua twin's `mkdir -p` cannot tell its errno; both twins
    decide alike)."""
    if erofs(e):
        return True
    if os.path.isdir(os.path.dirname(path) or '.'):
        return False
    try:
        with open(MOUNTS) as f:
            return mounts_ro(f.read()) is True
    except OSError:
        return False


def _write_bytes(path, data, sync=True, mode=0o600, tmp=None):
    """THE durable write of the module (a12-103 flash, one helper for every file): a temporary file in the same directory -> every byte
    written -> fsync of the file -> size checked -> rename -> fsync of the directory. A reader (and a boot after a power cut at ANY
    moment) sees the old or the new complete file, never a torn one (UBIFS: data not synced before a rename may be lost while the rename
    survives - an empty file). sync=False (RAM files): the same atomic rename without the fsyncs. tmp = a fixed temporary name in the same
    directory (None = `.<name>.<pid>.pending`)."""
    d = os.path.dirname(path) or '.'
    os.makedirs(d, mode=0o700, exist_ok=True)
    tmp = tmp or os.path.join(d, '.%s.%d.pending' % (os.path.basename(path), os.getpid()))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        # Opus 22.11 OP-M7: every byte must be written (a full flash may take only a part, os.write returns the count) and
        # the size on disk must match BEFORE the rename: a truncated file never replaces a whole one
        off = 0
        while off < len(data):
            n = os.write(fd, data[off:])
            if n <= 0:
                raise OSError(errno.ENOSPC, 'short write')
            off += n
        if sync:
            os.fsync(fd)
        if os.fstat(fd).st_size != len(data):
            raise OSError(errno.EIO, 'size mismatch')
        if hasattr(os, 'fchmod'):
            os.fchmod(fd, mode)  # the mode exactly (the umask never narrows an init script or a cron file)
    except BaseException:
        os.close(fd)
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    os.close(fd)
    os.replace(tmp, path)
    if sync:
        sync_dir(d)


def write_json(path, obj, sync=True, mode=0o600):
    """Atomic: a reader sees the old or the new complete file; with sync=True both the file and the rename are on flash
    before return (power cut at any moment). a12-103 flash: through write_bytes."""
    write_bytes(path, json.dumps(obj, sort_keys=True, separators=(',', ':')).encode('utf-8'), sync, mode)


def _ro_replace(src, dst):
    """a12-107: replace_durable in the RAM shadow (the read-only flash): the shadow of src (or the flash file itself) -> the shadow of dst."""
    ss, ds = ro_path(src), ro_path(dst)
    if ss is None or ds is None or _ro_gone(ss):
        return False
    _ro_note(ds)
    _ro_note(ss)
    if os.path.exists(ss):
        os.makedirs(os.path.dirname(ds), mode=0o700, exist_ok=True)
        os.replace(ss, ds)
    else:
        try:
            with open(src, 'rb') as f:
                data = f.read()
        except OSError:
            return False
        _write_bytes(ds, data, False)
    try:
        os.remove(ds + RO_GONE)
    except OSError:
        pass
    _ro_mark_gone(ss)
    return True


def replace_durable(src, dst):
    """a12-103 flash: os.replace + fsync of the directory: after a power cut the old name never comes back. -> True | False (no src).
    a12-107: in the RAM shadow while the flash is read-only (EROFS here enters that state)."""
    if ro_path(dst) is not None:
        return _ro_replace(src, dst)
    try:
        os.replace(src, dst)
    except OSError as e:
        if erofs(e) and FLASH_RO.get('ram'):
            ro_enter('rename')
            return _ro_replace(src, dst)
        return False
    try:
        sync_dir(os.path.dirname(dst) or '.')
    except OSError:
        pass
    return True


def remove_durable(path):
    """a12-103 flash: os.remove + fsync of the directory: a removed mark (a hold, a pending off, an orphan block, a spent GL copy) never
    comes back after a power cut. -> True (removed) | False (it was not there). a12-107: while the flash is read-only the removal is a
    «gone» mark in the RAM shadow (EROFS here enters that state)."""
    if ro_path(path) is not None:
        return _ro_remove(path)
    try:
        os.remove(path)
    except OSError as e:
        if erofs(e) and FLASH_RO.get('ram'):
            ro_enter('remove')
            return _ro_remove(path)
        return False
    try:
        sync_dir(os.path.dirname(path) or '.')
    except OSError:
        pass
    return True


def _ro_remove(path):
    sh = ro_path(path)
    if sh is None:
        return False
    was = not _ro_gone(sh) and (os.path.exists(sh) or os.path.exists(path))
    _ro_mark_gone(sh)
    return was


def ro_exists(path):
    """a12-107: does the file exist as this process sees it (the RAM shadow first while the flash is read-only)? Every check of a module
    file on flash goes through it (critic 107 M-3)."""
    sh = ro_path(path)
    if sh is not None:
        if _ro_gone(sh):
            return False
        if os.path.exists(sh):
            return True
    return os.path.exists(path)


def ro_read_path(path):
    """a12-107 (critic M-3): the path to open for reading a module file on flash - its RAM shadow while the flash is read-only, a name
    that does not exist for a removed one, else the path itself."""
    sh = ro_path(path)
    if sh is None:
        return path
    if _ro_gone(sh):
        return sh + RO_GONE + '.missing'
    return sh if os.path.exists(sh) else path


def ro_listdir(d):
    """a12-107 (critic M-3): os.listdir of a module directory on flash as this process sees it: the flash names without the removed ones
    plus the RAM shadow's own (raises OSError like os.listdir when neither exists)."""
    sh = ro_path(d)
    try:
        names = set(os.listdir(d))
        found = True
    except OSError:
        names, found = set(), False
    if sh is not None and os.path.isdir(sh):
        found = True
        here = os.listdir(sh)
        gone = {n[:-len(RO_GONE)] for n in here if n.endswith(RO_GONE)}
        names = (names - gone) | {n for n in here if not n.endswith(RO_GONE) and n not in gone}
    if not found:
        raise FileNotFoundError(d)
    return sorted(names)


def ro_said(ram):
    """a12-107 (critic L-8): one process of the boot says VPN-OWN-388 - the first to create <ram>/flash-ro.said (mkdir is atomic)."""
    try:
        os.mkdir(os.path.join(ram, 'flash-ro.said'))
        return True
    except FileExistsError:
        return False
    except OSError:
        return True


PENDING_AGE = 60  # s: a temporary file younger than this may belong to a write running now (another process)


def pending_name(n):
    """A temporary file name of a module writer: `.<name>.<n>.pending` (write_bytes, Lua `.<name>.<pid>-<t>-<n>.pending`) or
    `<name>.pending` (the older writers)."""
    return isinstance(n, str) and n.endswith('.pending') and len(n) > len('.pending')


def pending_sweep(d, now=None, age=PENDING_AGE):
    """a12-103 flash: the temporary files a power cut left in the directory d (and its subdirectories) older than `age` s are removed (they
    are never read: the real file is the old or the new complete one). -> sorted names removed (relative to d). The boot calls it
    (VPN-OWN-381)."""
    now = time.time() if now is None else now
    out = []
    for top, dirs, files in os.walk(d):
        dirs.sort()
        for n in sorted(files):
            if not pending_name(n):
                continue
            path = os.path.join(top, n)
            try:
                st = os.lstat(path)
                if now - st.st_mtime < age:
                    continue
                os.remove(path)
            except OSError:
                continue
            out.append(os.path.relpath(path, d).replace(os.sep, '/'))
    if out:
        try:
            sync_dir(d)
        except OSError:
            pass
    return sorted(out)


RPC_IN_AGE = 120  # s: an rpcd request file older than this belongs to no live call (LuCI gives a call 20 s, rpcd at most 60 s)


def rpc_in_sweep(d, now=None, age=RPC_IN_AGE):
    """Security review 111 L-4: the request files rpcd's plugin made in d (`rpc-in.XXXXXX`, mktemp, 0600) and left behind when rpcd ended
    the call by its time limit (the plugin's `rm` never ran) older than `age` s are removed: they can hold a PIN, an OpenVPN login or the
    private key of a .conf. Only the top level of d, only regular files named rpc-in.*, never through a link. -> how many were removed."""
    now = time.time() if now is None else now
    n = 0
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return 0
    for name in names:
        if not name.startswith('rpc-in.') or len(name) > 64:
            continue
        path = os.path.join(d, name)
        try:
            st = os.lstat(path)
            if not stat.S_ISREG(st.st_mode) or now - st.st_mtime < age:
                continue
            os.remove(path)
            n += 1
        except OSError:
            continue
    return n


CMD_LEFT_AGE = 3600  # s: longer than any deadline of Ctx.run (the longest is 600 s; the watcher kills the command even without its parent)
_CMD_LEFT = re.compile(r'\.cmd-([0-9]{1,10})-[0-9-]{1,40}\.(?:in|out|err|to)\Z')


def cmd_sweep(d, now=None, age=CMD_LEFT_AGE):
    """a13-149 (self-audit 22.12 C1: 32 files of 5 days in the RAM dir): the files of one command (.cmd-<pid>-<time>-<n>.in / .out / .err / .to,
    Ctx.run of the Lua twin) stay when the process was killed before it removed them. Removed: only when that process is gone AND the
    file was not written for `age` s. Only the top level of d, only regular files, never through a link. -> how many were removed."""
    now = time.time() if now is None else now
    n = 0
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return 0
    for name in names:
        m = _CMD_LEFT.match(name)
        if m is None or os.path.exists('/proc/%s' % m.group(1)):
            continue
        path = os.path.join(d, name)
        try:
            st = os.lstat(path)
            if not stat.S_ISREG(st.st_mode) or now - st.st_mtime < age:
                continue
            os.remove(path)
            n += 1
        except OSError:
            continue
    return n


# A81-06 (Fable review of -81, reproduced): the file contract between the twins. A router switches twins (the Lua daemon writes, the
# Python RPC fallback reads; python3 installed / removed; a package upgrade), so every state file one twin writes must read the same in the
# other. Lua-cjson cannot tell an empty list from an empty object and writes `{}`; the Lua readers accept both (type 'table'), the Python
# readers check `list`: the Lua copy of GL with no client up (`"up":{}`) was «damaged» for Python (VPN-OWN-028 on the return button). A
# null is omitted by Lua (strip): the Python readers use .get for every key that may be null. Key order and the number form (cjson %.14g:
# 5.0 -> 5) are not part of the contract. read_json therefore turns `{}` back into `[]` for the keys that hold lists in the module's
# files - TWIN_LISTS (key names anywhere in the file; no key name of these files holds an object anywhere: test_ov_a82m checks the
# classification of every file the module reads and the round trip through the Lua writer in both directions). A Python-written file
# is unchanged by it (an empty list is already `[]`, an empty object stays `{}`).
_TWIN_MODEL = frozenset(('address', 'channels', 'countries', 'dns', 'identities', 'members', 'notes', 'openvpn', 'other', 'removed',
                         'servers', 'tunnels', 'wait', 'keyless', 'proven'))  # a12-111 mt6000fit: + the entries waiting for the proof
_TWIN_PLAN = frozenset(('address', 'any_of', 'argv', 'blackholes', 'holes', 'ifaces', 'lanes', 'links', 'local', 'ok_rc', 'owned',
                        'peers', 'routes', 'rules', 'steps'))
_TWIN_GL = frozenset(('clients', 'links', 'up', 'rules', 'lan'))
TWIN_LISTS = {
    'model.json': _TWIN_MODEL,
    'gl-backup.json': _TWIN_GL, 'gl-backup.2.json': _TWIN_GL, 'gl-backup.prev.json': _TWIN_GL,
    'journal.json': _TWIN_PLAN | _TWIN_MODEL, 'gl-journal.json': _TWIN_PLAN | _TWIN_MODEL, 'state.json': _TWIN_PLAN,
    'settings.json': frozenset(('wan_targets', 'probe_targets', 'dns_servers', 'local_ifaces', 'block_steps', 'direct_ifaces')),
    'gl-takeover.json': frozenset(('failed', 'kept', 'unread')),  # a12-84: + the last family read (F84-06)
    'gl-family-said.json': frozenset(('kept', 'unread')),  # a12-84 F84-03 / F84-08
    'core.json': frozenset(('channels', 'tunnels', 'trans')),  # a12-108: the one published state of the daemon (ov_usb.CORE)
    'netwd.json': frozenset(('chain',)),
    'notices.json': frozenset(('items',)),
    'ovpn-acct.json': frozenset(('hosts',)),
    'ovpn-logins.json': frozenset(('logins',)),
    'ovpn.json': frozenset(('next', 'now')),
    'edit-last.json': frozenset(('leaving', 'notes', 'results')),
    'gl-hold.json': frozenset(('devs',)),  # owner 26.11 (14): the held block
    'gl-ovpn-cool.json': frozenset(('hosts',)),  # a12-97 C1/C2: the hosts GL's OpenVPN client just left (ov_main.GL_COOL_FILE)
    'transitions.json': frozenset(('recent',)),  # a12-82: the transition statistics (ov_trans; 'kinds' is an object)
    # a12-98 G-04: the snapshot «GL before» (ov_main.BEFORE_FILE; 'tables' is an object)
    'gl-before.json': frozenset(('iprules', 'fw', 'svc', 'dns', 'netrules', 'up')),
    'gl-before.prev.json': frozenset(('iprules', 'fw', 'svc', 'dns', 'netrules', 'up')),
    # a12-100: the second look of the check (ov_main.SETTLE_FILE): the items still different + the snapshot «before» ('tables' is an object)
    'gl-settle.json': frozenset(('items', 'iprules', 'fw', 'svc', 'dns', 'netrules', 'up')),
    # a12-103: the watch of GL's LAN clients after the return (ov_main.LAN_WATCH_FILE; 'rec' / its 'prog' are objects)
    'gl-lan-watch.json': frozenset(('devs',)),
    # a12-103: the hosts of our running OpenVPN processes on flash (ov_main.LIVE_FILE: a boot finds an interrupted session)
    'ovpn-live.json': frozenset(('hosts',)),
    # a12-103 flash: the transition journal on flash (ov_tlog; 'open' is an object of records, the records hold no list)
    'trans-log.json': frozenset(('done',)),
    # a12-108 fw: the firmware compatibility record (ov_main.FW_STATE; 'facts' / 'prev' / 'allow' are objects)
    'fw-compat.json': frozenset(('why', 'changed', 'firmware', 'vpn_client_sha256')),
    # a12-110 news: the news copy in RAM and on flash (ov_news; 'latest' / 'etag' / every item's 'text' are objects)
    'news.json': frozenset(('items',)),
    # critic -110 M-2: the boot «dirty» lines of the stick partitions not used yet (ov_usb.KSCAN_FILE)
    'usb-kscan.json': frozenset(('devs',)),
    # a12-111 stick trust (ov_stick): the reset code times (RAM), the history of the sticks (flash), the owner's Telegram answers (RAM)
    'usb-pin-reset.json': frozenset(('times',)), 'usb-stick-hist.json': frozenset(('items',)), 'tg-in.json': frozenset(('items',)),
    'secrets.forget.json': frozenset(('keys',)),  # security review 111 L-6: the removal journal of store_write (flash)
}
TWIN_LISTS_RE = ((re.compile(r'netwd-[A-Za-z0-9-]+\.json\Z'), frozenset(('klog',))),
                 (re.compile(r'upload-[0-9a-f]+\.json\Z'), frozenset(('address',))))
TWIN_TOP_LIST = frozenset(('stops.json', 'spawned.json', 'spawned-settle.json', 'spawned-lanwatch.json', 'daemon-start.json', 'news-spawned.json',
                           'tput-spawned.json', 'prove-spawned.json', 'loss-spawned.json'))  # a12-112 loss: + loss-spawned (tests); a12-100: + spawned-settle (tests)  # the whole file is a list
TWIN_MAP_LISTS = {'ovpn.json': frozenset(('held', 'soft')), 'ping.json': None, 'ovpn-need.json': frozenset(('wait',))}  # a12-111 onesession: + ovpn-need  # objects whose every value is a list (None = the file)
# the other JSON files of the module (test_ov_a82m fails on a file in none of these sets): PLAIN = no list anywhere (scalars / objects);
# DAEMON = written and read back by the controller daemon only (always the Lua twin on the router: the init runs ov_main.lua) - the
# Python RPC fallback shows them through readers that take {} as an empty list (ov_servers._list / _set, .get(...) or [])
TWIN_PLAIN = frozenset(('model-restored.json', 'rid.json',  # a13-137 O15: the request ids of the one command entry {rid: {t, ans}}
  # a12-111 serverlist: the VPN-OWN-693 mark {from, rev}
                        'mode.json', 'manual.json', 'secrets.json', 'secrets.prev.json', 'heartbeat.json', 'guard.json', 'fw-backend.json', 'ovpn-caps.json',
                        'gl-sync.json', 'refresh.json', 'restore-tries.json', 'enable-op.json', 'restore-op.json', 'enable.json',
                        'restore.json', 'gl-profiles.json', 'rpc-lua.json', 'lanefill.json', 'lanedns.stat', 'proof.json',
                        'proof-countries.json',  # a12-111 mt6000fit: the NordVPN country / city ids (RAM; {map: {code: id}})
                        'gate-allow.json', 'gl-hold-last.json', 'off-pending.json', 'off-result.json', 'off-fail.json',  # a95: + the off marker files
                        'rearm.json',  # a12-97: the watchdog's new start of the service (n, why)
                        'ovpn-closed.json',  # a12-111 sessgap: the exit of each account's last OpenVPN process (RAM; {boot, closed: {key: t}})
                        'gl-hold-raise.json',  # a12-98 G-02: the hold's raise timer (at, n)
                        'usb.json',  # a12-107 usb: the stick state the status shows (disks: the readers take {} as none)
                        'usb-cmd.json', 'usb-d.json', 'usb-prepare.json',  # a12-107 / a12-108: the daemon <-> writer files
                        'usb-pwr.json',  # a12-109: the USB power control value the writer changed {path, prev}
                        'usb-fsck.json',  # 30.11 a12-110: the check of a dirty stick {devs: {sda1: {n}}, run}
                        't.json',  # critic -110 M-6: <ram>/news-run/t.json - the time of the one news fetch's claim
                        'usb-stick.json', 'usb-unknown.json', 'usb-refused.json', 'usb-stick-poke.json',  # 30.11 a12-110: the stick identity
                        'usb-trust.json', 'usb-pin.json', 'usb-stick-key.json', 'tg-ask.json', 'usb-eject.json',  # a12-111 stick trust (ov_stick)
                        'ovpn-linger.json',  # a12-103: the one retry after a boot that interrupted our OpenVPN session (at, used)
                        'flash-ro.json',  # a12-107: the read-only flash found in this boot (t, why, pid)
                        'fw-upgrade.json', 'fw-upgrade.prev.json',  # a12-108 fw: the init's record of the pre-upgrade return (fw_prepare)
                        'alive.json', 'boottl.json',
                        'usb-mirror.json',  # a13-119: the stick base the full journal reads {base} (the RPC only reads it)
                        'trans-reset.json',  # a13-119: the request of «Сбросить» in the transitions {t}
                        'news-state.json', 'news-told.json'))  # a12-110 news: the fetch state (RAM), the last version told (flash)  # a12-108 tg: the alive stamp on flash, the boot timeline (ov_boottl; 'ch' is an object)
TWIN_DAEMON = frozenset(('core-state.json',  # a13-137: the ONE state of the page (ov_state; written by the daemon, read by ownvpn_state)
                         'ready.json',  # a13-137 stage 5: the readiness map (ov_online.view; items may be {} from Lua, ov_state takes a non-list as none)
                         'ctl.json', 'health.json', 'rank.json', 'lanedns.json', 'ovpn-hosts.json',  # a12-95 F95G-06: + the executor's host memory
                         'walk-state.json', 'walk-meta.json',  # a12-96: the walk memory on flash + its RAM meta (ov_persist; empty lists never written)
                         'loss.json',  # a12-112 loss: the background loss round's result (hosts {ip: [loss, rtt, t]}; an empty map may be {} from Lua)
                         'netloss.json', 'netloss-hist.json',  # a12-111 stick week: the loss recorder (lists may be {} from Lua; the readers take it)
                         'follow.json',  # a13-128: the lanes riding the pair's carrier {t, rows: [...]} (rows may be {} from Lua; follow_read takes a non-list as none)
                         'egress.json'))  # a12-97: the carriers for the product's Telegram (devs may be {} from the Lua twin; every reader takes a non-list as none)


def twin_norm(name, obj):
    """A81-06: the value of the state file `name` (basename) as the Python twin writes it (see TWIN_LISTS)."""
    if name in TWIN_TOP_LIST:
        return [] if obj == {} else obj
    maps = TWIN_MAP_LISTS.get(name, ())
    if maps is None:
        return {k: ([] if v == {} else v) for k, v in obj.items()} if isinstance(obj, dict) else obj
    keys = TWIN_LISTS.get(name)
    if keys is None:
        keys = next((k for r, k in TWIN_LISTS_RE if r.match(name)), None)
    if not keys and not maps:
        return obj

    def fix(o):
        if isinstance(o, list):
            return [fix(x) for x in o]
        if not isinstance(o, dict):
            return o
        out = {}
        for k, v in o.items():
            if keys and k in keys and v == {}:
                out[k] = []
            elif maps and k in maps and isinstance(v, dict):
                out[k] = {h: ([] if x == {} else fix(x)) for h, x in v.items()}
            else:
                out[k] = fix(v)
        return out
    return fix(obj)


def read_json(path):
    """-> object | None (missing) | False (damaged: a known state, never an exception). A81-06: as the Python twin writes it.
    a12-107: the RAM shadow first while the flash is read-only (a «gone» mark = missing)."""
    sh = ro_path(path)
    if sh is not None:
        if _ro_gone(sh):
            return None
        if os.path.exists(sh):
            path = sh
    try:
        with open(path, 'rb') as f:
            return twin_norm(os.path.basename(path), json.loads(f.read().decode('utf-8')))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return False


# ---------------------------------------------------------------------------------------------------------------------
# context: the only door to the system (tests replace parts of it)
# ---------------------------------------------------------------------------------------------------------------------

def exit_code(rc):
    """Fable 22.11 F-M4 (the Lua twin's exit_code): None / not an int = 255 (never success); a process killed by a signal
    (negative returncode) = 128 + signal, like the shell reports it to the Lua twin."""
    if not isinstance(rc, int) or isinstance(rc, bool):
        return 255
    if rc < 0:
        return 128 + (-rc) % 128
    return rc


class Ctx:
    def __init__(self, conf, ram, secrets=None, log=None):
        self.conf = conf
        self.ram = ram
        self.secrets = secrets or {}
        self.lines = []
        self._log = log
        self.hooks = os.path.exists(os.path.join(conf, 'lab-hooks-allowed'))

    fw = 'nft'  # a72c B7: the firewall backend of the nat part: 'nft' | 'ipt' (ov_main sets it from the feature detection)
    LINES_MAX = 200  # Codex 22.11 M6: the in-memory log copy is bounded; the daemon sets lines_max = 0
    lines_max = None

    def run(self, argv, stdin=None, timeout=None, max_out=None):
        """argv list, no shell; stdin text or None -> (rc, stdout, stderr). max_out (Codex 22.11 M4): at most max_out+1
        bytes of stdout are read (a longer answer shows as len(out) > max_out; the process is killed)."""
        pr = argv_problem(argv, self.secrets)  # a12-104: refused before anything runs (the Lua twin's shell line), see argv_problem
        if pr is not None:
            where = caller_of(2)
            self.log(C('OWN-ARGV-REFUSED'), [['arg', pr['i']], ['kind', pr['kind']], ['why', pr['why']], ['at', pr['at']],
                                             ['preview', pr['preview']],
                                             ['cmd', preview(argv[0]) if isinstance(argv, (list, tuple)) and argv and isinstance(argv[0], str) else None],
                                             ['caller', where]])
            return 126, '', argv_message(pr, argv, where)
        if timeout is None:
            timeout = cmd_timeout(argv)
        if max_out is not None:
            return self._run_capped(argv, timeout, max_out)
        tmp = None
        try:
            if stdin is not None and STDIN_REF in argv:
                tmp = self._stdin_file(stdin)
                argv = [tmp if a == STDIN_REF else a for a in argv]
            r = subprocess.run(argv, input=(stdin or '').encode('utf-8'), stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, timeout=timeout, env=dict(os.environ, **ENV))
        except (OSError, subprocess.TimeoutExpired) as e:
            return 127, '', str(e)[:200]
        finally:
            if tmp is not None:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        return exit_code(r.returncode), r.stdout.decode('utf-8', 'replace'), r.stderr.decode('utf-8', 'replace')

    def _stdin_file(self, text):
        """a72c B6: the stdin text of a step in a 0600 file inside the 0700 run directory <ram>/tmp -> its path. The caller
        removes it right after the command (also when the command fails)."""
        d = os.path.join(self.ram, 'tmp')
        os.makedirs(d, mode=0o700, exist_ok=True)
        path = os.path.join(d, 'in-%d-%s' % (os.getpid(), os.urandom(6).hex()))
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            data = text.encode('utf-8')
            off = 0
            while off < len(data):
                off += os.write(fd, data[off:])
        except BaseException:
            os.close(fd)
            try:
                os.remove(path)
            except OSError:
                pass
            raise
        os.close(fd)
        return path

    def _run_capped(self, argv, timeout, max_out):
        try:
            p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 env=dict(os.environ, **ENV))
        except OSError as e:
            return 127, '', str(e)[:200]
        try:
            data = p.stdout.read(max_out + 1)
        finally:
            p.stdout.close()
        if len(data) > max_out:
            p.kill()
        try:
            rc = exit_code(p.wait(timeout=timeout))
        except subprocess.TimeoutExpired:
            p.kill()
            rc = p.wait()
            return 127, '', 'timeout'
        return rc, data.decode('utf-8', 'replace'), ''

    def native_resolve(self, name):
        """The process's own resolver (the last resort of resolve_host) -> [IPv4]."""
        try:
            import socket
            return sorted({x[4][0] for x in socket.getaddrinfo(name, None, socket.AF_INET, socket.SOCK_STREAM)})
        except (OSError, UnicodeError):
            return []

    def clock(self):
        return time.monotonic()

    def wall(self):
        return time.time()

    def sleep(self, s):
        time.sleep(s)

    def boot_id(self):
        try:
            with open('/proc/sys/kernel/random/boot_id') as f:
                return f.read().strip()
        except OSError:
            return 'unknown'

    def log(self, code, fields):
        line = ov_journal.line(code, fields)
        cap = self.LINES_MAX if self.lines_max is None else self.lines_max
        if cap > 0:
            self.lines.append(line)
            if len(self.lines) > cap:
                del self.lines[:len(self.lines) - cap]
        if self._log:
            self._log(line)

    def hook(self, name):
        if not self.hooks:
            return None
        return os.environ.get(name)


# ---------------------------------------------------------------------------------------------------------------------
# kernel read
# ---------------------------------------------------------------------------------------------------------------------

def identity_pubs(ctx, model):
    """{identity id: public key} via `wg pubkey` (the private key through stdin)."""
    out = {}
    for i in model.get('identities', []):
        key = ctx.secrets.get('key:' + i['id'])
        if not key:
            continue
        rc, pub, _ = ctx.run(['wg', 'pubkey'], key + '\n')
        if rc == 0 and pub.strip():
            out[i['id']] = pub.strip()
    return out


RESOLVE_BUDGET = S.val('resolve_budget')  # seconds for all names of one import (a dead DNS must not hold the import for minutes)


def resolve_host(ctx, name):
    """a72c B3: a host name -> its first IPv4 or None, on the router itself. Order: `nslookup` (a busybox applet, bounded by the
    10 s command deadline), `resolveip -4` when installed, then the process's own resolver (getaddrinfo). Never an exception."""
    if ov_import.valid_host(name) is False:
        return None
    rc, out, _ = ctx.run(['nslookup', name])
    ips = ov_import.parse_nslookup(out) if rc == 0 else []
    if not ips:
        rc, out, _ = ctx.run(['resolveip', '-4', name])
        ips = ov_import.parse_resolveip(out) if rc == 0 else []
    if not ips and hasattr(ctx, 'native_resolve'):
        ips = ctx.native_resolve(name)
    return ips[0] if ips else None


def resolver(ctx, budget=RESOLVE_BUDGET):
    """The function import_gl takes as opts['resolve']: resolve_host with a total time budget (names after it count as unresolved)."""
    t0 = ctx.clock()

    def fn(name):
        if ctx.clock() - t0 > budget:
            return None
        return resolve_host(ctx, name)
    return fn


# a72c B7: the feature detection of the firewall backend (once per boot, ov_main caches it in the RAM dir). Nothing is changed in the
# kernel: nft is only CHECKED (`nft -c`), the iptables probe uses a throw-away chain that is removed again.
def _probe_text():
    """The canonical kill switch text of a throw-away configuration (every rule kind of the module: nat, fib, sets, marks). a12-86 (Nano
    n85dnsct X1): WITHOUT the original-port DNS deny - the backend never depends on the conntrack match (detect_ct probes it apart)."""
    return ov_plan.nft_text(['ovwprobe'], [{'set': 'probe', 'mark': '0x00020000', 'sport': 5361}], ['ovwprobe2'], 5399,
                            {'spoof': [['192.0.2.1', ['ovwprobe']]], 'hosts': [['192.0.2.1', 51820]]}, noct=True)


CT_TABLE = 'inet homensai_ov_ctprobe'


def ct_probe_text():
    """a12-86: every form of the original-port DNS deny the module can load (module DNS with a «direct» network set, the hold without a
    port, GL's DNS = IPv6; udp and tcp) in a throw-away table - one `nft -c`, nothing is loaded."""
    lines = ['add table ' + CT_TABLE, 'add chain %s input { type filter hook input priority 0; policy accept; }' % CT_TABLE]
    for proto in ('udp', 'tcp'):
        lines += [ov_plan.deny_orig_rule(CT_TABLE, ['br-guest'], 5399, True, proto), ov_plan.deny_orig_rule(CT_TABLE, [], None, True, proto),
                  ov_plan.deny_orig_rule(CT_TABLE, [], None, False, proto)]
    return '\n'.join(lines) + '\n'


# a12-86 Nano n86dnsct X1: an `Error:` line of nft that is NOT about the rule text (a busy / interrupted netlink, the cache, memory, rights,
# a timeout) says nothing about the support of the match - the probe is asked again later
CT_TRANSIENT = re.compile(r'busy|temporar|cache|interrupt|memory|not permitted|timed? ?out', re.I)


def detect_ct(ctx):
    """a12-86 (Nano n85dnsct X1) -> {'ct': True | False | None, 'why': short text}: does this nft take the conntrack match of the
    original-port DNS deny (`ct direction original ct original proto-dst`)? The MT3000's nft 0.9.6 does (one protocol per rule); another
    firmware's nft may not. False = REFUSED: nft printed an `Error:` about the rule (a parse error, or the kernel lacks the match - «Could not
    process rule: No such file or directory / Operation not supported»): kept for the boot, the rules are left out (ov_plan.nft_text noct,
    VPN-OWN-300) - the mode is never refused for it. None = NOT KNOWN (Nano n86dnsct X1): any other failure (a timeout, rc 127 without an
    nft error, a transient netlink error: CT_TRANSIENT) - never kept, the caller asks again later."""
    rc, _o, err = ctx.run(['nft', '-c', '-f', '/dev/stdin'], ct_probe_text())
    if rc == 0:
        return {'ct': True, 'why': 'ct ok'}
    lines = [x.strip() for x in (err or '').split('\n') if x.strip()]
    first = next((x for x in lines if x.startswith('Error:')), None)
    if first is not None and not CT_TRANSIENT.search(first):
        return {'ct': False, 'why': ('ct: ' + first)[:104]}
    return {'ct': None, 'why': ('ct unknown: rc=%s %s' % (rc, first or (lines[0] if lines else '')))[:104]}


def ct_load_refused(failed_cmd):
    """a12-89 (Fable F88-05: the ct probe is only `nft -c`; a kernel without the conntrack match passes the dry run and refuses the real
    load - the whole table transaction of the module failed and the VPN-OWN-300 fallback never engaged) -> the short reason (like
    detect_ct's why) when a failed command step of a plan is an `nft -f` load whose error names the original-port conntrack match
    (`ct direction` / `ct original` in the error or in the rule nft echoes under it) and is not a transient netlink error (CT_TRANSIENT);
    else None."""
    if not isinstance(failed_cmd, dict) or not isinstance(failed_cmd.get('argv'), list) or not isinstance(failed_cmd.get('err'), str):
        return None
    argv = failed_cmd['argv']
    if not argv or argv[0] != 'nft' or '-f' not in argv or '-c' in argv:
        return None
    err = failed_cmd['err']
    if not CT_NAMED.search(err):
        return None
    lines = [x.strip() for x in err.split('\n') if x.strip()]
    first = next((x for x in lines if 'Error:' in x), None)
    if first is None or CT_TRANSIENT.search(first):
        return None
    return ('ct load: ' + first[first.index('Error:'):])[:104]


CT_NAMED = re.compile(r'\bct (?:direction|original)\b')


def _nft_check(ctx, text):
    rc, _o, err = ctx.run(['nft', '-c', '-f', '/dev/stdin'], text)
    return rc == 0, (err or '').strip().split('\n')[0][:100]


def detect_fw(ctx):
    """-> {'fw': 'nft' | 'ipt' | None, 'why': short text}. 'nft': the whole canonical text passes `nft -c` (nat chains, masquerade,
    redirect, fib). 'ipt': the text WITHOUT nat and fib passes `nft -c` AND the iptables nat table takes our chain with a
    MASQUERADE and a REDIRECT rule (created and removed again, in the throw-away chain HV_OV_PROBE). None: neither."""
    text = _probe_text()
    ok, err = _nft_check(ctx, text)
    if ok:
        return {'fw': 'nft', 'why': 'nft nat+fib ok'}
    why = 'nft: ' + err
    ok2, err2 = _nft_check(ctx, ov_plan.fw_nft_text(text))
    if not ok2:
        return {'fw': None, 'why': why + '; nft-core: ' + err2}
    chain = 'HV_OV_PROBE'
    # a72d O1/O2: the nat probe as before, plus a filter chain (the FORWARD accept pair with `-m conntrack`) and a raw chain (the DNS
    # accept) - every table the data plane writes must take our rule kinds, or the mode is not enabled (VPN-OWN-154 names the step)
    tables = [('nat', [['-A', chain, '-o', 'ovwprobe', '-j', 'MASQUERADE'],
                       ['-A', chain, '-i', 'br-lan', '-p', 'udp', '-m', 'udp', '--dport', '53', '-j', 'REDIRECT', '--to-ports', '5399']]),
              ('filter', [['-A', chain, '-i', 'br-lan', '-o', 'ovwprobe', '-j', 'ACCEPT'],
                          ['-A', chain, '-i', 'ovwprobe', '-o', 'br-lan', '-m', 'conntrack', '--ctstate', 'RELATED,ESTABLISHED', '-j', 'ACCEPT']]),
              ('raw', [['-A', chain, '-i', 'br-lan', '-p', 'udp', '-m', 'udp', '--dport', '53', '-j', 'ACCEPT']])]
    fail = None
    for table, rules in tables:
        base = ['iptables', '-w', '5', '-t', table]
        ctx.run(base + ['-F', chain])  # a probe chain left by a killed run
        ctx.run(base + ['-X', chain])
        for argv in [['-N', chain]] + rules:
            rc, _o, e = ctx.run(base + argv)
            if rc != 0:
                fail = ('%s %s: %s' % (table, argv[0], (e or '').strip().split(chr(10))[0]))[:100]
                break
        ctx.run(base + ['-F', chain])
        ctx.run(base + ['-X', chain])
        if fail is not None:
            break
    if fail is not None:
        return {'fw': None, 'why': why + '; iptables ' + fail}
    for tool in ('iptables-restore', 'iptables-save'):
        rc, _o, e = ctx.run([tool, '--version'])
        if rc != 0:
            return {'fw': None, 'why': why + '; ' + tool + ' missing'}
    return {'fw': 'ipt', 'why': why}


def read_kernel(ctx, model, idpub, hint):
    raw = {}
    for name, argv in (('wg', ['wg', 'show', 'all', 'dump']), ('addr', ['ip', '-j', 'addr', 'show']),
                       ('routes', ['ip', '-j', '-4', 'route', 'show', 'table', 'all']),
                       ('rules', ['ip', '-j', '-4', 'rule', 'show'])):
        rc, out, _ = ctx.run(argv)
        raw[name] = out if rc == 0 else None
    # a72c B5: the PLAIN listing - GL 4.11.0 has nftables-nojson (`nft -j` -> "JSON support not compiled-in", rc 1)
    rc, out, err = ctx.run(['nft', 'list', 'table', 'inet', ov_plan.NFT_TABLE])
    raw['nft'] = out if rc == 0 else None
    if rc != 0 and 'No such file' not in err:
        return {'code': C('OWN-STATE-UNKNOWN'), 'observed': None, 'handshakes': {}, 'leak_packets': None}
    raw['ipt'] = None
    if getattr(ctx, 'fw', 'nft') == 'ipt':  # a72c B7: the nat part (masquerade, DNS redirect) lives in iptables
        parts = []
        for table in ('nat', 'filter', 'raw'):  # a72d O1/O2: our chains live in three tables (the output keeps its `*table` lines)
            rc, out, _ = ctx.run(['iptables-save', '-t', table])
            if rc != 0:
                return {'code': C('OWN-STATE-UNKNOWN'), 'observed': None, 'handshakes': {}, 'leak_packets': None}
            parts.append(out)
        raw['ipt'] = chr(10).join(parts)
    return ov_kernel.observe(raw, model, idpub, hint)


# ---------------------------------------------------------------------------------------------------------------------
# apply
# ---------------------------------------------------------------------------------------------------------------------

def _stdin(ctx, plan, ref):
    if ref is None:
        return None, True
    if ref in plan['texts']:
        return plan['texts'][ref], True
    v = ctx.secrets.get(ref)
    if v is None:
        return None, False
    return v + '\n', True


def _handshake(ctx, dev, pub):
    rc, out, _ = ctx.run(['wg', 'show', dev, 'latest-handshakes'])
    return ov_kernel.handshake_of(out, dev, pub) if rc == 0 else None


def wait_handshake(ctx, dev, pub, seconds, ready=False, fresh=False):
    """Stage A (T5): live = the kernel value CHANGED within the wait (never «younger than 180 s by the wall clock»;
    changed, not grew: after a backward clock jump a new handshake has a smaller wall stamp); a route move onto a reserve
    the controller found ready (monotonic age / probe) needs no new handshake. fresh = the peer was created by this
    plan: its value counts from 0 (the handshake may complete before the wait starts)."""
    t0 = ctx.clock()
    base = 0 if fresh else (_handshake(ctx, dev, pub) or 0)
    if ready and base > 0:
        return True, 0.0
    while True:
        ts = _handshake(ctx, dev, pub) or 0
        if ts > 0 and ts != base:
            return True, ctx.clock() - t0
        if ctx.clock() - t0 >= seconds:
            return False, ctx.clock() - t0
        ctx.sleep(POLL)


def hsdiag_read(ctx, host):
    """Stage A (T3): the inbound UDP counters of a candidate endpoint (our nft chain `raw`) or None."""
    if ov_import.ipv4(host) is None:
        return None
    rc, out, _ = ctx.run(['nft', 'list', 'chain', 'inet', ov_plan.NFT_TABLE, 'raw'])  # a72c B5: plain text (no `nft -j`)
    return ov_health.hsdiag_counts(out, host) if rc == 0 else None


def _gl_iface_up(ctx, i):
    rc, out, _ = ctx.run(['ubus', 'call', 'network.interface.' + i, 'status'])
    try:
        v = json.loads(out) if rc == 0 else None
    except ValueError:
        return False
    return isinstance(v, dict) and v.get('up') is True


def _default_route(ctx):
    rc, out, _ = ctx.run(['ip', '-j', '-4', 'route', 'show', 'default'])
    try:
        return rc == 0 and any(isinstance(x, dict) and x.get('dst') == 'default' for x in json.loads(out))
    except (ValueError, TypeError):
        return False


def gl_route_late(ctx, ifaces):
    """a12-72e FIX: the clients of `ifaces` that are not up now (copy order)."""
    return [i for i in ifaces if not _gl_iface_up(ctx, i)]


def gl_route_proof(ctx, ifaces, any_of=None, final=False, late_default=False, partial=False):
    """-> 'clients' | 'partial' | 'default' | None. a12-72e FIX: partial (the wait gave every client GL_ROUTE_ALL s) = ONE client that
    was up at the copy is up again: GL has a working VPN tunnel (a GL client is «up» only when its tunnel is), the return completes and
    the late clients are reported (VPN-OWN-162). Fable F-M2: every client that was up at the copy is up again; none was up -> one
    of the GL clients with autostart (any_of) is up. Opus 22.11 OP-H1: when there is nothing GL could bring up (none was
    up and no autostart client) the original state IS «no VPN client up»: a default route in main proves it ('default').
    With autostart clients it is accepted when `final` (the wait is over and none came up: the owner had none up either).
    late_default: an interrupted enabling/restoring (power cut) - nothing to go back to, the default route is accepted
    at the end even when clients that were up are not (the LAN must get its network back; VPN-OWN-145 tells it)."""
    any_of = any_of or []
    if ifaces:
        up = [_gl_iface_up(ctx, i) for i in ifaces]
        if all(up):
            return 'clients'
        if (partial or final) and any(up):
            return 'partial'
        fall = late_default and final
    else:
        if any(_gl_iface_up(ctx, i) for i in any_of):
            return 'clients'
        fall = not any_of or final
    return 'default' if fall and _default_route(ctx) else None


def gl_route_up(ctx, ifaces, any_of=None, final=False, late_default=False, partial=False):
    """Nano fix72e p2 X1: the same verdict as the return's wait (partial = one client after GL_ROUTE_ALL; final accepts it too)."""
    return gl_route_proof(ctx, ifaces, any_of, final, late_default, partial) is not None


def timed_out(rc, err):
    """a12-107 ret: the command was cut by its deadline (run(): rc 127 and the timeout text; the Lua twin: 'timeout after N s')."""
    e = err if isinstance(err, str) else ''
    return rc == 127 and ('timed out' in e or e.startswith('timeout'))


def _rule_present(ctx, argv):
    """argv of `ip rule add priority P ...`: does the kernel have this rule now?"""
    rc, out, _ = ctx.run(['ip', '-j', '-4', 'rule', 'show'])
    rules = ov_kernel.parse_rules(out) if rc == 0 else None
    if rules is None:
        return True  # unknown: do not add a duplicate
    prio = int(argv[4])
    for r in rules:
        if r['prio'] == prio and ((argv[5] == 'iif' and r.get('iif') == argv[6]) or
                                  (argv[5] == 'fwmark' and r.get('mark') is not None)):
            return True
    return False


def _save(ctx, path, rec, sync):
    write_json(path, rec, sync=sync)


def apply(ctx, plan, target, prev, path, kind='apply', fail_closed=False, sync=False, wait_opts=None, model=None):
    """-> {'code', 'phase', 'failed', 'rollback_ok', 'waited': [(dev, seconds, ok)]}. path = the journal file.
    model = the model the target was built from (resume saves it when it finishes forward)."""
    wait_opts = wait_opts or {}
    j = ov_journal.begin(plan, ctx.boot_id(), ctx.clock(), kind)
    rec = {'journal': j, 'plan': plan, 'target': target, 'prev': prev, 'fail_closed': fail_closed, 'model': model}
    _save(ctx, path, rec, sync)
    ctx.log(C('OWN-JOURNAL-BEGIN'), [['kind', kind], ['steps', len(plan['steps'])]])
    fault = ctx.hook('OV_LAB_FAULT')
    kill = ctx.hook('OV_LAB_KILL_AFTER')
    waited = []
    gl_proof = None
    gl_late, gl_secs = [], None  # a12-72e FIX: the GL clients still not up when the route wait passed, its seconds
    failed = None
    failed_cmd = None  # a12-89 F88-05: the argv and stderr of a failed command step (the caller may tell a refused ct match by it)
    # stage A (T3): the endpoint counters of a fresh peer are read right BEFORE its `wg set` (after any nft rewrite of
    # this plan, before its first answer): the diagnosis counts only this attempt
    fresh_hosts = {(s['dev'], s['peer']): s.get('host') for s in plan['steps']
                   if s['kind'] == 'wait' and s.get('wait') == 'handshake' and s.get('fresh')}
    pre = {}
    for s in plan['steps']:
        n = s['n']
        ok = True
        if s['kind'] == 'cmd' and s['argv'][:2] == ['wg', 'set'] and len(s['argv']) > 4 and s['argv'][3] == 'peer':
            h = fresh_hosts.get((s['argv'][2], s['argv'][4]))
            if h and h not in pre:
                pre[h] = hsdiag_read(ctx, h)
        f_mode = None
        if fault and fault.split(':')[0] == str(n):
            f_mode = fault.split(':')[1] if ':' in fault else 'before'
        if s['kind'] == 'wait':
            if s['wait'] == 'handshake' and s['dev'] in (wait_opts.get('async') or []):
                # Ф3 (lesson A-5): an action on a tunnel that carries no pair traffic (pair reserve maintenance, a lane
                # repair) never waits in the tick: the controller judges the new server by the next probes
                waited.append([s['dev'], 0, None])
                ctx.log(C('OWN-WAIT'), [['dev', s['dev']], ['live', None], ['async', True]])
            elif s['wait'] == 'handshake':
                # a fresh peer: the counters read before its `wg set` (its first answer may precede the wait)
                c0 = pre.get(s.get('host')) if s.get('fresh') else hsdiag_read(ctx, s.get('host'))
                live, sec = wait_handshake(ctx, s['dev'], s['peer'], wait_opts.get('handshake', s['seconds']),
                                           s['dev'] in (wait_opts.get('ready') or []), s.get('fresh') is True)
                diag = None
                if not live:  # stage A (T3): why the server stayed silent - the counters of its endpoint
                    diag = ov_health.hsdiag_code(c0, hsdiag_read(ctx, s.get('host')))
                waited.append([s['dev'], round(sec, 2), live, diag])
                ok = live or not s.get('required')
                ctx.log(C('OWN-WAIT'), [['dev', s['dev']], ['live', live], ['required', bool(s.get('required'))],
                                        ['seconds', round(sec, 1)]])
                if diag:
                    ctx.log(diag, [['dev', s['dev']], ['host', s.get('host')], ['seconds', round(sec, 1)]])
            elif s['wait'] == 'gl-route':
                t0 = ctx.clock()
                ok = False
                late = s.get('late_default') is True
                # a12-72e FIX: every client within s['all'] s, then one client is enough (ov_plan.GL_ROUTE_ALL); a step without 'all'
                # (a journal of an older build) waits for every client the whole time as before
                every = s.get('all') if isinstance(s.get('all'), (int, float)) and not isinstance(s.get('all'), bool) \
                    else s['seconds']
                ifaces = s.get('ifaces') or []
                while ctx.clock() - t0 < s['seconds']:
                    gl_proof = gl_route_proof(ctx, ifaces, s.get('any_of') or [], False, late, ctx.clock() - t0 >= every)
                    if gl_proof:
                        ok = True
                        break
                    ctx.sleep(1 if ctx.clock() - t0 >= 5 else 0.2)  # a12-72e FIX: GL's clients take tens of seconds
                if not ok:  # Opus 22.11 OP-H1: the last look, the default-route fallback may apply now
                    gl_proof = gl_route_proof(ctx, ifaces, s.get('any_of') or [], True, late)
                    ok = bool(gl_proof)
                if not ok and s.get(ov_plan.GL_SLOW_HOLD) is True:
                    # a12-107 ret (stand -106 toggle82 14:47): GL is slow, the hold keeps our kill switch until GL's VPN is confirmed
                    # (VPN-OWN-229 -> 230) - the return goes on into the hold, never back into the own mode (ov_plan.GL_SLOW_HOLD)
                    ok, gl_proof = True, 'hold'
                gl_late = gl_route_late(ctx, ifaces) if gl_proof in ('partial', 'default', 'hold') else []
                gl_secs = round(ctx.clock() - t0, 1)
                if gl_proof == 'hold':
                    ctx.log(C('OWN-GL-SLOW-HOLD'), [['step', n], ['what', 'route-wait'], ['late', ','.join(gl_late) or None],
                                                    ['seconds', gl_secs]])
            if f_mode:
                ok = False
        else:
            data, have = _stdin(ctx, plan, s.get('stdin'))
            if not have:
                ok = False
                ctx.log(C('OWN-STDIN-MISSING'), [['step', n]])
            elif f_mode == 'before':
                ok = False
            else:
                rc, _, err = ctx.run(s['argv'], data)
                good = rc == 0 or rc in (s.get('ok_rc') or [])  # Ф2: `conntrack -D` = 1 when nothing matched
                if not good and s.get(ov_plan.GL_SLOW_HOLD) is True and timed_out(rc, err):
                    # a12-107 ret: a GL readiness command cut by its deadline is GL being slow - the hold raises GL again itself
                    good = True
                    ctx.log(C('OWN-GL-SLOW-HOLD'), [['step', n], ['what', 'cmd'], ['cmd', ' '.join(s['argv'][:4])], ['rc', rc]])
                ok = good and f_mode != 'after'
                if not good:
                    ctx.log(C('OWN-STEP-FAILED'), [['step', n], ['cmd', ' '.join(s['argv'][:4])], ['rc', rc],
                                                   ['err', err.strip()[:80]]])
                    failed_cmd = {'argv': list(s['argv']), 'err': (err or '')[:2000]}
        if kill and kill == str(n):
            os.kill(os.getpid(), signal.SIGKILL)
        if not ok:
            failed = n
            break
        j, code = ov_journal.step_done(j, n)
        rec['journal'] = j
        _save(ctx, path, rec, sync)
    if failed is None:
        j, code = ov_journal.commit(j)
        rec['journal'] = j
        _save(ctx, path, rec, sync)
        ctx.log(code, [['kind', kind], ['steps', len(plan['steps'])]])
        return {'code': code, 'phase': j['phase'], 'failed': None, 'rollback_ok': None, 'waited': waited,
                'gl_route': gl_proof, 'gl_late': gl_late, 'gl_seconds': gl_secs}
    j, code = ov_journal.step_failed(j, failed)
    rec['journal'] = j
    _save(ctx, path, rec, sync)
    ctx.log(code, [['kind', kind], ['step', failed]])
    ok_all = run_rollback(ctx, plan, j)
    ok_all = ok_all and ov_journal.rollback_complete(plan, j)
    j, code = ov_journal.rolled_back(j, ok_all)
    rec['journal'] = j
    _save(ctx, path, rec, sync)
    ctx.log(code, [['kind', kind], ['step', failed]])
    return {'code': code, 'phase': j['phase'], 'failed': failed, 'rollback_ok': ok_all, 'waited': waited, 'gl_route': gl_proof,
            'failed_cmd': failed_cmd}


def run_rollback(ctx, plan, j):
    ok_all = True
    for u in ov_journal.rollback(plan, j):
        if u.get('only_if_applied') and _rule_present(ctx, u['argv']):
            continue
        data, have = _stdin(ctx, plan, u.get('stdin'))
        rc = ctx.run(u['argv'], data)[0] if have else 1
        if rc != 0 and not u['may_fail']:
            ok_all = False
    return ok_all


def closed(desired):
    """The kill-switch-only state of a desired state (nothing committed yet, mode on): no links/peers/device routes; the
    nft table, every channel table's blackhole and the rules stay (both kill switches, fail closed - Nano F1-X1)."""
    holes = [r['table'] for r in desired['routes']]
    holes += [h for h in desired.get('holes') or [] if h not in holes]
    return {'links': [], 'peers': [], 'routes': [], 'rules': [dict(r) for r in desired['rules']],
            'holes': holes, 'owned': list(desired['owned']),
            'lanes': list(desired['lanes']), 'local': list(desired.get('local') or []), 'dns': desired.get('dns'),
            'conntrack': desired.get('conntrack') is not False, 'closed': True,
            **({'fw': 'ipt'} if desired.get('fw') == 'ipt' else {}),
            **({'direct': list(desired['direct'])} if desired.get('direct') else {}),
            **({'deny53': True} if desired.get('deny53') is True else {}),  # a12-83 R82-02
            **({'noct': True} if desired.get('noct') is True else {}),  # a12-86
            **({'carry': list(desired['carry'])} if desired.get('carry') else {})}  # a12-107


def routing_killswitch(ctx, model, carry=None):
    """The second, nft-independent kill switch (boot, before anything else): every pair table gets its blackhole and the
    pair rule `iif br-lan lookup <table>` - LAN traffic finds only a blackhole until our tunnel route is in the table. These
    are exactly the objects the plans build, so the next plan sees them as already there and never removes them. A broken
    `nft` therefore can never open LAN -> WAN at boot (found by the Ф1 boot-fault test). Ф3: every lane table gets its
    blackhole too (the lane rule follows with the plans). -> True when both are in place.
    a12-107: carry = the other LAN-side networks carried like br-lan (ov_model.net_plan): each gets the same pair rule (iif <device>)."""
    ok = True
    carry = [x for x in carry if isinstance(x, str)] if isinstance(carry, list) else []
    rc, out, _ = ctx.run(['ip', '-j', '-4', 'rule', 'show'])
    rules = ov_kernel.parse_rules(out) if rc == 0 else None
    for c in model.get('channels', []):
        t = str(c['table'])
        if ctx.run(['ip', 'route', 'replace', 'blackhole', 'default', 'metric', ov_plan.BLACKHOLE_METRIC, 'table', t,
                    'proto', ov_plan.RT_PROTO])[0]:
            ok = False  # Ф3: a lane table too - lane-marked traffic finds only a blackhole until the lane tunnel is up
        if c.get('role') != 'pair':
            continue
        for dev in [ov_kernel.ov_import.LAN] + carry:
            # a13-137 C13: the same rule = the same priority, device AND table (a rule of another table is not this one). An unread rule list
            # adds the rule blind (fail closed); the next plan removes a copy that this made (ov_plan.build cleanup)
            have = rules is not None and any(r['prio'] == c['prio'] and r.get('iif') == dev and r['table'] == c['table'] for r in rules)
            if not have and ctx.run(['ip', 'rule', 'add', 'priority', str(c['prio']), 'iif', dev, 'lookup', t])[0]:
                ok = False
    return ok


def loose_rp(ctx, devs):
    """Ф2 kernel finding (omarchy 7.2 and OpenWrt: net.ipv4.conf.all.rp_filter=1): with STRICT reverse-path filtering the
    replies to the router's OWN traffic through a tunnel (probes `ping -I ovwN`, the module DNS `server=..@ovwN`, the
    NordVPN proof) arrive on ovwN while the route back to their source is the WAN -> dropped: every tunnel looked dead and
    the DNS never answered (LAN traffic still worked). Our tunnel devices get LOOSE mode (2; the kernel uses max(all,
    dev)); WireGuard's cryptokey routing already authenticates every packet of the tunnel. -> number of devices changed."""
    n = 0
    for d in devs:
        if not ov_kernel.DEV.match(d or ''):
            continue
        path = '/proc/sys/net/ipv4/conf/%s/rp_filter' % d
        try:
            with open(path) as f:
                if f.read().strip() == '2':
                    continue
            with open(path, 'w') as f:
                f.write('2')
            n += 1
        except OSError:
            pass
    return n
